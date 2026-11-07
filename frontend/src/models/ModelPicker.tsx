/**
 * Task 4.16: the model menu in the chat header, as in a chatbot. Gemini (with
 * the quota left today) and every local model pulled in Ollama (with its
 * size). A model that cannot answer now shows why and cannot be chosen.
 *
 * Task 4.19d: by default the menu lists only the models evaluated in Phase 3 (qwen3:4b and
 * Gemini). "Show models not evaluated" (remembered in localStorage) lists the others, each
 * labelled "not evaluated". The button also says "not evaluated" when such a model is chosen.
 */
import { ChevronDown, Cloud, Cpu, TriangleAlert } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import {
  DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuLabel, DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { cn } from '@/lib/utils'
import { decode, encode, isEvaluated, label, problemOf, quotaText } from './choice'
import type { Choice } from './choice'
import { saveChoice, useActiveModel } from './use-model'

function Item({ choice, title, note, problem }: {
  choice: Choice
  title: string
  note?: string
  problem?: string
}) {
  return (
    <DropdownMenuRadioItem value={encode(choice)} disabled={!!problem} className="items-start">
      <span className="grid">
        <span className="font-medium">{title}</span>
        {(problem ?? note) && (
          <span className={cn('text-xs', problem ? 'text-destructive' : 'text-muted-foreground')}>
            {problem ?? note}
          </span>
        )}
      </span>
    </DropdownMenuRadioItem>
  )
}

export const SHOW_ALL_KEY = 'nesy-show-unevaluated'

function readShowAll(): boolean {
  try {
    return localStorage.getItem(SHOW_ALL_KEY) === 'true'
  } catch {
    return false
  }
}

const NOT_EVALUATED = 'not evaluated'
const withNote = (...parts: (string | null | undefined | false)[]) => parts.filter(Boolean).join(', ') || undefined

export function ModelPicker() {
  const { choice, problem, models } = useActiveModel()
  const [showAll, setShowAllState] = useState(readShowAll)
  function setShowAll(on: boolean) {
    setShowAllState(on)
    try {
      localStorage.setItem(SHOW_ALL_KEY, String(on))
    } catch { /* private mode: the setting lasts for this page only */ }
  }

  if (models.isPending) {
    return <span className="text-muted-foreground text-sm" aria-busy>Loading models...</span>
  }
  if (models.isError || !models.data) {
    return (
      <Button variant="ghost" size="sm" onClick={() => models.refetch()}>
        <TriangleAlert aria-hidden className="text-destructive" /> Models unavailable, retry
      </Button>
    )
  }

  const data = models.data
  const llm = data.models.find((m) => m.mode === 'llm')
  const name = choice ? label(choice) : 'Choose a model'
  const where = choice?.mode === 'llm' ? 'cloud' : 'local'
  const unevaluated = !!choice && !isEvaluated(choice, data)
  // A Gemini with no model set is not "not evaluated": it is shown as before, with its reason.
  const llmUnevaluated = !!llm?.model && !llm.evaluated
  const showLlm = !!llm && (!llmUnevaluated || showAll)
  const locals = data.local_models.filter((m) => m.evaluated || showAll)
  const hidden = data.local_models.filter((m) => !m.evaluated).length + (llmUnevaluated ? 1 : 0)

  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="sm" aria-label={`Model: ${name}${choice ? ` (${where}${unevaluated ? `, ${NOT_EVALUATED}` : ''})` : ''}${problem ? `. ${problem}` : ''}`}
                className="max-w-56 rounded-full text-base font-medium sm:max-w-64">
          {problem ? <TriangleAlert aria-hidden className="text-amber-500" />
                   : choice?.mode === 'llm' ? <Cloud aria-hidden /> : <Cpu aria-hidden />}
          <span className="truncate">{name}</span>
          {unevaluated && (
            <span aria-hidden className="rounded-full border border-amber-600/40 bg-amber-100 px-1.5 text-[10px] font-medium text-amber-900 dark:bg-amber-400/15 dark:text-amber-200">
              {NOT_EVALUATED}
            </span>
          )}
          <ChevronDown aria-hidden className="opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-72 rounded-2xl">
        <DropdownMenuRadioGroup value={choice ? encode(choice) : ''}
                                onValueChange={(v) => { const c = decode(v); if (c) saveChoice(c) }}>
        {llm && showLlm && (
          <>
            <DropdownMenuLabel className="text-muted-foreground text-xs">Cloud</DropdownMenuLabel>
            <Item choice={{ mode: 'llm' }} title={`Gemini (${llm.model ?? 'server model'})`}
                  note={withNote(llmUnevaluated && NOT_EVALUATED, quotaText(data))}
                  problem={problemOf({ mode: 'llm' }, data)} />
            <DropdownMenuSeparator />
          </>
        )}
        <DropdownMenuLabel className="text-muted-foreground text-xs">Local (Ollama)</DropdownMenuLabel>
        {data.local_models.length === 0 && (
          <p className="text-muted-foreground px-2 py-1.5 text-xs">
            {data.models.find((m) => m.mode === 'slm')?.detail ?? 'No local model is pulled in Ollama.'}
          </p>
        )}
        {data.local_models.length > 0 && locals.length === 0 && (
          <p className="text-muted-foreground px-2 py-1.5 text-xs">No evaluated local model is pulled in Ollama.</p>
        )}
        {locals.map((m) => {
          const c: Choice = { mode: 'slm', model: m.name }
          const note = withNote(!m.evaluated && NOT_EVALUATED, m.parameter_size, m.default && 'server default')
          return <Item key={m.name} choice={c} title={m.name} note={note} problem={problemOf(c, data)} />
        })}
        </DropdownMenuRadioGroup>
        {hidden > 0 && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuCheckboxItem checked={showAll} onCheckedChange={(on) => setShowAll(on === true)}
                                      onSelect={(e) => e.preventDefault()} className="text-xs">
              Show models not evaluated ({hidden})
            </DropdownMenuCheckboxItem>
            <p className="text-muted-foreground px-2 pb-1.5 text-xs">
              The Phase 3 results were measured with qwen3:4b and Gemini only.
            </p>
          </>
        )}
        <DropdownMenuSeparator />
        <p className="text-muted-foreground px-2 py-1.5 text-xs">
          The chosen model only reads your question and words the answer. Every finding comes from
          the knowledge base and its rules.
        </p>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
