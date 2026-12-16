from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query
from psycopg.errors import UniqueViolation

from .api_tags import COMMANDANT_SITE
from .auth import CurrentActor, create_account
from .database import DB, Database
from .models import Actor, Role
from .schemas import ResidentRoomChange, Room, RoomCreate, RoomWithResidents, UserActivity, UserProfile, WorkerRegistration

router = APIRouter(tags=[COMMANDANT_SITE])
UserID = Annotated[int, Path(gt=0, le=2_147_483_647)]
room_ascending = "parts[1]::bigint ASC NULLS LAST, parts[2]::bigint ASC NULLS FIRST, room_number, id"
room_descending = "parts[1]::bigint DESC NULLS LAST, parts[2]::bigint DESC NULLS LAST, room_number DESC, id DESC"
room_orders = {
    None: "room_number, id",
    "number_asc": room_ascending,
    "number_desc": room_descending,
    "floor_asc": "(parts[2] IS NULL), " + room_ascending,
    "floor_desc": "(parts[2] IS NULL), " + room_descending,
}

directory_query = """
    SELECT u.id, u.full_name, u.role, u.is_active, d.id AS dormitory_id,
           d.number AS dormitory_number, room.id AS room_id, room.room_number, w.specialization
    FROM public.users u
    LEFT JOIN public.residents r ON r.user_id = u.id AND u.role = 'resident'
    LEFT JOIN public.rooms room ON room.id = r.room_id
    LEFT JOIN public.workers w ON w.user_id = u.id AND u.role = 'worker'
    LEFT JOIN public.commandants c ON c.user_id = u.id AND u.role = 'commandant'
    JOIN public.dormitories d ON d.id = COALESCE(
        room.dormitory_id, r.unassigned_dormitory_id, w.dormitory_id, c.dormitory_id
    )
    WHERE d.id = %(dormitory_id)s
"""


def commandant_only(actor: Actor) -> None:
    if actor.role != Role.COMMANDANT:
        raise HTTPException(403, "Действие доступно коменданту")


def get_user(db: Database, dormitory_id: int, user_id: int) -> dict[str, Any]:
    return db.execute(
        directory_query + " AND u.id = %(user_id)s",
        {"dormitory_id": dormitory_id, "user_id": user_id},
    ).fetchone()


@router.get("/users", response_model=list[UserProfile])
def list_users(
    db: DB,
    actor: CurrentActor,
    role: Role | None = None,
    is_active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    unassigned: bool = False,
) -> list[dict[str, Any]]:
    commandant_only(actor)
    query = directory_query
    params: dict[str, Any] = {"dormitory_id": actor.dormitory_id, "limit": limit, "offset": offset}
    if role is not None:
        query += " AND u.role = %(role)s"
        params["role"] = role
    if is_active is not None:
        query += " AND u.is_active = %(is_active)s"
        params["is_active"] = is_active
    if unassigned:
        query += " AND r.unassigned_dormitory_id = %(dormitory_id)s"
    query += " ORDER BY u.id LIMIT %(limit)s OFFSET %(offset)s"
    return db.execute(query, params).fetchall()


@router.post("/users/workers", status_code=201, response_model=UserProfile)
def create_worker(body: WorkerRegistration, db: DB, actor: CurrentActor) -> dict[str, Any]:
    commandant_only(actor)
    user_id = create_account(
        db, full_name=body.full_name, phone=body.phone, password=body.password, role=Role.WORKER,
    )
    db.execute(
        "INSERT INTO public.workers (user_id, dormitory_id, specialization) VALUES (%s, %s, %s)",
        (user_id, actor.dormitory_id, body.specialization),
    )
    return get_user(db, actor.dormitory_id, user_id)


