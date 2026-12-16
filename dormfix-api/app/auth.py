import os
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.errors import UndefinedColumn, UndefinedTable
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from pwdlib.hashers.argon2 import Argon2Hasher
from pwdlib.hashers.bcrypt import BcryptHasher

from .api_tags import SITE_TAGS, SUPERADMIN_SITE
from .database import DB, Database
from .models import Actor, Role
from .phones import encrypt_phone, normalize_phone, phone_lookup
from .schemas import Login, Token, UserProfile

router = APIRouter(prefix="/auth", tags=[*SITE_TAGS, SUPERADMIN_SITE])
bearer = HTTPBearer(auto_error=False)
password_hash = PasswordHash((Argon2Hasher(), BcryptHasher()))
dummy_hash = password_hash.hash("not-a-user-password")
token_lifetime = timedelta(hours=1)


def token_secret() -> str:
    secret = os.getenv("AUTH_TOKEN_SECRET", "")
    if len(secret.encode()) < 32:
        raise HTTPException(503, "Укажи секрет AUTH_TOKEN_SECRET в файле .env (от 32 байт)")
    return secret


def unauthorized() -> HTTPException:
    return HTTPException(
        401, "Проверь реквизиты входа или войди заново",
        headers={"WWW-Authenticate": "Bearer"},
    )


def actor_by_id(db: Database, user_id: int, auth_version: int | None = None) -> Actor:
    user = db.execute(
        """
        SELECT u.is_active, u.role, u.auth_version, r.room_id,
               COALESCE(room.dormitory_id, r.unassigned_dormitory_id) AS resident_dormitory_id,
               w.dormitory_id AS worker_dormitory_id, w.specialization,
               c.dormitory_id AS commandant_dormitory_id
        FROM public.users u
        LEFT JOIN public.residents r ON r.user_id = u.id
        LEFT JOIN public.rooms room ON room.id = r.room_id
        LEFT JOIN public.workers w ON w.user_id = u.id
        LEFT JOIN public.commandants c ON c.user_id = u.id
        WHERE u.id = %s
        FOR SHARE OF u
        """,
        (user_id,),
    ).fetchone()
    if not user or not user["is_active"]:
        raise unauthorized()
    if auth_version is not None and auth_version != user["auth_version"]:
        raise unauthorized()

    dormitories = {
        Role.RESIDENT: user["resident_dormitory_id"],
        Role.WORKER: user["worker_dormitory_id"],
        Role.COMMANDANT: user["commandant_dormitory_id"],
    }
    profiles = [(role, dormitory) for role, dormitory in dormitories.items() if dormitory is not None]
    if user["role"] == Role.SUPERADMIN and not profiles:
        return Actor(user_id, Role.SUPERADMIN, None)
    if len(profiles) != 1 or profiles[0][0] != user["role"]:
        raise HTTPException(403, "Учётной записи нужен профиль, соответствующий её роли")
    role, dormitory = profiles[0]
    return Actor(user_id, role, dormitory, user["room_id"], user["specialization"])


def create_account(
    db: Database, *, full_name: str, phone: str, password: str, role: Role,
) -> int:
    normalized = normalize_phone(phone)
    user = db.execute(
        """
        INSERT INTO public.users
            (full_name, phone_encrypted, phone_lookup, password_hash, role, is_active)
        VALUES (%s, %s, %s, %s, %s, true)
        ON CONFLICT (phone_lookup) DO NOTHING
        RETURNING id
        """,
        (full_name, encrypt_phone(normalized), phone_lookup(normalized), password_hash.hash(password), role),
    ).fetchone()
    if user is None:
        raise HTTPException(409, "Для этого номера уже есть аккаунт")
    return user["id"]


@router.post("/login", response_model=Token)
def login(body: Login, db: DB) -> Token:
    lookup = phone_lookup(normalize_phone(body.login))
    try:
        account = db.execute(
            """
            SELECT id, password_hash, auth_version
            FROM public.users WHERE phone_lookup = %s AND is_active
            """,
            (lookup,),
        ).fetchone()
    except (UndefinedColumn, UndefinedTable):
        raise HTTPException(503, "Проверь, что миграции для таблицы users выполнены") from None
    stored_hash = account["password_hash"] if account else None
    try:
        verified = password_hash.verify(body.password, stored_hash or dummy_hash)
    except (UnknownHashError, ValueError):
        verified = False
    if not account or not stored_hash or not verified:
        raise unauthorized()

    actor_by_id(db, account["id"], account["auth_version"])
    return issue_token(account["id"], account["auth_version"])


def issue_token(user_id: int, auth_version: int = 1) -> Token:
    token = jwt.encode(
        {"sub": str(user_id), "ver": auth_version, "exp": datetime.now(timezone.utc) + token_lifetime},
        token_secret(),
        algorithm="HS256",
    )
    return Token(access_token=token)


def get_actor(
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Actor:
    if credentials is None:
        raise unauthorized()
    secret = token_secret()
    try:
        payload = jwt.decode(
            credentials.credentials, secret, algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        user_id = int(payload["sub"])
        auth_version = payload.get("ver", 1)
        if type(auth_version) is not int:
            raise ValueError("Invalid token version")
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized() from None
    return actor_by_id(db, user_id, auth_version)


CurrentActor = Annotated[Actor, Depends(get_actor, scope="function")]


@router.get("/me", response_model=UserProfile)
def profile(db: DB, actor: CurrentActor) -> UserProfile:
    row = db.execute(
        """
        SELECT u.full_name, d.number AS dormitory_number, room.room_number
        FROM public.users u
        LEFT JOIN public.dormitories d ON d.id = %s
        LEFT JOIN public.rooms room ON room.id = %s
        WHERE u.id = %s
        """,
        (actor.dormitory_id, actor.room_id, actor.id),
    ).fetchone()
    return UserProfile(
        **row, id=actor.id, role=actor.role, is_active=True, dormitory_id=actor.dormitory_id,
        room_id=actor.room_id, specialization=actor.specialization,
    )
