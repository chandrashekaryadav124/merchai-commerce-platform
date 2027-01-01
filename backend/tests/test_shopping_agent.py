import json
import os
import sys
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
from app.models.products import Product, ProductImage, ProductKnowledge
from app.models.sellers import Seller, SellerProduct
from app.models.users import AppUser
from app.shopping_agent import tools as sa_tools
from app.shopping_agent.session_store import clear_session_store


@pytest.fixture(autouse=True)
def _reset_sa_sessions():
    clear_session_store()
    yield
    clear_session_store()

engine_test = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine_test)


@pytest.fixture(scope="module")
def seeded_db():
    Base.metadata.create_all(bind=engine_test)
    db = TestingSessionLocal()
    try:
        db.add_all([
            AppUser(user_id="USR_C1", full_name="Alice Customer", email="c1@sa.local", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="USR_C2", full_name="Bob Customer", email="c2@sa.local", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="USR_C3", full_name="Newbie Customer", email="c3@sa.local", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="USR_S1", full_name="Seller Sam", email="s1@sa.local", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="USR_SUP", full_name="Support Sue", email="sup@sa.local", password_hash="h", role="support", is_active=True),
            AppUser(user_id="USR_OPS", full_name="Ops Ollie", email="ops@sa.local", password_hash="h", role="operations", is_active=True),
            AppUser(user_id="USR_ADM", full_name="Admin Alex", email="adm@sa.local", password_hash="h", role="admin", is_active=True),
        ])

        db.add_all([
            Seller(seller_id="SEL_OK", user_id="USR_S1", store_name="TechBazaar Official", store_type="Electronics & Mobiles", approval_status="approved"),
            Seller(seller_id="SEL_SUSP", user_id="USR_S1", store_name="Suspended Store", store_type="Electronics & Mobiles", approval_status="suspended"),
        ])

        db.add_all([
            Product(product_id="PRD-SAM-01", product_name="Samsung Galaxy M35 Smartphone", category="Smartphones", subcategory="5G Phones", brand="Samsung", description="120Hz AMOLED smartphone with 6000mAh battery", price=22999.0, rating_average=4.5, rating_count=120, stock_quantity=15),
            Product(product_id="PRD-SAM-02", product_name="Samsung Galaxy S24 Ultra", category="Smartphones", subcategory="Flagship Phones", brand="Samsung", description="Flagship smartphone with S-Pen", price=99999.0, rating_average=4.8, rating_count=300, stock_quantity=5),
            Product(product_id="PRD-RED-01", product_name="Redmi Note 13 Smartphone", category="Smartphones", subcategory="5G Phones", brand="Xiaomi", description="Budget smartphone with fast charging", price=16999.0, rating_average=4.2, rating_count=85, stock_quantity=22),
            Product(product_id="PRD-OOS-01", product_name="Zero Stock Smartphone", category="Smartphones", brand="Samsung", price=14999.0, rating_average=4.6, rating_count=40, stock_quantity=0),
            Product(product_id="PRD-PAU-01", product_name="Paused Smartphone Listing", category="Smartphones", brand="Samsung", price=12999.0, rating_average=4.9, rating_count=90, stock_quantity=50),
            Product(product_id="PRD-LAP-01", product_name="ProBook 14 Laptop", category="Laptops", subcategory="Ultrabooks", brand="HP", description="16GB RAM lightweight laptop", price=54999.0, rating_average=4.4, rating_count=60, stock_quantity=10),
            Product(product_id="PRD-LAP-02", product_name="ThinkPad E14 Laptop", category="Laptops", subcategory="Business Laptops", brand="Lenovo", description="Durable business laptop with backlit keyboard", price=58999.0, rating_average=4.6, rating_count=75, stock_quantity=8),
        ])

        db.add_all([
            SellerProduct(seller_id="SEL_OK", product_id="PRD-SAM-01", sku="SAM-M35", selling_price=21999.0, discount_price=18999.0, stock_quantity=15, listing_status="active"),
            SellerProduct(seller_id="SEL_OK", product_id="PRD-SAM-02", sku="SAM-S24U", selling_price=99999.0, stock_quantity=5, listing_status="active"),
            SellerProduct(seller_id="SEL_OK", product_id="PRD-RED-01", sku="RED-N13", selling_price=16999.0, stock_quantity=22, listing_status="active"),
            SellerProduct(seller_id="SEL_OK", product_id="PRD-OOS-01", sku="OOS-01", selling_price=14999.0, stock_quantity=0, listing_status="active"),
            SellerProduct(seller_id="SEL_OK", product_id="PRD-PAU-01", sku="PAU-01", selling_price=12999.0, stock_quantity=50, listing_status="paused"),
            SellerProduct(seller_id="SEL_OK", product_id="PRD-LAP-01", sku="HP-PB14", selling_price=54999.0, stock_quantity=10, listing_status="active"),
            SellerProduct(seller_id="SEL_OK", product_id="PRD-LAP-02", sku="LEN-E14", selling_price=58999.0, stock_quantity=8, listing_status="active"),
        ])

        db.add_all([
            ProductImage(image_id="IMG-1G", product_id="PRD-SAM-01", image_path="https://cdn.example.com/sam-side.jpg", image_type="gallery"),
            ProductImage(image_id="IMG-1P", product_id="PRD-SAM-01", image_path="https://cdn.example.com/sam-front.jpg", image_type="primary"),
            ProductKnowledge(knowledge_id="KN-1", product_id="PRD-SAM-01", product_name="Samsung Galaxy M35 Smartphone", knowledge_type="specs", title="Display & Battery", content="6.6-inch sAMOLED 120Hz display, 6000mAh battery, Exynos processor."),
        ])

        db.add_all([
            CustomerReview(review_id="REV-1", order_id="ORD-C1", customer_id="USR_C1", product_id="PRD-SAM-01", rating=5, review_sentiment="positive", verified_purchase=True),
            ReviewText(review_id="REV-1", order_id="ORD-C1", customer_id="USR_C1", product_id="PRD-SAM-01", rating=5, review_title="Great battery life", review_text="Battery easily lasts two days and display is crisp.", review_sentiment="positive", verified_purchase=True),
            CustomerReview(review_id="REV-2", order_id="ORD-C2", customer_id="USR_C2", product_id="PRD-SAM-01", rating=2, review_sentiment="negative", verified_purchase=True),
            ReviewText(review_id="REV-2", order_id="ORD-C2", customer_id="USR_C2", product_id="PRD-SAM-01", rating=2, review_title="Heavy weight and slow charging", review_text="Phone feels bulky and charger is missing from the box.", review_sentiment="negative", verified_purchase=True),
        ])

        db.add_all([
            CustomerProfile(customer_id="USR_C1", app_user_id="USR_C1", loyalty_tier="Gold", customer_segment="Tech Enthusiast", average_order_value=20000.0),
            CustomerProfile(customer_id="USR_C2", app_user_id="USR_C2", loyalty_tier="Silver", customer_segment="Office Buyer", average_order_value=55000.0),
            Order(order_id="ORD-C1", customer_id="USR_C1", order_status="Delivered", final_amount=18999.0),
            OrderItem(order_item_id="OI-C1", order_id="ORD-C1", product_id="PRD-SAM-01", quantity=1, unit_price=18999.0),
            Order(order_id="ORD-C2", customer_id="USR_C2", order_status="Delivered", final_amount=58999.0),
            OrderItem(order_item_id="OI-C2", order_id="ORD-C2", product_id="PRD-LAP-02", quantity=1, unit_price=58999.0),
        ])

        db.commit()
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine_test)


