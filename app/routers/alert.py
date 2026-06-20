from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func as sa_func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    AlertDistribution,
    AlertLevel,
    AlertProcessLog,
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
    AlertProcessLogOut,
    AlertProcessNoteAdd,
    AlertProcessUpdate,
    AlertWithDistributionOut,
    VehicleRiskOverview,
    VehicleTodoDetail,
    VehicleTodoItem,
    VehicleTodoStatusGroup,
    VehicleTodoWaybillGroup,
    WaybillOut,
    WaybillRiskSummary,
)

router = APIRouter(prefix="/alerts", tags=["预警管理"])

_LEVEL_RANK = {
    AlertLevel.INFO: 1,
    AlertLevel.WARNING: 2,
    AlertLevel.CRITICAL: 3,
}

_STATUS_GROUP_ORDER = [
    ("unclosed", "未关闭预警"),
    ("processing", "处理中预警"),
    ("closed", "已关闭预警"),
]

_PROCESSING_STATUSES = {AlertProcessStatus.PROCESSING, AlertProcessStatus.ACKNOWLEDGED}


def _classify_status(status: AlertProcessStatus) -> str:
    if status == AlertProcessStatus.PENDING:
        return "unclosed"
    if status in _PROCESSING_STATUSES:
        return "processing"
    return "closed"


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

    process_logs = (
        db.query(AlertProcessLog)
        .filter(AlertProcessLog.alert_id == alert_id)
        .order_by(AlertProcessLog.created_at.asc())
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
        process_logs=[AlertProcessLogOut.model_validate(log) for log in process_logs],
    )


@router.patch("/{alert_id}/process", response_model=AlertOut)
def update_alert_process(
    alert_id: str, body: AlertProcessUpdate, db: Session = Depends(get_db)
):
    alert = db.query(AlertRecord).filter(AlertRecord.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="预警记录不存在")

    old_status = alert.process_status
    new_status = body.process_status

    log = AlertProcessLog(
        alert_id=alert_id,
        from_status=old_status,
        to_status=new_status,
        note=body.process_note,
        processed_by=body.processed_by,
    )
    db.add(log)

    alert.process_status = new_status
    alert.process_note = body.process_note
    alert.processed_by = body.processed_by
    alert.processed_at = datetime.utcnow()
    db.commit()
    db.refresh(alert)
    return alert


@router.post("/{alert_id}/note", response_model=list[AlertProcessLogOut])
def add_process_note(
    alert_id: str, body: AlertProcessNoteAdd, db: Session = Depends(get_db)
):
    alert = db.query(AlertRecord).filter(AlertRecord.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="预警记录不存在")

    log = AlertProcessLog(
        alert_id=alert_id,
        from_status=alert.process_status,
        to_status=alert.process_status,
        note=body.process_note,
        processed_by=body.processed_by,
    )
    db.add(log)

    alert.process_note = body.process_note
    alert.processed_by = body.processed_by
    alert.processed_at = datetime.utcnow()
    db.commit()
    db.refresh(log)

    logs = (
        db.query(AlertProcessLog)
        .filter(AlertProcessLog.alert_id == alert_id)
        .order_by(AlertProcessLog.created_at.asc())
        .all()
    )
    return [AlertProcessLogOut.model_validate(l) for l in logs]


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
    return _build_vehicle_overview(license_plate, db)


@router.get("/overview/waybill/{waybill_id}", response_model=VehicleRiskOverview)
def get_vehicle_overview_by_waybill(waybill_id: str, db: Session = Depends(get_db)):
    wb = db.query(Waybill).filter(Waybill.id == waybill_id).first()
    if not wb:
        raise HTTPException(status_code=404, detail="运单不存在")
    return _build_vehicle_overview(wb.license_plate, db)


def _build_vehicle_overview(license_plate: str, db: Session) -> VehicleRiskOverview:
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


@router.get("/todo/vehicles", response_model=list[VehicleTodoItem])
def get_vehicle_todo(
    license_plate: str | None = None,
    waybill_id: str | None = None,
    alert_level: AlertLevel | None = None,
    process_status: AlertProcessStatus | None = None,
    db: Session = Depends(get_db),
):
    plate_to_alerts: dict[str, list[AlertRecord]] = {}
    waybill_filter_plate_map: dict[str, str] = {}

    if waybill_id:
        wb = db.query(Waybill).filter(Waybill.id == waybill_id).first()
        if not wb:
            return []
        plate = wb.license_plate
        alert_q = db.query(AlertRecord).filter(
            AlertRecord.license_plate == plate,
            AlertRecord.waybill_id == waybill_id,
        )
        if alert_level:
            alert_q = alert_q.filter(AlertRecord.alert_level == alert_level)
        if process_status:
            alert_q = alert_q.filter(AlertRecord.process_status == process_status)
        matched = alert_q.order_by(AlertRecord.created_at.desc()).all()
        plate_to_alerts[plate] = matched
        waybill_filter_plate_map[plate] = waybill_id
    else:
        alert_q = db.query(AlertRecord)
        if license_plate:
            alert_q = alert_q.filter(AlertRecord.license_plate == license_plate)
        if alert_level:
            alert_q = alert_q.filter(AlertRecord.alert_level == alert_level)
        if process_status:
            alert_q = alert_q.filter(AlertRecord.process_status == process_status)
        matched = alert_q.order_by(AlertRecord.created_at.desc()).all()
        for a in matched:
            plate_to_alerts.setdefault(a.license_plate, []).append(a)

    results = []
    for plate, alerts in plate_to_alerts.items():
        unclosed = [a for a in alerts if a.process_status != AlertProcessStatus.CLOSED]

        most_urgent = None
        if unclosed:
            most_urgent = max(unclosed, key=lambda a: _LEVEL_RANK.get(a.alert_level, 0))
        elif alerts:
            most_urgent = alerts[0]

        latest_telemetry = (
            db.query(TelemetryRecord)
            .filter(TelemetryRecord.license_plate == plate)
            .order_by(TelemetryRecord.timestamp.desc())
            .first()
        )

        results.append(
            VehicleTodoItem(
                license_plate=plate,
                latest_temp=latest_telemetry.compartment_temp if latest_telemetry else None,
                latest_temp_time=latest_telemetry.timestamp if latest_telemetry else None,
                unclosed_alert_count=len(unclosed),
                most_urgent_alert=AlertOut.model_validate(most_urgent) if most_urgent else None,
            )
        )

    results.sort(key=lambda x: x.unclosed_alert_count, reverse=True)
    return results


