from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite:///./coldchain_alert.db"
    TEMP_BUFFER_WINDOW_SECONDS: int = 120
    DETOUR_THRESHOLD_KM: float = 5.0
    STOP_SPEED_THRESHOLD_KMH: float = 3.0
    STOP_DURATION_THRESHOLD_SECONDS: int = 600
    DOOR_TEMP_DROP_THRESHOLD: float = 2.0
    DOOR_TEMP_RECOVERY_SECONDS: int = 180

    model_config = {"env_prefix": "COLDCHAIN_"}


settings = Settings()
