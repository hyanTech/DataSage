"""Configuration lue depuis les variables d'environnement et le fichier .env."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    # Le .env est à la racine du projet ; l'API se lance depuis api/ ou depuis la racine.
    # Une variable d'environnement (docker-compose) l'emporte sur le fichier.
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    # Valeurs par défaut : base Docker vue depuis le PC.
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5434, ge=1, le=65535)
    postgres_user: str = "datasage"
    # SecretStr : le mot de passe n'apparaît pas si la configuration est affichée.
    postgres_password: SecretStr = SecretStr("datasage")
    postgres_db: str = "datasage"

    etl_interval_minutes: int = Field(default=60, ge=1)

    @property
    def database_url(self) -> URL:
        """URL construite par SQLAlchemy : gère les caractères spéciaux du mot de passe."""
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
