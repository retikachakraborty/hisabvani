from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session, selectinload

from ..models import Product, Shop, Transaction, TransactionItem, TransactionStatus, TransactionType
from .accounting import customer_balances_for_shop, supplier_balances_for_shop


def resolve_date_range(range_type: str | None, start_d: date | None, end_d: date | None) -> tuple[date, date, str]:
    today = datetime.utcnow().date()
    if range_type == "yesterday":
        y = today - timedelta(days=1)
        return y, y, "yesterday"
    elif range_type == "last_7_days":
        return today - timedelta(days=6), today, "last_7_days"
    elif range_type == "last_30_days":
        return today - timedelta(days=29), today, "last_30_days"
    elif range_type in ("all_time", "total_business"):
        # The actual bounds are filled in by analytics_report from the shop's
        # confirmed entries.  A rolling 30-day window is not "all time".
        return date.min, today, "all_time"
    elif range_type == "custom" and start_d and end_d:
        return start_d, end_d, "custom"
    return today, today, "today"


def calculate_cogs_and_profit(db: Session, shop_id: int, start_dt: datetime, end_dt: datetime) -> tuple[Decimal, Decimal, bool]:
    """
    Calculate COGS (Cost of Goods Sold) and Gross Profit for confirmed sales in period.
    Returns: (cogs, gross_profit, cost_data_incomplete)
    """
    sales = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.shop_id == shop_id,
                Transaction.status == TransactionStatus.confirmed,
                Transaction.type == TransactionType.sale,
                Transaction.created_at.between(start_dt, end_dt),
            )
            .options(selectinload(Transaction.items).selectinload(TransactionItem.product))
        )
    )

    total_sales_revenue = sum((Decimal(str(s.amount or 0)) for s in sales), start=Decimal("0"))
    total_cogs = Decimal("0")
    cost_data_incomplete = False

    for s in sales:
        if not s.items:
            # Sale without item breakdown: cannot compute exact COGS
            cost_data_incomplete = True
            continue
        for item in s.items:
            if not item.product or item.quantity is None:
                cost_data_incomplete = True
                continue
            if item.product.cost_price is not None:
                total_cogs += Decimal(str(item.product.cost_price)) * Decimal(str(item.quantity))
            else:
                cost_data_incomplete = True

    gross_profit = total_sales_revenue - total_cogs
    return total_cogs, gross_profit, cost_data_incomplete


def top_selling_products(db: Session, shop_id: int, start_dt: datetime, end_dt: datetime) -> list[dict]:
    """Aggregate only itemised, confirmed sales; never infer product sales from notes."""
    rows = db.execute(
        select(
            Product.name,
            func.coalesce(func.sum(TransactionItem.quantity), 0).label("quantity"),
            func.coalesce(func.sum(TransactionItem.quantity * TransactionItem.unit_price), 0).label("revenue"),
        )
        .join(TransactionItem, TransactionItem.product_id == Product.id)
        .join(Transaction, TransactionItem.transaction_id == Transaction.id)
        .where(
            Transaction.shop_id == shop_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.type == TransactionType.sale,
            Transaction.created_at.between(start_dt, end_dt),
        )
        .group_by(Product.id, Product.name)
        .order_by(func.sum(TransactionItem.quantity).desc(), Product.name)
        .limit(10)
    ).all()
    return [
        {"name": name, "quantity": Decimal(str(quantity)), "revenue": Decimal(str(revenue))}
        for name, quantity, revenue in rows
    ]


