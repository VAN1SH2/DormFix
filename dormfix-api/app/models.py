from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    RESIDENT = "resident"
    WORKER = "worker"
    COMMANDANT = "commandant"
    SUPERADMIN = "superadmin"


class Category(StrEnum):
    CARPENTER = "carpenter"
    PLUMBER = "plumber"
    ELECTRICIAN = "electrician"


class RequestStatus(StrEnum):
    CREATED = "created"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Actor:
    id: int
    role: Role
    dormitory_id: int | None
    room_id: int | None = None
    specialization: str | None = None
