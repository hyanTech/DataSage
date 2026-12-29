"""Journal des questions, prix par jour et compte en lecture seule de l'agent.

Révision : 4e466020f3bf
Précédente : df0dd0c3951b
Créée le : 2026-12-29 08:42:40.539352
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from psycopg import sql
from sqlalchemy.dialects import postgresql

from app.config import get_settings

revision: str = "4e466020f3bf"
down_revision: str | Sequence[str] | None = "df0dd0c3951b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Prix en vigueur à la fin de chaque jour, reconstitué depuis les changements : un prix
# déclaré lundi et remplacé jeudi compte aussi pour mardi et mercredi.
# La vue commence au premier import : avant, l'historique est incomplet, donc faussé.
CREATE_DAILY_PRICES = """
CREATE VIEW daily_prices AS
WITH periods AS (
    SELECT
        station_id,
        fuel,
        price,
        (price_updated_at AT TIME ZONE 'Europe/Paris')::date AS first_day,
        (lead(price_updated_at) OVER (PARTITION BY station_id, fuel ORDER BY price_updated_at)
            AT TIME ZONE 'Europe/Paris')::date - 1 AS last_day
    FROM price_history
),
bounds AS (
    SELECT
        (min(started_at) AT TIME ZONE 'Europe/Paris')::date AS first_day,
        (now() AT TIME ZONE 'Europe/Paris')::date AS today
    FROM etl_runs
    WHERE status = 'success'
)
SELECT greatest(p.first_day, b.first_day) + d.n AS day, p.station_id, p.fuel, p.price
FROM periods p
CROSS JOIN bounds b
LEFT JOIN current_prices c ON c.station_id = p.station_id AND c.fuel = p.fuel
CROSS JOIN LATERAL generate_series(
    0,
    -- Dernier prix connu : valable jusqu'à aujourd'hui, sauf s'il a disparu du flux.
    coalesce(p.last_day, CASE WHEN c.price IS NULL THEN p.first_day ELSE b.today END)
        - greatest(p.first_day, b.first_day)
) AS d (n)
"""

AGENT_TABLES = ("stations", "current_prices", "price_history", "daily_prices")


def create_agent_role() -> None:
    """Compte limité à la lecture de quatre tables. Il ne voit ni les journaux ni le reste."""
    settings = get_settings()
    # Connexion psycopg : elle sait échapper un nom de compte et un mot de passe.
    conn = op.get_bind().connection.driver_connection
    role = sql.Identifier(settings.agent_db_user)
    exists = conn.execute(
        "SELECT 1 FROM pg_roles WHERE rolname = %s", (settings.agent_db_user,)
    ).fetchone()
    # Un compte PostgreSQL est commun à toutes les bases du serveur : il peut déjà exister.
    if not exists:
        conn.execute(sql.SQL("CREATE ROLE {}").format(role))
    conn.execute(
        sql.SQL(
            "ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT "
            "CONNECTION LIMIT 20 PASSWORD {}"
        ).format(role, sql.Literal(settings.agent_db_password.get_secret_value()))
    )
    conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role))
    conn.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(role))
    # Compiler une requête (JIT) prenait jusqu'à 5 s, pour 40 ms d'exécution.
    conn.execute(sql.SQL("ALTER ROLE {} SET jit = off").format(role))
    # Pour que « aujourd'hui » soit le jour français
    conn.execute(sql.SQL("ALTER ROLE {} SET timezone = 'Europe/Paris'").format(role))
    tables = sql.SQL(", ").join(map(sql.Identifier, AGENT_TABLES))
    conn.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(tables, role))


def upgrade() -> None:
    op.create_table(
        "question_logs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column(
            "attempts",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="Requêtes proposées par l'IA, avec le motif de refus ou l'erreur",
        ),
        sa.Column("sql", sa.Text(), nullable=True, comment="Requête réellement exécutée"),
        sa.Column("row_count", sa.Integer(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("refused", sa.Boolean(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True, comment="Panne du LLM ou de la base"),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Double(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        comment="Journal des questions posées à l'agent",
    )
    op.execute(CREATE_DAILY_PRICES)
    op.execute("COMMENT ON VIEW daily_prices IS 'Prix en vigueur à la fin de chaque jour'")
    create_agent_role()


def downgrade() -> None:
    # Retire les droits dans cette base ; le compte reste, une autre base peut l'utiliser.
    role = sql.Identifier(get_settings().agent_db_user)
    op.get_bind().connection.driver_connection.execute(sql.SQL("DROP OWNED BY {}").format(role))
    op.execute("DROP VIEW daily_prices")
    op.drop_table("question_logs")
