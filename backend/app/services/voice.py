"""
HisabVani Conversational Voice Bookkeeping Service

Orchestrates multi-turn bookkeeping conversations:
1. Turn 1 (New Transaction):
   - Shopkeeper speaks an entry (audio or text transcript).
   - Audio is transcribed (Groq Whisper / fallback).
   - Details extracted (Groq LLM / fallback parser).
   - Relevant customer/product matched against shop catalog.
   - Pending transaction created.
   - Confirmation question generated in the user's preferred or detected language.
2. Turn 2+ (Confirmation / Correction / Rejection / Repeat / Clarification):
   - Shopkeeper answers via voice ("haan", "nahi", "200 rupaye tha", "dobara batao", "cancel").
   - Intent interpreted via Groq LLM with robust NLP fallback.
   - Actions:
     * Affirmative ("haan", "kar do", "yes") -> Confirm transaction atomically, update inventory/balances, return spoken success message.
     * Negative ("nahi", "mat karo", "cancel") -> Reject transaction, return spoken cancellation message.
     * Correction ("nahi 200 rupaye tha", "suresh ke naam pe") -> Update pending transaction, generate new confirmation question.
     * Repeat ("dobara batao", "repeat") -> Read back existing proposal.
     * Ambiguous / Unclear -> Ask for clarification, never save on ambiguity or silence.
"""

from decimal import Decimal
import json
import logging
import re
from typing import Any

from fastapi import HTTPException, UploadFile
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Customer,
    Product,
    Shop,
    StockAdjustmentDirection,
    Supplier,
    Transaction,
    TransactionItem,
    TransactionStatus,
    TransactionType,
)
from ..schemas import ExtractedProposal, TransactionInput, TransactionUpdate
from .accounting import (
    confirm_transaction,
    create_transaction,
    customer_balance,
    get_transaction,
    reject_transaction,
    serialize_transaction,
    supplier_balance,
    update_transaction,
)

logger = logging.getLogger(__name__)
from .groq import groq_service


# ---------------------------------------------------------------------------
# Natural Language Confirmation & Response Prompt Generators
# ---------------------------------------------------------------------------

def normalize_lang(language: str | None) -> str:
    if not language:
        return "hindi"
    l_lower = language.lower()
    if "bengali" in l_lower or "bangla" in l_lower or l_lower.startswith("bn"):
        return "bengali"
    if "assamese" in l_lower or "asamiya" in l_lower or l_lower.startswith("as"):
        return "assamese"
    if "english" in l_lower or l_lower.startswith("en"):
        return "english"
    return "hindi"


def format_amount(amount: Decimal | float | int | None) -> str:
    if amount is None:
        return "0"
    amt = Decimal(str(amount))
    return f"{int(amt)}" if amt == int(amt) else f"{amt:.2f}"


def build_confirmation_question(
    t_type: TransactionType,
    amount: Decimal | None,
    customer_name: str | None,
    supplier_name: str | None,
    category: str | None,
    payment_method: str | None,
    product_name: str | None,
    quantity: Decimal | None,
    unit: str | None,
    conversation_state: str | None,
    language: str | None,
) -> str:
    lang = normalize_lang(language)
    amt_str = format_amount(amount)
    # A new customer is held as a pending candidate until the shopkeeper
    # explicitly confirms the entry; it is still part of the read-back.
    if not customer_name and category and category.startswith("new_cust:"):
        customer_name = category.split(":", 1)[1]
    cust = customer_name or ("Grahak" if lang == "hindi" else ("Customer" if lang == "english" else "গ্রাহক"))
    supp = supplier_name or ("Supplier" if lang == "english" else "सप्लायर")
    prod = product_name or ("maal" if lang == "hindi" else ("product" if lang == "english" else "পণ্য"))
    qty_str = format_amount(quantity) if quantity else ""
    unit_str = unit or "unit"

    # State 0: Awaiting Amount
    if conversation_state == "awaiting_amount":
        if lang == "bengali":
            return f"কত টাকার {prod} দিলেন?"
        elif lang == "assamese":
            return f"কিমান টকাৰ {prod} দিলে?"
        elif lang == "english":
            return f"How much did the {prod} cost?"
        return f"Kitne rupaye ka {prod} diya?"

    # State 0.5: Awaiting Customer
    if conversation_state == "awaiting_customer":
        if lang == "bengali":
            return "উধার কার নামে লিখে রাখব?"
        elif lang == "assamese":
            return "বাকী কাৰ নামত লিখিম?"
        elif lang == "english":
            return "Under which customer's name should I record the credit?"
        return "Udhaar kiske naam par darj karna hai?"

    # State 0.6: Awaiting New Customer Confirmation
    if conversation_state == "awaiting_new_customer":
        c_disp = cust
        if lang == "bengali":
            return f"{c_disp} কি নতুন গ্রাহক? উনাকে কি নতুন খাতা হিসেবে যোগ করব?"
        elif lang == "assamese":
            return f"{c_disp} নতুন গ্ৰাহক নেকি? তেওঁৰ নামত নতুন একাউণ্ট খুলিমনে?"
        elif lang == "english":
            return f"Is {c_disp} a new customer? Shall I add them to your customer records?"
        return f"Kya {c_disp} ji naye grahak hain? Kya unka naya khata jod doon?"

    # State 1: Awaiting Payment Method
    if conversation_state == "awaiting_payment_method":
        if lang == "bengali":
            return "পেমেন্ট নগদ নাকি ইউপিআই?"
        elif lang == "assamese":
            return "পেমেন্ট নগদ আছিল নে ইউপিআই?"
        elif lang == "english":
            return "Was payment in cash or UPI?"
        return "Payment cash tha ya UPI?"

    # State 2: Awaiting Purchase Cost
    if conversation_state == "awaiting_purchase_cost":
        if lang == "bengali":
            return f"{qty_str} {unit_str} {prod}-এর স্টক যোগ করতে হবে। মোট কেনার খরচ কত হয়েছে?"
        elif lang == "assamese":
            return f"{qty_str} {unit_str} {prod}-ৰ ষ্টক যোগ কৰিবলৈ কিমান খৰচ হ'ল?"
        elif lang == "english":
            return f"Adding stock of {qty_str} {unit_str} {prod}. What is the total purchase cost?"
        return f"{qty_str} {unit_str} {prod} ka stock add karna hai. Iska total purchase cost kitna hai?"

    # State 3: Awaiting Selling Price
    if conversation_state == "awaiting_selling_price":
        unit_cost_str = amt_str
        if lang == "bengali":
            return f"প্রতি {unit_str} খরচ ₹{unit_cost_str} হলো। বিক্রির দাম কত রাখবেন?"
        elif lang == "assamese":
            return f"প্ৰতি {unit_str} খৰচ ₹{unit_cost_str} হ'ল। বিক্ৰী মূল্য কিমান ৰাখিব?"
        elif lang == "english":
            return f"Per {unit_str} cost is ₹{unit_cost_str}. What should be the selling price?"
        return f"Per {unit_str} cost ₹{unit_cost_str} hui. Selling price kitna rakhna hai?"

    # Standard Read-back questions
    if lang == "bengali":
        if t_type == TransactionType.sale:
            if payment_method == "credit":
                return f"আমি কি {cust}-এর নামে ₹{amt_str} টাকার বাকি লিখে রাখব?"
            method_str = "নগদে" if payment_method == "cash" else ("ইউপিআই-তে" if payment_method == "upi" else "")
            return f"আমি কি {cust}-এর জন্য {method_str} ₹{amt_str} টাকার বিক্রি লিখে রাখব?"
        elif t_type == TransactionType.payment:
            return f"আমি কি {cust}-এর কাছ থেকে ₹{amt_str} টাকার জমা নথিভুক্ত করব?"
        elif t_type == TransactionType.expense:
            cat_str = category or "খরচ"
            return f"আমি কি {cat_str}-এর জন্য ₹{amt_str} টাকার খরচ নথিভুক্ত করব?"
        elif t_type == TransactionType.purchase:
            s_label = f"{supp}-এর থেকে " if supplier_name else ""
            return f"আমি কি {s_label}₹{amt_str} টাকার কেনাকাটা যোগ করব?"
        elif t_type == TransactionType.stock_adjustment:
            return f"আমি কি {prod} স্টকের হিসাব পরিবর্তন করব?"
        return f"আমি কি ₹{amt_str} টাকার এই হিসাবটি লিখে রাখব?"

    elif lang == "assamese":
        if t_type == TransactionType.sale:
            if payment_method == "credit":
                return f"মই {cust}-ৰ নামত ₹{amt_str} টকাৰ বাকী লিখিমনে?"
            return f"মই ₹{amt_str} টকাৰ বিক্ৰী এন্ট্ৰি কৰিমনে?"
        elif t_type == TransactionType.payment:
            return f"মই {cust}-ৰ পৰা ₹{amt_str} টকাৰ পৰিশোধ লিখিমনে?"
        elif t_type == TransactionType.expense:
            return f"মই {category or 'খৰচ'}-ৰ বাবে ₹{amt_str} টকাৰ খৰচ লিখিমনে?"
        elif t_type == TransactionType.purchase:
            return f"মই ₹{amt_str} টকাৰ ক্ৰয় নথিভুক্ত কৰিমনে?"
        return f"মই ₹{amt_str} টকাৰ এই হিচাপটো লিখিমনে?"

    elif lang == "english":
        if t_type == TransactionType.sale:
            if payment_method == "credit":
                return f"Shall I record a credit sale of ₹{amt_str} for {cust}?"
            return f"Shall I record a sale of ₹{amt_str} received via {payment_method or 'cash'}?"
        elif t_type == TransactionType.payment:
            return f"Shall I record a repayment of ₹{amt_str} from {cust}?"
        elif t_type == TransactionType.expense:
            return f"Shall I record an expense of ₹{amt_str} for {category or 'general'}?"
        elif t_type == TransactionType.purchase:
            s_label = f"from {supp} " if supplier_name else ""
            return f"Shall I record a purchase of ₹{amt_str} {s_label}via {payment_method or 'bank'}?"
        elif t_type == TransactionType.stock_adjustment:
            return f"Shall I update stock for {prod}?"
        return f"Shall I record this entry of ₹{amt_str}?"

    # Default: Hindi / Hinglish
    if t_type == TransactionType.sale:
        if payment_method == "credit":
            detail = f"{qty_str} {unit_str} {prod}" if qty_str else prod
            return f"Kya {cust} ji ke naam par {detail} ka ₹{amt_str} ka udhaar darj kar doon?"
        method_str = "nagad" if payment_method == "cash" else ("UPI se" if payment_method == "upi" else "")
        detail = f"{qty_str} {unit_str} {prod}" if qty_str else prod
        return f"Kya {cust} ji ko {detail} ki ₹{amt_str} ki bikri {method_str} darj kar doon?"
    elif t_type == TransactionType.payment:
        return f"Kya {cust} ji se ₹{amt_str} ki vasooli darj kar doon?"
    elif t_type == TransactionType.expense:
        cat_str = category or "kharcha"
        return f"Kya {cat_str} ke liye ₹{amt_str} ka kharcha darj kar doon?"
    elif t_type == TransactionType.purchase:
        s_label = f"{supp} se " if supplier_name else ""
        m_label = f"{payment_method} se " if payment_method else ""
        return f"Kya {s_label}₹{amt_str} ki khareed {m_label}darj kar doon?"
    elif t_type == TransactionType.stock_adjustment:
        return f"Kya {prod} ka stock badlav darj kar doon?"
    return f"Kya ₹{amt_str} ka hisaab darj kar doon?"


