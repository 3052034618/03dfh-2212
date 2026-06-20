from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import Base, engine
from app.models import CargoType, ThresholdRule
from app.routers import alert, telemetry, threshold, waybill
from app.services.seed import seed_default_thresholds


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_default_thresholds()
    yield


app = FastAPI(
    title="冷藏车路线温漂预警服务",
    description="面向冷链企业的统一温漂预警后端，支持运单接收、风险判断和消息分发",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(waybill.router, prefix="/api/v1")
app.include_router(telemetry.router, prefix="/api/v1")
app.include_router(threshold.router, prefix="/api/v1")
app.include_router(alert.router, prefix="/api/v1")


@app.get("/health")
def health_check():
    return {"status": "ok"}
