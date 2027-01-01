from datetime import datetime

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, JSONType, UTCDateTime, new_id, utcnow


class Row:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class User(Row, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    # pending accounts see nothing until an admin gives them a role
    role: Mapped[str] = mapped_column(String(20), default="pending")  # pending, viewer, operator, admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Product(Row, Base):
    """Storage limits. They come from the product's own validated documents, never from a default."""

    __tablename__ = "products"
    name: Mapped[str] = mapped_column(String(160), unique=True)
    min_c: Mapped[float] = mapped_column(Float)
    max_c: Mapped[float] = mapped_column(Float)
    max_humidity: Mapped[float | None] = mapped_column(Float)
    allowed_excursion_minutes: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(300))  # the document these limits come from


class Device(Row, Base):
    __tablename__ = "devices"
    serial: Mapped[str] = mapped_column(String(40), unique=True)
    label: Mapped[str] = mapped_column(String(120), default="")
    key_version: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_temperature: Mapped[float | None] = mapped_column(Float)
    last_humidity: Mapped[float | None] = mapped_column(Float)
    battery: Mapped[float | None] = mapped_column(Float)


class Shipment(Row, Base):
    __tablename__ = "shipments"
    reference: Mapped[str] = mapped_column(String(60), unique=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id"))
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), index=True)
    origin: Mapped[str] = mapped_column(String(160))
    destination: Mapped[str] = mapped_column(String(160))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    product: Mapped[Product] = relationship()
    device: Mapped[Device] = relationship()


class Reading(Base):
    """One sample. (device, ts) is the identity, so a batch sent twice is stored once.

    On PostgreSQL with TimescaleDB this table is a hypertable partitioned by `ts`.
    """

    __tablename__ = "readings"
    __table_args__ = (Index("ix_readings_shipment_ts", "shipment_id", "ts"),)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime, primary_key=True)
    shipment_id: Mapped[str | None] = mapped_column(ForeignKey("shipments.id"))
    temperature: Mapped[float] = mapped_column(Float)
    humidity: Mapped[float | None] = mapped_column(Float)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Excursion(Row, Base):
    """One unbroken stretch outside the limits."""

    __tablename__ = "excursions"
    __table_args__ = (Index("ix_excursions_shipment_started", "shipment_id", "started_at"),)
    shipment_id: Mapped[str] = mapped_column(ForeignKey("shipments.id", ondelete="CASCADE"))
    direction: Mapped[str] = mapped_column(String(4))  # high, low
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime)
    peak_c: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(10))  # warning, critical


class Alert(Row, Base):
    __tablename__ = "alerts"
    __table_args__ = (Index("ix_alerts_open", "resolved_at", "created_at"),)
    kind: Mapped[str] = mapped_column(String(20))  # excursion, forecast, spike, stuck, offline, battery
    severity: Mapped[str] = mapped_column(String(10))
    message: Mapped[str] = mapped_column(Text)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    shipment_id: Mapped[str | None] = mapped_column(ForeignKey("shipments.id", ondelete="CASCADE"))
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    acknowledged_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
