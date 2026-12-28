"""Jeux de données importables. Pour en ajouter un : une classe Source, puis l'ajouter à SOURCES."""

from abc import ABC, abstractmethod
from datetime import datetime

import pandas as pd
from sqlalchemy import Connection

from app.etl.extract import fetch
from app.etl.load import load
from app.etl.quality import QualityReport
from app.etl.transform import FUEL_COLUMNS, TEXT_COLUMNS, clean_prices, clean_stations


class Source(ABC):
    name: str

    @abstractmethod
    def extract(self) -> pd.DataFrame:
        """Télécharge les données brutes."""

    @abstractmethod
    def import_data(
        self, conn: Connection, raw: pd.DataFrame, now: datetime, report: QualityReport
    ) -> None:
        """Nettoie puis charge les données, en remplissant le rapport."""


class FuelPricesSource(Source):
    """Prix des carburants en France, flux instantané v2 (DGCCRF, Licence Ouverte 2.0)."""

    name = "carburants"
    url = (
        "https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/"
        "prix-des-carburants-en-france-flux-instantane-v2/exports/json"
    )
    columns = (
        "id",
        "pop",
        "geom",
        *TEXT_COLUMNS,
        *(f"{prefix}_{suffix}" for prefix in FUEL_COLUMNS for suffix in ("prix", "maj")),
    )

    def extract(self) -> pd.DataFrame:
        # Seules les colonnes utiles sont demandées, pour alléger le téléchargement.
        return fetch(self.url, {"select": ",".join(self.columns)}, self.columns)

    def import_data(
        self, conn: Connection, raw: pd.DataFrame, now: datetime, report: QualityReport
    ) -> None:
        stations = clean_stations(raw, report)
        prices = clean_prices(raw, stations, now, report)
        load(conn, stations, prices, report)


SOURCES: dict[str, Source] = {source.name: source for source in (FuelPricesSource(),)}
