from pydantic import model_validator

from app.core.config import CoreSettings

DEV_DEVICE_SECRET = "dev-only-device-secret-change-me"


class Settings(CoreSettings):
    # Every device key is derived from this, so a database leak does not expose device keys.
    device_master_secret: str = DEV_DEVICE_SECRET

    offline_after_minutes: int = 20
    forecast_minutes: int = 30
    max_reading_age_days: int = 30

    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    mqtt_tls: bool = False

    # Alerts always reach the dashboard. Email and webhook are extra, and off when empty.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    alert_email_from: str = "alerts@tracetemp.local"
    alert_email_to: list[str] = []
    alert_webhook_url: str | None = None  # for SMS gateways, Slack, PagerDuty

    @model_validator(mode="after")
    def _device_secret(self):
        if self.is_production and (
            self.device_master_secret == DEV_DEVICE_SECRET or len(self.device_master_secret) < 32
        ):
            raise ValueError("DEVICE_MASTER_SECRET must be at least 32 random characters in production")
        return self


settings = Settings()
