import logging
import os
from contextlib import asynccontextmanager

import psutil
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
_process = psutil.Process()


class _SkipMetricsAccessLog(logging.Filter):
    # The load test polls /metrics every second; those lines bury the real log.
    def filter(self, record: logging.LogRecord) -> bool:
        return "/metrics" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(_SkipMetricsAccessLog())


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load once at startup so the first call doesn't pay the model load time.
    app.state.engine = create_engine(settings)
    app.state.active_calls = 0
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


@app.get("/metrics")
def metrics() -> dict:
    """Resource use of this server process, polled by the load test.

    cpu_seconds is cumulative, so a client can turn two readings into CPU %
    for exactly the window it cares about.
    """
    cpu = _process.cpu_times()
    return {
        "cpu_seconds": round(cpu.user + cpu.system, 3),
        "rss_mb": round(_process.memory_info().rss / 1024**2),
        "active_calls": app.state.active_calls,
        "logical_cpus": psutil.cpu_count(),
        "model_threads": settings.cpu_threads,
    }


app.include_router(stream_router)
