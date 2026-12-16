from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool, StringConstraints

from .models import Category, RequestStatus, Role


class Login(BaseModel):
    login: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=254)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=1024)]


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{43}$")]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
TelegramID = Annotated[int, Field(gt=0, le=4_503_599_627_370_495)]


class OneTimeCode(BaseModel):
    code: str
    expires_at: datetime


class RegistrationCodeCreate(BaseModel):
    room_id: Annotated[int, Field(gt=0, le=2_147_483_647)]


class ResidentRegistration(BaseModel):
    full_name: FullName
    invite_code: Code


class WebsiteRegistration(ResidentRegistration):
    phone: Phone
    password: Password


class WorkerRegistration(BaseModel):
    full_name: FullName
    phone: Phone
    password: Password
    specialization: Category


class PasswordSetup(BaseModel):
    code: Code
    password: Password


class UserProfile(BaseModel):
    id: int
    full_name: str
    role: Role
    is_active: bool
    dormitory_id: int | None
    dormitory_number: str | None
    room_id: int | None
    room_number: str | None
    specialization: Category | None


class UserActivity(BaseModel):
    is_active: StrictBool


class Dormitory(BaseModel):
    id: int
    number: str


class CommandantUpdate(BaseModel):
    full_name: FullName
    phone: Phone
    dormitory_id: Annotated[int, Field(gt=0, le=2_147_483_647)]


class CommandantCreate(CommandantUpdate):
    password: Password


class CommandantProfile(CommandantUpdate):
    id: int
    dormitory_number: str
    is_active: bool


class PasswordChange(BaseModel):
    password: Password


RoomNumber = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]


class RoomCreate(BaseModel):
    room_number: RoomNumber


class Room(RoomCreate):
    id: int
    dormitory_id: int


class RoomResident(BaseModel):
    id: int
    full_name: str
    is_active: bool


class RoomWithResidents(Room):
    residents: list[RoomResident]


class ResidentRoomChange(BaseModel):
    expected_room_id: Annotated[int, Field(gt=0, le=2_147_483_647)] | None
    room_number: RoomNumber | None


class TelegramIdentity(BaseModel):
    chat_id: TelegramID


class TelegramContact(TelegramIdentity):
    phone: Phone
    contact_user_id: TelegramID


class TelegramRegistration(TelegramContact, ResidentRegistration):
    pass


class TelegramLink(TelegramIdentity):
    code: Code


class NotificationBatch(BaseModel):
    limit: Annotated[int, Field(ge=1, le=50)] = 10


class NotificationDelivery(BaseModel):
    lease_id: UUID


class TelegramNotification(NotificationDelivery):
    id: int
    chat_id: TelegramID
    request_id: int
    status: RequestStatus
    created_at: datetime


class RequestCreate(BaseModel):
    category: Category
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class TelegramRequestCreate(TelegramIdentity):
    request: RequestCreate


class RepairRequest(BaseModel):
    id: int
    resident_id: int | None
    room_id: int
    room_number: str
    dormitory_number: str
    worker_id: int | None
    category: Category
    description: str
    status: RequestStatus
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


class HistoryEvent(BaseModel):
    event_type: str
    changed_by: int | None
    old_status: RequestStatus | None
    new_status: RequestStatus | None
    old_worker_id: int | None
    new_worker_id: int | None
    created_at: datetime


class PhotoReference(BaseModel):
    id: int


class RequestDetail(RepairRequest):
    history: list[HistoryEvent]
    photos: list[PhotoReference]
