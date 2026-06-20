from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CargoType, ThresholdRule
from app.schemas import ThresholdRuleCreate, ThresholdRuleOut, ThresholdRuleUpdate

router = APIRouter(prefix="/thresholds", tags=["阈值配置"])


_VALID_CARGO_TYPES = {c.value for c in CargoType}


def _validate_cargo_type(cargo_type: str):
    if cargo_type not in _VALID_CARGO_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"货品类型 '{cargo_type}' 无效，允许值: {sorted(_VALID_CARGO_TYPES)}",
        )


@router.post("", response_model=ThresholdRuleOut, status_code=201)
def create_threshold(body: ThresholdRuleCreate, db: Session = Depends(get_db)):
    existing = (
        db.query(ThresholdRule)
        .filter(ThresholdRule.cargo_type == body.cargo_type)
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="该货品类型的阈值规则已存在，请使用 PUT 更新")
    rule = ThresholdRule(**body.model_dump())
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@router.put("/{cargo_type}", response_model=ThresholdRuleOut)
def update_threshold(
    cargo_type: str, body: ThresholdRuleUpdate, db: Session = Depends(get_db)
):
    _validate_cargo_type(cargo_type)

    rule = db.query(ThresholdRule).filter(ThresholdRule.cargo_type == cargo_type).first()
    if not rule:
        raise HTTPException(
            status_code=404,
            detail=f"货品类型 '{cargo_type}' 的阈值规则不存在，请先使用 POST 创建",
        )

    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(rule, field, value)
    db.commit()
    db.refresh(rule)
    return rule


@router.get("", response_model=list[ThresholdRuleOut])
def list_thresholds(db: Session = Depends(get_db)):
    return db.query(ThresholdRule).all()


@router.get("/{cargo_type}", response_model=ThresholdRuleOut)
def get_threshold(cargo_type: str, db: Session = Depends(get_db)):
    _validate_cargo_type(cargo_type)
    rule = db.query(ThresholdRule).filter(ThresholdRule.cargo_type == cargo_type).first()
    if not rule:
        raise HTTPException(status_code=404, detail=f"货品类型 '{cargo_type}' 的阈值规则不存在")
    return rule


@router.delete("/{cargo_type}", status_code=204)
def delete_threshold(cargo_type: str, db: Session = Depends(get_db)):
    _validate_cargo_type(cargo_type)
    rule = db.query(ThresholdRule).filter(ThresholdRule.cargo_type == cargo_type).first()
    if not rule:
        raise HTTPException(status_code=404, detail=f"货品类型 '{cargo_type}' 的阈值规则不存在")
    db.delete(rule)
    db.commit()
