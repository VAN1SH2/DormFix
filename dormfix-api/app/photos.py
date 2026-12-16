from dataclasses import dataclass
from typing import Annotated
from uuid import uuid4

from fastapi import File, Form, HTTPException, UploadFile

from .database import Database
from .models import Category
from .schemas import RequestCreate


MAX_PHOTOS = 3
MAX_PHOTO_BYTES = 8 * 1024 * 1024
PhotoCategory = Annotated[Category, Form()]
PhotoDescription = Annotated[str, Form(min_length=1, max_length=5000)]
PhotoUploads = Annotated[list[UploadFile], File(min_length=1, max_length=MAX_PHOTOS)]


@dataclass(frozen=True)
class RequestPhoto:
    content: bytes
    media_type: str


def photo_request(category: Category, description: str) -> RequestCreate:
    if not description.strip():
        raise HTTPException(422, "Добавьте описание поломки")
    return RequestCreate(category=category, description=description)


def read_photos(files: list[UploadFile]) -> list[RequestPhoto]:
    result = []
    for file in files:
        content = file.file.read(MAX_PHOTO_BYTES + 1)
        if len(content) > MAX_PHOTO_BYTES:
            raise HTTPException(413, "Одно фото должно занимать не больше 8 МБ")
        if content.startswith(b"\xff\xd8\xff"):
            media_type = "image/jpeg"
        elif content.startswith(b"\x89PNG\r\n\x1a\n") and content[12:16] == b"IHDR":
            media_type = "image/png"
        elif content.startswith(b"RIFF") and content[8:12] == b"WEBP":
            media_type = "image/webp"
        else:
            raise HTTPException(415, "Можно прикрепить фото JPG, PNG или WebP")
        result.append(RequestPhoto(content, media_type))
    return result


def save_photos(db: Database, request_id: int, photos: list[RequestPhoto]) -> None:
    if photos:
        with db.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO public.request_photos (request_id, file_path, content, media_type)
                VALUES (%s, %s, %s, %s)
                """,
                [(request_id, uuid4().hex, photo.content, photo.media_type) for photo in photos],
            )
