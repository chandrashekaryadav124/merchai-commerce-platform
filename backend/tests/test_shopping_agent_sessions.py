import json
import os
import sys
import uuid
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import settings
from app.core.security import create_access_token
from app.db.session import Base, get_db
from app.main import app
from app.models.customer_account import CustomerProfile, CustomerReview, ReviewText
from app.models.orders import Order, OrderItem
from app.models.products import Product
from app.models.sellers import Seller, SellerProduct
from app.models.users import AppUser
from app.shopping_agent.session_store import clear_session_store

engine_sess = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine_sess)


@pytest.fixture(scope="module")
def seeded_sess_db():
    Base.metadata.create_all(bind=engine_sess)
    db = TestingSessionLocal()
    try:
        db.add_all([
            AppUser(user_id="SESS_C1", full_name="Alice Session", email="alice_s@sa.local", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="SESS_C2", full_name="Bob Session", email="bob_s@sa.local", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="SESS_SELL", full_name="Seller Sam", email="sell_s@sa.local", password_hash="h", role="seller", is_active=True),
            Seller(seller_id="SELL_SA_1", user_id="SESS_SELL", store_name="Galaxy Store", store_type="Electronics", approval_status="approved"),
            Product(
                product_id="PRD-SESS-01",
                product_name="Samsung Galaxy S24 Smartphone",
                category="Smartphones",
                brand="Samsung",
                description="AMOLED 5G phone",
                price=59999.0,
                rating_average=4.7,
                rating_count=10,
                stock_quantity=12,
            ),
            SellerProduct(
                seller_id="SELL_SA_1",
                product_id="PRD-SESS-01",
                sku="SAM-S24-SESS",
                selling_price=59999.0,
                discount_price=54999.0,
                stock_quantity=12,
                listing_status="active",
            ),
            CustomerProfile(customer_id="SESS_C1", app_user_id="SESS_C1", loyalty_tier="Gold", customer_segment="Tech", average_order_value=50000.0),
            CustomerProfile(customer_id="SESS_C2", app_user_id="SESS_C2", loyalty_tier="Bronze", customer_segment="Budget", average_order_value=5000.0),
            Order(order_id="ORD-SESS-01", customer_id="SESS_C1", order_status="Delivered", final_amount=54999.0),
            OrderItem(order_item_id="OI-SESS-01", order_id="ORD-SESS-01", product_id="PRD-SESS-01", quantity=1, unit_price=54999.0),
            CustomerReview(review_id="REV-SESS-01", order_id="ORD-SESS-01", customer_id="SESS_C1", product_id="PRD-SESS-01", rating=2, review_sentiment="negative", verified_purchase=True),
            ReviewText(review_id="REV-SESS-01", order_id="ORD-SESS-01", customer_id="SESS_C1", product_id="PRD-SESS-01", rating=2, review_title="Battery drain", review_text="Battery drains a bit fast under heavy gaming.", review_sentiment="negative", verified_purchase=True),
        ])
        db.commit()
    finally:
        db.close()

    yield

    Base.metadata.drop_all(bind=engine_sess)


@pytest.fixture
def sess_client(seeded_sess_db, monkeypatch):
    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    clear_session_store()
    monkeypatch.setattr(settings, "SHOPPING_AGENT_ENABLED", True)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_session_key")
    monkeypatch.setattr(settings, "PHASE2_RAG_BASE_URL", "http://phase2-mock.local")
    with TestClient(app) as c:
        yield c
    clear_session_store()
    app.dependency_overrides.clear()


def _auth_header(user_id: str, role: str = "customer") -> dict:
    tok = create_access_token(subject=user_id, role=role)
    return {"Authorization": f"Bearer {tok}"}


def _install_deterministic_groq(monkeypatch):
    from langchain_groq import ChatGroq

    def fake_invoke(self, messages, **kwargs):
        sys_msg = str(messages[0].content)
        human_msg = str(messages[-1].content)
        if "Intent Detection" in sys_msg:
            low = json.loads(human_msg)["message"].lower()
            if "policy" in low or "order" in low or "cancel" in low or "return" in low or "delivery" in low:
                return SimpleNamespace(content=json.dumps({"intent": "policy_and_orders_rag"}))
            if "dislike" in low or "review" in low:
                return SimpleNamespace(content=json.dumps({"intent": "review_analysis"}))
            if "preferences" in low:
                return SimpleNamespace(content=json.dumps({"intent": "personalized_recommendation"}))
            return SimpleNamespace(content=json.dumps({"intent": "product_search", "keywords": "Samsung"}))
        return SimpleNamespace(content="Grounded Shopping Agent response.")

    monkeypatch.setattr(ChatGroq, "invoke", fake_invoke)


