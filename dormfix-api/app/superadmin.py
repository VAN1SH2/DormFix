from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from psycopg.errors import UniqueViolation

from .api_tags import SUPERADMIN_SITE
from .auth import CurrentActor, create_account, password_hash
from .database import DB, Database
from .models import Role
from .phones import decrypt_phone, encrypt_phone, normalize_phone, phone_lookup
from .schemas import CommandantCreate, CommandantProfile, CommandantUpdate, Dormitory, PasswordChange, UserActivity


def require_superadmin(actor: CurrentActor) -> None:
    if actor.role != Role.SUPERADMIN:
        raise HTTPException(403, "Действие доступно главному администратору")


router = APIRouter(
    prefix="/admin", tags=[SUPERADMIN_SITE], dependencies=[Depends(require_superadmin)],
)
CommandantID = Annotated[int, Path(gt=0, le=2_147_483_647)]
DormitoryFilter = Annotated[int | None, Query(gt=0, le=2_147_483_647)]
commandant_query = """
    SELECT u.id, u.full_name, u.phone_encrypted, u.is_active,
           d.id AS dormitory_id, d.number AS dormitory_number
    FROM public.users u
    JOIN public.commandants c ON c.user_id = u.id
    JOIN public.dormitories d ON d.id = c.dormitory_id
    WHERE u.role = 'commandant'
"""


def commandant_profile(row: dict[str, Any]) -> CommandantProfile:
    return CommandantProfile(**row, phone=decrypt_phone(row["phone_encrypted"]))


def find_commandant(db: Database, user_id: int, *, lock: bool = False) -> dict[str, Any]:
    query = commandant_query + " AND u.id = %s"
    if lock:
        query += " FOR UPDATE OF u"
    row = db.execute(query, (user_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Аккаунт коменданта не найден")
    return row


def verify_dormitory(db: Database, dormitory_id: int) -> None:
    row = db.execute(
        "SELECT id FROM public.dormitories WHERE id = %s FOR KEY SHARE",
        (dormitory_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Общежитие не найдено")


@router.get("/dormitories", response_model=list[Dormitory])
def list_dormitories(db: DB) -> list[dict[str, Any]]:
    return db.execute("SELECT id, number FROM public.dormitories ORDER BY number, id").fetchall()


@router.get("/commandants", response_model=list[CommandantProfile])
def list_commandants(
    db: DB,
    dormitory_id: DormitoryFilter = None,
    is_active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[CommandantProfile]:
    rows = db.execute(
        commandant_query + """
            AND (%(dormitory_id)s::integer IS NULL OR d.id = %(dormitory_id)s)
            AND (%(is_active)s::boolean IS NULL OR u.is_active = %(is_active)s)
            ORDER BY u.full_name, u.id LIMIT %(limit)s OFFSET %(offset)s
        """,
        {"dormitory_id": dormitory_id, "is_active": is_active, "limit": limit, "offset": offset},
    ).fetchall()
    return [commandant_profile(row) for row in rows]


@router.post("/commandants", status_code=201, response_model=CommandantProfile)
def add_commandant(body: CommandantCreate, db: DB) -> CommandantProfile:
    verify_dormitory(db, body.dormitory_id)
    user_id = create_account(
        db, full_name=body.full_name, phone=body.phone, password=body.password, role=Role.COMMANDANT,
    )
    db.execute(
        "INSERT INTO public.commandants (user_id, dormitory_id) VALUES (%s, %s)",
        (user_id, body.dormitory_id),
    )
    return commandant_profile(find_commandant(db, user_id))


@router.patch("/commandants/{user_id}", response_model=CommandantProfile)
def edit_commandant(user_id: CommandantID, body: CommandantUpdate, db: DB) -> CommandantProfile:
    account = find_commandant(db, user_id, lock=True)
    verify_dormitory(db, body.dormitory_id)
    phone = normalize_phone(body.phone)
    try:
        db.execute(
            """
            UPDATE public.users SET full_name = %s, phone_encrypted = %s, phone_lookup = %s,
                auth_version = auth_version + 1
            WHERE id = %s
            """,
            (body.full_name, encrypt_phone(phone), phone_lookup(phone), user_id),
        )
    except UniqueViolation:
        raise HTTPException(409, "Для этого номера уже есть аккаунт") from None
    if account["dormitory_id"] != body.dormitory_id:
        db.execute(
            "UPDATE public.commandants SET dormitory_id = %s WHERE user_id = %s",
            (body.dormitory_id, user_id),
        )
    return commandant_profile(find_commandant(db, user_id))


@router.patch("/commandants/{user_id}/active", response_model=CommandantProfile)
def set_commandant_active(user_id: CommandantID, body: UserActivity, db: DB) -> CommandantProfile:
    account = find_commandant(db, user_id, lock=True)
    if body.is_active != account["is_active"]:
        db.execute(
            "UPDATE public.users SET is_active = %s, auth_version = auth_version + 1 WHERE id = %s",
            (body.is_active, user_id),
        )
        account["is_active"] = body.is_active
    return commandant_profile(account)


@router.post("/commandants/{user_id}/password", status_code=204)
def reset_commandant_password(user_id: CommandantID, body: PasswordChange, db: DB) -> None:
    find_commandant(db, user_id, lock=True)
    db.execute(
        "UPDATE public.users SET password_hash = %s, auth_version = auth_version + 1 WHERE id = %s",
        (password_hash.hash(body.password), user_id),
    )


@router.delete("/commandants/{user_id}", status_code=204)
def delete_commandant(user_id: CommandantID, db: DB) -> None:
    find_commandant(db, user_id, lock=True)
    history = db.execute(
        """
        SELECT EXISTS(SELECT 1 FROM public.request_history WHERE changed_by = %(user_id)s)
            OR EXISTS(SELECT 1 FROM public.request_comments WHERE author_id = %(user_id)s) AS present
        """,
        {"user_id": user_id},
    ).fetchone()
    if history["present"]:
        raise HTTPException(409, "У аккаунта есть история в заявках. Его доступ можно отключить")
    db.execute("DELETE FROM public.users WHERE id = %s", (user_id,))
