import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .routers import auth, events
from .services.gcal import EventNotFound, GoogleReauthRequired

log = logging.getLogger("calendar")
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.mongodb_uri:
        try:
            from .db import ensure_indexes, get_db
            await ensure_indexes(get_db())
        except Exception as exc:  # don't crash boot on a transient DB hiccup
            log.warning("index creation skipped: %s", exc)
    yield


app = FastAPI(title="Shared Calendar API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip().rstrip("/") for o in settings.frontend_origin.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(GoogleReauthRequired)
async def _reauth(_: Request, __: GoogleReauthRequired):
    return JSONResponse(status_code=401, content={
        "error": "google_reauth_required",
        "message": "Google access for this user is missing or expired. Sign in again on the web app.",
    })


@app.exception_handler(EventNotFound)
async def _not_found(_: Request, __: EventNotFound):
    return JSONResponse(status_code=404, content={"error": "not_found", "message": "Event not found."})


@app.exception_handler(HTTPException)
async def _http(_: Request, exc: HTTPException):
    content = exc.detail if isinstance(exc.detail, dict) else {"error": "error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=content, headers=getattr(exc, "headers", None))


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(events.router)
