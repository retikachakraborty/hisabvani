from datetime import date, datetime
from io import BytesIO

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .config import get_settings
from .database import get_db
from .models import (
    Customer,
    Product,
    SessionStatus,
    ShopSession,
    Supplier,
    Transaction,
    TransactionItem,
    TransactionStatus,
    TransactionType,
)
from .schemas import (
    AnalyticsReportOut,
    ConversationalTurnRequest,
    ConversationalTurnResponse,
    CustomerInput,
    CustomerOut,
    DashboardOut,
    ProductInput,
    ProductOut,
    ProductUpdate,
    SessionOut,
    ShopOut,
    ShopUpdate,
    SupplierInput,
    SupplierOut,
    TransactionInput,
    TransactionOut,
    TransactionUpdate,
)
from .services.accounting import (
    confirm_transaction,
    create_transaction,
    current_session,
    customer_balance,
    customer_balances_for_shop,
    get_or_create_shop,
    get_transaction,
    reject_transaction,
    serialize_transaction,
    supplier_balance,
    supplier_balances_for_shop,
    update_transaction,
)
from .services.groq import groq_service
from .services.reports import analytics_report, daily_report, export_excel, export_pdf, khata_summary
from .services.seed import seed_demo_data
from .services.voice import handle_conversational_turn

router = APIRouter(prefix="/api")


def shop(db: Session = Depends(get_db)):
    return get_or_create_shop(db)


def out(txn: Transaction) -> dict: return serialize_transaction(txn)


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(db: Session = Depends(get_db), current=Depends(shop)):
    today = date.today()
    report = daily_report(db, current.id, today)
    # Only confirmed transactions for recent activity as required by specs
    recent = list(
        db.scalars(
            select(Transaction)
            .where(Transaction.shop_id == current.id, Transaction.status == TransactionStatus.confirmed)
            .options(selectinload(Transaction.items).selectinload(TransactionItem.product), selectinload(Transaction.customer), selectinload(Transaction.supplier))
            .order_by(Transaction.created_at.desc())
            .limit(10)
        )
    )
    pending_list = list(
        db.scalars(
            select(Transaction)
            .where(Transaction.shop_id == current.id, Transaction.status == TransactionStatus.pending)
            .options(selectinload(Transaction.items).selectinload(TransactionItem.product), selectinload(Transaction.customer), selectinload(Transaction.supplier))
            .order_by(Transaction.created_at.desc())
            .limit(5)
        )
    )
    supp_payable = sum((supplier["payable_balance"] for supplier in report["payable_suppliers"]), start=0)
    return {
        "shop": current,
        "session": current_session(db, current.id),
        "today_sales": report["total_sales"],
        "today_purchases": report.get("total_purchases", 0),
        "today_expenses": report["total_expenses"],
        "today_gross_profit": report.get("gross_profit", 0),
        "today_net_profit": report.get("net_profit", 0),
        "outstanding_credit": sum((x["outstanding_balance"] for x in report["outstanding_customers"]), start=0),
        "supplier_payable": supp_payable,
        "cash_received": report.get("cash_received", 0),
        "upi_received": report.get("upi_received", 0),
        "confirmed_count": report["confirmed_transaction_count"],
        "pending_count": report["pending_transaction_count"],
        "recent_transactions": [out(t) for t in recent],
        "pending_transactions": [out(t) for t in pending_list],
        "ai_configured": bool(get_settings().groq_api_key),
    }


@router.get("/shop", response_model=ShopOut)
def get_shop(current=Depends(shop)): return current

@router.patch("/shop", response_model=ShopOut)
def update_shop(data: ShopUpdate, db: Session = Depends(get_db), current=Depends(shop)):
    if data.name is not None: current.name = data.name
    if data.preferred_language is not None: current.preferred_language = data.preferred_language
    if data.low_stock_threshold is not None: current.low_stock_threshold = data.low_stock_threshold
    if data.spoken_confirmations is not None: current.spoken_confirmations = data.spoken_confirmations
    db.commit()
    db.refresh(current)
    return current


@router.post("/sessions/start", response_model=SessionOut)
def start_session(db: Session = Depends(get_db), current=Depends(shop)):
    active = current_session(db, current.id)
    if active: return active
    session = ShopSession(shop_id=current.id, status=SessionStatus.active); db.add(session); db.commit(); db.refresh(session); return session

