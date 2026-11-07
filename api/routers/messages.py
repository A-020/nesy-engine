"""Task 4.5: send a message and stream the answer.

    POST /api/conversations/{id}/messages     {"content": "...", "mode": "slm" | "llm"}

The reply is a Server-Sent Events (SSE) stream. Each event is one line
`event: <type>` and one line `data: <json>`:

    message   the saved user message (the chat bubble appears at once)
    stage     {"stage": "parse" | "reason" | "lookup" | "explain", "label": "..."}
    done      {"message": <saved assistant message, with "view": the answer view>,
               "context_indicators": [...],   the chat's follow-up context after this answer
               "quota": {...} | null}         Gemini quota after this answer (Task 4.8)
              The view (api/answer_view.py) holds the answer card, sources (4.7) and the
              graph. The full AskResponse is NOT sent; it stays in `runs`.
    error     {"detail": "...", "code": "answer_failed"}   (the assistant message is still saved)

    PUT /api/conversations/{id}/messages/{message_id}/feedback   {"rating": "up" | "down" | null}
              Task 4.19a: thumbs up or down on one answer. Stored per run (table feedback),
              so the rating stays with the evaluation record. null removes it.

A comment line (": ping") is sent every PING_S seconds while the model works,
so proxies and browsers do not close a quiet connection.

Why stream stages and not words?
    The Phase 3 formatter checks every sentence against the engine's facts
    BEFORE it is shown. Streaming raw words would show text that has not been
    checked yet. So the stages are streamed live, and the checked answer is
    sent once, complete. The interface then reveals it with a typing effect.

Follow-ups (Task 4.6): the chat's stored context indicators are passed to
ask(context=...). After an assess or verify answer, the chat's context
becomes the combined set the engine reasoned over. Other answers leave it
unchanged. DELETE /api/conversations/{id}/context clears it.

The work runs in a worker thread with its own database session. It saves the
run and the assistant message itself, so the answer is kept in the chat
history even if the user closes the tab while the model is still working.
"""
import asyncio
import json
import logging
import threading
from typing import Any, AsyncIterator, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from api.config import Settings
from api.db import Database, get_db
from api.deps import get_current_user, get_pool, get_service, settings_dep
from api.model_pool import local_models
from api.ollama_models import OllamaUnavailable
from api.models import Conversation, Feedback, Message, Run, User, may_use_gemini, utcnow
from api.routers.conversations import DEFAULT_TITLE, get_owned_conversation
from api.schemas import FeedbackIn, FeedbackOut, MessageOut, SendMessage
from api.quota import llm_quota
from api.answer_view import build_view
from api.stages import run_with_stages

router = APIRouter(prefix="/conversations", tags=["messages"])
log = logging.getLogger("nesy.api.messages")

PING_S = 15.0
TITLE_CHARS = 60
ERROR_TEXT = "Something went wrong while answering. Please try again."
GEMINI_NOT_ALLOWED = ("Gemini is available to administrators and approved users. "
                      "Ask an administrator for access, or choose the local model.")


# ---------------------------------------------------------------- helpers

