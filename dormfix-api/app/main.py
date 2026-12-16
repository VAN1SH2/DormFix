import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import auth, directory, registration, requests, superadmin, telegram
from .api_tags import HEALTH_CHECK, SITE_TAGS, SUPERADMIN_SITE, TELEGRAM_BOT
from .database import DB

app = FastAPI(
    title="Сервис заявок на ремонт в общежитии",
    openapi_tags=[{"name": tag} for tag in (*SITE_TAGS, SUPERADMIN_SITE, TELEGRAM_BOT, HEALTH_CHECK)],
)
web_origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()]
if web_origins:
    app.add_middleware(
        CORSMiddleware, allow_origins=web_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"],
    )
app.include_router(auth.router)
app.include_router(registration.router)
app.include_router(directory.router)
app.include_router(requests.router)
app.include_router(telegram.router)
app.include_router(superadmin.router)


@app.get("/health", tags=[HEALTH_CHECK])
def health(db: DB) -> dict[str, str]:
    db.execute("SELECT 1")
    return {"status": "ok"}
