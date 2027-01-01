from typing import Iterable, Optional
from sqlalchemy.orm import Session

from app.models.logistics import Shipment
from app.models.orders import Order, SellerOrder

# Chronological fulfillment stages from initial order placement through delivery.
_WORKFLOW_RANK = {
    "PLACED": 0,
    "ACCEPTED": 1,
    "PROCESSING": 2,
    "PACKED": 3,
    "READY_FOR_PICKUP": 4,
    "HANDED_OVER": 5,
    "IN_TRANSIT": 6,
    "OUT_FOR_DELIVERY": 7,
    "DELIVERED": 8,
}

_STATUS_ALIASES = {
    "PENDING": "PLACED",
    "ORDER PLACED": "PLACED",
    "CONFIRMED": "ACCEPTED",
    "SHIPPED": "HANDED_OVER",
    "DELAYED": "IN_TRANSIT",
}

_WORKFLOW_TO_ORDER_STATUS = {
    "PLACED": "Processing",
    "ACCEPTED": "Accepted",
    "PROCESSING": "Processing",
    "PACKED": "Packed",
    "READY_FOR_PICKUP": "Ready for Pickup",
    "HANDED_OVER": "Handed Over",
    "IN_TRANSIT": "In Transit",
    "OUT_FOR_DELIVERY": "Out for Delivery",
    "DELIVERED": "Delivered",
    "CANCELLED": "Cancelled",
}


def normalize_workflow_status(raw_status: Optional[str]) -> str:
    """Normalizes SellerOrder or Shipment status values into canonical uppercase workflow states."""
    if not raw_status or not str(raw_status).strip():
        return "PLACED"
    upper = str(raw_status).strip().upper().replace("-", "_")
    upper = "_".join(upper.split()) if upper not in ("ORDER PLACED",) else upper
    return _STATUS_ALIASES.get(upper, upper)


def workflow_to_order_status(workflow_status: Optional[str]) -> str:
    """Maps a canonical workflow state to the parent Order.order_status display string."""
    norm = normalize_workflow_status(workflow_status)
    return _WORKFLOW_TO_ORDER_STATUS.get(norm, "Processing")


def compute_parent_order_status(
    seller_statuses: Iterable[Optional[str]],
    shipment_statuses: Optional[Iterable[Optional[str]]] = None,
) -> Optional[str]:
    """
    Deterministically derives parent Order.order_status from child SellerOrder states
    (or Shipment states when legacy orders have no SellerOrder rows):
      1. If all SellerOrder rows are CANCELLED -> 'Cancelled'.
      2. Ignore CANCELLED SellerOrders when aggregating remaining active packages.
      3. Mark 'Delivered' ONLY when every active (non-cancelled) SellerOrder is DELIVERED.
      4. Otherwise choose the least-progressed active workflow stage so partial fulfillment
         never exaggerates overall completion.
    """
    normalized_sellers = [normalize_workflow_status(s) for s in seller_statuses if s and str(s).strip()]

    if not normalized_sellers:
        normalized_shipments = [
            normalize_workflow_status(s)
            for s in (shipment_statuses or [])
            if s and str(s).strip()
        ]
        if not normalized_shipments:
            return None
        candidates = normalized_shipments
    else:
        candidates = normalized_sellers

    active = [st for st in candidates if st != "CANCELLED"]
    if not active:
        return "Cancelled"

    if all(st == "DELIVERED" for st in active):
        return "Delivered"

    ranked = [st for st in active if st in _WORKFLOW_RANK]
    if ranked:
        bottleneck = min(ranked, key=lambda st: _WORKFLOW_RANK[st])
        return workflow_to_order_status(bottleneck)

    return workflow_to_order_status(active[0])


def derive_parent_order_status(
    seller_orders: Iterable[SellerOrder],
    shipments: Iterable[Shipment],
) -> Optional[str]:
    """
    Computes the effective parent Order.order_status from SellerOrder and Shipment ORM rows
    without mutating the database.
    """
    so_list = list(seller_orders)
    shp_list = list(shipments)

    shipment_by_so = {
        shp.seller_order_id: shp.delivery_status
        for shp in shp_list
        if shp.seller_order_id is not None and shp.delivery_status
    }

    effective_seller_statuses = []
    for so in so_list:
        so_norm = normalize_workflow_status(so.status)
        shp_raw = shipment_by_so.get(so.seller_order_id)
        if shp_raw and so_norm != "CANCELLED":
            shp_norm = normalize_workflow_status(shp_raw)
            if _WORKFLOW_RANK.get(shp_norm, -1) > _WORKFLOW_RANK.get(so_norm, -1):
                so_norm = shp_norm
        effective_seller_statuses.append(so_norm)

    return compute_parent_order_status(
        seller_statuses=effective_seller_statuses,
        shipment_statuses=[shp.delivery_status for shp in shp_list if shp.delivery_status],
    )


def sync_parent_order_status(db: Session, order_id: Optional[str]) -> Optional[str]:
    """Recalculates and updates parent Order.order_status in the current DB transaction."""
    if not order_id:
        return None

    parent_order = db.query(Order).filter(Order.order_id == order_id).first()
    if not parent_order:
        return None

    seller_orders = db.query(SellerOrder).filter(SellerOrder.order_id == order_id).all()
    shipments = db.query(Shipment).filter(Shipment.order_id == order_id).all()

    derived = derive_parent_order_status(seller_orders=seller_orders, shipments=shipments)
    if derived:
        parent_order.order_status = derived
    return parent_order.order_status
