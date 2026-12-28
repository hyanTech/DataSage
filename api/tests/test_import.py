"""Import complet dans une vraie base PostgreSQL, avec un flux simulé."""

import pytest
from sqlalchemy import text

from app.etl.extract import ExtractError
from app.etl.load import LOCK_ID, LoadError
from app.etl.run import run_import
from app.etl.sources import FuelPricesSource
from tests.conftest import make_raw

DAY_1 = "2026-12-01T10:00:00+00:00"
DAY_2 = "2026-12-02T10:00:00+00:00"


class FakeSource(FuelPricesSource):
    """La vraie source, sans le téléchargement."""

    def __init__(self, *rows: dict) -> None:
        self.rows = rows

    def extract(self):
        return make_raw(*self.rows)


def row(station_id: int = 1, price: float = 1.8, date: str = DAY_1, **extra) -> dict:
    return {"id": station_id, "gazole_prix": price, "gazole_maj": date} | extra


def query(engine, sql: str) -> list[tuple]:
    with engine.connect() as conn:
        return [tuple(line) for line in conn.execute(text(sql))]


def current(engine) -> list[tuple]:
    return query(engine, "SELECT station_id, price::float FROM current_prices ORDER BY 1")


def history(engine) -> list[tuple]:
    sql = "SELECT station_id, price::float FROM price_history ORDER BY station_id, price_updated_at"
    return query(engine, sql)


def test_relancer_l_import_ne_change_rien(engine):
    source = FakeSource(row(1), row(2, ville=None, geom=None))
    # xmin change dès qu'une ligne est réécrite, même avec des valeurs identiques.
    versions = "SELECT xmin::text FROM stations UNION ALL SELECT xmin::text FROM current_prices"
    assert run_import(source, engine).history_added == 2
    before = query(engine, versions)

    assert run_import(source, engine).history_added == 0
    assert query(engine, versions) == before
    assert current(engine) == history(engine) == [(1, 1.8), (2, 1.8)]


def test_nouveau_prix_remplace_l_ancien_et_garde_l_historique(engine):
    run_import(FakeSource(row(1, 1.8, DAY_1)), engine)
    report = run_import(FakeSource(row(1, 1.9, DAY_2)), engine)
    assert report.history_added == 1
    assert current(engine) == [(1, 1.9)]
    assert history(engine) == [(1, 1.8), (1, 1.9)]


def test_prix_corrige_a_la_meme_date(engine):
    run_import(FakeSource(row(1, 1.8)), engine)
    run_import(FakeSource(row(1, 1.85)), engine)
    assert current(engine) == history(engine) == [(1, 1.85)]


def test_station_disparue_puis_revenue(engine):
    active = "SELECT id, is_active FROM stations ORDER BY id"
    run_import(FakeSource(row(1), row(2)), engine)

    run_import(FakeSource(row(1)), engine)
    assert query(engine, active) == [(1, True), (2, False)]
    assert current(engine) == [(1, 1.8)]
    assert history(engine) == [(1, 1.8), (2, 1.8)]

    run_import(FakeSource(row(1), row(2)), engine)
    assert query(engine, active) == [(1, True), (2, True)]


def test_station_modifiee(engine):
    run_import(FakeSource(row(1)), engine)
    run_import(FakeSource(row(1, ville="Le Chesnay", adresse=None)), engine)
    assert query(engine, "SELECT city, address FROM stations") == [("Le Chesnay", None)]


@pytest.mark.parametrize("rows", [[row(1)], [row(i, price=1800) for i in range(1, 5)]])
def test_flux_tronque_ou_illisible_refuse(engine, rows):
    run_import(FakeSource(*[row(i) for i in range(1, 5)]), engine)
    with pytest.raises(LoadError, match="Trop peu de prix"):
        run_import(FakeSource(*rows), engine)
    assert len(current(engine)) == 4
    assert query(engine, "SELECT count(*) FROM stations WHERE is_active") == [(4,)]


def test_un_seul_import_a_la_fois(engine):
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": LOCK_ID})
        with pytest.raises(LoadError, match="déjà en cours"):
            run_import(FakeSource(row(1)), engine)
    assert current(engine) == []


def test_rapport_enregistre(engine):
    run_import(FakeSource(row(1), row(2, price=0)), engine)
    [(status, error, report, duration_ok)] = query(
        engine, "SELECT status, error, report, finished_at >= started_at FROM etl_runs"
    )
    assert (status, error, duration_ok) == ("success", None, True)
    assert report == {
        "stations_read": 2,
        "stations_loaded": 2,
        "prices_read": 2,
        "prices_loaded": 1,
        "history_added": 1,
        "rejected": {"prix négatif ou nul": 1},
        "warnings": {},
    }


def test_echec_du_telechargement_enregistre(engine):
    class BrokenSource(FakeSource):
        def extract(self):
            raise ExtractError("Téléchargement impossible")

    with pytest.raises(ExtractError):
        run_import(BrokenSource(), engine)
    [(status, error)] = query(engine, "SELECT status, error FROM etl_runs")
    assert status == "failed"
    assert "Téléchargement impossible" in error
