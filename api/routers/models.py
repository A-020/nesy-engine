"""Tasks 4.8 and 4.16: what the model menu shows.

    GET /api/models   (signed in)

    {"default": "slm", "backend": "neo4j",
     "models": [
        {"mode": "slm", "label": "Local model (SLM)", "model": "llama3.2:3b",
         "available": true, "detail": null, "quota": null},
        {"mode": "llm", "label": "Gemini (LLM)", "model": "gemini-3.5-flash-lite",
         "available": true, "detail": null,
         "quota": {"used": 3, "remaining": 17, "limit": 20, "resets_at": "..."}}],
     "default_local": "llama3.2:3b",
     "local_models": [{"name": "qwen3:4b", "family": "qwen3", "parameter_size": "4.0B",
                       "default": false}, ...]}

The menu offers Gemini (the model set on the server) and every local model
pulled in Ollama that can generate text (Task 4.16).

Task 4.19d: every model has `evaluated` (its name is in EVALUATED_MODELS, by default the
Phase 3 models qwen3:4b and gemini-3.5-flash-lite). The menu shows evaluated models by
default; the others stay available behind a setting, labelled "not evaluated". The user picks one per
message; the system never chooses one by itself.

`models[mode=slm].available` is true when Ollama answers and at least one
local model can be chosen. The Gemini quota comes from
GeminiProvider.remaining_requests(), the single counter (Task 4.8).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from pydantic import BaseModel

from api.config import Settings
from api.deps import get_current_user, get_pool, settings_dep
from api.model_pool import local_models
from api.db import get_db
from api.models import User, may_use_gemini
from api.ollama_models import OllamaUnavailable
from api.quota import model_status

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
    evaluated: bool = False          # Task 4.19d: measured in Phase 3


class LocalModel(BaseModel):
    name: str
    family: Optional[str] = None
    parameter_size: Optional[str] = None
    default: bool = False
    evaluated: bool = False          # Task 4.19d: measured in Phase 3


class ModelsResponse(BaseModel):
    default: str
    backend: str
    models: List[ModelInfo]
    default_local: Optional[str] = None
    local_models: List[LocalModel] = []


@router.get("/models", response_model=ModelsResponse)
def list_models(user: User = Depends(get_current_user), s: Settings = Depends(settings_dep),
                pool=Depends(get_pool), db: Session = Depends(get_db)) -> Dict[str, Any]:
    status = model_status(pool.base)
    default = pool.default_model
    try:
        local, reachable = local_models(pool, s), True
    except OllamaUnavailable:
        local, reachable = [], False

    for entry in status["models"]:
        if entry["mode"] == "slm" and entry["available"]:
            if not reachable:
                entry["available"], entry["detail"] = False, "Ollama is not reachable"
            elif not local:
                entry["available"], entry["detail"] = False, "No local model is pulled in Ollama"
            elif default not in {m["name"] for m in local}:
                entry["detail"] = f"The default {default} is not pulled; choose another local model"

    # Task 4.20: Gemini only for admins and approved users; the menu shows why.
    if not may_use_gemini(db, user):
        for entry in status["models"]:
            if entry["mode"] == "llm":
                entry["available"], entry["detail"] = False, "Ask an administrator for Gemini access"
    evaluated = s.evaluated()
    for entry in status["models"]:
        entry["evaluated"] = entry.get("model") in evaluated
    status["default_local"] = default
    status["local_models"] = [{**m, "default": m["name"] == default, "evaluated": m["name"] in evaluated}
                              for m in local]
    return status
