"""Réponse finale : phrase, tableau et graphique.

Le LLM écrit une phrase à trous ({prix}) ; les valeurs viennent toujours de la base. Il ne peut
donc pas inventer un chiffre.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.agent.executor import QueryResult
from app.agent.sql_generator import ChartDraft, Draft
from app.agent.sql_validator import MAX_ROWS

REFUSAL = "Je ne peux pas répondre à cette question avec les données disponibles."
FAILURE = "Je n'ai pas réussi à construire une requête valide. Essayez de reformuler la question."
NO_RESULT = "Aucune donnée ne correspond à cette question."

PLACEHOLDER = re.compile(r"\{(\w+)\}")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


@dataclass(frozen=True)
class Chart:
    type: str
    x: str
    y: str


def build_answer(question: str, draft: Draft, result: QueryResult) -> str:
    # Une moyenne sur aucune ligne renvoie une ligne vide, pas zéro ligne.
    if all(value is None for row in result.rows for value in row):
        return NO_RESULT
    text = _fill_sentence(question, draft, result)
    if text is None:
        count = len(result.rows)
        text = "Voici le résultat." if count == 1 else f"Voici les {count} résultats."
    if len(result.rows) == MAX_ROWS:
        text += f" Le tableau est limité à {MAX_ROWS} lignes."
    return text


def _fill_sentence(question: str, draft: Draft, result: QueryResult) -> str | None:
    """Complète la phrase avec la première ligne, ou renvoie None si elle n'est pas fiable."""
    template = draft.answer.strip()
    values = dict(zip(result.columns, result.rows[0], strict=True))
    names = PLACEHOLDER.findall(template)
    if not template or any(values.get(name) is None for name in names):
        return None
    # Un nombre écrit en clair doit venir de la question ou de la requête (« 7 derniers jours »).
    literal = PLACEHOLDER.sub(" ", template)
    if set(NUMBER.findall(literal)) - set(NUMBER.findall(f"{question} {draft.sql}")):
        return None
    return PLACEHOLDER.sub(lambda match: format_value(values[match[1]]), template)


def format_value(value: object) -> str:
    """Écrit une valeur à la française : 1,859 et 28/12/2026."""
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".").replace(".", ",")
    if isinstance(value, Decimal):
        return str(value).replace(".", ",")
    if isinstance(value, datetime):
        return f"{value:%d/%m/%Y à %H:%M}"
    if isinstance(value, date):
        return f"{value:%d/%m/%Y}"
    return str(value)


def choose_chart(draft: ChartDraft | None, result: QueryResult) -> Chart | None:
    """Garde le graphique proposé seulement s'il est traçable avec ce résultat."""
    if draft is None or len(result.rows) < 2 or draft.x == draft.y:
        return None
    if draft.x not in result.columns or draft.y not in result.columns:
        return None
    position = result.columns.index(draft.y)
    values = [row[position] for row in result.rows if row[position] is not None]
    if not values or not all(_is_number(value) for value in values):
        return None
    return Chart(draft.type, draft.x, draft.y)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)


def to_json(value: object) -> object:
    """Convertit une valeur PostgreSQL en valeur JSON."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):  # datetime compris
        return value.isoformat()
    if value is None or isinstance(value, bool | int | float | str):
        return value
    return str(value)