@pytest.fixture
def client(seeded_db):
    def override_get_db():
        yield seeded_db

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _headers(user_id: str, role: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user_id, role=role)}"}


def test_search_products_tool_filters_price_rating_and_excludes_unavailable(seeded_db):
    res = sa_tools.search_products_tool(
        db=seeded_db,
        query="Show me the best smartphones under 20000",
        max_price=20000.0,
        min_rating=4.0,
        sort_by="rating",
    )
    assert res["found"] is True
    ids = [p["product_id"] for p in res["products"]]
    # PRD-SAM-01 effective discount_price is 18999 (<20000), PRD-RED-01 is 16999
    assert "PRD-SAM-01" in ids
    assert "PRD-RED-01" in ids
    # Flagship 99999, out-of-stock PRD-OOS-01, and paused PRD-PAU-01 must NOT appear
    assert "PRD-SAM-02" not in ids
    assert "PRD-OOS-01" not in ids
    assert "PRD-PAU-01" not in ids
    sam = next(p for p in res["products"] if p["product_id"] == "PRD-SAM-01")
    assert sam["effective_price"] == 18999.0
    assert sam["image_url"] == "https://cdn.example.com/sam-front.jpg"


def test_get_product_details_tool_returns_full_info_and_marks_unavailable(seeded_db):
    ok = sa_tools.get_product_details_tool(db=seeded_db, product_id="PRD-SAM-01")
    assert ok["found"] is True
    assert ok["unavailable_reason"] is None
    assert ok["product"]["store_name"] == "TechBazaar Official"
    assert ok["product"]["effective_price"] == 18999.0
    assert len(ok["product"]["knowledge_entries"]) == 1

    paused = sa_tools.get_product_details_tool(db=seeded_db, product_id="PRD-PAU-01")
    assert paused["found"] is True
    assert paused["product"]["is_available"] is False
    assert "paused" in paused["unavailable_reason"].lower()


