/** Task 4.19b: turning dictated speech into the security terms the parser knows. */
import { describe, expect, it } from 'vitest'

import { bestGuess, normaliseSpeech, speechLanguage, termScore } from './speech-terms'
import { transcript } from './use-voice'

describe('normaliseSpeech', () => {
  it.each([
    ['my login page is open to sequel injection', 'my login page is open to SQL injection'],
    ['is my app open to a zero three', 'is my app open to A03'],
    ['is my app open to a 03', 'is my app open to A03'],
    ['what is a 10', 'what is A10'],
    ['what is a zero one', 'what is A01'],
    ['explain c w e 79', 'explain CWE-79'],
    ['explain CWE seven nine', 'explain CWE-79'],
    ['what is t 1110', 'what is T1110'],
    ['what is t one one one zero point zero zero one', 'what is T1110.001'],
    ['what is c v e 2024 1234', 'what is CVE-2024-1234'],
    ['the o wasp top ten', 'the OWASP top ten'],
    ['mapped to miter attack', 'mapped to MITRE ATT&CK'],
    ['no m f a and weak j w t checks', 'no MFA and weak JWT checks'],
    ['there is x s s and c s r f', 'there is XSS and CSRF'],
    ['inputs are un sanitized', 'inputs are unsanitised'],
    ['there is no rate limit', 'there is no rate limiting'],
  ])('%s', (said, expected) => {
    expect(normaliseSpeech(said)).toBe(expected)
  })

  it('leaves ordinary words alone', () => {
    for (const s of ['a ten minute session', 'a three letter code', 'a page for admins', 'I have a login form', 'a two step login', 'there is a 404 page',
                     'it takes a 2000 word essay', 'tea time', 'the api key is stored', 'apis are open']) {
      const out = normaliseSpeech(s)
      expect(out.replace(/\bAPI\b/, 'api')).toBe(s.replace(/\bapi\b/, 'api'))
    }
    expect(normaliseSpeech('a two step login')).toBe('a two step login')   // not "A02 step"
    expect(normaliseSpeech('there is a 404 page')).toBe('there is a 404 page')
  })
})

describe('choosing among guesses', () => {
  it('prefers the guess with security terms, else the first (most confident)', () => {
    expect(bestGuess(['the sequel queries are raw', 'the SQL queries are raw'])).toBe('the sequel queries are raw')
    expect(termScore('the sequel queries are raw')).toBe(1)                      // counted after normalising
    expect(bestGuess(['my log in page', 'my login page'])).toBe('my login page')
    expect(bestGuess(['hello there', 'hello their'])).toBe('hello there')
    expect(bestGuess([])).toBe('')
  })

  it('builds the text from every phrase, best guess each', () => {
    const results = [
      { 0: { transcript: 'my log in page' }, 1: { transcript: 'my login page' }, isFinal: true, length: 2 },
      { 0: { transcript: ' has no rate limit' }, isFinal: false, length: 1 },
    ]
    expect(transcript(results as unknown as Parameters<typeof transcript>[0])).toBe('my login page has no rate limiting')
  })

  it('always listens in English', () => {
    expect(speechLanguage(['ms-MY', 'en-GB'])).toBe('en-GB')
    expect(speechLanguage(['ms-MY'])).toBe('en-US')
    expect(speechLanguage(['en'])).toBe('en')
  })
})
