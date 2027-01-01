from fastapi import APIRouter, WebSocket
from sqlalchemy import func, select

from app.api.fleet import Operator, Viewer
from app.core.db import utcnow
from app.core.errors import NotFound
from app.core.realtime import hub
from app.core.security import DB, websocket_user
from app.models import Alert, Device, Reading, Shipment
from app.schemas import AlertOut

router = APIRouter()


@router.get("/alerts", tags=["alerts"])
def alerts(db: DB, _: Viewer, open_only: bool = True, shipment_id: str | None = None) -> list[AlertOut]:
    """Open alerts first, critical before warning, newest first."""
    query = select(Alert)
    if open_only:
        query = query.where(Alert.resolved_at.is_(None))
    if shipment_id:
        query = query.where(Alert.shipment_id == shipment_id)
    return db.scalars(
        query.order_by(Alert.resolved_at.is_not(None), Alert.severity, Alert.created_at.desc()).limit(100)
    ).all()


@router.post("/alerts/{alert_id}/acknowledge", tags=["alerts"])
def acknowledge(alert_id: str, db: DB, user: Operator) -> AlertOut:
    """Say that someone is dealing with it. The alert stays open until the cause is gone."""
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise NotFound("Alert not found.")
    if alert.acknowledged_at is None:
        alert.acknowledged_at, alert.acknowledged_by = utcnow(), user.id
        db.commit()
        hub.publish("fleet", {"type": "alert", "id": alert.id})
    return alert


@router.get("/overview", tags=["fleet"])
def overview(db: DB, _: Viewer) -> dict:
    return {
        "running_shipments": db.scalar(select(func.count(Shipment.id)).where(Shipment.ended_at.is_(None))),
        "active_devices": db.scalar(select(func.count(Device.id)).where(Device.is_active)),
        "open_alerts": db.scalar(select(func.count(Alert.id)).where(Alert.resolved_at.is_(None))),
        "critical_alerts": db.scalar(
            select(func.count(Alert.id)).where(Alert.resolved_at.is_(None), Alert.severity == "critical")
        ),
        "readings": db.scalar(select(func.count()).select_from(Reading)),
    }


@router.websocket("/ws")
async def live(ws: WebSocket) -> None:
    user = websocket_user(ws)
    if user is None or user.role == "pending":
        await ws.close(code=4401)
        return
    await hub.serve(ws, ["fleet"])
