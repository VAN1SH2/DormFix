import os
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any

import psycopg
from dotenv import load_dotenv
from fastapi import Depends, HTTPException
from psycopg.rows import dict_row

Database = psycopg.Connection[dict[str, Any]]

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def connect_database(*, autocommit: bool = False) -> Database:
    database_url = os.getenv("DATABASE_URL")
    if not database_url and not os.getenv("PGDATABASE"):
        raise ValueError("Укажи PGDATABASE или DATABASE_URL в файле .env")
    return psycopg.connect(
        database_url or "", connect_timeout=5, row_factory=dict_row, autocommit=autocommit,
    )


def get_db() -> Iterator[Database]:
    try:
        connection = connect_database()
    except ValueError as error:
        raise HTTPException(503, str(error)) from None
    except psycopg.Error:
        raise HTTPException(
            503, "Не удалось подключиться к PostgreSQL. Проверь настройки .env"
        ) from None
    with connection:
        yield connection


DB = Annotated[Database, Depends(get_db, scope="function")]