def _install_phase2_mock(monkeypatch):
    """Simulates Phase 2 Supabase conversation ownership and session generation."""
    state = {
        "calls": [],
        "sessions": {},  # rag_uuid -> owner_user_id (from JWT)
    }

    def _user_from_headers(headers: dict) -> str:
        from app.core.security import decode_token

        auth = (headers or {}).get("Authorization", "")
        token = auth.replace("Bearer ", "").strip()
        payload = decode_token(token)
        return str(payload["sub"])

    class MockPhase2Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def request(self, method, url, headers=None, json=None, params=None):
            user_id = _user_from_headers(headers)
            req_sid = (json or {}).get("session_id")
            state["calls"].append({"user_id": user_id, "url": url, "session_id": req_sid, "question": (json or {}).get("question")})

            if req_sid is not None:
                owner = state["sessions"].get(req_sid)
                if owner is None or owner != user_id:
                    return httpx.Response(
                        403,
                        json={"detail": "Conversation session not found or not owned by this user."},
                    )
                active_sid = req_sid
            else:
                active_sid = str(uuid.uuid4())
                state["sessions"][active_sid] = user_id

            return httpx.Response(
                200,
                json={
                    "question": json["question"],
                    "answer": f"Policy RAG answer for {user_id}",
                    "role": "customer",
                    "session_id": active_sid,
                    "sources": [{"source": "customer_policies.pdf", "page": 1}],
                    "found_context": True,
                },
            )

    monkeypatch.setattr("app.services.phase2_rag_service.httpx.Client", MockPhase2Client)
    return state


def test_1_initial_catalog_search(sess_client, monkeypatch):
    _install_deterministic_groq(monkeypatch)
    p2 = _install_phase2_mock(monkeypatch)

    resp = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "Find Samsung smartphones"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert uuid.UUID(data["session_id"])
    assert data["rag_session_id"] is None
    assert p2["calls"] == []
    assert len(data["products"]) == 1


def test_2_initial_policy_query(sess_client, monkeypatch):
    _install_deterministic_groq(monkeypatch)
    p2 = _install_phase2_mock(monkeypatch)

    resp = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "What is the return policy?"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert uuid.UUID(data["session_id"])
    assert data["rag_session_id"] is not None
    assert uuid.UUID(data["rag_session_id"])
    assert data["session_id"] != data["rag_session_id"]
    assert len(p2["calls"]) == 1
    assert p2["calls"][0]["session_id"] is None
    assert p2["calls"][0]["user_id"] == "SESS_C1"


def test_3_catalog_search_followed_by_policy_query(sess_client, monkeypatch):
    _install_deterministic_groq(monkeypatch)
    p2 = _install_phase2_mock(monkeypatch)

    # Turn 1: catalog search
    t1 = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "Show me Samsung smartphones"},
    )
    assert t1.status_code == 200
    d1 = t1.json()
    sa_sid = d1["session_id"]
    assert d1["rag_session_id"] is None
    assert p2["calls"] == []

    # Turn 2: switch to policy query carrying only Shopping Agent session_id
    t2 = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "What is the return policy?", "session_id": sa_sid, "rag_session_id": None},
    )
    assert t2.status_code == 200
    d2 = t2.json()
    assert d2["session_id"] == sa_sid
    assert d2["rag_session_id"] is not None
    assert d2["rag_session_id"] != sa_sid
    assert len(p2["calls"]) == 1
    assert p2["calls"][0]["session_id"] is None  # Never forwarded catalog UUID to Phase 2

    # Turn 3: follow-up catalog review query preserves continuity AND preserves rag_session_id
    t3 = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={
            "message": "What do customers dislike about it?",
            "session_id": d2["session_id"],
            "rag_session_id": d2["rag_session_id"],
        },
    )
    assert t3.status_code == 200
    d3 = t3.json()
    assert d3["session_id"] == sa_sid
    assert d3["rag_session_id"] == d2["rag_session_id"]
    assert d3["review_analysis"]["found"] is True
    assert d3["review_analysis"]["product_id"] == "PRD-SESS-01"


def test_4_policy_query_followed_by_catalog_search(sess_client, monkeypatch):
    _install_deterministic_groq(monkeypatch)
    p2 = _install_phase2_mock(monkeypatch)

    t1 = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "Explain the delivery policy."},
    )
    assert t1.status_code == 200
    d1 = t1.json()
    sa_sid, rag_sid = d1["session_id"], d1["rag_session_id"]
    assert rag_sid is not None

    t2 = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "Find Samsung smartphones", "session_id": sa_sid, "rag_session_id": rag_sid},
    )
    assert t2.status_code == 200
    d2 = t2.json()
    assert d2["session_id"] == sa_sid
    assert d2["rag_session_id"] == rag_sid
    assert len(p2["calls"]) == 1  # Catalog turn did not call Phase 2


