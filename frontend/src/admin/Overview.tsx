/**
 * Task 4.18: system health, models and run statistics.
 *
 *   Health      GET /api/health: each part of the system, with its detail
 *   Models      GET /api/models: the local models and the Gemini quota
 *   Statistics  GET /api/admin/stats: a row of stat tiles, then ranked bars
 *               per breakdown, filtered by date, with a table view of the
 *               same numbers
 *
 * Task 4.19b: a calmer layout. The numbers come first (one strip, with the date range
 * beside the heading); System and Models sit side by side as compact status lists; each
 * breakdown is its own small card; versions and the table view are folded away.
 */
import { useQuery } from '@tanstack/react-query'
import { RefreshCw } from 'lucide-react'
import { useState } from 'react'
import type { ReactNode } from 'react'

import { api, isApiError } from '@/api'
import { percent } from '@/answer/format'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { quotaText } from '@/models/choice'
import { useModels } from '@/models/use-model'
import { Breakdown } from './Breakdown'
import { FEEDBACK_LABEL, MODE_LABEL, SOURCE_LABEL, STATUS_LABEL, intentLabel, labelOf, ms, rank } from './labels'

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="space-y-0.5 p-4">
      <p className="text-muted-foreground text-xs">{label}</p>
      <p className="text-2xl font-semibold tracking-tight tabular-nums">{value}</p>
      {sub && <p className="text-muted-foreground text-xs">{sub}</p>}
    </div>
  )
}

/** A quiet card: a heading row (with an optional action) and its content. */
function Panel({ id, title, action, children }: {
  id: string
  title: string
  action?: ReactNode
  children: ReactNode
}) {
  return (
    <section aria-labelledby={id} className="bg-card/70 rounded-2xl border p-4 sm:p-5">
      <div className="mb-3 flex min-h-8 flex-wrap items-center gap-2">
        <h2 id={id} className="text-sm font-semibold">{title}</h2>
        {action && <div className="ml-auto flex items-center gap-2">{action}</div>}
      </div>
      {children}
    </section>
  )
}

/** One row of a status list: a coloured dot (with the state in words), a name and a value. */
function StatusRow({ ok, name, state, value, detail, valueClass }: {
  ok: boolean | null
  name: string
  state: string
  value: string
  detail?: string | null
  valueClass?: string
}) {
  return (
    <li className="py-2 first:pt-0 last:pb-0">
      <div className="flex items-center gap-2">
        <span aria-hidden className={cn('size-2 shrink-0 rounded-full',
          ok === null ? 'bg-muted-foreground/50' : ok ? 'bg-emerald-500' : 'bg-red-500')} />
        <span className="font-medium capitalize">{name}</span>
        <span className="sr-only">{state}</span>
        <span className={cn('text-muted-foreground ml-auto text-xs', valueClass)}>{value}</span>
      </div>
      {detail && <p className="text-muted-foreground mt-1 ml-4 text-xs break-words">{detail}</p>}
    </li>
  )
}

function Problem({ error, retry }: { error: unknown; retry: () => void }) {
  return (
    <div role="alert" className="flex items-center gap-2 text-sm">
      <span>{isApiError(error) ? error.message : 'Could not load this.'}</span>
      <Button size="sm" variant="outline" onClick={retry}>Try again</Button>
    </div>
  )
}