@router.post("/sessions/{session_id}/pause", response_model=SessionOut)
def pause_session(session_id: int, db: Session = Depends(get_db), current=Depends(shop)):
    item = db.get(ShopSession, session_id)
    if not item or item.shop_id != current.id: raise HTTPException(404, "Session not found")
    if item.status == SessionStatus.active: item.status = SessionStatus.paused; db.commit()
    return item

@router.post("/sessions/{session_id}/resume", response_model=SessionOut)
def resume_session(session_id: int, db: Session = Depends(get_db), current=Depends(shop)):
    item = db.get(ShopSession, session_id)
    if not item or item.shop_id != current.id: raise HTTPException(404, "Session not found")
    if item.status == SessionStatus.paused: item.status = SessionStatus.active; db.commit()
    return item

@router.post("/sessions/{session_id}/end", response_model=SessionOut)
def end_session(session_id: int, db: Session = Depends(get_db), current=Depends(shop)):
    item = db.get(ShopSession, session_id)
    if not item or item.shop_id != current.id: raise HTTPException(404, "Session not found")
    item.status = SessionStatus.ended; item.ended_at = datetime.utcnow(); db.commit(); return item

@router.get("/sessions/current", response_model=SessionOut | None)
def get_current_session(db: Session = Depends(get_db), current=Depends(shop)): return current_session(db, current.id)


@router.get("/customers", response_model=list[CustomerOut])
def customers(q: str | None = None, db: Session = Depends(get_db), current=Depends(shop)):
    return [
        {**CustomerOut.model_validate(customer).model_dump(), "outstanding_balance": balance}
        for customer, balance in customer_balances_for_shop(db, current.id, q)
    ]


@router.get("/khata/summary")
def khata_financial_summary(db: Session = Depends(get_db), current=Depends(shop)):
    return khata_summary(db, current.id)

@router.post("/customers", response_model=CustomerOut, status_code=201)
def add_customer(data: CustomerInput, db: Session = Depends(get_db), current=Depends(shop)):
    customer = Customer(shop_id=current.id, **data.model_dump()); db.add(customer); db.commit(); db.refresh(customer); return {**CustomerOut.model_validate(customer).model_dump(), "outstanding_balance": 0}

@router.get("/customers/{customer_id}", response_model=CustomerOut)
def customer(customer_id: int, db: Session = Depends(get_db), current=Depends(shop)):
    item = db.scalar(select(Customer).where(Customer.id == customer_id, Customer.shop_id == current.id))
    if not item: raise HTTPException(404, "Customer not found")
    return {**CustomerOut.model_validate(item).model_dump(), "outstanding_balance": customer_balance(db, item.id)}

@router.patch("/customers/{customer_id}", response_model=CustomerOut)
def edit_customer(customer_id: int, data: CustomerInput, db: Session = Depends(get_db), current=Depends(shop)):
    item = db.scalar(select(Customer).where(Customer.id == customer_id, Customer.shop_id == current.id))
    if not item: raise HTTPException(404, "Customer not found")
    item.name, item.phone = data.name, data.phone; db.commit(); return {**CustomerOut.model_validate(item).model_dump(), "outstanding_balance": customer_balance(db, item.id)}

@router.get("/customers/{customer_id}/ledger")
def ledger(customer_id: int, db: Session = Depends(get_db), current=Depends(shop)):
    item = db.scalar(select(Customer).where(Customer.id == customer_id, Customer.shop_id == current.id))
    if not item: raise HTTPException(404, "Customer not found")
    txns = list(db.scalars(select(Transaction).where(Transaction.customer_id == customer_id, Transaction.status == TransactionStatus.confirmed).options(selectinload(Transaction.items).selectinload(TransactionItem.product), selectinload(Transaction.customer)).order_by(Transaction.created_at.desc())))
    purchases = sum((t.amount or 0 for t in txns if t.type == TransactionType.sale), start=0); repayments = sum((t.amount or 0 for t in txns if t.type == TransactionType.payment), start=0)
    return {"customer": {**CustomerOut.model_validate(item).model_dump(), "outstanding_balance": customer_balance(db, item.id)}, "total_purchases": purchases, "credit_given": sum((t.amount or 0 for t in txns if t.type == TransactionType.sale and t.payment_method == "credit"), start=0), "payments_received": repayments, "remaining_balance": customer_balance(db, item.id), "transactions": [out(t) for t in txns]}


