"""
HisabVani Phase 1 — Accounting Correctness & Safety Tests

Covers:
1. Successful sale reduces stock
2. Purchase increases stock
3. Stock-adjustment decrease (damage/wastage) reduces stock
4. Insufficient-stock sale is rejected with 422
5. Repayment within outstanding balance succeeds
6. Repayment exceeding outstanding balance is rejected with 422
7. Confirm rollback: when inventory guard fires, transaction stays pending and stock unchanged
8. Pending and rejected transactions never affect customer balance, reports, or inventory
"""

import os
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import Base, engine
from app.main import app


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def test_client():
    """Fresh in-memory schema for every test; never touches the production DB."""
    os.environ["AUTO_SEED_DEMO"] = "false"
    get_settings.cache_clear()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        yield client


def _make_customer(client: TestClient, name: str = "Ramesh") -> dict:
    r = client.post("/api/customers", json={"name": name})
    assert r.status_code == 201
    return r.json()


def _make_product(client: TestClient, name: str = "Rice", stock: float = 20.0) -> dict:
    r = client.post(
        "/api/products",
        json={"name": name, "unit": "kg", "stock_quantity": stock, "selling_price": 50, "cost_price": 35},
    )
    assert r.status_code == 201
    return r.json()


def _create_and_confirm(client: TestClient, payload: dict) -> tuple[dict, int]:
    """Create a transaction and confirm it. Returns (confirmed_txn, http_status)."""
    r = client.post("/api/transactions", json=payload)
    assert r.status_code == 201
    txn_id = r.json()["id"]
    confirm = client.post(f"/api/transactions/{txn_id}/confirm")
    return confirm.json(), confirm.status_code


def _stock(client: TestClient, product_id: int) -> Decimal:
    products = client.get("/api/products").json()
    for p in products:
        if p["id"] == product_id:
            return Decimal(str(p["stock_quantity"]))
    raise KeyError(f"product {product_id} not found")


def _balance(client: TestClient, customer_id: int) -> Decimal:
    return Decimal(str(client.get(f"/api/customers/{customer_id}/ledger").json()["remaining_balance"]))


# ---------------------------------------------------------------------------
# Test 1: Successful sale reduces stock
# ---------------------------------------------------------------------------

def test_sale_reduces_stock(test_client):
    product = _make_product(test_client, stock=20.0)
    customer = _make_customer(test_client)

    txn, status = _create_and_confirm(test_client, {
        "type": "sale",
        "amount": 150,
        "payment_method": "cash",
        "customer_id": customer["id"],
        "items": [{"product_id": product["id"], "quantity": 3, "unit_price": 50}],
    })

    assert status == 200
    assert txn["status"] == "confirmed"
    assert _stock(test_client, product["id"]) == Decimal("17")


# ---------------------------------------------------------------------------
# Test 2: Purchase increases stock
# ---------------------------------------------------------------------------

def test_purchase_increases_stock(test_client):
    product = _make_product(test_client, stock=10.0)

    txn, status = _create_and_confirm(test_client, {
        "type": "purchase",
        "amount": 350,
        "payment_method": "cash",
        "items": [{"product_id": product["id"], "quantity": 7, "unit_price": 35}],
    })

    assert status == 200
    assert txn["status"] == "confirmed"
    assert _stock(test_client, product["id"]) == Decimal("17")


# ---------------------------------------------------------------------------
# Test 3: Stock-adjustment with direction=decrease (damage / wastage)
# ---------------------------------------------------------------------------

def test_damage_wastage_reduces_stock(test_client):
    product = _make_product(test_client, stock=15.0)

    txn, status = _create_and_confirm(test_client, {
        "type": "stock_adjustment",
        "items": [
            {
                "product_id": product["id"],
                "quantity": 5,
                "unit_price": 0,
                "adjustment_direction": "decrease",
            }
        ],
    })

    assert status == 200
    assert txn["status"] == "confirmed"
    assert _stock(test_client, product["id"]) == Decimal("10")


# ---------------------------------------------------------------------------
# Test 4: Insufficient stock → 422 on confirm, transaction stays pending
# ---------------------------------------------------------------------------

def test_insufficient_stock_rejection(test_client):
    product = _make_product(test_client, stock=2.0)
    customer = _make_customer(test_client)

    r = test_client.post("/api/transactions", json={
        "type": "sale",
        "amount": 500,
        "payment_method": "cash",
        "customer_id": customer["id"],
        "items": [{"product_id": product["id"], "quantity": 10, "unit_price": 50}],
    })
    assert r.status_code == 201
    txn_id = r.json()["id"]

    confirm = test_client.post(f"/api/transactions/{txn_id}/confirm")
    assert confirm.status_code == 422
    assert "Insufficient stock" in confirm.json()["detail"]

    # Stock must be unchanged
    assert _stock(test_client, product["id"]) == Decimal("2")

    # Transaction must still be pending
    txn = test_client.get(f"/api/transactions?status=pending").json()
    assert any(t["id"] == txn_id for t in txn)


