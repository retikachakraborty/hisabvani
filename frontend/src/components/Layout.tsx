import { BarChart3, BookOpen, Boxes, Home, Mic, MicOff, ReceiptText, Settings, Volume2 } from 'lucide-react'
import { NavLink, Outlet } from 'react-router-dom'
import { useShopSession } from '../context/ShopSessionContext'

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
  const { isListening, isSpeaking, isProcessing, audioLevel, sessionStatus, toggleListening } = useShopSession()

  return (
    <div className="min-h-screen bg-stone-50 text-slate-900">
      <header className="sticky top-0 z-20 border-b border-emerald-100 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="grid h-10 w-10 place-items-center rounded-xl bg-emerald-600 font-bold text-white shadow-sm">
              हि
            </div>
            <div>
              <p className="font-bold leading-none">HisabVani</p>
              <p className="mt-1 text-xs text-slate-500">Awaaz se aasan hisaab</p>
            </div>
          </div>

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
                  <span>{sessionStatus === 'active' ? 'Mic Paused' : 'Shop Closed'}</span>
                </>
              )}
            </button>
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
