/**
 * Task 4.16: the model menu in the chat header, as in a chatbot. Gemini (with
 * the quota left today) and every local model pulled in Ollama (with its
 * size). A model that cannot answer now shows why and cannot be chosen.
 */
import { ChevronDown, Cloud, Cpu, TriangleAlert } from 'lucide-react'

import { Button } from '@/components/ui/button'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem,
  DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { cn } from '@/lib/utils'
import { decode, encode, label, problemOf, quotaText } from './choice'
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

export function ModelPicker() {
  const { choice, problem, models } = useActiveModel()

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

  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="sm" aria-label={`Model: ${name}${choice ? ` (${where})` : ''}${problem ? `. ${problem}` : ''}`}
                className="max-w-56 rounded-full text-base font-medium sm:max-w-64">
          {problem ? <TriangleAlert aria-hidden className="text-amber-500" />
                   : choice?.mode === 'llm' ? <Cloud aria-hidden /> : <Cpu aria-hidden />}
          <span className="truncate">{name}</span>
          <ChevronDown aria-hidden className="opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-72 rounded-2xl">
        <DropdownMenuRadioGroup value={choice ? encode(choice) : ''}
                                onValueChange={(v) => { const c = decode(v); if (c) saveChoice(c) }}>
        {llm && (
          <>
            <DropdownMenuLabel className="text-muted-foreground text-xs">Cloud</DropdownMenuLabel>
            <Item choice={{ mode: 'llm' }} title={`Gemini (${llm.model ?? 'server model'})`}
                  note={quotaText(data)} problem={problemOf({ mode: 'llm' }, data)} />
            <DropdownMenuSeparator />
          </>
        )}
        <DropdownMenuLabel className="text-muted-foreground text-xs">Local (Ollama)</DropdownMenuLabel>
        {data.local_models.length === 0 && (
          <p className="text-muted-foreground px-2 py-1.5 text-xs">
            {data.models.find((m) => m.mode === 'slm')?.detail ?? 'No local model is pulled in Ollama.'}
          </p>
        )}
        {data.local_models.map((m) => {
          const c: Choice = { mode: 'slm', model: m.name }
          const note = [m.parameter_size, m.default ? 'server default' : null].filter(Boolean).join(', ')
          return <Item key={m.name} choice={c} title={m.name}
                       note={note || undefined} problem={problemOf(c, data)} />
        })}
        </DropdownMenuRadioGroup>
        <DropdownMenuSeparator />
        <p className="text-muted-foreground px-2 py-1.5 text-xs">
          The chosen model only reads your question and words the answer. Every finding comes from
          the knowledge base and its rules.
        </p>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
