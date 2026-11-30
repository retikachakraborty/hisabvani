import { useCallback, useEffect, useState } from 'react'
import {
  AlertCircle,
  ArrowDownRight,
  Banknote,
  CheckCircle2,
  Layers,
  Mic,
  Pause,
  Play,
  Power,
  Receipt,
  ReceiptText,
  ShoppingBag,
  TrendingUp,
  Truck,
  Users,
  Wallet,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../services/api'
import type { Dashboard as DashboardData } from '../types/api'
import { Card, ErrorBox, Loading, money } from '../components/ui'
import { useShopSession } from '../context/ShopSessionContext'
import { Logo } from '../components/Logo'
import { useResource } from '../hooks/useResource'

export function Dashboard() {
  const dashboardLoader = useCallback(() => api.dashboard(), [])
  const { data, error, loading, reload } = useResource<DashboardData>(dashboardLoader, { keepPreviousData: true })
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const { isListening, audioLevel, sessionStatus, startShop, pauseShop, resumeShop, endShop, refreshShopAndSession } = useShopSession()

  useEffect(() => {
    const timer = setInterval(() => { void reload() }, 15000)
    return () => clearInterval(timer)
  }, [reload])

  async function handleSession(action: 'start' | 'pause' | 'resume' | 'end') {
    setBusy(true)
    setActionError('')
    try {
      if (action === 'start') await startShop()
      else if (action === 'pause') await pauseShop()
      else if (action === 'resume') await resumeShop()
      else if (action === 'end') await endShop()
      await refreshShopAndSession()
      void reload()
    } catch (e) {
      setActionError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (loading && !data) return <Loading />
  if (error && !data) return <ErrorBox message={error} retry={() => { void reload() }} />
  if (!data) return <Loading />

  const isLive = sessionStatus === 'active'
  const isPaused = sessionStatus === 'paused'
  const isSessionLoading = sessionStatus === 'loading'

  // 9 Required Metric Cards
  const financialCards = [
    {
      label: "Today's Sales",
      value: money(data.today_sales),
      subtext: `${data.confirmed_count} sales confirmed`,
      icon: TrendingUp,
      tone: 'bg-emerald-50 text-emerald-700 border-emerald-100',
    },
    {
      label: "Today's Purchases",
      value: money(data.today_purchases || 0),
      subtext: 'Stock replenishment',
      icon: ShoppingBag,
      tone: 'bg-blue-50 text-blue-700 border-blue-100',
    },
    {
      label: "Today's Expenses",
      value: money(data.today_expenses),
      subtext: 'Shop operating expenses',
      icon: Receipt,
      tone: 'bg-orange-50 text-orange-700 border-orange-100',
    },
    {
      label: 'Gross Profit',
      value: money(data.today_gross_profit || 0),
      subtext: 'Sales − Cost of Goods',
      icon: Layers,
      tone: (data.today_gross_profit || 0) >= 0 ? 'bg-teal-50 text-teal-700 border-teal-100' : 'bg-red-50 text-red-700 border-red-100',
    },
    {
      label: 'Net Operating Profit',
      value: money(data.today_net_profit || 0),
      subtext: 'Gross Profit − Expenses',
      icon: Wallet,
      tone: (data.today_net_profit || 0) >= 0 ? 'bg-emerald-50 text-emerald-700 border-emerald-100' : 'bg-red-50 text-red-700 border-red-100',
    },
    {
      label: 'Customer Udhaar (Credit)',
      value: money(data.outstanding_credit),
      subtext: 'To be collected from customers',
      icon: Users,
      tone: 'bg-purple-50 text-purple-700 border-purple-100',
    },
    {
      label: 'Supplier Payable',
      value: money(data.supplier_payable),
      subtext: 'To be paid to wholesalers',
      icon: Truck,
      tone: 'bg-amber-50 text-amber-700 border-amber-100',
    },
    {
      label: 'Cash In Hand',
      value: money(data.cash_received || 0),
      subtext: 'Direct cash collections',
      icon: Banknote,
      tone: 'bg-green-50 text-green-700 border-green-100',
    },
    {
      label: 'UPI / Digital Received',
      value: money(data.upi_received || 0),
      subtext: 'Direct digital payments',
      icon: ArrowDownRight,
      tone: 'bg-sky-50 text-sky-700 border-sky-100',
    },
  ]

  return (
    <div className="space-y-6">
      {/* Date & Shop Title Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-gradient-to-r from-teal-50 via-white to-emerald-50 border border-teal-100/80 rounded-2xl p-4 sm:p-5 shadow-xs">
        <div className="flex items-center gap-3.5">
          <Logo size="md" variant="icon" className="drop-shadow-xs" />
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl sm:text-2xl font-black tracking-tight text-slate-900">
                Namaste, {data.shop.name}
              </h1>
              <span className="hidden sm:inline-block rounded-md bg-teal-100 text-teal-800 text-[10px] font-bold px-1.5 py-0.5">
                {data.shop.preferred_language || 'Multilingual'}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              {new Intl.DateTimeFormat('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date())} · Awaaz se bahi-khata chalu hai
            </p>
          </div>
        </div>

        {/* Live Audio & Session Indicator */}
        <div className="flex items-center gap-3">
          <div
            className={`flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-bold shadow-sm transition ${
              isLive
                ? 'bg-red-50 text-red-700 border border-red-200'
                : isPaused
                ? 'bg-amber-50 text-amber-700 border border-amber-200'
                : isSessionLoading
                ? 'bg-slate-100 text-slate-500 border border-slate-200'
                : 'bg-slate-100 text-slate-600 border border-slate-200'
            }`}
          >
            {isLive ? (
              <>
                <span className="relative flex h-2.5 w-2.5">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
                  <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-red-500"></span>
                </span>
                <span>Active Session · {isListening ? 'Listening' : 'Ready'}</span>
                {isListening && (
                  <div className="h-2 w-10 overflow-hidden rounded-full bg-red-200 ml-1">
                    <div
                      className="h-full bg-red-600 transition-all duration-75"
                      style={{ width: `${Math.min(100, audioLevel)}%` }}
                    />
                  </div>
                )}
              </>
            ) : isPaused ? (
              <>
                <span className="h-2 w-2 rounded-full bg-amber-500"></span>
                <span>Session Paused</span>
              </>
            ) : isSessionLoading ? (
              <><span className="h-2 w-2 animate-pulse rounded-full bg-slate-400"></span><span>Checking Session…</span></>
            ) : (
              <>
                <span className="h-2 w-2 rounded-full bg-slate-400"></span>
                <span>Shop Closed</span>
              </>
            )}
          </div>
        </div>
      </div>

      {(error || actionError) && <ErrorBox message={error || actionError} retry={() => { void reload() }} />}

      {/* Main Session Banner with Start/Pause/End Controls */}
      <Card className="overflow-hidden bg-gradient-to-br from-emerald-800 via-emerald-700 to-teal-800 text-white shadow-md">
        <div className="flex flex-wrap items-center justify-between gap-6 p-1">
          <div className="max-w-xl">
            <div className="flex items-center gap-2 text-emerald-200 text-xs font-semibold uppercase tracking-wider">
              <Mic size={15} />
              <span>Voice Bookkeeping Session</span>
            </div>
            <h2 className="mt-1 text-2xl font-bold">
              {isSessionLoading
                ? 'Checking shop session…'
                : isLive
                ? 'Shop is open · Hands-free voice assistant listening'
                : isPaused
                ? 'Voice listening is currently paused'
                : 'Start your daily shop session'}
            </h2>
            <p className="mt-1.5 text-sm text-emerald-100">
              Speak transactions naturally during customer checkout (e.g. <i>"Ramesh ji ko 250 rupaye ka chawal udhaar diya"</i>).
              The app automatically detects speech, confirms aloud, and immediately saves to accounts.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {!isLive && !isPaused && !isSessionLoading && (
              <button
                disabled={busy}
                onClick={() => handleSession('start')}
                className="flex items-center gap-2 rounded-xl bg-white px-5 py-3 text-sm font-bold text-emerald-800 shadow hover:bg-emerald-50 transition active:scale-95 disabled:opacity-50"
              >
                <Play size={16} className="fill-emerald-800" />
                Start Shop
              </button>
            )}

            {isLive && (
              <>
                <button
                  disabled={busy}
                  onClick={() => handleSession('pause')}
                  className="flex items-center gap-2 rounded-xl bg-emerald-900/60 border border-emerald-500/50 px-4 py-2.5 text-sm font-bold hover:bg-emerald-900 transition active:scale-95 disabled:opacity-50"
                >
                  <Pause size={16} />
                  Pause Listening
                </button>
                <button
                  disabled={busy}
                  onClick={() => handleSession('end')}
                  className="flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-sm font-bold text-emerald-900 shadow hover:bg-emerald-50 transition active:scale-95 disabled:opacity-50"
                >
                  <Power size={16} />
                  End Day
                </button>
              </>
            )}

            {isPaused && (
              <>
                <button
                  disabled={busy}
                  onClick={() => handleSession('resume')}
                  className="flex items-center gap-2 rounded-xl bg-white px-5 py-3 text-sm font-bold text-emerald-800 shadow hover:bg-emerald-50 transition active:scale-95 disabled:opacity-50"
                >
                  <Play size={16} className="fill-emerald-800" />
                  Resume Session
                </button>
                <button
                  disabled={busy}
                  onClick={() => handleSession('end')}
                  className="flex items-center gap-2 rounded-xl bg-emerald-900/60 border border-emerald-500/50 px-4 py-2.5 text-sm font-bold hover:bg-emerald-900 transition active:scale-95 disabled:opacity-50"
                >
                  <Power size={16} />
                  End Day
                </button>
              </>
            )}
          </div>
        </div>
      </Card>

      {/* Offline Mode Note if AI not configured */}
      {!data.ai_configured && (
        <div className="flex items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-sm text-amber-900">
          <AlertCircle size={18} className="shrink-0 text-amber-600" />
          <div>
            <b>Simulation Mode Active:</b> <code>GROQ_API_KEY</code> is not configured on backend. Quick simulation chips, rule-based multilingual parsing, manual entries, reports, and khata are fully functional.
          </div>
        </div>
      )}

      {/* 9 Complete Financial Metric Cards */}
      <div>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-bold text-slate-800">Today's Financial Overview</h2>
          <span className="text-xs text-slate-500">Live updated</span>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {financialCards.map(({ label, value, subtext, icon: Icon, tone }) => (
            <Card key={label} className={`border p-4 shadow-sm ${tone}`}>
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</p>
                  <p className="mt-1 text-2xl font-extrabold text-slate-900">{value}</p>
                  <p className="mt-1 text-xs text-slate-500">{subtext}</p>
                </div>
                <div className="rounded-xl p-2.5 bg-white/80 shadow-sm border border-slate-100">
                  <Icon size={20} />
                </div>
              </div>
            </Card>
          ))}
        </div>
      </div>

      {/* Two Column Section: Recent Confirmed Activity & Pending Review Card */}
      <div className="grid gap-6 lg:grid-cols-5">
        {/* Confirmed Transactions Only (Left 3 Columns) */}
        <Card className="lg:col-span-3">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <div>
              <h2 className="font-bold text-slate-900">Recent Confirmed Activity</h2>
              <p className="text-xs text-slate-500">Only confirmed entries affect accounts and stock</p>
            </div>
            <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-bold text-emerald-700">
              {data.confirmed_count} confirmed today
            </span>
          </div>

          <div className="mt-3 divide-y divide-slate-100">
            {data.recent_transactions.length > 0 ? (
              data.recent_transactions.map(t => (
                <div key={t.id} className="flex items-center justify-between py-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <p className="font-semibold capitalize text-slate-800">
                        {t.type}
                        {t.customer_name ? ` · ${t.customer_name}` : ''}
                        {t.supplier_name ? ` · ${t.supplier_name}` : ''}
                      </p>
                      {t.is_demo && (
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-500">
                          Demo
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-500">
                      {new Date(t.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })} ·{' '}
                      {t.payment_method ? t.payment_method.toUpperCase() : 'Credit'} ·{' '}
                      {t.transcript_excerpt || t.category || 'Direct entry'}
                    </p>
                  </div>
                  <div className="text-right">
                    <b
                      className={`text-base font-bold ${
                        t.type === 'sale'
                          ? 'text-emerald-700'
                          : t.type === 'expense' || t.type === 'purchase'
                          ? 'text-slate-800'
                          : 'text-blue-700'
                      }`}
                    >
                      {t.type === 'expense' || t.type === 'purchase' ? '− ' : '+ '}
                      {money(t.amount)}
                    </b>
                  </div>
                </div>
              ))
            ) : (
              <div className="py-12 text-center text-sm text-slate-500">
                <CheckCircle2 size={32} className="mx-auto mb-2 text-slate-300" />
                No confirmed transactions yet today.
              </div>
            )}
          </div>
        </Card>

        {/* Needs Attention / Pending Entries (Right 2 Columns) */}
        <Card className="lg:col-span-2 flex flex-col justify-between border-amber-200 bg-amber-50/40">
          <div>
            <div className="flex items-center justify-between border-b border-amber-100 pb-3">
              <h2 className="font-bold text-slate-900 flex items-center gap-2">
                <AlertCircle size={18} className="text-amber-600" />
                <span>Needs Your Review</span>
              </h2>
              <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-bold text-amber-800">
                {data.pending_count} pending
              </span>
            </div>

            <p className="mt-3 text-xs text-slate-600 leading-relaxed">
              Every voice proposal or low-confidence transcription stays safely in <b>Pending</b> until reviewed.
              Pending proposals <b>never alter stock levels or customer balances</b> until confirmed.
            </p>

            {data.pending_transactions && data.pending_transactions.length > 0 ? (
              <div className="mt-4 space-y-2">
                {data.pending_transactions.slice(0, 3).map(p => (
                  <div key={p.id} className="rounded-xl border border-amber-200 bg-white p-2.5 text-xs">
                    <div className="flex items-center justify-between font-semibold text-slate-800">
                      <span className="capitalize">{p.type} {p.customer_name ? `· ${p.customer_name}` : ''}</span>
                      <b>{money(p.amount)}</b>
                    </div>
                    <p className="mt-1 text-slate-500 truncate">{p.transcript_excerpt || 'Needs confirmation'}</p>
                  </div>
                ))}
              </div>
            ) : null}
          </div>

          <div className="mt-6 pt-4 border-t border-amber-100">
            <Link
              to="/pending"
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-amber-600 py-3 text-center text-sm font-bold text-white shadow hover:bg-amber-700 transition"
            >
              <ReceiptText size={16} />
              Review Pending Entries ({data.pending_count})
            </Link>
          </div>
        </Card>
      </div>
    </div>
  )
}
