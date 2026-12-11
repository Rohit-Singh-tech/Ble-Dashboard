from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from app.config import settings
from app.repositories.app_repo import AppRepository
from app.routers import auth, datalogger, packets, registry, uploads, users


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.ENVIRONMENT != "test":
        try:
            AppRepository().ensure_default_admin()
        except Exception:
            pass
    yield


app = FastAPI(
    title="BLE Sense Ecosystem — Serverless AWS API",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(uploads.router, prefix="/api")
app.include_router(packets.router, prefix="/api")
app.include_router(datalogger.router, prefix="/api")
app.include_router(registry.router, prefix="/api")


@app.get("/")
def root():
    return {
        "service": "BLE Sense Serverless AWS API",
        "environment": settings.ENVIRONMENT,
        "docs": "/docs",
    }


@app.get("/api/health")
def health():
    return {"status": "healthy", "environment": settings.ENVIRONMENT}


# AWS Lambda Entrypoint via Mangum (lazy-initialized so local uvicorn/pytest never creates an event loop at import time)
_mangum_handler = None


def handler(event, context):
    global _mangum_handler
    if _mangum_handler is None:
        _mangum_handler = Mangum(app, lifespan="auto")
    return _mangum_handler(event, context)
