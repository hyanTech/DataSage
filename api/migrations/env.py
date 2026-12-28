"""Point d'entrée d'Alembic : relie les migrations à la base et aux tables de l'application."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection

from app.config import get_settings
from app.db import get_engine
from app.models import Base

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)


def run_offline() -> None:
    """Affiche le SQL sans se connecter (alembic upgrade head --sql)."""
    context.configure(
        url=get_settings().database_url, target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()


def migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    """Applique les migrations à la base, dans une transaction."""
    # Les tests fournissent leur propre connexion, vers une base séparée.
    if connection := context.config.attributes.get("connection"):
        migrate(connection)
        return
    with get_engine().connect() as connection:
        migrate(connection)


if context.is_offline_mode():
    run_offline()
else:
    run_online()
