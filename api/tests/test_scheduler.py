"""Planification des imports."""

from datetime import UTC, datetime, timedelta

import app.etl.run
from app.etl.run import import_all
from scheduler import build_scheduler
from tests.test_import import FakeSource, current, query, row


def test_import_au_demarrage_puis_a_intervalle_regulier():
    [job] = build_scheduler(lambda: None, interval_minutes=60).get_jobs()
    assert datetime.now(UTC) - job.next_run_time < timedelta(seconds=5)
    assert job.trigger.interval == timedelta(hours=1)
    assert job.max_instances == 1


def test_une_source_en_echec_n_arrete_pas_les_autres(engine, monkeypatch):
    # Un flux sans aucun prix valide est refusé ; la source suivante est quand même importée.
    sources = {"vide": FakeSource(row(1, price=0)), "valide": FakeSource(row(2))}
    monkeypatch.setattr(app.etl.run, "SOURCES", sources)
    assert import_all(engine) is False
    assert current(engine) == [(2, 1.8)]
    assert query(engine, "SELECT status FROM etl_runs ORDER BY id") == [("failed",), ("success",)]

    monkeypatch.setattr(app.etl.run, "SOURCES", {"valide": FakeSource(row(2))})
    assert import_all(engine) is True