def sse(event: str, data: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def title_from(text: str) -> str:
    """First message -> chat title: one line, cut at a word boundary."""
    text = " ".join(text.split())
    if len(text) <= TITLE_CHARS:
        return text
    cut = text[:TITLE_CHARS].rsplit(" ", 1)[0] or text[:TITLE_CHARS]
    return cut.rstrip(",.;:") + "..."


def to_json(obj: Any) -> Dict[str, Any]:
    """AskResponse (or its dict) -> plain JSON-safe dict for the database and the stream."""
    data = obj.model_dump() if hasattr(obj, "model_dump") else dict(obj)
    return json.loads(json.dumps(data, default=str))


def answer_text(response: Dict[str, Any]) -> str:
    """What the assistant bubble shows: the checked explanation, else the system message."""
    explanation = response.get("explanation") or {}
    return explanation.get("text") or response.get("message") or ERROR_TEXT


# ---------------------------------------------------------------- the worker

def new_context(old: List[str], response: Optional[Dict[str, Any]]) -> Optional[List[str]]:
    """The chat's context after this answer, or None to leave it unchanged."""
    if not response or response.get("status") != "ok":
        return None
    info = response.get("context")
    if not info:                                     # describe, out_of_scope
        return None
    return sorted(set(old) | set(info.get("combined") or []))


def answer_and_save(db: Database, service, *, conversation_id: str, user_id: str,
                    request_id: Optional[str], text: str, mode: Optional[str],
                    context: List[str], on_stage) -> Dict[str, Any]:
    """Runs in a worker thread. Returns {"message", "context_indicators", "quota"} plus
    the internal "response" (None when the answer failed; never sent), or raises."""
    try:
        result = run_with_stages(lambda: service.ask(text, mode=mode, context=context), on_stage)
        response = to_json(result)
        status_ = response.get("status", "ok")
        content = answer_text(response)
    except Exception:                               # noqa: BLE001  saved as an error answer
        log.exception("NeSyService.ask failed rid=%s", request_id)
        response, status_, content = None, "error", ERROR_TEXT

    with db.session() as s:
        run_id = None
        if response is not None:
            engine = response.get("engine") or {}
            run = Run(user_id=user_id, request_id=request_id, query=text,
                      mode=response.get("mode") or mode or "slm", status=status_,
                      intent=response.get("intent"), result_hash=engine.get("result_hash"),
                      total_ms=(response.get("timings_ms") or {}).get("total"),
                      response=response)
            s.add(run)
            s.flush()
            run_id = run.id
        out, chat_context = None, None
        chat = s.get(Conversation, conversation_id)
        if chat is not None:                         # the user may have deleted it meanwhile
            updated = new_context(context, response)
            if updated is not None:
                chat.context_indicators = updated
            chat_context = list(chat.context_indicators or [])
            msg = Message(conversation_id=conversation_id, role="assistant", content=content,
                          mode=(response or {}).get("mode") or mode, status=status_, run_id=run_id)
            s.add(msg)
            chat.updated_at = utcnow()
            s.flush()
            out = MessageOut.model_validate(msg).model_dump(mode="json")
            out["view"] = build_view(response, run_id)
        s.commit()                                   # the run is kept either way (evaluation)
    # The view is derived from the response, so the stored run stays unchanged.
    return {"message": out, "response": response, "context_indicators": chat_context,
            "quota": _quota(service)}


def _quota(service):
    try:
        return llm_quota(service)
    except Exception:                               # noqa: BLE001  never fail an answer for this
        log.exception("Reading the Gemini quota failed")
        return None


# ---------------------------------------------------------------- choosing the model (4.16)

def choose_service(body: SendMessage, pool, s: Settings):
    """The service for the chosen local model, or an HTTP error BEFORE anything is saved.

    No model: the default service, exactly as before. A model only applies to the local
    model (mode slm): Gemini always uses the model set on the server (LLM_MODEL).
    The system never picks another model by itself.
    """
    if body.model is None:
        return pool.base
    mode = body.mode or getattr(getattr(pool.base, "router", None), "default_mode", "slm")
    if mode != "slm":
        raise HTTPException(422, "A model can only be chosen for a local model. "
                                 "Gemini uses the model set on the server.")
    try:
        allowed = {str(m["name"]): m for m in local_models(pool, s)}
    except OllamaUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Ollama is not reachable, so a local model cannot answer. "
                            "Start Ollama, or choose Gemini.")
    if body.model not in allowed:
        listed = ", ".join(allowed) or "none"
        raise HTTPException(422, f"'{body.model}' is not a local model that can answer. "
                                 f"Pulled models: {listed}.")
    return pool.get(body.model, thinking=bool(allowed[body.model].get("thinking")))


# ---------------------------------------------------------------- the route

