import math
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AlertLevel,
    AlertRecord,
    RiskCause,
    TelemetryRecord,
    ThresholdRule,
    Waybill,
    WaybillStatus,
)
from app.schemas import TelemetryUpload, AlertSummary, WaybillOut


def _haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlon / 2) ** 2
    )
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _point_to_segment_distance_km(
    p_lat: float, p_lon: float, a_lat: float, a_lon: float, b_lat: float, b_lon: float
) -> float:
    dx = b_lon - a_lon
    dy = b_lat - a_lat
    if dx == 0 and dy == 0:
        return _haversine_km(p_lat, p_lon, a_lat, a_lon)
    t = ((p_lon - a_lon) * dx + (p_lat - a_lat) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    proj_lon = a_lon + t * dx
    proj_lat = a_lat + t * dy
    return _haversine_km(p_lat, p_lon, proj_lat, proj_lon)


def _point_to_route_deviation_km(
    p_lat: float, p_lon: float, route_points: list[tuple[float, float]]
) -> float:
    if not route_points:
        return 0.0
    if len(route_points) == 1:
        return _haversine_km(p_lat, p_lon, route_points[0][0], route_points[0][1])
    min_dist = float("inf")
    for i in range(len(route_points) - 1):
        a_lat, a_lon = route_points[i]
        b_lat, b_lon = route_points[i + 1]
        dist = _point_to_segment_distance_km(p_lat, p_lon, a_lat, a_lon, b_lat, b_lon)
        if dist < min_dist:
            min_dist = dist
    return min_dist


def _get_active_waybills(license_plate: str, db: Session) -> list[Waybill]:
    return (
        db.query(Waybill)
        .filter(
            Waybill.license_plate == license_plate,
            Waybill.status == WaybillStatus.IN_TRANSIT,
        )
        .all()
    )


def _get_threshold(cargo_type, db: Session) -> ThresholdRule | None:
    return db.query(ThresholdRule).filter(ThresholdRule.cargo_type == cargo_type).first()


def _get_recent_telemetry(
    license_plate: str, window_seconds: int, db: Session
) -> list[TelemetryRecord]:
    cutoff = datetime.utcnow() - timedelta(seconds=window_seconds)
    return (
        db.query(TelemetryRecord)
        .filter(
            TelemetryRecord.license_plate == license_plate,
            TelemetryRecord.timestamp >= cutoff,
        )
        .order_by(TelemetryRecord.timestamp.asc())
        .all()
    )


def _check_continuous_overtemp(
    recent: list[TelemetryRecord], temp_zone_max: float, threshold: ThresholdRule
) -> tuple[bool, float]:
    effective_limit = temp_zone_max + threshold.max_temp_offset
    streak_start = None
    last_over = None
    for r in recent:
        if r.compartment_temp > effective_limit:
            if streak_start is None:
                streak_start = r.timestamp
            last_over = r.timestamp
        else:
            streak_start = None
            last_over = None
    if streak_start is None or last_over is None:
        return False, 0.0
    duration = (last_over - streak_start).total_seconds()
    return duration >= threshold.continuous_overtemp_seconds, duration


def _check_rapid_heating(
    recent: list[TelemetryRecord], threshold: ThresholdRule
) -> tuple[bool, float]:
    if len(recent) < 2:
        return False, 0.0
    grouped: dict[str, list[TelemetryRecord]] = {}
    for r in recent:
        key = r.timestamp.strftime("%Y%m%d%H%M")
        grouped.setdefault(key, []).append(r)
    minutes = sorted(grouped.keys())
    avg_by_minute = []
    for m in minutes:
        temps = [r.compartment_temp for r in grouped[m]]
        avg_by_minute.append(sum(temps) / len(temps))
    max_rate = 0.0
    for i in range(1, len(avg_by_minute)):
        rate = avg_by_minute[i] - avg_by_minute[i - 1]
        if rate > max_rate:
            max_rate = rate
    return max_rate >= threshold.max_heat_rate_per_min, max_rate


def _check_detour_against_plan(
    waybill: Waybill,
    upload: TelemetryUpload,
    recent: list[TelemetryRecord],
    threshold: ThresholdRule,
) -> tuple[bool, float]:
    route_points = waybill.route_points
    if not route_points:
        return False, 0.0

    latest_lat, latest_lon = upload.latitude, upload.longitude
    deviation = _point_to_route_deviation_km(latest_lat, latest_lon, route_points)
    if deviation < threshold.detour_distance_km:
        return False, deviation

    if len(recent) < 3:
        return False, deviation

    consistent_count = 0
    for r in recent[-5:]:
        d = _point_to_route_deviation_km(r.latitude, r.longitude, route_points)
        if d >= threshold.detour_distance_km:
            consistent_count += 1
    if consistent_count < 2:
        return False, deviation

    return True, deviation


def _check_traffic_jam(
    recent: list[TelemetryRecord], threshold: ThresholdRule
) -> tuple[bool, float]:
    if not recent:
        return False, 0.0
    stopped_start = None
    stopped_end = None
    for r in recent:
        if r.speed_kmh < settings.STOP_SPEED_THRESHOLD_KMH:
            if stopped_start is None:
                stopped_start = r.timestamp
            stopped_end = r.timestamp
        else:
            if stopped_start is not None and stopped_end is not None:
                dur = (stopped_end - stopped_start).total_seconds()
                if dur >= threshold.stop_duration_seconds:
                    return True, dur
            stopped_start = None
            stopped_end = None
    if stopped_start is not None and stopped_end is not None:
        dur = (stopped_end - stopped_start).total_seconds()
        if dur >= threshold.stop_duration_seconds:
            return True, dur
    return False, 0.0


def _check_frequent_door(
    recent: list[TelemetryRecord], threshold: ThresholdRule
) -> tuple[bool, int]:
    if len(recent) < 2:
        return False, 0
    events = []
    for i in range(1, len(recent)):
        drop = recent[i - 1].compartment_temp - recent[i].compartment_temp
        if drop >= settings.DOOR_TEMP_DROP_THRESHOLD:
            if (
                not events
                or (recent[i].timestamp - events[-1]).total_seconds()
                > settings.DOOR_TEMP_RECOVERY_SECONDS
            ):
                events.append(recent[i].timestamp)
    window = timedelta(seconds=threshold.door_event_window_seconds)
    if len(events) < threshold.door_event_count_threshold:
        return False, len(events)
    for i in range(len(events)):
        count = 1
        for j in range(i + 1, len(events)):
            if (events[j] - events[i]) <= window:
                count += 1
            else:
                break
        if count >= threshold.door_event_count_threshold:
            return True, count
    return False, len(events)


def _make_alert(
    waybill: Waybill,
    level: AlertLevel,
    cause: RiskCause,
    action: str,
    temp: float,
    detail: str | None,
    lat: float | None,
    lon: float | None,
    db: Session,
) -> AlertRecord:
    alert = AlertRecord(
        waybill_id=waybill.id,
        license_plate=waybill.license_plate,
        alert_level=level,
        risk_cause=cause,
        suggested_action=action,
        temp_reading=temp,
        temp_zone_max=waybill.temp_zone_max,
        latitude=lat,
        longitude=lon,
        detail=detail,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def _determine_alert_level(cause: RiskCause, value: float, threshold: ThresholdRule) -> AlertLevel:
    if cause == RiskCause.CONTINUOUS_OVERTEMP:
        if value > threshold.continuous_overtemp_seconds * 2:
            return AlertLevel.CRITICAL
        return AlertLevel.WARNING
    if cause == RiskCause.RAPID_HEATING:
        if value > threshold.max_heat_rate_per_min * 2:
            return AlertLevel.CRITICAL
        return AlertLevel.WARNING
    if cause in (RiskCause.DETOUR, RiskCause.TRAFFIC_JAM, RiskCause.FREQUENT_DOOR):
        return AlertLevel.WARNING
    return AlertLevel.INFO


_SUGGESTED_ACTIONS = {
    RiskCause.CONTINUOUS_OVERTEMP: "立即检查制冷设备运行状态，联系司机确认车门密封情况",
    RiskCause.RAPID_HEATING: "检查制冷设备是否正常运转，确认车厢门是否频繁开启",
    RiskCause.DETOUR: "联系司机确认行驶路线，评估是否需要重新规划路径",
    RiskCause.TRAFFIC_JAM: "关注堵车持续时长，评估是否需要改道或通知客户延迟",
    RiskCause.FREQUENT_DOOR: "确认装卸流程是否合规，减少中途非计划开门次数",
    RiskCause.SHORT_FLUCTUATION: "温度波动在允许范围内，持续关注后续变化",
}


def evaluate_telemetry(upload: TelemetryUpload, db: Session) -> list[AlertSummary]:
    generated_alerts: list[AlertSummary] = []
    waybills = _get_active_waybills(upload.license_plate, db)
    if not waybills:
        return generated_alerts

    for wb in waybills:
        threshold = _get_threshold(wb.cargo_type, db)
        if threshold is None:
            continue

        effective_limit = wb.temp_zone_max + threshold.max_temp_offset
        is_overtemp = upload.compartment_temp > effective_limit

        lookback = max(
            threshold.continuous_overtemp_seconds,
            threshold.door_event_window_seconds,
            1800,
        )
        recent = _get_recent_telemetry(upload.license_plate, lookback, db)

        cont_overtemp, cont_dur = _check_continuous_overtemp(
            recent, wb.temp_zone_max, threshold
        )
        rapid_heat, heat_rate = _check_rapid_heating(recent, threshold)
        detour, detour_km = _check_detour_against_plan(wb, upload, recent, threshold)
        jam, jam_dur = _check_traffic_jam(recent, threshold)
        door, door_count = _check_frequent_door(recent, threshold)

        triggered = [cont_overtemp, rapid_heat, detour, jam, door]

        if is_overtemp and not any(triggered):
            cutoff = datetime.utcnow() - timedelta(
                seconds=settings.TEMP_BUFFER_WINDOW_SECONDS
            )
            existing = (
                db.query(AlertRecord)
                .filter(
                    AlertRecord.license_plate == upload.license_plate,
                    AlertRecord.waybill_id == wb.id,
                    AlertRecord.risk_cause == RiskCause.SHORT_FLUCTUATION,
                    AlertRecord.created_at >= cutoff,
                )
                .first()
            )
            if not existing:
                alert = _make_alert(
                    wb,
                    AlertLevel.INFO,
                    RiskCause.SHORT_FLUCTUATION,
                    _SUGGESTED_ACTIONS[RiskCause.SHORT_FLUCTUATION],
                    upload.compartment_temp,
                    f"温度短暂波动至{upload.compartment_temp}°C，超过上限{wb.temp_zone_max}°C",
                    upload.latitude,
                    upload.longitude,
                    db,
                )
                generated_alerts.append(
                    AlertSummary.model_validate(
                        {
                            **alert.__dict__,
                            "affected_waybill": WaybillOut.model_validate(wb),
                        }
                    )
                )
            continue

        if not any(triggered):
            continue

        causes = []
        if cont_overtemp:
            causes.append(
                (RiskCause.CONTINUOUS_OVERTEMP, cont_dur, f"连续超温{cont_dur:.0f}秒")
            )
        if rapid_heat:
            causes.append(
                (RiskCause.RAPID_HEATING, heat_rate, f"升温速率{heat_rate:.2f}°C/min")
            )
        if detour:
            causes.append(
                (RiskCause.DETOUR, detour_km, f"偏离计划路线{detour_km:.1f}km")
            )
        if jam:
            causes.append(
                (RiskCause.TRAFFIC_JAM, jam_dur, f"堵车停留{jam_dur:.0f}秒")
            )
        if door:
            causes.append(
                (RiskCause.FREQUENT_DOOR, door_count, f"检测到{door_count}次疑似开门")
            )

        if not causes:
            continue

        primary_cause, primary_val, detail_text = causes[0]
        level = _determine_alert_level(primary_cause, primary_val, threshold)

        if len(causes) > 1:
            extra = "；".join(c[2] for c in causes[1:])
            detail_text = detail_text + "，叠加风险：" + extra

        recent_minutes = 300
        recent_alerts_count = (
            db.query(AlertRecord)
            .filter(
                AlertRecord.license_plate == upload.license_plate,
                AlertRecord.waybill_id == wb.id,
                AlertRecord.risk_cause == primary_cause,
                AlertRecord.created_at
                >= datetime.utcnow() - timedelta(seconds=recent_minutes),
            )
            .count()
        )
        if recent_alerts_count > 2:
            level = AlertLevel.CRITICAL

        alert = _make_alert(
            wb,
            level,
            primary_cause,
            _SUGGESTED_ACTIONS[primary_cause],
            upload.compartment_temp,
            detail_text,
            upload.latitude,
            upload.longitude,
            db,
        )
        generated_alerts.append(
            AlertSummary.model_validate(
                {
                    **alert.__dict__,
                    "affected_waybill": WaybillOut.model_validate(wb),
                }
            )
        )

    return generated_alerts
