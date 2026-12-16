from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException

from .database import Database
from .models import RequestStatus


def enqueue_notification(db: Database, request_id: int, status: RequestStatus) -> None:
    db.execute(
        """
        INSERT INTO public.telegram_notifications (request_id, resident_id, status)
        SELECT req.id, r.user_id, %s
        FROM public.repair_requests req
        JOIN public.residents r ON r.user_id = req.resident_id
        JOIN public.users u ON u.id = r.user_id
        WHERE req.id = %s AND r.telegram_chat_id IS NOT NULL AND u.is_active
        """,
        (status, request_id),
    )


def lease_notifications(db: Database, limit: int) -> list[dict[str, Any]]:
    return db.execute(
        """
        WITH ready AS (
            SELECT n.id, r.telegram_chat_id AS chat_id
            FROM public.telegram_notifications n
            JOIN public.residents r ON r.user_id = n.resident_id
            JOIN public.users u ON u.id = n.resident_id
            WHERE n.delivered_at IS NULL AND n.available_at <= now()
              AND r.telegram_chat_id IS NOT NULL AND u.is_active AND u.role = 'resident'
              AND NOT EXISTS (
                  SELECT 1 FROM public.telegram_notifications prior
                  WHERE prior.request_id = n.request_id AND prior.id < n.id
                    AND prior.delivered_at IS NULL
              )
            ORDER BY n.id LIMIT %s FOR UPDATE OF n SKIP LOCKED
        ), claimed AS (
            UPDATE public.telegram_notifications n
            SET lease_id = %s, available_at = now() + interval '60 seconds'
            FROM ready WHERE n.id = ready.id
            RETURNING n.id, ready.chat_id, n.request_id, n.status, n.created_at, n.lease_id
        )
        SELECT * FROM claimed ORDER BY id
        """,
        (limit, uuid4()),
    ).fetchall()


def acknowledge_notification(db: Database, notification_id: int, lease_id: UUID) -> None:
    delivered = db.execute(
        """
        UPDATE public.telegram_notifications
        SET delivered_at = COALESCE(delivered_at, now())
        WHERE id = %s AND lease_id = %s
        RETURNING id
        """,
        (notification_id, lease_id),
    ).fetchone()
    if delivered is None:
        raise HTTPException(409, "Уведомление больше не закреплено за этой попыткой доставки")
