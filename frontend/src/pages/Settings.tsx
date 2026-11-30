import { useEffect, useState } from 'react'
import { Volume2, AlertTriangle, Store, ShieldCheck, Check } from 'lucide-react'
import { api } from '../services/api'
import { Card, ErrorBox, Loading, button, input } from '../components/ui'
import type { Shop } from '../types/api'
import { useShopSession } from '../context/ShopSessionContext'

export function Settings() {
  const [shop, setShop] = useState<Shop | null>(null)
  const { shop: sharedShop, shopLoading, shopError, refreshShopAndSession } = useShopSession()
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)

  useEffect(() => {
    if (sharedShop) setShop(sharedShop)
  }, [sharedShop])

  async function save(e: React.FormEvent) {
    e.preventDefault()
    if (!shop) return
    setIsSubmitting(true)
    setError('')
    try {
      const updated = await api.updateShop({
        name: shop.name,
        preferred_language: shop.preferred_language,
        low_stock_threshold: Number(shop.low_stock_threshold),
        spoken_confirmations: shop.spoken_confirmations,
      })
      setShop(updated)
      await refreshShopAndSession()
      setSaved(true)
      setTimeout(() => setSaved(false), 3000)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setIsSubmitting(false)
    }
  }

  if (!shop && shopLoading) return <Loading />
  if (!shop) return <ErrorBox message={shopError || 'Shop settings could not be loaded.'} retry={() => { void refreshShopAndSession() }} />

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <p className="text-sm font-semibold uppercase tracking-wider text-emerald-700">Preferences</p>
        <h1 className="text-2xl font-bold text-slate-900">Shop Settings</h1>
      </div>

      {error && <ErrorBox message={error} />}

      <form onSubmit={save} className="space-y-6">
        <Card>
          <div className="flex items-center gap-2 border-b border-slate-100 pb-3 mb-4">
            <Store className="text-emerald-700" size={20} />
            <h2 className="text-lg font-bold text-slate-800">Shop Profile</h2>
          </div>

          <div className="space-y-4">
            <div>
              <label className="block text-sm font-semibold text-slate-700">
                Shop name
              </label>
              <input
                type="text"
                className={`${input} mt-1`}
                value={shop.name}
                onChange={e => setShop({ ...shop, name: e.target.value })}
                required
              />
            </div>

            <div>
              <label className="block text-sm font-semibold text-slate-700">
                Preferred spoken language
              </label>
              <select
                className={`${input} mt-1`}
                value={shop.preferred_language}
                onChange={e => setShop({ ...shop, preferred_language: e.target.value })}
              >
                {['Hindi', 'Bengali', 'Assamese', 'English'].map(lang => (
                  <option key={lang} value={lang}>{lang}</option>
                ))}
              </select>
              <p className="mt-1 text-xs text-slate-500">
                Determines AI speech synthesis accent, audio transcription hints, and conversational confirmations.
              </p>
            </div>

            <div>
              <label className="block text-sm font-semibold text-slate-700">
                Currency
              </label>
              <input
                type="text"
                disabled
                value="Indian Rupee (INR ₹)"
                className={`${input} mt-1 bg-slate-50 text-slate-500 cursor-not-allowed`}
              />
            </div>
          </div>
        </Card>

        <Card>
          <div className="flex items-center gap-2 border-b border-slate-100 pb-3 mb-4">
            <AlertTriangle className="text-amber-600" size={20} />
            <h2 className="text-lg font-bold text-slate-800">Inventory Alerts</h2>
          </div>

          <div>
            <label className="block text-sm font-semibold text-slate-700">
              Low stock warning threshold
            </label>
            <div className="mt-1 flex items-center gap-3">
              <input
                type="number"
                min="1"
                max="1000"
                className={`${input} max-w-[140px]`}
                value={shop.low_stock_threshold ?? 5}
                onChange={e => setShop({ ...shop, low_stock_threshold: Math.max(1, parseInt(e.target.value) || 1) })}
              />
              <span className="text-sm text-slate-600">units or pieces</span>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Products with stock at or below this count will trigger inventory warnings on the dashboard and reports.
            </p>
          </div>
        </Card>

        <Card>
          <div className="flex items-center gap-2 border-b border-slate-100 pb-3 mb-4">
            <Volume2 className="text-emerald-700" size={20} />
            <h2 className="text-lg font-bold text-slate-800">Voice & Speech Confirmations</h2>
          </div>

          <label className="flex items-start gap-3 cursor-pointer">
            <input
              type="checkbox"
              className="mt-1 h-5 w-5 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
              checked={shop.spoken_confirmations}
              onChange={e => setShop({ ...shop, spoken_confirmations: e.target.checked })}
            />
            <div>
              <span className="font-semibold text-slate-800 text-sm">
                Enable spoken audio confirmations (TTS)
              </span>
              <p className="text-xs text-slate-500 mt-0.5">
                When enabled, HisabVani will speak responses aloud in your preferred language after parsing transactions or asking for clarifications.
              </p>
            </div>
          </label>
        </Card>

        <div className="flex items-center gap-3">
          <button type="submit" disabled={isSubmitting} className={button}>
            {isSubmitting ? 'Saving...' : 'Save settings'}
          </button>
          {saved && (
            <span className="inline-flex items-center text-sm font-semibold text-emerald-700">
              <Check size={16} className="mr-1" /> Settings updated successfully
            </span>
          )}
        </div>
      </form>

      <Card>
        <div className="flex items-center gap-2 border-b border-slate-100 pb-3 mb-3">
          <ShieldCheck className="text-slate-700" size={18} />
          <h2 className="font-bold text-slate-800">Privacy & Architecture</h2>
        </div>
        <p className="text-sm text-slate-600 leading-relaxed">
          Microphone access is only active when a shop session is started and listening mode is on. Audio clips are captured in real-time, processed for transcription, and immediately cleared.
        </p>
        <p className="mt-3 text-sm text-slate-600 leading-relaxed">
          AI reasoning runs securely server-side using Groq LLM inference. Your API keys are kept strictly on the backend environment.
        </p>
      </Card>
    </div>
  )
}
