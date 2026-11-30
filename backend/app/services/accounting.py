from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session, selectinload

from ..models import (
    Customer,
    Product,
    Shop,
    ShopSession,
    StockAdjustmentDirection,
    Supplier,
    Transaction,
    TransactionItem,
    TransactionStatus,
    TransactionType,
)
from ..schemas import TransactionInput, TransactionUpdate


def get_or_create_shop(db: Session) -> Shop:
    shop = db.scalar(select(Shop).order_by(Shop.id))
    if not shop:
        shop = Shop(name="My Shop", preferred_language="Hindi")
        db.add(shop); db.commit(); db.refresh(shop)
    return shop


def current_session(db: Session, shop_id: int) -> ShopSession | None:
    return db.scalar(
        select(ShopSession)
        .where(ShopSession.shop_id == shop_id, ShopSession.status.in_(["active", "paused"]))
        .order_by(ShopSession.started_at.desc())
    )


def customer_balance(db: Session, customer_id: int) -> Decimal:
    """Return outstanding balance for a customer (credit sales minus confirmed repayments)."""
    sales = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.customer_id == customer_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.type == TransactionType.sale,
            Transaction.payment_method == "credit",
        )
    ) or Decimal("0")
    payments = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.customer_id == customer_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.type == TransactionType.payment,
        )
    ) or Decimal("0")
    return Decimal(sales) - Decimal(payments)


def supplier_balance(db: Session, supplier_id: int) -> Decimal:
    """Return outstanding payable balance for a supplier (credit purchases minus confirmed supplier payments)."""
    credit_purchases = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.supplier_id == supplier_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.type == TransactionType.purchase,
            Transaction.payment_method == "credit",
        )
    ) or Decimal("0")
    payments = db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.supplier_id == supplier_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.type == TransactionType.payment,
        )
    ) or Decimal("0")
    return Decimal(credit_purchases) - Decimal(payments)


def customer_balances_for_shop(db: Session, shop_id: int, name_query: str | None = None):
    """Return current customer balances with one aggregate query for the shop."""
    totals = (
        select(
            Transaction.customer_id.label("customer_id"),
            func.sum(case((Transaction.type == TransactionType.sale, Transaction.amount), else_=0)).label("credit_sales"),
            func.sum(case((Transaction.type == TransactionType.payment, Transaction.amount), else_=0)).label("payments"),
        )
        .join(Customer, Customer.id == Transaction.customer_id)
        .where(
            Transaction.shop_id == shop_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.customer_id.is_not(None),
            Customer.shop_id == shop_id,
            and_(
                Transaction.type == TransactionType.sale,
                Transaction.payment_method == "credit",
            ) | (Transaction.type == TransactionType.payment),
        )
        .group_by(Transaction.customer_id)
    )
    if name_query:
        totals = totals.where(Customer.name.ilike(f"%{name_query}%"))
    totals = totals.subquery()
    query = (
        select(
            Customer,
            func.coalesce(totals.c.credit_sales, 0),
            func.coalesce(totals.c.payments, 0),
        )
        .outerjoin(totals, totals.c.customer_id == Customer.id)
        .where(Customer.shop_id == shop_id)
    )
    if name_query:
        query = query.where(Customer.name.ilike(f"%{name_query}%"))
    return [
        (customer, Decimal(credit_sales or 0) - Decimal(payments or 0))
        for customer, credit_sales, payments in db.execute(query.order_by(Customer.name))
    ]


def supplier_balances_for_shop(db: Session, shop_id: int, name_query: str | None = None):
    """Return current supplier payables with one aggregate query for the shop."""
    totals = (
        select(
            Transaction.supplier_id.label("supplier_id"),
            func.sum(case((Transaction.type == TransactionType.purchase, Transaction.amount), else_=0)).label("credit_purchases"),
            func.sum(case((Transaction.type == TransactionType.payment, Transaction.amount), else_=0)).label("payments"),
        )
        .join(Supplier, Supplier.id == Transaction.supplier_id)
        .where(
            Transaction.shop_id == shop_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.supplier_id.is_not(None),
            Supplier.shop_id == shop_id,
            and_(
                Transaction.type == TransactionType.purchase,
                Transaction.payment_method == "credit",
            ) | (Transaction.type == TransactionType.payment),
        )
        .group_by(Transaction.supplier_id)
    )
    if name_query:
        totals = totals.where(Supplier.name.ilike(f"%{name_query}%"))
    totals = totals.subquery()
    query = (
        select(
            Supplier,
            func.coalesce(totals.c.credit_purchases, 0),
            func.coalesce(totals.c.payments, 0),
        )
        .outerjoin(totals, totals.c.supplier_id == Supplier.id)
        .where(Supplier.shop_id == shop_id)
    )
    if name_query:
        query = query.where(Supplier.name.ilike(f"%{name_query}%"))
    return [
        (supplier, Decimal(credit_purchases or 0) - Decimal(payments or 0))
        for supplier, credit_purchases, payments in db.execute(query.order_by(Supplier.name))
    ]


