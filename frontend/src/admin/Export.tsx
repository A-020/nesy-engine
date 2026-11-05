/**
 * Task 4.18: download runs for the evaluation (Task 4.9). The filters build
 * the link; the browser downloads the file with the session cookie.
 */
import { Download } from 'lucide-react'
import { useState } from 'react'

import { api } from '@/api'
import type { ExportParams, Intent, Mode } from '@/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { INTENT_LABEL } from '@/answer/format'
import { MODE_LABEL, STATUS_LABEL } from './labels'

const select = 'border-input bg-background h-8 rounded-md border px-2 text-sm'

export function Export() {
  const [format, setFormat] = useState<'csv' | 'json'>('csv')
  const [mode, setMode] = useState<Mode | ''>('')
  const [intent, setIntent] = useState<Intent | ''>('')
  const [status, setStatus] = useState('')
  const [since, setSince] = useState('')
  const [until, setUntil] = useState('')

  const params: ExportParams = {
    format, mode: mode || undefined, intent: intent || undefined, status: status || undefined,
    since: since || undefined, until: until || undefined,
  }
  const href = api.admin.exportRunsUrl(params)

  return (
    <section aria-labelledby="h-export" className="space-y-4">
      <div>
        <h2 id="h-export" className="font-semibold">Export runs</h2>
        <p className="text-muted-foreground text-sm">
          Every answer is stored as a run with its full, unchanged result (Task 4.9). CSV has one row
          per run for tables; JSON adds the full result for analysis. Rows carry the user ID, never
          the email or name, but they do contain each user&rsquo;s questions.
        </p>
      </div>
      <fieldset className="flex flex-wrap items-end gap-4">
        <legend className="sr-only">Export filters</legend>
        <div className="grid gap-1" role="radiogroup" aria-label="Format">
          <span className="text-xs font-medium">Format</span>
          <div className="flex gap-3 text-sm">
            {(['csv', 'json'] as const).map((f) => (
              <label key={f} className="flex items-center gap-1">
                <input type="radio" name="format" value={f} checked={format === f} onChange={() => setFormat(f)} />
                {f.toUpperCase()}
              </label>
            ))}
          </div>
        </div>
        <div className="grid gap-1">
          <Label htmlFor="ex-mode" className="text-xs">Mode</Label>
          <select id="ex-mode" className={select} value={mode} onChange={(e) => setMode(e.target.value as Mode | '')}>
            <option value="">All</option>
            {(['slm', 'llm'] as const).map((m) => <option key={m} value={m}>{MODE_LABEL[m]}</option>)}
          </select>
        </div>
        <div className="grid gap-1">
          <Label htmlFor="ex-intent" className="text-xs">Intent</Label>
          <select id="ex-intent" className={select} value={intent} onChange={(e) => setIntent(e.target.value as Intent | '')}>
            <option value="">All</option>
            {(Object.keys(INTENT_LABEL) as Intent[]).map((i) => <option key={i} value={i}>{INTENT_LABEL[i]}</option>)}
          </select>
        </div>
        <div className="grid gap-1">
          <Label htmlFor="ex-status" className="text-xs">Status</Label>
          <select id="ex-status" className={select} value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            {Object.entries(STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
        <div className="grid gap-1">
          <Label htmlFor="ex-since" className="text-xs">From</Label>
          <Input id="ex-since" type="date" value={since} onChange={(e) => setSince(e.target.value)} className="h-8 w-40" />
        </div>
        <div className="grid gap-1">
          <Label htmlFor="ex-until" className="text-xs">Before (not included)</Label>
          <Input id="ex-until" type="date" value={until} onChange={(e) => setUntil(e.target.value)} className="h-8 w-40" />
        </div>
      </fieldset>
      <Button asChild>
        <a href={href} download><Download aria-hidden /> Download {format.toUpperCase()}</a>
      </Button>
      <p className="text-muted-foreground text-xs">
        The same export from the command line: <code>python -m scripts.export_runs</code>. Dates are in UTC.
      </p>
    </section>
  )
}
