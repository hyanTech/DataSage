"""Enchaînement complet, partagé par l'API et l'évaluation pour mesurer le vrai comportement."""

import time
from dataclasses import dataclass, field

from sqlalchemy import Engine

from app.agent.answer import FAILURE, REFUSAL, Chart, build_answer, choose_chart, to_json
from app.agent.executor import QueryError, execute
from app.agent.sql_generator import SYSTEM_PROMPT, DraftError, build_user_prompt, parse_draft
from app.agent.sql_validator import SQLValidationError, validate
from app.config import Settings
from app.llm import LLMProvider
from app.logging_store import estimate_cost, save_log

# Un essai, puis une seule correction
MAX_ATTEMPTS = 2


@dataclass
class AskResult:
    answer: str = FAILURE
    refused: bool = True
    # Requête réellement exécutée ; None si rien n'a été exécuté avec succès
    sql: str | None = None
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    chart: Chart | None = None
    # Requêtes proposées : {"sql", "stage", "problem"} ; stage dit quelle étape a échoué
    attempts: list[dict] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0
    latency_ms: int = 0


def answer_question(
    question: str, engine: Engine, agent_engine: Engine, llm: LLMProvider, settings: Settings
) -> AskResult:
    """Répond et journalise. Une panne du LLM ou de la base est journalisée, puis relancée."""
    start = time.perf_counter()
    result, error = AskResult(), None
    try:
        _run_attempts(question, agent_engine, llm, result)
    except Exception as exception:
        error = exception
        raise
    finally:
        result.latency_ms = round((time.perf_counter() - start) * 1000)
        result.cost_usd = estimate_cost(
            result.input_tokens,
            result.output_tokens,
            settings.llm_price_input,
            settings.llm_price_output,
        )
        save_log(
            engine,
            question=question,
            attempts=result.attempts,
            sql=result.sql,
            row_count=len(result.rows) if result.sql else None,
            answer=None if error else result.answer,
            refused=result.refused and error is None,
            error=f"{type(error).__name__} : {error}" if error else None,
            model=settings.llm_model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=result.cost_usd,
            latency_ms=result.latency_ms,
        )
    return result


def _run_attempts(question: str, agent_engine: Engine, llm: LLMProvider, result: AskResult) -> None:
    """Remplit le résultat. Après deux échecs, il garde sa réponse par défaut : FAILURE."""
    prompt = build_user_prompt(question)
    for _ in range(MAX_ATTEMPTS):
        reply = llm.generate(SYSTEM_PROMPT, prompt)
        result.input_tokens += reply.input_tokens
        result.output_tokens += reply.output_tokens

        sql = reply.text
        try:
            draft = parse_draft(reply.text)
            if draft.refused:
                result.answer = REFUSAL
                return
            sql = draft.sql
            safe_sql = validate(draft.sql)
            data = execute(agent_engine, safe_sql)
        except (DraftError, SQLValidationError, QueryError) as problem:
            stage = {DraftError: "format", SQLValidationError: "validator"}.get(
                type(problem), "database"
            )
            result.attempts.append({"sql": sql, "stage": stage, "problem": str(problem)})
            prompt = build_user_prompt(question, sql, str(problem))
            continue

        result.attempts.append({"sql": draft.sql, "stage": "ok", "problem": None})
        result.refused = False
        result.sql = safe_sql
        result.answer = build_answer(question, draft, data)
        result.columns = data.columns
        result.rows = [[to_json(value) for value in row] for row in data.rows]
        result.chart = choose_chart(draft.chart, data)
        return
