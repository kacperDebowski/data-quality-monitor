from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import models
from celery_worker import execute_validation_rule
from config import get_settings
from crypto import ConnectionUriDecryptionError
from database import SessionLocal
from routers import connections, dashboard, rules


def trigger_scheduled_rules():
    """Queues every rule for execution; called periodically by APScheduler."""
    db = SessionLocal()
    try:
        rules_to_run = db.query(models.ValidationRule).all()
        for rule in rules_to_run:
            execute_validation_rule.delay(rule.id, models.ExecutionTrigger.SCHEDULED.value)
    finally:
        db.close()


scheduler = BackgroundScheduler()
scheduler.add_job(
    trigger_scheduled_rules, "interval", minutes=5, id="run_all_rules_job", replace_existing=True
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(
    title="Data Quality Monitor API",
    description="API do zarządzania regułami jakości danych (Praca Inżynierska)",
    version="1.0.0",
    lifespan=lifespan,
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


app.include_router(connections.router)
app.include_router(rules.router)
app.include_router(dashboard.router)
