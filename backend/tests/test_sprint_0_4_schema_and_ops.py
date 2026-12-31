import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateTable

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.security import create_access_token
from app.db.session import Base, get_db
from app.main import app
from app.models.logistics import CourierPartner, Shipment, ShipmentTrackingEvent
from app.models.orders import Order, SellerOrder, SellerOrderStatusHistory
from app.models.sellers import Seller
from app.models.users import AppUser

engine_s04 = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(engine_s04, "connect")
def _enable_sqlite_fks(dbapi_conn, _record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine_s04)


@pytest.fixture
def s04_client():
    Base.metadata.create_all(bind=engine_s04)
    db = TestingSessionLocal()
    try:
        db.add_all([
            AppUser(user_id="USR_OPS_S04", full_name="Ops Lead", email="ops_s04@local", password_hash="h", role="operations", is_active=True),
            AppUser(user_id="USR_CUST_S04", full_name="Cust Test", email="cust_s04@local", password_hash="h", role="customer", is_active=True),
            AppUser(user_id="USR_SELL_S04", full_name="Seller Test", email="sell_s04@local", password_hash="h", role="seller", is_active=True),
            Seller(seller_id="SEL_S04", user_id="USR_SELL_S04", store_name="S04 Store", store_type="Electronics", approval_status="approved"),
            Order(order_id="ORD-S04-1", customer_id="USR_CUST_S04", order_status="Processing", delivery_city="Bengaluru", delivery_state="Karnataka", recipient_name="Cust Test", recipient_phone="9876543210", shipping_address="12 MG Road"),
            SellerOrder(seller_order_id=101, order_id="ORD-S04-1", seller_id="SEL_S04", status="READY_FOR_PICKUP", subtotal=1999.0),
            CourierPartner(courier_id="cp_bluedart", name="Blue Dart Express", code="BLUEDART", contact_phone="18602331234", tracking_url_template="https://www.bluedart.com/tracking?track={tracking_number}", is_active=1),
        ])
        db.commit()
    finally:
        db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine_s04)


def _auth(user_id: str, role: str) -> dict:
    tok = create_access_token(subject=user_id, role=role)
    return {"Authorization": f"Bearer {tok}"}


def test_mysql_ddl_renders_unsigned_bigint_and_foreign_keys():
    mysql_dialect = mysql.dialect()
    so_ddl = str(CreateTable(SellerOrder.__table__).compile(dialect=mysql_dialect))
    sosh_ddl = str(CreateTable(SellerOrderStatusHistory.__table__).compile(dialect=mysql_dialect))
    shp_ddl = str(CreateTable(Shipment.__table__).compile(dialect=mysql_dialect))
    ste_ddl = str(CreateTable(ShipmentTrackingEvent.__table__).compile(dialect=mysql_dialect))

    assert "BIGINT UNSIGNED" in so_ddl.upper()
    assert "BIGINT UNSIGNED" in sosh_ddl.upper()
    assert "BIGINT UNSIGNED" in shp_ddl.upper()
    assert "FOREIGN KEY(seller_order_id) REFERENCES seller_orders (seller_order_id)" in sosh_ddl
    assert "FOREIGN KEY(courier_partner_id) REFERENCES courier_partners (courier_id)" in shp_ddl
    assert "VARCHAR(100)" in shp_ddl.upper()
    assert "FOREIGN KEY(shipment_id) REFERENCES shipments (shipment_id)" in ste_ddl


def test_operations_shipment_detail_status_and_manual_event_workflow(s04_client):
    ops_hdr = _auth("USR_OPS_S04", "operations")
    cust_hdr = _auth("USR_CUST_S04", "customer")
    sell_hdr = _auth("USR_SELL_S04", "seller")

    # RBAC: non-operations rejected
    assert s04_client.get("/api/v1/operations/courier-partners", headers=cust_hdr).status_code == 403
    assert s04_client.get("/api/v1/operations/courier-partners", headers=sell_hdr).status_code == 403

    # Courier partners list
    cp_resp = s04_client.get("/api/v1/operations/courier-partners", headers=ops_hdr)
    assert cp_resp.status_code == 200
    assert cp_resp.json()[0]["code"] == "BLUEDART"

    # Create shipment -> creates initial tracking event + SellerOrderStatusHistory(HANDED_OVER)
    create_resp = s04_client.post(
        "/api/v1/operations/shipments",
        headers=ops_hdr,
        json={
            "seller_order_id": 101,
            "courier_partner_id": "cp_bluedart",
            "warehouse_city": "Bengaluru Hub",
            "notes": "Picked up from seller",
        },
    )
    assert create_resp.status_code == 200
    created = create_resp.json()
    shipment_id = created["shipment_id"]
    assert created["courier_name"] == "Blue Dart Express"
    assert created["tracking_url"].startswith("https://www.bluedart.com/tracking?track=")
    assert len(created["events"]) == 1
    assert created["events"][0]["status"] == "READY_FOR_PICKUP"

    # Blank event status rejected with 400
    bad_evt = s04_client.post(
        f"/api/v1/operations/shipments/{shipment_id}/events",
        headers=ops_hdr,
        json={"status": "   ", "location": "Hub"},
    )
    assert bad_evt.status_code == 400

    # Add manual checkpoint event
    evt_resp = s04_client.post(
        f"/api/v1/operations/shipments/{shipment_id}/events",
        headers=ops_hdr,
        json={"status": "ARRIVED_AT_HUB", "location": "Hyderabad Hub", "notes": "Sorted at bay 4"},
    )
    assert evt_resp.status_code == 200
    assert [e["status"] for e in evt_resp.json()["events"]] == ["READY_FOR_PICKUP", "ARRIVED_AT_HUB"]

    # Update transit status to DELIVERED -> appends DELIVERED event and syncs SellerOrderStatusHistory
    upd_resp = s04_client.patch(
        f"/api/v1/operations/shipments/{shipment_id}/status",
        headers=ops_hdr,
        json={"new_status": "DELIVERED", "location": "Customer Doorstep", "notes": "OTP verified"},
    )
    assert upd_resp.status_code == 200
    updated = upd_resp.json()
    assert updated["delivery_status"] == "DELIVERED"
    assert [e["status"] for e in updated["events"]] == ["READY_FOR_PICKUP", "ARRIVED_AT_HUB", "DELIVERED"]

    # Fetch single shipment detail directly
    detail_resp = s04_client.get(f"/api/v1/operations/shipments/{shipment_id}", headers=ops_hdr)
    assert detail_resp.status_code == 200
    assert len(detail_resp.json()["events"]) == 3

    # Verify SellerOrderStatusHistory logged HANDED_OVER and DELIVERED
    db = TestingSessionLocal()
    try:
        hist = (
            db.query(SellerOrderStatusHistory)
            .filter(SellerOrderStatusHistory.seller_order_id == 101)
            .order_by(SellerOrderStatusHistory.history_id.asc())
            .all()
        )
        assert [h.new_status for h in hist] == ["HANDED_OVER", "DELIVERED"]
    finally:
        db.close()
