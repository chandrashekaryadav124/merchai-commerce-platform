import os
import sys
from datetime import timedelta
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import settings
from app.core.security import create_access_token
from app.db.session import Base, get_db
from app.main import app
from app.models.orders import SellerOrder
from app.models.products import Product, ProductKnowledge
from app.models.sellers import Seller, SellerProduct
from app.models.users import AppUser

# Dedicated in-memory SQLite engine for fast, isolated testing
engine_test = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine_test)


@pytest.fixture(scope="module")
def db_session():
    Base.metadata.create_all(bind=engine_test)
    db = TestingSessionLocal()
    try:
        users = [
            AppUser(user_id="USR_CUST_01", full_name="Customer One", email="cust@example.com", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="USR_SELL_01", full_name="Seller One", email="seller@example.com", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="USR_SELL_02", full_name="Seller Two", email="seller2@example.com", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="USR_SUPP_01", full_name="Support One", email="support@example.com", password_hash="h", role="support", is_active=True),
            AppUser(user_id="USR_OPER_01", full_name="Ops One", email="ops@example.com", password_hash="h", role="operations", is_active=True),
            AppUser(user_id="USR_ADMN_01", full_name="Admin One", email="admin@example.com", password_hash="h", role="admin", is_active=True),
            AppUser(user_id="USR_BADROLE", full_name="Bad Role", email="bad@example.com", password_hash="h", role="unknown_role", is_active=True),
            AppUser(user_id="USR_INACT", full_name="Inactive", email="inactive@example.com", password_hash="h", role="customer", is_active=False),
        ]
        sellers = [
            Seller(seller_id="SEL_01", user_id="USR_SELL_01", store_name="Store One", approval_status="approved"),
            Seller(seller_id="SEL_01B", user_id="USR_SELL_01", store_name="Store One B", approval_status="approved"),
            Seller(seller_id="SEL_01_SUSP", user_id="USR_SELL_01", store_name="Suspended Store", approval_status="suspended"),
            Seller(seller_id="SEL_02", user_id="USR_SELL_02", store_name="Store Two", approval_status="approved"),
        ]
        products = [
            Product(product_id="PROD_01", product_name="Organic Masala Tea", category="Grocery", subcategory="Tea", brand="StoreOneBrand", price=350.0, stock_quantity=25, rating_average=4.7),
            Product(product_id="PROD_01B", product_name="Artisan Honey Jar", category="Grocery", subcategory="Honey", brand="StoreOneBBrand", price=600.0, stock_quantity=5, rating_average=4.9),
            Product(product_id="PROD_02", product_name="Leather Sneakers", category="Footwear", subcategory="Casual", brand="StoreTwoBrand", price=2500.0, stock_quantity=12, rating_average=4.5),
        ]
        seller_products = [
            SellerProduct(seller_id="SEL_01", product_id="PROD_01", sku="SKU-01", selling_price=350.0, stock_quantity=25, low_stock_threshold=10, listing_status="active"),
            SellerProduct(seller_id="SEL_01B", product_id="PROD_01B", sku="SKU-01B", selling_price=600.0, stock_quantity=5, low_stock_threshold=10, listing_status="active"),
            SellerProduct(seller_id="SEL_02", product_id="PROD_02", sku="SKU-02", selling_price=2500.0, stock_quantity=12, low_stock_threshold=10, listing_status="active"),
        ]
        seller_orders = [
            SellerOrder(order_id="ORD-S1", seller_id="SEL_01", status="DELIVERED", subtotal=700.0),
            SellerOrder(order_id="ORD-S1B-1", seller_id="SEL_01B", status="DELIVERED", subtotal=1200.0),
            SellerOrder(order_id="ORD-S1B-2", seller_id="SEL_01B", status="PLACED", subtotal=600.0),
            SellerOrder(order_id="ORD-S2", seller_id="SEL_02", status="DELIVERED", subtotal=5000.0),
        ]
        knowledge = [
            ProductKnowledge(knowledge_id="KN_01", product_id="PROD_01", product_name="Organic Masala Tea", knowledge_type="policy", title="Tea Return Policy", content="Tea packs are eligible for 7-day unopened return.", source_reference="SLA-TEA"),
            ProductKnowledge(knowledge_id="KN_01B", product_id="PROD_01B", product_name="Artisan Honey Jar", knowledge_type="care", title="Honey Storage Guide", content="Store honey at room temperature away from moisture.", source_reference="GUIDE-HONEY"),
            ProductKnowledge(knowledge_id="KN_02", product_id="PROD_02", product_name="Leather Sneakers", knowledge_type="care", title="Sneaker Warranty", content="6-month sole warranty on Leather Sneakers.", source_reference="WAR-SHOE"),
        ]
        db.add_all(users + sellers + products + seller_products + seller_orders + knowledge)
        db.commit()
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine_test)


