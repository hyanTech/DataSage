"""Contrôle du SQL écrit par l'IA. Aucune requête n'est exécutée sans passer par validate().

Principe : tout ce qui n'est pas explicitement autorisé est refusé. La requête renvoyée est
réécrite depuis l'arbre analysé : ce qui est exécuté est exactement ce qui a été contrôlé.
Le compte PostgreSQL en lecture seule reste une seconde barrière, indépendante de celle-ci.
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.agent.schema_context import ALLOWED_COLUMNS

MAX_ROWS = 500

# Noms donnés par sqlglot, ou nom PostgreSQL pour une fonction qu'il ne connaît pas.
ALLOWED_FUNCTIONS = frozenset(
    """
    COUNT SUM AVG MIN MAX STDDEV STDDEV_SAMP STDDEV_POP VARIANCE VARIANCE_POP CORR
    PERCENTILE_CONT PERCENTILE_DISC MODE
    ROW_NUMBER RANK DENSE_RANK NTILE LAG LEAD FIRST_VALUE LAST_VALUE
    ROUND ABS CEIL FLOOR SQRT POWER GREATEST LEAST
    SIN COS ASIN ACOS ATAN ATAN2 RADIANS DEGREES
    COALESCE NULLIF CASE IF CAST EXISTS AND OR XOR
    LOWER UPPER INITCAP LENGTH TRIM LEFT RIGHT SUBSTRING CONCAT SPLIT_PART STARTS_WITH
    CURRENT_DATE CURRENT_TIMESTAMP EXTRACT TIMESTAMP_TRUNC DATE_TRUNC TIME_TO_STR TO_CHAR
    """.split()
)

FORBIDDEN_NODES = (
    exp.DML,
    exp.DDL,
    exp.Command,
    exp.Copy,
    exp.Drop,
    exp.Alter,
    exp.Into,  # SELECT ... INTO crée une table
    exp.Lock,  # FOR UPDATE pose des verrous
    exp.Parameter,
    exp.Placeholder,
)


class SQLValidationError(Exception):
    """Requête refusée ; le message donne le motif."""


def validate(sql: str) -> str:
    """Renvoie la requête sûre, avec sa limite de lignes, ou lève SQLValidationError."""
    query = _parse_single_select(sql)
    for node in query.walk():
        # DDL et DML regroupent aussi des requêtes de lecture dans sqlglot.
        if isinstance(node, FORBIDDEN_NODES) and not isinstance(node, exp.Query):
            raise SQLValidationError(f"opération interdite : {node.key.upper()}")
    _check_tables(query)
    _check_columns(query)
    _check_functions(query)
    _apply_limit(query)
    return query.sql(dialect="postgres", comments=False)


def _parse_single_select(sql: str) -> exp.Select | exp.SetOperation:
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except (SqlglotError, RecursionError) as error:
        raise SQLValidationError("requête illisible") from error
    if len(statements) != 1:
        raise SQLValidationError("une seule instruction est autorisée")
    if not isinstance(statements[0], exp.Select | exp.SetOperation):
        raise SQLValidationError("seules les requêtes SELECT sont autorisées")
    return statements[0]


def _check_tables(query: exp.Expression) -> None:
    ctes = {cte.alias.lower() for cte in query.find_all(exp.CTE)}
    for name in ctes:
        # Sinon une sous-requête nommée « pg_user » ferait passer la vraie table système.
        if name.startswith("pg_") or name in ALLOWED_COLUMNS:
            raise SQLValidationError(f"nom de sous-requête interdit : {name}")
    for table in query.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise SQLValidationError("fonction interdite à la place d'une table")
        name = table.name.lower()
        if table.catalog or table.db.lower() not in ("", "public"):
            raise SQLValidationError(f"table interdite : {table.db}.{name}")
        if name not in ALLOWED_COLUMNS and (table.db or name not in ctes):
            raise SQLValidationError(f"table interdite : {name}")


def _check_columns(query: exp.Expression) -> None:
    """Un nom doit être une colonne autorisée ou un nom défini dans la requête elle-même.

    PostgreSQL vérifie ensuite que la colonne existe bien dans la bonne table.
    """
    known = set().union(*ALLOWED_COLUMNS.values())
    known |= {alias.alias.lower() for alias in query.find_all(exp.Alias, exp.CTE, exp.Subquery)}
    known |= {table.alias_or_name.lower() for table in query.find_all(exp.Table)}
    for alias in query.find_all(exp.TableAlias):
        known |= {column.name.lower() for column in alias.columns}
    for column in query.find_all(exp.Column):
        name = column.name.lower()
        if name != "*" and name not in known:
            raise SQLValidationError(f"colonne interdite ou inconnue : {name}")


def _check_functions(query: exp.Expression) -> None:
    for function in query.find_all(exp.Func):
        known = not isinstance(function, exp.Anonymous | exp.AnonymousAggFunc)
        name = (function.sql_name() if known else function.name).upper()
        if name not in ALLOWED_FUNCTIONS:
            raise SQLValidationError(f"fonction interdite : {name}")


def _apply_limit(query: exp.Expression) -> None:
    """Ajoute LIMIT s'il manque, et ramène à MAX_ROWS tout ce qui n'est pas un nombre plus petit."""
    limit = query.args.get("limit")
    value = None
    if isinstance(limit, exp.Limit):
        value = limit.expression
    elif isinstance(limit, exp.Fetch):
        value = limit.args.get("count")
    small = isinstance(value, exp.Literal) and value.is_int and int(value.this) <= MAX_ROWS
    rows = int(value.this) if small else MAX_ROWS
    query.set("limit", exp.Limit(expression=exp.Literal.number(rows)))
