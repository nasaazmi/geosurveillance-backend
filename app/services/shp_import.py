import io
import zipfile
from datetime import date, datetime

import shapefile  # pyshp

from app.services.csv_import import MAKS_BARIS, MAKS_KASUS_PER_TITIK, MAKS_KESALAHAN_DITAMPILKAN
from app.services.geojson_import import GeojsonTidakValid

MAKS_BYTE_TERURAI = 200 * 1024 * 1024  # batas total isi ZIP setelah dibuka (anti ZIP bomb)
TIPE_TITIK = {1, 11, 21}      # Point, PointZ, PointM
TIPE_POLIGON = {5, 15, 25}    # Polygon, PolygonZ, PolygonM
KODE_WGS84 = ("wgs_1984", "wgs 84", "wgs84", "gcs_wgs_1984", "4326")

# Nama kolom DBF dipotong jadi maksimal 10 karakter, jadi 'jumlah_kasus' sering menjadi 'jumlah_kas'.
ALIAS = {
    "wilayah": ("wilayah", "nama", "name"),
    "jumlah_kasus": ("jumlah_kasus", "jumlah_kas", "jumlah_ka", "kasus"),
    "tanggal": ("tanggal", "tgl", "date"),
}


def _ambil(rec: dict, kunci: str):
    pakai = {str(k).strip().lower(): v for k, v in rec.items()}
    for nama in ALIAS[kunci]:
        if nama in pakai:
            return pakai[nama]
    return None


def _titik(shp) -> tuple[float, float]:
    """(longitude, latitude). Poligon diwakili rata-rata titik sudut cincin luar (perkiraan)."""
    if shp.shapeType in TIPE_TITIK:
        x, y = shp.points[0][0], shp.points[0][1]
        return x, y
    awal = shp.parts[0]
    akhir = shp.parts[1] if len(shp.parts) > 1 else len(shp.points)
    cincin = shp.points[awal:akhir]
    if len(cincin) > 1 and tuple(cincin[0]) == tuple(cincin[-1]):
        cincin = cincin[:-1]
    return (sum(p[0] for p in cincin) / len(cincin), sum(p[1] for p in cincin) / len(cincin))


def _cek_crs(prj: str | None):
    """Tolak CRS selain WGS84. Tanpa file .prj dianggap WGS84, dan rentang koordinat tetap dicek per baris."""
    if prj is None:
        return
    teks = prj.lower()
    # PROJCS = sistem proyeksi (koordinat dalam meter, mis. UTM). Hanya GEOGCS WGS84 yang diterima.
    if "projcs" in teks or not any(k in teks for k in KODE_WGS84):
        raise GeojsonTidakValid(
            "Sistem koordinat shapefile bukan WGS84 (EPSG:4326). "
            "Ubah dulu di QGIS: klik kanan layer > Export > Save Features As > CRS EPSG:4326."
        )


def baca_shapefile_zip(isi: bytes) -> list[dict]:
    try:
        arsip = zipfile.ZipFile(io.BytesIO(isi))
    except zipfile.BadZipFile:
        raise GeojsonTidakValid("File ZIP rusak atau bukan ZIP.")

    anggota = [i for i in arsip.infolist() if not i.is_dir() and "__macosx" not in i.filename.lower()]
    if sum(i.file_size for i in anggota) > MAKS_BYTE_TERURAI:
        raise GeojsonTidakValid("Isi ZIP terlalu besar setelah dibuka.")
    per_ekstensi: dict[str, list] = {}
    for i in anggota:
        per_ekstensi.setdefault(i.filename.lower().rsplit(".", 1)[-1], []).append(i)

    if len(per_ekstensi.get("shp", [])) != 1:
        raise GeojsonTidakValid("ZIP harus berisi tepat satu file .shp.")
    if not per_ekstensi.get("dbf"):
        raise GeojsonTidakValid("ZIP belum berisi file .dbf (tabel atribut). Sertakan .shp, .shx, .dbf, dan .prj.")

    def isi_file(ekt):
        return arsip.read(per_ekstensi[ekt][0]) if per_ekstensi.get(ekt) else None

    prj = isi_file("prj")
    _cek_crs(prj.decode("utf-8", errors="ignore") if prj else None)

    shx = isi_file("shx")
    try:
        r = shapefile.Reader(
            shp=io.BytesIO(isi_file("shp")),
            dbf=io.BytesIO(isi_file("dbf")),
            shx=io.BytesIO(shx) if shx else None,
            encoding="utf-8", encodingErrors="replace",
        )
    except Exception:
        raise GeojsonTidakValid("Shapefile tidak bisa dibaca. Pastikan file .shp dan .dbf berasal dari layer yang sama.")

    if r.shapeType not in TIPE_TITIK | TIPE_POLIGON:
        raise GeojsonTidakValid("Geometri shapefile harus Point atau Polygon.")
    if len(r) == 0:
        raise GeojsonTidakValid("Shapefile tidak berisi fitur.")
    if len(r) > MAKS_BARIS:
        raise GeojsonTidakValid(f"Terlalu banyak fitur (maksimal {MAKS_BARIS}).")

    baris, salah = [], []
    for no, sr in enumerate(r.iterShapeRecords(), start=1):
        try:
            if sr.shape.shapeType == 0 or not sr.shape.points:
                raise ValueError("geometri kosong.")
            lon, lat = _titik(sr.shape)
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("koordinat di luar rentang.")
            rec = sr.record.as_dict()
            wilayah = str(_ambil(rec, "wilayah") or "").strip()
            if not wilayah:
                raise ValueError("kolom 'wilayah' wajib diisi.")
            mentah = _ambil(rec, "jumlah_kasus")
            try:
                kasus = float(mentah)
            except (TypeError, ValueError):
                raise ValueError("kolom 'jumlah_kasus' harus angka.")
            if not kasus.is_integer() or not (0 <= kasus <= MAKS_KASUS_PER_TITIK):
                raise ValueError(f"'jumlah_kasus' harus bilangan bulat 0 sampai {MAKS_KASUS_PER_TITIK}.")
            tgl = _ambil(rec, "tanggal")
            if isinstance(tgl, datetime):
                tgl = tgl.date()
            elif tgl not in (None, "") and not isinstance(tgl, date):
                try:
                    tgl = date.fromisoformat(str(tgl)[:10])
                except ValueError:
                    raise ValueError("'tanggal' harus berformat YYYY-MM-DD.")
            elif tgl == "":
                tgl = None
            baris.append({"wilayah": wilayah, "latitude": float(lat), "longitude": float(lon),
                          "jumlah_kasus": int(kasus), "tanggal": tgl})
        except ValueError as e:
            salah.append(f"Fitur ke-{no}: {e}")
            if len(salah) >= MAKS_KESALAHAN_DITAMPILKAN:
                break
    if salah:
        raise GeojsonTidakValid("Ada fitur yang tidak valid. Tidak ada data yang disimpan.", salah)
    return baris