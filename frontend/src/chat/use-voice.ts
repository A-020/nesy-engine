/**
 * Task 4.19a: voice input with the browser's speech recognition (Web Speech API).
 *
 * Only offered where the browser has it (Chrome, Edge, Safari; not Firefox). In Chrome
 * and Edge the audio is sent to the browser maker's speech service to be turned into
 * text, so the message box says so while listening. The words only fill the message
 * box: nothing is sent until the user presses Send.
 */
import { useCallback, useEffect, useRef, useState } from 'react'

interface Alternative { transcript: string }
interface Result { 0: Alternative; isFinal: boolean; length: number }
interface ResultEvent { resultIndex: number; results: ArrayLike<Result> }
interface Recognition {
  lang: string
  interimResults: boolean
  continuous: boolean
  onresult: ((e: ResultEvent) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
  abort: () => void
}
type RecognitionClass = new () => Recognition

export function recognitionClass(): RecognitionClass | undefined {
  if (typeof window === 'undefined') return undefined
  const w = window as unknown as { SpeechRecognition?: RecognitionClass; webkitSpeechRecognition?: RecognitionClass }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition
}

const ERROR_TEXT: Record<string, string> = {
  'not-allowed': 'Microphone access was refused. Allow it in the browser to use voice input.',
  'service-not-allowed': 'Microphone access was refused. Allow it in the browser to use voice input.',
  'no-speech': 'No speech was heard. Try again.',
  'audio-capture': 'No microphone was found.',
  network: 'Voice input needs a network connection in this browser.',
}

/** Joins what was already typed and what was said, with one space between. */
export function joinSpeech(before: string, said: string): string {
  const s = said.trim()
  if (!s) return before
  return before && !/\s$/.test(before) ? `${before} ${s}` : `${before}${s}`
}

export function useVoice(value: string, onChange: (v: string) => void) {
  const Class = recognitionClass()
  const [listening, setListening] = useState(false)
  const [error, setError] = useState<string>()
  const rec = useRef<Recognition | null>(null)
  const latest = useRef({ value, onChange })
  useEffect(() => { latest.current = { value, onChange } }, [value, onChange])

  useEffect(() => () => rec.current?.abort(), [])

  const start = useCallback(() => {
    if (!Class || rec.current) return
    const r = new Class()
    r.lang = navigator.language || 'en-GB'
    r.interimResults = true
    r.continuous = false
    const before = latest.current.value
    r.onresult = (e) => {
      let said = ''
      for (let i = 0; i < e.results.length; i += 1) said += e.results[i]![0].transcript
      latest.current.onChange(joinSpeech(before, said))
    }
    r.onerror = (e) => { if (e.error !== 'aborted') setError(ERROR_TEXT[e.error] ?? 'Voice input stopped.') }
    r.onend = () => { rec.current = null; setListening(false) }
    rec.current = r
    setError(undefined)
    setListening(true)
    try {
      r.start()
    } catch {
      rec.current = null
      setListening(false)
      setError('Voice input could not start.')
    }
  }, [Class])

  const stop = useCallback(() => rec.current?.stop(), [])

  return { supported: Boolean(Class), listening, error, start, stop }
}
