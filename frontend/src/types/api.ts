export type TransactionType = 'sale' | 'expense' | 'purchase' | 'payment' | 'stock_adjustment'
export type TransactionStatus = 'pending' | 'confirmed' | 'rejected'

export interface Shop {
  id: number
  name: string
  preferred_language: string
  low_stock_threshold?: number
  spoken_confirmations?: boolean
}

export interface Session {
  id: number
  shop_id: number
  started_at: string
  ended_at: string | null
  status: 'active' | 'paused' | 'ended'
}

export interface TransactionItem {
  id?: number
  product_id: number | null
  product_name?: string | null
  quantity: number | null
  unit_price: number | null
  adjustment_direction?: 'increase' | 'decrease' | null
}

export interface Transaction {
  id: number
  type: TransactionType
  amount: number | null
  payment_method: string | null
  category: string | null
  status: TransactionStatus
  customer_id: number | null
  customer_name: string | null
  supplier_id: number | null
  supplier_name?: string | null
  language: string | null
  transcript_excerpt: string | null
  clarification_needed: boolean
  conversation_state?: string | null
  is_demo?: boolean
  created_at: string
  updated_at: string
  items: TransactionItem[]
}

export interface Customer {
  id: number
  name: string
  phone: string | null
  created_at: string
  outstanding_balance: number
  is_demo?: boolean
}

export interface Supplier {
  id: number
  name: string
  phone: string | null
  contact_info: string | null
  created_at: string
  payable_balance: number
  is_demo?: boolean
}

export interface Product {
  id: number
  name: string
  unit: string
  stock_quantity: number
  selling_price: number
  cost_price: number | null
  created_at: string
  is_demo?: boolean
}

export interface Dashboard {
  shop: Shop
  session: Session | null
  today_sales: number
  today_purchases: number
  today_expenses: number
  today_gross_profit: number
  today_net_profit: number
  outstanding_credit: number
  supplier_payable: number
  cash_received: number
  upi_received: number
  confirmed_count: number
  pending_count: number
  recent_transactions: Transaction[]
  pending_transactions?: Transaction[]
  ai_configured: boolean
}

export interface Report {
  date: string
  total_sales: number
  total_purchases?: number
  total_expenses: number
  gross_profit?: number
  net_profit?: number
  cost_of_goods_sold?: number
  cash_received?: number
  cash_sales?: number
  upi_received?: number
  upi_sales?: number
  credit_sales: number
  unclassified_sales?: number
  repayments: number
  confirmed_transaction_count: number
  pending_transaction_count: number
  outstanding_customers: { customer_id: number; name: string; outstanding_balance: number }[]
  supplier_payables?: { supplier_id: number; name: string; payable_balance: number }[]
}

export interface TimeSeriesPoint {
  date: string
  sales: number
  purchases: number
  expenses: number
  gross_profit: number
  net_profit: number
}

export interface AnalyticsReport {
  start_date: string
  end_date: string
  date_range?: string
  range_label?: string
  total_sales: number
  total_purchases: number
  total_expenses: number
  cost_of_goods_sold?: number
  gross_profit: number
  net_profit: number
  cash_sales?: number
  cash_received?: number
  upi_sales?: number
  upi_received?: number
  bank_received?: number
  credit_sales: number
  unclassified_sales?: number
  repayments?: number
  customer_credit_balance?: number
  supplier_payable_balance?: number
  cost_data_incomplete?: boolean
  inventory_valuation: number
  confirmed_transaction_count?: number
  pending_transaction_count?: number
  low_stock_count?: number
  time_series: TimeSeriesPoint[]
  top_selling_products?: { name: string; quantity: number; revenue: number }[]
  low_stock_products?: { id: number; name: string; stock_quantity: number; unit: string; cost_price?: number; selling_price?: number }[]
  outstanding_customers?: { customer_id: number; name: string; phone?: string; outstanding_balance: number }[]
  supplier_payables?: { supplier_id: number; name: string; payable_balance: number }[]
  payable_suppliers?: { supplier_id: number; name: string; phone?: string; payable_balance: number }[]
}

export interface ConversationalTurnResponse {
  transcript: string
  language: string
  intent: 'initial_proposal' | 'confirm' | 'reject' | 'correct' | 'repeat' | 'clarify' | 'unknown' | 'rate_limited'
  prompt_message: string
  status: 'awaiting_confirmation' | 'confirmed' | 'rejected' | 'needs_clarification' | 'cancelled' | 'retryable_error'
  transaction: Transaction | null
  retry_operation?: 'transcription' | 'extraction'
  proposal?: {
    type?: TransactionType | null
    amount?: number | null
    payment_method?: string | null
    customer_name?: string | null
    supplier_name?: string | null
    category?: string | null
    product_name?: string | null
    quantity?: number | null
    purchase_cost?: number | null
    selling_price?: number | null
    language?: string | null
    is_transaction?: boolean
    clarification_needed?: boolean
    clarification_question?: string | null
  } | null
  ai_configured: boolean
}

