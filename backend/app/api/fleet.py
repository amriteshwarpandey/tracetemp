from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.cache import cache_delete
from app.core.errors import Conflict, NotFound
from app.core.security import DB, require_role
from app.models import Device, Product, User
from app.schemas import DeviceIn, DeviceKey, DeviceOut, ProductIn, ProductOut, RoleIn, UserOut
from app.signing import device_key

Viewer = Annotated[User, Depends(require_role("viewer", "operator", "admin"))]
Operator = Annotated[User, Depends(require_role("operator", "admin"))]
Admin = Annotated[User, Depends(require_role("admin"))]
router = APIRouter()


@router.get("/devices", tags=["devices"])
def devices(db: DB, _: Viewer) -> list[DeviceOut]:
    return db.scalars(select(Device).order_by(Device.serial)).all()


@router.post("/devices", status_code=201, tags=["devices"])
def add_device(body: DeviceIn, db: DB, _: Admin) -> DeviceKey:
    """The key is in this response only. Flash it to the device."""
    device = Device(**body.model_dump())
    db.add(device)
    try:
        db.commit()
    except IntegrityError as exc:
        raise Conflict("A device with this serial already exists.") from exc
    return _with_key(device)


@router.post("/devices/{device_id}/rotate-key", tags=["devices"])
def rotate_key(device_id: str, db: DB, _: Admin) -> DeviceKey:
    """Issue a new key. The old one stops working at once."""
    device = _device(db, device_id)
    device.key_version += 1
    db.commit()
    cache_delete(f"device-key:{device.serial}")
    return _with_key(device)


@router.post("/devices/{device_id}/{action}", tags=["devices"])
def switch_device(device_id: str, action: str, db: DB, _: Admin) -> DeviceOut:
    if action not in ("activate", "deactivate"):
        raise NotFound("Unknown action.")
    device = _device(db, device_id)
    device.is_active = action == "activate"
    db.commit()
    cache_delete(f"device-key:{device.serial}")
    return device


def _device(db, device_id: str) -> Device:
    device = db.get(Device, device_id)
    if device is None:
        raise NotFound("Device not found.")
    return device


def _with_key(device: Device) -> DeviceKey:
    return DeviceKey(
        **DeviceOut.model_validate(device).model_dump(), key=device_key(device.serial, device.key_version)
    )


@router.get("/products", tags=["products"])
def products(db: DB, _: Viewer) -> list[ProductOut]:
    return db.scalars(select(Product).order_by(Product.name)).all()


@router.post("/products", status_code=201, tags=["products"])
def add_product(body: ProductIn, db: DB, _: Admin) -> ProductOut:
    """Products cannot be edited, because past shipments were judged by these limits."""
    product = Product(**body.model_dump())
    db.add(product)
    try:
        db.commit()
    except IntegrityError as exc:
        raise Conflict("A product with this name already exists.") from exc
    return product


@router.get("/users", tags=["users"])
def users(db: DB, _: Admin) -> list[UserOut]:
    return db.scalars(select(User).order_by(User.created_at)).all()


@router.put("/users/{user_id}/role", tags=["users"])
def set_role(user_id: str, body: RoleIn, db: DB, admin: Admin) -> UserOut:
    if user_id == admin.id:
        raise Conflict("You cannot change your own role.")
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found.")
    user.role = body.role
    db.commit()
    return user
