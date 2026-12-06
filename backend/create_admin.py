"""Creates an ADMIN account from the command line (ADR-037).

Usage (in /backend): python create_admin.py --email admin@example.com
The password is read interactively, so it never ends up in .env or the shell history.
"""

import argparse
import getpass
import sys

from pydantic import ValidationError

import models
import schemas
from database import SessionLocal
from routers.users import EmailTakenError, add_user


def read_password() -> str:
    password = getpass.getpass("Hasło: ")
    if getpass.getpass("Powtórz hasło: ") != password:
        raise ValueError("Hasła nie są takie same.")
    return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tworzy konto administratora.")
    parser.add_argument("--email", required=True)
    args = parser.parse_args(argv)

    try:
        data = schemas.UserCreate(
            email=args.email, password=read_password(), role=models.UserRole.ADMIN
        )
        with SessionLocal() as db:
            user = add_user(db, data)
    except ValidationError as error:
        print(f"Błąd: {schemas.describe_validation_errors(error)}", file=sys.stderr)
        return 1
    except (ValueError, EmailTakenError) as error:
        print(f"Błąd: {error}", file=sys.stderr)
        return 1

    print(f"Utworzono administratora {user.email} (id {user.id}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