# -------------------------------------------------------------
# Suppliers Endpoints
# -------------------------------------------------------------
@router.get("/suppliers", response_model=list[SupplierOut])
def suppliers(q: str | None = None, db: Session = Depends(get_db), current=Depends(shop)):
    return [
        {**SupplierOut.model_validate(supplier).model_dump(), "payable_balance": balance}
        for supplier, balance in supplier_balances_for_shop(db, current.id, q)
    ]

@router.post("/suppliers", response_model=SupplierOut, status_code=201)
def add_supplier(data: SupplierInput, db: Session = Depends(get_db), current=Depends(shop)):
    supp = Supplier(shop_id=current.id, **data.model_dump())
    db.add(supp)
    db.commit()
    db.refresh(supp)
    return {**SupplierOut.model_validate(supp).model_dump(), "payable_balance": 0}

@router.get("/suppliers/{supplier_id}", response_model=SupplierOut)
def get_supplier(supplier_id: int, db: Session = Depends(get_db), current=Depends(shop)):
    item = db.scalar(select(Supplier).where(Supplier.id == supplier_id, Supplier.shop_id == current.id))
    if not item: raise HTTPException(404, "Supplier not found")
    return {**SupplierOut.model_validate(item).model_dump(), "payable_balance": supplier_balance(db, item.id)}

@router.patch("/suppliers/{supplier_id}", response_model=SupplierOut)
def edit_supplier(supplier_id: int, data: SupplierInput, db: Session = Depends(get_db), current=Depends(shop)):
    item = db.scalar(select(Supplier).where(Supplier.id == supplier_id, Supplier.shop_id == current.id))
    if not item: raise HTTPException(404, "Supplier not found")
    item.name = data.name
    item.phone = data.phone
    if data.contact_info: item.contact_info = data.contact_info
    db.commit()
    return {**SupplierOut.model_validate(item).model_dump(), "payable_balance": supplier_balance(db, item.id)}

@router.get("/suppliers/{supplier_id}/ledger")
def supplier_ledger(supplier_id: int, db: Session = Depends(get_db), current=Depends(shop)):
    item = db.scalar(select(Supplier).where(Supplier.id == supplier_id, Supplier.shop_id == current.id))
    if not item: raise HTTPException(404, "Supplier not found")
    txns = list(
        db.scalars(
            select(Transaction)
            .where(Transaction.supplier_id == supplier_id, Transaction.status == TransactionStatus.confirmed)
            .options(selectinload(Transaction.items).selectinload(TransactionItem.product), selectinload(Transaction.supplier))
            .order_by(Transaction.created_at.desc())
        )
    )
    total_purchased = sum((t.amount or 0 for t in txns if t.type == TransactionType.purchase), start=0)
    credit_purchased = sum((t.amount or 0 for t in txns if t.type == TransactionType.purchase and t.payment_method == "credit"), start=0)
    payments_made = sum((t.amount or 0 for t in txns if t.type == TransactionType.payment), start=0)
    return {
        "supplier": {**SupplierOut.model_validate(item).model_dump(), "payable_balance": supplier_balance(db, item.id)},
        "total_purchased": total_purchased,
        "credit_purchased": credit_purchased,
        "payments_made": payments_made,
        "remaining_payable": supplier_balance(db, item.id),
        "transactions": [out(t) for t in txns],
    }


@router.get("/products", response_model=list[ProductOut])
def products(low_stock_only: bool = False, db: Session = Depends(get_db), current=Depends(shop)):
    query = select(Product).where(Product.shop_id == current.id)
    if low_stock_only:
        threshold = current.low_stock_threshold or 5
        query = query.where(Product.stock_quantity <= threshold)
    return list(db.scalars(query.order_by(Product.name)))
@router.post("/products", response_model=ProductOut, status_code=201)
def add_product(data: ProductInput, db: Session = Depends(get_db), current=Depends(shop)):
    product = Product(shop_id=current.id, **data.model_dump()); db.add(product); db.commit(); db.refresh(product); return product