@pytest.fixture
def client(db_session, monkeypatch):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(settings, "PHASE2_RAG_BASE_URL", "http://phase2-mock.local")
    yield TestClient(app)
    app.dependency_overrides.clear()


def _auth_header(user_id: str, role: str, expired: bool = False):
    delta = timedelta(minutes=-5) if expired else timedelta(minutes=30)
    token = create_access_token(subject=user_id, role=role, expires_delta=delta)
    return {"Authorization": f"Bearer {token}"}, token


class MockHttpxClient:
    """Test double for httpx.Client recording outbound Phase 2 calls."""
    recorded_calls = []
    handler = None

    def __init__(self, *args, **kwargs):
        self.timeout = kwargs.get("timeout")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def request(self, method, url, headers=None, json=None, params=None):
        MockHttpxClient.recorded_calls.append({
            "method": method,
            "url": url,
            "headers": dict(headers or {}),
            "json": json,
            "params": params,
        })
        if MockHttpxClient.handler:
            return MockHttpxClient.handler(method, url, headers, json, params)
        return httpx.Response(200, json={"ok": True})

    def get(self, url, headers=None, params=None):
        return self.request("GET", url, headers=headers, params=params)


@pytest.fixture(autouse=True)
def reset_mock_httpx(monkeypatch):
    MockHttpxClient.recorded_calls = []
    MockHttpxClient.handler = None
    monkeypatch.setattr("app.services.phase2_rag_service.httpx.Client", MockHttpxClient)


# =====================================================================
# 1. AUTH /ME CONTRACT & VALIDATION TESTS
# =====================================================================

