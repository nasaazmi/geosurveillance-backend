from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_owned_project
from app.database import get_db
from app.models.case import Case
from app.models.project import Project
from app.models.recommendation_preference import RecommendationPreference
from app.schemas.preferensi import PreferensiInput, PreferensiResponse, PreferensiTingkat
from app.services.pemodelan import buat_ulang_rekomendasi, isi_token
from app.services.peta import template_bawaan

router = APIRouter()

TOKEN = ["{wilayah}", "{kasus}"]
TINGKAT = ("tinggi", "sedang", "rendah")
LEVEL = {"tinggi": "merah", "sedang": "kuning", "rendah": "hijau"}
CONTOH_BAWAAN = {
    "tinggi": ("Contoh Wilayah", 600),
    "sedang": ("Contoh Wilayah", 120),
    "rendah": ("Contoh Wilayah", 3),
}


def _ambil(db: Session, project: Project) -> RecommendationPreference | None:
    return db.query(RecommendationPreference).filter(RecommendationPreference.project_id == project.id).first()


def _contoh(db: Session, project: Project, tingkat: str) -> tuple[str, int]:
    """Titik contoh untuk pratinjau: titik dengan kasus terbanyak di tingkat itu, atau contoh bawaan."""
    titik = (
        db.query(Case)
        .filter(Case.project_id == project.id, Case.level_status == LEVEL[tingkat])
        .order_by(Case.jumlah_kasus.desc(), Case.id)
        .first()
    )
    return (titik.wilayah, titik.jumlah_kasus) if titik else CONTOH_BAWAAN[tingkat]


def _teks(pref: RecommendationPreference | None, tingkat: str) -> dict:
    if pref is None:
        return {}
    return {
        "peringatan": getattr(pref, f"peringatan_{tingkat}"),
        "tindakan": getattr(pref, f"tindakan_{tingkat}"),
    }


def _pratinjau(db: Session, project: Project, pref: RecommendationPreference | None) -> dict:
    """Tampilan popup dengan teks yang berlaku sekarang, memakai titik project sebagai contoh."""
    kategori = project.kategori.value if project.kategori else "penyakit"
    bawaan = template_bawaan(kategori)

    hasil = {"otomatis": pref.otomatis if pref else True}
    for tingkat in TINGKAT:
        teks = _teks(pref, tingkat)
        teks_p, teks_t = teks.get("peringatan"), teks.get("tindakan")
        wilayah, kasus = _contoh(db, project, tingkat)
        hasil[tingkat] = {
            "contoh_wilayah": wilayah,
            "contoh_kasus": kasus,
            "peringatan": isi_token(teks_p or bawaan[tingkat]["peringatan"], wilayah, kasus),
            "tindakan": [isi_token(t, wilayah, kasus) for t in (teks_t or bawaan[tingkat]["tindakan"])],
        }
    return hasil


def _respons(db: Session, project: Project, pref: RecommendationPreference | None, diterapkan=None, dilewati=None) -> dict:
    kategori = project.kategori.value if project.kategori else "penyakit"
    return {
        "otomatis": pref.otomatis if pref else True,
        "tinggi": _teks(pref, "tinggi"),
        "sedang": _teks(pref, "sedang"),
        "rendah": _teks(pref, "rendah"),
        "bawaan": template_bawaan(kategori),
        "token": TOKEN,
        "pratinjau": _pratinjau(db, project, pref),
        "diterapkan_ke_titik": diterapkan,
        "dilewati_manual": dilewati,
    }


def _terapkan(db: Session, project: Project):
    """Buat ulang rekomendasi otomatis project ini (status dan penyebaran tidak diubah)."""
    kasus = db.query(Case).filter(Case.project_id == project.id).order_by(Case.id).all()
    if not kasus:
        return None, None
    return buat_ulang_rekomendasi(db, project, kasus)


@router.get("/{project_id}/preferensi-rekomendasi", response_model=PreferensiResponse)
def get_preferensi(project: Project = Depends(get_owned_project), db: Session = Depends(get_db)):
    """Lihat preferensi rekomendasi project, teks bawaan, dan pratinjau popup."""
    return _respons(db, project, _ambil(db, project))


@router.put("/{project_id}/preferensi-rekomendasi", response_model=PreferensiResponse)
def set_preferensi(
    data: PreferensiInput,
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    """Atur preferensi rekomendasi: nyalakan atau matikan rekomendasi otomatis, dan tulis teks sendiri per tingkat.

    Yang dikosongkan memakai teks bawaan. Perubahan langsung diterapkan ke rekomendasi otomatis semua titik.
    Rekomendasi manual per titik tidak disentuh.
    """
    pref = _ambil(db, project) or RecommendationPreference(project_id=project.id)
    pref.otomatis = data.otomatis
    for tingkat in TINGKAT:
        isi = getattr(data, tingkat) or PreferensiTingkat()
        setattr(pref, f"peringatan_{tingkat}", isi.peringatan)
        setattr(pref, f"tindakan_{tingkat}", isi.tindakan)
    db.add(pref)
    db.flush()
    diterapkan, dilewati = _terapkan(db, project)
    db.commit()
    db.refresh(pref)
    return _respons(db, project, pref, diterapkan, dilewati)


@router.delete("/{project_id}/preferensi-rekomendasi", response_model=PreferensiResponse)
def reset_preferensi(project: Project = Depends(get_owned_project), db: Session = Depends(get_db)):
    """Kembalikan semua preferensi ke teks bawaan dan rekomendasi otomatis menyala."""
    pref = _ambil(db, project)
    if pref is not None:
        db.delete(pref)
        db.flush()
    diterapkan, dilewati = _terapkan(db, project)
    db.commit()
    return _respons(db, project, None, diterapkan, dilewati)