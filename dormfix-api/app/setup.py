from argparse import ArgumentParser
from getpass import getpass
from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import HTTPException
from pydantic import BaseModel, StringConstraints, ValidationError

from .auth import create_account
from .database import Database, connect_database
from .models import Role
from .schemas import FullName, Password, Phone

migrations_dir = Path(__file__).resolve().parents[1] / "migrations"
base_tables = {
    "users", "dormitories", "rooms", "residents", "workers", "commandants",
    "repair_requests", "request_history", "request_comments", "request_photos",
}


class InitialAccount(BaseModel):
    full_name: FullName
    phone: Phone
    password: Password


class InitialCommandant(InitialAccount):
    dormitory_number: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]


def migrate_database() -> list[str]:
    applied = []
    with connect_database(autocommit=True) as db:
        db.execute("SET lock_timeout = '10s'")
        db.execute("SELECT pg_advisory_lock(hashtextextended('dorm-service-migrations', 0))")
        rows = db.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY(%s)",
            (list(base_tables),),
        ).fetchall()
        existing = {row["tablename"] for row in rows}
        if existing and existing != base_tables:
            raise ValueError("Найдена неполная базовая схема. Не хватает таблиц " + ", ".join(sorted(base_tables - existing)))

        for migration in sorted(migrations_dir.glob("*.sql")):
            if existing and migration.name.startswith("000_"):
                continue
            db.execute(migration.read_text(encoding="utf-8-sig"), prepare=False)
            applied.append(migration.name)
    return applied


def create_commandant(db: Database, body: InitialCommandant) -> int:
    dormitory = db.execute(
        """
        INSERT INTO public.dormitories (number) VALUES (%s)
        ON CONFLICT (number) DO UPDATE SET number = EXCLUDED.number
        RETURNING id
        """,
        (body.dormitory_number,),
    ).fetchone()
    user_id = create_account(
        db, full_name=body.full_name, phone=body.phone, password=body.password, role=Role.COMMANDANT,
    )
    db.execute(
        "INSERT INTO public.commandants (user_id, dormitory_id) VALUES (%s, %s)",
        (user_id, dormitory["id"]),
    )
    return user_id


def main() -> None:
    parser = ArgumentParser(description="Подготовка базы сервиса общежития")
    parser.add_argument("action", choices=["migrate", "commandant", "superadmin"])
    action = parser.parse_args().action
    try:
        if action == "migrate":
            for migration in migrate_database():
                print(migration)
        elif action == "commandant":
            commandant = InitialCommandant(
                dormitory_number=input("Номер общежития: "),
                full_name=input("ФИО коменданта: "),
                phone=input("Телефон: "),
                password=getpass("Пароль для входа в сервис: "),
            )
            with connect_database() as db:
                user_id = create_commandant(db, commandant)
            print(f"Создан профиль коменданта #{user_id}")
        else:
            account = InitialAccount(
                full_name=input("ФИО главного администратора: "),
                phone=input("Телефон: "),
                password=getpass("Пароль для входа в сервис: "),
            )
            with connect_database() as db:
                user_id = create_account(db, **account.model_dump(), role=Role.SUPERADMIN)
            print(f"Создан аккаунт главного администратора #{user_id}")
    except ValidationError as error:
        fields = ", ".join(str(issue["loc"][0]) for issue in error.errors())
        raise SystemExit("Проверь поля " + fields) from None
    except HTTPException as error:
        raise SystemExit(str(error.detail)) from None
    except ValueError as error:
        raise SystemExit(str(error)) from None
    except psycopg.OperationalError:
        raise SystemExit("Не удалось подключиться к PostgreSQL. Проверь настройки .env") from None
    except psycopg.Error as error:
        raise SystemExit(f"PostgreSQL отклонил операцию. Код {error.sqlstate}") from None


if __name__ == "__main__":
    main()
