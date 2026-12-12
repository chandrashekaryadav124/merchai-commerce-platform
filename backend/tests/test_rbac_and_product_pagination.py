import os
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.security import create_access_token
from app.db.session import Base, get_db
from app.main import app
from app.models.orders import Order, SellerOrder
from app.models.products import Product, ProductImage
from app.models.sellers import Seller, SellerProduct
from app.models.support import SupportTicket
from app.models.users import AppUser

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
        users = [
            AppUser(user_id="USR_CUST_1", full_name="Cust One", email="c1@test.local", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="USR_CUST_2", full_name="Cust Two", email="c2@test.local", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="USR_SELL_1", full_name="Seller One", email="s1@test.local", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="USR_SELL_2", full_name="Seller Two", email="s2@test.local", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="USR_SUPP_1", full_name="Support Agent", email="sup@test.local", password_hash="h", role="support", is_active=True),
            AppUser(user_id="USR_OPER_1", full_name="Ops Agent", email="ops@test.local", password_hash="h", role="operations", is_active=True),
            AppUser(user_id="USR_ADMN_1", full_name="Admin User", email="adm@test.local", password_hash="h", role="admin", is_active=True),
        ]
        db.add_all(users)

        sellers = [
            Seller(seller_id="SEL_1", user_id="USR_SELL_1", store_name="Store One", store_type="Electronics & Mobiles", approval_status="approved"),
            Seller(seller_id="SEL_2", user_id="USR_SELL_2", store_name="Store Two", store_type="Fashion & Footwear", approval_status="approved"),
        ]
        db.add_all(sellers)

        # Seed 75 active products + 10 inactive products (removed/paused/draft)
        for i in range(1, 76):
            pid = f"PRD-ACT-{i:03d}"
            cat = "Electronics" if i % 2 == 0 else "Footwear"
            db.add(Product(
                product_id=pid,
                product_name=f"Active Product {i:03d}",
                category=cat,
                price=float(100 + (76 - i) * 10),  # descending price by ID to verify SQL sorting
                stock_quantity=25,
                rating_average=round(3.0 + ((i % 20) * 0.1), 1),
                rating_count=10 + i,
            ))
            db.add(SellerProduct(
                seller_id="SEL_1" if i % 2 == 0 else "SEL_2",
                product_id=pid,
                selling_price=float(100 + (76 - i) * 10),
                stock_quantity=25,
                listing_status="active",
            ))
            db.add(ProductImage(
                image_id=f"IMG-G-{i:03d}",
                product_id=pid,
                image_path=f"https://cdn.example.com/{pid}-gallery.jpg",
                image_type="gallery",
            ))
            db.add(ProductImage(
                image_id=f"IMG-P-{i:03d}",
                product_id=pid,
                image_path=f"https://cdn.example.com/{pid}-primary.jpg",
                image_type="primary",
            ))

        for j, status_val in enumerate(["removed", "paused", "draft", "removed", "paused", "draft", "removed", "paused", "draft", "removed"], start=1):
            pid = f"PRD-INA-{j:02d}"
            db.add(Product(
                product_id=pid,
                product_name=f"Inactive Product {j:02d}",
                category="Electronics",
                price=50.0,
                stock_quantity=10,
                rating_average=5.0,
                rating_count=99,
            ))
            db.add(SellerProduct(
                seller_id="SEL_1",
                product_id=pid,
                selling_price=50.0,
                stock_quantity=10,
                listing_status=status_val,
            ))

        # Orders & SellerOrders
        db.add_all([
            Order(order_id="ORD-C1-001", customer_id="USR_CUST_1", order_status="Processing", final_amount=500.0, delivery_city="Bengaluru", delivery_state="Karnataka", recipient_name="Cust One"),
            Order(order_id="ORD-C2-001", customer_id="USR_CUST_2", order_status="Processing", final_amount=800.0, delivery_city="Mumbai", delivery_state="Maharashtra", recipient_name="Cust Two"),
        ])
        db.add(SellerOrder(seller_order_id=9001, order_id="ORD-C1-001", seller_id="SEL_1", status="PLACED", subtotal=500.0))

        # Support tickets
        db.add_all([
            SupportTicket(ticket_id="TKT-C1-01", customer_id="USR_CUST_1", order_id="ORD-C1-001", issue_type="delivery_delay", customer_message="Cust 1 private issue", ticket_status="Open"),
            SupportTicket(ticket_id="TKT-C2-01", customer_id="USR_CUST_2", order_id="ORD-C2-001", issue_type="return", customer_message="Cust 2 private issue", ticket_status="Open"),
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


def test_admin_cannot_access_seller_me_endpoints(client):
    adm = _headers("USR_ADMN_1", "admin")
    for method, path in [
        ("GET", "/api/v1/sellers/me"),
        ("GET", "/api/v1/sellers/me/stores"),
        ("GET", "/api/v1/sellers/me/permitted-categories"),
        ("GET", "/api/v1/sellers/me/products"),
        ("GET", "/api/v1/sellers/me/inventory"),
        ("GET", "/api/v1/sellers/me/analytics"),
        ("GET", "/api/v1/sellers/me/financial-analytics"),
        ("GET", "/api/v1/sellers/me/transactions"),
        ("GET", "/api/v1/sellers/me/sales-trend"),
        ("GET", "/api/v1/sellers/me/category-performance"),
        ("GET", "/api/v1/sellers/me/payment-distribution"),
        ("GET", "/api/v1/sellers/me/order-status-distribution"),
        ("GET", "/api/v1/sellers/me/top-products"),
        ("GET", "/api/v1/sellers/me/reviews"),
    ]:
        res = client.request(method, path, headers=adm)
        assert res.status_code == 403, f"Expected 403 for Admin on {method} {path}, got {res.status_code}"

    res_post = client.post(
        "/api/v1/sellers/me/products",
        headers=adm,
        json={"product_name": "Unauthorized", "category": "Electronics", "selling_price": 100.0, "stock_quantity": 1},
    )
    assert res_post.status_code == 403


def test_support_ticket_rbac_and_order_ownership(client):
    c1 = _headers("USR_CUST_1", "customer")
    s1 = _headers("USR_SELL_1", "seller")
    sup = _headers("USR_SUPP_1", "support")
    ops = _headers("USR_OPER_1", "operations")
    adm = _headers("USR_ADMN_1", "admin")

    # Seller cannot list support tickets
    assert client.get("/api/v1/support/tickets", headers=s1).status_code == 403

    # Customer 1 only sees their own tickets
    c1_list = client.get("/api/v1/support/tickets", headers=c1)
    assert c1_list.status_code == 200
    assert [t["customer_id"] for t in c1_list.json()] == ["USR_CUST_1"]

    # Support, Operations, Admin can view ticket queue
    for h in (sup, ops, adm):
        res = client.get("/api/v1/support/tickets", headers=h)
        assert res.status_code == 200
        assert len(res.json()) >= 2

    # Non-customers cannot create tickets via POST /support/tickets
    for h in (s1, adm, sup, ops):
        res = client.post(
            "/api/v1/support/tickets",
            headers=h,
            json={"issue_type": "order", "customer_message": "Not a customer"},
        )
        assert res.status_code == 403

    # Customer cannot create ticket for another customer's order
    bad_order_tkt = client.post(
        "/api/v1/support/tickets",
        headers=c1,
        json={"order_id": "ORD-C2-001", "issue_type": "order", "customer_message": "Foreign order"},
    )
    assert bad_order_tkt.status_code == 403

    # Customer can create ticket for their own order
    own_order_tkt = client.post(
        "/api/v1/support/tickets",
        headers=c1,
        json={"order_id": "ORD-C1-001", "issue_type": "order", "customer_message": "Own order issue"},
    )
    assert own_order_tkt.status_code == 200


def test_orders_tracking_and_customer_ownership_rbac(client):
    c1 = _headers("USR_CUST_1", "customer")
    c2 = _headers("USR_CUST_2", "customer")
    s1 = _headers("USR_SELL_1", "seller")
    sup = _headers("USR_SUPP_1", "support")
    ops = _headers("USR_OPER_1", "operations")
    adm = _headers("USR_ADMN_1", "admin")

    # Seller cannot access customer order tracking or GET /orders
    assert client.get("/api/v1/orders/ORD-C2-001/tracking", headers=s1).status_code == 403
    assert client.get("/api/v1/orders", headers=s1).status_code == 403

    # Customer 2 cannot track Customer 1's order
    assert client.get("/api/v1/orders/ORD-C1-001/tracking", headers=c2).status_code == 403

    # Customer 1, Support, Operations, Admin can access Customer 1's tracking
    for h in (c1, sup, ops, adm):
        assert client.get("/api/v1/orders/ORD-C1-001/tracking", headers=h).status_code == 200

    # Customer GET /orders returns only own orders
    c1_orders = client.get("/api/v1/orders", headers=c1)
    assert c1_orders.status_code == 200
    assert [o["order_id"] for o in c1_orders.json()] == ["ORD-C1-001"]

    # Non-customer roles cannot place customer orders or access customer account/addresses
    order_payload = {"shipping_address": "12 MG Road, Bengaluru 560001", "items": [{"product_id": "PRD-ACT-001", "quantity": 1, "unit_price": 100.0}]}
    for h in (s1, sup, ops, adm):
        assert client.post("/api/v1/orders", headers=h, json=order_payload).status_code == 403
        assert client.get("/api/v1/customer/addresses", headers=h).status_code == 403
        assert client.get("/api/v1/customer/account/profile", headers=h).status_code == 403

    # Order state transition enforcement for operations/admin too
    assert client.patch("/api/v1/orders/seller/9001/status", headers=ops, json={"new_status": "DELIVERED"}).status_code == 400
    assert client.patch("/api/v1/orders/seller/9001/status", headers=adm, json={"new_status": "DELIVERED"}).status_code == 400


def test_product_pagination_sorting_and_inactive_exclusion(client):
    # Total must reflect 75 active products, excluding all 10 removed/paused/draft products
    page_size = 24
    collected_ids = []
    expected_total = 75

    for offset in range(0, expected_total, page_size):
        res = client.get(f"/api/v1/products?limit={page_size}&offset={offset}&sort=featured")
        assert res.status_code == 200
        body = res.json()
        assert body["total"] == expected_total
        for item in body["items"]:
            assert not item["product_id"].startswith("PRD-INA-")
            # Primary image should be sorted first in images / image_url
            assert item["image_url"].endswith("-primary.jpg")
            collected_ids.append(item["product_id"])

    assert len(collected_ids) == expected_total
    assert len(set(collected_ids)) == expected_total

    # Global SQL sorting across pages: price_asc
    p1 = client.get("/api/v1/products?limit=25&offset=0&sort=price_asc").json()
    p2 = client.get("/api/v1/products?limit=25&offset=25&sort=price_asc").json()
    p3 = client.get("/api/v1/products?limit=25&offset=50&sort=price_asc").json()
    all_asc_prices = [x["price"] for x in (p1["items"] + p2["items"] + p3["items"])]
    assert len(all_asc_prices) == 75
    assert all_asc_prices == sorted(all_asc_prices)
    assert max(x["price"] for x in p1["items"]) <= min(x["price"] for x in p2["items"])

    # Global SQL sorting across pages: price_desc
    d1 = client.get("/api/v1/products?limit=25&offset=0&sort=price_desc").json()
    d2 = client.get("/api/v1/products?limit=25&offset=25&sort=price_desc").json()
    all_desc_prices = [x["price"] for x in (d1["items"] + d2["items"])]
    assert all_desc_prices == sorted(all_desc_prices, reverse=True)

    # Global SQL sorting across pages: rating
    r1 = client.get("/api/v1/products?limit=30&offset=0&sort=rating").json()
    r2 = client.get("/api/v1/products?limit=30&offset=30&sort=rating").json()
    all_ratings = [x["rating_average"] for x in (r1["items"] + r2["items"])]
    assert all_ratings == sorted(all_ratings, reverse=True)

    # Category filter total & pagination
    elec = client.get("/api/v1/products?category=Electronics&limit=10&offset=0").json()
    assert elec["total"] == 37  # even numbers 2..74 = 37 active; inactive Electronics excluded
    assert len(elec["items"]) == 10


def test_admin_frontend_role_switcher_restricted():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    with open(os.path.join(repo_root, "frontend", "src", "components", "Navigation", "Header.tsx"), encoding="utf-8") as f:
        header_src = f.read()
    with open(os.path.join(repo_root, "frontend", "src", "App.tsx"), encoding="utf-8") as f:
        app_src = f.read()

    assert "currentUser?.role?.toUpperCase() === 'ADMIN'" not in header_src
    assert "{isDevPreview && (" in header_src
    assert "currentUser.role.toUpperCase() === currentView || currentUser.role.toUpperCase() === 'ADMIN'" not in app_src
