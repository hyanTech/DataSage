"""Tables que l'agent peut lire : sert de liste blanche au validateur et de contexte au LLM."""

from sqlalchemy import BigInteger, Column, Date, MetaData, Numeric, Table, Text

from app.models import FUELS, CurrentPrice, PriceHistory, Station

# Vue créée par une migration. Métadonnées à part : Alembic ne doit pas la prendre pour une table.
DAILY_PRICES = Table(
    "daily_prices",
    MetaData(),
    Column("day", Date, comment="Jour, heure de Paris"),
    Column("station_id", BigInteger, comment="Référence stations.id"),
    Column("fuel", Text, comment=", ".join(FUELS)),
    Column("price", Numeric(4, 3), comment="Euros par litre"),
    comment="Prix en vigueur à la fin de chaque jour depuis le premier import. "
    "À utiliser pour toute évolution ou moyenne dans le temps",
)

TABLES: tuple[Table, ...] = (
    Station.__table__,
    CurrentPrice.__table__,
    PriceHistory.__table__,
    DAILY_PRICES,
)

ALLOWED_COLUMNS: dict[str, frozenset[str]] = {
    table.name: frozenset(table.columns.keys()) for table in TABLES
}


def describe_schema() -> str:
    """Décrit les tables à partir du code : la description ne peut pas se périmer."""
    blocks = []
    for table in TABLES:
        lines = [f"Table {table.name} : {table.comment}"]
        for column in table.columns:
            comment = column.comment
            if comment is None and column.foreign_keys:
                comment = "Référence stations.id"
            lines.append(f"- {column.name} ({column.type})" + (f" : {comment}" if comment else ""))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)
