import React, { useCallback, useEffect, useState } from 'react'
import { BookOpen, Phone, Plus, Search, Truck, Users } from 'lucide-react'
import { api } from '../services/api'
import type { Customer, Supplier } from '../types/api'
import { Card, ErrorBox, Loading, button, input, money } from '../components/ui'

export function Khata() {
  const [activeTab, setActiveTab] = useState<'customers' | 'suppliers'>('customers')

  // Customer State
  const [customers, setCustomers] = useState<Customer[]>([])
  const [selectedCustId, setSelectedCustId] = useState<number | null>(null)
  const [custLedger, setCustLedger] = useState<Awaited<ReturnType<typeof api.ledger>> | null>(null)
  const [custQuery, setCustQuery] = useState('')
  const [addingCust, setAddingCust] = useState(false)
  const [newCustName, setNewCustName] = useState('')
  const [newCustPhone, setNewCustPhone] = useState('')

  // Supplier State
  const [suppliers, setSuppliers] = useState<Supplier[]>([])
  const [selectedSuppId, setSelectedSuppId] = useState<number | null>(null)
  const [suppLedger, setSuppLedger] = useState<Awaited<ReturnType<typeof api.supplierLedger>> | null>(null)
  const [suppQuery, setSuppQuery] = useState('')
  const [addingSupp, setAddingSupp] = useState(false)
  const [newSuppName, setNewSuppName] = useState('')
  const [newSuppPhone, setNewSuppPhone] = useState('')
  const [newSuppInfo, setNewSuppInfo] = useState('')

  const [summary, setSummary] = useState<Awaited<ReturnType<typeof api.dashboard>> | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [suppliersLoading, setSuppliersLoading] = useState(true)

  const loadSummary = useCallback(() => {
    api.dashboard().then(setSummary).catch((e: Error) => setError(e.message))
  }, [])

  useEffect(() => {
    loadSummary()
  }, [loadSummary])

  // Load Customers
  const loadCustomers = useCallback(() => {
    api.customers(custQuery)
      .then(setCustomers)
      .catch((e: Error) => setError(e.message))
  }, [custQuery])

  // Load Suppliers
  const loadSuppliers = useCallback(() => {
    setSuppliersLoading(true)
    api.suppliers(suppQuery)
      .then(setSuppliers)
      .catch((e: Error) => setError(e.message))
      .finally(() => setSuppliersLoading(false))
  }, [suppQuery])

  useEffect(() => {
    // Both ledger summaries are visible in the tab bar on first render.
    // Fetch them immediately instead of showing a computed zero until a tab click.
    loadCustomers()
    loadSuppliers()
  }, [loadCustomers, loadSuppliers])

  useEffect(() => {
    const refreshCustomers = () => loadCustomers()
    window.addEventListener('hisabvani:customers-changed', refreshCustomers)
    return () => window.removeEventListener('hisabvani:customers-changed', refreshCustomers)
  }, [loadCustomers])

  // Load Customer Ledger
  useEffect(() => {
    if (selectedCustId) {
      setLoading(true)
      api.ledger(selectedCustId)
        .then(setCustLedger)
        .catch((e: Error) => setError(e.message))
        .finally(() => setLoading(false))
    } else {
      setCustLedger(null)
    }
  }, [selectedCustId])

  // Load Supplier Ledger
  useEffect(() => {
    if (selectedSuppId) {
      setLoading(true)
      api.supplierLedger(selectedSuppId)
        .then(setSuppLedger)
        .catch((e: Error) => setError(e.message))
        .finally(() => setLoading(false))
    } else {
      setSuppLedger(null)
    }
  }, [selectedSuppId])

  // Add Customer Handler
  async function handleAddCustomer(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    try {
      const c = await api.addCustomer({ name: newCustName, phone: newCustPhone || undefined })
      setNewCustName('')
      setNewCustPhone('')
      setAddingCust(false)
      loadCustomers()
      setSelectedCustId(c.id)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  // Add Supplier Handler
  async function handleAddSupplier(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    try {
      const s = await api.addSupplier({
        name: newSuppName,
        phone: newSuppPhone || undefined,
        contact_info: newSuppInfo || undefined,
      })
      setNewSuppName('')
      setNewSuppPhone('')
      setNewSuppInfo('')
      setAddingSupp(false)
      loadSuppliers()
      setSelectedSuppId(s.id)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const totalCustomerCredit = customers.reduce((sum, c) => sum + (parseFloat(String(c.outstanding_balance)) || 0), 0)
  const totalSupplierPayable = suppliers.reduce((sum, s) => sum + (parseFloat(String(s.payable_balance)) || 0), 0)

  return (
    <div className="space-y-6">
      {/* Khata Header & Navigation */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-emerald-700">Traditional Digital Ledger</p>
          <h1 className="text-2xl font-bold tracking-tight">Khata (Customer & Supplier Ledgers)</h1>
        </div>

        {/* Tab Switcher */}
        <div className="flex rounded-xl bg-slate-200/80 p-1 text-sm font-semibold">
          <button
            onClick={() => setActiveTab('customers')}
            className={`flex items-center gap-2 rounded-lg px-4 py-2 transition ${
              activeTab === 'customers' ? 'bg-white text-emerald-800 shadow-sm' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Users size={16} />
            <span>Customers (Udhaar)</span>
            <span className="ml-1 rounded-full bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">
              {money(totalCustomerCredit)}
            </span>
          </button>
          <button
            onClick={() => setActiveTab('suppliers')}
            className={`flex items-center gap-2 rounded-lg px-4 py-2 transition ${
              activeTab === 'suppliers' ? 'bg-white text-blue-800 shadow-sm' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Truck size={16} />
            <span>Suppliers (Payable)</span>
            <span className="ml-1 rounded-full bg-blue-100 px-2 py-0.5 text-xs text-blue-800">
              {suppliersLoading ? 'Loading…' : money(totalSupplierPayable)}
            </span>
          </button>
        </div>
      </div>
      {/* Today's Financial Health & Business At a Glance */}
      {summary && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <Card className="border-l-4 border-l-emerald-600 p-3.5">
            <span className="text-xs text-slate-500 font-semibold uppercase tracking-wider">Today's Sales</span>
            <p className="mt-1 text-xl font-bold text-slate-900">{money(summary.today_sales)}</p>
          </Card>
          <Card className="border-l-4 border-l-teal-600 p-3.5">
            <span className="text-xs text-slate-500 font-semibold uppercase tracking-wider">Gross Profit</span>
            <p className="mt-1 text-xl font-bold text-teal-700">{money(summary.today_gross_profit)}</p>
          </Card>
          <Card className="border-l-4 border-l-blue-600 p-3.5">
            <span className="text-xs text-slate-500 font-semibold uppercase tracking-wider">Net Profit / Loss</span>
            <p className={`mt-1 text-xl font-bold ${summary.today_net_profit >= 0 ? 'text-blue-700' : 'text-red-600'}`}>
              {money(summary.today_net_profit)}
            </p>
          </Card>
          <Card className="border-l-4 border-l-purple-600 p-3.5">
            <span className="text-xs text-slate-500 font-semibold uppercase tracking-wider">Customer Udhaar</span>
            <p className="mt-1 text-xl font-bold text-purple-700">{money(summary.outstanding_credit)}</p>
          </Card>
          <Card className="border-l-4 border-l-amber-600 p-3.5">
            <span className="text-xs text-slate-500 font-semibold uppercase tracking-wider">Dealer Payables</span>
            <p className="mt-1 text-xl font-bold text-amber-700">{money(summary.supplier_payable)}</p>
          </Card>
        </div>
      )}

      {error && <ErrorBox message={error} />}

      {/* ============================================================== */}
      {/* CUSTOMERS TAB */}
      {/* ============================================================== */}
      {activeTab === 'customers' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-slate-500">
              Total Customer Receivables: <strong className="text-slate-900">{money(totalCustomerCredit)}</strong>
            </p>
            <button
              className={button}
              onClick={() => setAddingCust(!addingCust)}
            >
              <Plus className="mr-1 inline" size={16} /> Add Customer
            </button>
          </div>

          {addingCust && (
            <Card className="border-emerald-200 bg-emerald-50/30">
              <form onSubmit={handleAddCustomer} className="flex flex-wrap gap-3">
                <input
                  autoFocus
                  required
                  className={`${input} flex-1 min-w-[200px]`}
                  placeholder="Customer Name (e.g. Sharma Ji)"
                  value={newCustName}
                  onChange={e => setNewCustName(e.target.value)}
                />
                <input
                  className={`${input} w-48`}
                  placeholder="Phone number (optional)"
                  value={newCustPhone}
                  onChange={e => setNewCustPhone(e.target.value)}
                />
                <button className={button}>Save Customer</button>
                <button
                  type="button"
                  onClick={() => setAddingCust(false)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-sm text-slate-600 hover:bg-slate-50"
                >
                  Cancel
                </button>
              </form>
            </Card>
          )}

          <div className="grid gap-5 lg:grid-cols-5">
            {/* Customer List */}
            <Card className="lg:col-span-2">
              <div className="relative">
                <Search className="absolute left-3 top-3 text-slate-400" size={16} />
                <input
                  className={`${input} pl-9`}
                  value={custQuery}
                  onChange={e => setCustQuery(e.target.value)}
                  placeholder="Search customer by name..."
                />
              </div>

              <div className="mt-3 divide-y divide-slate-100 max-h-[500px] overflow-y-auto">
                {customers.map(c => (
                  <button
                    key={c.id}
                    onClick={() => setSelectedCustId(c.id)}
                    className={`flex w-full items-center justify-between py-3 px-2 rounded-xl text-left transition ${
                      selectedCustId === c.id ? 'bg-emerald-50 text-emerald-900 font-semibold' : 'hover:bg-slate-50'
                    }`}
                  >
                    <div>
                      <span className="text-sm font-semibold">{c.name}</span>
                      {c.is_demo && (
                        <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.2 text-[10px] font-normal text-slate-500">
                          Demo
                        </span>
                      )}
                      <p className="text-xs text-slate-400">{c.phone || 'No phone'}</p>
                    </div>
                    <b className={`text-sm ${c.outstanding_balance > 0 ? 'text-red-600' : 'text-slate-600'}`}>
                      {money(c.outstanding_balance)}
                    </b>
                  </button>
                ))}
                {!customers.length && (
                  <p className="p-8 text-center text-sm text-slate-400">No customers found.</p>
                )}
              </div>
            </Card>

            {/* Customer Ledger Details */}
            <Card className="lg:col-span-3">
              {loading ? (
                <Loading />
              ) : custLedger ? (
                <>
                  <div className="flex flex-wrap items-center justify-between border-b border-slate-100 pb-4">
                    <div>
                      <p className="text-xs uppercase tracking-wider text-slate-400">Individual Customer Ledger</p>
                      <h2 className="text-xl font-bold text-slate-900">{custLedger.customer.name}</h2>
                      {custLedger.customer.phone && (
                        <p className="flex items-center gap-1 text-xs text-slate-500 mt-0.5">
                          <Phone size={12} /> {custLedger.customer.phone}
                        </p>
                      )}
                    </div>
                    <div className="text-right">
                      <span className="text-xs text-slate-500">Remaining Balance</span>
                      <p className="text-2xl font-extrabold text-red-600">
                        {money(custLedger.remaining_balance)}
                      </p>
                    </div>
                  </div>

                  <div className="mt-4 grid grid-cols-3 gap-3 rounded-xl bg-slate-50 p-3 text-center text-xs">
                    <div>
                      <span className="text-slate-500">Credit Given</span>
                      <p className="mt-0.5 text-sm font-bold text-slate-800">{money(custLedger.credit_given)}</p>
                    </div>
                    <div>
                      <span className="text-slate-500">Payments Received</span>
                      <p className="mt-0.5 text-sm font-bold text-emerald-700">{money(custLedger.payments_received)}</p>
                    </div>
                    <div>
                      <span className="text-slate-500">Total Purchases</span>
                      <p className="mt-0.5 text-sm font-bold text-slate-800">{money(custLedger.total_purchases)}</p>
                    </div>
                  </div>

                  <h3 className="mt-5 text-xs font-bold uppercase tracking-wider text-slate-500">Transaction History</h3>
                  <div className="mt-2 divide-y divide-slate-100 max-h-[360px] overflow-y-auto">
                    {custLedger.transactions.map(t => (
                      <div key={t.id} className="flex items-center justify-between py-2.5 text-sm">
                        <div>
                          <p className="font-medium text-slate-800 capitalize">
                            {t.type} · {t.payment_method || 'credit'}
                            {t.is_demo && (
                              <span className="ml-2 rounded bg-slate-100 px-1 py-0.2 text-[10px] text-slate-500">
                                Demo
                              </span>
                            )}
                          </p>
                          <p className="text-xs text-slate-400">
                            {new Date(t.created_at).toLocaleDateString('en-IN', {
                              day: 'numeric',
                              month: 'short',
                            })} · {t.transcript_excerpt || t.category || 'Direct entry'}
                          </p>
                        </div>
                        <b className={t.type === 'payment' ? 'text-emerald-700' : 'text-slate-900'}>
                          {t.type === 'payment' ? '− ' : '+ '}
                          {money(t.amount)}
                        </b>
                      </div>
                    ))}
                    {!custLedger.transactions.length && (
                      <p className="py-6 text-center text-xs text-slate-400">No transactions recorded for this customer.</p>
                    )}
                  </div>
                </>
              ) : (
                <div className="grid min-h-[300px] place-items-center text-center text-sm text-slate-500">
                  <div>
                    <BookOpen size={36} className="mx-auto mb-2 text-slate-300" />
                    Select a customer from the left to view their full credit and payment ledger.
                  </div>
                </div>
              )}
            </Card>
          </div>
        </div>
      )}

      {/* ============================================================== */}
      {/* SUPPLIERS TAB */}
      {/* ============================================================== */}
      {activeTab === 'suppliers' && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-slate-500">
              Total Payable to Wholesalers / Suppliers: <strong className="text-slate-900">{suppliersLoading ? 'Loading…' : money(totalSupplierPayable)}</strong>
            </p>
            <button
              className={button}
              onClick={() => setAddingSupp(!addingSupp)}
            >
              <Plus className="mr-1 inline" size={16} /> Add Supplier
            </button>
          </div>

          {addingSupp && (
            <Card className="border-blue-200 bg-blue-50/30">
              <form onSubmit={handleAddSupplier} className="flex flex-wrap gap-3">
                <input
                  autoFocus
                  required
                  className={`${input} flex-1 min-w-[200px]`}
                  placeholder="Supplier Name (e.g. Gupta Wholesale Traders)"
                  value={newSuppName}
                  onChange={e => setNewSuppName(e.target.value)}
                />
                <input
                  className={`${input} w-44`}
                  placeholder="Phone number"
                  value={newSuppPhone}
                  onChange={e => setNewSuppPhone(e.target.value)}
                />
                <input
                  className={`${input} w-48`}
                  placeholder="Category (e.g. Grains, Dairy)"
                  value={newSuppInfo}
                  onChange={e => setNewSuppInfo(e.target.value)}
                />
                <button className={button}>Save Supplier</button>
                <button
                  type="button"
                  onClick={() => setAddingSupp(false)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-sm text-slate-600 hover:bg-slate-50"
                >
                  Cancel
                </button>
              </form>
            </Card>
          )}

          <div className="grid gap-5 lg:grid-cols-5">
            {/* Supplier List */}
            <Card className="lg:col-span-2">
              <div className="relative">
                <Search className="absolute left-3 top-3 text-slate-400" size={16} />
                <input
                  className={`${input} pl-9`}
                  value={suppQuery}
                  onChange={e => setSuppQuery(e.target.value)}
                  placeholder="Search supplier..."
                />
              </div>

              <div className="mt-3 divide-y divide-slate-100 max-h-[500px] overflow-y-auto">
                {suppliers.map(s => (
                  <button
                    key={s.id}
                    onClick={() => setSelectedSuppId(s.id)}
                    className={`flex w-full items-center justify-between py-3 px-2 rounded-xl text-left transition ${
                      selectedSuppId === s.id ? 'bg-blue-50 text-blue-900 font-semibold' : 'hover:bg-slate-50'
                    }`}
                  >
                    <div>
                      <span className="text-sm font-semibold">{s.name}</span>
                      {s.is_demo && (
                        <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.2 text-[10px] font-normal text-slate-500">
                          Demo
                        </span>
                      )}
                      <p className="text-xs text-slate-400">
                        {s.contact_info ? `${s.contact_info} · ` : ''}{s.phone || 'No phone'}
                      </p>
                    </div>
                    <b className={`text-sm ${s.payable_balance > 0 ? 'text-amber-700' : 'text-slate-600'}`}>
                      {money(s.payable_balance)}
                    </b>
                  </button>
                ))}
                {!suppliers.length && (
                  <p className="p-8 text-center text-sm text-slate-400">No suppliers found.</p>
                )}
              </div>
            </Card>

            {/* Supplier Ledger Details */}
            <Card className="lg:col-span-3">
              {loading ? (
                <Loading />
              ) : suppLedger ? (
                <>
                  <div className="flex flex-wrap items-center justify-between border-b border-slate-100 pb-4">
                    <div>
                      <p className="text-xs uppercase tracking-wider text-slate-400">Wholesale Supplier Ledger</p>
                      <h2 className="text-xl font-bold text-slate-900">{suppLedger.supplier.name}</h2>
                      <p className="text-xs text-slate-500 mt-0.5">
                        {suppLedger.supplier.contact_info ? `${suppLedger.supplier.contact_info} · ` : ''}
                        {suppLedger.supplier.phone || ''}
                      </p>
                    </div>
                    <div className="text-right">
                      <span className="text-xs text-slate-500">Total Due to Supplier</span>
                      <p className="text-2xl font-extrabold text-amber-700">
                        {money(suppLedger.remaining_payable)}
                      </p>
                    </div>
                  </div>

                  <div className="mt-4 grid grid-cols-3 gap-3 rounded-xl bg-slate-50 p-3 text-center text-xs">
                    <div>
                      <span className="text-slate-500">Credit Purchased</span>
                      <p className="mt-0.5 text-sm font-bold text-slate-800">{money(suppLedger.credit_purchased)}</p>
                    </div>
                    <div>
                      <span className="text-slate-500">Payments Paid</span>
                      <p className="mt-0.5 text-sm font-bold text-emerald-700">{money(suppLedger.payments_made)}</p>
                    </div>
                    <div>
                      <span className="text-slate-500">Total Restocked</span>
                      <p className="mt-0.5 text-sm font-bold text-slate-800">{money(suppLedger.total_purchased)}</p>
                    </div>
                  </div>

                  <h3 className="mt-5 text-xs font-bold uppercase tracking-wider text-slate-500">Transaction History</h3>
                  <div className="mt-2 divide-y divide-slate-100 max-h-[360px] overflow-y-auto">
                    {suppLedger.transactions.map(t => (
                      <div key={t.id} className="flex items-center justify-between py-2.5 text-sm">
                        <div>
                          <p className="font-medium text-slate-800 capitalize">
                            {t.type} · {t.payment_method || 'credit'}
                            {t.is_demo && (
                              <span className="ml-2 rounded bg-slate-100 px-1 py-0.2 text-[10px] text-slate-500">
                                Demo
                              </span>
                            )}
                          </p>
                          <p className="text-xs text-slate-400">
                            {new Date(t.created_at).toLocaleDateString('en-IN', {
                              day: 'numeric',
                              month: 'short',
                            })} · {t.transcript_excerpt || t.category || 'Direct purchase'}
                          </p>
                        </div>
                        <b className={t.type === 'payment' ? 'text-emerald-700' : 'text-slate-900'}>
                          {t.type === 'payment' ? '− ' : '+ '}
                          {money(t.amount)}
                        </b>
                      </div>
                    ))}
                    {!suppLedger.transactions.length && (
                      <p className="py-6 text-center text-xs text-slate-400">No purchases or payments recorded for this supplier.</p>
                    )}
                  </div>
                </>
              ) : (
                <div className="grid min-h-[300px] place-items-center text-center text-sm text-slate-500">
                  <div>
                    <Truck size={36} className="mx-auto mb-2 text-slate-300" />
                    Select a supplier from the left to view purchase invoices and payment ledger.
                  </div>
                </div>
              )}
            </Card>
          </div>
        </div>
      )}
    </div>
  )
}