def build_confirmed_response(txn: Transaction, language: str | None) -> str:
    lang = normalize_lang(language)
    amt_str = format_amount(txn.amount)
    cust = txn.customer.name if txn.customer else ""
    supp = txn.supplier.name if txn.supplier else ""
    method = (txn.payment_method or "cash").upper()

    if lang == "bengali":
        if cust:
            return f"ঠিক আছে, {cust}-এর ₹{amt_str} টাকার {method} হিসাব নথিভুক্ত করা হয়েছে।"
        if supp:
            return f"ঠিক আছে, {supp}-এর থেকে ₹{amt_str} টাকার কেনাকাটা নথিভুক্ত করা হয়েছে।"
        return f"ঠিক আছে, ₹{amt_str} টাকার হিসাব নথিভুক্ত করা হয়েছে।"
    elif lang == "assamese":
        if cust:
            return f"ঠিক আছে, {cust}-ৰ ₹{amt_str} টকাৰ হিচাপ লিখা হ'ল।"
        return f"ঠিক আছে, ₹{amt_str} টকাৰ হিচাপ লিখা হ'ল।"
    elif lang == "english":
        if cust:
            return f"Done, the {method} transaction of ₹{amt_str} for {cust} has been confirmed."
        if supp:
            return f"Done, the purchase of ₹{amt_str} from {supp} has been confirmed."
        return f"Done, the transaction of ₹{amt_str} has been confirmed."

    # Hindi / Hinglish
    if txn.type == TransactionType.sale and cust:
        return f"Theek hai, {cust} ji ki ₹{amt_str} ki {method} sale darj ho gaya hai."
    elif txn.type == TransactionType.payment and cust:
        return f"Theek hai, {cust} ji se ₹{amt_str} ki vasooli darj ho gaya hai."
    elif txn.type == TransactionType.purchase and supp:
        return f"Theek hai, {supp} se ₹{amt_str} ki khareed darj ho gaya hai."
    elif cust:
        return f"Theek hai, {cust} ji ka ₹{amt_str} ka hisaab darj ho gaya hai."
    return f"Theek hai, ₹{amt_str} ka hisaab darj ho gaya hai."


def build_rejected_response(language: str | None) -> str:
    lang = normalize_lang(language)
    if lang == "bengali":
        return "ঠিক আছে, এই হিসাবটি বাতিল করা হলো।"
    elif lang == "assamese":
        return "ঠিক আছে, এই এন্ট্ৰিটো বাতিল কৰা হ'ল।"
    elif lang == "english":
        return "Understood, this transaction has been cancelled."
    return "Theek hai, yeh hisaab darj nahi kiya gaya."


def build_clarification_response(question: str | None, language: str | None) -> str:
    if question:
        return question
    lang = normalize_lang(language)
    if lang == "bengali":
        return "দয়া করে গ্রাহকের নাম বা টাকার অঙ্ক পরিষ্কার করে বলুন।"
    elif lang == "assamese":
        return "অনুগ্ৰহ কৰি গ্ৰাহকৰ নাম বা টকাৰ পৰিমাণ স্পষ্টকৈ কওক।"
    elif lang == "english":
        return "Please clarify the customer name or amount."
    return "Kripya grahak ka naam ya rashi dobara saaf batayein."


# ---------------------------------------------------------------------------
# Natural Language Fallback Parser (Robust Multilingual Rule-Based NLP)
# ---------------------------------------------------------------------------

def parse_conversational_intent_fallback(transcript: str, pending_txn: Transaction | None) -> dict[str, Any]:
    text = transcript.lower().strip()
    cleaned = re.sub(r"[।,?!]", " ", text)
    state = pending_txn.conversation_state if pending_txn else None

    # Ambiguous or hesitation patterns must be checked first so they never accidentally confirm/reject
    ambiguous_patterns = [
        r"\b(shayad|baad mein|bad mein|dekhenge|dekh lenge|kal|pata nahi|maloom nahi|sochte hain|ruk jao|thahar|maybe|later|not sure|dont know|don't know|later on)\b",
        r"(হয়তো|পাছত|পাছত চাম|নাজানো|ভাবি চাম)",
        r"(বোধহয়|পরে|পরে দেখব|জানি না|ভেবে দেখছি)",
    ]
    for pat in ambiguous_patterns:
        if re.search(pat, text):
            return {"intent": "unknown", "corrected_fields": {}, "reason": "Ambiguous hesitation detected"}

    # Check state-specific intents:
    if state == "awaiting_customer":
        extracted = fallback_extract_proposal(transcript)
        if extracted.customer_name:
            return {"intent": "correct", "corrected_fields": {"customer_name": extracted.customer_name}, "reason": "Customer provided"}
    # 0. Awaiting amount
    if state == "awaiting_amount" or (pending_txn and pending_txn.amount is None):
        # Support Indic numerals (০-৯)
        indic_digit_map = {'০': '0', '১': '1', '২': '2', '৩': '3', '৪': '4', '৫': '5', '৬': '6', '৭': '7', '৮': '8', '৯': '9'}
        indic_normalized = text
        for idig, adig in indic_digit_map.items():
            indic_normalized = indic_normalized.replace(idig, adig)

        word_num_map = {
            "hazaar": 1000, "hajar": 1000, "হাজাৰ": 1000, "হাজার": 1000, "thousand": 1000, "one thousand": 1000, "ek hazaar": 1000, "ek hajar": 1000, "এক হাজার": 1000, "এক হাজাৰ": 1000,
            "panch sau": 500, "paanch sau": 500, "panch sho": 500, "পাঁচশ": 500, "পাঁচশো": 500,
            "char sau": 400, "char sho": 400, "চাৰিশ": 400, "চারশো": 400,
            "tin sau": 300, "teen sau": 300, "তিনশ": 300, "তিনশো": 300,
            "do sau": 200, "dui sho": 200, "দুইশ": 200, "দুশ": 200, "দুশো": 200,
            "dedh sau": 150, "deedh sau": 150, "দেড়শো": 150, "দেৰশ": 150,
            "sau": 100, "eksho": 100, "ek sau": 100, "এশ": 100, "একশো": 100, "one hundred": 100, "hundred": 100,
            "pachaas": 50, "pachas": 50, "পঁচাশ": 50, "পঞ্চাশ": 50, "fifty": 50,
        }
        for w, val in word_num_map.items():
            if w in indic_normalized:
                return {"intent": "provide_amount", "corrected_fields": {"amount": Decimal(str(val))}, "reason": "Provided amount word"}
        amt_match = re.search(r"(\d+(?:\.\d+)?)", indic_normalized)
        if amt_match:
            return {"intent": "provide_amount", "corrected_fields": {"amount": Decimal(amt_match.group(1))}, "reason": "Provided amount"}

    # 1. Awaiting payment method
    if state == "awaiting_payment_method" or (pending_txn and pending_txn.payment_method is None):
        # ASR commonly transcribes UPI as UPA or separates its letters.  Keep
        # this normalization context-bound so ordinary words are unaffected.
        if re.search(r"\b(upi|upa|u\s*p\s*[ia]|online|gpay|phonepe|paytm|scanner|qr)\b|यू\s*पी\s*आई", text):
            return {"intent": "provide_payment_method", "corrected_fields": {"payment_method": "upi"}, "reason": "Provided UPI"}
        elif re.search(r"\b(nagad|cash|rokad|haath me|নগদ)\b", text):
            return {"intent": "provide_payment_method", "corrected_fields": {"payment_method": "cash"}, "reason": "Provided cash"}
        elif re.search(r"\b(udhaar|baaki|baki|credit|khata|বাকী|বাকি)\b", text):
            return {"intent": "provide_payment_method", "corrected_fields": {"payment_method": "credit"}, "reason": "Provided credit"}
        elif re.search(r"\b(bank|cheque|neft)\b", text):
            return {"intent": "provide_payment_method", "corrected_fields": {"payment_method": "bank"}, "reason": "Provided bank"}

    # 2. Awaiting purchase cost
    if state == "awaiting_purchase_cost":
        amt_match = re.search(r"(\d+(?:\.\d+)?)", text)
        if amt_match:
            return {"intent": "provide_cost", "corrected_fields": {"cost": Decimal(amt_match.group(1))}, "reason": "Provided cost"}

    # 3. Awaiting selling price
    if state == "awaiting_selling_price":
        amt_match = re.search(r"(\d+(?:\.\d+)?)", text)
        if amt_match:
            return {"intent": "provide_selling_price", "corrected_fields": {"selling_price": Decimal(amt_match.group(1))}, "reason": "Provided selling price"}

    # Correction with amount (e.g., "Nahi, 150 rupaye", "Nahi 200", "150 rupaye")
    has_amount_correction = bool(re.search(r"\b(\d+)\s*(rupaye|rs|rupee|taka|tok|টকা|টাকা)?\b", text))
    if re.search(r"\b(nahi|no|na|নহয়|না)\b", text) and has_amount_correction:
        num = re.search(r"\b(\d+)\b", text)
        if num:
            return {
                "intent": "correct",
                "corrected_fields": {"amount": Decimal(num.group(1))},
                "reason": "Correction with negation prefix",
            }

    # Correction of payment method.  Check the replacement that follows the
    # negation first: "UPI nahi, cash" must not be classified as UPI merely
    # because that word appears first.
    if re.search(r"\b(?:upi|upa)\s+(?:nahi|nahin|no)\s*,?\s*(?:cash|nagad|rokad)\b", text):
        return {"intent": "correct", "corrected_fields": {"payment_method": "cash"}, "reason": "Correction to cash"}
    if re.search(r"\b(?:cash|nagad|rokad)\s+(?:nahi|nahin|no)\s*,?\s*(?:upi|upa)\b", text):
        return {"intent": "correct", "corrected_fields": {"payment_method": "upi"}, "reason": "Correction to UPI"}
    if "upi" in text and ("nahi" in text or "cash" in text or "না" in text or "নহয়" in text):
        return {"intent": "correct", "corrected_fields": {"payment_method": "upi"}, "reason": "Correction to UPI"}
    if "cash" in text and ("nahi" in text or "upi" in text or "না" in text or "নহয়" in text):
        return {"intent": "correct", "corrected_fields": {"payment_method": "cash"}, "reason": "Correction to cash"}

    # Correction of customer name (e.g. "Ramesh nahi, Suresh", "Suresh ke naam pe", "Suresh ko")
    cust_corr = re.search(r"(?:nahi|not|নয়|নহয়)?\s*,?\s*([A-Z\u0900-\u097F][a-zA-Z\u0900-\u097F]{2,15})\s+(?:ji|ke\s+naam|ko|er\s+naam|r\s+nam)", transcript)
    if cust_corr:
        cand_cust = cust_corr.group(1).strip()
        if cand_cust.lower() not in {"cash", "upi", "credit", "maal", "stock", "rupaye", "rupees", "taka"}:
            return {"intent": "correct", "corrected_fields": {"customer_name": cand_cust}, "reason": "Customer name correction detected"}

    # Affirmative patterns: "haan", "kar do", "theek hai", "yes", etc.
    affirmative_patterns = [
        r"\b(haan|ji haan|haa|ha|kar do|kardo|kar dijiye|theek hai|thik hai|sahi hai|pakka|save|save karo|darj karo|confirm|ok|done|yes|yep|yeah|proceed|sure|go ahead)\b",
        r"(হ্যাঁ|হাঁ|করো|করে দাও|ঠিক আছে|হুম)",
        r"(হয়|কৰা|লিখা|ঠিক আছে)",
    ]
    for pat in affirmative_patterns:
        if re.search(pat, text):
            num_match = re.search(r"\b(\d+)\b", text)
            if num_match and pending_txn and pending_txn.amount and int(num_match.group(1)) != int(pending_txn.amount):
                return {
                    "intent": "correct",
                    "corrected_fields": {"amount": Decimal(num_match.group(1))},
                    "reason": "Affirmation with updated amount",
                }
            return {"intent": "confirm", "corrected_fields": {}, "reason": "Affirmative phrase recognized"}

    # Rejection patterns
    rejection_patterns = [
        r"\b(nahi|mat karo|mat kardo|cancel|cancel karo|radd karo|ruk jao|chhor do|chhod do|no|nope|don't save|dont save|reject|abort|stop)\b",
        r"(না|করো না|বাতিল|দরকার নেই)",
        r"(নহয়|নকৰিবা|বাতিল)",
    ]
    for pat in rejection_patterns:
        if re.search(pat, text):
            return {"intent": "reject", "corrected_fields": {}, "reason": "Rejection phrase recognized"}

    # Repeat patterns
    repeat_patterns = [
        r"\b(dobara|phir se|fir se|kya tha|sunao|repeat|say again|what was it)\b",
        r"(আবার বলো|পুনরায় বলো)",
        r"(আকৌ কোৱা|আকৌ কওক)",
    ]
    for pat in repeat_patterns:
        if re.search(pat, text):
            return {"intent": "repeat", "corrected_fields": {}, "reason": "Repeat phrase recognized"}

    # Correction or direct amount given
    num_match = re.search(r"\b(\d+)\b", text)
    if num_match:
        if pending_txn and pending_txn.amount is None:
            return {
                "intent": "provide_amount",
                "corrected_fields": {"amount": Decimal(num_match.group(1))},
                "reason": "Detected number for missing amount",
            }
        return {
            "intent": "correct",
            "corrected_fields": {"amount": Decimal(num_match.group(1))},
            "reason": "Detected number for amount correction",
        }

    # Ambiguous or unknown
    return {"intent": "unknown", "corrected_fields": {}, "reason": "Ambiguous response"}


