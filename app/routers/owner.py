from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_owned_project
from app.database import get_db
from app.models.case import Case
from app.models.project import Project, StatusProject
from app.models.user import User
from app.schemas.project import (
    DashboardResponse,
    AmbangResponse,
    ProjectCreate,
    ProjectLokasi,
    ProjectResponse,
    ResumeResponse,
)

from app.services.pemodelan import terapkan_ambang
from app.services.ringkasan import AMBANG_KUNING, AMBANG_MERAH, cek_kesiapan, hitung_ringkasan_data
router = APIRouter()


@router.post("/project", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    data: ProjectCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Profil Proyek: buat project baru dengan status draft."""
    project = Project(
        owner_id=current_user.id,
        nama=data.nama,
        deskripsi=data.deskripsi,
        status=StatusProject.draft.value,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project

def _samakan_jenis(db: Session, kategori, jenis: str | None) -> str | None:
    """Kalau jenis yang sama (beda huruf besar/kecil) sudah pernah dipakai, pakai penulisan yang pertama."""
    if not jenis:
        return None
    ada = (
        db.query(Project.jenis)
        .filter(Project.kategori == kategori, func.lower(Project.jenis) == jenis.lower())
        .order_by(Project.id)
        .first()
    )
    return ada[0] if ada else jenis


@router.put("/project/{project_id}/lokasi", response_model=ProjectResponse)
def set_lokasi(
    data: ProjectLokasi,
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    """Design Lokasi: simpan kategori, wilayah, titik pusat, dan radius."""
    project.kategori = data.kategori
    project.provinsi = data.provinsi
    project.kabupaten = data.kabupaten
    project.jenis = _samakan_jenis(db, data.kategori, data.jenis)
    project.latitude = data.latitude
    project.longitude = data.longitude
    project.radius_km = data.radius_km
    db.commit()
    db.refresh(project)
    return project


@router.get("/project/{project_id}", response_model=ProjectResponse)
def get_project(project: Project = Depends(get_owned_project)):
    """Ambil isi project milik sendiri (untuk melanjutkan draft atau halaman Resume)."""
    return project


@router.delete("/project/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):

    if project.status != StatusProject.draft.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Hanya project draft yang bisa dibatalkan",
        )
    db.query(Case).filter(Case.project_id == project.id).delete()
    db.delete(project)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/dashboard", response_model=DashboardResponse)
def get_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    
    projects = (
        db.query(Project)
        .filter(Project.owner_id == current_user.id)
        .order_by(Project.created_at.desc())
        .all()
    )
    return {
        "username": current_user.username,
        "total_project": len(projects),
        "projects": projects,
    }

@router.get("/project/{project_id}/resume", response_model=ResumeResponse)
def get_resume(
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    """Langkah 4 (Resume): rangkuman profil, lokasi, dan data sebelum diterbitkan."""
    ringkasan = hitung_ringkasan_data(db, project.id)
    belum_lengkap = cek_kesiapan(project, ringkasan["jumlah_titik"])
    return {
        "id": project.id,
        "nama": project.nama,
        "deskripsi": project.deskripsi,
        "status": project.status,
        "lokasi": {
            "kategori": project.kategori,
            "provinsi": project.provinsi,
            "kabupaten": project.kabupaten,
            "latitude": project.latitude,
            "longitude": project.longitude,
            "radius_km": project.radius_km,
            "lengkap": not any("Lokasi" in a for a in belum_lengkap),
        },
        "file": {
            "nama_file": project.nama_file,
            "diperbarui_pada": project.data_diperbarui_pada,
            **ringkasan,
            "ambang_kuning": AMBANG_KUNING,
            "ambang_merah": AMBANG_MERAH,
        },
        "siap_terbit": not belum_lengkap,
        "belum_lengkap": belum_lengkap,
    }


@router.post("/project/{project_id}/publish", response_model=ProjectResponse)
def publish_project(
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    """Terbitkan project: draft -> terbit. Tanpa approval, langsung tampil ke publik."""
    if project.status == StatusProject.terbit.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Project sudah terbit.",
        )

    ringkasan = hitung_ringkasan_data(db, project.id)
    belum_lengkap = cek_kesiapan(project, ringkasan["jumlah_titik"])
    if belum_lengkap:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "pesan": "Project belum siap diterbitkan.",
                "belum_lengkap": belum_lengkap,
            },
        )

    project.status = StatusProject.terbit.value
    db.commit()
    db.refresh(project)
    return project

@router.put("/project/{project_id}/ambang", response_model=AmbangResponse)
def set_ambang(
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    """Ambang sekarang tetap (hijau < 50, kuning 50-499, merah >= 500).

    Endpoint ini tinggal menghitung ulang status semua titik dari jumlah kasusnya.
    Body request diabaikan, jadi frontend lama yang masih mengirim ambang_merah tidak error.
    """
    return terapkan_ambang(db, project)