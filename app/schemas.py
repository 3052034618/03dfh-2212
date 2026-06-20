from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models import AlertLevel, AlertProcessStatus, CargoType, DistributionChannel, RiskCause, WaybillStatus


class RoutePoint(BaseModel):
    lat: float
    lon: float
    name: str | None = None


class WaybillCreate(BaseModel):
    license_plate: str = Field(..., max_length=20)
    cargo_type: CargoType
    temp_zone_min: float
    temp_zone_max: float
    planned_route: str
    route_points: list[RoutePoint] | None = None
    loading_point: str = Field(..., max_length=200)
    loading_latitude: float | None = None
    loading_longitude: float | None = None
    unloading_point: str = Field(..., max_length=200)
    unloading_latitude: float | None = None
    unloading_longitude: float | None = None
    eta: datetime


class WaybillOut(BaseModel):
    id: str
    license_plate: str
    cargo_type: CargoType
    temp_zone_min: float
    temp_zone_max: float
    planned_route: str
    loading_point: str
    loading_latitude: float | None
    loading_longitude: float | None
    unloading_point: str
    unloading_latitude: float | None
    unloading_longitude: float | None
    eta: datetime
    status: WaybillStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class TelemetryUpload(BaseModel):
    license_plate: str = Field(..., max_length=20)
    latitude: float
    longitude: float
    compartment_temp: float
    speed_kmh: float = 0.0
    timestamp: datetime


class TelemetryOut(BaseModel):
    id: int
    license_plate: str
    latitude: float
    longitude: float
    compartment_temp: float
    speed_kmh: float
    timestamp: datetime

    model_config = {"from_attributes": True}


class AlertSummary(BaseModel):
    id: str
    waybill_id: str
    alert_level: AlertLevel
    risk_cause: RiskCause
    suggested_action: str
    temp_reading: float
    temp_zone_max: float
    latitude: float | None
    longitude: float | None
    detail: str | None
    process_status: AlertProcessStatus
    created_at: datetime
    affected_waybill: WaybillOut | None = None

    model_config = {"from_attributes": True}


class TelemetryUploadResponse(BaseModel):
    telemetry: TelemetryOut
    has_alert: bool
    alerts: list[AlertSummary]


class ThresholdRuleCreate(BaseModel):
    cargo_type: CargoType
    max_temp_offset: float = Field(2.0, description="允许超出温区上限的偏移量(°C)")
    continuous_overtemp_seconds: int = Field(300, description="连续超温秒数阈值")
    max_heat_rate_per_min: float = Field(0.5, description="升温速率阈值(°C/min)")
    detour_distance_km: float = Field(5.0, description="绕路距离阈值(km)")
    stop_duration_seconds: int = Field(600, description="停车时长阈值(秒)")
    door_event_count_threshold: int = Field(3, description="开门事件次数阈值")
    door_event_window_seconds: int = Field(1800, description="开门事件统计窗口(秒)")


class ThresholdRuleUpdate(BaseModel):
    max_temp_offset: float | None = Field(None, description="允许超出温区上限的偏移量(°C)")
    continuous_overtemp_seconds: int | None = Field(None, description="连续超温秒数阈值")
    max_heat_rate_per_min: float | None = Field(None, description="升温速率阈值(°C/min)")
    detour_distance_km: float | None = Field(None, description="绕路距离阈值(km)")
    stop_duration_seconds: int | None = Field(None, description="停车时长阈值(秒)")
    door_event_count_threshold: int | None = Field(None, description="开门事件次数阈值")
    door_event_window_seconds: int | None = Field(None, description="开门事件统计窗口(秒)")


class ThresholdRuleOut(BaseModel):
    id: int
    cargo_type: CargoType
    max_temp_offset: float
    continuous_overtemp_seconds: int
    max_heat_rate_per_min: float
    detour_distance_km: float
    stop_duration_seconds: int
    door_event_count_threshold: int
    door_event_window_seconds: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AlertOut(BaseModel):
    id: str
    waybill_id: str
    license_plate: str
    alert_level: AlertLevel
    risk_cause: RiskCause
    suggested_action: str
    temp_reading: float
    temp_zone_max: float
    latitude: float | None
    longitude: float | None
    detail: str | None
    process_status: AlertProcessStatus
    process_note: str | None
    processed_at: datetime | None
    processed_by: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AlertDistributeRequest(BaseModel):
    alert_id: str
    channels: list[DistributionChannel]
    targets: dict[str, str]


class AlertDistributionOut(BaseModel):
    id: int
    alert_id: str
    channel: DistributionChannel
    target: str
    status: str
    sent_at: datetime | None

    model_config = {"from_attributes": True}


class AffectedWaybills(BaseModel):
    current: WaybillOut | None = None
    same_vehicle_in_transit: list[WaybillOut] = Field(default_factory=list)


class AlertWithDistributionOut(BaseModel):
    alert: AlertOut
    distributions: list[AlertDistributionOut]
    affected_waybills: AffectedWaybills
    process_logs: list["AlertProcessLogOut"] = Field(default_factory=list)


class AlertProcessUpdate(BaseModel):
    process_status: AlertProcessStatus
    process_note: str | None = None
    processed_by: str | None = None


class AlertProcessNoteAdd(BaseModel):
    process_note: str
    processed_by: str | None = None


class AlertProcessLogOut(BaseModel):
    id: int
    alert_id: str
    from_status: AlertProcessStatus | None
    to_status: AlertProcessStatus
    note: str | None
    processed_by: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class VehicleRiskOverview(BaseModel):
    license_plate: str
    latest_latitude: float | None = None
    latest_longitude: float | None = None
    latest_temp: float | None = None
    latest_temp_time: datetime | None = None
    in_transit_waybill_count: int
    highest_alert_level: AlertLevel | None = None
    unhandled_alert_count: int
    unhandled_critical_count: int
    unhandled_warning_count: int


class VehicleTodoItem(BaseModel):
    license_plate: str
    latest_temp: float | None = None
    latest_temp_time: datetime | None = None
    unclosed_alert_count: int
    most_urgent_alert: AlertOut | None = None


class VehicleTodoWaybillGroup(BaseModel):
    waybill: WaybillOut
    alert_count: int
    highest_alert_level: AlertLevel | None = None
    latest_risk_cause: RiskCause | None = None
    latest_process_status: AlertProcessStatus | None = None
    alerts: list[AlertOut] = Field(default_factory=list)


class VehicleTodoStatusGroup(BaseModel):
    status_group: str
    status_title: str
    alert_count: int
    waybills: list[VehicleTodoWaybillGroup] = Field(default_factory=list)


class VehicleTodoDetail(BaseModel):
    license_plate: str
    latest_temp: float | None = None
    latest_temp_time: datetime | None = None
    groups: list[VehicleTodoStatusGroup] = Field(default_factory=list)
    unclosed_total: int
    processing_total: int
    closed_total: int


class WaybillRiskSummary(BaseModel):
    waybill_id: str
    license_plate: str
    cargo_type: CargoType
    temp_zone_min: float
    temp_zone_max: float
    latest_temp: float | None = None
    is_temp_abnormal: bool
    has_unclosed_alert: bool
    unclosed_alert_count: int
    latest_alerts: list[AlertOut] = Field(default_factory=list)
