"""Configuration lue depuis les variables d'environnement et le fichier .env."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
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

    # Compte en lecture seule : le seul qui exécute le SQL écrit par l'IA.
    agent_db_user: str = "datasage_agent"
    agent_db_password: SecretStr = SecretStr("datasage_agent")

    etl_interval_minutes: int = Field(default=60, ge=1)

    llm_provider: Literal["groq", "mistral", "openai"] = "groq"
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "openai/gpt-oss-120b"
    mistral_api_key: SecretStr = SecretStr("")
    mistral_model: str = "mistral-small-latest"
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-4o-mini"
    llm_temperature: float = Field(default=0, ge=0, le=0.2)
    llm_price_input: float = Field(default=0, ge=0)
    llm_price_output: float = Field(default=0, ge=0)

    @model_validator(mode="after")
    def check_agent_user(self) -> Self:
        if self.agent_db_user == self.postgres_user:
            raise ValueError("AGENT_DB_USER doit être différent de POSTGRES_USER")
        return self

    @property
    def database_url(self) -> URL:
        """Compte propriétaire : migrations, imports et journal."""
        return self._url(self.postgres_user, self.postgres_password)

    @property
    def agent_database_url(self) -> URL:
        return self._url(self.agent_db_user, self.agent_db_password)

    @property
    def llm_model(self) -> str:
        return getattr(self, f"{self.llm_provider}_model")

    def _url(self, user: str, password: SecretStr) -> URL:
        """URL construite par SQLAlchemy : gère les caractères spéciaux du mot de passe."""
        return URL.create(
            "postgresql+psycopg",
            username=user,
            password=password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
