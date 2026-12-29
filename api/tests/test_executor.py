"""Seconde barrière : même sans validateur, le compte de l'agent ne peut rien modifier."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.agent import executor
from app.agent.executor import QueryError, execute


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM stations",
        "UPDATE stations SET city = 'x'",
        "CREATE TABLE x (i int)",
        "SELECT * FROM question_logs",
        "SELECT * FROM etl_runs",
        "SELECT pg_read_file('/etc/passwd')",
    ],
)
def test_compte_agent_sans_droits(agent_engine, sql):
    with pytest.raises(QueryError):
        execute(agent_engine, sql)


@pytest.mark.parametrize(
    "sql",
    ["DELETE FROM stations", "INSERT INTO price_history DEFAULT VALUES", "DROP VIEW daily_prices"],
)
def test_droits_refuses_meme_hors_lecture_seule(agent_engine, sql):
    """Le mode lecture seule se désactive ; les droits sur les tables, non."""
    with agent_engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ WRITE"))
        with pytest.raises(DBAPIError, match="permission denied|must be owner"):
            conn.execute(text(sql))


def test_requete_trop_longue_interrompue(agent_engine, monkeypatch):
    monkeypatch.setattr(executor, "TIMEOUT_MS", 100)
    with pytest.raises(QueryError, match="timeout"):
        execute(agent_engine, "SELECT pg_sleep(5)")


def test_delai_par_defaut_du_compte(agent_engine):
    assert execute(agent_engine, "SHOW statement_timeout").rows == [("5s",)]


def test_pourcent_et_deux_points_dans_une_requete(agent_engine):
    assert execute(agent_engine, "SELECT 'a:b' LIKE '%:b' AS ok").rows == [(True,)]
