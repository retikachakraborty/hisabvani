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
    cust = customer_name or ("Grahak" if lang == "hindi" else ("Customer" if lang == "english" else "গ্রাহক"))
    supp = supplier_name or ("Supplier" if lang == "english" else "सप्लायर")
    prod = product_name or ("maal" if lang == "hindi" else ("product" if lang == "english" else "পণ্য"))
    qty_str = format_amount(quantity) if quantity else ""
    unit_str = unit or "unit"

    # State 1: Awaiting Payment Method
    if conversation_state == "awaiting_payment_method":
        if lang == "bengali":
            return f"আমি কি {cust}-কে ₹{amt_str} টাকার {prod} বিক্রির এন্ট্রি করব? পেমেন্ট নগদ ছিল নাকি ইউপিআই?"
        elif lang == "assamese":
            return f"মই {cust}-ক ₹{amt_str} টকাৰ {prod} বিক্ৰীৰ এন্ট্ৰি কৰিমনে? পেমেন্ট নগদ আছিল নে ইউপিআই?"
        elif lang == "english":
            return f"Shall I record selling ₹{amt_str} of {prod} to {cust}? Was payment in cash or UPI?"
        return f"Kya {cust} ji ko ₹{amt_str} ka {prod} bechne ki entry kar doon? Payment cash tha ya UPI?"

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
            return f"Kya {cust} ji ke naam par ₹{amt_str} ka udhaar darj kar doon?"
        method_str = "nagad" if payment_method == "cash" else ("UPI se" if payment_method == "upi" else "")
        return f"Kya {cust} ji ki ₹{amt_str} ki bikri {method_str} darj kar doon?"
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

    # Check state-specific intents first:
    # 1. Awaiting payment method
    if state == "awaiting_payment_method":
        if re.search(r"\b(upi|online|gpay|phonepe|paytm)\b", text):
            return {"intent": "provide_payment_method", "corrected_fields": {"payment_method": "upi"}, "reason": "Provided UPI"}
        elif re.search(r"\b(nagad|cash)\b", text):
            return {"intent": "provide_payment_method", "corrected_fields": {"payment_method": "cash"}, "reason": "Provided cash"}
        elif re.search(r"\b(udhaar|baaki|baki|credit)\b", text):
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
    has_amount_correction = bool(re.search(r"\b(\d+)\s*(rupaye|rs|rupee|taka|tok|টকা|টাকা)?\b", text))
    if re.search(r"\b(nahi|no|na)\b", text) and has_amount_correction:
        num = re.search(r"\b(\d+)\b", text)
        if num:
            return {
                "intent": "correct",
                "corrected_fields": {"amount": Decimal(num.group(1))},
                "reason": "Correction with negation prefix",
            }

    # Correction of payment method ("cash nahi, upi")
    if "upi" in text and ("nahi" in text or "cash" in text):
        return {"intent": "correct", "corrected_fields": {"payment_method": "upi"}, "reason": "Correction to UPI"}
    if "cash" in text and ("nahi" in text or "upi" in text):
        return {"intent": "correct", "corrected_fields": {"payment_method": "cash"}, "reason": "Correction to cash"}

    for pat in rejection_patterns:
        if re.search(pat, text):
            return {"intent": "reject", "corrected_fields": {}, "reason": "Rejection phrase recognized"}

    # Repeat patterns
    repeat_patterns = [
        r"\b(dobara|phir se|fir se|kya tha|sunao|repeat|say again|what was it)\b",
        r"(আবার বলো|পুনরায় বলো)",
        r"(আকৌ কোৱা)",
    ]
    for pat in repeat_patterns:
        if re.search(pat, text):
            return {"intent": "repeat", "corrected_fields": {}, "reason": "Repeat phrase recognized"}

    # Correction with amount
    num_match = re.search(r"\b(\d+)\b", text)
    if num_match:
        return {
            "intent": "correct",
            "corrected_fields": {"amount": Decimal(num_match.group(1))},
            "reason": "Detected number for amount correction",
        }

    # Ambiguous or unknown
    return {"intent": "unknown", "corrected_fields": {}, "reason": "Ambiguous response"}


