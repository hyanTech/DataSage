"""Nettoyage des stations et des prix."""

from datetime import UTC, datetime

import pandas as pd
import pytest

from app.etl.quality import QualityReport
from app.etl.transform import clean_prices, clean_stations
from tests.conftest import make_raw

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
DATE = "2026-12-28T10:00:00+00:00"


def clean(*rows: dict) -> tuple[pd.DataFrame, pd.DataFrame, QualityReport]:
    raw, report = make_raw(*rows), QualityReport()
    stations = clean_stations(raw, report)
    return stations, clean_prices(raw, stations, NOW, report), report


def test_une_ligne_par_carburant_vendu():
    _, prices, report = clean(
        {"gazole_prix": 1.859, "gazole_maj": DATE, "gplc_prix": "1.05", "gplc_maj": DATE}
    )
    assert dict(zip(prices["fuel"], prices["price"], strict=True)) == {
        "Gazole": 1.859,
        "GPLc": 1.05,
    }
    # Les carburants non vendus ne sont pas des erreurs.
    assert report.prices_read == 2
    assert not report.rejected


@pytest.mark.parametrize(
    ("price", "date", "reason"),
    [
        (0, DATE, "prix négatif ou nul"),
        (-1.5, DATE, "prix négatif ou nul"),
        (0.002, DATE, "prix hors de 0.4-4.0 €/L"),
        (1859, DATE, "prix hors de 0.4-4.0 €/L"),
        ("abc", DATE, "prix illisible"),
        (1.8, None, "date du prix absente ou illisible"),
        (1.8, "hier", "date du prix absente ou illisible"),
        (1.8, "2027-01-15T10:00:00+00:00", "date du prix dans le futur"),
    ],
)
def test_prix_rejete_avec_son_motif(price, date, reason):
    stations, prices, report = clean({"gazole_prix": price, "gazole_maj": date})
    assert prices.empty
    assert report.rejected == {reason: 1}
    assert len(stations) == 1  # la station reste valide


@pytest.mark.parametrize("price", [0.4, 4.0])
def test_bornes_de_prix_acceptees(price):
    _, prices, _ = clean({"gazole_prix": price, "gazole_maj": DATE})
    assert prices["price"].tolist() == [price]


@pytest.mark.parametrize(
    ("announced", "actual"),
    [
        ("2026-12-28T10:00:00+00:00", "2026-12-28T09:00:00Z"),  # hiver : UTC+1
        ("2026-07-14T10:00:00+00:00", "2026-07-14T08:00:00Z"),  # été : UTC+2
        ("2026-10-25T02:30:00+00:00", "2026-10-25T00:30:00Z"),  # heure répétée
        ("2026-03-29T02:30:00+00:00", "2026-03-29T01:00:00Z"),  # heure sautée
    ],
)
def test_heure_de_paris_convertie_en_utc(announced, actual):
    _, prices, _ = clean({"gazole_prix": 1.8, "gazole_maj": announced})
    assert prices["price_updated_at"].tolist() == [pd.Timestamp(actual)]


def test_station_en_double_comptee_une_fois():
    row = {"gazole_prix": 1.8, "gazole_maj": DATE}
    stations, prices, report = clean(row, row | {"gazole_prix": 1.9})
    assert len(stations) == 1
    assert prices["price"].tolist() == [1.8]
    assert report.rejected == {"station en double": 1}


@pytest.mark.parametrize(
    ("row", "reason"),
    [({"id": None}, "station sans identifiant"), ({"cp": "7800"}, "code postal invalide")],
)
def test_station_rejetee_avec_ses_prix(row, reason):
    stations, prices, report = clean(row | {"gazole_prix": 1.8, "gazole_maj": DATE})
    assert stations.empty
    assert prices.empty
    assert report.rejected == {reason: 1}


@pytest.mark.parametrize("geom", [None, {"lat": 0, "lon": 0}, {"lat": 48.8, "lon": 213}])
def test_station_gardee_sans_coordonnees_invalides(geom):
    stations, _, report = clean({"geom": geom})
    assert stations[["latitude", "longitude"]].isna().all(axis=None)
    assert report.warnings == {"coordonnées absentes ou hors de France": 1}


def test_textes_nettoyes():
    stations, _, report = clean({"adresse": "  12  rue\tX ", "ville": "  ", "pop": "A"})
    station = stations.iloc[0]
    assert station["address"] == "12 rue X"
    assert pd.isna(station["city"])
    assert station["on_highway"]
    assert report.warnings == {"ville ou département manquant": 1}
