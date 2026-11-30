import type {
  AnalyticsReport,
  ConversationalTurnResponse,
  Customer,
  Dashboard,
  Product,
  Report,
  Session,
  Shop,
  Supplier,
  Transaction,
  TransactionItem,
  TransactionStatus,
  TransactionType,
} from '../types/api'

const base = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

export function formatErrorDetail(detail: unknown): string {
  if (!detail) return 'Something went wrong';
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map(item => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object') {
          const loc = Array.isArray((item as { loc?: unknown[] }).loc)
            ? (item as { loc: unknown[] }).loc.join(' -> ')
            : '';
          const msg = (item as { msg?: string }).msg || JSON.stringify(item);
          return loc ? `[${loc}]: ${msg}` : msg;
        }
        return String(item);
      })
      .join('; ');
  }
  if (typeof detail === 'object') {
    return (detail as { message?: string }).message || JSON.stringify(detail);
  }
  return String(detail);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${base}${path}`, { headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) }, ...init })
  if (!response.ok) {
    const data = await response.json().catch(() => ({ detail: 'Something went wrong' }))
    throw new Error(formatErrorDetail(data.detail))
  }
  return response.status === 204 ? (undefined as T) : response.json()
}

export const api = {
  dashboard: () => request<Dashboard>('/api/dashboard'),
  khataSummary: () => request<Pick<Dashboard, 'today_sales' | 'today_gross_profit' | 'today_net_profit' | 'outstanding_credit' | 'supplier_payable'>>('/api/khata/summary'),
  shop: () => request<Shop>('/api/shop'),
  updateShop: (data: Partial<Shop>) => request<Shop>('/api/shop', { method: 'PATCH', body: JSON.stringify(data) }),
  currentSession: () => request<Session | null>('/api/sessions/current'),
  startSession: () => request<Session>('/api/sessions/start', { method: 'POST' }),
  pause: (id: number) => request<Session>(`/api/sessions/${id}/pause`, { method: 'POST' }),
  resume: (id: number) => request<Session>(`/api/sessions/${id}/resume`, { method: 'POST' }),
  end: (id: number) => request<Session>(`/api/sessions/${id}/end`, { method: 'POST' }),
  customers: (q = '') => request<Customer[]>(`/api/customers${q ? `?q=${encodeURIComponent(q)}` : ''}`, { cache: 'no-store' }),
  addCustomer: (data: { name: string; phone?: string }) => request<Customer>('/api/customers', { method: 'POST', body: JSON.stringify(data) }),
  updateCustomer: (id: number, data: { name: string; phone?: string }) => request<Customer>(`/api/customers/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  ledger: (id: number) => request<{ customer: Customer; total_purchases: number; credit_given: number; payments_received: number; remaining_balance: number; transactions: Transaction[] }>(`/api/customers/${id}/ledger`),
  
  // Suppliers
  suppliers: (q = '') => request<Supplier[]>(`/api/suppliers${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  addSupplier: (data: { name: string; phone?: string; contact_info?: string }) => request<Supplier>('/api/suppliers', { method: 'POST', body: JSON.stringify(data) }),
  updateSupplier: (id: number, data: { name: string; phone?: string; contact_info?: string }) => request<Supplier>(`/api/suppliers/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  supplierLedger: (id: number) => request<{ supplier: Supplier; total_purchased: number; credit_purchased: number; payments_made: number; remaining_payable: number; transactions: Transaction[] }>(`/api/suppliers/${id}/ledger`),

  products: (lowStockOnly = false) => request<Product[]>(`/api/products${lowStockOnly ? '?low_stock_only=true' : ''}`),
  addProduct: (data: Omit<Product, 'id' | 'created_at'>) => request<Product>('/api/products', { method: 'POST', body: JSON.stringify(data) }),
  updateProduct: (id: number, data: Partial<Omit<Product, 'id' | 'created_at'>>) => request<Product>(`/api/products/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteProduct: (id: number) => request<void>(`/api/products/${id}`, { method: 'DELETE' }),
  productStockHistory: (id: number) => request<Transaction[]>(`/api/products/${id}/stock-history`),

  transactions: (status?: TransactionStatus) => request<Transaction[]>(`/api/transactions${status ? `?status=${status}` : ''}`),
  pendingTransactions: () => request<Transaction[]>('/api/transactions/pending'),
  createTransaction: (data: { type: TransactionType; amount?: number; payment_method?: string; category?: string; customer_id?: number | null; supplier_id?: number | null; language?: string; transcript_excerpt?: string; clarification_needed?: boolean; items?: TransactionItem[] }) => request<Transaction>('/api/transactions', { method: 'POST', body: JSON.stringify(data) }),
  updateTransaction: (id: number, data: Record<string, unknown>) => request<Transaction>(`/api/transactions/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  confirm: (id: number) => request<Transaction>(`/api/transactions/${id}/confirm`, { method: 'POST' }),
  reject: (id: number) => request<Transaction>(`/api/transactions/${id}/reject`, { method: 'POST' }),
  
  report: (day?: string) => request<Report>(`/api/reports/daily${day ? `?day=${day}` : ''}`),
  analyticsReport: (params?: { range?: string; start_date?: string; end_date?: string }) => {
    const sp = new URLSearchParams()
    if (params?.range) sp.append('range', params.range)
    if (params?.start_date) sp.append('start_date', params.start_date)
    if (params?.end_date) sp.append('end_date', params.end_date)
    const qs = sp.toString()
    return request<AnalyticsReport>(`/api/reports/analytics${qs ? `?${qs}` : ''}`)
  },
  voice: async (blob: Blob) => {
    const data = new FormData(); data.append('audio', blob, 'hisabvani-segment.webm')
    const response = await fetch(`${base}/api/voice/process`, { method: 'POST', body: data })
    if (!response.ok) { const error = await response.json().catch(() => ({ detail: 'Voice processing failed' })); throw new Error(formatErrorDetail(error.detail)) }
    return response.json()
  },
  exportUrl: (format: 'excel' | 'pdf', range?: string, start_date?: string, end_date?: string) => {
    const sp = new URLSearchParams()
    if (range) sp.append('range', range)
    if (start_date) sp.append('start_date', start_date)
    if (end_date) sp.append('end_date', end_date)
    const qs = sp.toString()
    return `${base}/api/reports/export/${format}${qs ? `?${qs}` : ''}`
  },
  conversationalVoiceTurn: async (options: {
    audio?: Blob;
    text?: string;
    pending_transaction_id?: number;
    language?: string;
    session_id?: number;
  }): Promise<ConversationalTurnResponse> => {
    if (options.audio) {
      const data = new FormData();
      data.append('audio', options.audio, 'hisabvani-turn.webm');
      if (options.text) data.append('text', options.text);
      if (options.pending_transaction_id) data.append('pending_transaction_id', String(options.pending_transaction_id));
      if (options.language) data.append('language', options.language);
      if (options.session_id) data.append('session_id', String(options.session_id));
      const res = await fetch(`${base}/api/voice/conversational-turn`, { method: 'POST', body: data });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Voice processing failed' }));
        throw new Error(formatErrorDetail(err.detail));
      }
      return res.json();
    } else {
      return request<ConversationalTurnResponse>('/api/voice/conversational-turn-json', {
        method: 'POST',
        body: JSON.stringify(options),
      });
    }
  },
  reseedDemo: () => request<{ status: string }>('/api/demo/reseed', { method: 'POST' }),
}
