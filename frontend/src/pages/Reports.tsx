import { useCallback, useState } from 'react'
import {
  AlertTriangle,
  Calendar,
  Download,
  ShoppingBag,
  TrendingUp,
  Truck,
  Users,
  Wallet,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api } from '../services/api'
import type { AnalyticsReport } from '../types/api'
import { Card, ErrorBox, Loading, input, money } from '../components/ui'
import { useResource } from '../hooks/useResource'

export function Reports() {
  const [range, setRange] = useState<string>('last_7_days')
  const [startDate, setStartDate] = useState<string>('')
  const [endDate, setEndDate] = useState<string>('')
  const reportLoader = useCallback(() => api.analyticsReport({
      range,
      start_date: range === 'custom' && startDate ? startDate : undefined,
      end_date: range === 'custom' && endDate ? endDate : undefined,
    }), [range, startDate, endDate])
  const reportResource = useResource<AnalyticsReport>(reportLoader, { keepPreviousData: true })
  const { data: report, error, loading, reload } = reportResource

  const ranges = [
    { key: 'all_time', label: 'All Time (Total Business)' },
    { key: 'last_7_days', label: 'Last 7 Days' },
    { key: 'last_30_days', label: 'Last 30 Days' },
    { key: 'today', label: 'Today' },
    { key: 'yesterday', label: 'Yesterday' },
    { key: 'custom', label: 'Custom Range' },
  ]

  const cashVal = report ? Number(report.cash_received ?? report.cash_sales ?? 0) : 0
  const upiVal = report ? Number(report.upi_received ?? report.upi_sales ?? 0) : 0
  const creditVal = report ? Number(report.credit_sales ?? 0) : 0
  const unclassifiedVal = report ? Number(report.unclassified_sales ?? 0) : 0

  const paymentBreakdownData = [
    { name: 'Cash', value: cashVal },
    { name: 'UPI / Digital', value: upiVal },
    { name: 'Credit (Udhaar)', value: creditVal },
    ...(unclassifiedVal ? [{ name: 'Needs payment review', value: unclassifiedVal }] : []),
  ]

  return (
    <div className="space-y-6">
      {/* Header and Export Controls */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-emerald-700">Financial Intelligence & Profitability</p>
          <h1 className="text-2xl font-bold tracking-tight">Business Reports</h1>
          {report && (
            <p className="text-xs text-slate-500 mt-0.5">
              Period: <strong>{report.range_label}</strong> ({report.start_date} to {report.end_date})
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            className="flex items-center gap-1.5 rounded-xl border border-emerald-300 bg-emerald-50/50 px-3.5 py-2 text-xs font-bold text-emerald-800 shadow-sm hover:bg-emerald-100 transition"
            href={api.exportUrl('excel', range, startDate, endDate)}
            download
          >
            <Download size={14} /> Excel Export
          </a>
          <a
            className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-bold text-white shadow-sm hover:bg-emerald-700 transition"
            href={api.exportUrl('pdf', range, startDate, endDate)}
            download
          >
            <Download size={14} /> PDF Summary
          </a>
        </div>
      </div>

      {error && <ErrorBox message={error} retry={() => { void reload() }} />}

      {/* Date Range Selector Pill Bar */}
      <Card className="p-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs font-semibold text-slate-500 mr-1 flex items-center gap-1">
              <Calendar size={14} /> Date Range:
            </span>
            {ranges.map(r => (
              <button
                key={r.key}
                onClick={() => setRange(r.key)}
                className={`rounded-xl px-3 py-1.5 text-xs font-bold transition ${
                  range === r.key
                    ? 'bg-emerald-600 text-white shadow-sm'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {r.label}
              </button>
            ))}
          </div>

          {range === 'custom' && (
            <div className="flex flex-wrap items-center gap-2 pt-2 sm:pt-0">
              <input
                type="date"
                className={`${input} py-1 px-2.5 text-xs`}
                value={startDate}
                onChange={e => setStartDate(e.target.value)}
              />
              <span className="text-xs text-slate-400">to</span>
              <input
                type="date"
                className={`${input} py-1 px-2.5 text-xs`}
                value={endDate}
                onChange={e => setEndDate(e.target.value)}
              />
            </div>
          )}
        </div>
      </Card>

      {loading && !report ? (
        <Loading />
      ) : error && !report ? (
        <ErrorBox message={error} retry={() => { void reload() }} />
      ) : report ? (
        <>
          {/* Key Profitability & Flow Cards */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Card className="p-4 border-l-4 border-l-emerald-600">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Total Sales</p>
              <b className="mt-1 block text-2xl font-extrabold text-slate-900">{money(report.total_sales)}</b>
              <p className="mt-1 text-xs text-slate-400">{report.confirmed_transaction_count} confirmed entries</p>
            </Card>

            <Card className="p-4 border-l-4 border-l-blue-600">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cost of Goods (COGS)</p>
              <b className="mt-1 block text-2xl font-extrabold text-slate-900">{money(report.cost_of_goods_sold)}</b>
              <p className="mt-1 text-xs text-slate-400">Inventory cost of items sold</p>
            </Card>

            <Card className="p-4 border-l-4 border-l-teal-600">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Gross Profit</p>
              <b
                className={`mt-1 block text-2xl font-extrabold ${
                  report.gross_profit >= 0 ? 'text-teal-700' : 'text-red-600'
                }`}
              >
                {money(report.gross_profit)}
              </b>
              <p className="mt-1 text-xs text-slate-400">Sales − Cost of Goods</p>
            </Card>

            <Card className="p-4 border-l-4 border-l-emerald-700 bg-emerald-50/30">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-600">Net Operating Profit</p>
              <b
                className={`mt-1 block text-2xl font-extrabold ${
                  report.net_profit >= 0 ? 'text-emerald-800' : 'text-red-600'
                }`}
              >
                {money(report.net_profit)}
              </b>
              <p className="mt-1 text-xs text-slate-500">Gross Profit − Operating Expenses</p>
            </Card>
          </div>

          {/* Secondary Financial Indicators */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Card className="p-3.5">
              <div className="flex items-center justify-between">
                <div>
                  <span className="text-xs text-slate-500">Total Purchases</span>
                  <p className="text-lg font-bold text-slate-800">{money(report.total_purchases)}</p>
                </div>
                <div className="rounded-lg bg-blue-50 p-2 text-blue-700">
                  <ShoppingBag size={18} />
                </div>
              </div>
            </Card>

            <Card className="p-3.5">
              <div className="flex items-center justify-between">
                <div>
                  <span className="text-xs text-slate-500">Operating Expenses</span>
                  <p className="text-lg font-bold text-slate-800">{money(report.total_expenses)}</p>
                </div>
                <div className="rounded-lg bg-orange-50 p-2 text-orange-700">
                  <Wallet size={18} />
                </div>
              </div>
            </Card>

            <Card className="p-3.5">
              <div className="flex items-center justify-between">
                <div>
                  <span className="text-xs text-slate-500">Customer Credit (Current)</span>
                  <p className="text-lg font-bold text-purple-700">{money(report.customer_credit_balance)}</p>
                </div>
                <div className="rounded-lg bg-purple-50 p-2 text-purple-700">
                  <Users size={18} />
                </div>
              </div>
            </Card>

            <Card className="p-3.5">
              <div className="flex items-center justify-between">
                <div>
                  <span className="text-xs text-slate-500">Supplier Payable (Current)</span>
                  <p className="text-lg font-bold text-amber-700">{money(report.supplier_payable_balance)}</p>
                </div>
                <div className="rounded-lg bg-amber-50 p-2 text-amber-700">
                  <Truck size={18} />
                </div>
              </div>
            </Card>
          </div>

          {report.cost_data_incomplete && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
              Some historical sales have no item or cost record. COGS and gross profit include only known product costs; the affected entries are not estimated.
            </div>
          )}

          {/* Charts Row */}
          <div className="grid gap-6 lg:grid-cols-5">
            {/* Sales, Expenses & Profit Trend Over Time */}
            <Card className="h-88 lg:col-span-3 flex flex-col justify-between">
              <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                <div className="flex items-center gap-2">
                  <TrendingUp className="text-emerald-600" size={18} />
                  <h2 className="font-bold text-slate-900">Financial Performance Trend</h2>
                </div>
                <span className="text-xs text-slate-500">Daily breakdown</span>
              </div>
              <div className="h-72 w-full pt-3">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={report.time_series}>
                    <defs>
                      <linearGradient id="colorSales" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#059669" stopOpacity={0.8} />
                        <stop offset="95%" stopColor="#059669" stopOpacity={0} />
                      </linearGradient>
                      <linearGradient id="colorProfit" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#0d9488" stopOpacity={0.8} />
                        <stop offset="95%" stopColor="#0d9488" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                    <XAxis dataKey="date" fontSize={11} stroke="#94a3b8" />
                    <YAxis fontSize={11} stroke="#94a3b8" />
                    <Tooltip
                      formatter={(val: any) => money(Number(val) || 0)}
                      contentStyle={{ borderRadius: '0.75rem', borderColor: '#e2e8f0' }}
                    />
                    <Legend />
                    <Area
                      type="monotone"
                      dataKey="sales"
                      name="Sales"
                      stroke="#059669"
                      fillOpacity={1}
                      fill="url(#colorSales)"
                    />
                    <Area
                      type="monotone"
                      dataKey="gross_profit"
                      name="Gross Profit"
                      stroke="#0d9488"
                      fillOpacity={1}
                      fill="url(#colorProfit)"
                    />
                    <Area
                      type="monotone"
                      dataKey="expenses"
                      name="Expenses"
                      stroke="#ea580c"
                      fill="#fed7aa"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </Card>

            {/* Payment Method Breakdown */}
            <Card className="h-88 lg:col-span-2 flex flex-col justify-between">
              <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                <h2 className="font-bold text-slate-900">Payment Channels</h2>
                <span className="text-xs text-slate-500">Sales volume</span>
              </div>
              <div className="h-56 w-full pt-3">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={paymentBreakdownData}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                    <XAxis dataKey="name" fontSize={11} stroke="#94a3b8" />
                    <YAxis fontSize={11} stroke="#94a3b8" />
                    <Tooltip formatter={(val: any) => money(Number(val) || 0)} />
                    <Bar dataKey="value" fill="#059669" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="grid grid-cols-3 gap-2 border-t border-slate-100 pt-3 text-center text-xs">
                <div>
                  <span className="text-slate-400">Cash</span>
                  <p className="font-bold text-slate-800">{money(cashVal)}</p>
                </div>
                <div>
                  <span className="text-slate-400">UPI / Digital</span>
                  <p className="font-bold text-slate-800">{money(upiVal)}</p>
                </div>
                <div>
                  <span className="text-slate-400">Udhaar (Credit)</span>
                  <p className="font-bold text-purple-700">{money(creditVal)}</p>
                </div>
              </div>
            </Card>
          </div>

          {/* Critical Tables: Outstanding Customers, Low Stock Alert, Top Selling */}
          <div className="grid gap-6 lg:grid-cols-3">
            {/* Top Selling Products */}
            <Card>
              <h3 className="font-bold text-slate-900 border-b border-slate-100 pb-2.5">
                Top Selling Products
              </h3>
              <div className="mt-3 divide-y divide-slate-100">
                {(report.top_selling_products || []).length ? (
                  (report.top_selling_products || []).map((p, i) => (
                    <div key={p.name} className="flex items-center justify-between py-2 text-xs">
                      <div>
                        <span className="font-semibold text-slate-800">
                          {i + 1}. {p.name}
                        </span>
                        <p className="text-slate-400">{p.quantity} units sold</p>
                      </div>
                      <b className="text-emerald-700">{money(p.revenue)}</b>
                    </div>
                  ))
                ) : (
                  <p className="py-6 text-center text-xs text-slate-400">No itemized sales recorded.</p>
                )}
              </div>
            </Card>

            {/* Low Stock Alerts */}
            <Card>
              <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
                <h3 className="font-bold text-slate-900 flex items-center gap-1.5 text-red-600">
                  <AlertTriangle size={16} /> Low Stock Watchlist
                </h3>
                <span className="rounded-full bg-red-100 px-2 py-0.5 text-[10px] font-bold text-red-700">
                  {(report.low_stock_products || []).length} items
                </span>
              </div>
              <div className="mt-3 divide-y divide-slate-100">
                {(report.low_stock_products || []).length ? (
                  (report.low_stock_products || []).map(p => (
                    <div key={p.id} className="flex items-center justify-between py-2 text-xs">
                      <span className="font-semibold text-slate-800">{p.name}</span>
                      <b className="text-red-600 font-bold">
                        {p.stock_quantity} {p.unit} remaining
                      </b>
                    </div>
                  ))
                ) : (
                  <p className="py-6 text-center text-xs text-slate-400">All products have healthy stock.</p>
                )}
              </div>
            </Card>

            {/* Outstanding Balances */}
            <Card>
              <h3 className="font-bold text-slate-900 border-b border-slate-100 pb-2.5">
                Major Outstanding Udhaar
              </h3>
              <div className="mt-3 divide-y divide-slate-100">
                {(report.outstanding_customers || []).length ? (
                  (report.outstanding_customers || []).slice(0, 6).map(c => (
                    <div key={c.customer_id} className="flex items-center justify-between py-2 text-xs">
                      <span className="font-medium text-slate-800">{c.name}</span>
                      <b className="text-purple-700">{money(c.outstanding_balance)}</b>
                    </div>
                  ))
                ) : (
                  <p className="py-6 text-center text-xs text-slate-400">No customer credit balances.</p>
                )}
              </div>
            </Card>
          </div>
          {loading && <p className="text-center text-xs text-slate-500" role="status">Updating report…</p>}
        </>
      ) : null}
    </div>
  )
}

