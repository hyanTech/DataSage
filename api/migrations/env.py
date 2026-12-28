"""Point d'entrée d'Alembic : relie les migrations à la base et aux tables de l'application."""

from logging.config import fileConfig

from alembic import context

from app.config import get_settings
from app.db import Base, get_engine

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)


def run_offline() -> None:
    """Affiche le SQL sans se connecter (alembic upgrade head --sql)."""
    context.configure(
        url=get_settings().database_url, target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    """Applique les migrations à la base, dans une transaction."""
    with get_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
