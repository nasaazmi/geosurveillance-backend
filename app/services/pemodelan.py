import bisect

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.case import Case
from app.models.project import Project
from app.models.recommendation import Recommendation
from app.models.recommendation_preference import RecommendationPreference
from app.services.csv_import import AMBANG_KUNING, AMBANG_MERAH, tentukan_status
from app.services.peta import jarak_km, teks_template, tingkat_titik

JARAK_BAWAAN_KM = 5.0   # sama dengan "Radius Waspada 5 KM" di desain
KM_PER_DERAJAT = 111.0  # 1 derajat lintang kira-kira 111 km

# Efek penyebaran: titik dekat titik merah naik satu tingkat
NAIK_SATU_TINGKAT = {"hijau": "kuning", "kuning": "merah"}


def hitung_status_dasar(kasus: list[Case]) -> int:
    """Hitung status warna tiap titik dari jumlah kasusnya (hijau < 50, kuning 50-499, merah >= 500).

    Hasil penyebaran lama ikut dibersihkan. Mengembalikan jumlah titik hasil penyebaran yang dibersihkan.
    """
    dibersihkan = 0
    for k in kasus:
        if k.is_propagated:
            dibersihkan += 1
        k.level_status = tentukan_status(k.jumlah_kasus)
        k.is_propagated = False
        k.source_case_id = None
    return dibersihkan


def hitung_ulang_status(db: Session, project: Project) -> dict:
    """Hitung ulang status semua titik dan buang rekomendasi otomatis yang sudah usang.

    Hasil penyebaran ikut dibersihkan, jadi jalankan proses lagi kalau mau menyebarkannya ulang.
    Rekomendasi manual tidak disentuh.
    """
    kasus = db.query(Case).filter(Case.project_id == project.id).all()
    dibersihkan = hitung_status_dasar(kasus)

    id_kasus = select(Case.id).where(Case.project_id == project.id)
    db.query(Recommendation).filter(
        Recommendation.case_id.in_(id_kasus), Recommendation.sumber == "otomatis"
    ).delete(synchronize_session=False)
    db.commit()

    merah = sum(1 for k in kasus if k.level_status == "merah")
    kuning = sum(1 for k in kasus if k.level_status == "kuning")
    return {
        "ambang_kuning": AMBANG_KUNING,
        "ambang_merah": AMBANG_MERAH,
        "jumlah_titik": len(kasus),
        "jumlah_merah": merah,
        "jumlah_kuning": kuning,
        "jumlah_hijau": len(kasus) - merah - kuning,
        "penyebaran_direset": dibersihkan,
    }


def terapkan_ambang(db: Session, project: Project, ambang: int | None = None) -> dict:
    """Nama lama, dipertahankan sementara supaya routers/owner.py tidak error.
    Ambang sekarang tetap, jadi parameter ambang diabaikan."""
    return hitung_ulang_status(db, project)


def hitung_penyebaran(kasus: list[Case], batas_km: float) -> int:
    """Titik dalam batas_km dari titik merah asli naik satu tingkat (hijau jadi kuning, kuning jadi merah).

    Tidak berantai: hanya titik merah asli yang boleh menjadi sumber, dan tiap titik naik paling banyak
    satu tingkat. Aman dijalankan berulang, karena hasil lama dikembalikan dulu ke status dasar dari
    jumlah kasusnya. Mengembalikan jumlah titik hasil penyebaran.
    """
    for k in kasus:
        if k.is_propagated:
            k.level_status = tentukan_status(k.jumlah_kasus)
            k.is_propagated = False
            k.source_case_id = None

    sumber = sorted((k for k in kasus if k.level_status == "merah"), key=lambda k: k.latitude)
    lintang = [s.latitude for s in sumber]
    selisih = batas_km / KM_PER_DERAJAT

    jumlah = 0
    for k in kasus:
        if k.level_status == "merah":
            continue
        # hanya periksa sumber yang lintangnya berdekatan, supaya tidak membandingkan semua pasangan
        kiri = bisect.bisect_left(lintang, k.latitude - selisih)
        kanan = bisect.bisect_right(lintang, k.latitude + selisih)
        terdekat, jarak_min = None, None
        for s in sumber[kiri:kanan]:
            j = jarak_km(k.latitude, k.longitude, s.latitude, s.longitude)
            if j <= batas_km and (jarak_min is None or j < jarak_min):
                terdekat, jarak_min = s, j
        if terdekat is not None:
            k.level_status = NAIK_SATU_TINGKAT[k.level_status]
            k.is_propagated = True
            k.source_case_id = terdekat.id
            jumlah += 1
    return jumlah


