"""Tables des stations, des prix et des imports.

Révision : df0dd0c3951b
Précédente :
Créée le : 2026-12-28 18:25:36.289037
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "df0dd0c3951b"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "etl_runs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "report",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Lignes lues, chargées, rejetées",
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.CheckConstraint("status IN ('success', 'failed')", name="etl_runs_status_check"),
        sa.PrimaryKeyConstraint("id"),
        comment="Journal des imports et rapport de qualité",
    )
    op.create_table(
        "stations",
        sa.Column("id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("postal_code", sa.Text(), nullable=False),
        sa.Column("city", sa.Text(), nullable=True),
        sa.Column("department_code", sa.Text(), nullable=True, comment="Ex. 78, 2A"),
        sa.Column("department", sa.Text(), nullable=True, comment="Ex. Yvelines"),
        sa.Column("region_code", sa.Text(), nullable=True),
        sa.Column("region", sa.Text(), nullable=True, comment="Ex. Île-de-France"),
        sa.Column("latitude", sa.Double(), nullable=True),
        sa.Column("longitude", sa.Double(), nullable=True),
        sa.Column(
            "on_highway",
            sa.Boolean(),
            nullable=False,
            comment="Vrai si la station est sur autoroute",
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            comment="Vrai si présente dans le dernier import",
        ),
        sa.PrimaryKeyConstraint("id"),
        comment="Stations-service de France métropolitaine",
    )
    op.create_table(
        "current_prices",
        sa.Column("station_id", sa.BigInteger(), nullable=False),
        sa.Column("fuel", sa.Text(), nullable=False, comment="Gazole, SP95, SP98, E10, E85, GPLc"),
        sa.Column(
            "price", sa.Numeric(precision=4, scale=3), nullable=False, comment="Euros par litre"
        ),
        sa.Column(
            "price_updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="Date du prix déclarée par la station",
        ),
        sa.CheckConstraint(
            "fuel IN ('Gazole', 'SP95', 'SP98', 'E10', 'E85', 'GPLc')",
            name="current_prices_fuel_check",
        ),
        sa.CheckConstraint("price > 0", name="current_prices_price_check"),
        sa.ForeignKeyConstraint(
            ["station_id"],
            ["stations.id"],
        ),
        sa.PrimaryKeyConstraint("station_id", "fuel"),
        comment="Prix en vigueur au dernier import : une ligne par station et carburant",
    )
    op.create_table(
        "price_history",
        sa.Column("station_id", sa.BigInteger(), nullable=False),
        sa.Column("fuel", sa.Text(), nullable=False, comment="Gazole, SP95, SP98, E10, E85, GPLc"),
        sa.Column(
            "price_updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="Date du prix déclarée par la station",
        ),
        sa.Column(
            "price", sa.Numeric(precision=4, scale=3), nullable=False, comment="Euros par litre"
        ),
        sa.CheckConstraint(
            "fuel IN ('Gazole', 'SP95', 'SP98', 'E10', 'E85', 'GPLc')",
            name="price_history_fuel_check",
        ),
        sa.CheckConstraint("price > 0", name="price_history_price_check"),
        sa.ForeignKeyConstraint(
            ["station_id"],
            ["stations.id"],
        ),
        sa.PrimaryKeyConstraint("station_id", "fuel", "price_updated_at"),
        comment="Tous les prix observés : une ligne par mise à jour déclarée",
    )
    op.create_index(
        "price_history_fuel_date_idx", "price_history", ["fuel", "price_updated_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("price_history_fuel_date_idx", table_name="price_history")
    op.drop_table("price_history")
    op.drop_table("current_prices")
    op.drop_table("stations")
    op.drop_table("etl_runs")
