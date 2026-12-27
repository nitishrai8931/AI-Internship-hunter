"""Explicit local capture runner. No real email provider is configured."""
import argparse
from typing import Literal

from sqlalchemy import create_engine

from .config import DatabaseSettings
from .delivery import LocalCapture, deliver_one


class MailerSettings(DatabaseSettings):
    postgres_user: Literal["hunter_mailer"] = "hunter_mailer"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-directory", required=True)
    args = parser.parse_args()
    # This command never sends external mail. Keep the capture directory private.
    engine = create_engine(MailerSettings().url(), hide_parameters=True, pool_pre_ping=True,
                           connect_args={"connect_timeout": 3, "options": "-c statement_timeout=3000"})
    transport = LocalCapture(args.local_directory)
    for _ in range(100):
        if not deliver_one(engine, transport):
            break
    engine.dispose()
    print("Local outbox processing complete.")


if __name__ == "__main__":
    main()
