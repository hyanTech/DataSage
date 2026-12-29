"""Exécution d'une requête validée, avec le compte en lecture seule."""

from dataclasses import dataclass

from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError

TIMEOUT_MS = 5000


class QueryError(Exception):
    """PostgreSQL a refusé ou interrompu la requête."""


@dataclass(frozen=True)
class QueryResult:
    columns: list[str]
    rows: list[tuple]


def execute(engine: Engine, validated_sql: str) -> QueryResult:
    with engine.connect() as conn:
        # Répète les réglages du compte : la protection ne dépend pas d'un seul endroit.
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        conn.exec_driver_sql(f"SET LOCAL statement_timeout = {TIMEOUT_MS}")
        try:
            # no_parameters : un « % » dans un LIKE n'est pas pris pour un paramètre.
            result = conn.execution_options(no_parameters=True).exec_driver_sql(validated_sql)
            return QueryResult(list(result.keys()), [tuple(row) for row in result])
        except DBAPIError as error:
            if error.connection_invalidated:
                raise  # panne de la base, pas une erreur de la requête
            raise QueryError(str(error.orig).strip()) from error
