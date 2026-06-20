import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Waybill, WaybillStatus
from app.schemas import WaybillCreate, WaybillOut

router = APIRouter(prefix="/waybills", tags=["运单管理"])


@router.post("", response_model=WaybillOut, status_code=201)
def create_waybill(body: WaybillCreate, db: Session = Depends(get_db)):
    route_points_json = None
    if body.route_points:
        route_points_json = json.dumps(
            [{"lat": p.lat, "lon": p.lon, "name": p.name} for p in body.route_points],
            ensure_ascii=False,
        )
    wb = Waybill(
        license_plate=body.license_plate,
        cargo_type=body.cargo_type,
        temp_zone_min=body.temp_zone_min,
        temp_zone_max=body.temp_zone_max,
        planned_route=body.planned_route,
        route_points_json=route_points_json,
        loading_point=body.loading_point,
        loading_latitude=body.loading_latitude,
        loading_longitude=body.loading_longitude,
        unloading_point=body.unloading_point,
        unloading_latitude=body.unloading_latitude,
        unloading_longitude=body.unloading_longitude,
        eta=body.eta,
        status=WaybillStatus.PENDING,
    )
    db.add(wb)
    db.commit()
    db.refresh(wb)
    return wb


@router.get("/{waybill_id}", response_model=WaybillOut)
def get_waybill(waybill_id: str, db: Session = Depends(get_db)):
    wb = db.query(Waybill).filter(Waybill.id == waybill_id).first()
    if not wb:
        raise HTTPException(status_code=404, detail="运单不存在")
    return wb


@router.get("", response_model=list[WaybillOut])
def list_waybills(
    license_plate: str | None = None,
    status: WaybillStatus | None = None,
    db: Session = Depends(get_db),
):
    q = db.query(Waybill)
    if license_plate:
        q = q.filter(Waybill.license_plate == license_plate)
    if status:
        q = q.filter(Waybill.status == status)
    return q.order_by(Waybill.created_at.desc()).limit(200).all()


@router.patch("/{waybill_id}/status", response_model=WaybillOut)
def update_waybill_status(
    waybill_id: str, status: WaybillStatus, db: Session = Depends(get_db)
):
    wb = db.query(Waybill).filter(Waybill.id == waybill_id).first()
    if not wb:
        raise HTTPException(status_code=404, detail="运单不存在")
    wb.status = status
    db.commit()
    db.refresh(wb)
    return wb