@router.patch("/users/{user_id}/active", response_model=UserProfile)
def update_activity(
    user_id: UserID, body: UserActivity, db: DB, actor: CurrentActor,
) -> dict[str, Any]:
    commandant_only(actor)
    account = db.execute(
        directory_query + " AND u.id = %(user_id)s AND u.role IN ('resident', 'worker') FOR UPDATE OF u",
        {"dormitory_id": actor.dormitory_id, "user_id": user_id},
    ).fetchone()
    if account is None:
        raise HTTPException(404, "Жилец или мастер не найден в твоём общежитии")
    if not body.is_active and account["role"] == Role.WORKER:
        has_active_work = db.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM public.repair_requests
                WHERE worker_id = %s AND status = 'in_progress'
            ) AS found
            """,
            (user_id,),
        ).fetchone()["found"]
        if has_active_work:
            raise HTTPException(409, "У мастера есть заявки в работе")
    if body.is_active != account["is_active"]:
        db.execute(
            "UPDATE public.users SET is_active = %s, auth_version = auth_version + 1 WHERE id = %s",
            (body.is_active, user_id),
        )
    account["is_active"] = body.is_active
    return account


@router.patch(
    "/users/{user_id}/room", response_model=UserProfile,
    summary="Назначить, сменить или снять привязку комнаты жильца",
    description="Передайте текущий ID комнаты и номер новой комнаты своего общежития. "
    "Для снятия привязки передайте null вместо нового номера.",
)
def change_resident_room(
    user_id: UserID, body: ResidentRoomChange, db: DB, actor: CurrentActor,
) -> dict[str, Any]:
    commandant_only(actor)
    resident = db.execute(
        """
        SELECT r.room_id
        FROM public.residents r
        JOIN public.users u ON u.id = r.user_id AND u.role = 'resident'
        WHERE r.user_id = %s AND COALESCE(r.unassigned_dormitory_id, (
            SELECT dormitory_id FROM public.rooms WHERE id = r.room_id
        )) = %s
        FOR NO KEY UPDATE OF r
        """,
        (user_id, actor.dormitory_id),
    ).fetchone()
    if resident is None:
        raise HTTPException(404, "Жилец не найден в твоём общежитии")
    if resident["room_id"] != body.expected_room_id:
        raise HTTPException(409, "Привязка комнаты изменилась. Открой жильца заново.")

    room_id = None
    if body.room_number is not None:
        room = db.execute(
            """
            SELECT id FROM public.rooms
            WHERE dormitory_id = %s AND room_number = %s
            FOR SHARE
            """,
            (actor.dormitory_id, body.room_number),
        ).fetchone()
        if room is None:
            raise HTTPException(404, "Комната с таким номером не найдена в твоём общежитии")
        room_id = room["id"]

    db.execute(
        "UPDATE public.residents SET room_id = %s, unassigned_dormitory_id = %s WHERE user_id = %s",
        (room_id, actor.dormitory_id if room_id is None else None, user_id),
    )
    return get_user(db, actor.dormitory_id, user_id)


@router.get("/rooms", response_model=list[RoomWithResidents | Room])
def list_rooms(
    db: DB,
    actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    search: Annotated[str, Query(max_length=10)] = "",
    sort: Literal["number_asc", "number_desc", "floor_asc", "floor_desc"] | None = None,
    floor: Annotated[int | None, Query(ge=0, le=99_999_999)] = None,
    include_residents: bool = False,
) -> list[dict[str, Any]]:
    commandant_only(actor)
    order = room_orders[sort]
    rooms = db.execute(
        f"""
        SELECT id, dormitory_id, room_number
        FROM (
            SELECT id, dormitory_id, room_number,
                   regexp_match(room_number, '^([0-9]+)(?:-([0-9]+))?$') AS parts
            FROM public.rooms
            WHERE dormitory_id = %(dormitory_id)s AND strpos(lower(room_number), lower(%(search)s)) > 0
        ) AS matches
        WHERE (%(floor)s::integer IS NULL OR (parts[2] IS NOT NULL AND parts[1]::bigint = %(floor)s))
        ORDER BY {order} LIMIT %(limit)s OFFSET %(offset)s
        """,
        {"dormitory_id": actor.dormitory_id, "search": search.strip(), "floor": floor, "limit": limit, "offset": offset},
    ).fetchall()
    if not include_residents or not rooms:
        return rooms

    residents_by_room = {room["id"]: [] for room in rooms}
    for resident in db.execute(
        """
        SELECT r.room_id, u.id, u.full_name, u.is_active
        FROM public.residents r JOIN public.users u ON u.id = r.user_id
        WHERE r.room_id = ANY(%s) AND u.role = 'resident'
        ORDER BY u.full_name, u.id
        """,
        (list(residents_by_room),),
    ):
        residents_by_room[resident["room_id"]].append(resident)
    for room in rooms:
        room["residents"] = residents_by_room[room["id"]]
    return rooms


@router.get("/rooms/floors", response_model=list[int])
def list_room_floors(db: DB, actor: CurrentActor) -> list[int]:
    commandant_only(actor)
    rows = db.execute(
        """
        SELECT DISTINCT floor
        FROM (
            SELECT substring(room_number FROM '^([0-9]+)-[0-9]+$')::integer AS floor
            FROM public.rooms WHERE dormitory_id = %s
        ) AS numbered_rooms
        WHERE floor IS NOT NULL ORDER BY floor
        """,
        (actor.dormitory_id,),
    ).fetchall()
    return [row["floor"] for row in rows]


@router.post("/rooms", status_code=201, response_model=Room)
def create_room(body: RoomCreate, db: DB, actor: CurrentActor) -> dict[str, Any]:
    commandant_only(actor)
    try:
        return db.execute(
            """
            INSERT INTO public.rooms (dormitory_id, room_number) VALUES (%s, %s)
            RETURNING id, dormitory_id, room_number
            """,
            (actor.dormitory_id, body.room_number),
        ).fetchone()
    except UniqueViolation:
        raise HTTPException(409, "Комната с таким номером уже есть") from None
