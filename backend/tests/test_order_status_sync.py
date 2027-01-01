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
from app.models.logistics import CourierPartner, Shipment
from app.models.orders import Order, SellerOrder
from app.models.sellers import Seller
from app.models.users import AppUser
from app.services.order_status_sync import compute_parent_order_status, sync_parent_order_status
from app.shopping_agent.tools import _get_customer_recent_orders


engine_sync = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine_sync)


@pytest.fixture
def sync_env():
    Base.metadata.create_all(bind=engine_sync)
    db = TestingSessionLocal()
    try:
        db.add_all([
            AppUser(user_id="U_CUST_1", full_name="Cust One", email="c1@sync.test", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="U_SELL_1", full_name="Seller One", email="s1@sync.test", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="U_SELL_2", full_name="Seller Two", email="s2@sync.test", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="U_OPS_1", full_name="Ops One", email="ops@sync.test", password_hash="h", role="operations", is_active=True),
            Seller(seller_id="SEL_SYNC_1", user_id="U_SELL_1", store_name="Sync Store 1", approval_status="approved"),
            Seller(seller_id="SEL_SYNC_2", user_id="U_SELL_2", store_name="Sync Store 2", approval_status="approved"),
            CourierPartner(courier_id="CP_SYNC", name="Sync Express", code="SYN", is_active=1),
            Order(order_id="ORD-SINGLE", customer_id="U_CUST_1", order_date="2026-10-15", order_status="Processing", final_amount=1500.0),
            SellerOrder(seller_order_id=501, order_id="ORD-SINGLE", seller_id="SEL_SYNC_1", status="PLACED", subtotal=1500.0),
            Order(order_id="ORD-MULTI", customer_id="U_CUST_1", order_date="2026-11-02", order_status="Processing", final_amount=3000.0),
            SellerOrder(seller_order_id=601, order_id="ORD-MULTI", seller_id="SEL_SYNC_1", status="PLACED", subtotal=1500.0),
            SellerOrder(seller_order_id=602, order_id="ORD-MULTI", seller_id="SEL_SYNC_2", status="PLACED", subtotal=1500.0),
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
        Base.metadata.drop_all(bind=engine_sync)


def _auth(user_id: str, role: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user_id, role=role)}"}


def test_single_seller_intermediate_shipment_and_delivery_sync(sync_env):
    client, db = sync_env
    s1_hdr = _auth("U_SELL_1", "seller")
    ops_hdr = _auth("U_OPS_1", "operations")

    for target, expected_parent in [
        ("ACCEPTED", "Accepted"),
        ("PROCESSING", "Processing"),
        ("PACKED", "Packed"),
        ("READY_FOR_PICKUP", "Ready for Pickup"),
    ]:
        resp = client.patch(
            "/api/v1/orders/seller/501/status",
            headers=s1_hdr,
            json={"new_status": target},
        )
        assert resp.status_code == 200
        db.expire_all()
        order = db.query(Order).filter(Order.order_id == "ORD-SINGLE").first()
        assert order.order_status == expected_parent

    # Operations shipment dispatch -> Handed Over
    disp = client.post(
        "/api/v1/operations/shipments",
        headers=ops_hdr,
        json={"seller_order_id": 501, "courier_partner_id": "CP_SYNC"},
    )
    assert disp.status_code == 200
    shp_id = disp.json()["shipment_id"]
    db.expire_all()
    assert db.query(Order).filter(Order.order_id == "ORD-SINGLE").first().order_status == "Handed Over"

    # Shipment IN_TRANSIT -> OUT_FOR_DELIVERY -> DELIVERED
    for shp_status, expected_parent in [
        ("IN_TRANSIT", "In Transit"),
        ("OUT_FOR_DELIVERY", "Out for Delivery"),
        ("DELIVERED", "Delivered"),
    ]:
        upd = client.patch(
            f"/api/v1/operations/shipments/{shp_id}/status",
            headers=ops_hdr,
            json={"new_status": shp_status},
        )
        assert upd.status_code == 200
        db.expire_all()
        assert db.query(Order).filter(Order.order_id == "ORD-SINGLE").first().order_status == expected_parent


def test_multi_seller_partial_fulfillment_and_cancellation_aggregation(sync_env):
    client, db = sync_env
    s1_hdr = _auth("U_SELL_1", "seller")
    s2_hdr = _auth("U_SELL_2", "seller")
    ops_hdr = _auth("U_OPS_1", "operations")

    # Seller 1 completes full flow to DELIVERED while Seller 2 is still PROCESSING
    for st in ("ACCEPTED", "PROCESSING", "PACKED", "READY_FOR_PICKUP"):
        assert client.patch("/api/v1/orders/seller/601/status", headers=s1_hdr, json={"new_status": st}).status_code == 200
    disp1 = client.post("/api/v1/operations/shipments", headers=ops_hdr, json={"seller_order_id": 601, "courier_partner_id": "CP_SYNC"})
    assert disp1.status_code == 200
    assert client.patch(
        f"/api/v1/operations/shipments/{disp1.json()['shipment_id']}/status",
        headers=ops_hdr,
        json={"new_status": "DELIVERED"},
    ).status_code == 200

    assert client.patch("/api/v1/orders/seller/602/status", headers=s2_hdr, json={"new_status": "ACCEPTED"}).status_code == 200
    assert client.patch("/api/v1/orders/seller/602/status", headers=s2_hdr, json={"new_status": "PROCESSING"}).status_code == 200

    db.expire_all()
    so1 = db.query(SellerOrder).filter(SellerOrder.seller_order_id == 601).first()
    so2 = db.query(SellerOrder).filter(SellerOrder.seller_order_id == 602).first()
    parent = db.query(Order).filter(Order.order_id == "ORD-MULTI").first()
    assert so1.status == "DELIVERED"
    assert so2.status == "PROCESSING"
    # Must NOT mark parent Delivered while SellerOrder 602 is still PROCESSING
    assert parent.order_status == "Processing"

    # Cancelling SellerOrder 602 via Operations must NOT overwrite SellerOrder 601's DELIVERED state;
    # all remaining applicable seller orders (601) are delivered -> parent becomes Delivered.
    assert client.patch("/api/v1/orders/seller/602/status", headers=ops_hdr, json={"new_status": "CANCELLED"}).status_code == 200
    db.expire_all()
    assert db.query(SellerOrder).filter(SellerOrder.seller_order_id == 601).first().status == "DELIVERED"
    assert db.query(SellerOrder).filter(SellerOrder.seller_order_id == 602).first().status == "CANCELLED"
    assert db.query(Order).filter(Order.order_id == "ORD-MULTI").first().order_status == "Delivered"


def test_multi_seller_all_cancelled_and_partial_cancelled_rules(sync_env):
    _, db = sync_env
    assert compute_parent_order_status(["CANCELLED", "CANCELLED"]) == "Cancelled"
    assert compute_parent_order_status(["CANCELLED", "IN_TRANSIT"]) == "In Transit"
    assert compute_parent_order_status(["DELIVERED", "PACKED"]) == "Packed"
    assert compute_parent_order_status(["DELIVERED", "DELIVERED"]) == "Delivered"

    # Update both seller orders on ORD-MULTI to CANCELLED and sync
    for so in db.query(SellerOrder).filter(SellerOrder.order_id == "ORD-MULTI").all():
        so.status = "CANCELLED"
    db.flush()
    assert sync_parent_order_status(db, "ORD-MULTI") == "Cancelled"


def test_shopping_agent_recent_orders_fallback_resolves_stale_processing_and_isolates_customer(sync_env):
    _, db = sync_env
    other_cust = AppUser(
        user_id="U_CUST_2",
        full_name="Cust Two",
        email="c2@sync.test",
        password_hash="h",
        role="customer",
        is_active=True,
    )
    db.add_all([
        other_cust,
        Order(order_id="ORD-STALE-SHP", customer_id="U_CUST_1", order_date="2026-11-10", order_status="Processing", final_amount=2200.0),
        SellerOrder(seller_order_id=701, order_id="ORD-STALE-SHP", seller_id="SEL_SYNC_1", status="PLACED", subtotal=2200.0),
        Shipment(shipment_id="SHP-STALE-701", order_id="ORD-STALE-SHP", seller_order_id=701, delivery_status="IN_TRANSIT"),
        Order(order_id="ORD-OTHER-C2", customer_id="U_CUST_2", order_date="2026-11-12", order_status="Delivered", final_amount=999.0),
    ])
    # Also make ORD-MULTI have one DELIVERED and one PACKED while parent order_status is still Processing
    so_multi = {so.seller_order_id: so for so in db.query(SellerOrder).filter(SellerOrder.order_id == "ORD-MULTI").all()}
    so_multi[601].status = "DELIVERED"
    so_multi[602].status = "PACKED"
    db.commit()

    cust1 = db.query(AppUser).filter(AppUser.user_id == "U_CUST_1").first()
    checked, recent = _get_customer_recent_orders(db, cust1, limit=5)
    assert checked is True
    by_id = {o["order_id"]: o for o in recent}
    assert by_id["ORD-STALE-SHP"]["order_status"] == "In Transit"
    assert by_id["ORD-MULTI"]["order_status"] == "Packed"  # Never falsely Delivered
    assert "ORD-OTHER-C2" not in by_id  # Strict customer isolation
