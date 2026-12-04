from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.project import KategoriProject
from app.services.insight_wilayah import susun_insight_wilayah

router = APIRouter()


@router.get("/insight-wilayah")
def get_insight_wilayah(
    kabupaten: str | None = Query(default=None, description="Kosong = kabupaten dengan laporan terbanyak"),
    jenis: str | None = Query(default=None, description="Indikator, contoh: DBD. Kosong = semua jenis"),
    kategori: KategoriProject | None = Query(default=None),
    hari: int = Query(default=28, ge=7, le=90, description="Panjang periode dalam hari"),
    sampai: date | None = Query(default=None, description="Tanggal akhir periode. Kosong = tanggal data terbaru"),
    db: Session = Depends(get_db),
):
    """Insight Wilayah di dashboard: total laporan, tren per pekan, dan wilayah dengan laporan terbanyak."""
    return susun_insight_wilayah(db, kabupaten, jenis, kategori, hari, sampai)