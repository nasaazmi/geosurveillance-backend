import csv
import io

from app.services.csv_import import KOLOM_WAJIB, MAKS_BARIS, MAKS_KASUS_PER_TITIK, MAKS_KESALAHAN_DITAMPILKAN
from app.services.geojson_import import MAKS_BYTE, GeojsonTidakValid, baca_geojson
from app.services.shp_import import baca_shapefile_zip
from datetime import date

CRS = "EPSG:4326 (WGS84)"


def _baca_csv(isi: bytes) -> list[dict]:
    try:
        teks = isi.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise GeojsonTidakValid("File CSV harus berencoding UTF-8.")
    if not teks.strip():
        raise GeojsonTidakValid("File CSV kosong.")

    awal = teks.splitlines()[0]
    pemisah = ";" if awal.count(";") > awal.count(",") else ","
    pembaca = csv.DictReader(io.StringIO(teks), delimiter=pemisah)
    kolom = [(k or "").strip().lower() for k in (pembaca.fieldnames or [])]
    kurang = [k for k in KOLOM_WAJIB if k not in kolom]
    if kurang:
        raise GeojsonTidakValid(f"Kolom wajib belum ada: {', '.join(kurang)}.")

    baris, salah = [], []
    for no, mentah in enumerate(pembaca, start=2):  # baris 1 adalah header
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in mentah.items()}
        try:
            if not r["wilayah"]:
                raise ValueError("'wilayah' wajib diisi.")
            lat, lon = float(r["latitude"]), float(r["longitude"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("koordinat di luar rentang.")
            kasus = float(r["jumlah_kasus"])
            if not kasus.is_integer() or not (0 <= kasus <= MAKS_KASUS_PER_TITIK):
                raise ValueError(f"'jumlah_kasus' harus bilangan bulat 0 sampai {MAKS_KASUS_PER_TITIK}.")
            tanggal = date.fromisoformat(r["tanggal"][:10]) if r.get("tanggal") else None
            baris.append({"wilayah": r["wilayah"], "latitude": lat, "longitude": lon,
                          "jumlah_kasus": int(kasus), "tanggal": tanggal})
        except (ValueError, KeyError) as e:
            salah.append(f"Baris {no}: {e}")
            if len(salah) >= MAKS_KESALAHAN_DITAMPILKAN:
                break
        if len(baris) > MAKS_BARIS:
            raise GeojsonTidakValid(f"Terlalu banyak baris (maksimal {MAKS_BARIS}).")
    if salah:
        raise GeojsonTidakValid("Ada baris yang tidak valid. Tidak ada data yang disimpan.", salah)
    if not baris:
        raise GeojsonTidakValid("File CSV tidak berisi data.")
    return baris


def baca_data_spasial(nama_file: str, isi: bytes) -> tuple[str, list[dict]]:
    """Pilih parser dari ekstensi. Mengembalikan (format, baris)."""
    nama = nama_file.lower()
    if nama.endswith(".csv"):
        return "csv", _baca_csv(isi)
    if nama.endswith((".geojson", ".json")):
        return "geojson", baca_geojson(isi)
    if nama.endswith((".shp", ".zip")):
        return "shp", baca_shapefile_zip(isi)
    raise GeojsonTidakValid("Format file harus .csv atau .geojson.")