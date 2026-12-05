import json
from datetime import date

from app.services.csv_import import MAKS_BARIS, MAKS_KASUS_PER_TITIK, MAKS_KESALAHAN_DITAMPILKAN

MAKS_BYTE = 50 * 1024 * 1024  # 50 MB

class GeojsonTidakValid(Exception):
    def __init__(self, pesan: str, kesalahan: list[str] | None = None):
        super().__init__(pesan)
        self.pesan = pesan
        self.kesalahan = kesalahan or []


def _titik_tengah(geom: dict):
    """(longitude, latitude) dari Point. Untuk Polygon/MultiPolygon, rata-rata titik sudut cincin luar (perkiraan)."""
    tipe, koord = geom.get("type"), geom.get("coordinates")
    if tipe == "Point":
        return koord[0], koord[1]
    if tipe == "Polygon":
        cincin = koord[0]
    elif tipe == "MultiPolygon":
        cincin = koord[0][0]
    else:
        return None
    if len(cincin) > 1 and cincin[0] == cincin[-1]:
        cincin = cincin[:-1]  # titik penutup sama dengan titik awal
    return (
        sum(float(p[0]) for p in cincin) / len(cincin),
        sum(float(p[1]) for p in cincin) / len(cincin),
    )


def _satu_fitur(f) -> dict:
    if not isinstance(f, dict) or f.get("type") != "Feature":
        raise ValueError("bukan objek Feature.")
    sifat = f.get("properties") or {}
    geom = f.get("geometry")
    if not isinstance(geom, dict) or not isinstance(sifat, dict):
        raise ValueError("geometry atau properties tidak valid.")

    try:
        titik = _titik_tengah(geom)
    except (TypeError, IndexError, KeyError, ValueError, ZeroDivisionError):
        titik = None
    if titik is None:
        raise ValueError("geometry harus Point, Polygon, atau MultiPolygon dengan koordinat valid.")
    lon, lat = titik
    try:
        lon, lat = float(lon), float(lat)
    except (TypeError, ValueError):
        raise ValueError("koordinat harus angka.")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("koordinat di luar rentang (urutan GeoJSON adalah [longitude, latitude]).")

    wilayah = str(sifat.get("wilayah") or sifat.get("nama") or "").strip()
    if not wilayah:
        raise ValueError("properti 'wilayah' wajib diisi.")

    mentah = sifat.get("jumlah_kasus", sifat.get("kasus"))
    try:
        angka = float(mentah)
    except (TypeError, ValueError):
        raise ValueError("'jumlah_kasus' harus angka.")
    if isinstance(mentah, bool) or not angka.is_integer() or not (0 <= angka <= MAKS_KASUS_PER_TITIK):
        raise ValueError(f"'jumlah_kasus' harus bilangan bulat 0 sampai {MAKS_KASUS_PER_TITIK}.")

    tanggal = None
    mentah_tgl = sifat.get("tanggal")
    if mentah_tgl not in (None, ""):
        try:
            tanggal = date.fromisoformat(str(mentah_tgl)[:10])
        except ValueError:
            raise ValueError("'tanggal' harus berformat YYYY-MM-DD.")

    return {
        "wilayah": wilayah,
        "latitude": lat,
        "longitude": lon,
        "jumlah_kasus": int(angka),
        "tanggal": tanggal,
    }


def baca_geojson(isi: bytes) -> list[dict]:
    """Ubah isi file GeoJSON menjadi daftar baris yang siap disimpan ke tabel cases."""
    if len(isi) > MAKS_BYTE:
        raise GeojsonTidakValid(f"File terlalu besar (maksimal {MAKS_BYTE // (1024 * 1024)} MB).")
    try:
        data = json.loads(isi.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GeojsonTidakValid("File bukan JSON yang valid (gunakan encoding UTF-8).")

    if isinstance(data, dict) and data.get("type") == "FeatureCollection":
        fitur = data.get("features")
    elif isinstance(data, dict) and data.get("type") == "Feature":
        fitur = [data]
    else:
        raise GeojsonTidakValid("Isi file harus berupa GeoJSON FeatureCollection.")
    if not isinstance(fitur, list) or not fitur:
        raise GeojsonTidakValid("GeoJSON tidak berisi fitur.")
    if len(fitur) > MAKS_BARIS:
        raise GeojsonTidakValid(f"Terlalu banyak fitur (maksimal {MAKS_BARIS}).")

    baris, salah = [], []
    for i, f in enumerate(fitur, start=1):
        try:
            baris.append(_satu_fitur(f))
        except ValueError as e:
            salah.append(f"Fitur ke-{i}: {e}")
            if len(salah) >= MAKS_KESALAHAN_DITAMPILKAN:
                break
    if salah:
        raise GeojsonTidakValid("Ada fitur yang tidak valid. Tidak ada data yang disimpan.", salah)
    return baris