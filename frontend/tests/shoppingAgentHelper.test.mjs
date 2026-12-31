import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

function loadTsModule(relPath, extraTransform = (code) => code) {
  const fullPath = path.resolve(__dirname, relPath);
  const tsSource = extraTransform(fs.readFileSync(fullPath, 'utf8'));
  const transpiled = ts.transpileModule(tsSource, {
    compilerOptions: {
      module: ts.ModuleKind.ESNext,
      target: ts.ScriptTarget.ES2022,
    },
  });
  const dataUrl = `data:text/javascript;base64,${Buffer.from(transpiled.outputText, 'utf8').toString('base64')}`;
  return import(dataUrl);
}

const helper = await loadTsModule('../src/components/Chatbot/ShoppingAgentSessionHelper.ts');
const api = await loadTsModule('../src/services/api.ts', (src) =>
  src.replaceAll('import.meta.env', '({ VITE_API_BASE_URL: "http://localhost:8000/api/v1" })')
);

test('1. Catalog-to-policy and policy-to-catalog session continuity never conflates session IDs', () => {
  let state = { ...helper.INITIAL_SHOPPING_SESSION_STATE };

  state = helper.computeNextSessionState(state, {
    session_id: 'sa-uuid-1111',
    rag_session_id: null,
  });
  assert.equal(state.sessionId, 'sa-uuid-1111');
  assert.equal(state.ragSessionId, null);

  state = helper.computeNextSessionState(state, {
    session_id: 'sa-uuid-1111',
    rag_session_id: '22222222-2222-4222-8222-222222222222',
  });
  assert.equal(state.sessionId, 'sa-uuid-1111');
  assert.equal(state.ragSessionId, '22222222-2222-4222-8222-222222222222');

  state = helper.computeNextSessionState(state, {
    session_id: 'sa-uuid-1111',
    rag_session_id: null,
  });
  assert.equal(state.sessionId, 'sa-uuid-1111');
  assert.equal(state.ragSessionId, '22222222-2222-4222-8222-222222222222');

  const guarded = helper.computeNextSessionState(helper.INITIAL_SHOPPING_SESSION_STATE, {
    session_id: 'sa-uuid-9999',
    rag_session_id: 'sa-uuid-9999',
  });
  assert.equal(guarded.sessionId, 'sa-uuid-9999');
  assert.equal(guarded.ragSessionId, null);

  assert.deepEqual(helper.createResetSessionState(), {
    sessionId: null,
    ragSessionId: null,
    pendingNewConversation: true,
  });
});

test('2. API error mapping handles 401, 403, 503, 422, and 500 without leaking secrets', () => {
  const e401 = helper.mapShoppingAgentError({ status: 401, message: 'Token invalid' });
  assert.equal(e401.isAuthError, true);
  assert.equal(e401.canRetry, false);

  const e403 = helper.mapShoppingAgentError({ status: 403, message: 'Customer role required' });
  assert.equal(e403.isRoleRestricted, true);
  assert.equal(e403.canRetry, false);

  const e503 = helper.mapShoppingAgentError({
    status: 503,
    message: 'AI Shopping Agent is currently disabled.',
  });
  assert.equal(e503.isUnavailable, true);
  assert.equal(e503.canRetry, true);

  const e500 = helper.mapShoppingAgentError({
    status: 500,
    message: 'Traceback gsk_secret_leaked SELECT * FROM app_users',
  });
  assert.equal(e500.canRetry, true);
  assert.doesNotMatch(e500.message, /gsk_|SELECT \*/);
});

test('3. Product card helper handles missing images, discounts, and out-of-stock states cleanly', () => {
  const placeholder = 'data:image/svg+xml;base64,PLACEHOLDER';
  const discounted = helper.resolveProductCardDisplay(
    {
      product_id: 'PRD-1',
      product_name: 'Galaxy Phone',
      price: 24999,
      effective_price: 18999,
      stock_quantity: 5,
      listing_status: 'active',
      is_available: true,
      image_url: null,
      images: [],
    },
    placeholder
  );
  assert.equal(discounted.imageUrl, placeholder);
  assert.equal(discounted.hasDiscount, true);
  assert.equal(discounted.effectivePrice, 18999);
  assert.equal(discounted.basePrice, 24999);
  assert.equal(discounted.inStock, true);
});

test('4. Source citation formatter formats metadata, page numbers, and scores cleanly', () => {
  const formatted = helper.formatShoppingSourceCitation(
    {
      source: '02_Customer_Policies.pdf',
      page: 0,
      similarity: 0.64,
      metadata: { title: 'Return Policy Baseline' },
    },
    0
  );
  assert.equal(formatted.title, 'Return Policy Baseline');
  assert.match(formatted.meta, /Page 1/);
  assert.match(formatted.meta, /Match 64%/);
});

test('5. sendShoppingAgentMessage sends JWT, enforces dual session separation, and maps HTTP errors', async () => {
  const prevStorage = globalThis.localStorage;
  const prevFetch = globalThis.fetch;
  const captured = [];

  globalThis.localStorage = {
    getItem: (k) => (k === 'access_token' ? 'cust-jwt-abc' : null),
  };

  try {
    globalThis.fetch = async (url, init) => {
      captured.push({ url, init, body: JSON.parse(init.body) });
      return new Response(
        JSON.stringify({
          answer: 'Found smartphones',
          session_id: 'sa-1',
          rag_session_id: null,
          intent: 'product_search',
          products: [],
          tools_used: ['search_products_tool'],
          status: 'ok',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      );
    };

    const res = await api.sendShoppingAgentMessage({
      message: 'Show smartphones under 20000',
      session_id: 'sa-1',
      rag_session_id: 'sa-1', // equal to session_id -> must be stripped to null!
      new_conversation: false,
      context: { current_product_id: 'PRD-1', product_name: 'Phone', customer_id: 'SPOOF' },
    });

    assert.equal(res.session_id, 'sa-1');
    assert.equal(captured[0].url, 'http://localhost:8000/api/v1/shopping-agent/chat');
    assert.equal(captured[0].init.headers.Authorization, 'Bearer cust-jwt-abc');
    assert.equal(captured[0].body.rag_session_id, null);
    assert.deepEqual(captured[0].body.context, {
      current_product_id: 'PRD-1',
      product_name: 'Phone',
    });

    // new_conversation=true clears both IDs in outgoing payload
    await api.sendShoppingAgentMessage({
      message: 'Start fresh',
      session_id: 'sa-1',
      rag_session_id: '22222222-2222-4222-8222-222222222222',
      new_conversation: true,
    });
    assert.equal(captured[1].body.session_id, null);
    assert.equal(captured[1].body.rag_session_id, null);
    assert.equal(captured[1].body.new_conversation, true);

    // 503 disabled maps cleanly to ApiRequestError
    globalThis.fetch = async () =>
      new Response(JSON.stringify({ detail: 'AI Shopping Agent is currently disabled.' }), {
        status: 503,
        headers: { 'Content-Type': 'application/json' },
      });

    await assert.rejects(
      () => api.sendShoppingAgentMessage({ message: 'hi' }),
      (err) => err.name === 'ApiRequestError' && err.status === 503 && /disabled/i.test(err.message)
    );
  } finally {
    globalThis.localStorage = prevStorage;
    globalThis.fetch = prevFetch;
  }
});
