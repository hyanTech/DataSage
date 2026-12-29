"""Phrase, valeurs et graphique."""

from datetime import date
from decimal import Decimal

import pytest

from app.agent.answer import NO_RESULT, build_answer, choose_chart, format_value
from app.agent.executor import QueryResult
from app.agent.sql_generator import ChartDraft, Draft, DraftError, parse_draft

STATION = QueryResult(["ville", "prix"], [("Versailles", Decimal("1.860"))])
DAYS = QueryResult(
    ["jour", "prix", "note"],
    [(date(2026, 12, 28), Decimal("1.9"), "a"), (date(2026, 12, 29), None, "b")],
)


def answer(template: str, result: QueryResult = STATION, question: str = "", sql: str = "S") -> str:
    return build_answer(question, Draft(sql=sql, answer=template), result)


def test_valeurs_prises_dans_la_base():
    assert answer("À {ville}, {prix} €/L.") == "À Versailles, 1,860 €/L."


@pytest.mark.parametrize(
    "template", ["", "Le prix est {inconnu}.", "Le gazole coûte 1,75 €/L.", "Il y en a 12."]
)
def test_phrase_douteuse_remplacee(template):
    assert answer(template) == "Voici le résultat."


def test_nombre_de_la_question_ou_du_sql_accepte():
    question, sql = "sur les 7 derniers jours ?", "SELECT ... fuel = 'SP98'"
    template = "Le SP98 sur 7 jours : {prix} €/L."
    assert answer(template, question=question, sql=sql) == "Le SP98 sur 7 jours : 1,860 €/L."


@pytest.mark.parametrize("rows", [[], [(None, None)]])
def test_aucun_resultat(rows):
    assert answer("{prix}", QueryResult(["ville", "prix"], rows)) == NO_RESULT


def test_limite_de_lignes_signalee():
    result = QueryResult(["n"], [(i,) for i in range(500)])
    assert "limité à 500 lignes" in answer("Voici la liste.", result)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("1.859"), "1,859"),
        (0.1 + 0.2, "0,3"),
        (9850, "9850"),
        (date(2026, 1, 2), "02/01/2026"),
    ],
)
def test_format_francais(value, expected):
    assert format_value(value) == expected


def test_graphique_garde_s_il_est_tracable():
    chart = choose_chart(ChartDraft(type="line", x="jour", y="prix"), DAYS)
    assert (chart.type, chart.x, chart.y) == ("line", "jour", "prix")


@pytest.mark.parametrize(
    ("draft", "result"),
    [
        (None, DAYS),
        (ChartDraft(type="bar", x="ville", y="prix"), STATION),  # une seule ligne
        (ChartDraft(type="bar", x="jour", y="note"), DAYS),  # y n'est pas un nombre
        (ChartDraft(type="bar", x="absente", y="prix"), DAYS),
        (ChartDraft(type="bar", x="prix", y="prix"), DAYS),
    ],
)
def test_graphique_ecarte(draft, result):
    assert choose_chart(draft, result) is None


def test_lecture_du_json_entoure_de_texte():
    draft = parse_draft('Voici :\n```json\n{"sql": "SELECT 1\nLIMIT 1", "answer": "x"}\n```')
    assert draft.sql == "SELECT 1\nLIMIT 1"


@pytest.mark.parametrize("text", ["", "SELECT 1", "{", '{"answer": "x"}', "[1]", '{"sql": 3}'])
def test_reponse_du_llm_inutilisable(text):
    with pytest.raises(DraftError):
        parse_draft(text)
