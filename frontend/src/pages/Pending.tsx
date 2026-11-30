import { useCallback, useState } from 'react'
import { Check, Plus, X } from 'lucide-react'
import { api } from '../services/api'
import type { TransactionItem, TransactionType } from '../types/api'
import { Card, ErrorBox, Loading, button, input, money } from '../components/ui'
import { useResource } from '../hooks/useResource'

export function Pending() {
  const [error, setError] = useState('')
  const [showForm, setShowForm] = useState(false)
  const [form, setForm] = useState({
    type: 'sale' as TransactionType,
    amount: '',
    payment_method: 'cash',
    customer_id: '',
    supplier_id: '',
    category: '',
    product_id: '',
    quantity: '',
    adjustment_direction: 'increase' as 'increase' | 'decrease',
  })

  const itemsResource = useResource(useCallback(() => api.pendingTransactions(), []))
  const customersResource = useResource(useCallback(() => api.customers(), []))
  const productsResource = useResource(useCallback(() => api.products(), []))
  const suppliersResource = useResource(useCallback(() => api.suppliers(), []))
  const items = itemsResource.data
  const customers = customersResource.data ?? []
  const products = productsResource.data ?? []
  const suppliers = suppliersResource.data ?? []
  const load = useCallback(() => {
    void itemsResource.reload()
    void customersResource.reload()
    void productsResource.reload()
    void suppliersResource.reload()
  }, [itemsResource.reload, customersResource.reload, productsResource.reload, suppliersResource.reload])

  async function act(id: number, action: 'confirm' | 'reject') {
    setError('')
    try {
      await api[action](id)
      load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function add(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    try {
      const txnItems: TransactionItem[] = []
      if (form.product_id && form.quantity) {
        txnItems.push({
          product_id: Number(form.product_id),
          quantity: Number(form.quantity),
          unit_price: form.type === 'stock_adjustment' ? 0 : null,
          adjustment_direction: form.type === 'stock_adjustment' ? form.adjustment_direction : null,
        })
      }

      await api.createTransaction({
        type: form.type,
        amount: form.amount ? Number(form.amount) : undefined,
        payment_method: form.type === 'stock_adjustment' ? undefined : form.payment_method,
        customer_id: form.type === 'sale' || (form.type === 'payment' && form.customer_id)
          ? (form.customer_id ? Number(form.customer_id) : null)
          : null,
        supplier_id: form.type === 'purchase' || (form.type === 'payment' && form.supplier_id)
          ? (form.supplier_id ? Number(form.supplier_id) : null)
          : null,
        category: form.category || undefined,
        clarification_needed: false,
        items: txnItems.length ? txnItems : undefined,
      })

      setShowForm(false)
      setForm({
        type: 'sale',
        amount: '',
        payment_method: 'cash',
        customer_id: '',
        supplier_id: '',
        category: '',
        product_id: '',
        quantity: '',
        adjustment_direction: 'increase',
      })
      load()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const productName = (id: number | null) => {
    if (!id) return ''
    return products.find(p => p.id === id)?.name || `Product #${id}`
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm text-emerald-700">Review before it counts</p>
          <h1 className="text-2xl font-bold">Pending entries</h1>
        </div>
        <button onClick={() => setShowForm(!showForm)} className={button}>
          <Plus className="mr-1 inline" size={16} />Manual entry
        </button>
      </div>

      {error && <ErrorBox message={error} retry={load} />}
      {itemsResource.error && <ErrorBox message={`Pending entries: ${itemsResource.error}`} retry={() => { void itemsResource.reload() }} />}
      {customersResource.error && <ErrorBox message={`Customers: ${customersResource.error}`} retry={() => { void customersResource.reload() }} />}
      {productsResource.error && <ErrorBox message={`Products: ${productsResource.error}`} retry={() => { void productsResource.reload() }} />}
      {suppliersResource.error && <ErrorBox message={`Suppliers: ${suppliersResource.error}`} retry={() => { void suppliersResource.reload() }} />}

      {showForm && (
        <Card>
          <form onSubmit={add} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-600">Type</label>
              <select
                value={form.type}
                onChange={e => setForm({ ...form, type: e.target.value as TransactionType })}
                className={input}
              >
                {(['sale', 'expense', 'purchase', 'payment', 'stock_adjustment'] as TransactionType[]).map(x => (
                  <option key={x} value={x}>{x.replace('_', ' ')}</option>
                ))}
              </select>
            </div>

            {form.type === 'stock_adjustment' ? (
              <>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Direction</label>
                  <select
                    value={form.adjustment_direction}
                    onChange={e => setForm({ ...form, adjustment_direction: e.target.value as 'increase' | 'decrease' })}
                    className={input}
                  >
                    <option value="increase">Increase (+ Stock In)</option>
                    <option value="decrease">Decrease (- Damage / Wastage)</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Product</label>
                  <select
                    required
                    value={form.product_id}
                    onChange={e => setForm({ ...form, product_id: e.target.value })}
                    className={input}
                  >
                    <option value="">Select product</option>
                    {productsResource.loading && <option value="" disabled>Loading products…</option>}
                    {productsResource.data?.length === 0 && <option value="" disabled>No products available</option>}
                    {products.map(p => (
                      <option key={p.id} value={p.id}>{p.name} ({p.stock_quantity} {p.unit})</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Quantity</label>
                  <input
                    required
                    value={form.quantity}
                    onChange={e => setForm({ ...form, quantity: e.target.value })}
                    className={input}
                    placeholder="Quantity"
                    type="number"
                    step="any"
                    min="0.001"
                  />
                </div>
              </>
            ) : (
              <>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Amount (₹)</label>
                  <input
                    required
                    value={form.amount}
                    onChange={e => setForm({ ...form, amount: e.target.value })}
                    className={input}
                    placeholder="Amount (₹)"
                    type="number"
                    min="0"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Payment method</label>
                  <select
                    value={form.payment_method}
                    onChange={e => setForm({ ...form, payment_method: e.target.value })}
                    className={input}
                  >
                    <option value="cash">Cash</option>
                    <option value="upi">UPI</option>
                    <option value="credit">Credit / udhaar</option>
                    <option value="bank">Bank</option>
                  </select>
                </div>

                {form.type === 'purchase' ? (
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-600">Supplier</label>
                    <select
                      value={form.supplier_id}
                      onChange={e => setForm({ ...form, supplier_id: e.target.value })}
                      className={input}
                    >
                      <option value="">No supplier selected</option>
                      {suppliersResource.loading && <option value="" disabled>Loading suppliers…</option>}
                      {suppliers.map(s => (
                        <option value={s.id} key={s.id}>{s.name}</option>
                      ))}
                    </select>
                  </div>
                ) : form.type === 'payment' ? (
                  <>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-600">Customer (Repayment)</label>
                      <select
                        value={form.customer_id}
                        onChange={e => setForm({ ...form, customer_id: e.target.value, supplier_id: '' })}
                        className={input}
                      >
                        <option value="">No customer</option>
                        {customersResource.loading && <option value="" disabled>Loading customers…</option>}
                        {customers.map(c => (
                          <option value={c.id} key={c.id}>{c.name}</option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-semibold text-slate-600">OR Supplier (Paid)</label>
                      <select
                        value={form.supplier_id}
                        onChange={e => setForm({ ...form, supplier_id: e.target.value, customer_id: '' })}
                        className={input}
                      >
                        <option value="">No supplier</option>
                        {suppliersResource.loading && <option value="" disabled>Loading suppliers…</option>}
                        {suppliers.map(s => (
                          <option value={s.id} key={s.id}>{s.name}</option>
                        ))}
                      </select>
                    </div>
                  </>
                ) : (
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-slate-600">Customer</label>
                    <select
                      value={form.customer_id}
                      onChange={e => setForm({ ...form, customer_id: e.target.value })}
                      className={input}
                    >
                      <option value="">No customer</option>
                      {customersResource.loading && <option value="" disabled>Loading customers…</option>}
                      {customers.map(c => (
                        <option value={c.id} key={c.id}>{c.name}</option>
                      ))}
                    </select>
                  </div>
                )}
              </>
            )}

            <div className="sm:col-span-2 lg:col-span-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowForm(false)}
                className="rounded-xl border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-600 hover:bg-slate-50 transition"
              >
                Cancel
              </button>
              <button type="submit" className={button}>
                Add for review
              </button>
            </div>
          </form>
        </Card>
      )}

      {itemsResource.loading ? (
        <Card><Loading /></Card>
      ) : !items ? (
        <ErrorBox message={itemsResource.error || 'Pending entries could not be loaded.'} retry={() => { void itemsResource.reload() }} />
      ) : !items.length ? (
        <Card><p className="py-8 text-center text-slate-500">Nothing needs review right now. All transactions are up to date.</p></Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {items.map(t => (
            <Card key={t.id}>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <span className="rounded-full bg-amber-100 px-2 py-1 text-xs font-bold capitalize text-amber-800">
                    {t.type.replace('_', ' ')}
                  </span>
                  {t.is_demo && (
                    <span className="ml-2 rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-500">
                      Demo
                    </span>
                  )}
                  <h2 className="mt-3 text-xl font-bold">
                    {t.amount != null ? money(t.amount) : 'Stock adjustment'}
                  </h2>
                </div>
                {t.clarification_needed && (
                  <span className="text-xs font-semibold text-red-600 bg-red-50 px-2 py-1 rounded">Needs clarification</span>
                )}
              </div>

              <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
                {t.type === 'purchase' || t.supplier_name ? (
                  <div>
                    <dt className="text-slate-500">Supplier</dt>
                    <dd className="font-medium text-slate-800">{t.supplier_name || 'Not selected'}</dd>
                  </div>
                ) : (
                  <div>
                    <dt className="text-slate-500">Customer</dt>
                    <dd className="font-medium text-slate-800">{t.customer_name || 'Not selected'}</dd>
                  </div>
                )}
                <div>
                  <dt className="text-slate-500">Payment</dt>
                  <dd className="capitalize font-medium text-slate-800">{t.payment_method || 'Not set'}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Language</dt>
                  <dd>{t.language || '—'}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Category</dt>
                  <dd>{t.category || '—'}</dd>
                </div>
              </dl>

              {t.items && t.items.length > 0 && (
                <div className="mt-4 rounded-lg bg-emerald-50 p-3 text-xs text-slate-700">
                  <span className="font-semibold text-emerald-900">Items: </span>
                  {t.items.map((it, idx) => (
                    <span key={idx} className="mr-3">
                      {it.product_name || productName(it.product_id)}: {it.quantity}
                      {it.adjustment_direction && (
                        <span className={`ml-1 font-semibold ${it.adjustment_direction === 'decrease' ? 'text-red-700' : 'text-emerald-700'}`}>
                          ({it.adjustment_direction === 'decrease' ? 'Damage/Wastage' : 'Stock In'})
                        </span>
                      )}
                    </span>
                  ))}
                </div>
              )}

              {t.transcript_excerpt && (
                <blockquote className="mt-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-600 italic border-l-2 border-slate-300">
                  “{t.transcript_excerpt}”
                </blockquote>
              )}

              <div className="mt-4 flex gap-2">
                <button onClick={() => act(t.id, 'confirm')} className={button}>
                  <Check className="mr-1 inline" size={15} />Confirm
                </button>
                <button
                  onClick={() => act(t.id, 'reject')}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-600 hover:bg-slate-50 transition"
                >
                  <X className="mr-1 inline" size={15} />Reject
                </button>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