@router.patch("/products/{product_id}", response_model=ProductOut)
def edit_product(product_id: int, data: ProductUpdate, db: Session = Depends(get_db), current=Depends(shop)):
    product = db.scalar(select(Product).where(Product.id == product_id, Product.shop_id == current.id))
    if not product: raise HTTPException(404, "Product not found")
    for key, value in data.model_dump(exclude_unset=True).items(): setattr(product, key, value)
    db.commit(); return product
@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: int, db: Session = Depends(get_db), current=Depends(shop)):
    product = db.scalar(select(Product).where(Product.id == product_id, Product.shop_id == current.id))
    if not product: raise HTTPException(404, "Product not found")
    db.delete(product); db.commit()
@router.get("/products/{product_id}/stock-history")
def product_history(product_id: int, db: Session = Depends(get_db), current=Depends(shop)):
    product = db.scalar(select(Product).where(Product.id == product_id, Product.shop_id == current.id))
    if not product: raise HTTPException(404, "Product not found")
    txns = db.scalars(select(Transaction).join(TransactionItem).where(Transaction.status == TransactionStatus.confirmed, TransactionItem.product_id == product_id).options(selectinload(Transaction.items).selectinload(TransactionItem.product), selectinload(Transaction.customer)).order_by(Transaction.created_at.desc()))
    return [out(t) for t in txns]


@router.get("/transactions", response_model=list[TransactionOut])
def transactions(status: TransactionStatus | None = None, db: Session = Depends(get_db), current=Depends(shop)):
    query = select(Transaction).where(Transaction.shop_id == current.id).options(selectinload(Transaction.items).selectinload(TransactionItem.product), selectinload(Transaction.customer), selectinload(Transaction.supplier)).order_by(Transaction.created_at.desc())
    if status: query = query.where(Transaction.status == status)
    return [out(t) for t in db.scalars(query)]
@router.get("/transactions/pending", response_model=list[TransactionOut])
def pending_transactions(db: Session = Depends(get_db), current=Depends(shop)):
    return [out(t) for t in db.scalars(select(Transaction).where(Transaction.shop_id == current.id, Transaction.status == TransactionStatus.pending).options(selectinload(Transaction.items).selectinload(TransactionItem.product), selectinload(Transaction.customer), selectinload(Transaction.supplier)).order_by(Transaction.created_at.desc()))]
@router.post("/transactions", response_model=TransactionOut, status_code=201)
def add_transaction(data: TransactionInput, db: Session = Depends(get_db), current=Depends(shop)): return out(create_transaction(db, current, data))
@router.patch("/transactions/{transaction_id}", response_model=TransactionOut)
def edit_transaction(transaction_id: int, data: TransactionUpdate, db: Session = Depends(get_db), current=Depends(shop)): return out(update_transaction(db, current, transaction_id, data))
@router.post("/transactions/{transaction_id}/confirm", response_model=TransactionOut)
def confirm(transaction_id: int, db: Session = Depends(get_db), current=Depends(shop)): return out(confirm_transaction(db, current, transaction_id))
@router.post("/transactions/{transaction_id}/reject", response_model=TransactionOut)
def reject(transaction_id: int, db: Session = Depends(get_db), current=Depends(shop)): return out(reject_transaction(db, current, transaction_id))


@router.post("/voice/transcribe")
async def transcribe(audio: UploadFile = File(...), language: str | None = Form(None)): return await groq_service.transcribe(audio, language=language)
@router.post("/voice/process")
async def process_voice(audio: UploadFile = File(...), language: str | None = Form(None), db: Session = Depends(get_db), current=Depends(shop)):
    target_lang = language or current.preferred_language
    speech = await groq_service.transcribe(audio, language=target_lang); proposal = await groq_service.extract(speech["transcript"], speech["language"])
    if not proposal.is_transaction or not proposal.type: return {"transcript": speech["transcript"], "language": speech["language"], "proposal": proposal, "transaction": None}
    customer_id = None
    if proposal.customer_name:
        matches = list(db.scalars(select(Customer).where(Customer.shop_id == current.id, Customer.name.ilike(proposal.customer_name))))
        if len(matches) == 1: customer_id = matches[0].id
        else: proposal.clarification_needed = True
    items = []
    if proposal.product_name and proposal.quantity:
        products = list(db.scalars(select(Product).where(Product.shop_id == current.id, Product.name.ilike(proposal.product_name))))
        if len(products) == 1:
            items = [{"product_id": products[0].id, "quantity": proposal.quantity, "unit_price": products[0].selling_price}]
        else:
            proposal.clarification_needed = True
    txn = create_transaction(db, current, TransactionInput(type=proposal.type, amount=proposal.amount, payment_method=proposal.payment_method, customer_id=customer_id, category=proposal.category, language=proposal.language, transcript_excerpt=speech["transcript"], clarification_needed=proposal.clarification_needed, items=items))
    return {"transcript": speech["transcript"], "language": speech["language"], "proposal": proposal, "transaction": out(txn)}
