from datetime import date

from pydantic import BaseModel, ConfigDict

class CaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    wilayah: str
    provinsi: str
    latitude: float
    longitude: float
    jumlah_kasus: int
    level_status: str
    rekomendasi: str | None


class UploadResponse(BaseModel):
    project_id: int
    nama_file: str
    jumlah_titik: int
    total_kasus: int
    jumlah_merah: int
    jumlah_kuning: int
    jumlah_hijau: int
    ambang_kuning: int
    ambang_merah: int

class PratinjauTitik(BaseModel):
    wilayah: str
    latitude: float
    longitude: float
    jumlah_kasus: int
    tingkat: str  # rendah | sedang | tinggi
    tanggal: date | None = None


class UploadDataResponse(UploadResponse):
    format: str                       # csv | geojson
    ukuran_byte: int
    crs: str = "EPSG:4326 (WGS84)"
    validated: bool = True
    pratinjau: list[PratinjauTitik]   # 3 baris pertama, untuk kartu "Pratinjau Data Spasial"