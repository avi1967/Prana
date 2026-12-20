"""Environment-driven configuration for the Green Wave backend."""
from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server
    app_name: str = "Adaptive Zero-Install Ambulance Green Wave API"
    app_version: str = "2.0.0"
    host: str = "0.0.0.0"
    port: int = 8001
    cors_origins: str = "*"

    # Safety & mode
    simulation_mode: bool = True
    environment: str = "hackathon-demo"

    # MQTT (public broker for non-sensitive demo payloads only)
    mqtt_enabled: bool = True
    mqtt_broker: str = "broker.hivemq.com"
    mqtt_port: int = 1883
    mqtt_topic_prefix: str = "greenwave/navimumbai/v1"
    mqtt_keepalive_sec: int = 60
    mqtt_connect_timeout_sec: float = 5.0

    # Module 1: Detection thresholds
    siren_confidence_threshold: float = 0.75
    flush_trigger_min_m: float = 40.0
    flush_trigger_max_m: float = 750.0
    clearance_radius_m: float = 25.0

    # Module 2: Queue-Flush defaults
    default_startup_lost_time_sec: float = 4.0
    min_flush_sec: int = 15
    max_flush_sec: int = 90
    flush_safety_grace_sec: int = 15

    # Module 4: Choke-Point Escalation
    stall_speed_threshold_kmh: float = 10.0
    escalation_zone_radius_m: float = 350.0
    escalation_pin_radius_m: float = 50.0

    # Module 5: Corridor Recovery
    recovery_duration_sec: int = 300
    perpendicular_bonus_sec: int = 12

    # Optional external API keys (never required for demo mode)
    google_maps_api_key: str = ""
    mappls_api_key: str = ""
    swiggy_fleet_webhook_url: str = ""
    zomato_fleet_webhook_url: str = ""
    police_dispatch_webhook_url: str = ""

    @property
    def cors_origin_list(self) -> List[str]:
        origins = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        return origins or ["*"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
