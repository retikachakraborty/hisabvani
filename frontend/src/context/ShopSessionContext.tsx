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
  session: Session | null
  sessionStatus: 'active' | 'paused' | 'ended'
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
  refreshShopAndSession: () => Promise<void>
}

const ShopSessionContext = createContext<ShopSessionContextType | null>(null)

export function ShopSessionProvider({ children }: { children: React.ReactNode }) {
  const [shop, setShop] = useState<Shop | null>(null)
  const [session, setSession] = useState<Session | null>(null)
  const [sessionStatus, setSessionStatus] = useState<'active' | 'paused' | 'ended'>('ended')
  const [isListening, setIsListening] = useState<boolean>(false)
  const [isProcessing, setIsProcessing] = useState<boolean>(false)
  const [isSpeaking, setIsSpeaking] = useState<boolean>(false)
  const [audioLevel, setAudioLevel] = useState<number>(0)
  const [currentLanguage, setCurrentLanguage] = useState<string>('Hindi')
  const [pendingTxn, setPendingTxn] = useState<Transaction | null>(null)
  const [turns, setTurns] = useState<Turn[]>([])
  const [error, setError] = useState<string>('')
  const [aiConfigured, setAiConfigured] = useState<boolean>(true)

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

  isSpeakingUtteranceRef.current = isSpeaking
  isListeningRef.current = isListening
  pendingTxnRef.current = pendingTxn
  currentLanguageRef.current = currentLanguage

  // Load shop & session on start
  const refreshShopAndSession = useCallback(async () => {
    try {
      const [s, sess] = await Promise.all([api.shop(), api.currentSession()])
      setShop(s)
      if (s.preferred_language) {
        setCurrentLanguage(s.preferred_language)
      }
      setSession(sess)
      if (sess && sess.status === 'active') {
        setSessionStatus('active')
      } else if (sess && sess.status === 'paused') {
        setSessionStatus('paused')
      } else {
        setSessionStatus('ended')
      }
    } catch {
      // Offline or network error
    }
  }, [])

  useEffect(() => {
    refreshShopAndSession()
  }, [refreshShopAndSession])

  // Helper to slice and restart MediaRecorder for continuous VAD
  const restartSliceRecording = () => {
    if (!mediaRecorderRef.current || mediaRecorderRef.current.state === 'inactive') return
    try {
      if (mediaRecorderRef.current.state === 'recording') {
        shouldProcessSliceRef.current = false
        mediaRecorderRef.current.stop()
      }
      audioChunksRef.current = []
      mediaRecorderRef.current.start()
      hasVoiceActivityRef.current = false
      silenceStartRef.current = null
      shouldProcessSliceRef.current = false
    } catch {
      // Ignore restart jitter
    }
  }

  // Browser TTS implementation
  const speakText = useCallback((text: string, langName: string) => {
    if (!('speechSynthesis' in window)) return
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

    utterance.onstart = () => {
      setIsSpeaking(true)
      // Stop current slice recording so mic does not catch TTS voice
      if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
        shouldProcessSliceRef.current = false
        mediaRecorderRef.current.stop()
      }
    }
    utterance.onend = () => {
      setIsSpeaking(false)
      // Resume listening cleanly after small delay
      if (isListeningRef.current) {
        audioChunksRef.current = []
        hasVoiceActivityRef.current = false
        silenceStartRef.current = null
        shouldProcessSliceRef.current = false
        setTimeout(() => {
          if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'inactive') {
            try {
              mediaRecorderRef.current.start()
            } catch {}
          }
        }, 300)
      }
    }
    utterance.onerror = () => {
      setIsSpeaking(false)
      if (isListeningRef.current) {
        restartSliceRecording()
      }
    }

    try {
      window.speechSynthesis.speak(utterance)
    } catch {
      setIsSpeaking(false)
    }
  }, [])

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

    // Spoken confirmation
    if (res.prompt_message && (shop?.spoken_confirmations !== false)) {
      speakText(res.prompt_message, res.language || currentLanguageRef.current)
    }
  }, [shop?.spoken_confirmations, speakText])

  // Submit audio or text
  const submitTurn = useCallback(async (opts: { audio?: Blob; text?: string }) => {
    setError('')
    setIsProcessing(true)
    try {
      const res = await api.conversationalVoiceTurn({
        audio: opts.audio,
        text: opts.text,
        pending_transaction_id: pendingTxnRef.current?.id,
        language: currentLanguageRef.current,
        session_id: session?.id,
      })
      handleTurnResult(res)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setIsProcessing(false)
    }
  }, [handleTurnResult, session?.id])

  // Setup Continuous Web Audio VAD
  const startContinuousListening = async () => {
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
        const blob = new Blob(audioChunksRef.current, { type: recorder.mimeType || 'audio/webm' })
        audioChunksRef.current = []
        const canSubmit = shouldProcessSliceRef.current && !isSpeakingUtteranceRef.current
        shouldProcessSliceRef.current = false

        if (blob.size > 600 && canSubmit) {
          await submitTurn({ audio: blob })
        }

        // Restart recording for continuous hands-free listening if still active
        if (isListeningRef.current && !isSpeakingUtteranceRef.current) {
          try {
            if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'inactive') {
              mediaRecorderRef.current.start()
            }
          } catch {
            // Ignore
          }
        }
      }

      recorder.start()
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
                mediaRecorderRef.current.stop()
              }
            }
          }
        }
      }, 100)
    } catch {
      setError('Microphone access was denied or not available.')
      setIsListening(false)
    }
  }

  const stopContinuousListening = () => {
    if (vadIntervalRef.current) {
      clearInterval(vadIntervalRef.current)
      vadIntervalRef.current = null
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      try {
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
        session,
        sessionStatus,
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