def _explicit_pending_response(transcript: str, pending_txn: Transaction) -> dict[str, Any] | None:
    """Resolve unmistakable short replies before an LLM can lose turn context."""
    text = transcript.lower().strip()
    if pending_txn.conversation_state == "awaiting_payment_method":
        if re.search(r"\b(upi|upa|u\s*p\s*[ia])\b|यू\s*पी\s*आई", text):
            return {"intent": "provide_payment_method", "corrected_fields": {"payment_method": "upi"}, "reason": "Contextual UPI ASR normalization"}

    negatives = (r"\b(nahi|nahin|no|cancel|mat karo|reject|stop)\b", r"(ना|नहीं|नहि|বাতিল|নহয়)")
    if any(re.search(pattern, text) for pattern in negatives):
        return None  # corrections/rejections must be interpreted, never forced to confirm
    affirmatives = (
        r"\b(haan|han|haa|ha|kar do|kardo|kar d[o|e]|ji|bilkul|theek hai|thik hai|yes|yeah|confirm)\b",
        r"(हाँ|हां|हा|हाँ कर दो|कर दो|जी|बिल्कुल|ठीक है)",
    )
    if pending_txn.conversation_state == "awaiting_confirmation" and any(re.search(pattern, text) for pattern in affirmatives):
        return {"intent": "confirm", "corrected_fields": {}, "reason": "Explicit confirmation of complete pending entry"}
    return None


def _required_conversation_state(txn: Transaction) -> str | None:
    """Return the next missing requirement without discarding prior fields."""
    if txn.type in {TransactionType.sale, TransactionType.expense, TransactionType.purchase, TransactionType.payment} and txn.amount is None:
        return "awaiting_amount"
    if txn.type == TransactionType.sale and not txn.payment_method:
        return "awaiting_payment_method"
    if txn.type == TransactionType.sale and txn.payment_method == "credit" and not txn.customer_id and not (txn.category or "").startswith("new_cust:"):
        return "awaiting_customer"
    return None


def _clean_customer_name(name: str) -> str:
    """Remove spoken honorifics without changing the customer name itself."""
    return re.sub(
        r"\b(ji|sahab|saab|bhai|bhaiya|da|didi|uncle|chachu)\b",
        "",
        name,
        flags=re.IGNORECASE,
    ).strip()


def _matching_customers(db: Session, shop_id: int, candidate_name: str) -> list[Customer]:
    """Return safe customer matches; never choose arbitrarily among duplicates."""
    clean_name = _clean_customer_name(candidate_name)
    if not clean_name:
        return []
    customers = list(db.scalars(select(Customer).where(Customer.shop_id == shop_id)))
    exact = [customer for customer in customers if customer.name.strip().casefold() == clean_name.casefold()]
    if exact:
        return exact

    # "Rajesh" may safely resolve to "Rajesh Sharma" only when there is one
    # such first-name match. Multiple people with the same first name must be
    # clarified instead of silently merging their ledger histories.
    if len(clean_name.split()) == 1:
        first_name_matches = [
            customer
            for customer in customers
            if customer.name.strip().split() and customer.name.strip().split()[0].casefold() == clean_name.casefold()
        ]
        return first_name_matches
    return []


def _looks_like_new_transaction(text: str) -> bool:
    return bool(re.search(r"\b(sold|sell|diya|d[ií]l[aã]m|becha|bikri|gave|লেন|দিলাম|দিলোঁ|দিলে|বিক্ৰী|বেচি|দিয়া|দিলেন)\b", text, re.IGNORECASE))


