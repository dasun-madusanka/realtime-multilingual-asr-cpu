import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.stream import router as stream_router
from app.asr.factory import create_engine
from app.config import settings

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load once at startup so the first call doesn't pay the model load time.
    app.state.engine = create_engine(settings)
    log.info("ASR engine ready: %s", settings.asr_engine)
    yield


app = FastAPI(title="Realtime Multilingual ASR", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "engine": settings.asr_engine}


app.include_router(stream_router)
