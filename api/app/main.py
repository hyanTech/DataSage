"""Routes de l'API DataSage."""

import logging
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.pipeline import answer_question
from app.config import Settings, get_settings
from app.db import get_agent_engine, get_engine
from app.etl.extract import ExtractError
from app.etl.load import ImportInProgressError, LoadError
from app.etl.run import run_import
from app.etl.sources import SOURCES, Source
from app.llm import LLMConfigurationError, LLMError, LLMProvider, get_llm
from app.logging_store import list_logs
from app.models import EtlRun

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="DataSage", version="0.1.0")


def get_source() -> Source:
    return SOURCES["carburants"]


Db = Annotated[Engine, Depends(get_engine)]
AgentDb = Annotated[Engine, Depends(get_agent_engine)]
Config = Annotated[Settings, Depends(get_settings)]
LLMDep = Annotated[LLMProvider, Depends(get_llm)]
SourceDep = Annotated[Source, Depends(get_source)]


class HealthOut(BaseModel):
    status: Literal["ok", "error"]
    database: Literal["ok", "unavailable"]


class AskIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class ChartOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: Literal["bar", "line"]
    x: str
    y: str


class AskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    answer: str
    sql: str | None
    columns: list[str]
    rows: list[list[str | int | float | bool | None]]
    chart: ChartOut | None
    refused: bool
    latency_ms: int


class LogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    question: str
    attempts: list[dict]
    sql: str | None
    row_count: int | None
    answer: str | None
    refused: bool
    error: str | None
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int


class EtlRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    status: Literal["success", "failed"]
    started_at: datetime
    finished_at: datetime
    report: dict | None
    error: str | None


class EtlStatusOut(BaseModel):
    last_run: EtlRunOut | None
    # Date des données affichées : un import en échec ne les modifie pas.
    last_success_at: datetime | None


@app.exception_handler(LLMError)
def handle_llm_error(_: Request, error: LLMError) -> JSONResponse:
    code = 503 if isinstance(error, LLMConfigurationError) else 502
    return JSONResponse(status_code=code, content={"detail": str(error)})


@app.exception_handler(OperationalError)
def handle_database_error(_: Request, error: OperationalError) -> JSONResponse:
    # Le détail reste dans les logs : il peut contenir l'hôte ou l'utilisateur.
    logger.error("Base de données indisponible", exc_info=error)
    return JSONResponse(status_code=503, content={"detail": "Base de données indisponible."})


@app.get("/health", responses={503: {"model": HealthOut}})
def health(engine: Db, response: Response) -> HealthOut:
    """État du service : 200 si la base répond, 503 sinon."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("Base de données indisponible")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthOut(status="error", database="unavailable")
    return HealthOut(status="ok", database="ok")


@app.post("/ask")
def ask(body: AskIn, engine: Db, agent_engine: AgentDb, llm: LLMDep, settings: Config) -> AskOut:
    """Traduit la question en SQL, le vérifie, l'exécute et renvoie la réponse."""
    return AskOut.model_validate(
        answer_question(body.question, engine, agent_engine, llm, settings)
    )


@app.get("/logs")
def get_logs(engine: Db, limit: Annotated[int, Query(ge=1, le=500)] = 50) -> list[LogOut]:
    """Dernières questions posées, de la plus récente à la plus ancienne."""
    return [LogOut.model_validate(log) for log in list_logs(engine, limit)]


@app.post("/etl/run")
def start_import(engine: Db, source: SourceDep) -> dict:
    """Lance un import et attend sa fin (quelques secondes). Renvoie le rapport de qualité."""
    try:
        return run_import(source, engine).to_dict()
    except ImportInProgressError as error:
        raise HTTPException(409, str(error)) from error
    except (ExtractError, LoadError) as error:
        raise HTTPException(502, str(error)) from error


@app.get("/etl/status")
def etl_status(engine: Db) -> EtlStatusOut:
    """Dernier import, réussi ou non, et date du dernier import réussi."""
    runs = select(EtlRun).order_by(EtlRun.id.desc()).limit(1)
    with Session(engine) as session:
        last = session.scalar(runs)
        success = session.scalar(runs.where(EtlRun.status == "success"))
        return EtlStatusOut(
            last_run=EtlRunOut.model_validate(last) if last else None,
            last_success_at=success.finished_at if success else None,
        )
