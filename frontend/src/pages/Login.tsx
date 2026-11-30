import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  CheckCircle2,
  Globe,
  ShieldCheck,
  Sparkles,
  Store,
} from 'lucide-react'
import { Logo } from '../components/Logo'
import { useShopSession } from '../context/ShopSessionContext'

export function Login() {
  const navigate = useNavigate()
  const { shop, shopLoading, shopError, refreshShopAndSession, setLanguage } = useShopSession()

  const shopkeepers = [
    {
      id: 1,
      name: 'Ramesh Kumar',
      shopName: shop?.name || 'Ramesh General Store',
      role: 'Shop Owner (দোকানী / दुकानदार)',
      primaryLang: 'Hindi',
      badge: 'Active Store',
      avatarColor: 'from-teal-600 to-emerald-700',
    },
    {
      id: 2,
      name: 'Pranab Bordoloi',
      shopName: 'Bordoloi Kirana & Tea',
      role: 'Assam Partner Store',
      primaryLang: 'Assamese',
      badge: 'অসমীয়া',
      avatarColor: 'from-emerald-600 to-green-700',
    },
    {
      id: 3,
      name: 'Subhashish Ghosh',
      shopName: 'Kolkata Variety Store',
      role: 'Bengal Grocery',
      primaryLang: 'Bengali',
      badge: 'বাংলা',
      avatarColor: 'from-cyan-600 to-teal-700',
    },
  ]

  const [selectedShopkeeperId, setSelectedShopkeeperId] = useState(shopkeepers[0].id)
  const [pin, setPin] = useState('1234')
  const selectedShopkeeper = shopkeepers.find(sk => sk.id === selectedShopkeeperId) || shopkeepers[0]

  const handleSignIn = () => {
    setLanguage(selectedShopkeeper.primaryLang)
    navigate('/')
  }

  return (
    <div className="min-h-screen bg-stone-50 flex flex-col justify-between p-4 sm:p-6 md:p-8">
      {/* Top Navbar */}
      <header className="max-w-6xl mx-auto w-full flex items-center justify-between py-2">
        <Logo size="md" variant="full" />
        <div className="flex items-center gap-2 text-xs font-semibold text-teal-800 bg-teal-50 border border-teal-200 px-3 py-1.5 rounded-full">
          <Globe size={14} className="text-teal-600" />
          <span>4 Languages Supported</span>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="max-w-4xl mx-auto w-full grid md:grid-cols-12 gap-8 items-center py-6">
        {/* Left Column: Brand Story & Voice Ledger Feature */}
        <div className="md:col-span-6 space-y-6">
          <div className="inline-flex items-center gap-2 rounded-full bg-emerald-100 text-emerald-800 px-3 py-1 text-xs font-bold">
            <Sparkles size={14} />
            <span>AI Voice Accounting for Bharat</span>
          </div>

          <h1 className="text-3xl sm:text-4xl font-black text-slate-900 tracking-tight leading-tight">
            Bolkar Khata Chalayein, <br />
            <span className="text-teal-700">Digital Bahi-Khata</span> Banayein.
          </h1>

          <p className="text-slate-600 leading-relaxed text-sm sm:text-base">
            HisabVani understands your natural shop talk in <strong>Hindi, Assamese, Bengali, and English</strong>.
            Record udhaar, cash sales, purchases and stock simply by speaking naturally.
          </p>

          {/* Value Props */}
          <div className="space-y-3 pt-2">
            {[
              { title: 'Zero Typing Required', desc: 'Speak in full sentences or quick fragments with code-switching.' },
              { title: 'Automatic Khata Updates', desc: 'Customer balances and inventory automatically reconciled.' },
              { title: 'Always Confirms Before Saving', desc: 'No accidental ledger entries. Read-back confirmations ensure 100% accuracy.' },
            ].map((prop, i) => (
              <div key={i} className="flex items-start gap-3 bg-white/80 border border-emerald-100/80 rounded-xl p-3 shadow-xs">
                <CheckCircle2 size={18} className="text-emerald-600 shrink-0 mt-0.5" />
                <div>
                  <h4 className="text-sm font-bold text-slate-800">{prop.title}</h4>
                  <p className="text-xs text-slate-500">{prop.desc}</p>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Right Column: Shopkeeper Profile Selector Card */}
        <div className="md:col-span-6">
          {shopLoading && <p className="mb-2 text-center text-xs text-slate-500" role="status">Loading current shop profile…</p>}
          {shopError && <div className="mb-2"><div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700" role="alert">{shopError}<button onClick={() => { void refreshShopAndSession() }} className="ml-2 underline">Retry</button></div></div>}
          <div className="bg-white border border-teal-100 rounded-3xl p-6 sm:p-8 shadow-xl relative overflow-hidden">
            {/* Top decorative accent */}
            <div className="absolute top-0 left-0 right-0 h-2 bg-gradient-to-r from-teal-600 via-emerald-500 to-teal-700" />

            <div className="text-center space-y-2 mb-6">
              <div className="flex justify-center mb-1">
                <Logo size="lg" variant="icon" />
              </div>
              <h2 className="text-xl font-black text-slate-900">Dukaan Chunav (दुकानदार लॉगिन)</h2>
              <p className="text-xs text-slate-500">Select your store profile to open today's ledger session</p>
            </div>

            {/* Profile Selection List */}
            <div className="space-y-3 mb-6">
              {shopkeepers.map(sk => {
                const isSelected = selectedShopkeeperId === sk.id
                return (
                  <button
                    key={sk.id}
                    onClick={() => setSelectedShopkeeperId(sk.id)}
                    className={`w-full flex items-center justify-between p-3.5 rounded-2xl border text-left transition ${
                      isSelected
                        ? 'border-teal-600 bg-teal-50/70 shadow-sm ring-1 ring-teal-600'
                        : 'border-slate-200 hover:border-teal-200 hover:bg-stone-50'
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <div
                        className={`h-10 w-10 rounded-xl bg-gradient-to-br ${sk.avatarColor} text-white flex items-center justify-center font-bold text-sm shadow-sm`}
                      >
                        {sk.name.slice(0, 2).toUpperCase()}
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <p className="font-bold text-sm text-slate-900">{sk.name}</p>
                          <span className="text-[10px] bg-white border border-slate-200 font-semibold text-slate-600 px-1.5 py-0.5 rounded-md">
                            {sk.badge}
                          </span>
                        </div>
                        <p className="text-xs text-slate-500 flex items-center gap-1 mt-0.5">
                          <Store size={12} /> {sk.shopName}
                        </p>
                      </div>
                    </div>
                    {isSelected && (
                      <div className="h-6 w-6 rounded-full bg-teal-600 text-white flex items-center justify-center">
                        <CheckCircle2 size={16} />
                      </div>
                    )}
                  </button>
                )
              })}
            </div>

            {/* Quick PIN / Sign-In Button */}
            <div className="space-y-4">
              <div className="space-y-1.5 px-1">
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span className="flex items-center gap-1"><ShieldCheck size={14} className="text-emerald-600" /> Store Access PIN:</span>
                  <span className="text-[10px] text-teal-600 font-semibold cursor-pointer" onClick={() => setPin('1234')}>Auto-fill demo PIN</span>
                </div>
                <input
                  type="password"
                  maxLength={4}
                  value={pin}
                  onChange={e => setPin(e.target.value)}
                  className="w-full text-center tracking-widest font-mono text-lg py-2 border border-slate-200 rounded-xl bg-slate-50 focus:bg-white focus:border-teal-500 outline-none"
                  placeholder="••••"
                />
              </div>

              <button
                onClick={handleSignIn}
                className="w-full flex items-center justify-center gap-2 bg-gradient-to-r from-teal-700 to-emerald-700 hover:from-teal-800 hover:to-emerald-800 text-white font-bold py-3.5 px-4 rounded-xl shadow-md transition transform active:scale-98"
              >
                <span>Dukaan Kholein (Open Store)</span>
                <ArrowRight size={18} />
              </button>
            </div>
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="max-w-4xl mx-auto w-full text-center py-4 border-t border-slate-200 text-xs text-slate-400">
        <p>HisabVani — Multilingual Voice Bookkeeping for Kirana Stores. Made for Indian Shopkeepers.</p>
      </footer>
    </div>
  )
}

export default Login
