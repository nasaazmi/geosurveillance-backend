from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.services.insight import susun_insight

router = APIRouter()


@router.get("/insight")
def get_insight(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Dashboard Insight: ringkasan angka, wilayah teratas, aktivitas terakhir, dan kalimat insight project milik sendiri."""
    return susun_insight(db, user.id)