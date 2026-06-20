from app.database import SessionLocal
from app.models import CargoType, ThresholdRule


def seed_default_thresholds():
    db = SessionLocal()
    try:
        existing = db.query(ThresholdRule).count()
        if existing > 0:
            return

        defaults = [
            ThresholdRule(
                cargo_type=CargoType.FROZEN,
                max_temp_offset=1.0,
                continuous_overtemp_seconds=180,
                max_heat_rate_per_min=0.3,
                detour_distance_km=5.0,
                stop_duration_seconds=600,
                door_event_count_threshold=2,
                door_event_window_seconds=1800,
            ),
            ThresholdRule(
                cargo_type=CargoType.CHILLED,
                max_temp_offset=2.0,
                continuous_overtemp_seconds=300,
                max_heat_rate_per_min=0.5,
                detour_distance_km=8.0,
                stop_duration_seconds=600,
                door_event_count_threshold=3,
                door_event_window_seconds=1800,
            ),
            ThresholdRule(
                cargo_type=CargoType.FRESH,
                max_temp_offset=3.0,
                continuous_overtemp_seconds=600,
                max_heat_rate_per_min=1.0,
                detour_distance_km=10.0,
                stop_duration_seconds=900,
                door_event_count_threshold=5,
                door_event_window_seconds=3600,
            ),
        ]
        db.add_all(defaults)
        db.commit()
    finally:
        db.close()
