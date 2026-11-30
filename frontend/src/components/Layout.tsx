import { BarChart3, BookOpen, Boxes, Home, Mic, MicOff, ReceiptText, Settings, User, Volume2 } from 'lucide-react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import { useShopSession } from '../context/ShopSessionContext'
import { Logo } from './Logo'

const links = [
  { to: '/', label: 'Home', icon: Home },
  { to: '/voice', label: 'Voice', icon: Mic },
  { to: '/pending', label: 'Review', icon: ReceiptText },
  { to: '/khata', label: 'Khata', icon: BookOpen },
  { to: '/inventory', label: 'Stock', icon: Boxes },
  { to: '/reports', label: 'Reports', icon: BarChart3 },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export function Layout() {
  const { isListening, isSpeaking, isProcessing, audioLevel, sessionStatus, sessionError, shopError, refreshShopAndSession, toggleListening } = useShopSession()

  return (
    <div className="min-h-screen bg-stone-50 text-slate-900">
      <header className="sticky top-0 z-20 border-b border-emerald-100 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-2.5">
          <Link to="/" className="hover:opacity-95 transition">
            <Logo size="md" variant="full" />
          </Link>

          {/* Voice Session Status Bar in Header */}
          <div className="flex items-center gap-3">
            {isSpeaking && (
              <span className="flex items-center gap-1.5 rounded-full bg-blue-100 px-3 py-1 text-xs font-semibold text-blue-800 animate-pulse">
                <Volume2 size={14} /> Speaking...
              </span>
            )}
            {isProcessing && (
              <span className="flex items-center gap-1.5 rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold text-amber-800">
                Processing audio...
              </span>
            )}

            <button
              onClick={toggleListening}
              disabled={sessionStatus === 'loading'}
              className={`flex items-center gap-2 rounded-full px-3 py-1 text-xs font-bold transition ${
                isListening
                  ? 'bg-red-50 text-red-600 border border-red-200 hover:bg-red-100'
                  : sessionStatus === 'active'
                  ? 'bg-amber-50 text-amber-700 border border-amber-200 hover:bg-amber-100'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
              title={isListening ? 'Click to pause mic' : 'Click to start continuous mic'}
            >
              {isListening ? (
                <>
                  <span className="relative flex h-2.5 w-2.5">
                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
                    <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-red-500"></span>
                  </span>
                  <Mic size={14} />
                  <span>Mic Live</span>
                  {/* Realtime audio level mini-meter */}
                  <div className="h-2 w-8 overflow-hidden rounded-full bg-red-200 ml-1">
                    <div
                      className="h-full bg-red-600 transition-all duration-75"
                      style={{ width: `${Math.min(100, audioLevel)}%` }}
                    />
                  </div>
                </>
              ) : (
                <>
                  <MicOff size={14} />
                  <span>{sessionStatus === 'loading' ? 'Loading session…' : sessionStatus === 'active' ? 'Mic Paused' : 'Shop Closed'}</span>
                </>
              )}
            </button>

            <Link
              to="/login"
              className="flex items-center gap-1.5 rounded-full border border-teal-200 bg-teal-50 px-3 py-1 text-xs font-semibold text-teal-800 hover:bg-teal-100 transition shadow-xs"
              title="Switch Shopkeeper Profile / Dukaan Chunav"
            >
              <User size={14} className="text-teal-600" />
              <span className="hidden sm:inline">Profile</span>
            </Link>
          </div>
        </div>
      </header>

      <div className="mx-auto flex max-w-7xl">
        <aside className="hidden w-52 shrink-0 border-r border-emerald-100 bg-white p-3 md:block">
          <nav className="space-y-1">
            {links.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                    isActive ? 'bg-emerald-600 text-white shadow-sm' : 'text-slate-600 hover:bg-emerald-50'
                  }`
                }
              >
                <Icon size={18} />
                {label}
              </NavLink>
            ))}
          </nav>
        </aside>

        <main className="min-w-0 flex-1 p-4 pb-24 md:p-7">
          {(sessionError || shopError) && (
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700" role="alert">
              <span>{shopError ? `Shop profile: ${shopError}` : `Shop session: ${sessionError}`}</span>
              <button onClick={() => { void refreshShopAndSession() }} className="underline">Retry</button>
            </div>
          )}
          <Outlet />
        </main>
      </div>

      <nav className="fixed bottom-0 z-20 flex w-full justify-around border-t border-emerald-100 bg-white p-2 md:hidden">
        {links.slice(0, 5).map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) =>
              `grid place-items-center gap-1 rounded-lg px-2 py-1 text-[10px] ${
                isActive ? 'text-emerald-700 font-bold' : 'text-slate-500'
              }`
            }
          >
            <Icon size={18} />
            {label}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}