def test_auth_me_returns_expected_contract(client):
    headers, _ = _auth_header("USR_CUST_01", "customer")
    res = client.get("/api/v1/auth/me", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["user_id"] == "USR_CUST_01"
    assert data["role"] == "customer"
    assert data["is_active"] is True


def test_chat_rejects_blank_question_and_invalid_schema(client):
    res_empty = client.post("/api/v1/ai/chat", json={"question": "   "})
    assert res_empty.status_code == 422

    res_missing = client.post("/api/v1/ai/chat", json={})
    assert res_missing.status_code == 400

    res_role = client.post("/api/v1/ai/chat", json={"messages": [{"role": "hacker", "content": "hi"}]})
    assert res_role.status_code == 422


# =====================================================================
# 2. ROLE-BASED ROUTING & JWT FORWARDING (ALL 5 ROLES + GUEST)
# =====================================================================

def test_guest_chat_routes_to_public_endpoint_without_jwt(client):
    def fake_handler(method, url, headers, json, params):
        return httpx.Response(200, json={
            "question": json["question"],
            "answer": "Public catalog answer",
            "role": "guest",
            "session_id": None,
            "sources": [{"title": "Public FAQ", "snippet": "7-day return window"}],
            "found_context": True,
            "retrieval_time": 0.12,
            "generation_time": 0.45,
            "response_time": 0.57,
        })

    MockHttpxClient.handler = fake_handler
    res = client.post("/api/v1/ai/chat", json={"question": "What is the return policy?"})
    assert res.status_code == 200
    data = res.json()
    assert data["answer"] == "Public catalog answer"
    assert data["role"] == "guest"
    assert len(data["sources"]) == 1

    assert len(MockHttpxClient.recorded_calls) == 1
    call = MockHttpxClient.recorded_calls[0]
    assert call["url"] == "http://phase2-mock.local/chat"
    assert call["json"] == {"question": "What is the return policy?"}
    assert "Authorization" not in call["headers"]


@pytest.mark.parametrize(
    "user_id,role,expected_path,expected_body_keys",
    [
        ("USR_CUST_01", "customer", "/api/v1/hybrid-chat", {"include_own_orders": True}),
        ("USR_SELL_01", "seller", "/api/v1/seller/hybrid-chat", {"include_own_products": True}),
        ("USR_SUPP_01", "support", "/api/v1/support/hybrid-chat", {"order_id": "ORD-1001", "include_support_tickets": True}),
        ("USR_OPER_01", "operations", "/api/v1/operations/hybrid-chat", {"order_id": "ORD-1001", "include_inventory_overview": True}),
        ("USR_ADMN_01", "admin", "/api/v1/admin/hybrid-chat", {"include_system_analytics": True}),
    ],
)
def test_all_five_roles_route_and_forward_jwt(client, user_id, role, expected_path, expected_body_keys):
    headers, raw_token = _auth_header(user_id, role)

    def fake_handler(method, url, hdrs, json, params):
        return httpx.Response(200, json={
            "question": json["question"],
            "answer": f"Response for {role}",
            "role": role,
            "session_id": "sess-uuid-1234",
            "sources": ["doc-1"],
            "found_context": True,
            "retrieval_time": 0.31,
            "generation_time": 0.90,
            "response_time": 1.21,
        })

    MockHttpxClient.handler = fake_handler
    res = client.post(
        "/api/v1/ai/chat",
        headers=headers,
        json={
            "question": "Give me my insights",
            "session_id": "sess-uuid-1234",
            "order_id": "ORD-1001",
            # Attempted frontend role spoofing must be ignored
            "context": {"active_role": "ADMIN"},
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["role"] == role
    assert data["session_id"] == "sess-uuid-1234"
    assert data["answer"] == f"Response for {role}"
    assert data["response_time"] == 1.21

    call = MockHttpxClient.recorded_calls[0]
    assert call["url"] == f"http://phase2-mock.local{expected_path}"
    assert call["headers"]["Authorization"] == f"Bearer {raw_token}"
    assert call["headers"]["Content-Type"] == "application/json"
    assert call["json"]["question"] == "Give me my insights"
    assert call["json"]["session_id"] == "sess-uuid-1234"
    for k, v in expected_body_keys.items():
        assert call["json"][k] == v


def test_session_creation_and_continuation(client):
    headers, _ = _auth_header("USR_CUST_01", "customer")
    turn_counter = {"n": 0}

    def fake_handler(method, url, hdrs, json, params):
        turn_counter["n"] += 1
        if turn_counter["n"] == 1:
            assert json["session_id"] is None
            return httpx.Response(200, json={
                "question": json["question"],
                "answer": "First reply",
                "role": "customer",
                "session_id": "new-session-abc",
                "sources": [],
                "found_context": False,
            })
        assert json["session_id"] == "new-session-abc"
        return httpx.Response(200, json={
            "question": json["question"],
            "answer": "Continued reply",
            "role": "customer",
            "session_id": "new-session-abc",
            "sources": [],
            "found_context": True,
        })

    MockHttpxClient.handler = fake_handler
    r1 = client.post("/api/v1/ai/chat", headers=headers, json={"question": "Hello"})
    assert r1.status_code == 200
    sid = r1.json()["session_id"]
    assert sid == "new-session-abc"

    r2 = client.post("/api/v1/ai/chat", headers=headers, json={"question": "Follow up", "session_id": sid})
    assert r2.status_code == 200
    assert r2.json()["answer"] == "Continued reply"


# =====================================================================
# 3. SECURITY: ROLE MISMATCH, EXPIRED TOKEN & SERVICE ERRORS
# =====================================================================

def test_unknown_role_rejected_with_403(client):
    headers, _ = _auth_header("USR_BADROLE", "unknown_role")
    res = client.post("/api/v1/ai/chat", headers=headers, json={"question": "Hello"})
    assert res.status_code == 403
    assert len(MockHttpxClient.recorded_calls) == 0


def test_expired_and_invalid_tokens_return_401_not_guest(client):
    expired_headers, _ = _auth_header("USR_CUST_01", "customer", expired=True)
    res_exp = client.post("/api/v1/ai/chat", headers=expired_headers, json={"question": "Where is my order?"})
    assert res_exp.status_code == 401
    assert len(MockHttpxClient.recorded_calls) == 0

    res_bad = client.post(
        "/api/v1/ai/chat",
        headers={"Authorization": "Bearer tampered.jwt.token"},
        json={"question": "Hello"},
    )
    assert res_bad.status_code == 401
    assert len(MockHttpxClient.recorded_calls) == 0


def test_inactive_user_rejected_with_403(client):
    headers, _ = _auth_header("USR_INACT", "customer")
    res = client.post("/api/v1/ai/chat", headers=headers, json={"question": "Hello"})
    assert res.status_code == 403


@pytest.mark.parametrize("upstream_status,expected_status", [(401, 401), (403, 403), (400, 400), (500, 500), (503, 503)])
def test_upstream_error_mapping(client, upstream_status, expected_status):
    headers, _ = _auth_header("USR_CUST_01", "customer")
    MockHttpxClient.handler = lambda *a, **kw: httpx.Response(
        upstream_status,
        json={"detail": f"Upstream secret http://internal-db error {upstream_status}"},
    )
    res = client.post("/api/v1/ai/chat", headers=headers, json={"question": "Test"})
    assert res.status_code == expected_status
    detail = res.json()["detail"]
    assert "http://" not in detail


def test_service_unavailable_on_timeout_and_connect_error(client):
    headers, _ = _auth_header("USR_CUST_01", "customer")

    def timeout_handler(*args, **kwargs):
        raise httpx.TimeoutException("timed out")

    MockHttpxClient.handler = timeout_handler
    res_to = client.post("/api/v1/ai/chat", headers=headers, json={"question": "Test"})
    assert res_to.status_code == 503

    def conn_handler(*args, **kwargs):
        raise httpx.ConnectError("connection refused")

    MockHttpxClient.handler = conn_handler
    res_conn = client.post("/api/v1/ai/chat", headers=headers, json={"question": "Test"})
    assert res_conn.status_code == 503


# =====================================================================
# 4. CONVERSATION MEMORY ENDPOINTS
# =====================================================================

def test_conversation_memory_endpoints_require_auth_and_forward_jwt(client):
    # Guest access must be denied
    assert client.get("/api/v1/ai/conversations").status_code == 401
    assert client.get("/api/v1/ai/conversations/sess-1/messages").status_code == 401
    assert client.patch("/api/v1/ai/conversations/sess-1", json={"title": "New"}).status_code == 401
    assert client.post("/api/v1/ai/conversations/sess-1/archive").status_code == 401

    headers, raw_token = _auth_header("USR_SELL_01", "seller")

    def conv_handler(method, url, hdrs, json, params):
        assert hdrs["Authorization"] == f"Bearer {raw_token}"
        if url.endswith("/api/v1/conversations"):
            return httpx.Response(200, json={"sessions": [{"id": "sess-1", "title": "Inventory Chat"}]})
        if url.endswith("/api/v1/conversations/sess-1/messages"):
            return httpx.Response(200, json={"messages": [{"message_type": "user", "content": "Stock?"}]})
        if method == "PATCH" and url.endswith("/api/v1/conversations/sess-1"):
            return httpx.Response(200, json={"id": "sess-1", "title": json["title"]})
        if method == "POST" and url.endswith("/api/v1/conversations/sess-1/archive"):
            return httpx.Response(200, json={"message": "Conversation archived successfully"})
        return httpx.Response(404, json={"detail": "Not found"})

    MockHttpxClient.handler = conv_handler

    r_list = client.get("/api/v1/ai/conversations", headers=headers)
    assert r_list.status_code == 200
    assert r_list.json()["sessions"][0]["id"] == "sess-1"

    r_msgs = client.get("/api/v1/ai/conversations/sess-1/messages", headers=headers)
    assert r_msgs.status_code == 200
    assert r_msgs.json()["messages"][0]["message_type"] == "user"
    assert r_msgs.json()["messages"][0]["content"] == "Stock?"

    r_ren = client.patch("/api/v1/ai/conversations/sess-1", headers=headers, json={"title": "Renamed Chat"})
    assert r_ren.status_code == 200
    assert r_ren.json()["title"] == "Renamed Chat"

    r_arch = client.post("/api/v1/ai/conversations/sess-1/archive", headers=headers)
    assert r_arch.status_code == 200
    assert "archived" in r_arch.json()["message"].lower()


def test_conversation_rejects_cross_user_upstream_403_and_bad_session_id(client):
    headers, _ = _auth_header("USR_CUST_01", "customer")
    res_bad_id = client.get("/api/v1/ai/conversations/bad$id!/messages", headers=headers)
    assert res_bad_id.status_code == 400

    MockHttpxClient.handler = lambda *a, **kw: httpx.Response(403, json={"detail": "Forbidden"})
    res_cross = client.get("/api/v1/ai/conversations/other-user-session/messages", headers=headers)
    assert res_cross.status_code == 403


# =====================================================================
# 5. ADMIN CONNECTIVITY HEALTH CHECK
# =====================================================================

def test_phase2_health_admin_only_and_non_blocking(client):
    cust_headers, _ = _auth_header("USR_CUST_01", "customer")
    assert client.get("/api/v1/ai/health", headers=cust_headers).status_code == 403

    admin_headers, raw_token = _auth_header("USR_ADMN_01", "admin")

    def health_handler(method, url, hdrs, json, params):
        if url.endswith("/health"):
            return httpx.Response(200, json={"status": "healthy"})
        if url.endswith("/auth/test"):
            assert hdrs["Authorization"] == f"Bearer {raw_token}"
            return httpx.Response(404, json={"detail": "Optional diagnostic missing"})
        return httpx.Response(404)

    MockHttpxClient.handler = health_handler
    res = client.get("/api/v1/ai/health", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["reachable"] is True
    assert data["health"]["status"] == "healthy"
    assert data["auth_test"]["ok"] is False


# =====================================================================
# 6. SELLER AI ENDPOINTS CONSOLIDATED ON PHASE 2 + RETAINED COPILOT
# =====================================================================

def test_seller_advisor_routes_through_phase2_and_enforces_isolation(client):
    seller_headers, raw_token = _auth_header("USR_SELL_01", "seller")
    cust_headers, _ = _auth_header("USR_CUST_01", "customer")
    admin_headers, admin_token = _auth_header("USR_ADMN_01", "admin")

    # Cross-seller, suspended storefront, and role isolation checks
    assert client.post("/api/v1/ai/seller-advisor", headers=cust_headers, json={"seller_id": "SEL_01", "question": "Sales?"}).status_code == 403
    assert client.post("/api/v1/ai/seller-advisor", headers=seller_headers, json={"seller_id": "SEL_02", "question": "Sales?"}).status_code == 403
    assert client.post("/api/v1/ai/seller-advisor", headers=seller_headers, json={"seller_id": "SEL_01_SUSP", "question": "Sales?"}).status_code == 403
    assert client.post("/api/v1/ai/seller-advisor", headers=admin_headers, json={"seller_id": "SEL_MISSING", "question": "Sales?"}).status_code == 404

    def advisor_handler(method, url, hdrs, json, params):
        if url.endswith("/api/v1/seller/hybrid-chat"):
            assert hdrs["Authorization"] == f"Bearer {raw_token}"
            assert not json["question"].startswith("[Store")
            return httpx.Response(200, json={
                "question": json["question"],
                "answer": f"Grounded advisor insight for {json.get('seller_id')}.",
                "role": "seller",
                "session_id": "sess-adv-1",
                "sources": [{"type": "structured_data", "source": "Authorized application database"}],
                "found_context": True,
            })
        assert url.endswith("/api/v1/admin/hybrid-chat")
        assert hdrs["Authorization"] == f"Bearer {admin_token}"
        assert not json["question"].startswith("[Store")
        assert json.get("seller_id") == "SEL_02"
        return httpx.Response(200, json={
            "question": json["question"],
            "answer": "Admin overview with verified store telemetry.",
            "role": "admin",
            "session_id": "sess-adm-1",
            "sources": [],
            "found_context": True,
        })

    MockHttpxClient.handler = advisor_handler

    # Multi-storefront seller queries second owned storefront SEL_01B and gets ONLY SEL_01B SQL metrics
    res_seller_b = client.post("/api/v1/ai/seller-advisor", headers=seller_headers, json={"seller_id": "SEL_01B", "question": "How is my second store performing?"})
    assert res_seller_b.status_code == 200
    body_b = res_seller_b.json()
    assert body_b["seller_id"] == "SEL_01B"
    assert body_b["store_name"] == "Store One B"
    assert body_b["verified_metrics"]["total_orders"] == 2
    assert body_b["verified_metrics"]["gross_revenue"] == 1800.0
    assert body_b["verified_metrics"]["low_stock_count"] == 1
    assert MockHttpxClient.recorded_calls[-1]["json"]["seller_id"] == "SEL_01B"

    # Admin query for SEL_02 uses SQL-scoped SEL_02 metrics and structured seller_id (no [Store] prompt prefix)
    res_admin = client.post("/api/v1/ai/seller-advisor", headers=admin_headers, json={"seller_id": "SEL_02", "question": "Store summary"})
    assert res_admin.status_code == 200
    admin_body = res_admin.json()
    assert admin_body["seller_id"] == "SEL_02"
    assert admin_body["verified_metrics"]["total_orders"] == 1
    assert admin_body["verified_metrics"]["gross_revenue"] == 5000.0


def test_rag_query_routes_through_phase2_and_enforces_isolation(client):
    seller_headers, raw_token = _auth_header("USR_SELL_01", "seller")
    cust_headers, _ = _auth_header("USR_CUST_01", "customer")

    assert client.post("/api/v1/ai/rag/query", headers=cust_headers, json={"seller_id": "SEL_01", "query": "SLA?"}).status_code == 403
    assert client.post("/api/v1/ai/rag/query", headers=seller_headers, json={"seller_id": "SEL_02", "query": "SLA?"}).status_code == 403
    assert client.post("/api/v1/ai/rag/query", headers=seller_headers, json={"seller_id": "SEL_01_SUSP", "query": "SLA?"}).status_code == 403

    MockHttpxClient.handler = lambda m, url, hdrs, j, p: httpx.Response(200, json={
        "question": j["question"],
        "answer": "Dispatch before 3 PM IST per Seller SLA.",
        "role": "seller",
        "session_id": "sess-rag-1",
        "sources": [{"type": "document", "source": "seller_sla.pdf", "page": 2}],
        "found_context": True,
    })

    # Query second storefront SEL_01B -> retrieves ONLY SEL_01B ProductKnowledge + Phase 2 sources
    res = client.post("/api/v1/ai/rag/query", headers=seller_headers, json={"seller_id": "SEL_01B", "query": "honey storage"})
    assert res.status_code == 200
    data = res.json()
    assert data["seller_id"] == "SEL_01B"
    assert "Dispatch before 3 PM IST" in data["response"]
    joined_ctx = "\n".join(data["retrieved_context"])
    assert "Honey Storage Guide" in joined_ctx
    assert "Tea Return Policy" not in joined_ctx
    assert "Sneaker Warranty" not in joined_ctx
    assert "seller_sla.pdf (Page 2)" in data["retrieved_context"]
    assert MockHttpxClient.recorded_calls[-1]["url"] == "http://phase2-mock.local/api/v1/seller/hybrid-chat"
    assert MockHttpxClient.recorded_calls[-1]["json"]["seller_id"] == "SEL_01B"
    assert MockHttpxClient.recorded_calls[-1]["headers"]["Authorization"] == f"Bearer {raw_token}"


def test_generate_listing_requires_seller_or_admin_auth(client):
    # Unauthenticated guest -> 401
    assert client.post("/api/v1/ai/generate-listing", json={"seed_text": "Organic Mango Pickle 500g"}).status_code == 401

    # Non-seller roles -> 403
    for uid, role in [("USR_CUST_01", "customer"), ("USR_SUPP_01", "support"), ("USR_OPER_01", "operations")]:
        hdrs, _ = _auth_header(uid, role)
        assert client.post("/api/v1/ai/generate-listing", headers=hdrs, json={"seed_text": "Mango Pickle"}).status_code == 403

    # Approved seller -> 200
    seller_hdrs, _ = _auth_header("USR_SELL_01", "seller")
    res = client.post("/api/v1/ai/generate-listing", headers=seller_hdrs, json={"seed_text": "Organic Mango Pickle 500g", "category_name": "Grocery"})
    assert res.status_code == 200
    data = res.json()
    assert "title" in data
    assert "description" in data
    assert isinstance(data["seo_tags"], list)
    assert isinstance(data["key_highlights"], list)
    assert data["suggested_price"] > 0

    # Admin -> 200
    admin_hdrs, _ = _auth_header("USR_ADMN_01", "admin")
    assert client.post("/api/v1/ai/generate-listing", headers=admin_hdrs, json={"seed_text": "Brass Lamp"}).status_code == 200


def test_deprecated_shopping_assistant_queries_real_db_and_enforces_token(client):
    # Expired token must return 401
    exp_hdrs, _ = _auth_header("USR_CUST_01", "customer", expired=True)
    assert client.post("/api/v1/ai/shopping-assistant", headers=exp_hdrs, json={"user_query": "tea"}).status_code == 401

    # Real SQL query returns matching in-stock product within budget
    res = client.post("/api/v1/ai/shopping-assistant", json={"user_query": "Find masala tea", "budget": 500.0})
    assert res.status_code == 200
    assert res.headers.get("X-Deprecated") == "true"
    data = res.json()
    assert data["deprecated"] is True
    assert len(data["recommended_products"]) == 1
    assert data["recommended_products"][0]["product_id"] == "PROD_01"
    assert data["recommended_products"][0]["price"] == 350.0

    # Over-budget query returns honest empty list
    res_empty = client.post("/api/v1/ai/shopping-assistant", json={"user_query": "sneakers", "budget": 500.0})
    assert res_empty.status_code == 200
    assert res_empty.json()["recommended_products"] == []
