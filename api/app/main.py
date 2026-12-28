"""Routes de l'API DataSage."""

import logging
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Response, status
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.db import get_engine

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="DataSage", version="0.1.0")


class HealthOut(BaseModel):
    status: Literal["ok", "error"]
    database: Literal["ok", "unavailable"]


@app.get("/health", responses={503: {"model": HealthOut}})
def health(engine: Annotated[Engine, Depends(get_engine)], response: Response) -> HealthOut:
    """État du service : 200 si la base répond, 503 sinon."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError:
        # Le détail reste dans les logs : il peut contenir l'hôte ou l'utilisateur.
        logger.exception("Base de données indisponible")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthOut(status="error", database="unavailable")
    return HealthOut(status="ok", database="ok")
