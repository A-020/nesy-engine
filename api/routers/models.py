"""Task 4.8: model status and Gemini quota for the model menu (Task 4.16).

    GET /api/models   (signed in)

    {"default": "slm", "backend": "neo4j", "models": [
        {"mode": "slm", "label": "Local model (SLM)", "model": "qwen3:4b",
         "available": true, "detail": null, "quota": null},
        {"mode": "llm", "label": "Gemini (LLM)", "model": "...",
         "available": true, "detail": null,
         "quota": {"used": 3, "remaining": 17, "limit": 20, "resets_at": "..."}}]}

The quota comes from GeminiProvider.remaining_requests(), the single counter.
"available" uses the router's own check, so a model shown as available will
not be refused for quota when the user sends the next message. The user still
picks the model: this endpoint never chooses one.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.config import Settings
from api.deps import get_current_user, get_service, settings_dep
from api.models import User
from api.quota import model_status
from api.routers.health import check_ollama, run_checks

router = APIRouter(tags=["models"])


class Quota(BaseModel):
    used: Optional[int] = None
    remaining: int
    limit: Optional[int] = None
    resets_at: Optional[str] = None


class ModelInfo(BaseModel):
    mode: str
    label: str
    model: Optional[str] = None
    available: bool
    detail: Optional[str] = None
    quota: Optional[Quota] = None


class ModelsResponse(BaseModel):
    default: str
    backend: str
    models: List[ModelInfo]


@router.get("/models", response_model=ModelsResponse)
def list_models(user: User = Depends(get_current_user), s: Settings = Depends(settings_dep),
                service=Depends(get_service)) -> Dict[str, Any]:
    def ollama():
        return run_checks({"ollama": lambda: check_ollama(s)})["ollama"]     # hard time limit
    return model_status(service, ollama_check=ollama)
