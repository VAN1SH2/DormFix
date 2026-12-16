import hashlib
import hmac
import os
import re

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException


def normalize_phone(value: str) -> str:
    compact = re.sub(r"[\s().-]", "", value)
    if re.fullmatch(r"8[0-9]{10}", compact):
        compact = "+7" + compact[1:]
    elif re.fullmatch(r"[0-9]{10}", compact):
        compact = "+7" + compact
    elif compact.isascii() and compact.isdecimal():
        compact = "+" + compact
    if not re.fullmatch(r"\+[1-9][0-9]{7,14}", compact):
        raise HTTPException(422, "Укажи телефон в международном формате")
    return compact


def phone_lookup(phone: str) -> str:
    secret = os.getenv("PHONE_LOOKUP_SECRET", "").encode()
    if len(secret) < 32:
        raise HTTPException(503, "Задай PHONE_LOOKUP_SECRET в .env")
    return hmac.new(secret, phone.encode(), hashlib.sha256).hexdigest()


def phone_cipher() -> Fernet:
    try:
        return Fernet(os.getenv("PHONE_ENCRYPTION_KEY", "").encode())
    except ValueError:
        raise HTTPException(503, "Задай корректный PHONE_ENCRYPTION_KEY в .env") from None


def encrypt_phone(phone: str) -> str:
    return phone_cipher().encrypt(phone.encode()).decode()


def decrypt_phone(ciphertext: str) -> str:
    try:
        return phone_cipher().decrypt(ciphertext.encode()).decode()
    except (InvalidToken, UnicodeDecodeError):
        raise HTTPException(503, "Не удалось расшифровать телефон") from None
