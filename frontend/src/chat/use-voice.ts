/**
 * Task 4.19a: voice input with the browser's speech recognition (Web Speech API).
 *
 * Only offered where the browser has it (Chrome, Edge, Safari; not Firefox). In Chrome
 * and Edge the audio is sent to the browser maker's speech service to be turned into
 * text, so the message box says so while listening. The words only fill the message
 * box: nothing is sent until the user presses Send.
 *
 * Task 4.19b, precision: listens until the user stops it or is silent for SILENCE_MS (it
 * used to stop at the first pause); always English (the browser language may be Malay);
 * asks for 3 guesses per phrase and keeps the one with the most security terms; and
 * corrects common mishearings (speech-terms.ts).
 */
import { useCallback, useEffect, useRef, useState } from 'react'

import { bestGuess, normaliseSpeech, speechLanguage } from './speech-terms'

export const SILENCE_MS = 3000

interface Alternative { transcript: string }
interface Result { [i: number]: Alternative; isFinal: boolean; length: number }
interface ResultEvent { resultIndex: number; results: ArrayLike<Result> }
interface Recognition {
  lang: string
  interimResults: boolean
  continuous: boolean
  maxAlternatives: number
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
  // Browsers allow the microphone only on a secure page (https, or localhost). Opened from a
  // phone over http://<PC address>, recognition would only fail with "not allowed", so the
  // button is not offered there (2026-11-08, phone testing).
  if (window.isSecureContext === false) return undefined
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

/** The text of all phrases so far: for each, the best of its guesses. */
export function transcript(results: ArrayLike<Result>): string {
  const parts: string[] = []
  for (let i = 0; i < results.length; i += 1) {
    const r = results[i]!
    const guesses: string[] = []
    for (let j = 0; j < r.length; j += 1) if (r[j]) guesses.push(r[j]!.transcript)
    parts.push(bestGuess(guesses).trim())
  }
  return normaliseSpeech(parts.filter(Boolean).join(' '))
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
  const quiet = useRef<number | undefined>(undefined)
  const latest = useRef({ value, onChange })
  useEffect(() => { latest.current = { value, onChange } }, [value, onChange])

  useEffect(() => () => {
    window.clearTimeout(quiet.current)
    rec.current?.abort()
  }, [])

  const start = useCallback(() => {
    if (!Class || rec.current) return
    const r = new Class()
    r.lang = speechLanguage(navigator.languages?.length ? navigator.languages : [navigator.language])
    r.interimResults = true
    r.continuous = true
    r.maxAlternatives = 3
    const before = latest.current.value
    // Stop after a quiet spell; every new word starts the wait again.
    const wait = () => {
      window.clearTimeout(quiet.current)
      quiet.current = window.setTimeout(() => rec.current?.stop(), SILENCE_MS)
    }
    r.onresult = (e) => {
      latest.current.onChange(joinSpeech(before, transcript(e.results)))
      wait()
    }
    r.onerror = (e) => { if (e.error !== 'aborted') setError(ERROR_TEXT[e.error] ?? 'Voice input stopped.') }
    r.onend = () => {
      window.clearTimeout(quiet.current)
      rec.current = null
      setListening(false)
    }
    rec.current = r
    setError(undefined)
    setListening(true)
    try {
      r.start()
      wait()
    } catch {
      rec.current = null
      setListening(false)
      setError('Voice input could not start.')
    }
  }, [Class])

  const stop = useCallback(() => rec.current?.stop(), [])

  return { supported: Boolean(Class), listening, error, start, stop }
}
