"""Users router: /me and admin list."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.deps import get_current_user, get_db, pagination

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=schemas.UserOut)
def me(user: models.User = Depends(get_current_user)):
    return user


@router.get("", response_model=list[schemas.UserOut])
def list_users(user: models.User = Depends(get_current_user), db: Session = Depends(get_db),
               page: dict = Depends(pagination)):
    if not user.is_superuser:
        raise HTTPException(status_code=403, detail="Admin only")
    return db.query(models.User).offset(page["skip"]).limit(page["limit"]).all()
