from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    AlertDistribution,
    AlertLevel,
    AlertProcessStatus,
    AlertRecord,
    TelemetryRecord,
    Waybill,
    WaybillStatus,
)
from app.schemas import (
    AffectedWaybills,
    AlertDistributeRequest,
    AlertDistributionOut,
    AlertOut,
    AlertProcessUpdate,
    AlertWithDistributionOut,
    VehicleRiskOverview,
    WaybillOut,
    WaybillRiskSummary,
)

router = APIRouter(prefix="/alerts", tags=["预警管理"])

_LEVEL_RANK = {
    AlertLevel.INFO: 1,
    AlertLevel.WARNING: 2,
    AlertLevel.CRITICAL: 3,
}


@router.get("", response_model=list[AlertOut])
def list_alerts(
    license_plate: str | None = None,
    waybill_id: str | None = None,
    alert_level: str | None = None,
    process_status: AlertProcessStatus | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    q = db.query(AlertRecord)
    if license_plate:
        q = q.filter(AlertRecord.license_plate == license_plate)
    if waybill_id:
        q = q.filter(AlertRecord.waybill_id == waybill_id)
    if alert_level:
        q = q.filter(AlertRecord.alert_level == alert_level)
    if process_status:
        q = q.filter(AlertRecord.process_status == process_status)
    if start_time:
        q = q.filter(AlertRecord.created_at >= start_time)
    if end_time:
        q = q.filter(AlertRecord.created_at <= end_time)
    return q.order_by(AlertRecord.created_at.desc()).limit(limit).all()


@router.get("/{alert_id}", response_model=AlertOut)
def get_alert(alert_id: str, db: Session = Depends(get_db)):
    alert = db.query(AlertRecord).filter(AlertRecord.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="预警记录不存在")
    return alert


@router.get("/{alert_id}/detail", response_model=AlertWithDistributionOut)
def get_alert_detail(alert_id: str, db: Session = Depends(get_db)):
    alert = db.query(AlertRecord).filter(AlertRecord.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="预警记录不存在")

    distributions = (
        db.query(AlertDistribution)
        .filter(AlertDistribution.alert_id == alert_id)
        .all()
    )

    current_waybill = (
        db.query(Waybill).filter(Waybill.id == alert.waybill_id).first()
    )

    same_vehicle_in_transit = (
        db.query(Waybill)
        .filter(
            Waybill.license_plate == alert.license_plate,
            Waybill.status == WaybillStatus.IN_TRANSIT,
            Waybill.id != alert.waybill_id,
        )
        .all()
    )

    return AlertWithDistributionOut(
        alert=AlertOut.model_validate(alert),
        distributions=[AlertDistributionOut.model_validate(d) for d in distributions],
        affected_waybills=AffectedWaybills(
            current=WaybillOut.model_validate(current_waybill) if current_waybill else None,
            same_vehicle_in_transit=[
                WaybillOut.model_validate(wb) for wb in same_vehicle_in_transit
            ],
        ),
    )


@router.patch("/{alert_id}/process", response_model=AlertOut)
def update_alert_process(
    alert_id: str, body: AlertProcessUpdate, db: Session = Depends(get_db)
):
    alert = db.query(AlertRecord).filter(AlertRecord.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="预警记录不存在")
    alert.process_status = body.process_status
    alert.process_note = body.process_note
    alert.processed_by = body.processed_by
    alert.processed_at = datetime.utcnow()
    db.commit()
    db.refresh(alert)
    return alert


@router.post("/{alert_id}/distribute", response_model=list[AlertDistributionOut])
def distribute_alert(alert_id: str, body: AlertDistributeRequest, db: Session = Depends(get_db)):
    alert = db.query(AlertRecord).filter(AlertRecord.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="预警记录不存在")

    results = []
    for channel in body.channels:
        target_key = channel.value
        target = body.targets.get(target_key, "")
        dist = AlertDistribution(
            alert_id=alert_id,
            channel=channel,
            target=target,
            status="sent",
            sent_at=datetime.utcnow(),
        )
        db.add(dist)
        db.commit()
        db.refresh(dist)
        results.append(dist)
    return results


@router.get("/overview/vehicle/{license_plate}", response_model=VehicleRiskOverview)
def get_vehicle_overview(license_plate: str, db: Session = Depends(get_db)):
    latest = (
        db.query(TelemetryRecord)
        .filter(TelemetryRecord.license_plate == license_plate)
        .order_by(TelemetryRecord.timestamp.desc())
        .first()
    )

    in_transit_waybills = (
        db.query(Waybill)
        .filter(
            Waybill.license_plate == license_plate,
            Waybill.status == WaybillStatus.IN_TRANSIT,
        )
        .all()
    )

    unhandled = (
        db.query(AlertRecord)
        .filter(
            AlertRecord.license_plate == license_plate,
            AlertRecord.process_status == AlertProcessStatus.PENDING,
        )
        .all()
    )

    unhandled_critical = sum(
        1 for a in unhandled if a.alert_level == AlertLevel.CRITICAL
    )
    unhandled_warning = sum(
        1 for a in unhandled if a.alert_level == AlertLevel.WARNING
    )

    highest_level = None
    if unhandled:
        highest_level = max(
            unhandled, key=lambda a: _LEVEL_RANK.get(a.alert_level, 0)
        ).alert_level

    return VehicleRiskOverview(
        license_plate=license_plate,
        latest_latitude=latest.latitude if latest else None,
        latest_longitude=latest.longitude if latest else None,
        latest_temp=latest.compartment_temp if latest else None,
        latest_temp_time=latest.timestamp if latest else None,
        in_transit_waybill_count=len(in_transit_waybills),
        highest_alert_level=highest_level,
        unhandled_alert_count=len(unhandled),
        unhandled_critical_count=unhandled_critical,
        unhandled_warning_count=unhandled_warning,
    )


@router.get("/summary/waybill/{waybill_id}", response_model=WaybillRiskSummary)
def get_waybill_risk_summary(waybill_id: str, db: Session = Depends(get_db)):
    wb = db.query(Waybill).filter(Waybill.id == waybill_id).first()
    if not wb:
        raise HTTPException(status_code=404, detail="运单不存在")

    latest = (
        db.query(TelemetryRecord)
        .filter(TelemetryRecord.license_plate == wb.license_plate)
        .order_by(TelemetryRecord.timestamp.desc())
        .first()
    )

    is_temp_abnormal = False
    if latest:
        is_temp_abnormal = latest.compartment_temp > wb.temp_zone_max

    all_alerts = (
        db.query(AlertRecord)
        .filter(AlertRecord.waybill_id == waybill_id)
        .order_by(AlertRecord.created_at.desc())
        .limit(10)
        .all()
    )

    unclosed = [
        a for a in all_alerts if a.process_status != AlertProcessStatus.CLOSED
    ]

    return WaybillRiskSummary(
        waybill_id=wb.id,
        license_plate=wb.license_plate,
        cargo_type=wb.cargo_type,
        temp_zone_min=wb.temp_zone_min,
        temp_zone_max=wb.temp_zone_max,
        latest_temp=latest.compartment_temp if latest else None,
        is_temp_abnormal=is_temp_abnormal,
        has_unclosed_alert=len(unclosed) > 0,
        unclosed_alert_count=len(unclosed),
        latest_alerts=[AlertOut.model_validate(a) for a in all_alerts],
    )
