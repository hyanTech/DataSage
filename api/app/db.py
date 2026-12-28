"""Connexion à PostgreSQL (SQLAlchemy)."""

from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    """Classe mère des tables ; Alembic compare ses métadonnées à la base réelle."""


@lru_cache
def get_engine() -> Engine:
    """Crée le moteur au premier appel, puis réutilise le même groupe de connexions."""
    return create_engine(
        get_settings().database_url,
        # Teste la connexion avant usage : l'API survit à un redémarrage de la base.
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
    )
