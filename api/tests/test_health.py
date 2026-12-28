"""Route /health, avec et sans base de données."""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from app.db import get_engine
from app.main import app


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides = {}


def test_base_disponible(client):
    try:
        get_engine().connect().close()
    except OperationalError:
        if os.environ.get("CI"):
            raise
        pytest.skip("PostgreSQL indisponible : lancez « docker compose up -d db »")
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_base_indisponible(client):
    # Port 1 : aucune base n'y écoute, la connexion échoue tout de suite.
    engine = create_engine("postgresql+psycopg://x:motdepasse@127.0.0.1:1/x")
    app.dependency_overrides[get_engine] = lambda: engine
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}
