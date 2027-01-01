import logging
import smtplib
import ssl
from email.message import EmailMessage

import httpx

from app.config import settings
from app.core.db import session_scope
from app.core.tasks import celery_app
from app.models import Alert
from app.pipeline import find_offline

log = logging.getLogger(__name__)
celery_app.conf.beat_schedule = {"find-offline": {"task": "find_offline_devices", "schedule": 60}}


@celery_app.task(name="find_offline_devices")
def find_offline_devices() -> int:
    return find_offline()


@celery_app.task(
    name="deliver_alert", autoretry_for=(httpx.HTTPError, OSError), retry_backoff=True, max_retries=5
)
def deliver_alert(alert_id: str) -> None:
    """Send an alert outside the dashboard, when email or a webhook is configured."""
    if not (settings.smtp_host and settings.alert_email_to) and not settings.alert_webhook_url:
        return
    with session_scope() as db:
        alert = db.get(Alert, alert_id)
        if alert is None or alert.resolved_at:
            return
        body = {
            "id": alert.id,
            "kind": alert.kind,
            "severity": alert.severity,
            "message": alert.message,
            "created_at": alert.created_at.isoformat(),
        }
    if settings.alert_webhook_url:
        httpx.post(settings.alert_webhook_url, json=body, timeout=10).raise_for_status()
    if settings.smtp_host and settings.alert_email_to:
        send_email(f"[{body['severity']}] {body['message'][:120]}", body["message"])


def send_email(subject: str, text: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject.replace("\n", " ")
    message["From"], message["To"] = settings.alert_email_from, ", ".join(settings.alert_email_to)
    message.set_content(text)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_username:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(settings.smtp_username, settings.smtp_password or "")
        smtp.send_message(message)
