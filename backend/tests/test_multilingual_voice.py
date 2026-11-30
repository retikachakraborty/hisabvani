from decimal import Decimal
import pytest
from starlette.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.services.seed import seed_demo_data


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_scenario_1_hindi_complete_sale(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    res = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Rajesh ji aaye the. Unko do kilo chawal sau rupaye ka diya. Cash liya.",
            "language": "Hindi",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["intent"] == "initial_proposal"
    assert data["status"] == "awaiting_confirmation"
    assert data["transaction"] is not None
    assert data["transaction"]["payment_method"] == "cash"
    assert Decimal(str(data["transaction"]["amount"])) == Decimal("100")
    assert "Rajesh" in data["transaction"]["customer_name"]

    # Confirm
    c_res = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Haan, save kar do", "pending_transaction_id": data["transaction"]["id"], "language": "Hindi"},
    )
    assert c_res.status_code == 200
    c_data = c_res.json()
    assert c_data["status"] == "confirmed"
    assert c_data["transaction"]["status"] == "confirmed"


def test_scenario_2_assamese_complete_sale(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    res = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "ৰাজেশ আহিছিল। তেওঁক দুই কেজি চাউল এশ টকাত দিলোঁ। নগদ লৈছোঁ।",
            "language": "Assamese",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["intent"] == "initial_proposal"
    assert data["status"] == "awaiting_confirmation"
    assert data["transaction"] is not None
    assert data["transaction"]["payment_method"] == "cash"
    assert Decimal(str(data["transaction"]["amount"])) == Decimal("100")

    # Confirm
    c_res = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "হয়, লিখা", "pending_transaction_id": data["transaction"]["id"], "language": "Assamese"},
    )
    assert c_res.status_code == 200
    assert c_res.json()["status"] == "confirmed"


def test_scenario_3_bengali_complete_sale(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    res = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "রাজেশ এসেছিল। তাকে দুই কেজি চাল একশো টাকায় দিলাম। নগদ নিয়েছি।",
            "language": "Bengali",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["intent"] == "initial_proposal"
    assert data["status"] == "awaiting_confirmation"
    assert data["transaction"] is not None
    assert data["transaction"]["payment_method"] == "cash"
    assert Decimal(str(data["transaction"]["amount"])) == Decimal("100")

    # Confirm
    c_res = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "হ্যাঁ, লিখে নাও", "pending_transaction_id": data["transaction"]["id"], "language": "Bengali"},
    )
    assert c_res.status_code == 200
    assert c_res.json()["status"] == "confirmed"


def test_scenario_4_english_complete_sale(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    res = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Rajesh came in. I sold him two kilos of rice for 100 rupees. He paid cash.",
            "language": "English",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["intent"] == "initial_proposal"
    assert data["status"] == "awaiting_confirmation"
    assert data["transaction"] is not None
    assert data["transaction"]["payment_method"] == "cash"
    assert Decimal(str(data["transaction"]["amount"])) == Decimal("100")

    # Confirm
    c_res = client.post(
        "/api/voice/conversational-turn-json",
        json={"text": "Yes, record it", "pending_transaction_id": data["transaction"]["id"], "language": "English"},
    )
    assert c_res.status_code == 200
    assert c_res.json()["status"] == "confirmed"


def test_scenario_5_mixed_language_code_switching(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    res = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Rajesh da came yesterday, unko 2 kg rice 100 rupees mein cash sell kiya.",
            "language": "Hindi",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["intent"] == "initial_proposal"
    assert data["status"] == "awaiting_confirmation"
    assert data["transaction"] is not None
    assert data["transaction"]["payment_method"] == "cash"
    assert Decimal(str(data["transaction"]["amount"])) == Decimal("100")


def test_scenario_6_clarification_amount(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    # Turn 1: Sale missing amount
    t1 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Rajesh ji ko do kilo chawal cash mein diya.",
            "language": "Hindi",
        },
    ).json()

    assert t1["status"] == "needs_clarification"
    assert "kitne rupaye" in t1["prompt_message"].lower() or "amount" in t1["prompt_message"].lower() or "rupaye" in t1["prompt_message"].lower()
    txn_id = t1["transaction"]["id"]
    assert t1["transaction"]["amount"] is None

    # Turn 2: Shopkeeper provides amount "100 rupaye"
    t2 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "100 rupaye",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    # Must update existing transaction, NOT create a new one!
    assert t2["transaction"]["id"] == txn_id
    assert Decimal(str(t2["transaction"]["amount"])) == Decimal("100")
    assert t2["status"] == "awaiting_confirmation"
    assert "100" in t2["prompt_message"]

    # Turn 3: Confirmation
    t3 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Haan, kar do",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t3["status"] == "confirmed"
    assert t3["transaction"]["id"] == txn_id
    assert t3["transaction"]["status"] == "confirmed"


def test_scenario_7_clarification_payment_method(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    # Turn 1: Sale missing payment method
    t1 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Rajesh ji ko do kilo chawal sau rupaye ka diya.",
            "language": "Hindi",
        },
    ).json()

    assert t1["status"] == "needs_clarification"
    assert "cash" in t1["prompt_message"].lower() or "upi" in t1["prompt_message"].lower()
    txn_id = t1["transaction"]["id"]
    assert t1["transaction"]["payment_method"] is None

    # Turn 2: Shopkeeper provides "UPI"
    t2 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "UPI",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t2["transaction"]["id"] == txn_id
    assert t2["transaction"]["payment_method"] == "upi"
    assert t2["status"] == "awaiting_confirmation"

    # Turn 3: Confirm
    t3 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Haan, save karo",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t3["status"] == "confirmed"
    assert t3["transaction"]["payment_method"] == "upi"


def test_scenario_8_correction_100_to_150(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()

    # Turn 1: Sale of 100
    t1 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Rajesh ji ko do kilo chawal sau rupaye cash mein diya.",
            "language": "Hindi",
        },
    ).json()

    txn_id = t1["transaction"]["id"]
    assert Decimal(str(t1["transaction"]["amount"])) == Decimal("100")

    # Turn 2: Shopkeeper corrects "Nahi, 150 rupaye"
    t2 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Nahi, 150 rupaye",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t2["transaction"]["id"] == txn_id
    assert Decimal(str(t2["transaction"]["amount"])) == Decimal("150")
    assert t2["status"] == "awaiting_confirmation"
    assert "150" in t2["prompt_message"]

    # Turn 3: Confirm
    t3 = client.post(
        "/api/voice/conversational-turn-json",
        json={
            "text": "Haan, theek hai",
            "pending_transaction_id": txn_id,
            "language": "Hindi",
        },
    ).json()

    assert t3["status"] == "confirmed"
    assert Decimal(str(t3["transaction"]["amount"])) == Decimal("150")