def daily_report(db: Session, shop_id: int, day: date | None = None) -> dict:
    target = day or datetime.utcnow().date()
    start = datetime.combine(target, time.min)
    end = datetime.combine(target, time.max)

    def total(kind: TransactionType, payment: str | None = None) -> Decimal:
        clauses = [
            Transaction.shop_id == shop_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.type == kind,
            Transaction.created_at.between(start, end),
        ]
        if payment:
            clauses.append(Transaction.payment_method == payment)
        return Decimal(db.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(*clauses)) or 0)

    total_sales = total(TransactionType.sale)
    total_expenses = total(TransactionType.expense)
    total_purchases = total(TransactionType.purchase)
    cogs, gross_profit, cost_incomplete = calculate_cogs_and_profit(db, shop_id, start, end)
    net_profit = gross_profit - total_expenses

    # Customer balances
    cust_balances = [
        {"customer_id": customer.id, "name": customer.name, "outstanding_balance": balance}
        for customer, balance in customer_balances_for_shop(db, shop_id)
    ]

    # Supplier balances
    supp_balances = [
        {"supplier_id": supplier.id, "name": supplier.name, "payable_balance": balance}
        for supplier, balance in supplier_balances_for_shop(db, shop_id)
    ]

    return {
        "date": target,
        "total_sales": total_sales,
        "total_purchases": total_purchases,
        "total_expenses": total_expenses,
        "cogs": cogs,
        "gross_profit": gross_profit,
        "net_profit": net_profit,
        "cash_received": total(TransactionType.sale, "cash"),
        "upi_received": total(TransactionType.sale, "upi"),
        "bank_received": total(TransactionType.sale, "bank"),
        "credit_sales": total(TransactionType.sale, "credit"),
        "repayments": total(TransactionType.payment),
        "cost_data_incomplete": cost_incomplete,
        "confirmed_transaction_count": db.scalar(
            select(func.count(Transaction.id)).where(
                Transaction.shop_id == shop_id,
                Transaction.status == TransactionStatus.confirmed,
                Transaction.created_at.between(start, end),
            )
        ) or 0,
        "pending_transaction_count": db.scalar(
            select(func.count(Transaction.id)).where(
                Transaction.shop_id == shop_id, Transaction.status == TransactionStatus.pending
            )
        ) or 0,
        "outstanding_customers": [item for item in cust_balances if item["outstanding_balance"] != 0],
        "payable_suppliers": [item for item in supp_balances if item["payable_balance"] != 0],
    }


def khata_summary(db: Session, shop_id: int) -> dict:
    """Return only the fresh financial figures shown above the Khata lists."""
    target = datetime.utcnow().date()
    start = datetime.combine(target, time.min)
    end = datetime.combine(target, time.max)
    totals = db.execute(
        select(Transaction.type, func.coalesce(func.sum(Transaction.amount), 0))
        .where(
            Transaction.shop_id == shop_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.type.in_((TransactionType.sale, TransactionType.expense)),
            Transaction.created_at.between(start, end),
        )
        .group_by(Transaction.type)
    ).all()
    totals_by_type = {txn_type: Decimal(amount or 0) for txn_type, amount in totals}
    _, gross_profit, _ = calculate_cogs_and_profit(db, shop_id, start, end)
    return {
        "today_sales": totals_by_type.get(TransactionType.sale, Decimal("0")),
        "today_gross_profit": gross_profit,
        "today_net_profit": gross_profit - totals_by_type.get(TransactionType.expense, Decimal("0")),
        "outstanding_credit": sum((balance for _, balance in customer_balances_for_shop(db, shop_id)), start=Decimal("0")),
        "supplier_payable": sum((balance for _, balance in supplier_balances_for_shop(db, shop_id)), start=Decimal("0")),
    }


