from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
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


class AuthSettings(RuntimeSettings):
    auth_db_password: SecretStr = Field(min_length=1)

    def url(self) -> URL:
        return super().url().set(
            username="hunter_auth", password=self.auth_db_password.get_secret_value()
        )


class MigrationSettings(DatabaseSettings):
    postgres_user: Literal["hunter_migrator"] = "hunter_migrator"


class CacheSettings(BaseSettings):
    model_config = SettingsConfigDict(hide_input_in_errors=True, frozen=True)
    redis_host: str = "localhost"
    redis_port: int = Field(default=6379, ge=1, le=65535)
    redis_password: SecretStr = Field(min_length=1)


class SessionSettings(BaseSettings):
    model_config = SettingsConfigDict(hide_input_in_errors=True, frozen=True)
    app_env: Literal["local", "production"] = "local"
    auth_origin: str = ""
    session_idle_seconds: int = Field(default=43200, ge=1, le=2592000)
    session_lifetime_seconds: int = Field(default=604800, ge=1, le=2592000)

    @model_validator(mode="after")
    def enforce_policy(self):
        if self.session_idle_seconds > self.session_lifetime_seconds:
            raise ValueError("Idle timeout exceeds absolute lifetime")
        if self.secure:
            origin = urlsplit(self.auth_origin)
            if (
                not origin.hostname
                or origin.scheme != "https"
                or origin.username is not None
                or origin.netloc == "*"
                or self.auth_origin != "https://" + origin.netloc
            ):
                raise ValueError("Set a single HTTPS origin in production")
        return self

    @property
    def secure(self):
        return self.app_env == "production"

    @property
    def cookie(self):
        return "__Host-hunter" if self.secure else "hunter_local_session"

    @property
    def origins(self):
        if self.secure:
            return frozenset([self.auth_origin])
        return frozenset(
            f"http://{host}:{port}"
            for host in ("localhost", "127.0.0.1")
            for port in (3000, 8000)
        )


session_settings = SessionSettings()
