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


def _ambil(db: Session, project: Project) -> RecommendationPreference | None:
    return db.query(RecommendationPreference).filter(RecommendationPreference.project_id == project.id).first()


def _pratinjau(db: Session, project: Project, pref: RecommendationPreference | None) -> dict:
    """Tampilan popup dengan teks yang berlaku sekarang, memakai titik project sebagai contoh."""
    kategori = project.kategori.value if project.kategori else "penyakit"
    bawaan = template_bawaan(kategori)
    puncak = db.query(Case).filter(Case.project_id == project.id).order_by(Case.jumlah_kasus.desc(), Case.id).first()
    terendah = db.query(Case).filter(Case.project_id == project.id).order_by(Case.jumlah_kasus.asc(), Case.id).first()
    contoh = {
        "tinggi": (puncak.wilayah, puncak.jumlah_kasus) if puncak else ("Contoh Wilayah", 25),
        "rendah": (terendah.wilayah, terendah.jumlah_kasus) if terendah else ("Contoh Wilayah", 3),
    }

    hasil = {"otomatis": pref.otomatis if pref else True}
    for tingkat in ("tinggi", "rendah"):
        teks_p = (pref.peringatan_tinggi if tingkat == "tinggi" else pref.peringatan_rendah) if pref else None
        teks_t = (pref.tindakan_tinggi if tingkat == "tinggi" else pref.tindakan_rendah) if pref else None
        wilayah, kasus = contoh[tingkat]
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
        "tinggi": {"peringatan": pref.peringatan_tinggi, "tindakan": pref.tindakan_tinggi} if pref else {},
        "rendah": {"peringatan": pref.peringatan_rendah, "tindakan": pref.tindakan_rendah} if pref else {},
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
    tinggi = data.tinggi or PreferensiTingkat()
    rendah = data.rendah or PreferensiTingkat()
    pref.otomatis = data.otomatis
    pref.peringatan_tinggi, pref.tindakan_tinggi = tinggi.peringatan, tinggi.tindakan
    pref.peringatan_rendah, pref.tindakan_rendah = rendah.peringatan, rendah.tindakan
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