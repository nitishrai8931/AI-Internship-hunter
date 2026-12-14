from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(hide_input_in_errors=True, frozen=True)
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = Field(min_length=1)
    postgres_password: SecretStr = Field(min_length=1)

    def url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


class RuntimeSettings(DatabaseSettings):
    postgres_user: Literal["hunter_app"] = "hunter_app"


class MigrationSettings(DatabaseSettings):
    postgres_user: Literal["hunter_migrator"] = "hunter_migrator"


class CacheSettings(BaseSettings):
    model_config = SettingsConfigDict(hide_input_in_errors=True, frozen=True)
    redis_host: str = "localhost"
    redis_port: int = Field(default=6379, ge=1, le=65535)
    redis_password: SecretStr = Field(min_length=1)
