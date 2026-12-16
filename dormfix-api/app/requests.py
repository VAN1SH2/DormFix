from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response, UploadFile

from .api_tags import COMMANDANT_SITE, RESIDENT_SITE, SITE_TAGS, WORKER_SITE
from .auth import CurrentActor
from .database import DB, Database
from .models import Actor, RequestStatus, Role
from .notifications import enqueue_notification
from .photos import PhotoCategory, PhotoDescription, PhotoUploads, photo_request, read_photos, save_photos
from .schemas import RepairRequest, RequestCreate, RequestDetail

router = APIRouter(prefix="/requests")
RequestID = Annotated[int, Path(gt=0, le=2_147_483_647)]

request_query = """
    SELECT r.*, room.room_number, d.number AS dormitory_number
    FROM public.repair_requests r
    JOIN public.rooms room ON room.id = r.room_id
    JOIN public.dormitories d ON d.id = room.dormitory_id
"""


def visibility(actor: Actor) -> tuple[str, dict[str, Any]]:
    if actor.role == Role.SUPERADMIN:
        raise HTTPException(403, "Заявки доступны в кабинетах общежитий")
    if actor.role == Role.RESIDENT:
        return "r.resident_id = %(actor_id)s", {"actor_id": actor.id}
    if actor.role == Role.COMMANDANT:
        return "room.dormitory_id = %(dormitory_id)s", {"dormitory_id": actor.dormitory_id}
    return (
        """
        room.dormitory_id = %(dormitory_id)s AND (
            r.worker_id = %(actor_id)s OR (
                r.worker_id IS NULL AND r.status = 'created'
                AND r.category = %(specialization)s
            )
        )
        """,
        {
            "dormitory_id": actor.dormitory_id,
            "actor_id": actor.id,
            "specialization": actor.specialization,
        },
    )


def get_detail(db: Database, actor: Actor, request_id: int) -> dict[str, Any]:
    clause, params = visibility(actor)
    repair = db.execute(
        f"""
        WITH visible_request AS (
            {request_query} WHERE ({clause}) AND r.id = %(request_id)s
        )
        SELECT repair.*, COALESCE((
            SELECT jsonb_agg(h ORDER BY h.created_at, h.id)
            FROM public.request_history h
            WHERE h.request_id = repair.id
        ), '[]'::jsonb) AS history, COALESCE((
            SELECT jsonb_agg(jsonb_build_object('id', p.id) ORDER BY p.id)
            FROM public.request_photos p
            WHERE p.request_id = repair.id AND p.content IS NOT NULL
        ), '[]'::jsonb) AS photos
        FROM visible_request repair
        """,
        {**params, "request_id": request_id},
    ).fetchone()
    if repair is None:
        raise HTTPException(404, "Заявка не найдена")
    return repair


