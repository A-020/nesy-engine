/**
 * Task 4.15: one answer, built only from the answer view (view-1.0).
 *
 *   header     kind of answer, overall severity, who wrote the wording, time
 *   summary    the checked sentences with source markers and the rule highlight
 *   sources    cited sources (numbered) and the other sources the engine used
 *   tabs       Findings | Verdict | Topic (by intent), Parameters, Audit trail
 *
 * Task 4.19a: a soft rounded card with a brand mark, and the action row under the summary
 * (ActionBar: feedback, double-check, copy, listen, download).
 *
 * The text is a summary. The structured sections come from the engine result,
 * so a mitigation, rule or CVE is never read out of model wording.
 */
import { Info, ShieldCheck, TriangleAlert } from 'lucide-react'
import { Suspense, lazy, useId, useState } from 'react'

import type { AnswerView } from '@/api'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ActionBar } from './ActionBar'
import type { Saved } from './ActionBar'
import { Audit } from './Audit'
import { Findings, LevelBadge } from './Findings'
import { INTENT_LABEL, seconds, writtenBy } from './format'
import { HighlightProvider } from './highlight'
import { Lookup } from './Lookup'
import { ContextChips, Parameters } from './Parameters'
import { Sources } from './Sources'
import { CheckLegend, Summary } from './Summary'
import { Verdict } from './Verdict'

// Task 4.17: the graph and D3 load only when the tab is opened (a separate file).
const AttackGraph = lazy(() => import('@/graph/AttackGraph'))

export function AnswerCard({ view, animate = false, onRevealed, saved }: {
  view: AnswerView
  animate?: boolean
  onRevealed?: () => void
  /** The saved message, for thumbs up and down (Task 4.19a). */
  saved?: Saved
}) {
  const uid = useId().replace(/:/g, '')
  const [checking, setChecking] = useState(false)
  const anchor = (n: number) => `${uid}-source-${n}`

  if (view.status !== 'ok' || !view.answer) {
    const info = view.status === 'out_of_scope'
    return (
      <Alert role={info ? undefined : 'alert'} variant={info ? 'default' : 'destructive'}>
        {info ? <Info aria-hidden /> : <TriangleAlert aria-hidden />}
        <AlertDescription className="whitespace-pre-line">
          {view.message ?? 'The question could not be answered.'}
        </AlertDescription>
      </Alert>
    )
  }

  const first = view.intent === 'verify' ? 'verdict' : view.intent === 'describe' ? 'topic' : 'findings'
  const by = writtenBy(view.audit?.route)
  const time = seconds(view.audit?.timings_ms.total)
  const fallback = view.answer.source === 'fallback'

  return (
    <HighlightProvider>
      <article className="bg-card/90 space-y-4 rounded-3xl border p-5 shadow-sm backdrop-blur sm:p-6" aria-label={`${view.intent ? INTENT_LABEL[view.intent] : 'Answer'}`}>
        <header className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <span aria-hidden className="ring-brand flex size-7 shrink-0 items-center justify-center rounded-full border-2">
            <ShieldCheck className="text-primary size-3.5" />
          </span>
          <span className="font-semibold">{view.intent ? INTENT_LABEL[view.intent] : 'Answer'}</span>
          {view.severity?.level && (
            <span className="flex items-center gap-1">
              <span className="text-muted-foreground">Overall</span>
              <LevelBadge level={view.severity.level} value={view.severity.score} />
            </span>
          )}
          {(by || time) && (
            <span className="text-muted-foreground text-xs">{[by, time].filter(Boolean).join(' · ')}</span>
          )}
        </header>

        <ContextChips context={view.context} />

        {fallback && view.answer.error && (
          <Alert>
            <Info aria-hidden />
            <AlertDescription>
              {view.answer.error} The sentences below are the engine&rsquo;s own wording, so every fact is still complete.
            </AlertDescription>
          </Alert>
        )}

        <Summary sentences={view.answer.sentences} sources={view.sources} anchor={anchor}
                 animate={animate} onRevealed={onRevealed} checking={checking} />
        {checking && <CheckLegend sentences={view.answer.sentences} />}

        <ActionBar view={view} saved={saved} checking={checking} onToggleCheck={() => setChecking((c) => !c)} />

        <Sources sources={view.sources} anchor={anchor} />

        <Tabs defaultValue={first}>
          <TabsList aria-label="Answer details" className="max-w-full justify-start overflow-x-auto">
            {view.intent === 'assess' && <TabsTrigger value="findings">Findings ({view.findings.length})</TabsTrigger>}
            {view.verdict && <TabsTrigger value="verdict">Verdict</TabsTrigger>}
            {view.lookup && <TabsTrigger value="topic">Topic</TabsTrigger>}
            {view.graph && <TabsTrigger value="graph">Attack graph</TabsTrigger>}
            {view.parameters && <TabsTrigger value="parameters">Parameters</TabsTrigger>}
            {view.audit && <TabsTrigger value="audit">Audit trail</TabsTrigger>}
          </TabsList>
          {view.intent === 'assess' && <TabsContent value="findings" className="pt-2"><Findings view={view} /></TabsContent>}
          {view.verdict && <TabsContent value="verdict" className="pt-2"><Verdict verdict={view.verdict} /></TabsContent>}
          {view.lookup && <TabsContent value="topic" className="pt-2"><Lookup lookup={view.lookup} /></TabsContent>}
          {view.graph && (
            <TabsContent value="graph" className="pt-2">
              <Suspense fallback={<p role="status" className="text-muted-foreground text-sm">Loading the graph...</p>}>
                <AttackGraph graph={view.graph} />
              </Suspense>
            </TabsContent>
          )}
          {view.parameters && <TabsContent value="parameters" className="pt-2"><Parameters parameters={view.parameters} /></TabsContent>}
          {view.audit && <TabsContent value="audit" className="pt-2"><Audit audit={view.audit} answer={view.answer} /></TabsContent>}
        </Tabs>
      </article>
    </HighlightProvider>
  )
}