def fallback_extract_proposal(
    transcript: str, language: str | None = None, context: dict | None = None
) -> ExtractedProposal:
    text = transcript.strip()
    t_lower = text.lower()

    t_type = TransactionType.sale
    payment_method = None
    category = None

    # Detect stock addition / restocking by voice
    is_stock_addition = bool(
        re.search(r"\b(stock\s+(?:aay?a|aay?i|add|aaya|aya)|maal\s+(?:aay?a|aay?i|add|aaya|aya)|restock|stock\s+badh(?:aao|ao))\b", t_lower)
        or re.search(r"\b(\d+(?:\.\d+)?)\s*(?:kg|kilo|packet|litre|piece|pcs|pkt)\s*(?:ka\s+)?stock\b", t_lower)
        or ("stock" in t_lower and ("add" in t_lower or "aaya" in t_lower or "aya" in t_lower))
    )

    if re.search(r"\b(kharcha|expense|petrol|bill|kiraya|rent|bijli|bhaada)\b", t_lower):
        t_type = TransactionType.expense
        if "petrol" in t_lower:
            category = "transport"
        elif "rent" in t_lower or "kiraya" in t_lower:
            category = "rent"
        elif "bijli" in t_lower or "electricity" in t_lower:
            category = "utilities"
        else:
            category = "general"
        payment_method = "cash"
    elif is_stock_addition or re.search(r"\b(kharidi|kharida|bought|purchase|wholesale)\b", t_lower):
        t_type = TransactionType.purchase
    elif re.search(r"\b(jama|repay|ghurai|ghurae|wapas|chukaya|vasooli|paid back)\b", t_lower):
        t_type = TransactionType.payment
        payment_method = "cash"
    elif re.search(r"\b(kharab|damage|wastage|spoil|chooha|rat)\b", t_lower):
        t_type = TransactionType.stock_adjustment
    else:
        t_type = TransactionType.sale

    # Payment method detection
    if re.search(r"\b(udhaar|baaki|baki|credit)\b|(বাকী|বাকি|উধাৰ)", t_lower):
        payment_method = "credit"
    # Whisper can render UPI as "UPA" or as spaced Devanagari letters.  These
    # variants are only interpreted as a payment method in a transaction.
    elif re.search(r"\b(upi|upa|u\s*p\s*[ia]|gpay|phonepe|paytm|online)\b|(ইউপিআই|ইউ পি আই|ইউপিএ|यू\s*पी\s*आई)", t_lower):
        payment_method = "upi"
    elif re.search(r"\b(bank|cheque|neft)\b|(বেংক|ব্যাংক)", t_lower):
        payment_method = "bank"
    elif re.search(r"\b(nagad|cash)\b|(নগদ|নগদে|নকদ|ক্যাশ)", t_lower):
        payment_method = "cash"

    # Amount extraction
    amount = None
    money_match = re.search(r"(?:rs\.?|₹|inr)\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:rupaye|rupiya|rupiah|rupees?|rs\.?|₹|/-|টকা|টাকা)", t_lower)
    if money_match:
        val = money_match.group(1) or money_match.group(2)
        try:
            amount = Decimal(val)
        except Exception:
            pass
    elif not is_stock_addition:
        word_amounts = [
            (r"\b(paanch\s*sau|panch\s*sau|panch\s*sho)\b|(পাঁচশ|পাঁচশো|500)", 500),
            (r"\b(char\s*sau|char\s*sho)\b|(চাৰিশ|চারশো|400)", 400),
            (r"\b(teen\s*sau|tin\s*sho)\b|(তিনশ|তিনশো|300)", 300),
            (r"\b(dhai\s*sau|arhai\s*sho)\b|(আঢ়ৈশ|আড়াইশো|250)", 250),
            (r"\b(do\s*sau|dui\s*sho)\b|(দুশ|দুশো|200)", 200),
            (r"\b(dedh\s*sau|deedh\s*sau|der\s*sho)\b|(দেড়শো|দেৰশ|150)", 150),
            (r"\b(ek\s*sau|sau|eksho|ek\s*sho)\b|(এশ|একশো|একশ|100)", 100),
            (r"\b(pachaas|pachas)\b|(পঞ্চাশ|50)", 50),
        ]
        for pat, val in word_amounts:
            if re.search(pat, t_lower):
                amount = Decimal(val)
                break
        if amount is None:
            num_without_unit = re.search(r"\b(\d+(?:\.\d+)?)\b(?!\s*(?:kg|kilo|packet|litre|piece|pcs|pkt)\b)", t_lower)
            if num_without_unit:
                try:
                    amount = Decimal(num_without_unit.group(1))
                except Exception:
                    pass

    # Supplier Name extraction
    supplier_name = None
    known_suppliers = ["Gupta Traders", "Kolkata Wholesale", "Sharma & Sons Dairy", "Assam Tea Distributors", "Agrawal Trading"]
    for supp in known_suppliers:
        supp_token = supp.split()[0].lower()
        if supp_token in t_lower and ("traders" in t_lower or "se" in t_lower or "wholesale" in t_lower):
            supplier_name = supp
            break

    # Extract arbitrary proper-name phrases around common customer markers.
    # Keep this language-neutral for names in Latin, Devanagari, Assamese or
    # Bengali scripts, and exclude transaction vocabulary.
    customer_name = None
    honorifics = r"(?:ji|jee|sahab|saab|bhai|bhaiya|da|didi|uncle|chachu)"
    name_chars = r"[A-Za-z\u0900-\u097F\u0980-\u09FF][A-Za-z\u0900-\u097F\u0980-\u09FF.'’-]*"
    name_patterns = [
        rf"([\u0980-\u09FF]+?)\s*দা(?:ক)?(?=\s|$)",
        rf"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){{0,2}})\s+(?:ji|jee|sahab|saab|bhai|bhaiya|da|didi|ko|को|কে|ক|ৰ|के\s+लिए|ke\s+liye)",
        rf"({name_chars}(?:\s+{name_chars}){{0,2}})\s+(?:ji|jee|sahab|saab|bhai|bhaiya|দা|দিদি|দাদা|বাবু)\b",
        rf"(?:ko|to)\s+({name_chars}(?:\s+{name_chars}){{0,1}})(?=\s+(?:for|को|কে|কো|₹|\d|rice|chawal|চাল|চাউল|sold|sell|gave|delivered))",
        rf"for\s+({name_chars}(?:\s+{name_chars}){{0,1}})(?=\s*(?:$|₹|\d))",
        rf"({name_chars}(?:\s+{name_chars}){{0,1}})\s+ke\s+naam\s+par",
        rf"({name_chars}(?:\s+{name_chars}){{0,2}})\s+(?:ৰ নামত|এর নামে|এর জন্য|ৰ বাবে)",
        rf"({name_chars}(?:\s+{name_chars}){{0,2}})(?:কে|ক)\s*(?=(?:দিল|বিক্ৰী|চাউল|চাল|₹|\d))",
        rf"([A-Za-z\u0980-\u09FF]+?)(?:কে|ক)\s*",
        rf"([\u0980-\u09FF]+?)\s*(?:দা|দাদা|দিদি)(?=\s)",
        rf"([\u0980-\u09FF]+?)(?:ক|কলৈ)\s+",
    ]
    stop_words = {"cash", "upi", "upa", "credit", "udhaar", "baaki", "baki", "rice", "chawal", "dal", "sugar", "salt", "soap", "biscuit", "packet", "rupees", "rupaye", "taka", "nagad", "maal", "customer", "grahak", "sale", "sold", "becha", "diya", "dilam", "দিলাম", "দিলোঁ", "দিলে", "টাকা", "টকাত", "নগদ", "বিক্ৰী", "for", "to", "ko", "में", "मेंदिया"}
    if not supplier_name:
        for pattern in name_patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                candidate = _clean_customer_name(match.group(1).strip(" .,'’"))
                candidate = re.sub(r"\s+(?:ji|jee|sahab|saab|bhai|bhaiya|da|didi|uncle|chachu)$", "", candidate, flags=re.IGNORECASE)
                candidate = re.sub(r"\s+(?:for|to|ko)$", "", candidate, flags=re.IGNORECASE)
                if candidate.casefold() not in stop_words and not any(part.casefold() in stop_words for part in candidate.split()):
                    customer_name = candidate
                    break
    # Natural English and code-switched word orders often place product and
    # amount before the customer ("sold rice to Morgan for 100"). Extract the
    # phrase bounded by a customer marker and the next transaction marker.
    if not customer_name and not supplier_name:
        latin_name = r"[A-Za-z][A-Za-z.'’-]*(?:\s+[A-Za-z][A-Za-z.'’-]*){0,2}"
        marker_patterns = (
            rf"\b(?:to|for|customer\s+(?:named|called))\s+({latin_name}?)(?=\s+(?:for|with|on|at|in|cash|upi|credit|udhaar|baaki|sold|sell|gave|diya|dilam|₹|\d)|[।,;]|$)",
            rf"\b({latin_name}?)\s+ke\s+liye\b",
            rf"({latin_name}?)\s+(?:জি|দা|দিদি|কে|ক|কো|কলৈ|ৰ নামত|کے نام)\b",
            rf"({latin_name}?)\s+(?:ko|ji|jee|sahab|saab|bhai|bhaiya|didi|uncle)\b",
        )
        for pattern in marker_patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                candidate = re.sub(r"\s+(?:for|with|on|at|in|to|ko)$", "", match.group(1).strip(" .,'’"), flags=re.IGNORECASE)
                if candidate.casefold() not in stop_words and not any(part.casefold() in stop_words for part in candidate.split()):
                    customer_name = candidate
                    break
    if customer_name:
        customer_name = re.sub(r"\s+(?:ji|jee|sahab|saab|bhai|bhaiya|da|didi|uncle|chachu)$", "", customer_name, flags=re.IGNORECASE).strip()

    # Product Name extraction
    product_name = None
    known_prods = [
        "Basmati Rice", "Rice", "Chawal", "Toor Dal", "Moong Dal", "Dal",
        "Atta (Wheat Flour)", "Atta", "Mustard Oil", "Oil", "Sarson Tel", "Sugar", "Cheeni",
        "Salt", "Tata Salt", "Namak", "Tea Leaves (Chai Patti)", "Tea Leaves", "Chai Patti", "Chai",
        "Soap", "Bath Soap", "Sabun", "Detergent", "Washing Powder",
        "Toothpaste", "Haldi", "Mirch", "Marie Gold Biscuits", "Biscuit",
        "Maggi", "Ghee", "Desi Ghee", "Taaza Milk", "Milk", "Garam Masala", "Garm Masala",
        "চাউল", "চাল", "চেনি", "চিনি", "ডাল", "তেল", "গাখীৰ", "দুধ", "নিমখ", "লবণ", "আটা", "চাবোন", "সাবান", "চা",
    ]
    if context and context.get("products"):
        # Shop-specific catalog names let the offline fallback recognize more
        # than the built-in demo vocabulary while retaining exact phrase match.
        known_prods = sorted(set(known_prods + context["products"]), key=len, reverse=True)
    for prod in known_prods:
        if prod.lower() in t_lower:
            product_name = prod
            break

    # Quantity extraction
    quantity = None
    indic_quantities = [
        (r"(?:পাঁচ|5|paanch)\s*(?:কেজি|কেজী|কেচি|kg|kilo|litre|লিটার|লিতাৰ|packet|প্যাকেট)", 5),
        (r"(?:চাৰি|চার|4|char)\s*(?:কেজি|কেজী|কেচি|kg|kilo|litre|লিটার|লিতাৰ|packet|প্যাকেট)", 4),
        (r"(?:তিন|3|teen)\s*(?:কেজি|কেজী|কেচি|kg|kilo|litre|লিটার|লিতাৰ|packet|প্যাকেট)", 3),
        (r"(?:দুই|2|do)\s*(?:কেজি|কেজী|কেচি|kg|kilo|litre|লিটার|লিতাৰ|packet|প্যাকেট)", 2),
        (r"(?:এক|1|ek)\s*(?:কেজি|কেজী|কেচি|kg|kilo|litre|লিটার|লিতাৰ|packet|প্যাকেট)", 1),
    ]
    for pat, q in indic_quantities:
        if re.search(pat, t_lower):
            quantity = Decimal(q)
            break
    if not quantity:
        qty_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|kilo|packet|litre|piece|pcs|pkt|কেজি|কেজী|কেচি|পেকেট|প্যাকেট|লিতাৰ|লিটার)\b", t_lower)
        if qty_match:
            try:
                quantity = Decimal(qty_match.group(1))
            except Exception:
                pass
    elif is_stock_addition and not amount:
        lone_num = re.search(r"\b(\d+(?:\.\d+)?)\b", t_lower)
        if lone_num:
            try:
                quantity = Decimal(lone_num.group(1))
            except Exception:
                pass
    elif is_stock_addition and amount:
        quantity = Decimal("1")

    clarification_needed = False
    clarification_question = None

    if t_type == TransactionType.sale and payment_method == "credit" and not customer_name:
        clarification_needed = True
        clarification_question = "Udhaar ke liye grahak ka naam batayein."
    elif not amount and not is_stock_addition and t_type != TransactionType.stock_adjustment:
        clarification_needed = True
        clarification_question = "Kripya rashi (rupaye) batayein."

    return ExtractedProposal(
        type=t_type,
        amount=amount,
        payment_method=payment_method,
        customer_name=customer_name,
        supplier_name=supplier_name,
        category=category,
        product_name=product_name,
        quantity=quantity,
        language=language or "Hindi",
        is_transaction=True,
        clarification_needed=clarification_needed,
        clarification_question=clarification_question,
    )


