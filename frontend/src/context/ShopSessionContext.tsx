import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { api } from '../services/api'
import type { ConversationalTurnResponse, Session, Shop, Transaction } from '../types/api'

export interface Turn {
  id: string
  speaker: 'shopkeeper' | 'hisabvani'
  text: string
  intent?: string
  status?: string
  timestamp: string
}

interface ShopSessionContextType {
  shop: Shop | null
  shopLoading: boolean
  shopError: string
  session: Session | null
  sessionStatus: 'loading' | 'active' | 'paused' | 'ended'
  sessionError: string
  isListening: boolean
  isProcessing: boolean
  isSpeaking: boolean
  audioLevel: number // 0-100 for visualizer
  currentLanguage: string
  pendingTxn: Transaction | null
  turns: Turn[]
  error: string
  aiConfigured: boolean
  startShop: () => Promise<void>
  pauseShop: () => Promise<void>
  resumeShop: () => Promise<void>
  endShop: () => Promise<void>
  toggleListening: () => void
  setLanguage: (lang: string) => void
  submitTurn: (opts: { audio?: Blob; text?: string }) => Promise<void>
  resetConversation: () => void
  clearError: () => void
  retryAvailable: boolean
  retryVoiceTurn: () => void
  refreshShopAndSession: () => Promise<void>
}

const ShopSessionContext = createContext<ShopSessionContextType | null>(null)

