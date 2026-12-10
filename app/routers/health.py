"""Process health."""

from __future__ import annotations

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import HealthResponse
from app.services.health import build_health

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Database, tables, and model")
def health(request: Request, session: Annotated[Session, Depends(get_db)]) -> JSONResponse:
    artifact = cast(dict[str, Any] | None, request.app.state.artifact)
    body = build_health(session, artifact)
    status_code = 200 if body.status == "ok" else 503
    return JSONResponse(status_code=status_code, content=body.model_dump())
