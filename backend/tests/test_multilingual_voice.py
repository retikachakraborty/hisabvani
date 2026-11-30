from decimal import Decimal
from fastapi import HTTPException
import pytest
from starlette.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.services.seed import seed_demo_data
from app.services.voice import fallback_extract_proposal
from app.services.groq import groq_service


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


@pytest.mark.parametrize(("utterance", "expected"), [
    ("Aarav ji ko 100 rupaye ka chawal cash mein diya", "Aarav"),
    ("Neha Sharma ke naam par 200 rupaye udhaar likho", "Neha Sharma"),
    ("Rongmonক দুই কেজি চাল এশ টকাত দিলোঁ", "Rongmon"),
    ("রিমাকে দুই কেজি চাল একশো টাকায় দিলাম", "রিমা"),
    ("Sold rice to Morgan Lee for 100 rupees cash", "Morgan Lee"),
    ("Yesterday I sold two bags of rice, 100 rupees, to Kavita Rao ji in cash", "Kavita Rao"),
    ("১০০ টকাৰ চাউল নীৰজ দাক দিলোঁ নগদ", "নীৰজ"),
    ("Ananya ke liye chawal 100 rupaye cash mein diya", "Ananya"),
])
def test_arbitrary_customer_names_extracted(utterance, expected):
    assert fallback_extract_proposal(utterance, "auto").customer_name == expected


@pytest.mark.parametrize(("utterance", "language"), [
    ("রিমাকে দুই কেজি চাল একশো টাকায় নগদ দিলাম", "Bengali"),
    ("ৰিমাক দুই কেজি চাউল এশ টকাত নগদ দিলোঁ", "Assamese"),
    ("Morgan Lee को दो किलो rice 100 rupees cash में दिया", "Hindi"),
])
def test_customer_extraction_and_confirmation_link_transaction(client, utterance, language):
    prior_customers = client.get("/api/customers").json()
    proposal = client.post("/api/voice/conversational-turn-json", json={"text": utterance, "language": language}).json()
    proposed_name = proposal["transaction"]["customer_name"]
    prior_match = next((c for c in prior_customers if c["name"].casefold() == proposed_name.casefold()), None)
    if not prior_match:
        prior_match = next((c for c in prior_customers if c["name"].casefold().startswith(proposed_name.casefold() + " ")), None)
    assert proposal["transaction"]["customer_id"] == (prior_match["id"] if prior_match else None)
    txn_id = proposal["transaction"]["id"]
    approved = client.post("/api/voice/conversational-turn-json", json={
        "text": "हाँ, कर दो", "pending_transaction_id": txn_id, "language": language,
    }).json()
    assert approved["status"] == "confirmed"
    assert approved["transaction"]["customer_id"] is not None
    listed = client.get("/api/customers").json()
    assert any(c["id"] == approved["transaction"]["customer_id"] for c in listed)


def test_consecutive_sales_after_confirmation_get_fresh_ids(client):
    first = client.post("/api/voice/conversational-turn-json", json={
        "text": "Aarav ko 100 rupaye cash mein chawal diya", "language": "Hindi",
    }).json()
    one = client.post("/api/voice/conversational-turn-json", json={
        "text": "haan kar do", "pending_transaction_id": first["transaction"]["id"], "language": "Hindi",
    }).json()
    second = client.post("/api/voice/conversational-turn-json", json={
        "text": "Nisha ko 200 rupaye cash mein chawal diya", "pending_transaction_id": one["transaction"]["id"], "language": "Hindi",
    }).json()
    assert second["transaction"]["id"] != first["transaction"]["id"]
    assert second["transaction"]["status"] == "pending"


@pytest.mark.parametrize(("utterance", "language"), [
    ("রিমাকে দুই কেজি চাল একশো টাকায় দিলাম", "Bengali"),
    ("ৰিমাক দুই কেজি চাউল এশ টকাত দিলোঁ", "Assamese"),
])
def test_multilingual_sale_without_payment_keeps_context_until_cash(client, utterance, language):
    first = client.post("/api/voice/conversational-turn-json", json={"text": utterance, "language": language}).json()
    txn_id = first["transaction"]["id"]
    assert first["status"] == "needs_clarification"
    assert first["transaction"]["payment_method"] is None
    name = first["transaction"]["customer_name"]
    amount = first["transaction"]["amount"]

    second = client.post("/api/voice/conversational-turn-json", json={
        "text": "Cash", "pending_transaction_id": txn_id, "language": language,
    }).json()
    assert second["transaction"]["id"] == txn_id
    assert second["transaction"]["customer_name"] == name
    assert second["transaction"]["amount"] == amount
    assert second["transaction"]["payment_method"] == "cash"

    third = client.post("/api/voice/conversational-turn-json", json={
        "text": "হ্যাঁ", "pending_transaction_id": txn_id, "language": language,
    }).json()
    assert third["status"] == "confirmed"
    assert third["transaction"]["customer_id"] is not None