def total_supplier_payable(db: Session, shop_id: int) -> Decimal:
    """Return total outstanding payables owed to all suppliers of the shop."""
    return sum((balance for _, balance in supplier_balances_for_shop(db, shop_id)), start=Decimal("0"))


def serialize_transaction(txn: Transaction) -> dict:
    cust_name = txn.customer.name if txn.customer else (
        txn.category.split(":", 1)[1] if txn.category and txn.category.startswith("new_cust:") else None
    )
    return {
        "id": txn.id,
        "type": txn.type,
        "amount": txn.amount,
        "payment_method": txn.payment_method,
        "category": txn.category,
        "status": txn.status,
        "customer_id": txn.customer_id,
        "customer_name": cust_name,
        "supplier_id": txn.supplier_id,
        "supplier_name": txn.supplier.name if txn.supplier else None,
        "language": txn.language,
        "transcript_excerpt": txn.transcript_excerpt,
        "clarification_needed": txn.clarification_needed,
        "conversation_state": txn.conversation_state,
        "is_demo": getattr(txn, "is_demo", False),
        "created_at": txn.created_at,
        "updated_at": txn.updated_at,
        "items": [
            {
                "id": item.id,
                "product_id": item.product_id,
                "product_name": item.product.name if item.product else None,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "adjustment_direction": item.adjustment_direction,
            }
            for item in txn.items
        ],
    }


def _validate(db: Session, shop_id: int, data: TransactionInput) -> None:
    if data.customer_id and not db.scalar(
        select(Customer).where(Customer.id == data.customer_id, Customer.shop_id == shop_id)
    ):
        raise HTTPException(404, "Customer not found")
    if data.supplier_id and not db.scalar(
        select(Supplier).where(Supplier.id == data.supplier_id, Supplier.shop_id == shop_id)
    ):
        raise HTTPException(404, "Supplier not found")
    for item in data.items:
        if item.product_id and not db.scalar(
            select(Product).where(Product.id == item.product_id, Product.shop_id == shop_id)
        ):
            raise HTTPException(404, "Product not found")


def get_transaction(db: Session, transaction_id: int) -> Transaction:
    txn = db.scalar(
        select(Transaction)
        .options(
            selectinload(Transaction.items).selectinload(TransactionItem.product),
            selectinload(Transaction.customer),
            selectinload(Transaction.supplier),
        )
        .where(Transaction.id == transaction_id)
    )
    if not txn:
        raise HTTPException(404, "Transaction not found")
    return txn


def create_transaction(db: Session, shop: Shop, data: TransactionInput) -> Transaction:
    _validate(db, shop.id, data)
    active = current_session(db, shop.id)
    txn = Transaction(
        shop_id=shop.id,
        session_id=data.session_id or (active.id if active else None),
        type=data.type,
        amount=data.amount,
        payment_method=data.payment_method,
        category=data.category,
        customer_id=data.customer_id,
        supplier_id=data.supplier_id,
        language=data.language,
        transcript_excerpt=data.transcript_excerpt,
        clarification_needed=data.clarification_needed,
        conversation_state=data.conversation_state,
        is_demo=data.is_demo,
        status=TransactionStatus.pending,
    )
    txn.items = [TransactionItem(**item.model_dump()) for item in data.items]
    db.add(txn); db.commit()
    return get_transaction(db, txn.id)


def update_transaction(db: Session, shop: Shop, transaction_id: int, data: TransactionUpdate) -> Transaction:
    txn = get_transaction(db, transaction_id)
    if txn.shop_id != shop.id:
        raise HTTPException(404, "Transaction not found")
    if txn.status != TransactionStatus.pending:
        raise HTTPException(409, "Only pending transactions can be edited")
    values = data.model_dump(exclude_unset=True, exclude={"items"})
    if values.get("customer_id") is not None and not db.scalar(
        select(Customer).where(Customer.id == values["customer_id"], Customer.shop_id == shop.id)
    ):
        raise HTTPException(404, "Customer not found")
    if values.get("supplier_id") is not None and not db.scalar(
        select(Supplier).where(Supplier.id == values["supplier_id"], Supplier.shop_id == shop.id)
    ):
        raise HTTPException(404, "Supplier not found")
    for key, value in values.items():
        setattr(txn, key, value)
    if data.items is not None:
        txn.items.clear()
        txn.items.extend(TransactionItem(**item.model_dump()) for item in data.items)
    db.commit()
    return get_transaction(db, txn.id)


