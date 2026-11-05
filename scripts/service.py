"""Task 3.9: one entry point for the FastAPI backend (Phase 4).

    service = NeSyService.from_neo4j()          # once, at startup
    response = service.ask("My login page has no rate limiting", mode="slm")
    return response.model_dump()                # JSON for the React interface

Flow for one request:

    text --(router.parse, chosen model)--> parsed input
         assess       --> forward chaining  --> payload --> fact units
         verify       --> backward chaining --> proof   --> fact units
         out_of_scope --> no engine run
    fact units --(router.explain, chosen model)--> cited explanation

The response carries everything the interface needs: the status and any
message for the user, the parsed input with its trace, the full engine
result (the audit trail, never touched by a model), the cited explanation
with each sentence's fact IDs, the route steps, timings and versions.
"""
import hashlib
import json
import time
from typing import Callable, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict

from language import prompts
from language.cited_formatter import CHECKER_VERSION, PROMPT_VERSION as CITE_VERSION
from language.router import RouteStep, Router
from language.schema import SCHEMA_VERSION
from language.verify_facts import build_verify_facts

Status = Literal["ok", "parse_error", "out_of_scope", "model_unavailable"]

OUT_OF_SCOPE_MESSAGE = ("This system analyses web application security weaknesses only. "
                        "Describe your application, or ask about an OWASP category, "
                        "a MITRE technique or a tactic.")
PARSE_ERROR_MESSAGE = "The question could not be understood. Please rephrase it."


class AskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Status
    query: str
    mode: str
    intent: Optional[str] = None
    goal: Optional[str] = None
    message: Optional[str] = None           # shown to the user when not None
    parsed: Optional[dict] = None           # ParsedInput: indicators + trace of every decision
    engine: Optional[dict] = None           # {"kind", "result_hash", "result"}: the audit trail
    explanation: Optional[dict] = None      # CitedExplanation: sentences + fact IDs + rules
    route: List[RouteStep] = []
    timings_ms: Dict[str, int] = {}
    versions: Dict[str, str] = {}


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


class NeSyService:
    def __init__(self, pipeline, router: Router,
                 prove_fn: Callable, payload_fn: Callable):
        """`pipeline` provides analyse(), kb and normaliser (Phase 2).
        `prove_fn(kb, goal, indicators)` is backward chaining, `payload_fn(result)`
        is to_llm_payload. Passed in so the service can be tested without Neo4j."""
        self.pipeline = pipeline
        self.router = router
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
                "cite_prompt": CITE_VERSION, "checker": CHECKER_VERSION}

    def ask(self, text: str, mode: Optional[str] = None) -> AskResponse:
        start = time.perf_counter()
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
        if parsed.intent == "assess":
            result = self.pipeline.analyse(parsed.indicators)
            engine = {"kind": "forward", "result_hash": result.get("result_hash") or _hash(result),
                      "result": result}
            payload, facts = self.payload(result), None
        else:   # verify
            norm = self.pipeline.normaliser.normalise(parsed.indicators)
            proof = self.prove(self.pipeline.kb, parsed.goal, norm["indicators"])
            engine = {"kind": "backward", "result_hash": _hash(proof), "result": proof,
                      "unmatched": norm["unmatched"]}
            facts = build_verify_facts(proof, norm["unmatched"])
            payload = {"verify": parsed.goal, "facts": [f.text for f in facts]}   # cache key only
        timings["engine"] = _ms(t)

        t = time.perf_counter()
        explanation, explain_step = self.router.explain(payload, mode, facts=facts)
        timings["explain"] = _ms(t)
        route.append(explain_step)
        timings["total"] = _ms(start)

        return AskResponse(status="ok", intent=parsed.intent, goal=parsed.goal,
                           message=explain_step.message, parsed=parsed.model_dump(), engine=engine,
                           explanation=explanation.model_dump(), route=route, timings_ms=timings,
                           **base)
