"""Outils communs : lignes d'exemple et base PostgreSQL de test."""

import os
from pathlib import Path

import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError

from app.config import get_settings
from app.etl.sources import FuelPricesSource
from app.llm import LLMResult

ALEMBIC_INI = Path(__file__).parent.parent / "alembic.ini"


def make_raw(*rows: dict) -> pd.DataFrame:
    """Fabrique un flux brut : chaque ligne part d'une station valide, sans aucun prix."""
    default = dict.fromkeys(FuelPricesSource.columns) | {
        "id": 78000001,
        "pop": "R",
        "geom": {"lon": 2.13, "lat": 48.80},
        "adresse": "1 rue de la Paix",
        "cp": "78000",
        "ville": "Versailles",
        "code_departement": "78",
        "departement": "Yvelines",
        "code_region": "11",
        "region": "Île-de-France",
    }
    return pd.DataFrame([default | row for row in rows])


@pytest.fixture(scope="session")
def test_engine() -> Engine:
    """Crée une base séparée avec les vraies migrations, sans toucher aux données importées."""
    url = get_settings().database_url
    name = f"{url.database}_test"
    admin = create_engine(url, isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 3})
    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    except OperationalError:
        if os.environ.get("CI"):
            raise
        pytest.skip("PostgreSQL indisponible : lancez « docker compose up -d db »")

    engine = create_engine(url.set(database=name))
    with engine.connect() as conn:
        config = Config(ALEMBIC_INI)
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
    return engine


@pytest.fixture
def engine(test_engine: Engine) -> Engine:
    """Base de test vidée avant chaque test."""
    with test_engine.begin() as conn:
        conn.execute(
            text("TRUNCATE stations, current_prices, price_history, etl_runs, question_logs")
        )
    return test_engine


@pytest.fixture
def agent_engine(engine: Engine) -> Engine:
    """Compte en lecture seule de l'agent, sur la base de test."""
    url = get_settings().agent_database_url.set(database=engine.url.database)
    agent = create_engine(url)
    yield agent
    agent.dispose()


class FakeLLM:
    """Renvoie les réponses prévues, dans l'ordre, et garde les questions reçues."""

    def __init__(self, *replies: str | Exception) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    def generate(self, system: str, user: str) -> LLMResult:
        self.prompts.append(user)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return LLMResult(reply, input_tokens=1000, output_tokens=100)
