import { useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  CheckCircle2,
  HelpCircle,
  Mic,
  MicOff,
  RotateCcw,
  Sparkles,
  Volume2,
  XCircle,
} from 'lucide-react'
import { Card, ErrorBox, money } from '../components/ui'
import { useShopSession } from '../context/ShopSessionContext'

export function Voice() {
  const {
    shop,
    isListening,
    isProcessing,
    isSpeaking,
    audioLevel,
    currentLanguage,
    pendingTxn,
    turns,
    error,
    aiConfigured,
    retryAvailable,
    retryVoiceTurn,
    setLanguage,
    submitTurn,
    resetConversation,
    toggleListening,
  } = useShopSession()

  const [showGuide, setShowGuide] = useState(true)
  const [textInput, setTextInput] = useState('')
  const chatBottomRef = useRef<HTMLDivElement | null>(null)

  // Auto-scroll chat to bottom
  useEffect(() => {
    chatBottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [turns, isProcessing])

  // Pre-configured simulation chips for judges & users
  const initialSampleChips = [
    { label: 'Hindi Sale', text: 'Rajesh ji ko do kilo chawal sau rupaye cash mein diya.', lang: 'Hindi' },
    { label: 'Assamese Sale', text: 'ৰমেশক দুটা চাবোন সত্তৰ টকাত নগদ দিলে।', lang: 'Assamese' },
    { label: 'Bengali Sale', text: 'রাজেশ এসেছিল। তাকে দুই কেজি চাল একশো টাকায় দিলাম। নগদ নিয়েছি।', lang: 'Bengali' },
    { label: 'English Sale', text: 'Sold two packets of salt for forty rupees cash to Ramesh.', lang: 'English' },
    { label: 'Code-Switching (Hinglish)', text: 'Deepak ko two packets biscuits for thirty rupees UPI se becha.', lang: 'auto' },
    { label: 'Clarify Missing Amount', text: 'Rajesh ji ko do kilo chawal becha.', lang: 'Hindi' },
    { label: 'Clarify Payment Method', text: 'Rajesh ji ko do kilo chawal sau rupaye ka diya.', lang: 'Hindi' },
    { label: 'Purchase / Restock', text: 'Bought five packets of tea for 400 rupees cash.', lang: 'English' },
  ]

  const followUpChips = [
    { label: 'Confirm: "Haan, kar do"', text: 'Haan, kar do' },
    { label: 'Amount: "Sau rupaye"', text: 'Sau rupaye' },
    { label: 'Payment: "UPI"', text: 'UPI' },
    { label: 'Payment: "Cash mein"', text: 'Cash' },
    { label: 'Correct: "Nahi, 150 rupaye"', text: 'Nahi, 150 rupaye' },
    { label: 'Repeat: "Dobara batao"', text: 'Dobara batao' },
    { label: 'Reject: "Nahi, cancel karo"', text: 'Nahi, cancel karo' },
    { label: 'Ambiguous: "Shayad baad mein"', text: 'Shayad baad mein' },
  ]

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {/* Top Header & Language Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
              Conversational Bookkeeping
            </span>
            {!aiConfigured && (
              <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
                Rule-Based Simulation Mode
              </span>
            )}
          </div>
          <h1 className="mt-1 text-2xl font-bold">Voice Assistant</h1>
          <p className="text-sm text-slate-500">
            {shop?.name ? `${shop.name} · ` : ''}Hands-free continuous listening with automatic silence detection & spoken confirmations.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <label className="text-xs font-semibold text-slate-600">Language:</label>
          <select
            value={currentLanguage}
            onChange={e => setLanguage(e.target.value)}
            className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-medium outline-none focus:border-emerald-500 shadow-xs"
          >
            <option value="auto">🌐 Auto-detect (Whisper)</option>
            <option value="Hindi">🇮🇳 Hindi (हिन्दी)</option>
            <option value="Assamese">🇮🇳 Assamese (অসমীয়া)</option>
            <option value="Bengali">🇮🇳 Bengali (বাংলা)</option>
            <option value="English">🇬🇧 English</option>
          </select>
          <button
            onClick={resetConversation}
            title="Reset conversation"
            className="rounded-xl border border-slate-200 bg-white p-2 text-slate-500 hover:bg-slate-50"
          >
            <RotateCcw size={16} />
          </button>
        </div>
      </div>

      {error && <ErrorBox message={error} />}
      {retryAvailable && (
        <div role="status" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
          <span>Voice service is rate-limited. This recording has been kept; retry it when ready.</span>
          <button onClick={retryVoiceTurn} disabled={isProcessing} className="rounded-lg bg-amber-700 px-3 py-2 font-semibold text-white disabled:opacity-50">
            Retry voice turn
          </button>
        </div>
      )}

      {/* Guide Card for Judges and Users */}
      {showGuide && (
        <div className="rounded-2xl border border-emerald-200 bg-gradient-to-r from-emerald-50 to-teal-50 p-4">
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-2 font-bold text-emerald-950">
              <Sparkles className="text-emerald-600" size={18} />
              How Conversational Voice Works
            </div>
            <button
              onClick={() => setShowGuide(false)}
              className="text-xs font-semibold text-slate-500 hover:text-slate-800"
            >
              Dismiss
            </button>
          </div>
          <ol className="mt-2 list-inside list-decimal space-y-1 text-xs text-slate-700">
            <li><strong>Step 1:</strong> Speak or click a sample phrase (e.g. <em>&quot;Ramesh ji ko 250 rupaye ka samaan udhaar diya&quot;</em>).</li>
            <li><strong>Step 2:</strong> HisabVani extracts details, looks up the customer/product, and <strong>reads the proposed entry aloud</strong>.</li>
            <li><strong>Step 3:</strong> Confirm with <em>&quot;Haan, kar do&quot;</em>, correct with <em>&quot;Nahi, 200 tha&quot;</em>, or cancel with <em>&quot;Cancel karo&quot;</em>.</li>
            <li><strong>Step 4:</strong> The transaction is only saved to the accounting ledger after unambiguous voice confirmation.</li>
          </ol>
        </div>
      )}

      {/* Active Proposal Card (when awaiting confirmation) */}
      {pendingTxn && (
        <Card className="border-2 border-amber-300 bg-amber-50/50">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-200 pb-3">
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-amber-200 px-2 py-0.5 text-xs font-bold uppercase tracking-wider text-amber-900">
                Awaiting Confirmation
              </span>
              <span className="text-xs text-slate-500">Transaction #{pendingTxn.id}</span>
            </div>
            <span className="text-lg font-bold text-slate-900">
              {pendingTxn.amount != null ? money(pendingTxn.amount) : 'Stock Adjustment'}
            </span>
          </div>

          <div className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            <div>
              <span className="text-xs text-slate-500">Type</span>
              <p className="font-semibold capitalize text-slate-800">{pendingTxn.type.replace('_', ' ')}</p>
            </div>
            <div>
              <span className="text-xs text-slate-500">Customer</span>
              <p className="font-semibold text-slate-800">{pendingTxn.customer_name || 'Walk-in'}</p>
            </div>
            <div>
              <span className="text-xs text-slate-500">Payment</span>
              <p className="font-semibold capitalize text-slate-800">{pendingTxn.payment_method || '—'}</p>
            </div>
            <div>
              <span className="text-xs text-slate-500">Status</span>
              <p className="font-semibold text-amber-700">Pending Review</p>
            </div>
          </div>

          {/* Quick Voice Simulation Buttons for Judges */}
          <div className="mt-4 border-t border-amber-200 pt-3">
            <p className="mb-2 text-xs font-semibold text-slate-600">
              Spoken responses (Voice or click simulation):
            </p>
            <div className="flex flex-wrap gap-2">
              {followUpChips.map(c => (
                <button
                  key={c.label}
                  disabled={isProcessing}
                  onClick={() => submitTurn({ text: c.text })}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-sm transition hover:bg-slate-50 disabled:opacity-50"
                >
                  {c.label}
                </button>
              ))}
            </div>
          </div>
        </Card>
      )}

      {/* Conversation Stream */}
      <Card className="min-h-[280px] max-h-[460px] overflow-y-auto space-y-4 p-4">
        {!turns.length ? (
          <div className="grid min-h-[220px] place-items-center text-center">
            <div>
              <div className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-emerald-50 text-emerald-600">
                <Volume2 size={28} />
              </div>
              <p className="mt-3 font-semibold text-slate-700">Hands-Free Voice Assistant Ready</p>
              <p className="mx-auto mt-1 max-w-sm text-xs text-slate-500">
                Tap the microphone to start continuous listening with auto silence detection, or click any sample below.
              </p>
            </div>
          </div>
        ) : (
          turns.map(turn => (
            <div
              key={turn.id}
              className={`flex flex-col ${turn.speaker === 'shopkeeper' ? 'items-end' : 'items-start'}`}
            >
              <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                <span>{turn.speaker === 'shopkeeper' ? 'Shopkeeper' : 'HisabVani'}</span>
                <span>·</span>
                <span>{turn.timestamp}</span>
              </div>
              <div
                className={`mt-1 max-w-[85%] rounded-2xl p-3.5 text-sm shadow-sm ${
                  turn.speaker === 'shopkeeper'
                    ? 'rounded-tr-none bg-emerald-600 text-white'
                    : 'rounded-tl-none border border-slate-100 bg-slate-50 text-slate-800'
                }`}
              >
                <p className="leading-relaxed">{turn.text}</p>
                {turn.status && (
                  <div className="mt-2 flex items-center gap-1.5 text-xs">
                    {turn.status === 'confirmed' && (
                      <span className="flex items-center gap-1 font-semibold text-emerald-700">
                        <CheckCircle2 size={14} /> Confirmed & Saved
                      </span>
                    )}
                    {turn.status === 'rejected' && (
                      <span className="flex items-center gap-1 font-semibold text-red-600">
                        <XCircle size={14} /> Cancelled
                      </span>
                    )}
                    {turn.status === 'awaiting_confirmation' && (
                      <span className="flex items-center gap-1 font-semibold text-amber-700">
                        <HelpCircle size={14} /> Awaiting Voice Confirmation
                      </span>
                    )}
                    {turn.status === 'needs_clarification' && (
                      <span className="flex items-center gap-1 font-semibold text-blue-700">
                        <AlertCircle size={14} /> Clarification Needed
                      </span>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))
        )}

        {isProcessing && (
          <div className="flex items-center gap-2 text-xs font-semibold text-emerald-700">
            <span className="h-2 w-2 animate-ping rounded-full bg-emerald-600" />
            HisabVani is analyzing audio…
          </div>
        )}
        <div ref={chatBottomRef} />
      </Card>

      {/* Continuous Listening & Audio Level Visualization */}
      <Card className="text-center">
        <div className="flex flex-col items-center justify-center">
          <div
            className={`relative grid h-24 w-24 place-items-center rounded-full transition-all cursor-pointer ${
              isListening
                ? 'animate-pulse bg-red-100 text-red-600 ring-8 ring-red-50'
                : isProcessing
                ? 'bg-amber-100 text-amber-700'
                : 'bg-emerald-100 text-emerald-700 hover:bg-emerald-200'
            }`}
            onClick={toggleListening}
          >
            {isListening ? <Mic size={36} /> : <MicOff size={36} />}
          </div>

          <h2 className="mt-4 text-lg font-bold text-slate-800">
            {isListening
              ? 'Continuous Listening Active · Speak naturally anytime'
              : isProcessing
              ? 'Processing speech…'
              : isSpeaking
              ? 'HisabVani is speaking…'
              : 'Microphone Paused · Tap to Start Listening'}
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            {isListening
              ? 'Automatic silence detection will slice and process your utterance when you pause'
              : 'Tap above to start continuous hands-free listening throughout your shop session'}
          </p>

          {/* Audio Visualizer Level Bar */}
          {isListening && (
            <div className="mt-3 flex items-center gap-2">
              <span className="text-xs font-semibold text-slate-500">Mic Level:</span>
              <div className="h-3 w-36 overflow-hidden rounded-full bg-slate-100">
                <div
                  className="h-full bg-emerald-600 transition-all duration-75"
                  style={{ width: `${Math.min(100, audioLevel)}%` }}
                />
              </div>
              <span className="text-xs text-slate-400">{audioLevel}%</span>
            </div>
          )}

          <div className="mt-4 flex gap-3">
            <button
              onClick={toggleListening}
              className={`rounded-xl px-5 py-2.5 text-sm font-semibold shadow-sm transition ${
                isListening
                  ? 'bg-red-600 text-white hover:bg-red-700'
                  : 'bg-emerald-600 text-white hover:bg-emerald-700'
              }`}
            >
              {isListening ? (
                <>
                  <MicOff className="mr-1.5 inline" size={16} /> Stop Listening
                </>
              ) : (
                <>
                  <Mic className="mr-1.5 inline" size={16} /> Start Continuous Listening
                </>
              )}
            </button>
          </div>
        </div>

        {/* Text Input Simulation for Judges without microphone */}
        <div className="mt-6 border-t border-slate-100 pt-4">
          <form
            onSubmit={e => {
              e.preventDefault()
              if (!textInput.trim()) return
              submitTurn({ text: textInput })
              setTextInput('')
            }}
            className="flex gap-2"
          >
            <input
              value={textInput}
              onChange={e => setTextInput(e.target.value)}
              placeholder="Or type a simulated spoken phrase here..."
              className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-emerald-500"
            />
            <button
              type="submit"
              disabled={isProcessing || !textInput.trim()}
              className="rounded-xl bg-slate-800 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-900 disabled:opacity-50"
            >
              Send
            </button>
          </form>
        </div>

        {/* Quick Sample Test Phrases for Judges */}
        <div className="mt-4 text-left">
          <p className="text-xs font-semibold text-slate-500">Quick Test Phrases (Click to simulate speech):</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {initialSampleChips.map(c => (
              <button
                key={c.label}
                disabled={isProcessing}
                onClick={() => {
                  setLanguage(c.lang)
                  submitTurn({ text: c.text })
                }}
                className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-100 disabled:opacity-50"
              >
                <span className="font-semibold text-emerald-800">{c.label}:</span> &ldquo;{c.text}&rdquo;
              </button>
            ))}
          </div>
        </div>
      </Card>
    </div>
  )
}
