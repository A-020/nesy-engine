/**
 * Task 4.11: the API contract, written once as zod schemas.
 *
 * The TypeScript types are inferred from these schemas (z.infer), so the
 * runtime check and the compile-time types can never disagree.
 *
 * Source of truth on the backend:
 *   api/schemas.py           users, conversations, messages
 *   api/answer_view.py       the answer view (VIEW_VERSION "view-1.0")
 *   api/graph.py             view.graph, for the D3 attack graph (Task 4.17)
 *   api/sources.py           view.sources (Task 4.7)
 *   api/routers/models.py    GET /api/models (Task 4.8)
 *   api/routers/health.py    GET /api/health
 *   api/errors.py            every error body (Task 4.8)
 *
 * z.object() drops keys it does not know. The contract tests use this:
 * parse(fixture) must deep-equal the fixture, so a field the backend added,
 * removed or renamed fails the test (src/api/contract.test.ts).
 */
import { z } from 'zod'

// Task 4.20: no eval. Zod's fast path probes `new Function("")`; under the app's Content Security
// Policy (no 'unsafe-eval', frontend/csp.ts) the browser reports that probe as a violation, even
// though zod catches it. jitless skips the probe and the fast path (found by e2e/csp.spec.ts).
z.config({ jitless: true })

const str = z.string()
const nstr = z.string().nullable()
const strs = z.array(z.string())
const num = z.number()

// ------------------------------------------------------------------ errors (api/errors.py)

export const ErrorBody = z.object({
  detail: z.string(),
  code: z.string(),
  request_id: nstr,
  errors: z.array(z.object({ field: str, message: str })).optional(),
})
export type ErrorBody = z.infer<typeof ErrorBody>

// ------------------------------------------------------------------ users (Task 4.3)

export const User = z.object({
  id: str,
  email: str,
  display_name: str,
  role: z.enum(['admin', 'user']),
  created_at: str,
  last_login_at: nstr,
})
export type User = z.infer<typeof User>

// ------------------------------------------------------------------ answer view (view-1.0)

export const VIEW_VERSION = 'view-1.0'

export const Mode = z.enum(['slm', 'llm'])
export type Mode = z.infer<typeof Mode>

export const Status = z.enum(['ok', 'parse_error', 'out_of_scope', 'model_unavailable', 'error'])
export type Status = z.infer<typeof Status>

export const Intent = z.enum(['assess', 'verify', 'describe', 'out_of_scope'])
export type Intent = z.infer<typeof Intent>