def _apply_inventory(db: Session, txn: Transaction) -> None:
    """
    Apply stock mutations for a transaction being confirmed.

    Rules:
    - sale:             stock -= qty  (guard: stock must not go negative)
    - purchase:         stock += qty  (restocking; always increases; updates cost_price if unit_price provided)
    - stock_adjustment:
        direction=increase or NULL → stock += qty
        direction=decrease         → stock -= qty  (guard: stock must not go negative)

    expense / payment transactions never touch inventory.
    """
    for item in txn.items:
        if not item.product or item.quantity is None:
            continue

        product = item.product
        qty = item.quantity

        if txn.type == TransactionType.sale:
            if product.stock_quantity < qty:
                raise HTTPException(
                    422,
                    f"Insufficient stock for '{product.name}': "
                    f"available {product.stock_quantity} {product.unit}, "
                    f"requested {qty} {product.unit}.",
                )
            product.stock_quantity -= qty

        elif txn.type == TransactionType.purchase:
            # Purchasing restocks and updates cost price if provided
            product.stock_quantity += qty
            if item.unit_price is not None and item.unit_price > 0:
                product.cost_price = item.unit_price

        elif txn.type == TransactionType.stock_adjustment:
            direction = item.adjustment_direction or StockAdjustmentDirection.increase
            if direction == StockAdjustmentDirection.decrease:
                if product.stock_quantity < qty:
                    raise HTTPException(
                        422,
                        f"Cannot reduce stock of '{product.name}' by {qty} {product.unit}: "
                        f"only {product.stock_quantity} {product.unit} available.",
                    )
                product.stock_quantity -= qty
            else:
                product.stock_quantity += qty


def _check_repayment(db: Session, txn: Transaction) -> None:
    """
    Guard:
    - A customer payment (repayment) must not exceed the customer's outstanding balance.
    - A supplier payment must not exceed the supplier's payable balance.
    """
    if txn.type != TransactionType.payment:
        return
    if txn.amount is None:
        return
    if txn.customer_id:
        balance = customer_balance(db, txn.customer_id)
        if txn.amount > balance:
            raise HTTPException(
                422,
                f"Repayment ₹{txn.amount} exceeds outstanding balance ₹{balance}. "
                "Cannot create a negative outstanding balance.",
            )
    elif txn.supplier_id:
        balance = supplier_balance(db, txn.supplier_id)
        if txn.amount > balance:
            raise HTTPException(
                422,
                f"Payment ₹{txn.amount} exceeds supplier payable balance ₹{balance}. "
                "Cannot create a negative payable balance.",
            )


def confirm_transaction(db: Session, shop: Shop, transaction_id: int) -> Transaction:
    txn = get_transaction(db, transaction_id)
    if txn.shop_id != shop.id:
        raise HTTPException(404, "Transaction not found")
    if txn.status == TransactionStatus.confirmed:
        return txn
    if txn.status == TransactionStatus.rejected:
        raise HTTPException(409, "Rejected transactions cannot be confirmed")
    if txn.clarification_needed:
        raise HTTPException(422, "Resolve the clarification before confirming")
    if (
        txn.type in {TransactionType.sale, TransactionType.expense, TransactionType.purchase, TransactionType.payment}
        and txn.amount is None
    ):
        raise HTTPException(422, "Amount is required before confirming")
    if txn.payment_method == "credit" and txn.type == TransactionType.sale and not txn.customer_id:
        raise HTTPException(422, "Credit sales require a customer")
    if txn.payment_method == "credit" and txn.type == TransactionType.purchase and not txn.supplier_id:
        raise HTTPException(422, "Credit purchases require a supplier")
    if txn.type == TransactionType.payment and not txn.customer_id and not txn.supplier_id:
        raise HTTPException(422, "Repayments and payments require a customer or supplier")

    # --- Business-rule guards (run before any mutation) ---
    _check_repayment(db, txn)

    # --- Atomic confirmation: apply inventory then flip status in one commit ---
    try:
        _apply_inventory(db, txn)
        txn.status = TransactionStatus.confirmed
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(500, f"Confirmation failed and was rolled back: {exc}") from exc

    return get_transaction(db, txn.id)


def reject_transaction(db: Session, shop: Shop, transaction_id: int) -> Transaction:
    txn = get_transaction(db, transaction_id)
    if txn.shop_id != shop.id:
        raise HTTPException(404, "Transaction not found")
    if txn.status == TransactionStatus.confirmed:
        raise HTTPException(409, "Confirmed transactions cannot be rejected")
    txn.status = TransactionStatus.rejected
    db.commit()
    return get_transaction(db, txn.id)
