"""Task 3.9: one entry point for the FastAPI backend (Phase 4).

    service = NeSyService.from_neo4j()          # once, at startup
    response = service.ask("My login page has no rate limiting", mode="slm")
    return response.model_dump()                # JSON for the React interface

Flow for one request:

    text --(router.parse, chosen model)--> parsed input
         assess       --> forward chaining  --> payload --> fact units
         verify       --> backward chaining --> proof   --> fact units
         describe     --> KB lookup (no inference) --> fact units
         out_of_scope --> no engine run
    fact units --(router.explain, chosen model)--> cited explanation

The response carries everything the interface needs: the status and any
message for the user, the parsed input with its trace, the full engine
result (the audit trail, never touched by a model), the cited explanation
with each sentence's fact IDs, the route steps, timings and versions.

Follow-up messages (Task 4.6):
    ask(text, mode, context=[...]) takes the canonical KB indicators found
    earlier in the same chat. For assess and verify, the engine reasons over
    the context plus the new indicators. describe and out_of_scope ignore it.
    The response's `context` field reports what was carried, what was added
    and the combined set, so the interface can show every fact the engine used.
    Without `context`, ask() behaves exactly as in Task 3.9.
"""
import hashlib
import json
import time
from typing import Callable, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict

from language import prompts
from language import describe
from language import kb_names
from language.cited_formatter import CHECKER_VERSION, PROMPT_VERSION as CITE_VERSION
from language.router import RouteStep, Router
from language.schema import SCHEMA_VERSION
from language.verify_facts import build_verify_facts

Status = Literal["ok", "parse_error", "out_of_scope", "model_unavailable"]

OUT_OF_SCOPE_MESSAGE = ("This system answers questions about web application security. "
                        "You can describe your application's weaknesses (for example, \"the "
                        "login page has no rate limiting\"), ask whether an OWASP category, MITRE "
                        "technique or tactic applies to it (for example, \"Is my app open to A03? "
                        "Inputs are not sanitised.\"), or ask about a category, CWE, technique or "
                        "tactic (for example, \"What is the severity of broken access control?\").")
PARSE_ERROR_MESSAGE = "The question could not be understood. Please rephrase it."


class AskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Status
    query: str
    mode: str
    intent: Optional[str] = None
    goal: Optional[str] = None
    topic: Optional[str] = None             # describe: the KB entry the answer is about
    message: Optional[str] = None           # shown to the user when not None
    parsed: Optional[dict] = None           # ParsedInput: indicators + trace of every decision
    engine: Optional[dict] = None           # {"kind", "result_hash", "result"}: the audit trail
    explanation: Optional[dict] = None      # CitedExplanation: sentences + fact IDs + rules
    route: List[RouteStep] = []
    timings_ms: Dict[str, int] = {}
    versions: Dict[str, str] = {}
    # Task 4.6: {"carried": [...], "added": [...], "combined": [...]} canonical KB
    # indicators. Set only for assess and verify; None for the other intents.
    context: Optional[Dict[str, List[str]]] = None


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def _context_report(carried: List[str], combined: List[str]) -> Dict[str, List[str]]:
    carried_set = set(carried)
    return {"carried": sorted(carried_set),
            "added": sorted(set(combined) - carried_set),
            "combined": sorted(set(combined))}