export const Level = z.enum(['NONE', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'])
export type Level = z.infer<typeof Level>

export const Sentence = z.object({
  text: str,
  facts: strs,
  rules: strs, // rule IDs behind the cited facts: the sentence-to-rule highlight
  source: nstr, // "model" | "engine"
})
export type Sentence = z.infer<typeof Sentence>

export const Answer = z.object({
  text: nstr,
  source: nstr, // "model" | "fallback"
  error: nstr,
  sentences: z.array(Sentence),
  metrics: z.record(z.string(), num),
})
export type Answer = z.infer<typeof Answer>

export const FactRef = z.object({
  id: str,
  kind: str,
  finding: nstr,
  required: z.boolean().nullable(),
  rules: strs,
})
export type FactRef = z.infer<typeof FactRef>

export const Severity = z.object({ level: Level.nullable(), score: num.nullable(), method: nstr })
export type Severity = z.infer<typeof Severity>

export const Cve = z.object({
  id: str,
  cvss_score: num.nullable(),
  severity: nstr,
  published: nstr,
  cwe: strs,
  url: str,
  description: nstr,
})
export type Cve = z.infer<typeof Cve>

export const Finding = z.object({
  id: str,
  name: nstr,
  severity: Level.nullable(),
  score: num.nullable(),
  confidence: z.enum(['MEDIUM', 'HIGH']).nullable(),
  detected_by: strs,
  matched_indicators: strs,
  mitigations: strs,
  cves: z.object({ total: num, shown: num, items: z.array(Cve) }),
})
export type Finding = z.infer<typeof Finding>

export const Mitigation = z.object({ id: str, name: str })

export const Technique = z.object({
  id: str,
  name: nstr,
  exploits: strs,
  tactics: strs,
  mitigations: z.array(Mitigation),
})
export type Technique = z.infer<typeof Technique>

export const AttackChain = z.object({
  vulnerability: nstr,
  name: nstr,
  steps: z.array(z.object({ tactic: nstr, tactic_name: str, techniques: strs })),
})
export type AttackChain = z.infer<typeof AttackChain>

export const Closest = z.union([
  z.object({ no_evidence: z.literal(true), any_of: strs }),
  z.object({ no_evidence: z.literal(false), rule_id: str, progress: str, missing: strs }),
])

export const Verdict = z.object({
  goal: nstr,
  type: z.enum(['vulnerability', 'technique', 'tactic', 'unknown']).nullable(),
  name: nstr,
  proven: z.boolean(),
  proved_by: strs,
  closest: Closest.nullable(),
  reason: nstr,
  rules: z.array(
    z.object({ rule_id: str, satisfied: z.boolean(), progress: str, missing: strs }),
  ),
  supported_by: z.array(
    z.object({ goal: str, type: str, name: nstr, proven: z.boolean() }),
  ),
})
export type Verdict = z.infer<typeof Verdict>

const NamedRef = z.object({ id: str, name: str })

// describe: the raw KB data (language/describe.py lookup()). One of the keys is set.
export const LookupData = z.object({
  category: z
    .object({
      id: str,
      name: str,
      severity: nstr,
      cvss_range: z.union([str, z.array(z.union([str, num]))]).nullable(),
      cwes: strs,
      rules: strs,
      indicators: strs,
      techniques: z.array(NamedRef),
      tactics: strs,
      mitigations: strs,
    })
    .optional(),
  cwe: z.object({ id: str, name: str, categories: strs }).optional(),
  technique: z
    .object({
      id: str,
      name: str,
      is_subtechnique: z.boolean(),
      parent: NamedRef.nullable(),
      tactics: strs,
      categories: z.array(NamedRef),
      mitigations: z.array(Mitigation),
    })
    .optional(),
  tactic: z
    .object({ id: str, name: str, techniques: z.array(NamedRef), categories: z.array(NamedRef) })
    .optional(),
})

export const Lookup = z.object({
  resolved: z
    .object({ kind: str, id: str, name: str, method: str, categories: strs })
    .nullable(),
  aspects: strs.nullable(),
  overview: z.boolean().nullable(),
  data: LookupData.nullable(),
})
export type Lookup = z.infer<typeof Lookup>

export const Parameters = z.object({
  indicators: strs,
  unmatched: strs,
  normalisation: z.array(
    z.object({
      raw: str,
      canonical: nstr,
      method: z.enum(['EXACT', 'SYNONYM', 'FUZZY', 'UNMATCHED']),
      score: num,
    }),
  ),
  parser_trace: z.array(
    z.object({ raw: nstr, action: nstr, output: strs.nullable(), note: nstr }),
  ),
})
export type Parameters = z.infer<typeof Parameters>

export const Context = z.object({ carried: strs, added: strs, combined: strs })
export type Context = z.infer<typeof Context>

export const SourceKind = z.enum(['owasp', 'cwe', 'technique', 'tactic', 'mitigation', 'cve'])

export const Source = z.object({
  id: str,
  kind: SourceKind,
  title: str,
  publisher: str,
  url: str,
  cited: z.boolean(),
  facts: strs,
  sentences: z.array(num), // 1-based sentence numbers that cite it
})
export type Source = z.infer<typeof Source>

// ---- graph (api/graph.py)

export const NodeKind = z.enum(['indicator', 'rule', 'weakness', 'vulnerability', 'technique', 'tactic'])
export type NodeKind = z.infer<typeof NodeKind>

export const NodeStatus = z.enum([
  'matched', 'unused', 'fired', 'detected', // forward
  'present', 'missing', 'satisfied', 'unsatisfied', 'proven', 'not_proven', // backward
])
export type NodeStatus = z.infer<typeof NodeStatus>

export const GraphNode = z.object({
  id: str,
  kind: NodeKind,
  ref: str,
  label: str,
  layer: num, // index into graph.layers
  order: num, // position inside the layer, 0..n-1
  status: NodeStatus.optional(),
  url: str.optional(),
  severity: Level.optional(),
  score: num.optional(),
  progress: str.optional(),
})
export type GraphNode = z.infer<typeof GraphNode>

export const Relation = z.enum([
  'triggers', 'detects', 'exploited_by', 'serves', 'next', 'subtechnique_of', 'maps_to', 'leads_to',
])
export type Relation = z.infer<typeof Relation>

export const GraphEdge = z.object({
  source: str,
  target: str,
  relation: Relation,
  chain: nstr.optional(), // "next" edges: the vulnerability whose attack chain this is
})
export type GraphEdge = z.infer<typeof GraphEdge>

export const Graph = z.object({
  kind: z.enum(['forward', 'backward', 'lookup']),
  layers: z.array(NodeKind),
  nodes: z.array(GraphNode),
  edges: z.array(GraphEdge),
  root: nstr,
})
export type Graph = z.infer<typeof Graph>

// ---- audit trail

export const TraceStep = z.object({
  step: num,
  rule_id: str,
  via: nstr.optional(),
  // forward (engine/forward_engine.py)
  level: num.optional(),
  rule_type: str.optional(),
  conditions: strs.optional(),
  concluded: strs.optional(),
  explanation: str.optional(),
  // backward (engine/backward_engine.py)
  items: strs.optional(),
  outcome: str.optional(),
})
export type TraceStep = z.infer<typeof TraceStep>

export const RouteStep = z.object({
  stage: z.enum(['parse', 'format']),
  mode: Mode,
  used: str, // "slm" | "llm" | "engine"
  model: str,
  cached: z.boolean(),
  message: nstr,
})
export type RouteStep = z.infer<typeof RouteStep>

export const Audit = z.object({
  kind: z.enum(['forward', 'backward', 'lookup']).nullable(),
  result_hash: nstr,
  kb_fingerprint: nstr,
  rule_path: nstr,
  rules_fired: z.record(z.string(), num),
  trace: z.array(TraceStep),
  goal_resolution: z.unknown().nullable(),
  route: z.array(RouteStep),
  timings_ms: z.record(z.string(), num),
  versions: z.record(z.string(), z.string()),
})
export type Audit = z.infer<typeof Audit>

export const AnswerView = z.object({
  view_version: z.literal(VIEW_VERSION),
  run_id: nstr,
  status: Status,
  intent: Intent.nullable(),
  mode: Mode.nullable(),
  query: nstr,
  message: nstr,
  goal: nstr,
  topic: nstr,
  answer: Answer.nullable(),
  facts: z.array(FactRef),
  severity: Severity.nullable(),
  findings: z.array(Finding),
  techniques: z.array(Technique),
  attack_chains: z.array(AttackChain),
  verdict: Verdict.nullable(),
  lookup: Lookup.nullable(),
  parameters: Parameters.nullable(),
  context: Context.nullable(),
  sources: z.array(Source),
  graph: Graph.nullable(),
  audit: Audit.nullable(),
})
export type AnswerView = z.infer<typeof AnswerView>

// ------------------------------------------------------------------ chats (Tasks 4.4 to 4.6)

export const Message = z.object({
  id: str,
  role: z.enum(['user', 'assistant']),
  content: str,
  mode: Mode.nullable(),
  status: nstr,
  run_id: nstr,
  created_at: str,
  view: AnswerView.nullable(), // assistant answers only
  feedback: z.enum(['up', 'down']).nullable(), // Task 4.19a: the user's thumbs up or down
})
export type Message = z.infer<typeof Message>
export type Rating = 'up' | 'down'

// Task 4.19a: PUT .../messages/{id}/feedback
export const FeedbackReply = z.object({ rating: z.enum(['up', 'down']).nullable() })

export const Conversation = z.object({
  id: str,
  title: str,
  pinned: z.boolean(),
  created_at: str,
  updated_at: str,
})
export type Conversation = z.infer<typeof Conversation>

export const ConversationPage = z.object({
  items: z.array(Conversation),
  total: num,
  limit: num,
  offset: num,
})
export type ConversationPage = z.infer<typeof ConversationPage>

export const ConversationDetail = Conversation.extend({
  context_indicators: strs,
  messages: z.array(Message),
})
export type ConversationDetail = z.infer<typeof ConversationDetail>

// ------------------------------------------------------------------ models and quota (Task 4.8)

export const Quota = z.object({
  used: num.nullable(),
  remaining: num,
  limit: num.nullable(),
  resets_at: nstr,
})
export type Quota = z.infer<typeof Quota>

export const ModelInfo = z.object({
  mode: Mode,
  label: str,
  model: nstr,
  available: z.boolean(),
  detail: nstr,
  quota: Quota.nullable(),
  evaluated: z.boolean(), // Task 4.19d: measured in Phase 3 (EVALUATED_MODELS)
})
export type ModelInfo = z.infer<typeof ModelInfo>

// Task 4.16: a local model the user can choose (pulled in Ollama, able to generate text).
export const LocalModel = z.object({
  name: str,
  family: nstr,
  parameter_size: nstr,
  default: z.boolean(), // the server's default local model (SLM_MODEL)
  evaluated: z.boolean(), // Task 4.19d: measured in Phase 3 (EVALUATED_MODELS)
})
export type LocalModel = z.infer<typeof LocalModel>

export const Models = z.object({
  default: Mode,
  backend: z.enum(['neo4j', 'mock']),
  models: z.array(ModelInfo), // per mode: slm (Ollama status) and llm (Gemini, with quota)
  default_local: nstr,
  local_models: z.array(LocalModel),
})
export type Models = z.infer<typeof Models>

// ------------------------------------------------------------------ admin (Task 4.18)

const Counts = z.record(z.string(), num)

export const Stats = z.object({
  runs: num,
  by_mode: Counts,
  by_intent: Counts,
  by_status: Counts,
  by_model: Counts,
  by_source: Counts, // who wrote the wording: model, fallback (engine sentences)
  by_feedback: Counts, // Task 4.19a: thumbs up and down ("up", "down")
  latency_ms: z.object({ mean: num.nullable(), median: num.nullable(), p90: num.nullable() }),
  checker: z.object({
    answers: num,
    mean_acceptance_rate: num.nullable(),
    mean_final_coverage: num.nullable(),
    repaired_answers: num,
  }),
  users: z.object({ total: num, active: num, admins: num }),
  chats: num,
})
export type Stats = z.infer<typeof Stats>

// Task 4.20: gemini = may use Gemini (admins always; others when an admin approved them)
export const AdminUser = User.extend({ is_active: z.boolean(), chats: num, runs: num, gemini: z.boolean() })
export type AdminUser = z.infer<typeof AdminUser>

export const AdminUserPage = z.object({ items: z.array(AdminUser), total: num, limit: num, offset: num })
export type AdminUserPage = z.infer<typeof AdminUserPage>

export interface AdminUserUpdateBody {
  role?: 'admin' | 'user'
  is_active?: boolean
  gemini?: boolean // Task 4.20: approve or withdraw Gemini access
}

// ------------------------------------------------------------------ health (Task 4.1)

export const Check = z.object({ ok: z.boolean(), detail: nstr, latency_ms: num.nullable() })

export const Health = z.object({
  status: z.enum(['ok', 'degraded']),
  environment: str,
  checks: z.record(z.string(), Check),
  versions: z.record(z.string(), z.string()),
})
export type Health = z.infer<typeof Health>

// ------------------------------------------------------------------ SSE events (Task 4.5)

export const StageName = z.enum(['parse', 'reason', 'lookup', 'explain'])
export type StageName = z.infer<typeof StageName>

export const MessageEvent = z.object({ message: Message, title: str })
export const StageEvent = z.object({ stage: StageName, label: str })
export const DoneEvent = z.object({
  message: Message.nullable(), // null if the chat was deleted while answering
  context_indicators: strs.nullable(),
  quota: Quota.nullable(),
})
export const ErrorEvent = z.object({ detail: str, code: str, message: Message.nullable().optional() })

export type MessageEvent = z.infer<typeof MessageEvent>
export type StageEvent = z.infer<typeof StageEvent>
export type DoneEvent = z.infer<typeof DoneEvent>
export type ErrorEvent = z.infer<typeof ErrorEvent>

// ------------------------------------------------------------------ request bodies

export interface RegisterBody {
  email: string
  password: string
  display_name: string
}
export interface LoginBody {
  email: string
  password: string
}
export interface ConversationUpdateBody {
  title?: string
  pinned?: boolean
}
export interface ListParams {
  q?: string
  limit?: number
  offset?: number
}
export interface ExportParams {
  format: 'csv' | 'json'
  mode?: Mode
  intent?: Intent
  status?: string
  since?: string
  until?: string
}
