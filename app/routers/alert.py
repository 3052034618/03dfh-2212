from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AlertDistribution, AlertRecord, Waybill, WaybillStatus
from app.schemas import (
    AffectedWaybills,
    AlertDistributeRequest,
    AlertDistributionOut,
    AlertOut,
    AlertWithDistributionOut,
    WaybillOut,
)

router = APIRouter(prefix="/alerts", tags=["预警管理"])


@router.get("", response_model=list[AlertOut])
def list_alerts(
    license_plate: str | None = None,
    waybill_id: str | None = None,
    alert_level: str | None = None,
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
