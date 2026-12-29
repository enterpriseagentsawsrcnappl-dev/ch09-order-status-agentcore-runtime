"""Demo data: synthetic shoppers, orders and the return policy. No real customer data."""

from __future__ import annotations

from app.store import Store

SHOPPERS = [
    {"id": "SHP-0001", "name": "Test Shopper One", "email": "shopper1@example.test"},
    {"id": "SHP-0002", "name": "Test Shopper Two", "email": "shopper2@example.test"},
]

ORDERS = [
    {"id": "ORD-5001", "shopper_id": "SHP-0001", "status": "shipped", "carrier": "DemoExpress",
     "tracking": "TRK-DEMO-88412", "eta": "2026-12-31", "items": ["Desk lamp"]},
    {"id": "ORD-5002", "shopper_id": "SHP-0001", "status": "delivered", "carrier": "DemoPost",
     "tracking": "TRK-DEMO-10007", "eta": "2026-12-20", "items": ["Notebook", "Pen set"]},
    {"id": "ORD-5003", "shopper_id": "SHP-0002", "status": "processing", "carrier": None,
     "tracking": None, "eta": "2027-01-05", "items": ["Headphones"]},
]

RETURN_POLICY = {
    "id": "policy-returns",
    "window_days": 30,
    "text": "Items can be returned within 30 days of delivery in original packaging. "
            "Refunds go to the original payment method after the item is received.",
}


def seed(store: Store) -> None:
    if store.list("shopper"):
        return
    for shopper in SHOPPERS:
        store.put("shopper", shopper)
    for order in ORDERS:
        store.put("order", order)
    store.put("policy", RETURN_POLICY)
