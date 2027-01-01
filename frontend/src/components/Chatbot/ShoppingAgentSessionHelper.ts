import type {
  ChatSource,
  ShoppingAgentChatResponse,
  ShoppingComparisonData,
  ShoppingProductCard,
} from '../../types';

export interface ShoppingAgentSessionState {
  sessionId: string | null;
  ragSessionId: string | null;
  pendingNewConversation: boolean;
}

export const INITIAL_SHOPPING_SESSION_STATE: ShoppingAgentSessionState = {
  sessionId: null,
  ragSessionId: null,
  pendingNewConversation: false,
};

/**
 * Updates `sessionId` and `ragSessionId` independently after an API response.
 * Guarantees the Shopping Agent catalog `session_id` is never assigned to `rag_session_id`.
 */
export function computeNextSessionState(
  prev: ShoppingAgentSessionState,
  response: Pick<ShoppingAgentChatResponse, 'session_id' | 'rag_session_id'>
): ShoppingAgentSessionState {
  const nextSessionId = response.session_id ? String(response.session_id).trim() : prev.sessionId;
  const rawRagId = response.rag_session_id ? String(response.rag_session_id).trim() : null;
  const nextRagSessionId =
    rawRagId && rawRagId !== nextSessionId
      ? rawRagId
      : prev.ragSessionId && prev.ragSessionId !== nextSessionId
      ? prev.ragSessionId
      : null;

  return {
    sessionId: nextSessionId || null,
    ragSessionId: nextRagSessionId,
    pendingNewConversation: false,
  };
}

export function createResetSessionState(): ShoppingAgentSessionState {
  return {
    sessionId: null,
    ragSessionId: null,
    pendingNewConversation: true,
  };
}

export interface FriendlyShoppingError {
  message: string;
  isAuthError: boolean;
  isRoleRestricted: boolean;
  isUnavailable: boolean;
  canRetry: boolean;
}

export function mapShoppingAgentError(err: unknown): FriendlyShoppingError {
  const status = typeof (err as any)?.status === 'number' ? Number((err as any).status) : 0;
  const rawMsg = typeof (err as any)?.message === 'string' ? (err as any).message.trim() : '';

  if (status === 401) {
    return {
      message: 'Your session has expired or you are not signed in. Please sign in to continue.',
      isAuthError: true,
      isRoleRestricted: false,
      isUnavailable: false,
      canRetry: false,
    };
  }

  if (status === 403) {
    return {
      message:
        rawMsg ||
        'Access denied. Only verified customer accounts can use the AI Shopping Agent.',
      isAuthError: false,
      isRoleRestricted: true,
      isUnavailable: false,
      canRetry: false,
    };
  }

  if (status === 503) {
    return {
      message:
        rawMsg && /disabled|unavailable|timed out/i.test(rawMsg)
          ? rawMsg
          : 'AI Shopping Agent is currently unavailable. Please try again shortly.',
      isAuthError: false,
      isRoleRestricted: false,
      isUnavailable: true,
      canRetry: true,
    };
  }

  if (status === 400 || status === 422) {
    return {
      message: rawMsg || 'Please enter a valid shopping question.',
      isAuthError: false,
      isRoleRestricted: false,
      isUnavailable: false,
      canRetry: false,
    };
  }

  return {
    message: 'Unable to process your shopping request right now. Please try again.',
    isAuthError: false,
    isRoleRestricted: false,
    isUnavailable: status >= 500 || status === 0,
    canRetry: true,
  };
}

export function resolveProductCardDisplay(
  product: ShoppingProductCard,
  placeholderUrl: string
) {
  const imageUrl =
    (product.image_url && product.image_url.trim()) ||
    (product.images && product.images.find((u) => typeof u === 'string' && u.trim())) ||
    placeholderUrl;

  const basePrice =
    typeof product.price === 'number' && product.price > 0
      ? product.price
      : typeof product.selling_price === 'number' && product.selling_price > 0
      ? product.selling_price
      : null;

  const effectivePrice =
    typeof product.effective_price === 'number' && product.effective_price > 0
      ? product.effective_price
      : typeof product.discount_price === 'number' && product.discount_price > 0
      ? product.discount_price
      : typeof product.selling_price === 'number' && product.selling_price > 0
      ? product.selling_price
      : basePrice;

  const hasDiscount = Boolean(
    basePrice !== null && effectivePrice !== null && effectivePrice < basePrice
  );

  const inStock = Boolean(product.is_available) && (product.stock_quantity ?? 0) > 0;

  return {
    imageUrl,
    basePrice,
    effectivePrice,
    hasDiscount,
    inStock,
  };
}

/**
 * Keeps displayed product cards aligned with the products actually present in a
 * structured comparison result, while leaving non-comparison searches untouched.
 */
export function resolveDisplayProductsForMessage(
  products: ShoppingProductCard[] = [],
  comparison?: ShoppingComparisonData | null
): ShoppingProductCard[] {
  if (!products || products.length === 0) {
    return [];
  }
  if (comparison?.found && Array.isArray(comparison.comparison_table) && comparison.comparison_table.length > 0) {
    const byId = new Map(products.map((p) => [p.product_id, p]));
    const aligned = comparison.comparison_table
      .map((row) => byId.get(row.product_id))
      .filter((item): item is ShoppingProductCard => Boolean(item));
    return aligned;
  }
  return products;
}

export function formatShoppingSourceCitation(
  src: ChatSource,
  index: number
): { title: string; meta: string } {
  if (typeof src === 'string') {
    return { title: `Source ${index + 1}`, meta: src };
  }
  const metadata = (src as any).metadata || {};
  const title =
    (typeof metadata.title === 'string' && metadata.title) ||
    (typeof src.title === 'string' && src.title) ||
    (typeof src.document === 'string' && src.document) ||
    (typeof src.source === 'string' && src.source) ||
    `Reference ${index + 1}`;

  const parts: string[] = [];
  if (typeof src.source === 'string' && src.source !== title) parts.push(src.source);
  if (src.page !== undefined && src.page !== null) parts.push(`Page ${Number(src.page) + 1}`);
  const score =
    typeof src.similarity === 'number'
      ? src.similarity
      : typeof src.score === 'number'
      ? src.score
      : null;
  if (score !== null) parts.push(`Match ${(score * 100).toFixed(0)}%`);

  return {
    title,
    meta: parts.join(' · '),
  };
}