# ---------------------------------------------------------------------------
# Test 5: Repayment within outstanding balance succeeds
# ---------------------------------------------------------------------------

def test_repayment_within_balance(test_client):
    customer = _make_customer(test_client)

    # Create credit sale of ₹500
    _create_and_confirm(test_client, {
        "type": "sale",
        "amount": 500,
        "payment_method": "credit",
        "customer_id": customer["id"],
    })
    assert _balance(test_client, customer["id"]) == Decimal("500")

    # Repay ₹300 (within balance)
    txn, status = _create_and_confirm(test_client, {
        "type": "payment",
        "amount": 300,
        "payment_method": "cash",
        "customer_id": customer["id"],
    })

    assert status == 200
    assert txn["status"] == "confirmed"
    assert _balance(test_client, customer["id"]) == Decimal("200")


# ---------------------------------------------------------------------------
# Test 6: Repayment exceeding outstanding balance → 422
# ---------------------------------------------------------------------------

def test_repayment_exceeds_balance(test_client):
    customer = _make_customer(test_client)

    # Create credit sale of ₹200
    _create_and_confirm(test_client, {
        "type": "sale",
        "amount": 200,
        "payment_method": "credit",
        "customer_id": customer["id"],
    })

    # Try to repay ₹500 (more than ₹200 outstanding)
    r = test_client.post("/api/transactions", json={
        "type": "payment",
        "amount": 500,
        "payment_method": "cash",
        "customer_id": customer["id"],
    })
    assert r.status_code == 201
    txn_id = r.json()["id"]

    confirm = test_client.post(f"/api/transactions/{txn_id}/confirm")
    assert confirm.status_code == 422
    assert "exceeds outstanding balance" in confirm.json()["detail"]

    # Balance must still be ₹200 (no change)
    assert _balance(test_client, customer["id"]) == Decimal("200")


# ---------------------------------------------------------------------------
# Test 7: Confirmation rollback when inventory guard fires
# ---------------------------------------------------------------------------

def test_confirm_rollback_on_inventory_failure(test_client):
    """
    When the inventory guard fires mid-confirmation (insufficient stock),
    the transaction must remain pending and stock must be unchanged.
    """
    product = _make_product(test_client, stock=1.0)

    r = test_client.post("/api/transactions", json={
        "type": "sale",
        "amount": 100,
        "payment_method": "cash",
        "items": [{"product_id": product["id"], "quantity": 5, "unit_price": 20}],
    })
    assert r.status_code == 201
    txn_id = r.json()["id"]

    # Confirm must fail
    confirm = test_client.post(f"/api/transactions/{txn_id}/confirm")
    assert confirm.status_code == 422

    # Transaction must still be pending (not confirmed, not rejected)
    pending = test_client.get("/api/transactions?status=pending").json()
    assert any(t["id"] == txn_id for t in pending)

    # Stock must be exactly unchanged
    assert _stock(test_client, product["id"]) == Decimal("1")

    # Reports must show zero confirmed sales
    report = test_client.get("/api/reports/daily").json()
    assert float(report["total_sales"]) == 0


# ---------------------------------------------------------------------------
# Test 8: Pending and rejected transactions never affect balance/reports/stock
# ---------------------------------------------------------------------------

def test_pending_and_rejected_isolation(test_client):
    customer = _make_customer(test_client)
    product = _make_product(test_client, stock=10.0)

    # Create a pending sale (not confirmed)
    r = test_client.post("/api/transactions", json={
        "type": "sale",
        "amount": 999,
        "payment_method": "credit",
        "customer_id": customer["id"],
        "items": [{"product_id": product["id"], "quantity": 3, "unit_price": 50}],
    })
    assert r.status_code == 201
    pending_id = r.json()["id"]

    # Create then reject another transaction
    r2 = test_client.post("/api/transactions", json={
        "type": "expense",
        "amount": 500,
        "payment_method": "cash",
    })
    assert r2.status_code == 201
    rejected_id = r2.json()["id"]
    test_client.post(f"/api/transactions/{rejected_id}/reject")

    # Stock must be unchanged (pending sale did not reduce it)
    assert _stock(test_client, product["id"]) == Decimal("10")

    # Customer balance must be zero (pending credit sale did not add to balance)
    assert _balance(test_client, customer["id"]) == Decimal("0")

    # Daily report must show zero sales and zero expenses
    report = test_client.get("/api/reports/daily").json()
    assert float(report["total_sales"]) == 0
    assert float(report["total_expenses"]) == 0