# ---------------------------------------------------------------------------
# Conversational Turn Processor
# ---------------------------------------------------------------------------

async def interpret_conversational_intent(
    transcript: str,
    pending_txn: Transaction | None,
    language: str | None,
) -> dict[str, Any]:
    # Short replies are where an LLM is most likely to lose the question that
    # preceded them.  Resolve deterministic, context-bound answers first and
    # reserve the model for genuinely open-ended corrections.
    fallback = parse_conversational_intent_fallback(transcript, pending_txn)
    if fallback["intent"] != "unknown":
        return fallback

    key = get_settings().groq_api_key
    if not key or not pending_txn:
        return fallback

    prod_label = pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else "maal"
    sys_prompt = (
        "You are an assistant for an Indian Kirana shopkeeper bookkeeping app (HisabVani). "
        "The shopkeeper was just presented with a transaction or question awaiting response:\n"
        f"- Type: {pending_txn.type}\n"
        f"- Amount: ₹{pending_txn.amount if pending_txn.amount is not None else 'MISSING'}\n"
        f"- Customer: {pending_txn.customer.name if pending_txn.customer else 'None'}\n"
        f"- Product: {prod_label}\n"
        f"- Payment Method: {pending_txn.payment_method if pending_txn.payment_method else 'MISSING'}\n"
        f"- State: {pending_txn.conversation_state}\n"
        f"- Clarification Needed: {pending_txn.clarification_needed}\n\n"
        "The shopkeeper speaks in Hindi, Bengali, Assamese, or English.\n"
        "Determine their intent according to what was asked:\n"
        "- 'provide_amount': Providing missing amount (e.g., '100 rupaye', 'sau rupaye', '100', 'একশো টাকা', 'এশ টকা') -> set corrected_fields: {'amount': number}\n"
        "- 'provide_payment_method': Providing payment method (e.g., 'UPI', 'cash', 'nagad', 'নগদ', 'udhaar') -> set corrected_fields: {'payment_method': 'upi'|'cash'|'credit'|'bank'}\n"
        "- 'provide_cost': Number for restock purchase cost\n"
        "- 'provide_selling_price': Number for selling price\n"
        "- 'correct': Changing a value (e.g., 'Nahi, 150 rupaye' -> set corrected_fields: {'amount': 150}; 'Ramesh nahi, Suresh' -> set corrected_fields: {'customer_name': 'Suresh'})\n"
        "- 'confirm': Affirmative confirmation (e.g., 'haan', 'kar do', 'theek hai', 'yes', 'হয়', 'হ্যাঁ', 'ok', 'pakka')\n"
        "- 'reject': Explicit cancellation/rejection (e.g., 'nahi', 'mat karo', 'cancel', 'না', 'নহয়', 'chhor do')\n"
        "- 'repeat': Asking to repeat (e.g., 'dobara batao', 'repeat', 'phir se bolo', 'আকৌ কোৱা', 'আবার বলো')\n"
        "- 'unknown': Ambiguous, hesitation, irrelevant, or unclear (e.g., 'shayad baad mein', 'pata nahi', 'dekhenge') -> NEVER guess or confirm.\n\n"
        "Return strict JSON: {\"intent\": \"...\", \"corrected_fields\": {}, \"explanation\": \"...\"}"
    )

    try:
        async with httpx.AsyncClient(timeout=25) as client:
            resp = await client.post(
                f"{groq_service.base_url}/chat/completions",
                headers={**groq_service.headers(), "Content-Type": "application/json"},
                json={
                    "model": get_settings().groq_extraction_model,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": transcript},
                    ],
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                },
            )
        resp.raise_for_status()
        data = json.loads(resp.json()["choices"][0]["message"]["content"])
        intent = data.get("intent", "unknown")
        corrected = {k: v for k, v in (data.get("corrected_fields") or {}).items() if v is not None}
        return {"intent": intent, "corrected_fields": corrected, "reason": data.get("explanation", "")}
    except Exception:
        return parse_conversational_intent_fallback(transcript, pending_txn)


