from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import TelemetryRecord
from app.schemas import TelemetryOut, TelemetryUpload, TelemetryUploadResponse
from app.services.risk_engine import evaluate_telemetry

router = APIRouter(prefix="/telemetry", tags=["遥测上报"])


@router.post("", response_model=TelemetryUploadResponse, status_code=201)
def upload_telemetry(body: TelemetryUpload, db: Session = Depends(get_db)):
    record = TelemetryRecord(
        license_plate=body.license_plate,
        latitude=body.latitude,
        longitude=body.longitude,
        compartment_temp=body.compartment_temp,
        speed_kmh=body.speed_kmh,
        timestamp=body.timestamp,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    alerts = evaluate_telemetry(body, db)

    return TelemetryUploadResponse(
        telemetry=TelemetryOut.model_validate(record),
        has_alert=len(alerts) > 0,
        alerts=alerts,
    )


@router.get("/{license_plate}/latest", response_model=list[TelemetryOut])
def get_latest_telemetry(
    license_plate: str, limit: int = 50, db: Session = Depends(get_db)
):
    rows = (
        db.query(TelemetryRecord)
        .filter(TelemetryRecord.license_plate == license_plate)
        .order_by(TelemetryRecord.timestamp.desc())
        .limit(limit)
        .all()
    )
    return rows
