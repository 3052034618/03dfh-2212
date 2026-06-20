import enum
import json
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _uuid_key():
    return uuid.uuid4().hex[:12]


class RoutePointList(list):
    pass


class CargoType(str, enum.Enum):
    FROZEN = "frozen"
    CHILLED = "chilled"
    FRESH = "fresh"


class WaybillStatus(str, enum.Enum):
    PENDING = "pending"
    IN_TRANSIT = "in_transit"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class AlertLevel(str, enum.Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class RiskCause(str, enum.Enum):
    SHORT_FLUCTUATION = "short_fluctuation"
    CONTINUOUS_OVERTEMP = "continuous_overtemp"
    RAPID_HEATING = "rapid_heating"
    DETOUR = "detour"
    TRAFFIC_JAM = "traffic_jam"
    FREQUENT_DOOR = "frequent_door"


class DistributionChannel(str, enum.Enum):
    DISPATCH_SCREEN = "dispatch_screen"
    DRIVER_APP = "driver_app"
    CUSTOMER_SMS = "customer_sms"


class AlertProcessStatus(str, enum.Enum):
    PENDING = "pending"
    ACKNOWLEDGED = "acknowledged"
    PROCESSING = "processing"
    CLOSED = "closed"


class Waybill(Base):
    __tablename__ = "waybills"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_uuid_key)
    license_plate: Mapped[str] = mapped_column(String(20), index=True)
    cargo_type: Mapped[CargoType] = mapped_column(Enum(CargoType))
    temp_zone_min: Mapped[float] = mapped_column(Float)
    temp_zone_max: Mapped[float] = mapped_column(Float)
    planned_route: Mapped[str] = mapped_column(Text)
    route_points_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    loading_point: Mapped[str] = mapped_column(String(200))
    loading_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    loading_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    unloading_point: Mapped[str] = mapped_column(String(200))
    unloading_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    unloading_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    eta: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[WaybillStatus] = mapped_column(
        Enum(WaybillStatus), default=WaybillStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    @property
    def route_points(self) -> list[tuple[float, float]]:
        if not self.route_points_json:
            points = []
            if (
                self.loading_latitude is not None
                and self.loading_longitude is not None
            ):
                points.append((self.loading_latitude, self.loading_longitude))
            if (
                self.unloading_latitude is not None
                and self.unloading_longitude is not None
            ):
                points.append((self.unloading_latitude, self.unloading_longitude))
            return points
        try:
            raw = json.loads(self.route_points_json)
            return [(float(p["lat"]), float(p["lon"])) for p in raw]
        except Exception:
            return []


class TelemetryRecord(Base):
    __tablename__ = "telemetry_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    license_plate: Mapped[str] = mapped_column(String(20), index=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    compartment_temp: Mapped[float] = mapped_column(Float)
    speed_kmh: Mapped[float] = mapped_column(Float, default=0.0)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)


class ThresholdRule(Base):
    __tablename__ = "threshold_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cargo_type: Mapped[CargoType] = mapped_column(Enum(CargoType), unique=True)
    max_temp_offset: Mapped[float] = mapped_column(Float)
    continuous_overtemp_seconds: Mapped[int] = mapped_column(Integer)
    max_heat_rate_per_min: Mapped[float] = mapped_column(Float)
    detour_distance_km: Mapped[float] = mapped_column(Float)
    stop_duration_seconds: Mapped[int] = mapped_column(Integer)
    door_event_count_threshold: Mapped[int] = mapped_column(Integer)
    door_event_window_seconds: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class AlertRecord(Base):
    __tablename__ = "alert_records"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_uuid_key)
    waybill_id: Mapped[str] = mapped_column(String(12), index=True)
    license_plate: Mapped[str] = mapped_column(String(20), index=True)
    alert_level: Mapped[AlertLevel] = mapped_column(Enum(AlertLevel))
    risk_cause: Mapped[RiskCause] = mapped_column(Enum(RiskCause))
    suggested_action: Mapped[str] = mapped_column(String(500))
    temp_reading: Mapped[float] = mapped_column(Float)
    temp_zone_max: Mapped[float] = mapped_column(Float)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    process_status: Mapped[AlertProcessStatus] = mapped_column(
        Enum(AlertProcessStatus), default=AlertProcessStatus.PENDING
    )
    process_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    processed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )


class AlertDistribution(Base):
    __tablename__ = "alert_distributions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[str] = mapped_column(String(12), index=True)
    channel: Mapped[DistributionChannel] = mapped_column(Enum(DistributionChannel))
    target: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AlertProcessLog(Base):
    __tablename__ = "alert_process_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[str] = mapped_column(String(12), index=True)
    from_status: Mapped[AlertProcessStatus | None] = mapped_column(
        Enum(AlertProcessStatus), nullable=True
    )
    to_status: Mapped[AlertProcessStatus] = mapped_column(Enum(AlertProcessStatus))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