async def handle_conversational_turn(
    db: Session,
    shop: Shop,
    audio: UploadFile | None = None,
    text: str | None = None,
    pending_transaction_id: int | None = None,
    language: str | None = None,
    session_id: int | None = None,
) -> dict[str, Any]:
    # Load the pending entry before touching audio.  A silent/short VAD slice
    # must be able to repeat the existing question; previously this branch
    # referenced an uninitialised local and was surfaced to the browser as 503.
    pending_txn: Transaction | None = None
    if pending_transaction_id:
        pending_txn = db.scalar(
            select(Transaction).where(Transaction.id == pending_transaction_id, Transaction.shop_id == shop.id)
        )

    # 1. Obtain transcript
    transcript = ""
    # Determine if user explicitly selected language
    user_explicit = None
    if language and language.lower().strip() not in {"auto", "detect", "auto-detect", "unknown", ""}:
        user_explicit = language
    elif shop.preferred_language and shop.preferred_language.lower().strip() not in {"auto", "detect", "auto-detect", "unknown", ""}:
        user_explicit = shop.preferred_language

    detected_lang = user_explicit or "Hindi"

    if audio:
        try:
            content = await audio.read()
            # Do not discard short acknowledgements; Whisper receives the
            # actual recording and is the authority on whether speech exists.
            if not content or len(content) < 8:
                # Empty or too small audio slice (e.g. ambient silence or VAD blip)
                prompt_msg = (
                    build_confirmation_question(
                        pending_txn.type, pending_txn.amount,
                        pending_txn.customer.name if pending_txn.customer else None,
                        pending_txn.supplier.name if pending_txn.supplier else None,
                        pending_txn.category, pending_txn.payment_method,
                        pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else None,
                        pending_txn.items[0].quantity if pending_txn.items else None,
                        pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else None,
                        pending_txn.conversation_state, detected_lang,
                    )
                    if pending_txn
                    else build_clarification_response("Awaaz saaf nahi aayi. Kripya dobara kahein.", detected_lang)
                )
                return {
                    "transcript": "",
                    "language": detected_lang,
                    "intent": "no_speech",
                    "status": "needs_clarification" if (pending_txn and pending_txn.clarification_needed) else ("awaiting_confirmation" if pending_txn else "needs_clarification"),
                    "conversation_state": pending_txn.conversation_state if pending_txn else None,
                    "prompt_message": prompt_msg,
                    "transaction": serialize_transaction(pending_txn) if pending_txn else None,
                    "ai_configured": bool(get_settings().groq_api_key),
                }

            # Reset cursor for transcribe
            await audio.seek(0)
            stt_res = await groq_service.transcribe(audio, language=user_explicit)
            transcript = stt_res["transcript"]
            if not user_explicit and stt_res.get("language") and stt_res["language"] != "unknown":
                detected_lang = stt_res["language"]
        except HTTPException as exc:
            if exc.status_code == 429:
                return {
                    "transcript": "", "language": detected_lang, "intent": "rate_limited",
                    "status": "retryable_error",
                    "retry_operation": "transcription",
                    "conversation_state": pending_txn.conversation_state if pending_txn else None,
                    "prompt_message": build_confirmation_question(
                        pending_txn.type, pending_txn.amount,
                        pending_txn.customer.name if pending_txn.customer else None,
                        pending_txn.supplier.name if pending_txn.supplier else None,
                        pending_txn.category, pending_txn.payment_method,
                        pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else None,
                        pending_txn.items[0].quantity if pending_txn.items else None,
                        pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else None,
                        pending_txn.conversation_state, detected_lang,
                    ) if pending_txn else "Voice service is busy. Please try again shortly.",
                    "transaction": serialize_transaction(pending_txn) if pending_txn else None,
                    "ai_configured": bool(get_settings().groq_api_key),
                }
            if exc.status_code == 503:
                raise HTTPException(503, "Speech transcription is temporarily unavailable. Your pending transaction is unchanged; retry when service is available.") from exc
            if exc.status_code == 422 and "speech" in exc.detail.lower():
                prompt_msg = (
                    build_confirmation_question(
                        pending_txn.type, pending_txn.amount,
                        pending_txn.customer.name if pending_txn.customer else None,
                        pending_txn.supplier.name if pending_txn.supplier else None,
                        pending_txn.category, pending_txn.payment_method,
                        pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else None,
                        pending_txn.items[0].quantity if pending_txn.items else None,
                        pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else None,
                        pending_txn.conversation_state, detected_lang,
                    )
                    if pending_txn
                    else build_clarification_response("Awaaz saaf nahi aayi. Kripya dobara kahein.", detected_lang)
                )
                return {
                    "transcript": "",
                    "language": detected_lang,
                    "intent": "no_speech",
                    "status": "needs_clarification" if (pending_txn and pending_txn.clarification_needed) else ("awaiting_confirmation" if pending_txn else "needs_clarification"),
                    "conversation_state": pending_txn.conversation_state if pending_txn else None,
                    "prompt_message": prompt_msg,
                    "transaction": serialize_transaction(pending_txn) if pending_txn else None,
                    "ai_configured": bool(get_settings().groq_api_key),
                }
            raise
        except Exception as exc:
            raise HTTPException(503, f"Transcription service unavailable: {exc}") from exc
    elif text:
        transcript = text.strip()
    else:
        raise HTTPException(422, "Either audio file or text transcript is required")

    if not transcript:
        # Check pending transaction first
        if pending_transaction_id:
            pending_txn = db.scalar(
                select(Transaction).where(Transaction.id == pending_transaction_id, Transaction.shop_id == shop.id)
            )
        prompt_msg = (
            build_confirmation_question(
                pending_txn.type, pending_txn.amount,
                pending_txn.customer.name if pending_txn.customer else None,
                pending_txn.supplier.name if pending_txn.supplier else None,
                pending_txn.category, pending_txn.payment_method,
                pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else None,
                pending_txn.items[0].quantity if pending_txn.items else None,
                pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else None,
                pending_txn.conversation_state, detected_lang,
            )
            if pending_txn
            else build_clarification_response("Awaaz sunai nahi di. Kripya dobara bole.", detected_lang)
        )
        return {
            "transcript": "",
            "language": detected_lang,
            "intent": "no_speech",
            "status": "needs_clarification" if (pending_txn and pending_txn.clarification_needed) else ("awaiting_confirmation" if pending_txn else "needs_clarification"),
            "conversation_state": pending_txn.conversation_state if pending_txn else None,
            "prompt_message": prompt_msg,
            "transaction": serialize_transaction(pending_txn) if pending_txn else None,
            "ai_configured": bool(get_settings().groq_api_key),
        }

    # A confirmed ID is terminal. If a client accidentally retains it while
    # sending a fresh transaction utterance, do not bind that utterance to the
    # old record; process it as a new proposal.
    if pending_txn and pending_txn.status == TransactionStatus.confirmed and _looks_like_new_transaction(transcript):
        pending_txn = None

    # -------------------------------------------------------------
    # CASE A: Follow-up on an existing pending transaction
    # -------------------------------------------------------------
    # A duplicate confirmation can arrive from a repeated tap, a queued audio
    # segment, or a network retry.  Never turn it into a new proposal and
    # never commit it again; report the already-final state instead.
    if pending_txn and pending_txn.status == TransactionStatus.confirmed:
        if _looks_like_new_transaction(transcript):
            pending_txn = None
    if pending_txn and pending_txn.status == TransactionStatus.confirmed:
        already_recorded = {
            "hindi": "Yeh entry pehle hi darj ho chuki hai.",
            "bengali": "এই এন্ট্রি আগেই নথিভুক্ত হয়েছে।",
            "assamese": "এই এণ্ট্ৰি আগতেই লিপিবদ্ধ কৰা হৈছে।",
            "english": "This entry was already recorded.",
        }.get(normalize_lang(detected_lang), "Yeh entry pehle hi darj ho chuki hai.")
        return {
            "transcript": transcript,
            "language": detected_lang,
            "intent": "confirm",
            "status": "confirmed",
            "conversation_state": "confirmed",
            "prompt_message": already_recorded,
            "transaction": serialize_transaction(pending_txn),
            "ai_configured": bool(get_settings().groq_api_key),
        }

    if pending_txn and pending_txn.status == TransactionStatus.rejected:
        return {
            "transcript": transcript,
            "language": detected_lang,
            "intent": "reject",
            "status": "rejected",
            "conversation_state": "rejected",
            "prompt_message": build_rejected_response(detected_lang),
            "transaction": serialize_transaction(pending_txn),
            "ai_configured": bool(get_settings().groq_api_key),
        }

    if pending_txn and pending_txn.status == TransactionStatus.pending:
        analysis = _explicit_pending_response(transcript, pending_txn) or await interpret_conversational_intent(transcript, pending_txn, detected_lang)
        intent = analysis.get("intent", "unknown")
        corrected_fields = analysis.get("corrected_fields", {})

        # Step 0: User provides amount when asked
        if intent == "provide_amount":
            amt = corrected_fields.get("amount")
            if amt is not None:
                pending_txn.amount = Decimal(str(amt))

            next_state = _required_conversation_state(pending_txn)
            if next_state:
                pending_txn.conversation_state = next_state
                pending_txn.clarification_needed = True
                db.commit()
                prompt_msg = build_confirmation_question(
                    pending_txn.type, pending_txn.amount,
                    pending_txn.customer.name if pending_txn.customer else None,
                    pending_txn.supplier.name if pending_txn.supplier else None,
                    pending_txn.category, pending_txn.payment_method,
                    pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else None,
                    pending_txn.items[0].quantity if pending_txn.items else None,
                    pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else None,
                    next_state, detected_lang,
                )
                return {
                    "transcript": transcript,
                    "language": detected_lang,
                    "intent": "provide_amount",
                    "status": "needs_clarification",
                    "conversation_state": next_state,
                    "prompt_message": prompt_msg,
                    "transaction": serialize_transaction(pending_txn),
                    "ai_configured": bool(get_settings().groq_api_key),
                }
            else:
                pending_txn.conversation_state = "awaiting_confirmation"
                pending_txn.clarification_needed = False
                db.commit()
                prompt_msg = build_confirmation_question(
                    pending_txn.type, pending_txn.amount,
                    pending_txn.customer.name if pending_txn.customer else None,
                    pending_txn.supplier.name if pending_txn.supplier else None,
                    pending_txn.category, pending_txn.payment_method,
                    pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else None,
                    pending_txn.items[0].quantity if pending_txn.items else None,
                    pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else None,
                    "awaiting_confirmation", detected_lang,
                )
                return {
                    "transcript": transcript,
                    "language": detected_lang,
                    "intent": "provide_amount",
                    "status": "awaiting_confirmation",
                    "conversation_state": "awaiting_confirmation",
                    "prompt_message": prompt_msg,
                    "transaction": serialize_transaction(pending_txn),
                    "ai_configured": bool(get_settings().groq_api_key),
                }

        # Step 1: User provides payment method when asked
        if intent == "provide_payment_method":
            p_method = corrected_fields.get("payment_method") or "cash"
            pending_txn.payment_method = p_method

            next_state = _required_conversation_state(pending_txn)
            if next_state:
                pending_txn.conversation_state = next_state
                pending_txn.clarification_needed = True
                db.commit()
                prompt_msg = build_confirmation_question(
                    pending_txn.type, pending_txn.amount,
                    pending_txn.customer.name if pending_txn.customer else None,
                    pending_txn.supplier.name if pending_txn.supplier else None,
                    pending_txn.category, pending_txn.payment_method,
                    pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else None,
                    pending_txn.items[0].quantity if pending_txn.items else None,
                    pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else None,
                    next_state, detected_lang,
                )
                return {
                    "transcript": transcript,
                    "language": detected_lang,
                    "intent": "provide_payment_method",
                    "status": "needs_clarification",
                    "conversation_state": next_state,
                    "prompt_message": prompt_msg,
                    "transaction": serialize_transaction(pending_txn),
                    "ai_configured": bool(get_settings().groq_api_key),
                }
            else:
                pending_txn.conversation_state = "awaiting_confirmation"
                pending_txn.clarification_needed = False
                db.commit()
                prompt_msg = build_confirmation_question(
                    pending_txn.type, pending_txn.amount,
                    pending_txn.customer.name if pending_txn.customer else None,
                    pending_txn.supplier.name if pending_txn.supplier else None,
                    pending_txn.category, pending_txn.payment_method,
                    pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else None,
                    pending_txn.items[0].quantity if pending_txn.items else None,
                    pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else None,
                    "awaiting_confirmation", detected_lang,
                )
                return {
                    "transcript": transcript,
                    "language": detected_lang,
                    "intent": "provide_payment_method",
                    "status": "awaiting_confirmation",
                    "conversation_state": "awaiting_confirmation",
                    "prompt_message": prompt_msg,
                    "transaction": serialize_transaction(pending_txn),
                    "ai_configured": bool(get_settings().groq_api_key),
                }

        # Step 2: User provides purchase cost for stock addition
        if intent == "provide_cost":
            cost = corrected_fields.get("cost")
            if cost:
                pending_txn.amount = Decimal(str(cost))
                if pending_txn.items and pending_txn.items[0].quantity:
                    unit_c = Decimal(str(cost)) / Decimal(str(pending_txn.items[0].quantity))
                    pending_txn.items[0].unit_price = unit_c
                pending_txn.conversation_state = "awaiting_selling_price"
                db.commit()

                unit_cost_val = pending_txn.items[0].unit_price if pending_txn.items else cost
                unit_label = pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else "kilo"
                prompt_msg = f"Per {unit_label} cost {format_amount(unit_cost_val)} rupaye hui. Selling price kitna rakhna hai?"
                return {
                    "transcript": transcript,
                    "language": detected_lang,
                    "intent": "provide_cost",
                    "status": "awaiting_confirmation",
                    "conversation_state": "awaiting_selling_price",
                    "prompt_message": prompt_msg,
                    "transaction": serialize_transaction(pending_txn),
                    "ai_configured": bool(get_settings().groq_api_key),
                }

        # Step 3: User provides selling price for stock addition
        if intent == "provide_selling_price":
            s_price = corrected_fields.get("selling_price")
            if s_price:
                pending_txn.category = f"selling_price:{s_price}"
                pending_txn.conversation_state = "awaiting_confirmation"
                db.commit()

                qty_val = pending_txn.items[0].quantity if pending_txn.items else 1
                unit_val = pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else "kilo"
                p_name = pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else "maal"
                cost_val = pending_txn.items[0].unit_price if pending_txn.items else 0
                prompt_msg = f"{qty_val} {unit_val} {p_name} add kar doon? Cost {format_amount(cost_val)} rupaye per {unit_val} aur selling price {format_amount(s_price)} rupaye per {unit_val}?"
                return {
                    "transcript": transcript,
                    "language": detected_lang,
                    "intent": "provide_selling_price",
                    "status": "awaiting_confirmation",
                    "conversation_state": "awaiting_confirmation",
                    "prompt_message": prompt_msg,
                    "transaction": serialize_transaction(pending_txn),
                    "ai_configured": bool(get_settings().groq_api_key),
                }

        # Step 4: Affirmative Confirmation
        if intent == "confirm":
            if pending_txn.category and pending_txn.category.startswith("new_cust:"):
                cand_name = _clean_customer_name(pending_txn.category.split(":", 1)[1])
                matching_customers = _matching_customers(db, shop.id, cand_name)
                if len(matching_customers) > 1:
                    # Same display names cannot be safely distinguished by
                    # voice alone. Keep the transaction pending instead of
                    # attaching it to an arbitrary customer's history.
                    return {
                        "transcript": transcript,
                        "language": detected_lang,
                        "intent": "clarify",
                        "status": "needs_clarification",
                        "conversation_state": pending_txn.conversation_state,
                        "prompt_message": build_clarification_response(
                            "Is naam ke ek se zyada grahak hain; kripya poora naam ya phone number batayein.",
                            detected_lang,
                        ),
                        "transaction": serialize_transaction(pending_txn),
                        "ai_configured": bool(get_settings().groq_api_key),
                    }

                # Do not commit independently here. The customer, its ID on
                # the transaction, and transaction confirmation share the
                # commit in confirm_transaction below, so success is never
                # announced before every write has succeeded.
                customer = matching_customers[0] if matching_customers else Customer(shop_id=shop.id, name=cand_name)
                if not matching_customers:
                    db.add(customer)
                    db.flush()
                pending_txn.customer_id = customer.id
                pending_txn.category = None
                pending_txn.clarification_needed = False
                pending_txn.conversation_state = "awaiting_confirmation"

            if pending_txn.clarification_needed:
                prompt_msg = build_clarification_response(
                    "Pehle zaroori jaankari saaf karein, fir confirm karein.", detected_lang
                )
                return {
                    "transcript": transcript,
                    "language": detected_lang,
                    "intent": "clarify",
                    "status": "needs_clarification",
                    "conversation_state": pending_txn.conversation_state,
                    "prompt_message": prompt_msg,
                    "transaction": serialize_transaction(pending_txn),
                    "ai_configured": bool(get_settings().groq_api_key),
                }

            if pending_txn.category and pending_txn.category.startswith("selling_price:"):
                sp_val = Decimal(pending_txn.category.split(":")[1])
                for it in pending_txn.items:
                    if it.product:
                        it.product.selling_price = sp_val
                        if it.unit_price:
                            it.product.cost_price = it.unit_price

            confirmed_txn = confirm_transaction(db, shop, pending_txn.id)
            spoken_resp = build_confirmed_response(confirmed_txn, detected_lang)
            return {
                "transcript": transcript,
                "language": detected_lang,
                "intent": "confirm",
                "status": "confirmed",
                "conversation_state": "confirmed",
                "prompt_message": spoken_resp,
                "transaction": serialize_transaction(confirmed_txn),
                "ai_configured": bool(get_settings().groq_api_key),
            }

        # Step 5: Rejection / Cancellation
        elif intent == "reject":
            rejected_txn = reject_transaction(db, shop, pending_txn.id)
            spoken_resp = build_rejected_response(detected_lang)
            return {
                "transcript": transcript,
                "language": detected_lang,
                "intent": "reject",
                "status": "rejected",
                "conversation_state": "rejected",
                "prompt_message": spoken_resp,
                "transaction": serialize_transaction(rejected_txn),
                "ai_configured": bool(get_settings().groq_api_key),
            }

        # Step 6: Correction
        elif intent == "correct":
            update_data: dict[str, Any] = {}
            if "amount" in corrected_fields:
                try:
                    update_data["amount"] = Decimal(str(corrected_fields["amount"]))
                except Exception:
                    pass

            if "customer_name" in corrected_fields:
                c_name = corrected_fields["customer_name"].strip()
                clean_c = _clean_customer_name(c_name)
                customer_matches = _matching_customers(db, shop.id, clean_c)
                if len(customer_matches) == 1:
                    update_data["customer_id"] = customer_matches[0].id
                    update_data["category"] = None
                elif len(customer_matches) > 1:
                    return {"transcript": transcript, "language": detected_lang, "intent": "clarify", "status": "needs_clarification", "conversation_state": "awaiting_customer", "prompt_message": "This name matches multiple customers. Please say the full name or phone number.", "transaction": serialize_transaction(pending_txn), "ai_configured": bool(get_settings().groq_api_key)}
                else:
                    update_data["customer_id"] = None
                    update_data["category"] = f"new_cust:{clean_c or c_name}"

            if "payment_method" in corrected_fields:
                update_data["payment_method"] = corrected_fields["payment_method"]

            # Apply corrections first, then preserve any still-missing
            # requirement (for example an amount correction must not silently
            # clear a missing payment method).
            candidate_amount = update_data.get("amount", pending_txn.amount)
            candidate_method = update_data.get("payment_method", pending_txn.payment_method)
            candidate_customer = update_data.get("customer_id", pending_txn.customer_id)
            candidate_category = update_data.get("category", pending_txn.category) or ""
            if pending_txn.type in {TransactionType.sale, TransactionType.expense, TransactionType.purchase, TransactionType.payment} and candidate_amount is None:
                next_state = "awaiting_amount"
            elif pending_txn.type == TransactionType.sale and not candidate_method:
                next_state = "awaiting_payment_method"
            elif pending_txn.type == TransactionType.sale and not candidate_customer and (candidate_category.startswith("ambiguous_cust:") or (candidate_method == "credit" and not candidate_category.startswith("new_cust:"))):
                next_state = "awaiting_customer"
            else:
                next_state = None
            update_data["clarification_needed"] = bool(next_state)
            update_data["conversation_state"] = next_state or "awaiting_confirmation"

            if update_data:
                updated_txn = update_transaction(db, shop, pending_txn.id, TransactionUpdate(**update_data))
            else:
                updated_txn = pending_txn

            new_prompt = build_confirmation_question(
                updated_txn.type,
                updated_txn.amount,
                updated_txn.customer.name if updated_txn.customer else None,
                updated_txn.supplier.name if updated_txn.supplier else None,
                updated_txn.category,
                updated_txn.payment_method,
                updated_txn.items[0].product.name if updated_txn.items and updated_txn.items[0].product else None,
                updated_txn.items[0].quantity if updated_txn.items else None,
                updated_txn.items[0].product.unit if updated_txn.items and updated_txn.items[0].product else None,
                updated_txn.conversation_state,
                detected_lang,
            )
            prefix = {
                "hindi": "Theek hai, badlav kar diya.",
                "bengali": "ঠিক আছে, সংশোধন করা হলো।",
                "assamese": "ঠিক আছে, শুধৰণি কৰা হ'ল।",
                "english": "Sure, updated.",
            }.get(normalize_lang(detected_lang), "Theek hai, badlav kar diya.")
            return {
                "transcript": transcript,
                "language": detected_lang,
                "intent": "correct",
                "status": "needs_clarification" if next_state else "awaiting_confirmation",
                "conversation_state": updated_txn.conversation_state,
                "prompt_message": f"{prefix} {new_prompt}",
                "transaction": serialize_transaction(updated_txn),
                "ai_configured": bool(get_settings().groq_api_key),
            }

        # Step 7: Repeat
        elif intent == "repeat":
            repeat_prompt = build_confirmation_question(
                pending_txn.type,
                pending_txn.amount,
                pending_txn.customer.name if pending_txn.customer else None,
                pending_txn.supplier.name if pending_txn.supplier else None,
                pending_txn.category,
                pending_txn.payment_method,
                pending_txn.items[0].product.name if pending_txn.items and pending_txn.items[0].product else None,
                pending_txn.items[0].quantity if pending_txn.items else None,
                pending_txn.items[0].product.unit if pending_txn.items and pending_txn.items[0].product else None,
                pending_txn.conversation_state,
                detected_lang,
            )
            return {
                "transcript": transcript,
                "language": detected_lang,
                "intent": "repeat",
                "status": "awaiting_confirmation",
                "conversation_state": pending_txn.conversation_state,
                "prompt_message": repeat_prompt,
                "transaction": serialize_transaction(pending_txn),
                "ai_configured": bool(get_settings().groq_api_key),
            }

        # Step 8: Ambiguous / Unknown response
        else:
            clarify_msg = build_clarification_response(
                None, detected_lang
            )
            return {
                "transcript": transcript,
                "language": detected_lang,
                "intent": "unknown",
                "status": "needs_clarification",
                "conversation_state": pending_txn.conversation_state,
                "prompt_message": clarify_msg,
                "transaction": serialize_transaction(pending_txn),
                "ai_configured": bool(get_settings().groq_api_key),
            }

    # -------------------------------------------------------------
    # CASE B: New Transaction Turn
    # -------------------------------------------------------------
    known_customers = list(db.scalars(select(Customer.name).where(Customer.shop_id == shop.id)))
    known_products = list(db.scalars(select(Product.name).where(Product.shop_id == shop.id)))
    ctx = {"customers": known_customers, "products": known_products}

    proposal: ExtractedProposal
    if get_settings().groq_api_key:
        try:
            proposal = await groq_service.extract(transcript, detected_lang, context=ctx)
        except HTTPException as exc:
            if exc.status_code == 429:
                # Whisper succeeded, so preserve the spoken transaction with
                # deterministic extraction instead of making the shopkeeper
                # repeat it or immediately retrying a rate-limited endpoint.
                logger.warning("Groq operation=llm_extraction fallback=local_parser reason=rate_limited")
                proposal = fallback_extract_proposal(transcript, detected_lang, context=ctx)
            else:
                proposal = fallback_extract_proposal(transcript, detected_lang, context=ctx)
        except Exception:
            proposal = fallback_extract_proposal(transcript, detected_lang, context=ctx)
    else:
        proposal = fallback_extract_proposal(transcript, detected_lang, context=ctx)

    if not proposal.is_transaction or not proposal.type:
        clarify_msg = build_clarification_response(
            "Koi hisaab samajh nahi aaya. Kripya apna hisaab dobara kahein.", detected_lang
        )
        return {
            "transcript": transcript,
            "language": detected_lang,
            "intent": "unknown",
            "status": "needs_clarification",
            "prompt_message": clarify_msg,
            "transaction": None,
            "proposal": proposal,
            "ai_configured": bool(get_settings().groq_api_key),
        }

    # Customer Matching with script translation and clean names
    customer_id = None
    customer_name = proposal.customer_name
    is_new_customer = False
    ambiguous_customer = False
    if proposal.customer_name:
        script_name_map = {
            "ৰাজেশ": "Rajesh", "রাজেশ": "Rajesh",
            "ৰমেশ": "Ramesh", "রমেশ": "Ramesh",
            "ৰাহিম": "Rahim", "রহিম": "Rahim",
            "সুৰেশ": "Suresh", "সুরেশ": "Suresh",
            "অনিতা": "Anita",
            "প্ৰিয়া": "Priya", "প্রিয়া": "Priya",
            "সুনীতা": "Sunita", "সুনিতা": "Sunita",
            "বিক্ৰম": "Vikram", "বিক্রম": "Vikram",
            "মনোজ": "Manoj",
            "দীপক": "Deepak",
            "অমিত": "Amit",
        }
        c_raw = proposal.customer_name.strip()
        norm_name = script_name_map.get(c_raw, c_raw)
        # Match against existing shop customers using exact match or first-name match
        clean_name = _clean_customer_name(norm_name)
        search_term = clean_name if clean_name else norm_name

        customer_matches = _matching_customers(db, shop.id, search_term)
        if len(customer_matches) == 1:
            customer_id = customer_matches[0].id
            customer_name = customer_matches[0].name
        elif len(customer_matches) > 1:
            customer_id = None
            customer_name = search_term or norm_name
            is_new_customer = False
            ambiguous_customer = True
        else:
            # Genuinely new customer: Do NOT immediately create in DB; ask shopkeeper first!
            # Store the new customer name candidate in customer_name and set flag
            customer_id = None
            customer_name = search_term or norm_name
            is_new_customer = True

    # Supplier Matching
    supplier_id = None
    supplier_name = proposal.supplier_name
    if proposal.supplier_name:
        supp_clean = re.sub(r"\b(se|traders|wholesale|dealer)\b", "", proposal.supplier_name, flags=re.IGNORECASE).strip()
        s_match = db.scalar(
            select(Supplier).where(
                Supplier.shop_id == shop.id,
                (Supplier.name.ilike(f"%{proposal.supplier_name}%")) | (Supplier.name.ilike(f"%{supp_clean}%"))
            )
        )
        if s_match:
            supplier_id = s_match.id
            supplier_name = s_match.name
        else:
            new_supp = Supplier(shop_id=shop.id, name=proposal.supplier_name)
            db.add(new_supp); db.commit(); db.refresh(new_supp)
            supplier_id = new_supp.id
            supplier_name = new_supp.name

    # Product Matching
    items = []
    matched_prod_name = None
    matched_unit = None
    if proposal.product_name:
        prod_script_map = {
            "চাউল": "Rice", "চাল": "Rice", "chawal": "Rice", "rice": "Rice",
            "চেনি": "Sugar", "চিনি": "Sugar", "cheeni": "Sugar", "sugar": "Sugar",
            "ডাল": "Dal", "dal": "Dal",
            "তেল": "Oil", "tel": "Oil", "oil": "Oil",
            "চা": "Tea", "chai": "Tea", "tea": "Tea",
            "গাখীৰ": "Milk", "দুধ": "Milk", "doodh": "Milk", "milk": "Milk",
            "নিমখ": "Salt", "লবণ": "Salt", "namak": "Salt", "salt": "Salt",
            "আটা": "Atta", "atta": "Atta", "flour": "Atta",
            "চাবোন": "Soap", "সাবান": "Soap", "sabun": "Soap", "soap": "Soap",
            "garm masala": "Garam Masala",
        }
        p_raw = proposal.product_name.strip().lower()
        canonical_prod = prod_script_map.get(p_raw, proposal.product_name)
        prods = list(
            db.scalars(
                select(Product).where(
                    Product.shop_id == shop.id,
                    (Product.name.ilike(f"%{proposal.product_name}%")) | (Product.name.ilike(f"%{canonical_prod}%"))
                )
            )
        )
        if len(prods) >= 1:
            prod_obj = prods[0]
            matched_prod_name = prod_obj.name
            matched_unit = proposal.unit or prod_obj.unit
            items = [
                {
                    "product_id": prod_obj.id,
                    "quantity": proposal.quantity or Decimal("1"),
                    "unit_price": prod_obj.selling_price,
                    "adjustment_direction": StockAdjustmentDirection.decrease
                    if proposal.type == TransactionType.stock_adjustment
                    else None,
                }
            ]
        elif proposal.type == TransactionType.purchase:
            new_prod = Product(
                shop_id=shop.id,
                name=proposal.product_name,
                unit="kg" if "kilo" in transcript.lower() or "kg" in transcript.lower() else "packet",
                stock_quantity=Decimal("0"),
            )
            db.add(new_prod); db.commit(); db.refresh(new_prod)
            matched_prod_name = new_prod.name
            matched_unit = new_prod.unit
            items = [
                {
                    "product_id": new_prod.id,
                    "quantity": proposal.quantity or Decimal("1"),
                    "unit_price": Decimal("0"),
                }
            ]

    # State Determination:
    conversation_state = "awaiting_confirmation"
    clarification_needed = False
    clarification_question = None

    if proposal.type == TransactionType.sale:
        if ambiguous_customer:
            conversation_state = "awaiting_customer"
            clarification_needed = True
            clarification_question = "This name matches multiple customers. Please say the full name or phone number."
        elif not proposal.amount:
            conversation_state = "awaiting_amount"
            clarification_needed = True
            clarification_question = build_confirmation_question(
                proposal.type, None, customer_name, None, None, None, matched_prod_name, proposal.quantity, matched_unit, "awaiting_amount", detected_lang
            )
        elif not proposal.payment_method:
            conversation_state = "awaiting_payment_method"
            clarification_needed = True
            clarification_question = build_confirmation_question(
                proposal.type, proposal.amount, customer_name, None, None, None, matched_prod_name, proposal.quantity, matched_unit, "awaiting_payment_method", detected_lang
            )
        elif proposal.payment_method == "credit" and not customer_name:
            conversation_state = "awaiting_customer"
            clarification_needed = True
            clarification_question = build_confirmation_question(
                proposal.type, proposal.amount, None, None, None, "credit", matched_prod_name, proposal.quantity, matched_unit, "awaiting_customer", detected_lang
            )
    elif proposal.type == TransactionType.purchase and not proposal.amount:
        conversation_state = "awaiting_purchase_cost"
        clarification_needed = True
        clarification_question = build_confirmation_question(
            proposal.type, None, None, supplier_name, None, None, matched_prod_name, proposal.quantity, matched_unit, "awaiting_purchase_cost", detected_lang
        )
    elif proposal.type in (TransactionType.payment, TransactionType.expense) and not proposal.amount:
        conversation_state = "awaiting_amount"
        clarification_needed = True
        clarification_question = build_confirmation_question(
            proposal.type, None, customer_name, supplier_name, proposal.category, None, None, None, None, "awaiting_amount", detected_lang
        )

    # A category extracted from the utterance must never erase the pending new
    # customer marker; that was the source of confirmed voice sales without a
    # customer record. Sales do not use category for ledger identity, while
    # this marker guarantees creation is deferred to explicit confirmation.
    stored_category = (f"ambiguous_cust:{customer_name}" if ambiguous_customer else (f"new_cust:{customer_name}" if (is_new_customer and customer_name) else proposal.category))

    # Create pending transaction
    new_txn = create_transaction(
        db,
        shop,
        TransactionInput(
            type=proposal.type,
            amount=proposal.amount,
            payment_method=proposal.payment_method,
            customer_id=customer_id,
            supplier_id=supplier_id,
            session_id=session_id,
            category=stored_category,
            language=detected_lang,
            transcript_excerpt=transcript,
            clarification_needed=clarification_needed,
            conversation_state=conversation_state,
            items=items,
        ),
    )

    if clarification_needed:
        question = clarification_question or build_confirmation_question(
            proposal.type,
            proposal.amount,
            customer_name,
            supplier_name,
            proposal.category,
            proposal.payment_method,
            matched_prod_name,
            proposal.quantity,
            matched_unit,
            conversation_state,
            detected_lang,
        )
        status = "needs_clarification"
    else:
        question = build_confirmation_question(
            proposal.type,
            proposal.amount,
            customer_name,
            supplier_name,
            proposal.category,
            proposal.payment_method,
            matched_prod_name,
            proposal.quantity,
            matched_unit,
            conversation_state,
            detected_lang,
        )
        status = "awaiting_confirmation"

    return {
        "transcript": transcript,
        "language": detected_lang,
        "intent": "initial_proposal",
        "status": status,
        "conversation_state": conversation_state,
        "prompt_message": question,
        "transaction": serialize_transaction(new_txn),
        "proposal": proposal,
        "ai_configured": bool(get_settings().groq_api_key),
    }
