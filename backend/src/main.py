"""FastAPI application entrypoint for MILLD AI Customer Support."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.chat import router as chat_router
from src.api.employees import router as employees_router
from src.api.integrations import router as integrations_router
from src.api.knowledge import router as knowledge_router
from src.api.routing import router as routing_router
from src.config import Config
from src.db.main import async_session_maker, initdb
from src.db.seed import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await initdb()
    async with async_session_maker() as session:
        await seed_database(session)
    yield


app = FastAPI(
    title="MILLD AI Customer Support",
    version="0.1.0",
    lifespan=lifespan,
)

origins = [
    origin.strip()
    for origin in Config.FRONTEND_ORIGIN.split(",")
    if origin.strip()
]
if origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(chat_router, prefix="/api")
app.include_router(knowledge_router, prefix="/api")
app.include_router(employees_router, prefix="/api")
app.include_router(routing_router, prefix="/api")
app.include_router(integrations_router, prefix="/api")