def test_5_two_consecutive_policy_queries(sess_client, monkeypatch):
    _install_deterministic_groq(monkeypatch)
    p2 = _install_phase2_mock(monkeypatch)

    t1 = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "What is the return policy?"},
    )
    assert t1.status_code == 200
    d1 = t1.json()
    sa_sid, rag_sid = d1["session_id"], d1["rag_session_id"]

    t2 = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={
            "message": "Explain the cancellation policy.",
            "session_id": sa_sid,
            "rag_session_id": rag_sid,
        },
    )
    assert t2.status_code == 200
    d2 = t2.json()
    assert d2["session_id"] == sa_sid
    assert d2["rag_session_id"] == rag_sid
    assert [c["session_id"] for c in p2["calls"]] == [None, rag_sid]


def test_6_new_conversation_resets_both_sessions(sess_client, monkeypatch):
    _install_deterministic_groq(monkeypatch)
    p2 = _install_phase2_mock(monkeypatch)

    t1 = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "What is the return policy?"},
    )
    assert t1.status_code == 200
    d1 = t1.json()

    # Explicit new_conversation=True ignores prior session_id and rag_session_id
    t2 = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={
            "message": "What is the delivery policy?",
            "session_id": d1["session_id"],
            "rag_session_id": d1["rag_session_id"],
            "new_conversation": True,
        },
    )
    assert t2.status_code == 200
    d2 = t2.json()
    assert d2["session_id"] != d1["session_id"]
    assert d2["rag_session_id"] is not None
    assert d2["rag_session_id"] != d1["rag_session_id"]
    assert [c["session_id"] for c in p2["calls"]] == [None, None]


def test_7_invalid_rag_session_id_rejected(sess_client, monkeypatch):
    _install_deterministic_groq(monkeypatch)
    p2 = _install_phase2_mock(monkeypatch)

    # 1) Malformed non-UUID rag_session_id rejected by schema validation (422)
    bad_fmt = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "What is the return policy?", "rag_session_id": "not-a-valid-uuid"},
    )
    assert bad_fmt.status_code == 422

    # 2) Passing a catalog-only session_id as rag_session_id is blocked (400) and never sent to Phase 2
    t_cat = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "Show me Samsung smartphones"},
    )
    cat_sid = t_cat.json()["session_id"]
    mixed = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "What is the return policy?", "session_id": cat_sid, "rag_session_id": cat_sid},
    )
    assert mixed.status_code == 400
    assert p2["calls"] == []

    # 3) Syntactically valid UUID unknown to Phase 2 is forwarded & rejected cleanly by Phase 2 (403)
    unknown_uuid = str(uuid.uuid4())
    unknown = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "What is the return policy?", "rag_session_id": unknown_uuid},
    )
    assert unknown.status_code == 403
    assert len(p2["calls"]) == 1


def test_8_cross_customer_session_and_context_isolation(sess_client, monkeypatch):
    _install_deterministic_groq(monkeypatch)
    p2 = _install_phase2_mock(monkeypatch)

    # Customer 1 establishes a Shopping Agent session + Phase 2 RAG session
    c1_turn = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C1"),
        json={"message": "What is the return policy?"},
    )
    assert c1_turn.status_code == 200
    c1_sa_sid = c1_turn.json()["session_id"]
    c1_rag_sid = c1_turn.json()["rag_session_id"]

    # Customer 2 attempting to reuse Customer 1's Shopping Agent session_id -> 403
    hijack_sa = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C2"),
        json={"message": "Show me Samsung smartphones", "session_id": c1_sa_sid},
    )
    assert hijack_sa.status_code == 403

    # Customer 2 attempting to reuse Customer 1's rag_session_id (even on a catalog turn) -> 403
    hijack_rag_on_catalog = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C2"),
        json={"message": "Show me Samsung smartphones", "rag_session_id": c1_rag_sid},
    )
    assert hijack_rag_on_catalog.status_code == 403

    # Customer 2 attempting to reuse an unseen Phase 2 rag_session_id owned by Customer 1 -> Phase 2 rejects with 403
    c1_only_p2_uuid = str(uuid.uuid4())
    p2["sessions"][c1_only_p2_uuid] = "SESS_C1"
    hijack_p2 = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C2"),
        json={"message": "What is the return policy?", "rag_session_id": c1_only_p2_uuid},
    )
    assert hijack_p2.status_code == 403

    # Spoofed customer_id/user_id/role inside request.context is stripped and ignored
    spoof_ctx = sess_client.post(
        "/api/v1/shopping-agent/chat",
        headers=_auth_header("SESS_C2"),
        json={
            "message": "Recommend products based on my preferences.",
            "context": {
                "customer_id": "SESS_C1",
                "user_id": "SESS_C1",
                "role": "admin",
                "session_id": c1_sa_sid,
            },
        },
    )
    assert spoof_ctx.status_code == 200
    assert spoof_ctx.json()["session_id"] != c1_sa_sid