def test_analyze_product_reviews_tool_uses_real_records_without_fabrication(seeded_db):
    rev = sa_tools.analyze_product_reviews_tool(db=seeded_db, product_id="PRD-SAM-01")
    assert rev["found"] is True
    assert rev["total_reviews"] == 2
    assert rev["average_rating"] == 3.5
    assert rev["sentiment_breakdown"] == {"positive": 1, "neutral": 0, "negative": 1}
    assert any("bulky" in s["text"].lower() or "charger" in s["text"].lower() for s in rev["sample_negative_reviews"])

    no_rev = sa_tools.analyze_product_reviews_tool(db=seeded_db, product_id="PRD-LAP-01")
    assert no_rev["found"] is True
    assert no_rev["total_reviews"] == 0
    assert no_rev["sample_negative_reviews"] == []


def test_compare_products_tool_returns_structured_comparison(seeded_db):
    comp = sa_tools.compare_products_tool(db=seeded_db, product_ids=["PRD-LAP-01", "PRD-LAP-02"])
    assert comp["found"] is True
    assert len(comp["comparison_table"]) == 2
    assert comp["highlights"]["lowest_price_product"] == "ProBook 14 Laptop"
    assert comp["highlights"]["highest_rated_product"] == "ThinkPad E14 Laptop"


def test_customer_preferences_tool_enforces_user_isolation(seeded_db):
    c1 = seeded_db.query(AppUser).filter(AppUser.user_id == "USR_C1").first()
    c2 = seeded_db.query(AppUser).filter(AppUser.user_id == "USR_C2").first()
    c3 = seeded_db.query(AppUser).filter(AppUser.user_id == "USR_C3").first()
    seller = seeded_db.query(AppUser).filter(AppUser.user_id == "USR_S1").first()

    p1 = sa_tools.get_customer_preferences_tool(seeded_db, c1)
    assert p1["available"] is True
    assert "Smartphones" in p1["preferred_categories"]
    assert "Laptops" not in p1["preferred_categories"]
    assert "PRD-LAP-02" not in p1["recent_purchased_product_ids"]

    p2 = sa_tools.get_customer_preferences_tool(seeded_db, c2)
    assert p2["available"] is True
    assert "Laptops" in p2["preferred_categories"]
    assert "Smartphones" not in p2["preferred_categories"]

    p3 = sa_tools.get_customer_preferences_tool(seeded_db, c3)
    assert p3["available"] is False

    # Non-customers and guests cannot read customer preferences
    assert sa_tools.get_customer_preferences_tool(seeded_db, seller)["available"] is False
    assert sa_tools.get_customer_preferences_tool(seeded_db, None)["available"] is False


