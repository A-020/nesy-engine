// @vitest-environment jsdom
/**
 * Task 4.15: the answer card, rendered from REAL answer views (backend
 * fixtures made by the real NeSyService): assess, verify, describe and
 * out of scope.
 */
import { fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { AnswerView } from '@/api'
import { ANSWERS } from '@/test/fake-backend'
import { renderWithProviders as render } from '@/test/render-app'
import { AnswerCard } from './AnswerCard'
import { safeHref, writtenBy } from './format'
import { sourceNumbers } from './markers'

const view = (intent: keyof typeof ANSWERS): AnswerView => structuredClone(ANSWERS[intent].view!)
const sentence = (n: number) => document.querySelector(`[data-sentence="${n}"]`) as HTMLElement

function tab(name: RegExp | string) {
  return screen.getByRole('tab', { name })
}

describe('assess answer', () => {
  it('header, summary and numbered sources', () => {
    render(<AnswerCard view={view('assess')} />)
    const card = screen.getByRole('article', { name: 'Assessment' })
    const header = card.querySelector('header')!
    // Task 4.19c: no icon before the heading
    expect(header.firstElementChild).toHaveTextContent(/^Assessment$/)
    expect(within(header).getByText('Overall')).toBeInTheDocument()
    expect(within(header).getByText('Critical 9.5')).toBeInTheDocument()
    expect(card).toHaveTextContent('Local model (echo-fixture)')
    // sentence 2 cites source 1 (A03); its marker links to the source in the list
    const marker = within(sentence(2).parentElement!).getByRole('link', { name: 'Source 1' })
    const target = document.getElementById(marker.getAttribute('href')!.slice(1))!
    expect(target).toHaveTextContent('A03 Injection')
    const link = within(target).getByRole('link')
    expect(link).toHaveAttribute('href', 'https://owasp.org/Top10/A03_2021-Injection/')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('findings come from the engine result: rules, evidence, fixes, attack path, CVEs', async () => {
    const u = userEvent.setup()
    render(<AnswerCard view={view('assess')} />)
    expect(tab(/Findings \(2\)/)).toHaveAttribute('aria-selected', 'true')
    const panel = screen.getByRole('tabpanel')
    const a03 = within(panel).getByRole('heading', { name: /A03 Injection/ }).closest('li')!
    expect(within(a03).getByRole('button', { name: /Rule A03-R4/ })).toBeInTheDocument()
    expect(a03).toHaveTextContent('unsanitised input')
    expect(within(a03).getByText('How to fix it (OWASP)')).toBeInTheDocument()
    expect(within(a03).getByRole('list', { name: 'Attack path' })).toHaveTextContent('Initial Access')
    await u.click(within(a03).getByRole('button', { name: /Related CVEs \(3 of 3\)/ }))
    expect(within(a03).getByText('CVE-2024-0001')).toBeInTheDocument()
  })

  it('CVE links that are not https are shown as text, not links', async () => {
    const u = userEvent.setup()
    render(<AnswerCard view={view('assess')} />) // the fixture KB stores url "u1"
    const a03 = screen.getByRole('heading', { name: /A03 Injection/ }).closest('li')!
    await u.click(within(a03).getByRole('button', { name: /Related CVEs/ }))
    expect(within(a03).queryByRole('link', { name: 'CVE-2024-0001' })).not.toBeInTheDocument()
  })

  it('pointing at a sentence lights up its rule, and the reverse', () => {
    render(<AnswerCard view={view('assess')} />)
    const chip = screen.getAllByRole('button', { name: /Rule A03-R4/ })[0]!
    fireEvent.mouseEnter(sentence(2)) // "A03 Injection was detected by rule A03-R4."
    expect(chip).toHaveAttribute('data-highlighted', 'true')
    fireEvent.mouseLeave(sentence(2))
    expect(chip).not.toHaveAttribute('data-highlighted')
    fireEvent.focus(chip)
    expect(sentence(2)).toHaveAttribute('data-highlighted', 'true')
    expect(sentence(4)).toHaveAttribute('data-highlighted', 'true') // evidence also rests on A03-R4
    expect(sentence(1)).not.toHaveAttribute('data-highlighted')     // the summary rests on no rule
  })

  it('parameters and context', async () => {
    const u = userEvent.setup()
    render(<AnswerCard view={view('assess')} />)
    expect(screen.getByLabelText('Reasoning over')).toHaveTextContent('no rate limiting')
    await u.click(tab('Parameters'))
    const panel = screen.getByRole('tabpanel')
    expect(within(panel).getByText('Indicators the engine used')).toBeInTheDocument()
    expect(within(panel).getByRole('table', { name: 'How each phrase was matched' })).toHaveTextContent('exact match')
  })

  it('audit trail: steps, checker, models, hashes and versions', async () => {
    const u = userEvent.setup()
    const v = view('assess')
    render(<AnswerCard view={v} />)
    await u.click(tab('Audit trail'))
    const panel = screen.getByRole('tabpanel')
    expect(panel).toHaveTextContent('Rule firings (forward chaining)')
    expect(panel).toHaveTextContent(v.audit!.trace[0]!.explanation!)
    expect(panel).toHaveTextContent('11 of 11 model sentences accepted, coverage 100%')
    expect(panel).toHaveTextContent('Mitigation and severity') // the engine's own level name
    expect(panel).toHaveTextContent(v.audit!.result_hash!.slice(0, 12))
    expect(panel).toHaveTextContent(`checker ${view('assess').audit!.versions.checker}`)
  })

  it('text is shown as text, never as HTML', () => {
    const v = view('assess')
    v.answer!.sentences[0]!.text = '<img src=x onerror="alert(1)"> bold?'
    const { container } = render(<AnswerCard view={v} />)
    expect(container.querySelector('img')).toBeNull()
    expect(screen.getByText(/<img src=x onerror="alert\(1\)"> bold\?/)).toBeInTheDocument()
  })

  it('when the model could not answer, the card says the engine wrote the sentences', () => {
    const v = view('assess')
    v.answer!.source = 'fallback'
    v.answer!.error = 'Gemini (LLM) could not answer (daily quota used up). Switch to the local model (SLM) to try again.'
    render(<AnswerCard view={v} />)
    expect(screen.getByText(/daily quota used up/)).toHaveTextContent('engine’s own wording')
  })
})

describe('verify answer', () => {
  it('shows the verdict and each rule checked', () => {
    render(<AnswerCard view={view('verify')} />)
    expect(screen.getByRole('article', { name: 'Verification' })).toBeInTheDocument()
    expect(tab('Verdict')).toHaveAttribute('aria-selected', 'true')
    const panel = screen.getByRole('tabpanel')
    expect(within(panel).getByText('Proven')).toBeInTheDocument()
    const table = within(panel).getByRole('table', { name: /Detection rules checked/ })
    const c1 = within(table).getByRole('button', { name: /Rule A03-C1/ }).closest('tr')!
    expect(c1).toHaveTextContent('1/2')
    expect(c1).toHaveTextContent('not satisfied')
    expect(c1).toHaveTextContent('no parameterized')
  })

  it('"not proven" is neutral, and says what is missing', () => {
    const v = view('verify')
    Object.assign(v.verdict!, { proven: false, proved_by: [],
      closest: { no_evidence: false, rule_id: 'A03-C1', progress: '1/2', missing: ['no parameterized'] } })
    render(<AnswerCard view={v} />)
    const badge = screen.getByText('Not proven')
    expect(badge.className).not.toMatch(/emerald|green|red/)
    expect(screen.getByRole('tabpanel')).toHaveTextContent('(1/2 met) still needs: no parameterized')
  })
})

describe('describe answer', () => {
  it('shows the knowledge base entry', () => {
    render(<AnswerCard view={view('describe')} />)
    expect(screen.getByRole('article', { name: 'Knowledge base entry' })).toBeInTheDocument()
    const panel = screen.getByRole('tabpanel')
    expect(panel).toHaveTextContent('A07 Authentication Failures')
    expect(within(panel).getByRole('button', { name: /Rule A07-R3/ })).toBeInTheDocument()
  })
})

describe('out of scope', () => {
  it('a friendly card: what the system answers, an example of each kind, the full message folded', () => {
    const v = view('out_of_scope')
    render(<AnswerCard view={v} />)
    const card = screen.getByRole('note', { name: 'That is outside what I can check' })
    const kinds = within(card).getByRole('list', { name: 'Questions I can answer' })
    expect(within(kinds).getAllByRole('listitem')).toHaveLength(3)
    expect(kinds).toHaveTextContent('My login page has no rate limiting and accepts unsanitised input.')
    expect(within(card).queryByRole('button')).not.toBeInTheDocument()   // no message box to fill here
    expect(within(card).getByText(v.message!)).toBeInTheDocument()           // the system's own words
    expect(screen.queryByRole('tablist')).not.toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()            // not an error
  })
})

describe('helpers', () => {
  it('only https links are allowed', () => {
    expect(safeHref('https://nvd.nist.gov/vuln/detail/CVE-1')).toBe('https://nvd.nist.gov/vuln/detail/CVE-1')
    expect(safeHref('javascript:alert(1)')).toBeUndefined()
    expect(safeHref('http://example.com')).toBeUndefined()
    expect(safeHref('u1')).toBeUndefined()
    expect(safeHref(null)).toBeUndefined()
  })

  it('says who wrote the wording', () => {
    expect(writtenBy([{ stage: 'format', mode: 'llm', used: 'engine', model: 'deterministic', cached: false, message: 'x' }]))
      .toBe('Engine sentences (the chosen model could not answer)')
    expect(writtenBy([{ stage: 'format', mode: 'llm', used: 'llm', model: 'gemini-2.5-flash-lite', cached: true, message: null }]))
      .toBe('Gemini (gemini-2.5-flash-lite), cached')
  })

  it('marker numbers follow the cited sources', () => {
    const v = view('assess')
    expect(sourceNumbers(v.sources, 2)).toEqual([1])
    expect(sourceNumbers(v.sources, 7)).toEqual([1, 3, 4, 5])
  })
})