def add_event(
    db: Database,
    request_id: int,
    actor_id: int,
    event: Literal["created", "worker_changed", "status_changed"],
    *,
    old_status: RequestStatus | None = None,
    new_status: RequestStatus | None = None,
    new_worker_id: int | None = None,
) -> None:
    db.execute(
        """
        INSERT INTO public.request_history
            (request_id, changed_by, event_type, old_status, new_status, new_worker_id)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (request_id, actor_id, event, old_status, new_status, new_worker_id),
    )
    if event == "status_changed" and new_status is not None:
        enqueue_notification(db, request_id, new_status)


@router.get("", response_model=list[RepairRequest], tags=SITE_TAGS)
def list_requests(
    db: DB,
    actor: CurrentActor,
    status: RequestStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[dict[str, Any]]:
    clause, params = visibility(actor)
    query = f"{request_query} WHERE ({clause})"
    if status is not None:
        query += " AND r.status = %(status)s"
        params["status"] = status
    query += " ORDER BY r.created_at DESC, r.id DESC LIMIT %(limit)s OFFSET %(offset)s"
    return db.execute(query, {**params, "limit": limit, "offset": offset}).fetchall()


@router.get("/{request_id}", response_model=RequestDetail, tags=SITE_TAGS)
def read_request(request_id: RequestID, db: DB, actor: CurrentActor) -> dict[str, Any]:
    return get_detail(db, actor, request_id)


@router.get("/{request_id}/photos/{photo_id}", response_class=Response, tags=SITE_TAGS)
def request_photo(request_id: RequestID, photo_id: RequestID, db: DB, actor: CurrentActor) -> Response:
    clause, params = visibility(actor)
    photo = db.execute(
        f"""
        WITH visible_request AS (
            {request_query} WHERE ({clause}) AND r.id = %(request_id)s
        )
        SELECT p.content, p.media_type
        FROM public.request_photos p JOIN visible_request r ON r.id = p.request_id
        WHERE p.id = %(photo_id)s AND p.content IS NOT NULL
        """,
        {**params, "request_id": request_id, "photo_id": photo_id},
    ).fetchone()
    if photo is None:
        raise HTTPException(404, "Фото не найдено")
    return Response(
        photo["content"], media_type=photo["media_type"],
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.post("", status_code=201, response_model=RequestDetail, tags=[RESIDENT_SITE])
def create_request(body: RequestCreate, db: DB, actor: CurrentActor) -> dict[str, Any]:
    return save_request(body, db, actor)


@router.post("/with-photos", status_code=201, response_model=RequestDetail, tags=[RESIDENT_SITE])
def create_request_with_photos(
    category: PhotoCategory, description: PhotoDescription, photos: PhotoUploads, db: DB, actor: CurrentActor,
) -> dict[str, Any]:
    return save_request(photo_request(category, description), db, actor, photos)


def save_request(
    body: RequestCreate, db: Database, actor: Actor, uploads: list[UploadFile] | None = None,
) -> dict[str, Any]:
    if actor.role != Role.RESIDENT:
        raise HTTPException(403, "Создавать заявки может жилец")
    resident = db.execute(
        "SELECT room_id FROM public.residents WHERE user_id = %s FOR SHARE", (actor.id,),
    ).fetchone()
    if resident is None or resident["room_id"] is None:
        raise HTTPException(409, "Комната не назначена. Обратитесь к коменданту.")
    photos = read_photos(uploads or [])
    request_id = db.execute(
        """
        INSERT INTO public.repair_requests (resident_id, room_id, category, description)
        VALUES (%s, %s, %s, %s)
        RETURNING id
        """,
        (actor.id, resident["room_id"], body.category, body.description),
    ).fetchone()["id"]
    save_photos(db, request_id, photos)
    add_event(db, request_id, actor.id, "created", new_status=RequestStatus.CREATED)
    return get_detail(db, actor, request_id)


@router.post("/{request_id}/claim", response_model=RequestDetail, tags=[WORKER_SITE])
def claim_request(request_id: RequestID, db: DB, actor: CurrentActor) -> dict[str, Any]:
    if actor.role != Role.WORKER:
        raise HTTPException(403, "Взять заявку может мастер")
    updated = db.execute(
        """
        UPDATE public.repair_requests r
        SET worker_id = %s, status = 'in_progress', updated_at = now()
        FROM public.rooms room
        WHERE r.id = %s AND room.id = r.room_id AND room.dormitory_id = %s
          AND r.category = %s AND r.status = 'created' AND r.worker_id IS NULL
        RETURNING r.id
        """,
        (actor.id, request_id, actor.dormitory_id, actor.specialization),
    ).fetchone()
    if updated is None:
        raise HTTPException(409, "Заявка недоступна для взятия в работу")
    add_event(db, request_id, actor.id, "worker_changed", new_worker_id=actor.id)
    add_event(
        db, request_id, actor.id, "status_changed",
        old_status=RequestStatus.CREATED, new_status=RequestStatus.IN_PROGRESS,
    )
    return get_detail(db, actor, request_id)


@router.post("/{request_id}/complete", response_model=RequestDetail, tags=[WORKER_SITE])
def complete_request(request_id: RequestID, db: DB, actor: CurrentActor) -> dict[str, Any]:
    if actor.role != Role.WORKER:
        raise HTTPException(403, "Завершить заявку может мастер")
    updated = db.execute(
        """
        UPDATE public.repair_requests r
        SET status = 'completed', closed_at = now(), updated_at = now()
        FROM public.rooms room
        WHERE r.id = %s AND room.id = r.room_id AND room.dormitory_id = %s
          AND r.worker_id = %s AND r.status = 'in_progress'
        RETURNING r.id
        """,
        (request_id, actor.dormitory_id, actor.id),
    ).fetchone()
    if updated is None:
        raise HTTPException(409, "Заявка недоступна для завершения")
    add_event(
        db, request_id, actor.id, "status_changed",
        old_status=RequestStatus.IN_PROGRESS, new_status=RequestStatus.COMPLETED,
    )
    return get_detail(db, actor, request_id)


@router.post("/{request_id}/cancel", response_model=RequestDetail, tags=[COMMANDANT_SITE])
def cancel_request(request_id: RequestID, db: DB, actor: CurrentActor) -> dict[str, Any]:
    if actor.role != Role.COMMANDANT:
        raise HTTPException(403, "Отменить заявку может комендант")
    repair = db.execute(
        """
        SELECT r.status FROM public.repair_requests r
        JOIN public.rooms room ON room.id = r.room_id
        WHERE r.id = %s AND room.dormitory_id = %s
        FOR UPDATE OF r
        """,
        (request_id, actor.dormitory_id),
    ).fetchone()
    if repair is None:
        raise HTTPException(404, "Заявка не найдена")
    if repair["status"] not in (RequestStatus.CREATED, RequestStatus.IN_PROGRESS):
        raise HTTPException(409, "Заявка уже закрыта")
    db.execute(
        """
        UPDATE public.repair_requests
        SET status = 'cancelled', closed_at = now(), updated_at = now()
        WHERE id = %s
        """,
        (request_id,),
    )
    add_event(
        db, request_id, actor.id, "status_changed",
        old_status=RequestStatus(repair["status"]), new_status=RequestStatus.CANCELLED,
    )
    return get_detail(db, actor, request_id)