@pytest.mark.parametrize(("utterance", "name"), [
    ("Sold rice to Morgan for 100 rupees in cash.", "Morgan"),
    ("I gave rice for 100 rupees cash to Leela Das", "Leela Das"),
    ("Asha ji ko chawal 100 rupaye cash mein diya", "Asha"),
])
def test_arbitrary_customer_created_only_on_confirmation_and_visible_in_khata(client, utterance, name):
    before = client.get("/api/customers").json()
    existed = next((customer for customer in before if customer["name"].casefold() == name.casefold()), None)
    if not existed:
        existed = next((customer for customer in before if customer["name"].casefold().startswith(name.casefold() + " ")), None)
    first = client.post("/api/voice/conversational-turn-json", json={"text": utterance, "language": "English"}).json()
    txn_id = first["transaction"]["id"]
    assert first["transaction"]["customer_id"] == (existed["id"] if existed else None)
    assert first["transaction"]["customer_name"] == (existed["name"] if existed else name)
    if not existed:
        assert not any(c["name"] == name for c in client.get("/api/customers").json())
    final = client.post("/api/voice/conversational-turn-json", json={
        "text": "Yes, record it", "pending_transaction_id": txn_id, "language": "English",
    }).json()
    assert final["status"] == "confirmed"
    assert final["transaction"]["customer_id"] is not None
    assert any(c["id"] == final["transaction"]["customer_id"] for c in client.get("/api/customers").json())


def test_ambiguous_existing_customer_is_not_created_or_linked_arbitrarily(client):
    db = SessionLocal()
    seed_demo_data(db, force=True)
    db.close()
    # Two current-shop customers share a first name; a first-name-only sale
    # must stay pending until the speaker supplies a distinguishing name.
    for full_name in ("Nikhil Sen", "Nikhil Das"):
        client.post("/api/customers", json={"name": full_name})
    proposal = client.post("/api/voice/conversational-turn-json", json={
        "text": "Nikhil ko 100 rupees cash mein rice diya", "language": "Hindi",
    }).json()
    assert proposal["status"] == "needs_clarification"
    assert proposal["transaction"]["customer_id"] is None
    assert not proposal["transaction"]["category"].startswith("new_cust:")


def test_transcription_rate_limit_preserves_pending_transaction(client, monkeypatch):
    pending = client.post("/api/voice/conversational-turn-json", json={
        "text": "Sold rice to Zorawar for 100 rupees", "language": "English",
    }).json()["transaction"]

    async def rate_limited(*args, **kwargs):
        raise HTTPException(429, "provider limit")

    monkeypatch.setattr(groq_service, "transcribe", rate_limited)
    response = client.post("/api/voice/conversational-turn", data={
        "pending_transaction_id": str(pending["id"]), "language": "English",
    }, files={"audio": ("reply.webm", b"valid-ish audio bytes", "audio/webm")})
    assert response.status_code == 200
    payload = response.json()
    assert payload["intent"] == "rate_limited"
    assert payload["status"] == "retryable_error"
    assert payload["retry_operation"] == "transcription"
    assert payload["transaction"]["id"] == pending["id"]
    assert payload["transaction"]["status"] == "pending"
    assert payload["conversation_state"] == pending["conversation_state"]


def test_new_transaction_extraction_limit_falls_back_without_reusing_confirmed_id(client, monkeypatch):
    session = client.post("/api/sessions/start").json()
    first = client.post("/api/voice/conversational-turn-json", json={
        "text": "Sold rice to Tenzin for 100 rupees cash", "language": "English", "session_id": session["id"],
    }).json()["transaction"]
    confirmed = client.post("/api/voice/conversational-turn-json", json={
        "text": "Yes, record it", "pending_transaction_id": first["id"], "language": "English", "session_id": session["id"],
    }).json()
    assert confirmed["status"] == "confirmed"

    import app.services.voice as voice_service
    settings = voice_service.get_settings()
    monkeypatch.setattr(voice_service, "get_settings", lambda: settings.model_copy(update={"groq_api_key": "test-key"}))

    async def extraction_limited(*args, **kwargs):
        raise HTTPException(429, "provider limit")

    monkeypatch.setattr(groq_service, "extract", extraction_limited)
    response = client.post("/api/voice/conversational-turn-json", json={
        "text": "Sold tea to Aditi for 50 rupees cash", "language": "English", "session_id": session["id"],
    })
    assert response.status_code == 200
    recovered = response.json()
    assert recovered["status"] == "awaiting_confirmation"
    assert recovered["transaction"]["id"] != first["id"]
    assert recovered["transaction"]["amount"] == 50
    assert recovered["transaction"]["customer_name"] == "Aditi"


def test_extraction_rate_limit_fallback_handles_arbitrary_customer_and_spoken_item(client, monkeypatch):
    import app.services.voice as voice_service
    settings = voice_service.get_settings()
    monkeypatch.setattr(voice_service, "get_settings", lambda: settings.model_copy(update={"groq_api_key": "test-key"}))

    async def extraction_limited(*args, **kwargs):
        raise HTTPException(429, "provider limit")

    monkeypatch.setattr(groq_service, "extract", extraction_limited)
    response = client.post("/api/voice/conversational-turn-json", json={
        "text": "Rita ji ko 5 packet garm masala, becha, 150 rupiah cash",
        "language": "Hindi",
    })
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "awaiting_confirmation"
    assert result["transaction"]["customer_name"] == "Rita"
    assert result["transaction"]["amount"] == 150
    assert result["transaction"]["payment_method"] == "cash"
    assert result["transaction"]["items"][0]["quantity"] == 5
    assert result["transaction"]["items"][0]["product_id"] is not None
