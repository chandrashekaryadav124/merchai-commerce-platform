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
from app.models.customer_account import CustomerProfile
from app.models.logistics import CourierPartner, Shipment
from app.models.orders import Order, OrderItem, SellerOrder, SellerOrderItem
from app.models.products import Product
from app.models.sellers import Seller, SellerProduct
from app.models.users import AppUser


engine_ms = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine_ms)


def _auth(user_id: str, role: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user_id, role=role)}"}


@pytest.fixture
def multi_store_env():
    Base.metadata.create_all(bind=engine_ms)
    db = TestingSessionLocal()
    try:
        db.add_all([
            AppUser(user_id="MS_CUST_1", full_name="Buyer One", email="buyer1@ms.test", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="MS_CUST_2", full_name="Other Buyer", email="buyer2@ms.test", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="MS_SELL_1", full_name="Store One Owner", email="s1@ms.test", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="MS_SELL_2", full_name="Store Two Owner", email="s2@ms.test", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="MS_SELL_PEND", full_name="Pending Owner", email="sp@ms.test", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="MS_SELL_SUSP", full_name="Suspended Owner", email="ss@ms.test", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="MS_OPS_1", full_name="Ops User", email="ops@ms.test", password_hash="h", role="operations", is_active=True),
            CustomerProfile(customer_id="MS_CUST_1", app_user_id="MS_CUST_1", loyalty_tier="Silver", customer_segment="Regular"),
            CustomerProfile(customer_id="MS_CUST_2", app_user_id="MS_CUST_2", loyalty_tier="Bronze", customer_segment="Regular"),
            Seller(seller_id="SEL_STORE_1", user_id="MS_SELL_1", store_name="Alpha Electronics", store_type="Electronics", approval_status="approved"),
            Seller(seller_id="SEL_STORE_2", user_id="MS_SELL_2", store_name="Beta Fashion", store_type="Fashion", approval_status="approved"),
            Seller(seller_id="SEL_PENDING", user_id="MS_SELL_PEND", store_name="Pending Store", store_type="Grocery", approval_status="pending"),
            Seller(seller_id="SEL_SUSPENDED", user_id="MS_SELL_SUSP", store_name="Suspended Store", store_type="Fashion", approval_status="suspended"),
            Product(product_id="PROD-A", product_name="Alpha Wireless Mouse", category="Electronics", brand="Alpha", price=1200.0, stock_quantity=20),
            Product(product_id="PROD-B", product_name="Beta Cotton Jacket", category="Fashion", brand="Beta", price=2500.0, stock_quantity=15),
            SellerProduct(seller_product_id=901, seller_id="SEL_STORE_1", product_id="PROD-A", sku="SKU-A", selling_price=1200.0, stock_quantity=20, listing_status="active"),
            SellerProduct(seller_product_id=902, seller_id="SEL_STORE_2", product_id="PROD-B", sku="SKU-B", selling_price=2500.0, stock_quantity=15, listing_status="active"),
            CourierPartner(courier_id="CP_MS_1", name="SwiftShip", code="SWF", tracking_url_template="https://track.example.com/{tracking_number}", is_active=1),
        ])
        db.commit()

        def override_get_db():
            yield db

        app.dependency_overrides[get_db] = override_get_db
        with TestClient(app) as client:
            yield client, db
    finally:
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(bind=engine_ms)


def _place_multi_store_checkout_order(client: TestClient) -> str:
    cust_hdr = _auth("MS_CUST_1", "customer")
    assert client.post("/api/v1/cart/items", headers=cust_hdr, json={"seller_product_id": 901, "quantity": 1}).status_code in (200, 201)
    assert client.post("/api/v1/cart/items", headers=cust_hdr, json={"seller_product_id": 902, "quantity": 2}).status_code in (200, 201)

    order_res = client.post(
        "/api/v1/checkout/place-order",
        headers=cust_hdr,
        json={
            "recipient_name": "Buyer One",
            "recipient_phone": "9876543210",
            "address_line1": "42 MG Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "postal_code": "560001",
        },
    )
    assert order_res.status_code == 201, order_res.text
    return order_res.json()["order_id"]


