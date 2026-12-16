import os
from secrets import compare_digest, token_urlsafe
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Query
from fastapi.security import APIKeyHeader
from psycopg.errors import UniqueViolation

from .api_tags import RESIDENT_SITE, TELEGRAM_BOT
from .auth import CurrentActor, actor_by_id
from .database import DB, Database
from .models import Actor, RequestStatus, Role
from .notifications import acknowledge_notification, lease_notifications
from .phones import normalize_phone, phone_lookup
from .photos import PhotoCategory, PhotoDescription, PhotoUploads, photo_request
from .registration import hash_code, register_resident
from .requests import RequestID, get_detail, list_requests, save_request
from .schemas import (
    NotificationBatch, NotificationDelivery, OneTimeCode, RepairRequest, RequestDetail,
    TelegramContact, TelegramID, TelegramIdentity, TelegramLink, TelegramNotification,
    TelegramRegistration, TelegramRequestCreate,
)

router = APIRouter(prefix="/telegram")
service_header = APIKeyHeader(name="X-Telegram-Service-Key", auto_error=False)


def authorize_bot(provided: Annotated[str | None, Depends(service_header)]) -> None:
    expected = os.getenv("TELEGRAM_SERVICE_SECRET", "").encode()
    if len(expected) < 32:
        raise HTTPException(503, "Задай TELEGRAM_SERVICE_SECRET в .env")
    if not provided or not compare_digest(provided.encode(), expected):
        raise HTTPException(403, "Запрос доступен только боту")


bot_dependencies = [Depends(authorize_bot)]


def verify_contact(body: TelegramContact) -> None:
    if body.chat_id != body.contact_user_id:
        raise HTTPException(400, "Отправь свой номер через кнопку Telegram")


def linked_resident(db: Database, chat_id: int) -> Actor:
    resident = db.execute(
        "SELECT user_id FROM public.residents WHERE telegram_chat_id = %s", (chat_id,),
    ).fetchone()
    if resident is None:
        raise HTTPException(404, "Сначала зарегистрируйся или привяжи аккаунт")
    actor = actor_by_id(db, resident["user_id"])
    if actor.role != Role.RESIDENT:
        raise HTTPException(403, "В боте доступен профиль жильца")
    return actor


@router.post("/link-code", status_code=201, response_model=OneTimeCode, tags=[RESIDENT_SITE])
def create_link_code(db: DB, actor: CurrentActor) -> OneTimeCode:
    if actor.role != Role.RESIDENT:
        raise HTTPException(403, "Telegram привязывает жилец")
    code = token_urlsafe(32)
    issued = db.execute(
        """
        INSERT INTO public.telegram_link_codes (resident_id, code_hash, expires_at)
        SELECT user_id, %s, now() + interval '10 minutes'
        FROM public.residents WHERE user_id = %s AND telegram_chat_id IS NULL
        ON CONFLICT (resident_id) DO UPDATE SET
            code_hash = EXCLUDED.code_hash, expires_at = EXCLUDED.expires_at
        RETURNING expires_at
        """,
        (hash_code(code), actor.id),
    ).fetchone()
    if issued is None:
        raise HTTPException(409, "Telegram уже привязан")
    return OneTimeCode(code=code, expires_at=issued["expires_at"])


@router.post("/link", status_code=204, dependencies=bot_dependencies, tags=[TELEGRAM_BOT])
def link_account(body: TelegramLink, db: DB) -> None:
    issued = db.execute(
        """
        DELETE FROM public.telegram_link_codes
        WHERE code_hash = %s AND expires_at > now()
        RETURNING resident_id
        """,
        (hash_code(body.code),),
    ).fetchone()
    if issued is None:
        raise HTTPException(400, "Код привязки недействителен или истёк")

    try:
        linked = db.execute(
            """
            UPDATE public.residents r SET telegram_chat_id = %s
            FROM public.users u
            WHERE r.user_id = %s AND r.telegram_chat_id IS NULL
              AND u.id = r.user_id AND u.is_active AND u.role = 'resident'
            RETURNING r.user_id
            """,
            (body.chat_id, issued["resident_id"]),
        ).fetchone()
    except UniqueViolation:
        raise HTTPException(409, "Этот Telegram уже привязан к аккаунту") from None
    if linked is None:
        raise HTTPException(409, "Аккаунт уже привязан или недоступен")


