/**
 * Task 4.18: system health, models and run statistics.
 *
 *   Health      GET /api/health: each part of the system, with its detail
 *   Models      GET /api/models: the local models and the Gemini quota
 *   Statistics  GET /api/admin/stats: a row of stat tiles, then ranked bars
 *               per breakdown, filtered by date (one row of filters above),
 *               with a table view of the same numbers
 */
import { useQuery } from '@tanstack/react-query'
import { CircleCheck, CircleX } from 'lucide-react'
import { useState } from 'react'

import { api, isApiError } from '@/api'
import { percent } from '@/answer/format'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { quotaText } from '@/models/choice'
import { useModels } from '@/models/use-model'
import { Breakdown } from './Breakdown'
import { FEEDBACK_LABEL, MODE_LABEL, SOURCE_LABEL, STATUS_LABEL, intentLabel, labelOf, ms, rank } from './labels'

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="bg-card rounded-lg border p-3">
      <p className="text-muted-foreground text-xs">{label}</p>
      <p className="text-2xl font-semibold tabular-nums">{value}</p>
      {sub && <p className="text-muted-foreground text-xs">{sub}</p>}
    </div>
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
  return (
    <section aria-labelledby="h-health" className="space-y-2">
      <div className="flex items-center gap-2">
        <h2 id="h-health" className="font-semibold">System</h2>
        {health.data && (
          <span className="text-muted-foreground text-xs">
            {health.data.status === 'ok' ? 'all parts working' : 'some parts need attention'} ({health.data.environment})
          </span>
        )}
        <Button size="sm" variant="ghost" className="ml-auto" disabled={health.isFetching}
                onClick={() => health.refetch()}>Check again</Button>
      </div>
      {health.isPending && <Skeleton className="h-16 w-full" />}
      {health.isError && <Problem error={health.error} retry={() => health.refetch()} />}
      {health.data && (
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(health.data.checks).map(([name, c]) => (
            <li key={name} className="flex gap-2 rounded-lg border p-2 text-sm">
              {c.ok ? <CircleCheck aria-hidden className="mt-0.5 size-4 shrink-0 text-emerald-600" />
                    : <CircleX aria-hidden className="text-destructive mt-0.5 size-4 shrink-0" />}
              <div className="min-w-0">
                <p className="font-medium"><span className="capitalize">{name}</span> <span className="sr-only">{c.ok ? 'working' : 'failed'}</span>
                  {c.latency_ms !== null && <span className="text-muted-foreground font-normal"> {c.latency_ms} ms</span>}
                </p>
                {c.detail && <p className="text-muted-foreground break-words text-xs">{c.detail}</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
      {health.data && Object.keys(health.data.versions).length > 0 && (
        <p className="text-muted-foreground text-xs">
          Versions: {Object.entries(health.data.versions).map(([k, v]) => `${k} ${v}`).join(', ')}
        </p>
      )}
    </section>
  )
}

function ModelsStatus() {
  const models = useModels()
  const data = models.data
  return (
    <section aria-labelledby="h-models" className="space-y-2">
      <h2 id="h-models" className="font-semibold">Models</h2>
      {models.isPending && <Skeleton className="h-10 w-full" />}
      {models.isError && <Problem error={models.error} retry={() => models.refetch()} />}
      {data && (
        <ul className="space-y-1 text-sm">
          {data.models.map((m) => (
            <li key={m.mode}>
              <span className="font-medium">{m.mode === 'llm' ? 'Gemini' : 'Local (Ollama)'}</span>{' '}
              <span className="text-muted-foreground">
                {m.mode === 'llm'
                  ? (m.model
                      ? `${m.model}, ${m.available ? (quotaText(data) ?? 'available') : (m.detail ?? 'unavailable')}`
                      : (m.detail ?? 'not configured'))
                  : `${data.local_models.map((l) => l.name + (l.default ? ' (default)' : '')).join(', ') || 'none pulled'}${m.available ? '' : `, ${m.detail ?? 'unavailable'}`}`}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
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
    <section aria-labelledby="h-stats" className="space-y-3">
      <h2 id="h-stats" className="font-semibold">Runs</h2>
      <div className="flex flex-wrap items-end gap-3" role="group" aria-label="Date range">
        <div className="grid gap-1">
          <Label htmlFor="stats-since" className="text-xs">From</Label>
          <Input id="stats-since" type="date" value={since} onChange={(e) => setSince(e.target.value)} className="h-8 w-40" />
        </div>
        <div className="grid gap-1">
          <Label htmlFor="stats-until" className="text-xs">Before (not included)</Label>
          <Input id="stats-until" type="date" value={until} onChange={(e) => setUntil(e.target.value)} className="h-8 w-40" />
        </div>
        {(since || until) && (
          <Button size="sm" variant="ghost" onClick={() => { setSince(''); setUntil('') }}>All time</Button>
        )}
        <p className="text-muted-foreground text-xs">Dates are in UTC.</p>
      </div>

      {stats.isPending && <Skeleton className="h-24 w-full" />}
      {stats.isError && <Problem error={stats.error} retry={() => stats.refetch()} />}
      {s && (
        <>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-5" aria-label="Headline numbers">
            <Tile label="Runs" value={String(s.runs)} sub={`${s.chats} chat${s.chats === 1 ? '' : 's'}`} />
            <Tile label="Users" value={String(s.users.active)}
                  sub={`active of ${s.users.total}, ${s.users.admins} admin${s.users.admins === 1 ? '' : 's'}`} />
            <Tile label="Median answer time" value={ms(s.latency_ms.median)} sub={`90% within ${ms(s.latency_ms.p90)}`} />
            <Tile label="Checker acceptance" value={percent(s.checker.mean_acceptance_rate)}
                  sub={`mean over ${s.checker.answers} model-worded answer${s.checker.answers === 1 ? '' : 's'}`} />
            <Tile label="Fact coverage" value={percent(s.checker.mean_final_coverage)}
                  sub={`${s.checker.repaired_answers} answer${s.checker.repaired_answers === 1 ? '' : 's'} repaired by the engine`} />
          </div>
          <div className="grid gap-6 md:grid-cols-2">
            {breakdowns.map((b) => <Breakdown key={b.title} title={b.title} parts={b.parts} empty={'empty' in b ? b.empty : undefined} />)}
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
    <div className="space-y-8">
      <Health />
      <ModelsStatus />
      <Statistics />
    </div>
  )
}