def test_multi_store_order_seller_isolation_status_and_shipment_separation(multi_store_env):
    client, db = multi_store_env
    order_id = _place_multi_store_checkout_order(client)

    s1_hdr = _auth("MS_SELL_1", "seller")
    s2_hdr = _auth("MS_SELL_2", "seller")
    ops_hdr = _auth("MS_OPS_1", "operations")
    cust_hdr = _auth("MS_CUST_1", "customer")

    # 1. Store 1 sees ONLY Product A and Store 1's SellerOrder
    s1_list = client.get("/api/v1/orders/seller", headers=s1_hdr)
    assert s1_list.status_code == 200
    s1_orders = s1_list.json()
    assert len(s1_orders) == 1
    so1 = s1_orders[0]
    so1_id = so1["seller_order_id"]
    assert so1["order_id"] == order_id
    assert so1["seller_id"] == "SEL_STORE_1"
    assert [it["product_id"] for it in so1["items"]] == ["PROD-A"]
    assert so1["subtotal"] == 1200.0

    # 2. Store 2 sees ONLY Product B and Store 2's SellerOrder
    s2_list = client.get("/api/v1/orders/seller", headers=s2_hdr)
    assert s2_list.status_code == 200
    s2_orders = s2_list.json()
    assert len(s2_orders) == 1
    so2 = s2_orders[0]
    so2_id = so2["seller_order_id"]
    assert so2["order_id"] == order_id
    assert so2["seller_id"] == "SEL_STORE_2"
    assert [it["product_id"] for it in so2["items"]] == ["PROD-B"]
    assert so2["subtotal"] == 5000.0
    assert so1_id != so2_id

    # 3. Cross-store GET and PATCH attempts return 403
    assert client.get(f"/api/v1/orders/seller/{so2_id}", headers=s1_hdr).status_code == 403
    assert client.patch(f"/api/v1/orders/seller/{so2_id}/status", headers=s1_hdr, json={"new_status": "ACCEPTED"}).status_code == 403
    assert client.get(f"/api/v1/orders/seller/{so1_id}", headers=s2_hdr).status_code == 403
    assert client.patch(f"/api/v1/orders/seller/{so1_id}/status", headers=s2_hdr, json={"new_status": "ACCEPTED"}).status_code == 403

    # Unauthenticated and customer attempts on seller endpoints denied
    assert client.get("/api/v1/orders/seller").status_code == 401
    assert client.get("/api/v1/orders/seller", headers=cust_hdr).status_code == 403

    # 4. Store 1 progresses to READY_FOR_PICKUP -> Store 2 stays PLACED
    for next_status in ("ACCEPTED", "PROCESSING", "PACKED", "READY_FOR_PICKUP"):
        r = client.patch(f"/api/v1/orders/seller/{so1_id}/status", headers=s1_hdr, json={"new_status": next_status})
        assert r.status_code == 200

    s2_after_s1_ready = client.get(f"/api/v1/orders/seller/{so2_id}", headers=s2_hdr).json()
    assert s2_after_s1_ready["status"] == "PLACED"
    db.expire_all()
    assert db.query(Order).filter(Order.order_id == order_id).first().order_status == "Processing"

    # 5. Operations dispatches Store 1 shipment and moves to IN_TRANSIT
    disp1 = client.post(
        "/api/v1/operations/shipments",
        headers=ops_hdr,
        json={"seller_order_id": so1_id, "courier_partner_id": "CP_MS_1"},
    )
    assert disp1.status_code == 200
    shp1_id = disp1.json()["shipment_id"]
    trk1 = disp1.json()["tracking_number"]
    assert client.patch(
        f"/api/v1/operations/shipments/{shp1_id}/status",
        headers=ops_hdr,
        json={"new_status": "IN_TRANSIT", "location": "Bengaluru Hub"},
    ).status_code == 200

    # Store 1 sees its own shipment tracking; Store 2 MUST NOT see Store 1's tracking or IN_TRANSIT
    s1_detail = client.get(f"/api/v1/orders/seller/{so1_id}", headers=s1_hdr).json()
    assert s1_detail["status"] == "IN_TRANSIT"
    assert s1_detail["tracking_number"] == trk1
    assert s1_detail["courier_name"] == "SwiftShip"
    assert s1_detail["shipment_status"] == "IN_TRANSIT"

    s2_detail = client.get(f"/api/v1/orders/seller/{so2_id}", headers=s2_hdr).json()
    assert s2_detail["status"] == "PLACED"
    assert s2_detail["tracking_number"] is None
    assert s2_detail["courier_name"] is None
    assert s2_detail["shipment_status"] != "IN_TRANSIT"

    # 6. Customer tracking shows two separate store packages with isolated items & shipments
    track_res = client.get(f"/api/v1/orders/{order_id}/tracking", headers=cust_hdr)
    assert track_res.status_code == 200
    track_data = track_res.json()
    assert track_data["order_id"] == order_id
    assert track_data["order_status"] == "Processing"
    assert len(track_data["packages"]) == 2

    pkg_by_seller = {p["seller_id"]: p for p in track_data["packages"]}
    pkg1 = pkg_by_seller["SEL_STORE_1"]
    pkg2 = pkg_by_seller["SEL_STORE_2"]

    assert [it["product_id"] for it in pkg1["items"]] == ["PROD-A"]
    assert pkg1["tracking_number"] == trk1
    assert pkg1["status"] == "IN_TRANSIT"
    assert len(pkg1["events"]) >= 2

    assert [it["product_id"] for it in pkg2["items"]] == ["PROD-B"]
    assert pkg2["tracking_number"] is None
    assert pkg2["courier_name"] is None
    assert pkg2["status"] != "IN_TRANSIT"
    assert pkg2["events"] == []

    # Cross-customer tracking access denied
    assert client.get(f"/api/v1/orders/{order_id}/tracking", headers=_auth("MS_CUST_2", "customer")).status_code == 403


