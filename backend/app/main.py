from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.api import alerts, auth, fleet, health, ingest, shipments
from app.config import settings
from app.core.errors import install_error_handlers
from app.core.logs import RequestContextMiddleware, setup_logging
from app.core.realtime import hub

setup_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await hub.start()
    yield
    await hub.stop()


app = FastAPI(
    title="TraceTemp",
    version="1.0.0",
    lifespan=lifespan,
    description="Collects signed sensor readings and tracks cold-chain shipments.",
)
app.add_middleware(RequestContextMiddleware)
install_error_handlers(app)

v1 = APIRouter(prefix="/api/v1")
for module in (auth, ingest, fleet, shipments, alerts):
    v1.include_router(module.router)
app.include_router(v1)
app.include_router(health.router)