function Health() {
  const health = useQuery({ queryKey: ['admin', 'health'], queryFn: ({ signal }) => api.health.get(signal) })
  const versions = Object.entries(health.data?.versions ?? {})
  return (
    <Panel id="h-health" title="System" action={
      <>
        {health.data && (
          <span className="text-muted-foreground text-xs">
            {health.data.status === 'ok' ? 'All parts working' : 'Some parts need attention'} ({health.data.environment})
          </span>
        )}
        <Button size="sm" variant="ghost" disabled={health.isFetching} onClick={() => health.refetch()}>
          <RefreshCw aria-hidden className={cn(health.isFetching && 'animate-spin')} /> Check again
        </Button>
      </>
    }>
      {health.isPending && <Skeleton className="h-24 w-full" />}
      {health.isError && <Problem error={health.error} retry={() => health.refetch()} />}
      {health.data && (
        <ul className="divide-y text-sm">
          {Object.entries(health.data.checks).map(([name, c]) => (
            <StatusRow key={name} ok={c.ok} name={name} state={c.ok ? 'working' : 'failed'}
                       value={c.ok ? (c.latency_ms !== null ? `${c.latency_ms} ms` : '') : 'failed'}
                       valueClass={c.ok ? undefined : 'text-destructive font-medium'}
                       detail={c.detail} />
          ))}
        </ul>
      )}
      {versions.length > 0 && (
        <details className="mt-3 text-xs">
          <summary className="text-muted-foreground cursor-pointer">Component versions</summary>
          <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            {versions.map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-muted-foreground">{k}</dt><dd className="font-mono">{v}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}
    </Panel>
  )
}

function ModelsStatus() {
  const models = useModels()
  const data = models.data
  const slm = data?.models.find((m) => m.mode === 'slm')
  const llm = data?.models.find((m) => m.mode === 'llm')
  const locals = data?.local_models ?? []
  return (
    <Panel id="h-models" title="Models">
      {models.isPending && <Skeleton className="h-24 w-full" />}
      {models.isError && <Problem error={models.error} retry={() => models.refetch()} />}
      {data && (
        <ul className="divide-y text-sm">
          {slm && (
            <StatusRow ok={slm.available} name="Local (Ollama)" state={slm.available ? 'available' : 'unavailable'}
                       value={`${locals.length} model${locals.length === 1 ? '' : 's'}`}
                       detail={`${locals.map((l) => l.name + (l.default ? ' (default)' : '')).join(', ') || 'none pulled'}${slm.available ? '' : `, ${slm.detail ?? 'unavailable'}`}`} />
          )}
          {llm && (
            <StatusRow ok={llm.model ? llm.available : null} name="Gemini"
                       state={llm.available ? 'available' : 'unavailable'}
                       value={llm.model ?? 'not configured'}
                       detail={llm.model
                         ? (llm.available ? (quotaText(data) ?? 'available') : (llm.detail ?? 'unavailable'))
                         : (llm.detail && llm.detail !== 'not configured' ? llm.detail : null)} />
          )}
        </ul>
      )}
    </Panel>
  )
}

function Statistics() {
  const [since, setSince] = useState('')
  const [until, setUntil] = useState('')
  const stats = useQuery({
    queryKey: ['admin', 'stats', since, until],
    queryFn: ({ signal }) => api.admin.stats({ since: since || undefined, until: until || undefined }, signal),
  })
  const s = stats.data
  const breakdowns = s ? [
    { title: 'By intent', parts: rank(s.by_intent, intentLabel) },
    { title: 'By status', parts: rank(s.by_status, labelOf(STATUS_LABEL)) },
    { title: 'By model', parts: rank(s.by_model) },
    { title: 'By mode', parts: rank(s.by_mode, labelOf(MODE_LABEL)) },
    { title: 'Who wrote the wording', parts: rank(s.by_source, labelOf(SOURCE_LABEL)) },
    { title: 'User feedback (rated answers)', parts: rank(s.by_feedback, labelOf(FEEDBACK_LABEL)), empty: 'No answer rated yet.' },
  ] : []

  return (
    <section aria-labelledby="h-stats" className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="mr-auto">
          <h2 id="h-stats" className="text-lg font-semibold">Runs</h2>
          <p className="text-muted-foreground text-xs">Every answer the system gave. Dates are in UTC.</p>
        </div>
        <div className="flex flex-wrap items-end gap-2" role="group" aria-label="Date range">
          <div className="grid gap-1">
            <Label htmlFor="stats-since" className="text-muted-foreground text-xs font-normal">From</Label>
            <Input id="stats-since" type="date" value={since} onChange={(e) => setSince(e.target.value)} className="h-8 w-36" />
          </div>
          <div className="grid gap-1">
            <Label htmlFor="stats-until" className="text-muted-foreground text-xs font-normal">Before (not included)</Label>
            <Input id="stats-until" type="date" value={until} onChange={(e) => setUntil(e.target.value)} className="h-8 w-36" />
          </div>
          {(since || until) && (
            <Button size="sm" variant="ghost" onClick={() => { setSince(''); setUntil('') }}>All time</Button>
          )}
        </div>
      </div>

      {stats.isPending && <Skeleton className="h-24 w-full" />}
      {stats.isError && <Problem error={stats.error} retry={() => stats.refetch()} />}
      {s && (
        <>
          <div aria-label="Headline numbers"
               className="bg-card/70 grid grid-cols-2 rounded-2xl border md:grid-cols-5 md:divide-x [&>*]:max-md:border-b [&>*:nth-child(odd)]:max-md:border-r [&>*:last-child]:max-md:border-b-0">
            <Tile label="Runs" value={String(s.runs)} sub={`${s.chats} chat${s.chats === 1 ? '' : 's'}`} />
            <Tile label="Users" value={String(s.users.active)}
                  sub={`active of ${s.users.total}, ${s.users.admins} admin${s.users.admins === 1 ? '' : 's'}`} />
            <Tile label="Median answer time" value={ms(s.latency_ms.median)} sub={`90% within ${ms(s.latency_ms.p90)}`} />
            <Tile label="Checker acceptance" value={percent(s.checker.mean_acceptance_rate)}
                  sub={`mean over ${s.checker.answers} model-worded answer${s.checker.answers === 1 ? '' : 's'}`} />
            <Tile label="Fact coverage" value={percent(s.checker.mean_final_coverage)}
                  sub={`${s.checker.repaired_answers} answer${s.checker.repaired_answers === 1 ? '' : 's'} repaired by the engine`} />
          </div>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {breakdowns.map((b) => (
              <div key={b.title} className="bg-card/70 rounded-2xl border p-4">
                <Breakdown title={b.title} parts={b.parts} empty={'empty' in b ? b.empty : undefined} />
              </div>
            ))}
          </div>
          <details className="text-sm">
            <summary className="text-muted-foreground cursor-pointer">Show the numbers as a table</summary>
            <table className="mt-2 w-full max-w-lg text-left">
              <caption className="sr-only">Runs by breakdown</caption>
              <thead className="text-muted-foreground text-xs">
                <tr><th scope="col" className="py-1">Breakdown</th><th scope="col">Value</th><th scope="col" className="text-right">Runs</th></tr>
              </thead>
              <tbody>
                {breakdowns.flatMap((b) => b.parts.map((p) => (
                  <tr key={`${b.title}-${p.key}`} className="border-t">
                    <td className="py-1">{b.title}</td><td>{p.label}</td><td className="text-right tabular-nums">{p.value}</td>
                  </tr>
                )))}
              </tbody>
            </table>
          </details>
        </>
      )}
    </section>
  )
}

export function Overview() {
  return (
    <div className="space-y-6">
      <Statistics />
      <div className="grid gap-3 lg:grid-cols-2">
        <Health />
        <ModelsStatus />
      </div>
    </div>
  )
}
