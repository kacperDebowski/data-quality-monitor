from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config import get_settings
from crypto import ConnectionUriDecryptionError
from routers import (
    auth,
    channels,
    connections,
    dashboard,
    notifications,
    profiling,
    rules,
    users,
)

# Scheduling runs in Celery Beat, not in the API process (ADR-014, ADR-024).
app = FastAPI(
    title="Data Quality Monitor API",
    description="API do zarządzania regułami jakości danych (Praca Inżynierska)",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ConnectionUriDecryptionError)
def handle_decryption_error(request: Request, exc: ConnectionUriDecryptionError) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": str(exc)})


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(connections.router)
app.include_router(rules.router)
app.include_router(dashboard.router)
app.include_router(profiling.router)
app.include_router(notifications.router)
app.include_router(channels.router)