class NeSyService:
    def __init__(self, pipeline, router: Router,
                 prove_fn: Callable, payload_fn: Callable):
        """`pipeline` provides analyse(), kb and normaliser (Phase 2).
        `prove_fn(kb, goal, indicators)` is backward chaining, `payload_fn(result)`
        is to_llm_payload. Passed in so the service can be tested without Neo4j."""
        self.pipeline = pipeline
        self.router = router
        # Checker 1.6: the ID-name pairing check needs every KB name (language/kb_names.py).
        if getattr(pipeline, "kb", None) is not None:
            kb_names.use_kb(pipeline.kb)
        self.prove = prove_fn
        self.payload = payload_fn

    @classmethod
    def from_neo4j(cls) -> "NeSyService":
        from engine.backward_engine import prove
        from engine.pipeline import Pipeline, to_llm_payload
        pipeline = Pipeline.from_neo4j()
        return cls(pipeline, Router.from_config(pipeline.normaliser), prove, to_llm_payload)

    @staticmethod
    def versions() -> Dict[str, str]:
        return {"schema": SCHEMA_VERSION, "parser_prompts": prompts.PROMPT_VERSION,
                "cite_prompt": CITE_VERSION, "describe_prompt": describe.DESCRIBE_VERSION,
                "checker": CHECKER_VERSION}

    def ask(self, text: str, mode: Optional[str] = None,
            context: Optional[List[str]] = None) -> AskResponse:
        """`context`: canonical KB indicators from earlier messages in the chat (Task 4.6)."""
        start = time.perf_counter()
        carried = sorted(set(context or []))
        mode = self.router._mode(mode)
        base = {"query": text, "mode": mode, "versions": self.versions()}
        timings: Dict[str, int] = {}

        t = time.perf_counter()
        parsed, parse_step = self.router.parse(text, mode)
        timings["parse"] = _ms(t)
        route = [parse_step]

        if not parsed.ok:
            status = "model_unavailable" if parse_step.message else "parse_error"
            timings["total"] = _ms(start)
            return AskResponse(status=status, message=parse_step.message or PARSE_ERROR_MESSAGE,
                               parsed=parsed.model_dump(), route=route, timings_ms=timings, **base)

        if parsed.intent == "out_of_scope":
            timings["total"] = _ms(start)
            return AskResponse(status="out_of_scope", intent="out_of_scope", message=OUT_OF_SCOPE_MESSAGE,
                               parsed=parsed.model_dump(), route=route, timings_ms=timings, **base)

        t = time.perf_counter()
        goal, topic, system = parsed.goal, None, None
        kb = self.pipeline.kb
        context_info = None
        if parsed.intent == "assess":
            # Canonical context terms match the KB exactly, so the normaliser keeps them.
            result = self.pipeline.analyse(list(parsed.indicators) + carried)
            engine = {"kind": "forward", "result_hash": result.get("result_hash") or _hash(result),
                      "result": result}
            payload, facts = self.payload(result), None
            if carried:
                engine["context"] = carried
            combined = (result.get("input") or {}).get("indicators", [])
            context_info = _context_report(carried, combined)
        elif parsed.intent == "verify":
            goal, note = describe.resolve_goal(kb, parsed.goal, text)
            norm = self.pipeline.normaliser.normalise(list(parsed.indicators) + carried)
            proof = self.prove(kb, goal, norm["indicators"])
            engine = {"kind": "backward", "result_hash": _hash(proof), "result": proof,
                      "unmatched": norm["unmatched"]}
            if carried:
                engine["context"] = carried
            context_info = _context_report(carried, norm["indicators"])
            if note:
                engine["goal_resolution"] = note
            facts = build_verify_facts(proof, norm["unmatched"])
            payload = {"verify": goal, "facts": [f.text for f in facts]}   # cache key only
        else:   # describe: read the KB, no inference
            target, label = describe.resolve_topic(kb, parsed.topic, text)
            aspects, overview = describe.detect_aspects(text, target.kind if target else "category",
                                                         target.name if target else "")
            data = describe.lookup(kb, target)
            facts = describe.build_describe_facts(target, data, aspects, label)
            topic = target.id if target else label
            result = {"topic": parsed.topic, "resolved": target.model_dump() if target else None,
                      "aspects": aspects, "overview": overview, "data": data}
            engine = {"kind": "lookup", "result_hash": describe.data_hash(result), "result": result}
            payload = {"describe": topic, "prompt": describe.DESCRIBE_VERSION,
                       "facts": [f.text for f in facts]}                    # cache key only
            system = describe.SYSTEM
        timings["engine"] = _ms(t)

        t = time.perf_counter()
        explanation, explain_step = self.router.explain(payload, mode, facts=facts, system=system)
        timings["explain"] = _ms(t)
        route.append(explain_step)
        timings["total"] = _ms(start)

        return AskResponse(status="ok", intent=parsed.intent, goal=goal, topic=topic,
                           message=explain_step.message, parsed=parsed.model_dump(), engine=engine,
                           explanation=explanation.model_dump(), route=route, timings_ms=timings,
                           context=context_info, **base)
