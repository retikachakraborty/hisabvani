from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import SessionStatus, StockAdjustmentDirection, TransactionStatus, TransactionType


class ORMModel(BaseModel):
    # The browser contract declares all monetary/quantity fields as numbers.
    # Pydantic v2 otherwise serializes Decimal as strings, which made an
    # otherwise valid voice proposal disagree with the API contract.
    model_config = ConfigDict(from_attributes=True, json_encoders={Decimal: float})


class ShopOut(ORMModel):
    id: int
    name: str
    preferred_language: str
    low_stock_threshold: int = 5
    spoken_confirmations: bool = True


class ShopUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    preferred_language: str | None = Field(default=None, max_length=32)
    low_stock_threshold: int | None = Field(default=None, ge=1)
    spoken_confirmations: bool | None = None


class CustomerInput(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=32)


class CustomerOut(CustomerInput, ORMModel):
    id: int
    created_at: datetime
    outstanding_balance: Decimal = Decimal("0")
    is_demo: bool = False


class SupplierInput(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=32)
    contact_info: str | None = Field(default=None, max_length=160)


class SupplierOut(SupplierInput, ORMModel):
    id: int
    created_at: datetime
    payable_balance: Decimal = Decimal("0")
    is_demo: bool = False


class ProductInput(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    unit: str = Field(default="piece", max_length=32)
    stock_quantity: Decimal = Field(default=Decimal("0"), ge=0)
    selling_price: Decimal = Field(default=Decimal("0"), ge=0)
    cost_price: Decimal | None = Field(default=None, ge=0)


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    unit: str | None = Field(default=None, max_length=32)
    stock_quantity: Decimal | None = Field(default=None, ge=0)
    selling_price: Decimal | None = Field(default=None, ge=0)
    cost_price: Decimal | None = Field(default=None, ge=0)


class ProductOut(ProductInput, ORMModel):
    id: int
    created_at: datetime
    is_demo: bool = False


class TransactionItemInput(BaseModel):
    product_id: int | None = None
    quantity: Decimal | None = Field(default=None, gt=0)
    unit_price: Decimal | None = Field(default=None, ge=0)
    adjustment_direction: StockAdjustmentDirection | None = None


class TransactionInput(BaseModel):
    type: TransactionType
    amount: Decimal | None = Field(default=None, ge=0)
    payment_method: str | None = Field(default=None, max_length=32)
    category: str | None = Field(default=None, max_length=80)
    customer_id: int | None = None
    supplier_id: int | None = None
    session_id: int | None = None
    language: str | None = Field(default=None, max_length=32)
    transcript_excerpt: str | None = Field(default=None, max_length=1000)
    clarification_needed: bool = False
    conversation_state: str | None = Field(default=None, max_length=80)
    is_demo: bool = False
    items: list[TransactionItemInput] = []

    @field_validator("payment_method")
    @classmethod
    def payment_method_is_known(cls, value: str | None) -> str | None:
        if value and value not in {"cash", "upi", "credit", "bank", "other"}:
            raise ValueError("Payment method must be cash, upi, credit, bank, or other")
        return value


class TransactionUpdate(BaseModel):
    amount: Decimal | None = Field(default=None, ge=0)
    payment_method: str | None = Field(default=None, max_length=32)
    category: str | None = Field(default=None, max_length=80)
    customer_id: int | None = None
    supplier_id: int | None = None
    clarification_needed: bool | None = None
    conversation_state: str | None = Field(default=None, max_length=80)
    items: list[TransactionItemInput] | None = None


class TransactionItemOut(ORMModel):
    id: int
    product_id: int | None
    product_name: str | None = None
    quantity: Decimal | None
    unit_price: Decimal | None
    adjustment_direction: StockAdjustmentDirection | None


class TransactionOut(ORMModel):
    id: int
    type: TransactionType
    amount: Decimal | None
    payment_method: str | None
    category: str | None
    status: TransactionStatus
    customer_id: int | None
    supplier_id: int | None = None
    language: str | None
    transcript_excerpt: str | None
    clarification_needed: bool
    conversation_state: str | None = None
    is_demo: bool = False
    created_at: datetime
    updated_at: datetime
    items: list[TransactionItemOut]
    customer_name: str | None = None
    supplier_name: str | None = None


class SessionOut(ORMModel):
    id: int
    shop_id: int
    started_at: datetime
    ended_at: datetime | None
    status: SessionStatus


class ExtractedProposal(BaseModel):
    type: TransactionType | None = None
    amount: Decimal | None = Field(default=None, ge=0)
    payment_method: str | None = None
    customer_name: str | None = None
    supplier_name: str | None = None
    category: str | None = None
    product_name: str | None = None
    quantity: Decimal | None = Field(default=None, gt=0)
    unit: str | None = None
    unit_cost: Decimal | None = Field(default=None, ge=0)
    selling_price: Decimal | None = Field(default=None, ge=0)
    language: str | None = None
    is_transaction: bool = False
    clarification_needed: bool = True
    clarification_question: str | None = None


class ConversationalTurnRequest(BaseModel):
    text: str | None = None
    pending_transaction_id: int | None = None
    language: str | None = None
    session_id: int | None = None


class ConversationalTurnResponse(BaseModel):
    transcript: str
    language: str
    intent: str
    prompt_message: str
    status: str
    conversation_state: str | None = None
    retry_operation: str | None = None
    transaction: TransactionOut | None = None
    proposal: ExtractedProposal | None = None
    ai_configured: bool = False


class DashboardOut(BaseModel):
    shop: ShopOut
    session: SessionOut | None
    today_sales: Decimal
    today_purchases: Decimal = Decimal("0")
    today_expenses: Decimal
    today_gross_profit: Decimal = Decimal("0")
    today_net_profit: Decimal = Decimal("0")
    outstanding_credit: Decimal
    supplier_payable: Decimal = Decimal("0")
    cash_received: Decimal = Decimal("0")
    upi_received: Decimal = Decimal("0")
    cost_data_incomplete: bool = False
    confirmed_count: int
    pending_count: int
    recent_transactions: list[TransactionOut]
    pending_transactions: list[TransactionOut] = []
    ai_configured: bool


class TimeSeriesPoint(BaseModel):
    date: str
    sales: Decimal
    purchases: Decimal
    expenses: Decimal
    gross_profit: Decimal
    net_profit: Decimal


class AnalyticsReportOut(BaseModel):
    date_range: str
    start_date: str
    end_date: str
    total_sales: Decimal
    total_purchases: Decimal
    total_expenses: Decimal
    cost_of_goods_sold: Decimal
    gross_profit: Decimal
    net_profit: Decimal
    cash_received: Decimal
    cash_sales: Decimal | None = None
    upi_received: Decimal
    upi_sales: Decimal | None = None
    bank_received: Decimal
    credit_sales: Decimal
    unclassified_sales: Decimal
    repayments: Decimal
    supplier_payments: Decimal
    customer_credit_balance: Decimal
    supplier_payable_balance: Decimal
    cost_data_incomplete: bool
    time_series: list[TimeSeriesPoint]
    inventory_valuation: Decimal
    low_stock_count: int
    low_stock_products: list[dict]
    outstanding_customers: list[dict]
    payable_suppliers: list[dict]
    supplier_payables: list[dict] = []
    confirmed_transaction_count: int
    pending_transaction_count: int
    top_selling_products: list[dict] = []