@router.post("/{conversation_id}/messages")
async def send_message(conversation_id: str, body: SendMessage, request: Request,
                       user: User = Depends(get_current_user),
                       db: Session = Depends(get_db),
                       s: Settings = Depends(settings_dep),
                       service=Depends(get_service),
                       pool=Depends(get_pool)) -> StreamingResponse:
    if len(body.content) > s.max_message_chars:
        raise HTTPException(422,
                            f"Message is too long (limit {s.max_message_chars} characters)")
    # Task 4.20: Gemini only for admins and approved users (the daily quota is shared).
    mode = body.mode or getattr(getattr(pool.base, "router", None), "default_mode", "slm")
    if mode == "llm" and not may_use_gemini(db, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, GEMINI_NOT_ALLOWED)
    service = choose_service(body, pool, s)

    # Everything that can fail with a normal HTTP error happens BEFORE the stream starts.
    chat = get_owned_conversation(conversation_id, user, db)
    user_msg = Message(conversation_id=chat.id, role="user", content=body.content, mode=body.mode)
    db.add(user_msg)
    if chat.title == DEFAULT_TITLE:
        chat.title = title_from(body.content)
    chat.updated_at = utcnow()
    db.commit()
    first = sse("message", {"message": MessageOut.model_validate(user_msg).model_dump(mode="json"),
                            "title": chat.title})

    loop = asyncio.get_running_loop()
    events: "asyncio.Queue[str]" = asyncio.Queue()

    def on_stage(stage: str, label: str) -> None:        # called from the worker thread
        loop.call_soon_threadsafe(events.put_nowait, sse("stage", {"stage": stage, "label": label}))

    kwargs = dict(conversation_id=chat.id, user_id=user.id,
                  request_id=getattr(request.state, "request_id", None),
                  text=body.content, mode=body.mode,
                  context=list(chat.context_indicators or []), on_stage=on_stage)
    app_db = request.app.state.db
    # A plain thread, not tied to this request: it finishes and saves even if
    # the browser disconnects and the stream below is cancelled.
    future: "asyncio.Future[Dict[str, Any]]" = loop.create_future()

    def work() -> None:
        try:
            result = answer_and_save(app_db, service, **kwargs)
            loop.call_soon_threadsafe(_resolve, future, result, None)
        except Exception as exc:                          # noqa: BLE001  (database failure)
            log.exception("Saving the answer failed")
            loop.call_soon_threadsafe(_resolve, future, None, exc)

    threading.Thread(target=work, name=f"answer-{chat.id[:8]}", daemon=True).start()

    async def stream() -> AsyncIterator[str]:
        yield first
        while True:
            getter = asyncio.ensure_future(events.get())
            done, _ = await asyncio.wait({getter, future}, timeout=PING_S,
                                         return_when=asyncio.FIRST_COMPLETED)
            if getter in done:
                yield getter.result()
                continue
            getter.cancel()
            if future in done:
                while not events.empty():                 # stages that arrived just before the end
                    yield events.get_nowait()
                if future.exception() is not None:
                    yield sse("error", {"detail": ERROR_TEXT, "code": "answer_failed"})
                    return
                result = future.result()
                if result["response"] is None:
                    yield sse("error", {"detail": ERROR_TEXT, "code": "answer_failed",
                                        "message": result["message"]})
                else:
                    yield sse("done", {k: v for k, v in result.items() if k != "response"})
                return
            yield ": ping\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",          # stop nginx from holding the stream back
    })


def _resolve(future: "asyncio.Future", result, exc) -> None:
    if future.done():
        return
    if exc is not None:
        future.set_exception(exc)
    else:
        future.set_result(result)


# ---------------------------------------------------------------- feedback (Task 4.19a)

@router.put("/{conversation_id}/messages/{message_id}/feedback", response_model=FeedbackOut)
def rate_answer(conversation_id: str, message_id: str, body: FeedbackIn,
                user: User = Depends(get_current_user),
                db: Session = Depends(get_db)) -> FeedbackOut:
    """Thumbs up or down on one answer. Another user's chat or message answers 404.
    A message without a run (the user's own message, or a failed answer) answers 409."""
    get_owned_conversation(conversation_id, user, db)
    msg = db.get(Message, message_id)
    if msg is None or msg.conversation_id != conversation_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found.")
    if msg.role != "assistant" or msg.run_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only an answer can be rated.")
    fb = db.get(Feedback, msg.run_id)
    if body.rating is None:
        if fb is not None:
            db.delete(fb)
    elif fb is None:
        db.add(Feedback(run_id=msg.run_id, user_id=user.id, rating=body.rating))
    else:
        fb.rating = body.rating
    db.commit()
    return FeedbackOut(rating=body.rating)