export function ShopSessionProvider({ children }: { children: React.ReactNode }) {
  const [shop, setShop] = useState<Shop | null>(null)
  const [shopLoading, setShopLoading] = useState(true)
  const [shopError, setShopError] = useState('')
  const [session, setSession] = useState<Session | null>(null)
  const [sessionStatus, setSessionStatus] = useState<'loading' | 'active' | 'paused' | 'ended'>('loading')
  const [sessionError, setSessionError] = useState('')
  const [isListening, setIsListening] = useState<boolean>(false)
  const [isProcessing, setIsProcessing] = useState<boolean>(false)
  const [isSpeaking, setIsSpeaking] = useState<boolean>(false)
  const [audioLevel, setAudioLevel] = useState<number>(0)
  const [currentLanguage, setCurrentLanguage] = useState<string>('Hindi')
  const [pendingTxn, setPendingTxn] = useState<Transaction | null>(null)
  const [turns, setTurns] = useState<Turn[]>([])
  const [error, setError] = useState<string>('')
  const [aiConfigured, setAiConfigured] = useState<boolean>(true)
  const [retryAvailable, setRetryAvailable] = useState(false)

  // Web Audio & VAD references
  const audioContextRef = useRef<AudioContext | null>(null)
  const analyserRef = useRef<AnalyserNode | null>(null)
  const micStreamRef = useRef<MediaStream | null>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const audioChunksRef = useRef<Blob[]>([])
  const vadIntervalRef = useRef<number | null>(null)

  // VAD state trackers
  const isSpeakingUtteranceRef = useRef<boolean>(false) // TTS talking
  const silenceStartRef = useRef<number | null>(null)
  const hasVoiceActivityRef = useRef<boolean>(false)
  const shouldProcessSliceRef = useRef<boolean>(false)
  const isListeningRef = useRef<boolean>(false)
  const pendingTxnRef = useRef<Transaction | null>(null)
  const currentLanguageRef = useRef<string>('Hindi')
  const shopRequestIdRef = useRef(0)
  const sessionRequestIdRef = useRef(0)

  // Single-owner restart refs
  const isProcessingRef = useRef<boolean>(false)        // true while backend round-trip is in flight
  const retryTurnRef = useRef<{ audio?: Blob; text?: string } | null>(null)
  const retryPendingRef = useRef(false)
  const activeUtterancesRef = useRef<SpeechSynthesisUtterance[]>([]) // keep utterances alive (prevents GC drop)
  const stopReasonRef = useRef<'vad_turn' | 'tts_suppress' | 'user_stop' | null>(null)
  const ttsGenerationRef = useRef(0) // prevents a cancelled utterance restarting the recorder mid-response

  isSpeakingUtteranceRef.current = isSpeaking
  isListeningRef.current = isListening
  pendingTxnRef.current = pendingTxn
  currentLanguageRef.current = currentLanguage

  // Load shop & session on start
  const refreshShopAndSession = useCallback(async () => {
    const shopRequestId = ++shopRequestIdRef.current
    const sessionRequestId = ++sessionRequestIdRef.current
    setShopLoading(true)
    setShopError('')
    setSessionError('')

    const shopRequest = api.shop().then(s => {
      if (shopRequestId !== shopRequestIdRef.current) return
      setShop(s)
      if (s.preferred_language) setCurrentLanguage(s.preferred_language)
    }).catch((error: Error) => {
      if (shopRequestId === shopRequestIdRef.current) setShopError(error.message)
    }).finally(() => {
      if (shopRequestId === shopRequestIdRef.current) setShopLoading(false)
    })

    const sessionRequest = api.currentSession().then(sess => {
      if (sessionRequestId !== sessionRequestIdRef.current) return
      setSession(sess)
      setSessionStatus(sess?.status ?? 'ended')
    }).catch((error: Error) => {
      if (sessionRequestId === sessionRequestIdRef.current) setSessionError(error.message)
    })
    await Promise.all([shopRequest, sessionRequest])
  }, [])

  useEffect(() => {
    refreshShopAndSession()
  }, [refreshShopAndSession])

  // ─── Single-owner MediaRecorder restart ──────────────────────────────────
  // This is the ONLY place that calls mediaRecorderRef.current.start().
  // speakText and recorder.onstop must call this instead of calling .start() directly.
  const checkAndResumeCapture = () => {
    if (
      isListeningRef.current &&
      !isSpeakingUtteranceRef.current &&
      !isProcessingRef.current &&
      !retryPendingRef.current &&
      mediaRecorderRef.current &&
      mediaRecorderRef.current.state === 'inactive'
    ) {
      audioChunksRef.current = []
      hasVoiceActivityRef.current = false
      silenceStartRef.current = null
      shouldProcessSliceRef.current = false
      stopReasonRef.current = null
      try {
        mediaRecorderRef.current.start()
      } catch {
        // stream may have been torn down during stop
      }
    }
  }

  // Browser TTS implementation
  const speakText = useCallback((text: string, langName: string) => {
    if (!('speechSynthesis' in window)) return
    const generation = ++ttsGenerationRef.current
    window.speechSynthesis.cancel()

    const utterance = new SpeechSynthesisUtterance(text)
    const voices = window.speechSynthesis.getVoices()
    const l = langName.toLowerCase()

    let targetCode = 'hi-IN'
    if (l.includes('bengali') || l.includes('bangla')) targetCode = 'bn-IN'
    else if (l.includes('assamese') || l.includes('asamiya')) targetCode = 'as-IN'
    else if (l.includes('english')) targetCode = 'en-IN'

    const matchedVoice =
      voices.find(v => v.lang.toLowerCase().replace('_', '-').startsWith(targetCode.toLowerCase())) ||
      voices.find(v => v.lang.toLowerCase().startsWith('hi') || v.lang.toLowerCase().startsWith('en'))

    if (matchedVoice) {
      utterance.voice = matchedVoice
    }
    utterance.rate = 0.95

    // Keep utterance alive so the browser does not GC it before onend fires
    activeUtterancesRef.current.push(utterance)

    // Backup timer: if onend never fires within 10 s, clean up anyway
    const backupTimer = window.setTimeout(() => {
      if (generation !== ttsGenerationRef.current) return
      isSpeakingUtteranceRef.current = false
      setIsSpeaking(false)
      activeUtterancesRef.current = activeUtterancesRef.current.filter(u => u !== utterance)
      checkAndResumeCapture()
    }, 10_000)

    utterance.onstart = () => {
      if (generation !== ttsGenerationRef.current) return
      isSpeakingUtteranceRef.current = true
      setIsSpeaking(true)
      // Suppress recorder so TTS output is not submitted as a shopkeeper turn
      if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
        stopReasonRef.current = 'tts_suppress'
        shouldProcessSliceRef.current = false
        mediaRecorderRef.current.stop()
      }
    }
    utterance.onend = () => {
      window.clearTimeout(backupTimer)
      activeUtterancesRef.current = activeUtterancesRef.current.filter(u => u !== utterance)
      if (generation !== ttsGenerationRef.current) return
      isSpeakingUtteranceRef.current = false
      setIsSpeaking(false)
      // Delegate restart to the single owner after a brief delay so the recorder
      // onstop (from the tts_suppress stop above) finishes first
      setTimeout(checkAndResumeCapture, 300)
    }
    utterance.onerror = () => {
      window.clearTimeout(backupTimer)
      activeUtterancesRef.current = activeUtterancesRef.current.filter(u => u !== utterance)
      if (generation !== ttsGenerationRef.current) return
      isSpeakingUtteranceRef.current = false
      setIsSpeaking(false)
      setTimeout(checkAndResumeCapture, 300)
    }

    try {
      window.speechSynthesis.speak(utterance)
    } catch {
      window.clearTimeout(backupTimer)
      if (generation === ttsGenerationRef.current) isSpeakingUtteranceRef.current = false
      setIsSpeaking(false)
      activeUtterancesRef.current = activeUtterancesRef.current.filter(u => u !== utterance)
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Process turn result
  const handleTurnResult = useCallback((res: ConversationalTurnResponse) => {
    setAiConfigured(res.ai_configured)
    const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
    const newTurns: Turn[] = []

    if (res.transcript) {
      newTurns.push({
        id: `u-${Date.now()}`,
        speaker: 'shopkeeper',
        text: res.transcript,
        intent: res.intent,
        timestamp: now,
      })
    }

    if (res.prompt_message) {
      newTurns.push({
        id: `h-${Date.now() + 1}`,
        speaker: 'hisabvani',
        text: res.prompt_message,
        status: res.status,
        timestamp: now,
      })
    }

    setTurns(prev => [...prev, ...newTurns])

    if (res.status === 'confirmed' || res.status === 'rejected') {
      setPendingTxn(null)
    } else if (res.transaction) {
      setPendingTxn(res.transaction)
    }

    // Khata may remain mounted in a browser history view. Notify it only
    // after the backend has confirmed the transaction (and any new customer)
    // was committed, so its next fetch cannot show a stale customer list.
    if (res.status === 'confirmed' && res.transaction?.customer_id) {
      window.dispatchEvent(new CustomEvent('hisabvani:customers-changed'))
    }

    // Rate-limit feedback is shown in the UI. Speaking it would risk capturing
    // the assistant audio and would make a transient provider error sound final.
    if (res.status === 'retryable_error') return

    // Spoken confirmation
    if (res.prompt_message && (shop?.spoken_confirmations !== false)) {
      speakText(res.prompt_message, res.language || currentLanguageRef.current)
    }
  }, [shop?.spoken_confirmations, speakText])

  // Submit audio or text — the ONLY place that calls the backend voice API
  const submitTurn = useCallback(async (opts: { audio?: Blob; text?: string }) => {
    // Never queue stale audio behind an in-flight turn. It can be replayed
    // explicitly if the service returns a retryable response.
    if (isProcessingRef.current) {
      setError('A voice turn is still processing. Please wait for its response.')
      return
    }
    isProcessingRef.current = true
    setError('')
    setIsProcessing(true)
    try {
      const res = await api.conversationalVoiceTurn({
        audio: opts.audio,
        text: opts.text,
        pending_transaction_id: pendingTxnRef.current?.status === 'pending' ? pendingTxnRef.current.id : undefined,
        language: currentLanguageRef.current,
        session_id: session?.id,
      })
      handleTurnResult(res)
      if (res.status === 'retryable_error') {
        // Extraction already has a usable transcript. Retry only the LLM call
        // so a provider 429 does not immediately consume another Whisper call.
        retryTurnRef.current = res.retry_operation === 'extraction' && res.transcript
          ? { text: res.transcript }
          : opts
        retryPendingRef.current = true
        setRetryAvailable(true)
      } else {
        retryTurnRef.current = null
        retryPendingRef.current = false
        setRetryAvailable(false)
      }
    } catch (err) {
      setError((err as Error).message)
    } finally {
      isProcessingRef.current = false
      setIsProcessing(false)
      checkAndResumeCapture()
    }
  }, [handleTurnResult, session?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const retryVoiceTurn = useCallback(() => {
    const failedTurn = retryTurnRef.current
    if (!failedTurn || isProcessingRef.current) return
    retryTurnRef.current = null
    retryPendingRef.current = false
    setRetryAvailable(false)
    void submitTurn(failedTurn)
  }, [submitTurn])

  // Setup Continuous Web Audio VAD
  const startContinuousListening = async () => {
    if (isListeningRef.current || isProcessingRef.current || isSpeakingUtteranceRef.current) return
    setError('')
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      })
      micStreamRef.current = stream

      const audioCtx = new (window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext)()
      audioContextRef.current = audioCtx

      const source = audioCtx.createMediaStreamSource(stream)
      const analyser = audioCtx.createAnalyser()
      analyser.fftSize = 512
      source.connect(analyser)
      analyserRef.current = analyser

      const mimeType = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : undefined
      const recorder = new MediaRecorder(stream, { mimeType })
      mediaRecorderRef.current = recorder
      audioChunksRef.current = []

      recorder.ondataavailable = e => {
        if (e.data.size > 0) {
          audioChunksRef.current.push(e.data)
        }
      }

      recorder.onstop = async () => {
        const reason = stopReasonRef.current
        const blob = new Blob(audioChunksRef.current, { type: recorder.mimeType || 'audio/webm' })
        audioChunksRef.current = []
        shouldProcessSliceRef.current = false

        // Only submit the audio when VAD detected a real speech turn — not when
        // TTS suppression or user-stop triggered the recorder.stop()
        // Very short spoken replies ("UPI", "haan", "cash") can produce a
        // valid WebM smaller than an arbitrary byte threshold. VAD already
        // established that this was speech, so upload every non-empty slice.
        if (reason === 'vad_turn' && blob.size > 0) {
          // submitTurn will call checkAndResumeCapture when finished
          await submitTurn({ audio: blob })
        } else {
          // For tts_suppress: TTS onend will call checkAndResumeCapture after 300 ms.
          // For user_stop: session is ending, nothing to restart.
          // For null (edge case): try to resume if appropriate.
          if (reason !== 'user_stop') {
            // Let TTS onend handle restart; only resume immediately if not speaking
            if (!isSpeakingUtteranceRef.current) {
              checkAndResumeCapture()
            }
          }
        }
      }

      recorder.start()
      isListeningRef.current = true
      setIsListening(true)

      // Start VAD monitoring loop
      const buffer = new Uint8Array(analyser.frequencyBinCount)
      const silenceThreshold = 14 // volume threshold
      const silenceDurationNeeded = 1200 // 1.2s silence to finalize turn

      vadIntervalRef.current = window.setInterval(() => {
        if (!analyserRef.current) return
        analyserRef.current.getByteFrequencyData(buffer)

        let sum = 0
        for (let i = 0; i < buffer.length; i++) {
          sum += buffer[i]
        }
        const avg = sum / buffer.length
        setAudioLevel(Math.min(100, Math.round(avg * 2.5)))

        // Do not process silence during TTS speech synthesis output
        if (isSpeakingUtteranceRef.current) {
          silenceStartRef.current = null
          return
        }

        const now = Date.now()
        if (avg > silenceThreshold) {
          hasVoiceActivityRef.current = true
          silenceStartRef.current = null
        } else {
          // Silent right now
          if (hasVoiceActivityRef.current) {
            if (!silenceStartRef.current) {
              silenceStartRef.current = now
            } else if (now - silenceStartRef.current > silenceDurationNeeded) {
              // Silence detected after utterance! Finalize and slice recording
              hasVoiceActivityRef.current = false
              silenceStartRef.current = null
              shouldProcessSliceRef.current = true
              if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
                stopReasonRef.current = 'vad_turn'
                mediaRecorderRef.current.stop()
              }
            }
          }
        }
      }, 100)
    } catch {
      setError('Microphone access was denied or not available.')
      setIsListening(false)
      isListeningRef.current = false
    }
  }

  const stopContinuousListening = () => {
    if (vadIntervalRef.current) {
      clearInterval(vadIntervalRef.current)
      vadIntervalRef.current = null
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
        stopReasonRef.current = 'user_stop'
        mediaRecorderRef.current.stop()
      } catch {
        // Ignore
      }
    }
    if (micStreamRef.current) {
      micStreamRef.current.getTracks().forEach(t => t.stop())
      micStreamRef.current = null
    }
    if (audioContextRef.current && audioContextRef.current.state !== 'closed') {
      audioContextRef.current.close().catch(() => {})
      audioContextRef.current = null
    }
    setIsListening(false)
    isListeningRef.current = false
    setAudioLevel(0)
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
  }

  // Session state controllers
  const startShop = async () => {
    try {
      const s = await api.startSession()
      setSession(s)
      setSessionStatus('active')
      setSessionError('')
      await startContinuousListening()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const pauseShop = async () => {
    if (!session) return
    try {
      const s = await api.pause(session.id)
      setSession(s)
      setSessionStatus('paused')
      setSessionError('')
      stopContinuousListening()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const resumeShop = async () => {
    if (!session) return
    try {
      const s = await api.resume(session.id)
      setSession(s)
      setSessionStatus('active')
      setSessionError('')
      await startContinuousListening()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const endShop = async () => {
    if (!session) return
    try {
      const s = await api.end(session.id)
      setSession(s)
      setSessionStatus('ended')
      setSessionError('')
      stopContinuousListening()
      setPendingTxn(null)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const toggleListening = () => {
    if (isListening) {
      stopContinuousListening()
    } else {
      startContinuousListening()
    }
  }

  const resetConversation = () => {
    retryTurnRef.current = null
    retryPendingRef.current = false
    setRetryAvailable(false)
    setPendingTxn(null)
    setTurns([])
    setError('')
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
  }

  return (
    <ShopSessionContext.Provider
      value={{
        shop,
        shopLoading,
        shopError,
        session,
        sessionStatus,
        sessionError,
        isListening,
        isProcessing,
        isSpeaking,
        audioLevel,
        currentLanguage,
        pendingTxn,
        turns,
        error,
        aiConfigured,
        startShop,
        pauseShop,
        resumeShop,
        endShop,
        toggleListening,
        setLanguage: (lang: string) => {
          setCurrentLanguage(lang)
          if (shop) {
            api.updateShop({ preferred_language: lang }).catch(() => {})
          }
        },
        submitTurn,
        resetConversation,
        clearError: () => setError(''),
        retryAvailable,
        retryVoiceTurn,
        refreshShopAndSession,
      }}
    >
      {children}
    </ShopSessionContext.Provider>
  )
}

export function useShopSession() {
  const ctx = useContext(ShopSessionContext)
  if (!ctx) {
    throw new Error('useShopSession must be used within a ShopSessionProvider')
  }
  return ctx
}