def test_rag_delegation_forwards_jwt_and_handles_outage(seeded_db, monkeypatch):
    c1 = seeded_db.query(AppUser).filter(AppUser.user_id == "USR_C1").first()
    monkeypatch.setattr(settings, "PHASE2_RAG_BASE_URL", "http://phase2-mock.local")
    recorded = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def request(self, method, url, headers=None, json=None, params=None):
            recorded.append((method, url, headers, json))
            return httpx.Response(
                200,
                json={
                    "question": json["question"],
                    "answer": "Returns are accepted within 7 days for eligible items.",
                    "role": "customer",
                    "session_id": "rag-sess-001",
                    "sources": [{"source": "return_policy.md", "page": 1}],
                    "found_context": True,
                },
            )

    monkeypatch.setattr("app.services.phase2_rag_service.httpx.Client", FakeClient)
    rag_res = sa_tools.query_policy_and_orders_rag_tool(
        question="What is the return policy?",
        current_user=c1,
        token="customer-jwt-token",
        session_id="rag-sess-001",
    )
    assert rag_res["ok"] is True
    assert "7 days" in rag_res["answer"]
    assert recorded[0][1] == "http://phase2-mock.local/api/v1/hybrid-chat"
    assert recorded[0][2]["Authorization"] == "Bearer customer-jwt-token"

    # Simulate Phase 2 outage -> graceful degraded tool output
    class DownClient(FakeClient):
        def request(self, method, url, headers=None, json=None, params=None):
            raise httpx.ConnectError("Phase 2 down")

    monkeypatch.setattr("app.services.phase2_rag_service.httpx.Client", DownClient)
    down_res = sa_tools.query_policy_and_orders_rag_tool("Explain delivery policy", c1, "customer-jwt-token")
    assert down_res["ok"] is False
    assert "unavailable" in down_res["error"].lower()


def test_endpoint_feature_flag_and_missing_groq_key(client, monkeypatch):
    h = _headers("USR_C1", "customer")

    # Disabled flag -> 503 without invoking agent
    monkeypatch.setattr(settings, "SHOPPING_AGENT_ENABLED", False)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_valid_looking_key")
    res_disabled = client.post("/api/v1/shopping-agent/chat", headers=h, json={"message": "Find Samsung phones"})
    assert res_disabled.status_code == 503
    assert "disabled" in res_disabled.json()["detail"].lower()

    # Enabled flag + missing Groq key -> 503 without exposing secrets
    monkeypatch.setattr(settings, "SHOPPING_AGENT_ENABLED", True)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    res_no_key = client.post("/api/v1/shopping-agent/chat", headers=h, json={"message": "Find Samsung phones"})
    assert res_no_key.status_code == 503
    assert "groq api key" in res_no_key.json()["detail"].lower()


def test_endpoint_auth_rbac_and_validation(client, monkeypatch):
    monkeypatch.setattr(settings, "SHOPPING_AGENT_ENABLED", True)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_valid_looking_key")

    # Unauthenticated & invalid token -> 401
    assert client.post("/api/v1/shopping-agent/chat", json={"message": "hello"}).status_code == 401
    assert client.post(
        "/api/v1/shopping-agent/chat",
        headers={"Authorization": "Bearer invalid.jwt.token"},
        json={"message": "hello"},
    ).status_code == 401

    # Non-customer roles -> 403
    for uid, role in [("USR_S1", "seller"), ("USR_SUP", "support"), ("USR_OPS", "operations"), ("USR_ADM", "admin")]:
        res = client.post("/api/v1/shopping-agent/chat", headers=_headers(uid, role), json={"message": "hello"})
        assert res.status_code == 403

    # Invalid request payloads -> 422
    h = _headers("USR_C1", "customer")
    assert client.post("/api/v1/shopping-agent/chat", headers=h, json={"message": "   "}).status_code == 422
    assert client.post("/api/v1/shopping-agent/chat", headers=h, json={"message": "hi", "session_id": "../bad"}).status_code == 422