def isi_token(teks: str, wilayah: str, kasus: int) -> str:
    """Ganti {wilayah} dan {kasus} di teks buatan owner. Tanda kurung lain dibiarkan apa adanya."""
    return teks.replace("{wilayah}", wilayah).replace("{kasus}", str(kasus))


def _teks_preferensi(pref: RecommendationPreference, tingkat: str):
    """Ambil (peringatan, tindakan) buatan owner untuk satu tingkat. None kalau kolomnya belum ada/kosong."""
    return getattr(pref, f"peringatan_{tingkat}", None), getattr(pref, f"tindakan_{tingkat}", None)


def buat_ulang_rekomendasi(db: Session, project: Project, kasus: list[Case]) -> tuple[int, int]:
    """Buat ulang rekomendasi otomatis tiap titik, mengikuti preferensi project.

    Titik yang rekomendasinya sudah diisi manual dilewati. Kalau owner mematikan rekomendasi otomatis,
    rekomendasi otomatis dibuang dan tidak dibuat lagi. Mengembalikan (jumlah titik yang dibuatkan, jumlah titik yang dilewati).
    """
    kategori = project.kategori.value if project.kategori else "penyakit"
    id_kasus = select(Case.id).where(Case.project_id == project.id)
    pref = db.query(RecommendationPreference).filter(RecommendationPreference.project_id == project.id).first()

    manual = {
        cid
        for (cid,) in db.query(Recommendation.case_id)
        .filter(Recommendation.case_id.in_(id_kasus), Recommendation.sumber == "manual")
        .distinct()
        .all()
    }
    db.query(Recommendation).filter(
        Recommendation.case_id.in_(id_kasus), Recommendation.sumber == "otomatis"
    ).delete(synchronize_session=False)

    if pref is not None and not pref.otomatis:
        return 0, len(manual)

    per_id = {k.id: k for k in kasus}
    baru, dilewati = [], 0
    for k in kasus:
        if k.id in manual:
            dilewati += 1
            continue
        tingkat = tingkat_titik(k.level_status)
        asal = jarak = None
        if k.is_propagated and k.source_case_id in per_id:
            s = per_id[k.source_case_id]
            asal, jarak = s.wilayah, jarak_km(k.latitude, k.longitude, s.latitude, s.longitude)
        peringatan, tindakan = teks_template(kategori, tingkat, k.wilayah, k.jumlah_kasus, asal, jarak)

        if pref is not None:  # teks buatan owner menggantikan teks bawaan, per tingkat
            teks_p, teks_t = _teks_preferensi(pref, tingkat)
            if teks_p:
                peringatan = isi_token(teks_p, k.wilayah, k.jumlah_kasus)
            if teks_t:
                tindakan = [isi_token(t, k.wilayah, k.jumlah_kasus) for t in teks_t]

        baru.append(Recommendation(case_id=k.id, tipe="peringatan", sumber="otomatis", recommendation_text=peringatan))
        baru.extend(
            Recommendation(case_id=k.id, tipe="tindakan", sumber="otomatis", recommendation_text=t) for t in tindakan
        )
    db.add_all(baru)
    return len(kasus) - dilewati, dilewati


def jalankan_pemodelan(db: Session, project: Project, batas_km: float) -> dict | None:
    """Jalankan seluruh proses untuk satu project. Mengembalikan None kalau belum ada data titik.

    Urutan: hitung status warna tiap titik dari jumlah kasusnya, sebarkan dari titik merah ke titik sekitar,
    lalu buat rekomendasi otomatis.
    """
    kasus = db.query(Case).filter(Case.project_id == project.id).order_by(Case.id).all()
    if not kasus:
        return None

    hitung_status_dasar(kasus)
    hitung_penyebaran(kasus, batas_km)
    db.flush()
    diproses, dilewati = buat_ulang_rekomendasi(db, project, kasus)
    db.commit()

    merah_sebar = sum(1 for k in kasus if k.level_status == "merah" and k.is_propagated)
    kuning_sebar = sum(1 for k in kasus if k.level_status == "kuning" and k.is_propagated)
    merah_total = sum(1 for k in kasus if k.level_status == "merah")
    kuning_total = sum(1 for k in kasus if k.level_status == "kuning")
    return {
        "ambang_kuning": AMBANG_KUNING,
        "ambang_merah": AMBANG_MERAH,
        "jarak_km": batas_km,
        "jumlah_titik": len(kasus),
        "merah_asli": merah_total - merah_sebar,
        "merah_hasil_penyebaran": merah_sebar,
        "kuning": kuning_total,
        "kuning_hasil_penyebaran": kuning_sebar,
        "hijau": len(kasus) - merah_total - kuning_total,
        "titik_direkomendasi": diproses,
        "dilewati_manual": dilewati,
    }