import hashlib
from secrets import token_urlsafe

from fastapi import APIRouter, HTTPException
from psycopg.errors import UniqueViolation

from .api_tags import COMMANDANT_SITE, RESIDENT_SITE
from .auth import CurrentActor, create_account, issue_token, password_hash
from .database import DB, Database
from .models import Role
from .schemas import OneTimeCode, PasswordSetup, RegistrationCodeCreate, Token, WebsiteRegistration

router = APIRouter(prefix="/auth")


def hash_code(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def register_resident(
    db: Database, *, full_name: str, phone: str, invite_code: str, password: str,
    chat_id: int | None = None,
) -> int:
    invite = db.execute(
        """
        DELETE FROM public.resident_registration_codes
        WHERE code_hash = %s AND expires_at > now()
        RETURNING room_id
        """,
        (hash_code(invite_code),),
    ).fetchone()
    if invite is None:
        raise HTTPException(400, "Код комнаты недействителен или истёк")

    user_id = create_account(db, full_name=full_name, phone=phone, password=password, role=Role.RESIDENT)
    try:
        db.execute(
            "INSERT INTO public.residents (user_id, room_id, telegram_chat_id) VALUES (%s, %s, %s)",
            (user_id, invite["room_id"], chat_id),
        )
    except UniqueViolation:
        raise HTTPException(409, "Этот Telegram уже привязан к аккаунту") from None
    return user_id


@router.post("/registration-codes", status_code=201, response_model=OneTimeCode, tags=[COMMANDANT_SITE])
def create_registration_code(body: RegistrationCodeCreate, db: DB, actor: CurrentActor) -> OneTimeCode:
    if actor.role != Role.COMMANDANT:
        raise HTTPException(403, "Код для комнаты выдаёт комендант")
    code = token_urlsafe(32)
    issued = db.execute(
        """
        INSERT INTO public.resident_registration_codes (code_hash, room_id, expires_at)
        SELECT %s, id, now() + interval '24 hours'
        FROM public.rooms WHERE id = %s AND dormitory_id = %s
        RETURNING expires_at
        """,
        (hash_code(code), body.room_id, actor.dormitory_id),
    ).fetchone()
    if issued is None:
        raise HTTPException(404, "Комната не найдена в твоём общежитии")
    return OneTimeCode(code=code, expires_at=issued["expires_at"])


@router.post("/register", status_code=201, response_model=Token, tags=[RESIDENT_SITE])
def register_on_website(body: WebsiteRegistration, db: DB) -> Token:
    user_id = register_resident(
        db, full_name=body.full_name, phone=body.phone, invite_code=body.invite_code,
        password=body.password,
    )
    return issue_token(user_id)


@router.post("/set-password", status_code=204, tags=[RESIDENT_SITE])
def set_password(body: PasswordSetup, db: DB) -> None:
    code_hash = hash_code(body.code)
    # Lock the user before consuming the code, matching the order used when issuing it.
    user = db.execute(
        """
        SELECT u.id FROM public.password_setup_codes c
        JOIN public.users u ON u.id = c.user_id
        WHERE c.code_hash = %s AND c.expires_at > now() AND u.is_active AND u.role = 'resident'
        FOR UPDATE OF u
        """,
        (code_hash,),
    ).fetchone()
    if user is None:
        raise HTTPException(400, "Код установки пароля недействителен или истёк")
    consumed = db.execute(
        "DELETE FROM public.password_setup_codes WHERE code_hash = %s AND expires_at > now() RETURNING user_id",
        (code_hash,),
    ).fetchone()
    if consumed is None:
        raise HTTPException(400, "Код установки пароля недействителен или истёк")
    db.execute(
        "UPDATE public.users SET password_hash = %s, auth_version = auth_version + 1 WHERE id = %s",
        (password_hash.hash(body.password), user["id"]),
    )
