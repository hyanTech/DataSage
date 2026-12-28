"""Nettoyage et validation du flux des carburants."""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from app.etl.quality import QualityReport

# Préfixe des colonnes du flux -> nom du carburant en base
FUEL_COLUMNS = {
    "gazole": "Gazole",
    "sp95": "SP95",
    "sp98": "SP98",
    "e10": "E10",
    "e85": "E85",
    "gplc": "GPLc",
}

# Plage volontairement large, en euros par litre : elle vise les erreurs de saisie
# (0,002 ou 1919), pas les prix élevés. Constaté en décembre 2026 : de 0,70 à 2,90.
MIN_PRICE, MAX_PRICE = 0.4, 4.0

# France métropolitaine, Corse comprise
MIN_LAT, MAX_LAT = 41.0, 51.5
MIN_LON, MAX_LON = -5.5, 10.0

# Écart toléré entre l'horloge de la source et la nôtre
CLOCK_TOLERANCE = timedelta(minutes=30)

# Colonnes du flux -> colonnes de la table stations
TEXT_COLUMNS = {
    "adresse": "address",
    "cp": "postal_code",
    "ville": "city",
    "code_departement": "department_code",
    "departement": "department",
    "code_region": "region_code",
    "region": "region",
}


def clean_stations(raw: pd.DataFrame, report: QualityReport) -> pd.DataFrame:
    """Une ligne par station valide. Une station mal localisée est gardée, sans coordonnées."""
    report.stations_read = len(raw)
    stations = pd.DataFrame({"id": pd.to_numeric(raw["id"], errors="coerce")})
    for source, target in TEXT_COLUMNS.items():
        stations[target] = _clean_text(raw[source])
    stations["latitude"], stations["longitude"] = _coordinates(raw["geom"])
    stations["on_highway"] = raw["pop"].eq("A")

    stations = _drop(stations, stations["id"].isna(), "station sans identifiant", report)
    postal_code_ok = stations["postal_code"].str.fullmatch(r"\d{5}").fillna(False).astype(bool)
    stations = _drop(stations, ~postal_code_ok, "code postal invalide", report)
    stations = _drop(stations, stations["id"].duplicated(), "station en double", report)

    report.warn("coordonnées absentes ou hors de France", stations["latitude"].isna().sum())
    report.warn("ville ou département manquant", _missing_place(stations).sum())
    return stations.astype({"id": "int64"}).reset_index(drop=True)


def clean_prices(
    raw: pd.DataFrame, stations: pd.DataFrame, now: datetime, report: QualityReport
) -> pd.DataFrame:
    """Une ligne par station et carburant, au lieu d'une paire de colonnes par carburant."""
    # Seules les stations gardées, une fois chacune
    ids = pd.to_numeric(raw["id"], errors="coerce")
    kept = raw[ids.isin(stations["id"]) & ~ids.duplicated()]
    prices = pd.concat(
        [
            pd.DataFrame(
                {
                    "station_id": pd.to_numeric(kept["id"]).astype("int64"),
                    "fuel": fuel,
                    "raw_price": kept[f"{prefix}_prix"],
                    "raw_date": kept[f"{prefix}_maj"],
                }
            )
            for prefix, fuel in FUEL_COLUMNS.items()
        ],
        ignore_index=True,
    )
    # Pas de prix : la station ne vend pas ce carburant, ce n'est pas une erreur.
    prices = prices[prices["raw_price"].notna()]
    report.prices_read = len(prices)

    prices["price"] = pd.to_numeric(prices["raw_price"], errors="coerce").round(3)
    prices["price_updated_at"] = _paris_time(prices["raw_date"])

    prices = _drop(prices, prices["price"].isna(), "prix illisible", report)
    prices = _drop(prices, prices["price"] <= 0, "prix négatif ou nul", report)
    in_range = prices["price"].between(MIN_PRICE, MAX_PRICE)
    prices = _drop(prices, ~in_range, f"prix hors de {MIN_PRICE}-{MAX_PRICE} €/L", report)
    no_date = prices["price_updated_at"].isna()
    prices = _drop(prices, no_date, "date du prix absente ou illisible", report)
    in_future = prices["price_updated_at"] > now + CLOCK_TOLERANCE
    prices = _drop(prices, in_future, "date du prix dans le futur", report)
    return prices[["station_id", "fuel", "price", "price_updated_at"]].reset_index(drop=True)


def _drop(frame: pd.DataFrame, mask: pd.Series, reason: str, report: QualityReport) -> pd.DataFrame:
    """Écarte les lignes désignées et les compte dans le rapport."""
    report.reject(reason, mask.sum())
    return frame[~mask].copy()


def _clean_text(column: pd.Series) -> pd.Series:
    """Réduit les espaces multiples ; un texte vide devient une valeur manquante."""
    text = column.astype("string").str.replace(r"\s+", " ", regex=True).str.strip()
    return text.mask(text == "")


def _coordinates(geom: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Lit {"lat", "lon"} et vide les deux valeurs si le point est hors de France."""
    points = geom.map(lambda point: point if isinstance(point, dict) else {})
    lat = pd.to_numeric(points.map(lambda point: point.get("lat")), errors="coerce")
    lon = pd.to_numeric(points.map(lambda point: point.get("lon")), errors="coerce")
    valid = lat.between(MIN_LAT, MAX_LAT) & lon.between(MIN_LON, MAX_LON)
    return lat.where(valid), lon.where(valid)


def _missing_place(stations: pd.DataFrame) -> pd.Series:
    return stations["city"].isna() | stations["department_code"].isna()


def _paris_time(column: pd.Series) -> pd.Series:
    """Corrige le fuseau : le flux annonce « +00:00 » mais donne l'heure de Paris.

    Constaté le 28/12/2026 : à 18 h 23 UTC, le flux contenait des prix de « 19 h 10 UTC ».
    """
    local = pd.to_datetime(column, errors="coerce", utc=True, format="ISO8601").dt.tz_localize(None)
    return local.dt.tz_localize(
        "Europe/Paris",
        # Heure répétée au passage à l'heure d'hiver : on retient la première.
        ambiguous=np.ones(len(local), dtype=bool),
        # Heure sautée au passage à l'heure d'été
        nonexistent="shift_forward",
    ).dt.tz_convert("UTC")