@router.post("/voice/conversational-turn", response_model=ConversationalTurnResponse)
async def voice_conversational_turn(
    audio: UploadFile | None = File(None),
    text: str | None = Form(None),
    pending_transaction_id: int | None = Form(None),
    language: str | None = Form(None),
    session_id: int | None = Form(None),
    db: Session = Depends(get_db),
    current=Depends(shop),
):
    return await handle_conversational_turn(
        db, current, audio=audio, text=text,
        pending_transaction_id=pending_transaction_id,
        language=language, session_id=session_id
    )


@router.post("/voice/conversational-turn-json", response_model=ConversationalTurnResponse)
async def voice_conversational_turn_json(
    payload: ConversationalTurnRequest,
    db: Session = Depends(get_db),
    current=Depends(shop),
):
    return await handle_conversational_turn(
        db, current, text=payload.text,
        pending_transaction_id=payload.pending_transaction_id,
        language=payload.language, session_id=payload.session_id
    )


@router.post("/demo/reseed")
def reseed_demo(db: Session = Depends(get_db), current=Depends(shop)):
    return seed_demo_data(db, force=True)


@router.get("/voice/pending", response_model=list[TransactionOut])
def voice_pending(db: Session = Depends(get_db), current=Depends(shop)): return pending_transactions(db, current)


@router.get("/reports/daily")
def report_daily(day: date | None = None, db: Session = Depends(get_db), current=Depends(shop)): return daily_report(db, current.id, day)
@router.get("/reports/analytics", response_model=AnalyticsReportOut)
def report_analytics(
    range: str = "today",
    start_date: date | None = None,
    end_date: date | None = None,
    db: Session = Depends(get_db),
    current=Depends(shop),
):
    return analytics_report(db, current.id, range_type=range, start_d=start_date, end_d=end_date)

@router.get("/reports/sales")
def report_sales(day: date | None = None, db: Session = Depends(get_db), current=Depends(shop)): return {"total_sales": daily_report(db, current.id, day)["total_sales"]}
@router.get("/reports/expenses")
def report_expenses(day: date | None = None, db: Session = Depends(get_db), current=Depends(shop)): return {"total_expenses": daily_report(db, current.id, day)["total_expenses"]}
@router.get("/reports/credits")
def report_credits(day: date | None = None, db: Session = Depends(get_db), current=Depends(shop)): return {"customers": daily_report(db, current.id, day)["outstanding_customers"]}
@router.get("/reports/inventory")
def report_inventory(db: Session = Depends(get_db), current=Depends(shop)): return list(db.scalars(select(Product).where(Product.shop_id == current.id)))
@router.get("/reports/export/excel")
def excel(
    day: date | None = None,
    range: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    db: Session = Depends(get_db),
    current=Depends(shop),
):
    if range or start_date or end_date:
        rep = analytics_report(db, current.id, range_type=range or "custom", start_d=start_date, end_d=end_date)
    else:
        rep = daily_report(db, current.id, day)
    return StreamingResponse(export_excel(rep), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=hisabvani-report.xlsx"})

@router.get("/reports/export/pdf")
def pdf(
    day: date | None = None,
    range: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    db: Session = Depends(get_db),
    current=Depends(shop),
):
    if range or start_date or end_date:
        rep = analytics_report(db, current.id, range_type=range or "custom", start_d=start_date, end_d=end_date)
    else:
        rep = daily_report(db, current.id, day)
    return StreamingResponse(export_pdf(rep), media_type="application/pdf", headers={"Content-Disposition": "attachment; filename=hisabvani-report.pdf"})