def test_direct_place_order_without_placeholder_shipment_does_not_leak_across_stores(multi_store_env):
    client, db = multi_store_env
    cust_hdr = _auth("MS_CUST_1", "customer")
    s1_hdr = _auth("MS_SELL_1", "seller")
    s2_hdr = _auth("MS_SELL_2", "seller")
    ops_hdr = _auth("MS_OPS_1", "operations")

    # Direct POST /api/v1/orders creates NO unassigned checkout placeholder Shipment
    res = client.post(
        "/api/v1/orders",
        headers=cust_hdr,
        json={
            "shipping_address": "42 MG Road, Bengaluru, Karnataka",
            "items": [
                {"product_id": "PROD-A", "quantity": 1, "unit_price": 1200.0},
                {"product_id": "PROD-B", "quantity": 1, "unit_price": 2500.0},
            ],
        },
    )
    assert res.status_code == 200
    order_id = res.json()["order_id"]

    so1 = client.get("/api/v1/orders/seller", headers=s1_hdr).json()[0]
    so2 = client.get("/api/v1/orders/seller", headers=s2_hdr).json()[0]

    for st in ("ACCEPTED", "PROCESSING", "PACKED", "READY_FOR_PICKUP"):
        assert client.patch(f"/api/v1/orders/seller/{so1['seller_order_id']}/status", headers=s1_hdr, json={"new_status": st}).status_code == 200

    disp = client.post(
        "/api/v1/operations/shipments",
        headers=ops_hdr,
        json={"seller_order_id": so1["seller_order_id"], "courier_partner_id": "CP_MS_1"},
    )
    assert disp.status_code == 200
    trk1 = disp.json()["tracking_number"]

    # Even with zero placeholder rows, Store 2 MUST get Pending Dispatch and NO tracking_number
    s2_after = client.get(f"/api/v1/orders/seller/{so2['seller_order_id']}", headers=s2_hdr).json()
    assert s2_after["tracking_number"] is None
    assert s2_after["courier_name"] is None
    assert s2_after["shipment_status"] == "Pending Dispatch"

    # Legacy unassigned parent shipment (seller_order_id IS NULL, seller_id IS NULL) still works when no store shipment exists
    db.add(Shipment(shipment_id="SHP-LEGACY", order_id=order_id, seller_order_id=None, delivery_status="Order Placed"))
    db.commit()
    s1_after = client.get(f"/api/v1/orders/seller/{so1['seller_order_id']}", headers=s1_hdr).json()
    s2_with_legacy = client.get(f"/api/v1/orders/seller/{so2['seller_order_id']}", headers=s2_hdr).json()
    assert s1_after["tracking_number"] == trk1
    assert s2_with_legacy["shipment_status"] == "Order Placed"
    assert s2_with_legacy["tracking_number"] is None


def test_unapproved_sellers_cannot_access_single_order_get_or_patch(multi_store_env):
    client, _ = multi_store_env
    order_id = _place_multi_store_checkout_order(client)

    s1_orders = client.get("/api/v1/orders/seller", headers=_auth("MS_SELL_1", "seller")).json()
    so1_id = s1_orders[0]["seller_order_id"]
    assert order_id

    for uid in ("MS_SELL_PEND", "MS_SELL_SUSP"):
        hdr = _auth(uid, "seller")
        r_list = client.get("/api/v1/orders/seller", headers=hdr)
        r_get = client.get(f"/api/v1/orders/seller/{so1_id}", headers=hdr)
        r_patch = client.patch(f"/api/v1/orders/seller/{so1_id}/status", headers=hdr, json={"new_status": "ACCEPTED"})
        assert r_list.status_code == 403
        assert r_get.status_code == 403
        assert r_patch.status_code == 403
        assert "does not permit order management" in r_get.json()["detail"].lower()
        assert "does not permit order management" in r_patch.json()["detail"].lower()
