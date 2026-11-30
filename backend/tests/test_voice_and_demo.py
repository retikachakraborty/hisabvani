"""
Tests for HisabVani Demo Data, Conversational Voice Confirmation, and Live Bookkeeping
"""

from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import Base, engine, SessionLocal
from app.main import app
from app.models import Product, Transaction, TransactionStatus
from app.services.seed import seed_demo_data


@pytest.fixture()
def client():
    """Fresh in-memory schema for each test."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# Test 1: Realistic Demo Data Seeding & Idempotency
# ---------------------------------------------------------------------------

def test_demo_data_seeding_and_reconciliation(client):
    db = SessionLocal()
    try:
        # Initial seed
        res = seed_demo_data(db, force=True)
        assert res["status"] == "success"
        assert res["customers_count"] == 14
        assert res["products_count"] == 18
        assert res["sales_count"] == 22
        assert res["purchases_count"] == 8
        assert res["expenses_count"] == 8
        assert res["repayments_count"] == 6
        assert res["pending_count"] == 4

        # Verify idempotency: second run does not duplicate data
        res2 = seed_demo_data(db, force=False)
        assert res2["status"] == "already_seeded"

        # Verify low-stock products (<= 5)
        low_stock = list(db.scalars(select(Product).where(Product.stock_quantity <= 5)))
        assert len(low_stock) == 3
        low_stock_names = {p.name for p in low_stock}
        assert "Toothpaste" in low_stock_names
        assert "Red Chilli Powder" in low_stock_names
        assert "Desi Ghee" in low_stock_names

        # Verify reports and ledgers
        customers = client.get("/api/customers").json()
        assert len(customers) == 14

        # Suresh Verma: ₹365 credit, ₹365 repaid -> balance must be exactly 0 (settled)
        suresh = next(c for c in customers if c["name"] == "Suresh Verma")
        assert Decimal(str(suresh["outstanding_balance"])) == Decimal("0")

        # Sunita Gupta: ₹323 credit, ₹323 repaid -> balance must be exactly 0 (settled)
        sunita = next(c for c in customers if c["name"] == "Sunita Gupta")
        assert Decimal(str(sunita["outstanding_balance"])) == Decimal("0")

        # Ramesh Kumar: ₹700 itemised credit sale, ₹400 repaid -> balance ₹300
        ramesh = next(c for c in customers if c["name"] == "Ramesh Kumar")
        assert Decimal(str(ramesh["outstanding_balance"])) == Decimal("300")

        # Pending count
        pending_txns = client.get("/api/transactions?status=pending").json()
        assert len(pending_txns) == 4
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Test 2: Conversational Turn - Proposal Creation
# ---------------------------------------------------------------------------

def test_conversational_turn_proposal_creation(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    # Shopkeeper speaks a credit sale for Ramesh
    res = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Ramesh ko 250 rupaye ka samaan udhaar diya.",
            "language": "Hindi",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["intent"] == "initial_proposal"
    assert data["status"] == "awaiting_confirmation"
    assert "250" in data["prompt_message"]
    assert "Ramesh" in data["prompt_message"]
    assert data["transaction"] is not None
    assert data["transaction"]["status"] == "pending"
    assert data["transaction"]["payment_method"] == "credit"
    assert Decimal(str(data["transaction"]["amount"])) == Decimal("250")


# ---------------------------------------------------------------------------
# Test 3: Conversational Turn - Voice Affirmative Confirmation
# ---------------------------------------------------------------------------

def test_conversational_turn_voice_confirmation(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    # Turn 1: Propose credit sale of 100 for Ramesh (current balance: 300)
    t1 = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Ramesh ko 100 rupaye ka samaan udhaar diya.", "language": "Hindi"},
    ).json()
    txn_id = t1["transaction"]["id"]
    cust_id = t1["transaction"]["customer_id"]

    # Balance before confirmation must still be 300
    bal_before = client.get(f"/api/customers/{cust_id}").json()["outstanding_balance"]
    assert Decimal(str(bal_before)) == Decimal("300")

    # Turn 2: Shopkeeper says "Haan, kar do"
    t2 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Haan, kar do",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t2["intent"] == "confirm"
    assert t2["status"] == "confirmed"
    assert "darj ho gaya hai" in t2["prompt_message"]
    assert t2["transaction"]["status"] == "confirmed"

    # Live balance must now be updated: 300 + 100 = 400
    bal_after = client.get(f"/api/customers/{cust_id}").json()["outstanding_balance"]
    assert Decimal(str(bal_after)) == Decimal("400")


# ---------------------------------------------------------------------------
# Test 4: Conversational Turn - Voice Rejection
# ---------------------------------------------------------------------------

def test_conversational_turn_voice_rejection(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    # Turn 1: Propose expense
    t1 = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "500 rupaye ka petrol kharcha hua", "language": "Hindi"},
    ).json()
    txn_id = t1["transaction"]["id"]

    # Turn 2: Shopkeeper says "Nahi, cancel karo"
    t2 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Nahi, cancel karo",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t2["intent"] == "reject"
    assert t2["status"] == "rejected"
    assert "darj nahi kiya gaya" in t2["prompt_message"]
    assert t2["transaction"]["status"] == "rejected"

    # Verify transaction in DB is rejected
    txns = client.get(f"/api/transactions?status=rejected").json()
    assert any(t["id"] == txn_id for t in txns)


# ---------------------------------------------------------------------------
# Test 5: Conversational Turn - Voice Correction Followed by Confirmation
# ---------------------------------------------------------------------------

def test_conversational_turn_voice_correction_and_confirm(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    # Turn 1: Propose sale of 300
    t1 = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Ramesh ko 300 rupaye ka udhaar diya", "language": "Hindi"},
    ).json()
    txn_id = t1["transaction"]["id"]
    cust_id = t1["transaction"]["customer_id"]

    # Turn 2: Shopkeeper corrects "Nahi, 200 rupaye tha"
    t2 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Nahi, 200 rupaye tha",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t2["intent"] == "correct"
    assert t2["status"] == "awaiting_confirmation"
    assert Decimal(str(t2["transaction"]["amount"])) == Decimal("200")
    assert "200" in t2["prompt_message"]

    # Turn 3: Shopkeeper confirms corrected amount "Haan, kar do"
    t3 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Haan, kar do",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t3["intent"] == "confirm"
    assert t3["status"] == "confirmed"
    assert Decimal(str(t3["transaction"]["amount"])) == Decimal("200")

    # Customer balance updated by corrected amount (300 + 200 = 500)
    bal = client.get(f"/api/customers/{cust_id}").json()["outstanding_balance"]
    assert Decimal(str(bal)) == Decimal("500")


# ---------------------------------------------------------------------------
# Test 6: Safety - Ambiguous Response Never Saves
# ---------------------------------------------------------------------------

def test_ambiguous_response_never_saves(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    t1 = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Ramesh ko 100 rupaye udhaar", "language": "Hindi"},
    ).json()
    txn_id = t1["transaction"]["id"]
    cust_id = t1["transaction"]["customer_id"]

    # Turn 2: Ambiguous response
    t2 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "shayad baad mein dekhenge",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t2["status"] == "needs_clarification"
    assert t2["transaction"]["status"] == "pending"

    # Balance must be completely unchanged
    bal = client.get(f"/api/customers/{cust_id}").json()["outstanding_balance"]
    assert Decimal(str(bal)) == Decimal("300")


# ---------------------------------------------------------------------------
# Test 7: Repeat Intent
# ---------------------------------------------------------------------------

def test_conversational_turn_repeat(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    t1 = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Ramesh ko 150 rupaye udhaar diya", "language": "Hindi"},
    ).json()
    txn_id = t1["transaction"]["id"]

    # Turn 2: "Dobara batao"
    t2 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Dobara batao",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t2["intent"] == "repeat"
    assert t2["status"] == "awaiting_confirmation"
    assert "150" in t2["prompt_message"]
    assert t2["transaction"]["status"] == "pending"


# ---------------------------------------------------------------------------
# Test 8: Multilingual Confirmation Prompts (Bengali, Assamese, English)
# ---------------------------------------------------------------------------

def test_multilingual_confirmation_prompts(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    # Bengali
    bn = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Rahim ko 200 rupaye udhaar diya", "language": "Bengali"},
    ).json()
    assert "বাকি লিখে রাখব" in bn["prompt_message"]

    # Assamese
    as_res = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Rahim ko 200 rupaye udhaar diya", "language": "Assamese"},
    ).json()
    assert "বাকী লিখিমনে" in as_res["prompt_message"]

    # English
    en = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Credit sale of 200 rupees for Rahim", "language": "English"},
    ).json()
    assert "Shall I record a credit sale" in en["prompt_message"]


def test_bala_upa_multiturn_sale_keeps_context_and_confirms_once(client):
    """Regression: ASR "UPA" and Hindi confirmation retain a complete sale."""
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    first = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Bala ji ko 10 packet biscuit becha. 100 rupaya.", "language": "Hindi"},
    ).json()
    txn_id = first["transaction"]["id"]
    assert first["conversation_state"] == "awaiting_payment_method"
    assert first["transaction"]["amount"] == 100
    assert first["transaction"]["items"][0]["quantity"] == 10

    payment = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "UPA", "pending_transaction_id": txn_id, "language": "Hindi"},
    ).json()
    assert payment["intent"] == "provide_payment_method"
    assert payment["status"] == "awaiting_confirmation"
    assert payment["transaction"]["id"] == txn_id
    assert payment["transaction"]["amount"] == 100
    assert payment["transaction"]["payment_method"] == "upi"
    assert "Bala" in payment["prompt_message"]

    confirmed = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "हाँ, कर दो.", "pending_transaction_id": txn_id, "language": "Hindi"},
    ).json()
    assert confirmed["intent"] == "confirm"
    assert confirmed["status"] == "confirmed"
    assert confirmed["transaction"]["status"] == "confirmed"
    assert confirmed["transaction"]["payment_method"] == "upi"
    assert confirmed["transaction"]["customer_name"] == "Bala"

    # Idempotent confirmation cannot create a second sale.
    again = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "confirm", "pending_transaction_id": txn_id, "language": "Hindi"},
    ).json()
    assert again["status"] == "confirmed"


def test_payment_correction_after_selection_remains_pending(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()
    initial = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Rajesh ko 100 rupaye ka chawal diya.", "language": "Hindi"},
    ).json()
    txn_id = initial["transaction"]["id"]
    selected = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "UPI", "pending_transaction_id": txn_id, "language": "Hindi"},
    ).json()
    assert selected["transaction"]["payment_method"] == "upi"
    corrected = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "UPI nahi, cash", "pending_transaction_id": txn_id, "language": "Hindi"},
    ).json()
    assert corrected["intent"] == "correct"
    assert corrected["transaction"]["payment_method"] == "cash"
    assert corrected["status"] == "awaiting_confirmation"
