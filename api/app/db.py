"""Connexion à PostgreSQL (SQLAlchemy)."""

from functools import lru_cache

from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    """Classe mère des tables ; Alembic compare ses métadonnées à la base réelle."""


@lru_cache
def get_engine() -> Engine:
    """Compte propriétaire : migrations, imports et journal."""
    return _create_engine(get_settings().database_url)


@lru_cache
def get_agent_engine() -> Engine:
    """Compte en lecture seule, réservé au SQL écrit par l'IA."""
    return _create_engine(get_settings().agent_database_url)


def _create_engine(url: URL) -> Engine:
    return create_engine(
        url,
        # Teste la connexion avant usage : l'API survit à un redémarrage de la base.
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
    )
