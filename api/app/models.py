"""Tables de la base. Toute modification passe par une migration Alembic.

Les commentaires des colonnes sont enregistrés dans PostgreSQL : ils documentent la base
et serviront à décrire le schéma à l'agent.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

FUELS = ("Gazole", "SP95", "SP98", "E10", "E85", "GPLc")
_FUEL_CHECK = "fuel IN ({})".format(", ".join(f"'{fuel}'" for fuel in FUELS))


class Station(Base):
    __tablename__ = "stations"
    __table_args__ = {"comment": "Stations-service de France métropolitaine"}

    # Identifiant officiel de la source, donc pas de numérotation automatique.
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    address: Mapped[str | None] = mapped_column(Text)
    postal_code: Mapped[str] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    department_code: Mapped[str | None] = mapped_column(Text, comment="Ex. 78, 2A")
    department: Mapped[str | None] = mapped_column(Text, comment="Ex. Yvelines")
    region_code: Mapped[str | None] = mapped_column(Text)
    region: Mapped[str | None] = mapped_column(Text, comment="Ex. Île-de-France")
    latitude: Mapped[float | None] = mapped_column(Double)
    longitude: Mapped[float | None] = mapped_column(Double)
    on_highway: Mapped[bool] = mapped_column(comment="Vrai si la station est sur autoroute")
    is_active: Mapped[bool] = mapped_column(comment="Vrai si présente dans le dernier import")


class CurrentPrice(Base):
    __tablename__ = "current_prices"
    __table_args__ = (
        CheckConstraint(_FUEL_CHECK, name="current_prices_fuel_check"),
        CheckConstraint("price > 0", name="current_prices_price_check"),
        {"comment": "Prix en vigueur au dernier import : une ligne par station et carburant"},
    )

    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id"), primary_key=True)
    fuel: Mapped[str] = mapped_column(Text, primary_key=True, comment=", ".join(FUELS))
    price: Mapped[Decimal] = mapped_column(Numeric(4, 3), comment="Euros par litre")
    price_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), comment="Date du prix déclarée par la station"
    )


class PriceHistory(Base):
    __tablename__ = "price_history"
    __table_args__ = (
        CheckConstraint(_FUEL_CHECK, name="price_history_fuel_check"),
        CheckConstraint("price > 0", name="price_history_price_check"),
        Index("price_history_fuel_date_idx", "fuel", "price_updated_at"),
        {"comment": "Tous les prix observés : une ligne par mise à jour déclarée"},
    )

    # La date de mise à jour fait partie de la clé : réimporter le même prix n'ajoute rien.
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id"), primary_key=True)
    fuel: Mapped[str] = mapped_column(Text, primary_key=True, comment=", ".join(FUELS))
    price_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        primary_key=True,
        comment="Date du prix déclarée par la station",
    )
    price: Mapped[Decimal] = mapped_column(Numeric(4, 3), comment="Euros par litre")


class EtlRun(Base):
    __tablename__ = "etl_runs"
    __table_args__ = (
        CheckConstraint("status IN ('success', 'failed')", name="etl_runs_status_check"),
        {"comment": "Journal des imports et rapport de qualité"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    report: Mapped[dict | None] = mapped_column(JSONB, comment="Lignes lues, chargées, rejetées")
    error: Mapped[str | None] = mapped_column(Text)


class QuestionLog(Base):
    __tablename__ = "question_logs"
    __table_args__ = {"comment": "Journal des questions posées à l'agent"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    question: Mapped[str] = mapped_column(Text)
    attempts: Mapped[list[dict]] = mapped_column(
        JSONB, comment="Requêtes proposées par l'IA, avec le motif de refus ou l'erreur"
    )
    sql: Mapped[str | None] = mapped_column(Text, comment="Requête réellement exécutée")
    row_count: Mapped[int | None]
    answer: Mapped[str | None] = mapped_column(Text)
    refused: Mapped[bool]
    error: Mapped[str | None] = mapped_column(Text, comment="Panne du LLM ou de la base")
    model: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cost_usd: Mapped[float] = mapped_column(Double)
    latency_ms: Mapped[int]