def analytics_report(
    db: Session,
    shop_id: int,
    range_type: str | None = None,
    start_d: date | None = None,
    end_d: date | None = None,
) -> dict:
    start_date, end_date, resolved_label = resolve_date_range(range_type, start_d, end_d)
    if resolved_label == "all_time":
        first_entry = db.scalar(
            select(func.min(Transaction.created_at)).where(
                Transaction.shop_id == shop_id,
                Transaction.status == TransactionStatus.confirmed,
            )
        )
        start_date = first_entry.date() if first_entry else datetime.utcnow().date()
    start_dt = datetime.combine(start_date, time.min)
    end_dt = datetime.combine(end_date, time.max)

    def total_range(kind: TransactionType, payment: str | None = None) -> Decimal:
        clauses = [
            Transaction.shop_id == shop_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.type == kind,
            Transaction.created_at.between(start_dt, end_dt),
        ]
        if payment:
            clauses.append(Transaction.payment_method == payment)
        return Decimal(db.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(*clauses)) or 0)

    total_sales = total_range(TransactionType.sale)
    total_purchases = total_range(TransactionType.purchase)
    total_expenses = total_range(TransactionType.expense)
    cash_received = total_range(TransactionType.sale, "cash")
    upi_received = total_range(TransactionType.sale, "upi")
    bank_received = total_range(TransactionType.sale, "bank")
    credit_sales = total_range(TransactionType.sale, "credit")
    classified_sales = cash_received + upi_received + bank_received + credit_sales
    # A historical entry with no payment method is not silently assigned to
    # cash.  Keeping it visible makes the sales reconciliation auditable.
    unclassified_sales = total_sales - classified_sales

    # Repayments (payments with customer_id)
    repayments = Decimal(
        db.scalar(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                Transaction.shop_id == shop_id,
                Transaction.status == TransactionStatus.confirmed,
                Transaction.type == TransactionType.payment,
                Transaction.customer_id != None,  # noqa: E711
                Transaction.created_at.between(start_dt, end_dt),
            )
        ) or 0
    )

    # Supplier payments (payments with supplier_id)
    supplier_payments = Decimal(
        db.scalar(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                Transaction.shop_id == shop_id,
                Transaction.status == TransactionStatus.confirmed,
                Transaction.type == TransactionType.payment,
                Transaction.supplier_id != None,  # noqa: E711
                Transaction.created_at.between(start_dt, end_dt),
            )
        ) or 0
    )

    cogs, gross_profit, cost_incomplete = calculate_cogs_and_profit(db, shop_id, start_dt, end_dt)
    net_profit = gross_profit - total_expenses

    # Time series day-by-day filling
    delta = (end_date - start_date).days
    daily_totals = db.execute(
        select(
            func.date(Transaction.created_at).label("day"),
            Transaction.type,
            func.coalesce(func.sum(Transaction.amount), 0),
        )
        .where(
            Transaction.shop_id == shop_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.type.in_((TransactionType.sale, TransactionType.purchase, TransactionType.expense)),
            Transaction.created_at.between(start_dt, end_dt),
        )
        .group_by(func.date(Transaction.created_at), Transaction.type)
    ).all()
    totals_by_day: dict[str, dict[TransactionType, Decimal]] = {}
    for day_value, txn_type, amount in daily_totals:
        totals_by_day.setdefault(str(day_value), {})[txn_type] = Decimal(amount or 0)

    daily_cogs_rows = db.execute(
        select(
            func.date(Transaction.created_at).label("day"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(Product.cost_price.is_not(None), TransactionItem.quantity.is_not(None)),
                            Product.cost_price * TransactionItem.quantity,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        )
        .outerjoin(TransactionItem, TransactionItem.transaction_id == Transaction.id)
        .outerjoin(Product, Product.id == TransactionItem.product_id)
        .where(
            Transaction.shop_id == shop_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.type == TransactionType.sale,
            Transaction.created_at.between(start_dt, end_dt),
        )
        .group_by(func.date(Transaction.created_at))
    ).all()
    cogs_by_day = {str(day_value): Decimal(cogs or 0) for day_value, cogs in daily_cogs_rows}

    time_series = []
    for i in range(delta + 1):
        cur_d = start_date + timedelta(days=i)
        day_key = cur_d.strftime("%Y-%m-%d")
        daily = totals_by_day.get(day_key, {})
        d_sales = daily.get(TransactionType.sale, Decimal("0"))
        d_purchases = daily.get(TransactionType.purchase, Decimal("0"))
        d_expenses = daily.get(TransactionType.expense, Decimal("0"))
        d_gross = d_sales - cogs_by_day.get(day_key, Decimal("0"))
        time_series.append({
            "date": day_key,
            "sales": d_sales,
            "purchases": d_purchases,
            "expenses": d_expenses,
            "gross_profit": d_gross,
            "net_profit": d_gross - d_expenses,
        })

    # Inventory Valuation & Low Stock
    shop = db.get(Shop, shop_id)
    threshold = shop.low_stock_threshold if shop else 5

    products = list(db.scalars(select(Product).where(Product.shop_id == shop_id)))
    inventory_val = Decimal("0")
    low_stock_items = []
    for p in products:
        if p.cost_price is not None:
            inventory_val += Decimal(str(p.cost_price)) * Decimal(str(p.stock_quantity))
        if p.stock_quantity <= threshold:
            low_stock_items.append({
                "id": p.id,
                "name": p.name,
                "stock_quantity": p.stock_quantity,
                "unit": p.unit,
                "selling_price": p.selling_price,
            })

    # Customers with outstanding balances
    cust_balances = [
        {"customer_id": customer.id, "name": customer.name, "phone": customer.phone, "outstanding_balance": balance}
        for customer, balance in customer_balances_for_shop(db, shop_id)
    ]
    outstanding_customers = [c for c in cust_balances if c["outstanding_balance"] != 0]

    # Suppliers with payable balances
    supp_balances = [
        {"supplier_id": supplier.id, "name": supplier.name, "phone": supplier.phone, "payable_balance": balance}
        for supplier, balance in supplier_balances_for_shop(db, shop_id)
    ]
    payable_suppliers = [s for s in supp_balances if s["payable_balance"] != 0]

    confirmed_transaction_count = db.scalar(
        select(func.count(Transaction.id)).where(
            Transaction.shop_id == shop_id,
            Transaction.status == TransactionStatus.confirmed,
            Transaction.created_at.between(start_dt, end_dt),
        )
    ) or 0
    pending_transaction_count = db.scalar(
        select(func.count(Transaction.id)).where(
            Transaction.shop_id == shop_id,
            Transaction.status == TransactionStatus.pending,
        )
    ) or 0

    return {
        "date_range": resolved_label,
        "start_date": start_date.strftime("%Y-%m-%d"),
        "end_date": end_date.strftime("%Y-%m-%d"),
        "total_sales": total_sales,
        "total_purchases": total_purchases,
        "total_expenses": total_expenses,
        "cost_of_goods_sold": cogs,
        "gross_profit": gross_profit,
        "net_profit": net_profit,
        "cash_received": cash_received,
        "cash_sales": cash_received,
        "upi_received": upi_received,
        "upi_sales": upi_received,
        "bank_received": bank_received,
        "credit_sales": credit_sales,
        "unclassified_sales": unclassified_sales,
        "repayments": repayments,
        "supplier_payments": supplier_payments,
        # These are current ledger balances, deliberately independent of the
        # selected reporting period.  The labels in the UI call that out.
        "customer_credit_balance": sum((c["outstanding_balance"] for c in outstanding_customers), start=Decimal("0")),
        "supplier_payable_balance": sum((s["payable_balance"] for s in payable_suppliers), start=Decimal("0")),
        "cost_data_incomplete": cost_incomplete,
        "time_series": time_series,
        "top_selling_products": top_selling_products(db, shop_id, start_dt, end_dt),
        "inventory_valuation": inventory_val,
        "low_stock_count": len(low_stock_items),
        "low_stock_products": low_stock_items,
        "outstanding_customers": outstanding_customers,
        "payable_suppliers": payable_suppliers,
        "supplier_payables": payable_suppliers,
        "confirmed_transaction_count": confirmed_transaction_count,
        "pending_transaction_count": pending_transaction_count,
    }


def export_excel(report: dict) -> BytesIO:
    book = Workbook()
    sheet = book.active
    sheet.title = "Financial Summary"

    # Header styling
    title_font = Font(name="Arial", size=14, bold=True, color="064E3B")
    section_font = Font(name="Arial", size=11, bold=True, color="1F2937")
    header_fill = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")

    sheet.append(["HisabVani Financial Report"])
    sheet["A1"].font = title_font

    date_label = f"Period: {report.get('start_date', report.get('date'))} to {report.get('end_date', report.get('date'))}"
    sheet.append([date_label])
    sheet.append([])

    sheet.append(["Metric", "Amount (INR)"])
    sheet["A4"].fill = header_fill
    sheet["B4"].fill = header_fill
    sheet["A4"].font = section_font
    sheet["B4"].font = section_font

    metrics = [
        ("Total Sales Revenue", float(report.get("total_sales", 0))),
        ("Total Inventory Purchases", float(report.get("total_purchases", 0))),
        ("Total Operating Expenses", float(report.get("total_expenses", 0))),
        ("Gross Profit (Sales - COGS)", float(report.get("gross_profit", 0))),
        ("Net Operating Profit", float(report.get("net_profit", 0))),
        ("Cash Received", float(report.get("cash_received", 0))),
        ("UPI Received", float(report.get("upi_received", 0))),
        ("Credit Given (Udhaar)", float(report.get("credit_sales", 0))),
        ("Customer Repayments Collected", float(report.get("repayments", 0))),
        ("Supplier Payments Made", float(report.get("supplier_payments", 0))),
    ]

    for label, val in metrics:
        sheet.append([label, val])

    if "outstanding_customers" in report and report["outstanding_customers"]:
        sheet.append([])
        sheet.append(["Customer Khata (Receivables)", "Outstanding Balance (INR)"])
        for item in report["outstanding_customers"]:
            sheet.append([item["name"], float(item["outstanding_balance"])])

    if "payable_suppliers" in report and report["payable_suppliers"]:
        sheet.append([])
        sheet.append(["Supplier Khata (Payables)", "Payable Balance (INR)"])
        for item in report["payable_suppliers"]:
            sheet.append([item["name"], float(item["payable_balance"])])

    sheet.column_dimensions["A"].width = 36
    sheet.column_dimensions["B"].width = 24

    output = BytesIO()
    book.save(output)
    output.seek(0)
    return output


def export_pdf(report: dict) -> BytesIO:
    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4)
    y = 800

    pdf.setFont("Helvetica-Bold", 16)
    pdf.setFillColor(colors.HexColor("#065F46"))
    pdf.drawString(48, y, "HisabVani Financial Report")
    y -= 24

    pdf.setFont("Helvetica", 10)
    pdf.setFillColor(colors.HexColor("#4B5563"))
    date_str = f"Period: {report.get('start_date', report.get('date'))} to {report.get('end_date', report.get('date'))}"
    pdf.drawString(48, y, date_str)
    y -= 28

    pdf.setFont("Helvetica-Bold", 11)
    pdf.setFillColor(colors.HexColor("#111827"))
    pdf.drawString(48, y, "Business Financial Summary:")
    y -= 20

    pdf.setFont("Helvetica", 10)
    metrics = [
        ("Total Sales Revenue", report.get("total_sales", 0)),
        ("Total Inventory Purchases", report.get("total_purchases", 0)),
        ("Total Operating Expenses", report.get("total_expenses", 0)),
        ("Gross Profit (Sales - COGS)", report.get("gross_profit", 0)),
        ("Net Operating Profit", report.get("net_profit", 0)),
        ("Cash Received", report.get("cash_received", 0)),
        ("UPI Received", report.get("upi_received", 0)),
        ("Credit Given (Udhaar)", report.get("credit_sales", 0)),
        ("Customer Repayments Collected", report.get("repayments", 0)),
        ("Supplier Payments Made", report.get("supplier_payments", 0)),
    ]

    for label, val in metrics:
        pdf.drawString(54, y, f"• {label}:")
        pdf.drawRightString(540, y, f"INR {val:,.2f}" if isinstance(val, (int, float, Decimal)) else str(val))
        y -= 18

    # Customer Receivables
    if report.get("outstanding_customers"):
        y -= 12
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(48, y, "Customer Receivables (Khata):")
        y -= 18
        pdf.setFont("Helvetica", 9)
        for item in report["outstanding_customers"][:6]:
            pdf.drawString(54, y, f"• {item['name']}")
            pdf.drawRightString(540, y, f"INR {float(item['outstanding_balance']):,.2f}")
            y -= 15

    # Supplier Payables
    if report.get("payable_suppliers"):
        y -= 12
        pdf.setFont("Helvetica-Bold", 11)
        pdf.drawString(48, y, "Supplier Payables:")
        y -= 18
        pdf.setFont("Helvetica", 9)
        for item in report["payable_suppliers"][:6]:
            pdf.drawString(54, y, f"• {item['name']}")
            pdf.drawRightString(540, y, f"INR {float(item['payable_balance']):,.2f}")
            y -= 15

    pdf.save()
    output.seek(0)
    return output
