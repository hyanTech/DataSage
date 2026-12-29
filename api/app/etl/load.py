"""Chargement en base : mise à jour des stations et des prix, sans doublon."""

import pandas as pd
from sqlalchemy import Connection, text

from app.etl.quality import QualityReport

# Nombre arbitraire qui identifie le verrou « import en cours »
LOCK_ID = 7_301_001

# Un import qui ferait perdre plus de la moitié des prix est refusé.
MIN_KEPT_RATIO = 0.5

UPSERT_STATIONS = """
INSERT INTO stations AS s ({columns}, is_active)
SELECT {columns}, true FROM new_stations
ON CONFLICT (id) DO UPDATE SET {updates}, is_active = true
WHERE s IS DISTINCT FROM excluded
"""

DEACTIVATE_STATIONS = """
UPDATE stations SET is_active = false
WHERE is_active AND id NOT IN (SELECT id FROM new_stations)
"""

UPSERT_PRICES = """
INSERT INTO current_prices AS c (station_id, fuel, price, price_updated_at)
SELECT station_id, fuel, price, price_updated_at FROM new_prices
ON CONFLICT (station_id, fuel) DO UPDATE
SET price = excluded.price, price_updated_at = excluded.price_updated_at
WHERE (c.price, c.price_updated_at) IS DISTINCT FROM (excluded.price, excluded.price_updated_at)
"""

# Un prix absent du flux n'est plus en vigueur ; il reste dans l'historique.
DELETE_OLD_PRICES = """
DELETE FROM current_prices c
WHERE NOT EXISTS (
    SELECT 1 FROM new_prices n WHERE n.station_id = c.station_id AND n.fuel = c.fuel
)
"""

# Même station, même carburant, même date : déjà connu. Si la source a corrigé le prix
# sans changer la date, on garde la correction.
CORRECT_HISTORY = """
UPDATE price_history h SET price = n.price
FROM new_prices n
WHERE (h.station_id, h.fuel, h.price_updated_at) = (n.station_id, n.fuel, n.price_updated_at)
  AND h.price <> n.price
"""

ADD_HISTORY = """
INSERT INTO price_history (station_id, fuel, price_updated_at, price)
SELECT station_id, fuel, price_updated_at, price FROM new_prices
ON CONFLICT (station_id, fuel, price_updated_at) DO NOTHING
"""


class LoadError(Exception):
    """Le chargement est refusé ; la base n'est pas modifiée."""


class ImportInProgressError(LoadError):
    pass


def load(
    conn: Connection, stations: pd.DataFrame, prices: pd.DataFrame, report: QualityReport
) -> None:
    """Charge tout dans la transaction de l'appelant : en cas d'erreur, rien n'est gardé."""
    # Verrou libéré tout seul à la fin de la transaction
    if not conn.scalar(text("SELECT pg_try_advisory_xact_lock(:id)"), {"id": LOCK_ID}):
        raise ImportInProgressError("Un autre import est déjà en cours")
    _check_volume(conn, len(prices))

    # Tables temporaires : PostgreSQL compare ensuite les données en une seule requête.
    _fill_temp_table(conn, "stations", stations)
    _fill_temp_table(conn, "current_prices", prices, name="new_prices")

    columns = ", ".join(stations.columns)
    updates = ", ".join(f"{column} = excluded.{column}" for column in stations.columns)
    conn.execute(text(UPSERT_STATIONS.format(columns=columns, updates=updates)))
    conn.execute(text(DEACTIVATE_STATIONS))
    conn.execute(text(UPSERT_PRICES))
    conn.execute(text(DELETE_OLD_PRICES))
    conn.execute(text(CORRECT_HISTORY))
    report.history_added = conn.execute(text(ADD_HISTORY)).rowcount
    report.stations_loaded = len(stations)
    report.prices_loaded = len(prices)


def _check_volume(conn: Connection, new_count: int) -> None:
    """Protège la base d'un flux tronqué ou dont le format a changé."""
    current = conn.scalar(text("SELECT count(*) FROM current_prices"))
    if new_count == 0 or new_count < current * MIN_KEPT_RATIO:
        raise LoadError(f"Trop peu de prix valides : {new_count}, contre {current} en base")


def _fill_temp_table(
    conn: Connection, table: str, frame: pd.DataFrame, name: str | None = None
) -> None:
    """Copie le tableau pandas dans une table temporaire (COPY, bien plus rapide qu'INSERT)."""
    name = name or f"new_{table}"
    columns = ", ".join(frame.columns)
    conn.execute(
        text(
            f"CREATE TEMP TABLE {name} ON COMMIT DROP AS SELECT {columns} FROM {table} WITH NO DATA"
        )
    )
    # Pour PostgreSQL, une valeur manquante est None, pas NaN.
    rows = frame.astype(object).where(frame.notna(), None).itertuples(index=False, name=None)
    with (
        conn.connection.cursor() as cursor,
        cursor.copy(f"COPY {name} ({columns}) FROM STDIN") as copy,
    ):
        for row in rows:
            copy.write_row(row)
    conn.execute(text(f"ANALYZE {name}"))
