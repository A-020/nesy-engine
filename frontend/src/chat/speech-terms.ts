/**
 * Task 4.19b: make dictated security questions precise.
 *
 * Speech recognition is trained on everyday words, so it writes "sequel injection",
 * "a zero three" or "c w e 79". normaliseSpeech() turns these into the terms the
 * parser and the knowledge base use (SQL, A03, CWE-79). termScore() counts known
 * terms, so the best of several recognition guesses can be chosen.
 *
 * This only edits the text in the message box, which the user sees before sending.
 */

const DIGIT: Record<string, string> = {
  zero: '0', oh: '0', o: '0', one: '1', two: '2', to: '2', too: '2', three: '3', four: '4', for: '4',
  five: '5', six: '6', seven: '7', eight: '8', nine: '9', ten: '10',
}
const DIGIT_WORD = Object.keys(DIGIT).join('|')
const toDigits = (s: string) => s.trim().split(/[\s-]+/).map((w) => DIGIT[w.toLowerCase()] ?? w).join('')

/** Letters spelled one by one ("c s r f") become one word. */
const SPELLED: [RegExp, string][] = [
  [/\bx[ .-]?s[ .-]?s\b/gi, 'XSS'],
  [/\bc[ .-]?s[ .-]?r[ .-]?f\b/gi, 'CSRF'],
  [/\bs[ .-]?s[ .-]?r[ .-]?f\b/gi, 'SSRF'],
  [/\bm[ .-]?f[ .-]?a\b/gi, 'MFA'],
  [/\bj[ .-]?w[ .-]?t\b/gi, 'JWT'],
  [/\ba[ .-]?p[ .-]?i\b/gi, 'API'],
  [/\bs[ .-]?q[ .-]?l\b/gi, 'SQL'],
  [/\bc[ .-]?v[ .-]?e\b/gi, 'CVE'],
  [/\bc[ .-]?w[ .-]?e\b/gi, 'CWE'],
  [/\bt[ .-]?l[ .-]?s\b/gi, 'TLS'],
  [/\bi[ .-]?d[ .-]?o[ .-]?r\b/gi, 'IDOR'],
]

/** Words the recogniser hears instead of the security term. */
const MISHEARD: [RegExp, string][] = [
  [/\bsequel\b/gi, 'SQL'],
  [/\bsequels\b/gi, 'SQL'],
  [/\b(?:o|oh)[ -]?wasp\b/gi, 'OWASP'],
  [/\bowasp\b/gi, 'OWASP'],
  [/\b(?:miter|mitre|mighter)(?: attack| att and ck| att&ck)\b/gi, 'MITRE ATT&CK'],
  [/\bmiter\b/gi, 'MITRE'],
  [/\bbrute[ -]?forcing\b/gi, 'brute forcing'],
  [/\bcross[ -]site scripting\b/gi, 'cross-site scripting'],
  [/\bcross[ -]site request forgery\b/gi, 'cross-site request forgery'],
  [/\bun ?sanitized\b/gi, 'unsanitised'],
  [/\bun ?sanitised\b/gi, 'unsanitised'],
  [/\bparameterised\b/gi, 'parameterized'],
  [/\brate limit\b(?!ing)/gi, 'rate limiting'],
  [/\bmulti[ -]factor\b/gi, 'multi-factor'],
]

/**
 * Identifiers said aloud:
 *   "a zero three", "a 03", "a03"       -> A03   (OWASP 2021, A01 to A10). The zero is needed,
 *                                          and "a 10" in digits: "a two step login" or "a ten
 *                                          minute session" are plain English.
 *   "cwe 79", "CWE seven nine"           -> CWE-79 (digits or single digit words)
 *   "t 1110", "t one one one zero"       -> T1110  (MITRE technique, 4 digits, optional .001)
 *   "cve 2024 1234"                      -> CVE-2024-1234
 */
function identifiers(text: string): string {
  const d = `(?:\\d|${DIGIT_WORD})`
  // n digits with optional spaces between them, never after the last one (keeps the next space)
  const run = (n: number) => `${d}(?:[ -]?${d}){0,${n - 1}}`
  const exact = (n: number) => `${d}(?:[ -]?${d}){${n - 1}}`
  return text
    .replace(new RegExp(`\\ba[ -]?((?:0|zero|oh)[ -]?${d}|10)\\b`, 'gi'), (m, num: string) => {
      const n = Number(toDigits(num))
      return Number.isInteger(n) && n >= 1 && n <= 10 ? `A${String(n).padStart(2, '0')}` : m
    })
    .replace(new RegExp(`\\bCWE[ -]?(${run(4)})\\b`, 'gi'), (m, num: string) => {
      const n = toDigits(num)
      return /^\d{1,4}$/.test(n) ? `CWE-${Number(n)}` : m
    })
    .replace(new RegExp(`\\bt[ -]?(${exact(4)})(?:[ -]?(?:point|dot|\\.)[ -]?(${exact(3)}))?\\b`, 'gi'),
      (m, num: string, sub?: string) => {
        const n = toDigits(num)
        const s = sub ? toDigits(sub) : ''
        if (!/^1\d{3}$/.test(n) || (s && !/^\d{3}$/.test(s))) return m
        return `T${n}${s ? `.${s}` : ''}`
      })
    .replace(/\bCVE[ -]?(\d{4})[ -]?(\d{4,7})\b/gi, (_m, y: string, n: string) => `CVE-${y}-${n}`)
}

export function normaliseSpeech(text: string): string {
  let out = text
  for (const [re, to] of SPELLED) out = out.replace(re, to)
  for (const [re, to] of MISHEARD) out = out.replace(re, to)
  out = identifiers(out)
  return out.replace(/\s+/g, ' ')
}

const TERMS = /\b(?:SQL|XSS|CSRF|SSRF|MFA|JWT|API|OWASP|MITRE|CVE-\d|CWE-\d|A(?:0[1-9]|10)|T1\d{3}|injection|authentication|password|login|rate limiting|unsanitised|session|encryption|access control|brute)\b/gi

/** How many known security terms a guess holds (after normalising). */
export function termScore(text: string): number {
  return (normaliseSpeech(text).match(TERMS) ?? []).length
}

/** The best of the recogniser's guesses: most known terms, then its own order (confidence). */
export function bestGuess(guesses: string[]): string {
  let best = guesses[0] ?? ''
  let score = termScore(best)
  for (const g of guesses.slice(1)) {
    const s = termScore(g)
    if (s > score) { best = g; score = s }
  }
  return best
}

/** English for the recogniser: the first English language the user prefers, else US English. */
export function speechLanguage(prefs: readonly string[]): string {
  return prefs.find((l) => /^en(-|$)/i.test(l)) ?? 'en-US'
}