@pytest.mark.parametrize(
    "message,mock_intent_json,expected_intent,expected_tool",
    [
        (
            "Show me the best smartphones under 20000.",
            {"intent": "product_search", "keywords": "smartphones", "max_price": 20000, "min_rating": 4.0},
            "product_search",
            "search_products_tool",
        ),
        (
            "What do customers dislike about PRD-SAM-01?",
            {"intent": "review_analysis", "product_ids": ["PRD-SAM-01"]},
            "review_analysis",
            "analyze_product_reviews_tool",
        ),
        (
            "Compare PRD-LAP-01 and PRD-LAP-02",
            {"intent": "product_comparison", "product_ids": ["PRD-LAP-01", "PRD-LAP-02"]},
            "product_comparison",
            "compare_products_tool",
        ),
        (
            "Recommend a product based on my preferences.",
            {"intent": "personalized_recommendation"},
            "personalized_recommendation",
            "get_customer_preferences_tool",
        ),
    ],
)
def test_langgraph_workflow_end_to_end_with_mocked_groq(
    client, monkeypatch, message, mock_intent_json, expected_intent, expected_tool
):
    from langchain_groq import ChatGroq

    monkeypatch.setattr(settings, "SHOPPING_AGENT_ENABLED", True)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_mock_key")

    call_count = {"n": 0}

    def fake_invoke(self, messages, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            return SimpleNamespace(content=json.dumps(mock_intent_json))
        return SimpleNamespace(content=f"Grounded answer for {expected_intent}.")

    monkeypatch.setattr(ChatGroq, "invoke", fake_invoke)

    res = client.post(
        "/api/v1/shopping-agent/chat",
        headers=_headers("USR_C1", "customer"),
        json={"message": message, "context": {"role": "admin"}},  # attempt client role spoof
    )
    assert res.status_code == 200
    body = res.json()
    assert body["intent"] == expected_intent
    assert expected_tool in body["tools_used"]
    assert body["status"] == "ok"
    assert body["session_id"]
    assert f"Grounded answer for {expected_intent}." in body["answer"]


def test_langgraph_workflow_policy_rag_and_tool_failure_resilience(client, monkeypatch):
    from langchain_groq import ChatGroq

    monkeypatch.setattr(settings, "SHOPPING_AGENT_ENABLED", True)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_mock_key")
    monkeypatch.setattr(settings, "PHASE2_RAG_BASE_URL", "http://phase2-mock.local")

    def fake_invoke(self, messages, **kwargs):
        return SimpleNamespace(content=json.dumps({"intent": "policy_and_orders_rag"}))

    monkeypatch.setattr(ChatGroq, "invoke", fake_invoke)

    sent_session_ids = []

    rag_uuid = "11111111-1111-4111-8111-111111111111"

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def request(self, method, url, headers=None, json=None, params=None):
            sent_session_ids.append(json.get("session_id"))
            return httpx.Response(
                200,
                json={
                    "question": json["question"],
                    "answer": "Standard delivery takes 2-5 business days.",
                    "role": "customer",
                    "session_id": json.get("session_id") or rag_uuid,
                    "sources": [{"source": "delivery_policy.md", "page": 1}],
                    "found_context": True,
                },
            )

    monkeypatch.setattr("app.services.phase2_rag_service.httpx.Client", FakeClient)

    res_rag = client.post(
        "/api/v1/shopping-agent/chat",
        headers=_headers("USR_C1", "customer"),
        json={"message": "Explain the delivery policy."},
    )
    assert res_rag.status_code == 200
    data_rag = res_rag.json()
    assert data_rag["intent"] == "policy_and_orders_rag"
    assert "query_policy_and_orders_rag_tool" in data_rag["tools_used"]
    assert "2-5 business days" in data_rag["answer"]
    assert data_rag["session_id"] != rag_uuid
    assert data_rag["rag_session_id"] == rag_uuid
    assert sent_session_ids == [None]
    assert len(data_rag["sources"]) == 1

    res_rag_followup = client.post(
        "/api/v1/shopping-agent/chat",
        headers=_headers("USR_C1", "customer"),
        json={
            "message": "What about express delivery?",
            "session_id": data_rag["session_id"],
            "rag_session_id": data_rag["rag_session_id"],
        },
    )
    assert res_rag_followup.status_code == 200
    assert sent_session_ids == [None, rag_uuid]

    # Simulated tool failure & Groq failure -> controlled degraded response without leaking SQL/keys
    def broken_search(*args, **kwargs):
        raise RuntimeError("SELECT * FROM secret_table failed")

    def broken_invoke(self, messages, **kwargs):
        raise ConnectionError("Groq failure gsk_test_mock_key")

    monkeypatch.setattr("app.shopping_agent.nodes.search_products_tool", broken_search)
    monkeypatch.setattr(ChatGroq, "invoke", broken_invoke)

    res_fail = client.post(
        "/api/v1/shopping-agent/chat",
        headers=_headers("USR_C1", "customer"),
        json={"message": "Show me smartphones under 20000"},
    )
    assert res_fail.status_code == 200
    fail_body = res_fail.json()
    assert fail_body["status"] == "degraded"
    assert "SELECT *" not in fail_body["answer"]
    assert "gsk_test_mock_key" not in str(fail_body)


@pytest.mark.parametrize(
    "message,expected_max,expected_min",
    [
        ("smartphones under ₹20,000", 20000.0, None),
        ("smartphones under 20,000", 20000.0, None),
        ("laptops under 150,000", 150000.0, None),
        ("laptops below ₹1,50,000", 150000.0, None),
        ("smartphones under ₹20000", 20000.0, None),
        ("smartphones under Rs. 20000", 20000.0, None),
        ("smartphones under 20000", 20000.0, None),
        ("smartphones below 15000", 15000.0, None),
        ("phones above ₹10,000 and under ₹20,000", 20000.0, 10000.0),
    ],
)
def test_heuristic_price_extraction_supports_commas_and_plain_numbers(
    message, expected_max, expected_min
):
    from app.shopping_agent.nodes import _heuristic_extract_intent

    extracted = _heuristic_extract_intent(message, {})
    assert extracted["intent"] == "product_search"
    assert extracted["max_price"] == expected_max
    assert extracted["min_price"] == expected_min


def test_intent_detection_heuristic_precedence_over_conflicting_llm_price(monkeypatch):
    from langchain_groq import ChatGroq
    from app.shopping_agent.nodes import intent_detection_node

    monkeypatch.setattr(settings, "SHOPPING_AGENT_ENABLED", True)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_mock_key")

    # Heuristic parses 20000.0 from "smartphones under ₹20,000"; conflicting LLM max_price must not overwrite it.
    def fake_conflicting_invoke(self, messages, **kwargs):
        return SimpleNamespace(
            content=json.dumps(
                {
                    "intent": "product_search",
                    "keywords": "smartphones",
                    "category": "Electronics",
                    "max_price": 20,
                    "min_price": True,
                }
            )
        )

    monkeypatch.setattr(ChatGroq, "invoke", fake_conflicting_invoke)
    res_conflict = intent_detection_node(
        {"message": "smartphones under ₹20,000", "context": {}},
        {"configurable": {"runtime": SimpleNamespace()}},
    )
    assert res_conflict["intent"] == "product_search"
    assert res_conflict["extracted_params"]["max_price"] == 20000.0
    assert res_conflict["extracted_params"]["min_price"] is None

    # When heuristic returns None, LLM comma-formatted string price still parses cleanly.
    def fake_string_price_invoke(self, messages, **kwargs):
        return SimpleNamespace(
            content=json.dumps(
                {
                    "intent": "product_search",
                    "keywords": "smartphones",
                    "max_price": "20,000",
                }
            )
        )

    monkeypatch.setattr(ChatGroq, "invoke", fake_string_price_invoke)
    res_fallback = intent_detection_node(
        {"message": "Find smartphones around ₹20,000", "context": {}},
        {"configurable": {"runtime": SimpleNamespace()}},
    )
    assert res_fallback["extracted_params"]["max_price"] == 20000.0


def test_shopping_agent_returns_four_smartphones_under_20000_with_comma_price(monkeypatch):
    from langchain_groq import ChatGroq

    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    Base.metadata.create_all(bind=eng)
    db = SessionLocal()

    try:
        db.add_all([
            AppUser(user_id="USR_CUST", full_name="Test Customer", email="cust@local.test", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="USR_SEL2", full_name="Seller Two", email="sel2@local.test", password_hash="h", role="seller", is_active=True),
            Seller(seller_id="SEL-002", user_id="USR_SEL2", store_name="Electronics & Mobile Hub", store_type="Electronics", approval_status="approved"),
        ])

        catalog_phones = [
            ("PROD10179", "Chander Compact Smartphone", "Chander", 3910.0, 1540, 5.0),
            ("PROD10113", "Nagy, Essential Smartphone", "Nagy,", 10530.0, 1810, 4.1),
            ("PROD10492", "Khatri-Bhardwaj Pro Smartphone", "Khatri-Bhardwaj", 14700.0, 1994, 3.8),
            ("PROD10102", "Brar Classic Smartphone", "Brar", 15260.0, 2250, 3.7),
            ("PROD10421", "Mody-Kari Basic Smartphone", "Mody-Kari", 44430.0, 1063, 4.4),
            ("PROD10501", "Loke, Deluxe Smartphone", "Loke,", 45990.0, 696, 3.3),
            ("PROD10128", "Choudhury, Smart Smartphone", "Choudhury,", 51760.0, 2908, 3.3),
            ("PROD10058", "Konda, Basic Smartphone", "Konda,", 73700.0, 2583, 3.7),
        ]
        for pid, name, brand, price, stock, rating in catalog_phones:
            db.add(
                Product(
                    product_id=pid,
                    product_name=name,
                    category="Electronics",
                    subcategory="Smartphones",
                    brand=brand,
                    description=f"{name} in Electronics",
                    price=price,
                    rating_average=rating,
                    rating_count=50,
                    stock_quantity=stock,
                )
            )
            db.add(
                SellerProduct(
                    seller_id="SEL-002",
                    product_id=pid,
                    sku=f"SKU-{pid}",
                    selling_price=price,
                    stock_quantity=stock,
                    listing_status="active",
                )
            )
        db.commit()

        def override_get_db():
            yield db

        app.dependency_overrides[get_db] = override_get_db
        monkeypatch.setattr(settings, "SHOPPING_AGENT_ENABLED", True)
        monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_mock_key")

        call_count = {"n": 0}

        def fake_invoke(self, messages, **kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                # Even if LLM omitted max_price, heuristic ₹20,000 -> 20000.0 filters accurately
                return SimpleNamespace(
                    content=json.dumps({"intent": "product_search", "keywords": "smartphones"})
                )
            return SimpleNamespace(content="Here are the 4 smartphones under ₹20,000.")

        monkeypatch.setattr(ChatGroq, "invoke", fake_invoke)

        with TestClient(app) as test_client:
            res = test_client.post(
                "/api/v1/shopping-agent/chat",
                headers=_headers("USR_CUST", "customer"),
                json={"message": "smartphones under ₹20,000"},
            )

        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok"
        assert body["intent"] == "product_search"
        assert "search_products_tool" in body["tools_used"]
        returned_ids = {p["product_id"] for p in body["products"]}
        assert returned_ids == {"PROD10179", "PROD10113", "PROD10492", "PROD10102"}
        assert all(p["effective_price"] <= 20000.0 for p in body["products"])
    finally:
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(bind=eng)
