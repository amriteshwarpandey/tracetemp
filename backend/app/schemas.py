from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Role = Literal["pending", "viewer", "operator", "admin"]
Text160 = Annotated[str, Field(min_length=1, max_length=160)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProductIn(BaseModel):
    name: Text160
    min_c: float = Field(ge=-120, le=60)
    max_c: float = Field(ge=-120, le=60)
    max_humidity: float | None = Field(None, ge=0, le=100)
    allowed_excursion_minutes: int = Field(ge=0, le=10_000)
    source: str = Field(min_length=3, max_length=300, description="Document these limits come from")

    @model_validator(mode="after")
    def _ordered(self):
        if self.min_c >= self.max_c:
            raise ValueError("min_c must be below max_c")
        return self


class ProductOut(Out):
    id: str
    name: str
    min_c: float
    max_c: float
    max_humidity: float | None
    allowed_excursion_minutes: int
    source: str


class DeviceIn(BaseModel):
    serial: str = Field(pattern=r"^[A-Za-z0-9-]{3,40}$")
    label: str = Field("", max_length=120)


class DeviceOut(Out):
    id: str
    serial: str
    label: str
    is_active: bool
    last_seen_at: datetime | None
    last_temperature: float | None
    last_humidity: float | None
    battery: float | None


class DeviceKey(DeviceOut):
    key: str


class ShipmentIn(BaseModel):
    reference: str = Field(min_length=1, max_length=60)
    product_id: str
    device_id: str
    origin: Text160
    destination: Text160
    started_at: AwareDatetime | None = None


class ExcursionOut(Out):
    id: str
    direction: str
    started_at: datetime
    ended_at: datetime | None
    last_seen_at: datetime
    peak_c: float
    severity: str


class ShipmentOut(Out):
    id: str
    reference: str
    origin: str
    destination: str
    started_at: datetime
    ended_at: datetime | None
    product: ProductOut
    device: DeviceOut


class ShipmentRow(ShipmentOut):
    condition: str  # normal, warning, critical, unknown
    excursions: int
    open_alerts: int


class AlertOut(Out):
    id: str
    kind: str
    severity: str
    message: str
    device_id: str
    shipment_id: str | None
    detail: dict
    created_at: datetime
    resolved_at: datetime | None
    acknowledged_at: datetime | None


class UserOut(Out):
    id: str
    email: str
    name: str
    role: str


class RoleIn(BaseModel):
    role: Role