@router.post("/check-phone", dependencies=bot_dependencies, tags=[TELEGRAM_BOT])
def check_phone(body: TelegramContact, db: DB) -> dict[str, bool]:
    verify_contact(body)
    exists = db.execute(
        "SELECT EXISTS (SELECT 1 FROM public.users WHERE phone_lookup = %s) AS found",
        (phone_lookup(normalize_phone(body.phone)),),
    ).fetchone()["found"]
    return {"registered": exists}


@router.post("/register", status_code=201, dependencies=bot_dependencies, tags=[TELEGRAM_BOT])
def register_via_bot(body: TelegramRegistration, db: DB) -> dict[str, int]:
    verify_contact(body)
    user_id = register_resident(
        db, full_name=body.full_name, phone=body.phone, invite_code=body.invite_code,
        password=token_urlsafe(48), chat_id=body.chat_id,
    )
    return {"user_id": user_id}


@router.get("/requests", response_model=list[RepairRequest], dependencies=bot_dependencies, tags=[TELEGRAM_BOT])
def bot_requests(
    chat_id: TelegramID,
    db: DB,
    status: RequestStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[dict[str, Any]]:
    return list_requests(db, linked_resident(db, chat_id), status, limit, offset)


@router.get("/requests/{request_id}", response_model=RequestDetail, dependencies=bot_dependencies, tags=[TELEGRAM_BOT])
def bot_request(request_id: RequestID, chat_id: TelegramID, db: DB) -> dict[str, Any]:
    return get_detail(db, linked_resident(db, chat_id), request_id)


@router.post(
    "/requests", status_code=201, response_model=RequestDetail, dependencies=bot_dependencies, tags=[TELEGRAM_BOT],
)
def add_bot_request(body: TelegramRequestCreate, db: DB) -> dict[str, Any]:
    return save_request(body.request, db, linked_resident(db, body.chat_id))


@router.post(
    "/requests/with-photos", status_code=201, response_model=RequestDetail,
    dependencies=bot_dependencies, tags=[TELEGRAM_BOT],
)
def add_bot_request_with_photos(
    chat_id: Annotated[TelegramID, Form()], category: PhotoCategory,
    description: PhotoDescription, photos: PhotoUploads, db: DB,
) -> dict[str, Any]:
    return save_request(photo_request(category, description), db, linked_resident(db, chat_id), photos)


@router.post(
    "/password-code", status_code=201, response_model=OneTimeCode, dependencies=bot_dependencies, tags=[TELEGRAM_BOT],
)
def create_password_code(body: TelegramIdentity, db: DB) -> OneTimeCode:
    actor = linked_resident(db, body.chat_id)
    code = token_urlsafe(32)
    issued = db.execute(
        """
        INSERT INTO public.password_setup_codes (user_id, code_hash, expires_at)
        VALUES (%s, %s, now() + interval '10 minutes')
        ON CONFLICT (user_id) DO UPDATE SET
            code_hash = EXCLUDED.code_hash, expires_at = EXCLUDED.expires_at
        RETURNING expires_at
        """,
        (actor.id, hash_code(code)),
    ).fetchone()
    return OneTimeCode(code=code, expires_at=issued["expires_at"])


@router.post(
    "/notifications/claim", response_model=list[TelegramNotification], dependencies=bot_dependencies, tags=[TELEGRAM_BOT],
)
def claim_notifications(body: NotificationBatch, db: DB) -> list[dict[str, Any]]:
    return lease_notifications(db, body.limit)


@router.post(
    "/notifications/{notification_id}/ack", status_code=204, dependencies=bot_dependencies, tags=[TELEGRAM_BOT],
)
def ack_notification(
    notification_id: Annotated[int, Path(gt=0, le=9_223_372_036_854_775_807)],
    body: NotificationDelivery,
    db: DB,
) -> None:
    acknowledge_notification(db, notification_id, body.lease_id)
