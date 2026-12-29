"""Routes de l'API, avec un LLM simulé et une vraie base de test."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agent.answer import FAILURE, REFUSAL
from app.config import Settings, get_settings
from app.db import get_agent_engine, get_engine
from app.etl.load import LOCK_ID
from app.etl.run import run_import
from app.llm import LLMConfigurationError, LLMError, get_llm
from app.main import app, get_source
from tests.conftest import FakeLLM
from tests.test_import import FakeSource, row

CHEAPEST = json.dumps(
    {
        "sql": "SELECT s.city AS ville, p.price AS prix FROM current_prices p "
        "JOIN stations s ON s.id = p.station_id WHERE p.fuel = 'Gazole' ORDER BY p.price",
        "answer": "Le gazole le moins cher est à {ville} : {prix} €/L.",
        "chart": {"type": "bar", "x": "ville", "y": "prix"},
    }
)
QUESTION = {"question": "Où est le gazole le moins cher ?"}


@pytest.fixture
def client(engine, agent_engine):
    run_import(FakeSource(row(1, 1.9), row(2, 1.8, ville="Sèvres")), engine)
    settings = Settings(_env_file=None, llm_price_input=1, llm_price_output=2)
    app.dependency_overrides = {
        get_engine: lambda: engine,
        get_agent_engine: lambda: agent_engine,
        get_settings: lambda: settings,
        get_source: lambda: FakeSource(row(1, 1.7)),
    }
    yield TestClient(app)
    app.dependency_overrides = {}


def ask(client: TestClient, *replies: str | Exception) -> tuple[httpx.Response, FakeLLM]:
    llm = FakeLLM(*replies)
    app.dependency_overrides[get_llm] = lambda: llm
    return client.post("/ask", json=QUESTION), llm


def last_log(client: TestClient) -> dict:
    return client.get("/logs").json()[0]


def test_question_simple(client):
    response, _ = ask(client, CHEAPEST)
    body = response.json()
    assert response.status_code == 200
    assert body["answer"] == "Le gazole le moins cher est à Sèvres : 1,800 €/L."
    assert body["columns"] == ["ville", "prix"]
    assert body["rows"] == [["Sèvres", 1.8], ["Versailles", 1.9]]
    assert body["chart"] == {"type": "bar", "x": "ville", "y": "prix"}
    assert body["sql"].endswith("LIMIT 500")
    assert body["refused"] is False

    log = last_log(client)
    assert log["sql"] == body["sql"]
    assert log["row_count"] == 2
    assert log["attempts"][0]["stage"] == "ok"
    assert log["cost_usd"] == pytest.approx(0.0012)


def test_refus_du_llm(client):
    response, llm = ask(client, '{"refused": true}')
    body = response.json()
    assert (body["answer"], body["refused"], body["sql"]) == (REFUSAL, True, None)
    assert len(llm.prompts) == 1
    assert last_log(client)["refused"] is True


@pytest.mark.parametrize(
    ("bad", "stage", "problem"),
    [
        ('{"sql": "SELECT x.prix FROM stations x"}', "validator", "prix"),
        ('{"sql": "SELECT s.price FROM stations s"}', "database", "does not exist"),
        ("Bonjour", "format", "JSON"),
    ],
)
def test_une_correction_avec_le_message_d_erreur(client, bad, stage, problem):
    response, llm = ask(client, bad, CHEAPEST)
    assert response.json()["refused"] is False
    assert problem in llm.prompts[1]
    assert [a["stage"] for a in last_log(client)["attempts"]] == [stage, "ok"]


def test_requete_dangereuse_jamais_executee(client, engine):
    delete = '{"sql": "DELETE FROM stations", "answer": "Fait."}'
    response, llm = ask(client, delete, delete, CHEAPEST)
    body = response.json()
    assert (body["answer"], body["refused"], body["sql"], body["rows"]) == (FAILURE, True, None, [])
    assert len(llm.prompts) == 2  # une seule correction
    # Le motif du refus est journalisé.
    attempt = last_log(client)["attempts"][0]
    assert attempt["sql"] == "DELETE FROM stations"
    assert "SELECT" in attempt["problem"]
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM stations")) == 2


@pytest.mark.parametrize(
    ("error", "code"),
    [(LLMError("Groq est injoignable."), 502), (LLMConfigurationError("Clé"), 503)],
)
def test_panne_du_llm_journalisee(client, error, code):
    response, _ = ask(client, error)
    assert response.status_code == code
    assert response.json() == {"detail": str(error)}
    assert str(error) in last_log(client)["error"]


@pytest.mark.parametrize("question", ["", "  a  ", "x" * 501])
def test_question_invalide(client, question):
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    assert client.post("/ask", json={"question": question}).status_code == 422


def test_import_manuel_et_statut(client):
    assert client.get("/etl/status").json()["last_run"]["report"]["prices_loaded"] == 2
    assert client.post("/etl/run").json()["prices_loaded"] == 1
    status = client.get("/etl/status").json()
    assert status["last_run"]["status"] == "success"
    assert status["last_success_at"] == status["last_run"]["finished_at"]


def test_import_en_echec_garde_la_date_du_dernier_succes(client):
    before = client.get("/etl/status").json()["last_success_at"]
    app.dependency_overrides[get_source] = lambda: FakeSource(row(1, price=0))
    assert client.post("/etl/run").status_code == 502
    status = client.get("/etl/status").json()
    assert status["last_run"]["status"] == "failed"
    assert status["last_success_at"] == before


def test_import_deja_en_cours(client, engine):
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": LOCK_ID})
        assert client.post("/etl/run").status_code == 409
    # L'import refusé n'est pas compté comme un échec.
    assert client.get("/etl/status").json()["last_run"]["status"] == "success"