@router.get("/todo/vehicle/{license_plate}/detail", response_model=VehicleTodoDetail)
def get_vehicle_todo_detail(
    license_plate: str,
    waybill_id: str | None = None,
    db: Session = Depends(get_db),
):
    alert_q = db.query(AlertRecord).filter(AlertRecord.license_plate == license_plate)
    if waybill_id:
        alert_q = alert_q.filter(AlertRecord.waybill_id == waybill_id)
    all_alerts = alert_q.order_by(AlertRecord.created_at.desc()).all()

    latest_telemetry = (
        db.query(TelemetryRecord)
        .filter(TelemetryRecord.license_plate == license_plate)
        .order_by(TelemetryRecord.timestamp.desc())
        .first()
    )

    grouped_by_status: dict[str, list[AlertRecord]] = {"unclosed": [], "processing": [], "closed": []}
    for a in all_alerts:
        grouped_by_status[_classify_status(a.process_status)].append(a)

    def _build_group(group_key: str, group_title: str, alerts: list[AlertRecord]) -> VehicleTodoStatusGroup:
        waybill_to_alerts: dict[str, list[AlertRecord]] = {}
        for a in alerts:
            waybill_to_alerts.setdefault(a.waybill_id, []).append(a)

        waybill_groups = []
        for wb_id, wb_alerts in waybill_to_alerts.items():
            wb = db.query(Waybill).filter(Waybill.id == wb_id).first()
            if not wb:
                continue
            highest = max(wb_alerts, key=lambda a: _LEVEL_RANK.get(a.alert_level, 0))
            latest = wb_alerts[0]
            waybill_groups.append(
                VehicleTodoWaybillGroup(
                    waybill=WaybillOut.model_validate(wb),
                    alert_count=len(wb_alerts),
                    highest_alert_level=highest.alert_level,
                    latest_risk_cause=latest.risk_cause,
                    latest_process_status=latest.process_status,
                    alerts=[AlertOut.model_validate(a) for a in wb_alerts[:10]],
                )
            )

        waybill_groups.sort(key=lambda x: _LEVEL_RANK.get(x.highest_alert_level or AlertLevel.INFO), reverse=True)
        return VehicleTodoStatusGroup(
            status_group=group_key,
            status_title=group_title,
            alert_count=len(alerts),
            waybills=waybill_groups,
        )

    groups = [
        _build_group(k, title, grouped_by_status[k]) for k, title in _STATUS_GROUP_ORDER if grouped_by_status[k]]

    return VehicleTodoDetail(
        license_plate=license_plate,
        latest_temp=latest_telemetry.compartment_temp if latest_telemetry else None,
        latest_temp_time=latest_telemetry.timestamp if latest_telemetry else None,
        groups=groups,
        unclosed_total=len(grouped_by_status["unclosed"]),
        processing_total=len(grouped_by_status["processing"]),
        closed_total=len(grouped_by_status["closed"]),
    )


@router.get("/summary/waybill/{waybill_id}", response_model=WaybillRiskSummary)
def get_waybill_risk_summary(
    waybill_id: str,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    db: Session = Depends(get_db),
):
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

    unclosed_count = (
        db.query(sa_func.count(AlertRecord.id))
        .filter(
            AlertRecord.waybill_id == waybill_id,
            AlertRecord.process_status != AlertProcessStatus.CLOSED,
        )
        .scalar()
    )

    alerts_q = db.query(AlertRecord).filter(AlertRecord.waybill_id == waybill_id)
    if start_time:
        alerts_q = alerts_q.filter(AlertRecord.created_at >= start_time)
    if end_time:
        alerts_q = alerts_q.filter(AlertRecord.created_at <= end_time)
    latest_alerts = alerts_q.order_by(AlertRecord.created_at.desc()).limit(5).all()

    return WaybillRiskSummary(
        waybill_id=wb.id,
        license_plate=wb.license_plate,
        cargo_type=wb.cargo_type,
        temp_zone_min=wb.temp_zone_min,
        temp_zone_max=wb.temp_zone_max,
        latest_temp=latest.compartment_temp if latest else None,
        is_temp_abnormal=is_temp_abnormal,
        has_unclosed_alert=unclosed_count > 0,
        unclosed_alert_count=unclosed_count,
        latest_alerts=[AlertOut.model_validate(a) for a in latest_alerts],
    )
