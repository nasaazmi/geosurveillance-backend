from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.deps import get_owned_project
from app.database import get_db
from app.models.case import Case
from app.models.project import Project, StatusProject
from app.schemas.case import CaseResponse, UploadResponse
from app.services.csv_import import (
    AMBANG_KUNING,
    AMBANG_MERAH,
    CsvTidakValid,
    baca_csv_kasus,
    tentukan_status,
)
from app.services.geojson_import import MAKS_BYTE, GeojsonTidakValid, baca_geojson
from app.schemas.case import PratinjauTitik, UploadDataResponse
from app.services.data_import import CRS, baca_data_spasial
from app.services.geojson_import import MAKS_BYTE, GeojsonTidakValid
from app.services.peta import tingkat_titik

router = APIRouter()

MAKS_UKURAN_BYTE = 5 * 1024 * 1024  # 5 MB

@router.post("/project/{project_id}/upload", response_model=UploadDataResponse)
def upload_data(
    file: UploadFile = File(...),
    project: Project = Depends(get_owned_project),
    db: Session = Depends(get_db),
):
    """Design Data (langkah 3): upload data titik dalam format CSV, GeoJSON, atau Shapefile.

    Shapefile diunggah sebagai .zip dan harus berkoordinat WGS84 (EPSG:4326).
    Menggantikan seluruh data titik project ini. "Ganti Berkas" di desain cukup
    memanggil endpoint ini lagi dengan file baru.
    """
    nama_file = file.filename or "data"
    if not project.provinsi:
        raise HTTPException(409, "Isi Design Lokasi (langkah 2) dulu, karena provinsi titik diambil dari sana.")

    isi = file.file.read(MAKS_BYTE + 1)
    if len(isi) > MAKS_BYTE:
        raise HTTPException(413, f"File terlalu besar (maksimal {MAKS_BYTE // (1024 * 1024)} MB).")
    try:
        format_file, baris_data = baca_data_spasial(nama_file, isi)
    except GeojsonTidakValid as e:
        raise HTTPException(422, detail={"pesan": e.pesan, "kesalahan": e.kesalahan})
    
    db.refresh(project, with_for_update=True)  # kunci baris project sampai commit, supaya dua upload tidak tumpang tindih
    db.query(Case).filter(Case.project_id == project.id).delete()
    db.add_all(
        [
            Case(
                project_id=project.id,
                wilayah=b["wilayah"],
                provinsi=project.provinsi,
                latitude=b["latitude"],
                longitude=b["longitude"],
                jumlah_kasus=b["jumlah_kasus"],
                tanggal=b["tanggal"],
                level_status=tentukan_status(b["jumlah_kasus"]),
            )
            for b in baris_data
        ]
    )
    project.nama_file = nama_file
    project.data_diperbarui_pada = datetime.now(timezone.utc)
    db.commit()

    status_list = [tentukan_status(b["jumlah_kasus"]) for b in baris_data]
    return UploadDataResponse(
        project_id=project.id,
        nama_file=nama_file,
        jumlah_titik=len(baris_data),
        total_kasus=sum(b["jumlah_kasus"] for b in baris_data),
        jumlah_merah=status_list.count("merah"),
        jumlah_kuning=status_list.count("kuning"),
        jumlah_hijau=status_list.count("hijau"),
        ambang_kuning=AMBANG_KUNING,
        ambang_merah=AMBANG_MERAH,
        format=format_file,
        ukuran_byte=len(isi),
        crs=CRS,
        validated=True,
        pratinjau=[
            PratinjauTitik(**b, tingkat=tingkat_titik(s))
            for b, s in zip(baris_data[:3], status_list[:3])
        ],
    )

@router.get("/{project_id}/data", response_model=List[CaseResponse])
def get_project_data(project_id: int, db: Session = Depends(get_db)):
    """Data titik untuk peta publik. Hanya untuk project yang sudah terbit."""
    project = (
        db.query(Project)
        .filter(Project.id == project_id, Project.status == StatusProject.terbit.value)
        .first()
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project tidak ditemukan atau belum terbit.",
        )
    return db.query(Case).filter(Case.project_id == project_id).order_by(Case.id).all()

