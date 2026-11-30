"""
HisabVani — Idempotent Realistic Demo Data Seeder

Seeds a realistic Indian Kirana shop ("Gupta General Store") with:
- 14 customers (mix of outstanding and settled balances)
- 18 products (with realistic kirana items, pricing, and 3 low-stock products)
- 22 confirmed sales (cash, UPI, and credit sales)
- 9 credit sales
- 6 repayments (fully settled and partially paid accounts)
- 8 purchases (restocking inventory)
- 8 expenses (rent, electricity, transport, wages, etc.)
- 2 stock adjustments (1 damage/wastage decrease, 1 audit increase)
- 4 pending transactions (including voice entries needing review)

All balances, stock quantities, and daily reports reconcile through the accounting engine.
The seed is idempotent: runs automatically when empty, never duplicates on restart.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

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
from .accounting import confirm_transaction, create_transaction, get_or_create_shop
from ..schemas import TransactionInput


LEGACY_TEST_CUSTOMER_NAME = "Docker Persistence Check"
LEGACY_TEST_CUSTOMER_PHONE = "0000000000"


def remove_legacy_test_customer(db: Session) -> int:
    """Remove only the old Docker persistence-test fixture and its own entries.

    This is intentionally not part of the demo seed.  The exact name/phone
    conjunction prevents a similarly named real customer from being touched.
    Any transactions linked to this synthetic customer are fixture data too;
    no other customer or transaction is considered by this cleanup.
    """
    fixtures = list(db.scalars(
        select(Customer).where(
            Customer.name == LEGACY_TEST_CUSTOMER_NAME,
            Customer.phone == LEGACY_TEST_CUSTOMER_PHONE,
        )
    ))
    for fixture in fixtures:
        for txn in list(db.scalars(select(Transaction).where(Transaction.customer_id == fixture.id))):
            db.delete(txn)
        db.delete(fixture)
    if fixtures:
        db.commit()
    return len(fixtures)


def repair_legacy_demo_sales(db: Session) -> int:
    """Bring pre-fix *demo* sale headers in line with their item lines.

    Older releases seeded totals that did not equal the recorded product
    quantities and selling prices.  This migration is deliberately limited to
    is_demo rows with item lines; customer-entered transactions are untouched.
    """
    repaired = 0
    demo_sales = list(db.scalars(
        select(Transaction).where(
            Transaction.is_demo == True,  # noqa: E712
            Transaction.type == TransactionType.sale,
            Transaction.status == TransactionStatus.confirmed,
        )
    ))
    for sale in demo_sales:
        if not sale.items:
            continue
        item_total = sum(
            ((item.quantity or Decimal("0")) * (item.unit_price or Decimal("0")) for item in sale.items),
            start=Decimal("0"),
        )
        if sale.amount != item_total:
            sale.amount = item_total
            repaired += 1

    # The two fully-settled demo khatas must remain settled after their sale
    # headers are corrected.  These rows are identified by demo status plus
    # the exact seeded customer, never by a real customer's data.
    for customer_name in ("Suresh Verma", "Sunita Gupta"):
        customer = db.scalar(select(Customer).where(Customer.name == customer_name, Customer.is_demo == True))  # noqa: E712
        if not customer:
            continue
        credit_total = sum(
            (t.amount or Decimal("0") for t in db.scalars(select(Transaction).where(
                Transaction.customer_id == customer.id,
                Transaction.is_demo == True,  # noqa: E712
                Transaction.type == TransactionType.sale,
                Transaction.payment_method == "credit",
                Transaction.status == TransactionStatus.confirmed,
            ))), start=Decimal("0")
        )
        payment = db.scalar(select(Transaction).where(
            Transaction.customer_id == customer.id,
            Transaction.is_demo == True,  # noqa: E712
            Transaction.type == TransactionType.payment,
            Transaction.status == TransactionStatus.confirmed,
        ))
        if payment and payment.amount != credit_total:
            payment.amount = credit_total
            repaired += 1
    if repaired:
        db.commit()
    return repaired


def is_demo_seeded(db: Session, shop_id: int) -> bool:
    """Check if demo data is already present in this shop."""
    count = db.scalar(
        select(func.count(Customer.id)).where(Customer.shop_id == shop_id, Customer.is_demo == True)  # noqa: E712
    )
    return bool(count and count >= 5)


def seed_demo_data(db: Session, force: bool = False) -> dict:
    """
    Seed realistic demo data into the shop.
    Returns summary stats of seeded items.
    """
    shop = get_or_create_shop(db)
    if not force and is_demo_seeded(db, shop.id):
        return {"status": "already_seeded", "message": "Demo data already exists for this shop."}

    shop.name = "Gupta General Store"
    shop.preferred_language = "Hindi"
    db.commit()

    if force:
        # Clean up existing demo records so re-seed starts with clean opening stock
        demo_txns = list(db.scalars(select(Transaction).where(Transaction.shop_id == shop.id, Transaction.is_demo == True)))  # noqa: E712
        for t in demo_txns:
            db.delete(t)
        db.commit()
        demo_prods = list(db.scalars(select(Product).where(Product.shop_id == shop.id, Product.is_demo == True)))  # noqa: E712
        for p in demo_prods:
            db.delete(p)
        db.commit()
        demo_custs = list(db.scalars(select(Customer).where(Customer.shop_id == shop.id, Customer.is_demo == True)))  # noqa: E712
        for c in demo_custs:
            db.delete(c)
        db.commit()
        demo_supps = list(db.scalars(select(Supplier).where(Supplier.shop_id == shop.id, Supplier.is_demo == True)))  # noqa: E712
        for s in demo_supps:
            db.delete(s)
        db.commit()

    now = datetime.utcnow()
    two_days_ago = now - timedelta(days=2)
    yesterday = now - timedelta(days=1)

    # ---------------------------------------------------------
    # 1. 14 Customers
    # ---------------------------------------------------------
    customer_defs = [
        ("Ramesh Kumar", "9876543210"),
        ("Suresh Verma", "9811223344"),
        ("Anita Devi", "9822334455"),
        ("Rajesh Sharma", "9833445566"),
        ("Priya Patel", "9844556677"),
        ("Vikram Singh", "9855667788"),
        ("Sunita Gupta", "9866778899"),
        ("Manoj Tiwari", "9877889900"),
        ("Pooja Shah", "9888990011"),
        ("Deepak Joshi", "9899001122"),
        ("Geeta Yadav", "9711223344"),
        ("Amit Sen", "9722334455"),
        ("Babita Das", "9733445566"),
        ("Rahim Khan", "9744556677"),
    ]

    customers: dict[str, Customer] = {}
    for name, phone in customer_defs:
        c = db.scalar(select(Customer).where(Customer.shop_id == shop.id, Customer.name == name))
        if not c:
            c = Customer(shop_id=shop.id, name=name, phone=phone, is_demo=True, created_at=two_days_ago)
            db.add(c)
            db.commit()
            db.refresh(c)
        customers[name] = c

    # ---------------------------------------------------------
    # 2. 4 Suppliers
    # ---------------------------------------------------------
    supplier_defs = [
        ("Gupta Wholesale Traders", "9811001122", "Grains & Staples"),
        ("Kolkata Oil & Spices Depot", "9822002233", "Edible Oils & Spices"),
        ("Sharma & Sons Dairy Dist.", "9833003344", "Dairy & Ghee"),
        ("Assam Tea Distributors", "9844004455", "Tea & Packaged Goods"),
    ]

    suppliers: dict[str, Supplier] = {}
    for name, phone, contact_info in supplier_defs:
        s = db.scalar(select(Supplier).where(Supplier.shop_id == shop.id, Supplier.name == name))
        if not s:
            s = Supplier(shop_id=shop.id, name=name, phone=phone, contact_info=contact_info, is_demo=True, created_at=two_days_ago)
            db.add(s)
            db.commit()
            db.refresh(s)
        suppliers[name] = s

    # ---------------------------------------------------------
    # 3. 18 Products (Opening stock carefully chosen so ending stock
    #    reconciles and 3 products remain <= 5 units for low stock)
    # ---------------------------------------------------------
    product_defs = [
        # name, unit, opening_stock, selling_price, cost_price
        ("Basmati Rice", "kg", 50, 90, 70),
        ("Toor Dal", "kg", 40, 160, 135),
        ("Atta (Wheat Flour)", "kg", 60, 42, 35),
        ("Mustard Oil", "litre", 35, 155, 130),
        ("Sugar", "kg", 50, 45, 38),
        ("Tata Salt", "kg", 45, 28, 22),
        ("Tea Leaves (Chai Patti)", "packet", 30, 140, 110),
        ("Bath Soap", "piece", 50, 35, 25),
        ("Washing Powder", "kg", 25, 95, 75),
        ("Toothpaste", "piece", 10, 65, 48),            # will finish at 3 (LOW STOCK)
        ("Turmeric Powder (Haldi)", "packet", 25, 40, 30),
        ("Red Chilli Powder", "packet", 8, 55, 42),      # will finish at 4 (LOW STOCK)
        ("Marie Gold Biscuits", "packet", 60, 20, 15),
        ("Maggi Noodles", "packet", 75, 14, 11),
        ("Desi Ghee", "litre", 5, 620, 520),             # will finish at 2 (LOW STOCK)
        ("Moong Dal", "kg", 30, 130, 105),
        ("Taaza Milk", "packet", 40, 32, 27),
        ("Garam Masala", "packet", 20, 45, 32),
    ]

    products: dict[str, Product] = {}
    for name, unit, opening, selling, cost in product_defs:
        p = db.scalar(select(Product).where(Product.shop_id == shop.id, Product.name == name))
        if not p:
            p = Product(
                shop_id=shop.id,
                name=name,
                unit=unit,
                stock_quantity=Decimal(str(opening)),
                selling_price=Decimal(str(selling)),
                cost_price=Decimal(str(cost)),
                is_demo=True,
                created_at=two_days_ago,
            )
            db.add(p)
            db.commit()
            db.refresh(p)
        products[name] = p

    # ---------------------------------------------------------
    # 4. 8 Purchases (Restocking inventory with Suppliers & Credit/Cash)
    # ---------------------------------------------------------
    purchase_defs = [
        ("Basmati Rice", 20, 70, 1400, "credit", "Gupta Wholesale Traders", "Wholesale rice bag restock", two_days_ago),
        ("Toor Dal", 15, 135, 2025, "credit", "Gupta Wholesale Traders", "Dal wholesale order", two_days_ago),
        ("Mustard Oil", 15, 130, 1950, "credit", "Kolkata Oil & Spices Depot", "Oil tins refill", yesterday),
        ("Atta (Wheat Flour)", 30, 35, 1050, "bank", "Gupta Wholesale Traders", "Atta bags wholesale", yesterday),
        ("Tea Leaves (Chai Patti)", 15, 110, 1650, "credit", "Assam Tea Distributors", "Chai patti restock", yesterday),
        ("Bath Soap", 25, 25, 625, "cash", "Assam Tea Distributors", "Soap cartons", yesterday),
        ("Washing Powder", 15, 75, 1125, "bank", "Assam Tea Distributors", "Detergent restock", now - timedelta(hours=8)),
        ("Sugar", 25, 38, 950, "credit", "Gupta Wholesale Traders", "Sugar sacks refill", now - timedelta(hours=6)),
    ]

    for prod_name, qty, unit_p, total_amt, p_method, supp_name, desc, dt in purchase_defs:
        p = products[prod_name]
        supp_id = suppliers[supp_name].id if supp_name in suppliers else None
        t = create_transaction(
            db,
            shop,
            TransactionInput(
                type=TransactionType.purchase,
                amount=Decimal(str(total_amt)),
                payment_method=p_method,
                supplier_id=supp_id,
                category="inventory",
                transcript_excerpt=desc,
                is_demo=True,
                items=[{"product_id": p.id, "quantity": Decimal(str(qty)), "unit_price": Decimal(str(unit_p))}],
            ),
        )
        t.created_at = dt
        db.commit()
        confirm_transaction(db, shop, t.id)

    # Supplier Payments (Repayments towards credit purchases)
    supp_payment_defs = [
        (1000, "bank", "Gupta Wholesale Traders", "Gupta ji ko bank transfer kiya partial hisab", yesterday),
        (500, "upi", "Kolkata Oil & Spices Depot", "Kolkata Depot ko UPI se advance / partial payment", now - timedelta(hours=4)),
    ]
    for s_amt, s_method, supp_name, s_desc, s_dt in supp_payment_defs:
        s_obj = suppliers[supp_name]
        s_t = create_transaction(
            db,
            shop,
            TransactionInput(
                type=TransactionType.payment,
                amount=Decimal(str(s_amt)),
                payment_method=s_method,
                supplier_id=s_obj.id,
                category="supplier_payment",
                transcript_excerpt=s_desc,
                is_demo=True,
            ),
        )
        s_t.created_at = s_dt
        db.commit()
        confirm_transaction(db, shop, s_t.id)

    # ---------------------------------------------------------
    # 4. 2 Stock Adjustments (1 Damage/Wastage decrease, 1 Audit increase)
    # ---------------------------------------------------------
    # Damage: 2 kg Rice damaged
    t_adj_dmg = create_transaction(
        db,
        shop,
        TransactionInput(
            type=TransactionType.stock_adjustment,
            amount=Decimal("140"),
            payment_method=None,
            category="damage",
            transcript_excerpt="2 kg Chawal kharab / choohon ne kaat diya.",
            is_demo=True,
            items=[
                {
                    "product_id": products["Basmati Rice"].id,
                    "quantity": Decimal("2"),
                    "unit_price": Decimal("70"),
                    "adjustment_direction": StockAdjustmentDirection.decrease,
                }
            ],
        ),
    )
    t_adj_dmg.created_at = yesterday
    db.commit()
    confirm_transaction(db, shop, t_adj_dmg.id)

    # Audit found: 3 kg Sugar surplus
    t_adj_inc = create_transaction(
        db,
        shop,
        TransactionInput(
            type=TransactionType.stock_adjustment,
            amount=Decimal("114"),
            payment_method=None,
            category="audit",
            transcript_excerpt="Audit mein 3 kg cheeni extra mili.",
            is_demo=True,
            items=[
                {
                    "product_id": products["Sugar"].id,
                    "quantity": Decimal("3"),
                    "unit_price": Decimal("38"),
                    "adjustment_direction": StockAdjustmentDirection.increase,
                }
            ],
        ),
    )
    t_adj_inc.created_at = yesterday
    db.commit()
    confirm_transaction(db, shop, t_adj_inc.id)

    # ---------------------------------------------------------
    # 5. 8 Expenses
    # ---------------------------------------------------------
    expense_defs = [
        (6000, "Shop Monthly Rent", "rent", "bank", two_days_ago),
        (1850, "Electricity Bill Payment", "utilities", "upi", two_days_ago),
        (450, "Transport auto freight charges", "transport", "cash", yesterday),
        (500, "Shop helper daily wages", "wages", "cash", yesterday),
        (180, "Tea & biscuits for shop visitors", "hospitality", "cash", yesterday),
        (350, "Packaging bags & carry bags", "supplies", "upi", now - timedelta(hours=5)),
        (300, "Shop cleaning & pest control", "maintenance", "cash", now - timedelta(hours=4)),
        (120, "Drinking water cans for shop", "supplies", "cash", now - timedelta(hours=2)),
    ]

    for amt, desc, cat, p_method, dt in expense_defs:
        t = create_transaction(
            db,
            shop,
            TransactionInput(
                type=TransactionType.expense,
                amount=Decimal(str(amt)),
                payment_method=p_method,
                category=cat,
                transcript_excerpt=desc,
                is_demo=True,
            ),
        )
        t.created_at = dt
        db.commit()
        confirm_transaction(db, shop, t.id)

    # ---------------------------------------------------------
    # 6. 22 Confirmed Sales (9 Credit, 7 Cash, 6 UPI)
    # ---------------------------------------------------------
    sales_defs = [
        # 9 Credit Sales:
        # 1. Ramesh: ₹750 credit
        ("Ramesh Kumar", 700, "credit", "Ramesh ji ko 5kg chawal, 1kg dal aur 2kg cheeni udhaar diya", two_days_ago, [
            ("Basmati Rice", 5, 90), ("Toor Dal", 1, 160), ("Sugar", 2, 45)
        ]),
        # 2. Suresh: ₹400 credit (will be repaid fully)
        ("Suresh Verma", 365, "credit", "Suresh ji ko 5kg atta aur 1L tel udhaar", two_days_ago, [
            ("Atta (Wheat Flour)", 5, 42), ("Mustard Oil", 1, 155)
        ]),
        # 3. Anita: ₹920 credit
        ("Anita Devi", 900, "credit", "Anita ji ko 1L ghee aur 2 packet chai patti udhaar", two_days_ago, [
            ("Desi Ghee", 1, 620), ("Tea Leaves (Chai Patti)", 2, 140)
        ]),
        # 4. Rajesh: ₹640 credit
        ("Rajesh Sharma", 618, "credit", "Rajesh ji ko 2kg toor dal aur 3kg chawal udhaar", yesterday, [
            ("Toor Dal", 2, 160), ("Basmati Rice", 3, 90), ("Tata Salt", 1, 28)
        ]),
        # 5. Vikram: ₹1200 credit
        ("Vikram Singh", 950, "credit", "Vikram ji ne 1L ghee, 2 haldi aur 2 mirch udhaar li", yesterday, [
            ("Desi Ghee", 1, 620), ("Turmeric Powder (Haldi)", 2, 40), ("Red Chilli Powder", 2, 55), ("Bath Soap", 4, 35)
        ]),
        # 6. Sunita: ₹350 credit (will be repaid fully)
        ("Sunita Gupta", 323, "credit", "Sunita ji ko washing powder aur sabun udhaar", yesterday, [
            ("Washing Powder", 2, 95), ("Bath Soap", 3, 35), ("Tata Salt", 1, 28)
        ]),
        # 7. Manoj: ₹580 credit
        ("Manoj Tiwari", 570, "credit", "Manoj ji ko 4kg chawal aur 5kg atta udhaar", yesterday, [
            ("Basmati Rice", 4, 90), ("Atta (Wheat Flour)", 5, 42)
        ]),
        # 8. Deepak: ₹480 credit
        ("Deepak Joshi", 480, "credit", "Deepak ji ko 2L tel aur 5 packet maggi udhaar", now - timedelta(hours=6), [
            ("Mustard Oil", 2, 155), ("Maggi Noodles", 5, 14), ("Marie Gold Biscuits", 5, 20)
        ]),
        # 9. Rahim: ₹500 credit
        ("Rahim Khan", 478, "credit", "Rahim ji ko 5kg chawal aur 1kg namak udhaar diya", now - timedelta(hours=4), [
            ("Basmati Rice", 5, 90), ("Tata Salt", 1, 28)
        ]),

        # 7 Cash Sales:
        ("Priya Patel", 348, "cash", "Priya ji ne 2kg toor dal cash mein kharidi", two_days_ago, [
            ("Toor Dal", 2, 160), ("Tata Salt", 1, 28)
        ]),
        ("Geeta Yadav", 420, "cash", "Geeta ji ne 10kg atta nagad liya", two_days_ago, [
            ("Atta (Wheat Flour)", 10, 42)
        ]),
        ("Babita Das", 280, "cash", "Babita ji ne 2 packet chai patti nagad li", yesterday, [
            ("Tea Leaves (Chai Patti)", 2, 140)
        ]),
        (None, 370, "cash", "Grahak ne 2L sarson tel aur 3 biscuit packet liye", yesterday, [
            ("Mustard Oil", 2, 155), ("Marie Gold Biscuits", 3, 20)
        ]),
        (None, 163, "cash", "Cash counter sale - 3kg sugar, 2 packet maggi", yesterday, [
            ("Sugar", 3, 45), ("Maggi Noodles", 2, 14)
        ]),
        (None, 365, "cash", "Cash sale - Toothpaste aur sabun", now - timedelta(hours=5), [
            ("Toothpaste", 4, 65), ("Bath Soap", 3, 35)   # Toothpaste stock reduction -> drives down to 3!
        ]),
        ("Geeta Yadav", 150, "cash", "Geeta ji ne 1 packet haldi aur 2 packet mirch nagad kharidi", now - timedelta(hours=3), [
            ("Turmeric Powder (Haldi)", 1, 40), ("Red Chilli Powder", 2, 55)  # Red chilli reduction -> drives down to 4!
        ]),

        # 6 UPI Sales:
        ("Pooja Shah", 620, "upi", "Pooja ji ne 1L Desi Ghee UPI se kharida", two_days_ago, [
            ("Desi Ghee", 1, 620)                         # Desi Ghee reduction -> drives down to 2!
        ]),
        ("Priya Patel", 450, "upi", "Priya ji ne 5kg chawal UPI se kharide", yesterday, [
            ("Basmati Rice", 5, 90)
        ]),
        (None, 470, "upi", "UPI customer payment - Dal aur Atta", yesterday, [
            ("Moong Dal", 2, 130), ("Atta (Wheat Flour)", 5, 42)
        ]),
        ("Amit Sen", 320, "upi", "Amit ji ne 10 packet Taaza Milk UPI se liya", now - timedelta(hours=6), [
            ("Taaza Milk", 10, 32)
        ]),
        (None, 250, "upi", "UPI counter sale - Toor Dal aur Garam Masala", now - timedelta(hours=3), [
            ("Toor Dal", 1, 160), ("Garam Masala", 2, 45)
        ]),
        (None, 195, "upi", "UPI payment - Toothpaste aur biscuit", now - timedelta(hours=1), [
            ("Toothpaste", 3, 65)                         # Toothpaste stock reduction -> finishes at 3!
        ]),
    ]

    for cust_name, amt, method, desc, dt, items_list in sales_defs:
        c_id = customers[cust_name].id if cust_name and cust_name in customers else None
        t_items = []
        for p_name, qty, u_price in items_list:
            if p_name in products:
                t_items.append({
                    "product_id": products[p_name].id,
                    "quantity": Decimal(str(qty)),
                    "unit_price": Decimal(str(u_price)),
                })
        t = create_transaction(
            db,
            shop,
            TransactionInput(
                type=TransactionType.sale,
                amount=Decimal(str(amt)),
                payment_method=method,
                customer_id=c_id,
                language="Hindi",
                transcript_excerpt=desc,
                is_demo=True,
                items=t_items,
            ),
        )
        t.created_at = dt
        db.commit()
        confirm_transaction(db, shop, t.id)

    # ---------------------------------------------------------
    # 7. 6 Repayments (Payments received against credit)
    # ---------------------------------------------------------
    repayment_defs = [
        # Customer, Amount, Method, Note, Date
        ("Ramesh Kumar", 400, "cash", "Ramesh ji ne purane udhaar ke 400 rupaye nagad diye", yesterday),
        ("Suresh Verma", 365, "upi", "Suresh ji ne poora udhaar 365 rupaye UPI se chukaya", yesterday),
        ("Anita Devi", 500, "upi", "Anita ji ne 500 rupaye udhaar jama kiye via UPI", now - timedelta(hours=7)),
        ("Rajesh Sharma", 300, "cash", "Rajesh ji ne 300 rupaye aakar jama karwaye", now - timedelta(hours=5)),
        ("Sunita Gupta", 323, "cash", "Sunita ji ne 323 rupaye nagad chuka diye", now - timedelta(hours=3)),
        ("Deepak Joshi", 200, "upi", "Deepak ji ne 200 rupaye UPI se transfer kiye", now - timedelta(hours=2)),
    ]

    for cust_name, amt, method, desc, dt in repayment_defs:
        c = customers[cust_name]
        t = create_transaction(
            db,
            shop,
            TransactionInput(
                type=TransactionType.payment,
                amount=Decimal(str(amt)),
                payment_method=method,
                customer_id=c.id,
                language="Hindi",
                transcript_excerpt=desc,
                is_demo=True,
            ),
        )
        t.created_at = dt
        db.commit()
        confirm_transaction(db, shop, t.id)

    # ---------------------------------------------------------
    # 8. 4 Pending Transactions (Awaiting shopkeeper review)
    # ---------------------------------------------------------
    pending_defs = [
        # type, amount, method, cust_name, supp_name, items, desc, clarification
        (
            TransactionType.sale,
            300,
            "credit",
            "Ramesh Kumar",
            None,
            [("Basmati Rice", 2, 90), ("Sugar", 2, 45)],
            "Ramesh ji ko 2kg chawal aur 2kg cheeni udhaar diya",
            False,
        ),
        (
            TransactionType.sale,
            60,
            "cash",
            "Sunita Gupta",
            None,
            [("Marie Gold Biscuits", 3, 20)],
            "Sunita ji ko teen packet Marie Gold biscuit diye cash mein.",
            False,
        ),
        (
            TransactionType.purchase,
            1100,
            "bank",
            None,
            "Assam Tea Distributors",
            [("Tea Leaves (Chai Patti)", 10, 110)],
            "Assam Tea Distributors se 10 packet chai patti bank se kharidi.",
            False,
        ),
        (
            TransactionType.stock_adjustment,
            32,
            None,
            None,
            None,
            [("Taaza Milk", 1, 32)],
            "1 packet Taaza Milk phat gaya / kharab hua.",
            False,
        ),
    ]

    for p_type, amt, method, cust_name, supp_name, items_list, desc, clarif in pending_defs:
        c_id = customers[cust_name].id if cust_name and cust_name in customers else None
        s_id = suppliers[supp_name].id if supp_name and supp_name in suppliers else None
        t_items = []
        for p_name, qty, u_price in items_list:
            if p_name in products:
                t_items.append({
                    "product_id": products[p_name].id,
                    "quantity": Decimal(str(qty)),
                    "unit_price": Decimal(str(u_price)),
                    "adjustment_direction": StockAdjustmentDirection.decrease if p_type == TransactionType.stock_adjustment else None,
                })
        create_transaction(
            db,
            shop,
            TransactionInput(
                type=p_type,
                amount=Decimal(str(amt)) if amt is not None else None,
                payment_method=method,
                customer_id=c_id,
                supplier_id=s_id,
                language="Hindi",
                transcript_excerpt=desc,
                clarification_needed=clarif,
                is_demo=True,
                items=t_items,
            ),
        )

    db.commit()
    return {
        "status": "success",
        "customers_count": len(customer_defs),
        "suppliers_count": len(supplier_defs),
        "products_count": len(product_defs),
        "sales_count": len(sales_defs),
        "purchases_count": len(purchase_defs),
        "expenses_count": len(expense_defs),
        "repayments_count": len(repayment_defs),
        "pending_count": len(pending_defs),
    }
