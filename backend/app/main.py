
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.logging_config import setup_logging
from app.core.redis import close_redis, redis_client
from app.websockets.manager import manager
from app.workers.outbox_worker import run_outbox_worker
from app.middleware.request_logging import RequestLoggingMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.db.session import engine


setup_logging()
logger = logging.getLogger(__name__)



@asynccontextmanager
async def lifespan(app: FastAPI):
    stop_event = asyncio.Event()
    worker_task = None

    logger.info("Application startup initiated")

    try:
        await redis_client.ping()
        logger.info("Redis connection established")

        await manager.start(redis_client)
        logger.info("WebSocket event distribution initialized")

        worker_task = asyncio.create_task(
            run_outbox_worker(stop_event),
            name="denden-outbox-worker",
        )
        logger.info("Outbox worker started")

        yield

    finally:
        logger.info("Application shutdown initiated")
        stop_event.set()

        # Stop the outbox worker
        if worker_task is not None:
            try:
                await asyncio.wait_for(
                    asyncio.shield(worker_task),
                    timeout=10,
                )
                logger.info("Outbox worker stopped gracefully")

            except asyncio.TimeoutError:
                logger.warning(
                    "Outbox worker shutdown timed out; cancelling"
                )
                worker_task.cancel()

                try:
                    await worker_task
                except asyncio.CancelledError:
                    logger.info("Outbox worker cancelled")
                except Exception:
                    logger.exception("Outbox worker failed during shutdown")

            except asyncio.CancelledError:
                logger.info("Outbox worker was cancelled")

            except Exception:
                logger.exception("Outbox worker exited with an error")

        # Independently clean up each resource so one failure
        # does not prevent the remaining resources from closing.
        cleanup_steps = [
            ("WebSocket manager", manager.stop),
            ("Redis connection", close_redis),
            ("PostgreSQL engine", engine.dispose),
        ]

        for resource_name, cleanup in cleanup_steps:
            try:
                await cleanup()
                logger.info("%s released successfully", resource_name)
            except Exception:
                logger.exception(
                    "Failed to release %s",
                    resource_name,
                )

        logger.info("Application shutdown cleanup completed")



app = FastAPI(
    title="DEN DEN CONNECT",
    description="Distributed Real-Time Messaging System",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(api_router)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(RateLimitMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
async def root():
    return {
        "project": "DEN DEN CONNECT",
        "message": "The communication network is online!",
        "status": "operational",
    }


@app.get("/health")
async def health_check():
    return {"status": "healthy"}

@app.get("/health/live")
async def liveness_check():
    return {"status": "alive"}


@app.get("/health/ready")
async def readiness_check():
    checks = {
        "postgres": "unavailable",
        "redis": "unavailable",
    }

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        checks["postgres"] = "healthy"
    except Exception:
        logger.exception("PostgreSQL readiness check failed")

    try:
        await redis_client.ping()
        checks["redis"] = "healthy"
    except Exception:
        logger.exception("Redis readiness check failed")

    ready = all(status == "healthy" for status in checks.values())

    # Expose aggregate readiness only; detailed dependency state is kept in
    # server logs and should not be disclosed by a public health endpoint.
    response_data = {
        "status": "ready" if ready else "not_ready",
    }

    return JSONResponse(
        status_code=200 if ready else 503,
        content=response_data,
    )