def fallback_extract_proposal(transcript: str, language: str | None = None) -> ExtractedProposal:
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
    if re.search(r"\b(udhaar|baaki|baki|credit)\b", t_lower):
        payment_method = "credit"
    elif re.search(r"\b(upi|gpay|phonepe|paytm|online)\b", t_lower):
        payment_method = "upi"
    elif re.search(r"\b(bank|cheque|neft)\b", t_lower):
        payment_method = "bank"
    elif re.search(r"\b(nagad|cash)\b", t_lower):
        payment_method = "cash"
    elif t_type == TransactionType.sale and re.search(r"\b(becha|diya|sold|bikri)\b", t_lower):
        payment_method = "cash"

    # Amount extraction
    amount = None
    money_match = re.search(r"(?:rs\.?|₹|inr)\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:rupaye|rs|rupees|₹|/-|টকা|টাকা)", t_lower)
    if money_match:
        val = money_match.group(1) or money_match.group(2)
        try:
            amount = Decimal(val)
        except Exception:
            pass
    elif not is_stock_addition:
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

    # Customer Name extraction
    customer_name = None
    known_names = [
        "Ramesh", "Suresh", "Anita", "Rajesh", "Priya", "Vikram",
        "Sunita", "Manoj", "Pooja", "Deepak", "Geeta", "Amit",
        "Babita", "Rahim", "Gupta", "Sharma", "Verma", "Patel", "Singh", "Yadav", "Kumar", "Shah", "Khan",
    ]
    if not supplier_name:
        for name in known_names:
            if re.search(rf"\b{name}\b", text, re.IGNORECASE):
                customer_name = name
                break
        if not customer_name:
            general_name = re.search(r"\b([A-Z\u0900-\u097F][a-zA-Z\u0900-\u097F]{2,15})\s+(?:ji|sahab|saab|bhai|bhaiya|da|didi|ko)\b", text)
            if general_name:
                cand = general_name.group(1).strip()
                if cand.lower() not in {"aata", "chawal", "cheeni", "sugar", "rice", "dal", "tel", "oil", "stock", "maal", "dukaan", "grahak", "cash", "udhaar", "biscuit", "packet"}:
                    customer_name = cand

    # Product Name extraction
    product_name = None
    known_prods = [
        "Basmati Rice", "Rice", "Chawal", "Toor Dal", "Moong Dal", "Dal",
        "Atta (Wheat Flour)", "Atta", "Mustard Oil", "Oil", "Sarson Tel", "Sugar", "Cheeni",
        "Salt", "Tata Salt", "Namak", "Tea Leaves (Chai Patti)", "Tea Leaves", "Chai Patti", "Chai",
        "Soap", "Bath Soap", "Sabun", "Detergent", "Washing Powder",
        "Toothpaste", "Haldi", "Mirch", "Marie Gold Biscuits", "Biscuit",
        "Maggi", "Ghee", "Desi Ghee", "Taaza Milk", "Milk", "Garam Masala",
    ]
    for prod in known_prods:
        if re.search(rf"\b{prod}\b", text, re.IGNORECASE):
            product_name = prod
            break

    # Quantity extraction
    quantity = None
    qty_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|kilo|packet|litre|piece|pcs|pkt)\b", t_lower)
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
    key = get_settings().groq_api_key
    if not key or not pending_txn:
        return parse_conversational_intent_fallback(transcript, pending_txn)

    sys_prompt = (
        "You are an assistant for an Indian Kirana shopkeeper bookkeeping app. "
        "The shopkeeper was just presented with a proposed transaction awaiting confirmation: "
        f"Type: {pending_txn.type}, Amount: ₹{pending_txn.amount}, "
        f"Customer: {pending_txn.customer.name if pending_txn.customer else 'None'}, "
        f"Method: {pending_txn.payment_method}, State: {pending_txn.conversation_state}. "
        "Now the shopkeeper speaks in Hindi, Bengali, Assamese, or English. "
        "Categorize their intent: 'confirm' (yes/ok), 'reject' (no/cancel), "
        "'provide_payment_method' (cash/upi/credit), 'provide_cost' (number for cost), "
        "'provide_selling_price' (number for selling price), 'correct' (change field), 'repeat', 'unknown'. "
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
    # 1. Obtain transcript
    transcript = ""
    detected_lang = language or shop.preferred_language or "Hindi"

    if audio:
        try:
            stt_res = await groq_service.transcribe(audio)
            transcript = stt_res["transcript"]
            if stt_res.get("language") and stt_res["language"] != "unknown":
                detected_lang = stt_res["language"]
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(503, f"Transcription service unavailable: {exc}") from exc
    elif text:
        transcript = text.strip()
    else:
        raise HTTPException(422, "Either audio file or text transcript is required")

    if not transcript:
        raise HTTPException(422, "No speech or text provided")

    # 2. Check pending transaction
    pending_txn: Transaction | None = None
    if pending_transaction_id:
        pending_txn = db.scalar(
            select(Transaction).where(Transaction.id == pending_transaction_id, Transaction.shop_id == shop.id)
        )

    # -------------------------------------------------------------
    # CASE A: Follow-up on an existing pending transaction
    # -------------------------------------------------------------
    if pending_txn and pending_txn.status == TransactionStatus.pending:
        analysis = await interpret_conversational_intent(transcript, pending_txn, detected_lang)
        intent = analysis.get("intent", "unknown")
        corrected_fields = analysis.get("corrected_fields", {})

        # Step 1: User provides payment method when asked
        if intent == "provide_payment_method":
            p_method = corrected_fields.get("payment_method") or "cash"
            pending_txn.payment_method = p_method
            pending_txn.conversation_state = "awaiting_confirmation"
            pending_txn.clarification_needed = False
            db.commit()

            amt_str = format_amount(pending_txn.amount)
            m_label = p_method.upper()
            prompt_msg = f"{amt_str} rupaye {m_label} se mile. Kya main ise darj kar doon?"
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
                # Compute unit cost if item has quantity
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
            if pending_txn.clarification_needed:
                prompt_msg = build_clarification_response(
                    "Pehle zaroori jaankari saaf karein, fir confirm karein.", detected_lang
                )
                return {
                    "transcript": transcript,
                    "language": detected_lang,
                    "intent": "clarify",
                    "status": "needs_clarification",
                    "prompt_message": prompt_msg,
                    "transaction": serialize_transaction(pending_txn),
                    "ai_configured": bool(get_settings().groq_api_key),
                }

            # If selling price was staged in category
            if pending_txn.category and pending_txn.category.startswith("selling_price:"):
                sp_val = Decimal(pending_txn.category.split(":")[1])
                for it in pending_txn.items:
                    if it.product:
                        it.product.selling_price = sp_price = sp_val
                        if it.unit_price:
                            it.product.cost_price = it.unit_price

            confirmed_txn = confirm_transaction(db, shop, pending_txn.id)
            spoken_resp = build_confirmed_response(confirmed_txn, detected_lang)
            return {
                "transcript": transcript,
                "language": detected_lang,
                "intent": "confirm",
                "status": "confirmed",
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
                c_name = corrected_fields["customer_name"]
                c_match = db.scalar(
                    select(Customer).where(Customer.shop_id == shop.id, Customer.name.ilike(f"%{c_name}%"))
                )
                if c_match:
                    update_data["customer_id"] = c_match.id

            if "payment_method" in corrected_fields:
                update_data["payment_method"] = corrected_fields["payment_method"]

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
                None,
                None,
                None,
                updated_txn.conversation_state,
                detected_lang,
            )
            return {
                "transcript": transcript,
                "language": detected_lang,
                "intent": "correct",
                "status": "awaiting_confirmation",
                "prompt_message": f"Theek hai, badlav kar diya. {new_prompt}",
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
                None,
                None,
                None,
                pending_txn.conversation_state,
                detected_lang,
            )
            return {
                "transcript": transcript,
                "language": detected_lang,
                "intent": "repeat",
                "status": "awaiting_confirmation",
                "prompt_message": repeat_prompt,
                "transaction": serialize_transaction(pending_txn),
                "ai_configured": bool(get_settings().groq_api_key),
            }

        # Step 8: Ambiguous / Unknown response
        else:
            clarify_msg = build_clarification_response(
                "Mujhe samajh nahi aaya. Haan ya nahi kahein.", detected_lang
            )
            return {
                "transcript": transcript,
                "language": detected_lang,
                "intent": "unknown",
                "status": "needs_clarification",
                "prompt_message": clarify_msg,
                "transaction": serialize_transaction(pending_txn),
                "ai_configured": bool(get_settings().groq_api_key),
            }

    # -------------------------------------------------------------
    # CASE B: New Transaction Turn
    # -------------------------------------------------------------
    proposal: ExtractedProposal
    if get_settings().groq_api_key:
        try:
            proposal = await groq_service.extract(transcript, detected_lang)
        except Exception:
            proposal = fallback_extract_proposal(transcript, detected_lang)
    else:
        proposal = fallback_extract_proposal(transcript, detected_lang)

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

    # Customer Matching
    customer_id = None
    customer_name = proposal.customer_name
    if proposal.customer_name:
        clean_name = re.sub(r"\b(ji|sahab|saab|bhai|bhaiya|da|didi|uncle|chachu)\b", "", proposal.customer_name, flags=re.IGNORECASE).strip()
        search_term = clean_name if clean_name else proposal.customer_name
        matches = list(
            db.scalars(
                select(Customer).where(
                    Customer.shop_id == shop.id,
                    (Customer.name.ilike(f"%{proposal.customer_name}%")) | (Customer.name.ilike(f"%{search_term}%"))
                )
            )
        )
        if len(matches) == 1:
            customer_id = matches[0].id
            customer_name = matches[0].name
        elif len(matches) > 1:
            proposal.clarification_needed = True
            names_found = " ya ".join(m.name for m in matches[:2])
            proposal.clarification_question = f"Ek se zyada grahak mile. Kaunse grahak: {names_found}?"
        else:
            # Customer name spoken but not registered yet
            new_cust = Customer(shop_id=shop.id, name=proposal.customer_name)
            db.add(new_cust); db.commit(); db.refresh(new_cust)
            customer_id = new_cust.id
            customer_name = new_cust.name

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
        prods = list(
            db.scalars(
                select(Product).where(
                    Product.shop_id == shop.id, Product.name.ilike(f"%{proposal.product_name}%")
                )
            )
        )
        if len(prods) >= 1:
            prod_obj = prods[0]
            matched_prod_name = prod_obj.name
            matched_unit = prod_obj.unit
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
            # Stock addition of a new product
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
    # 1. Sale with missing payment method
    conversation_state = "awaiting_confirmation"
    if proposal.type == TransactionType.sale and not proposal.payment_method:
        conversation_state = "awaiting_payment_method"
    # 2. Stock addition with missing cost
    elif proposal.type == TransactionType.purchase and not proposal.amount:
        conversation_state = "awaiting_purchase_cost"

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
            category=proposal.category,
            language=detected_lang,
            transcript_excerpt=transcript,
            clarification_needed=proposal.clarification_needed,
            conversation_state=conversation_state,
            items=items,
        ),
    )

    if proposal.clarification_needed:
        question = build_clarification_response(proposal.clarification_question, detected_lang)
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
