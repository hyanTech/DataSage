"""Journal des questions : SQL proposé, validation, lignes, temps et coût estimé."""

from sqlalchemy import Engine, insert, select
from sqlalchemy.orm import Session

from app.models import QuestionLog


def estimate_cost(
    input_tokens: int, output_tokens: int, price_input: float, price_output: float
) -> float:
    """Coût en dollars ; les prix sont donnés par million de tokens."""
    return (input_tokens * price_input + output_tokens * price_output) / 1_000_000


def save_log(engine: Engine, **values: object) -> None:
    with engine.begin() as conn:
        conn.execute(insert(QuestionLog).values(**values))


def list_logs(engine: Engine, limit: int) -> list[QuestionLog]:
    with Session(engine) as session:
        return list(
            session.scalars(select(QuestionLog).order_by(QuestionLog.id.desc()).limit(limit))
        )
