import math
from datetime import date, timedelta

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.models.case import Case
from app.models.project import KategoriProject, Project, StatusProject

TERBIT = StatusProject.terbit.value
KATA_JUMLAH = {1: "satu", 2: "dua", 3: "tiga"}


def _terbanyak(per_wilayah: dict, total: int) -> tuple[list[dict], str | None]:
    """Tiga wilayah dengan angka tertinggi beserta kalimat ringkasnya."""
    urut = sorted(per_wilayah.items(), key=lambda x: (-x[1], x[0]))[:3]
    daftar = [
        {"wilayah": nama, "total": jumlah, "persen": round(jumlah / total * 100, 1) if total else 0.0}
        for nama, jumlah in urut
    ]
    if not daftar or not total:
        return daftar, None
    jumlah_top = sum(d["total"] for d in daftar)
    kalimat = f"{jumlah_top} dari {total} laporan berasal dari {KATA_JUMLAH[len(daftar)]} wilayah ini."
    return daftar, kalimat


def susun_insight_wilayah(
    db: Session,
    kabupaten: str | None,
    jenis: str | None,
    kategori: KategoriProject | None,
    hari: int,
    sampai: date | None,
) -> dict:
    """Insight Wilayah di dashboard: total laporan, tren per pekan, dan wilayah dengan laporan terbanyak.

    Hanya memakai project terbit. Tren memakai kolom tanggal; baris tanpa tanggal tidak ikut dihitung di tren.
    Tanpa parameter `sampai`, periode berakhir pada tanggal data terbaru.
    """
    pasangan = (
        db.query(Project.kabupaten, Project.jenis)
        .filter(Project.status == TERBIT, Project.kabupaten.isnot(None))
        .distinct()
        .all()
    )
    pilihan = {
        "kabupaten": sorted({k for k, _ in pasangan}),
        "jenis": sorted({j for _, j in pasangan if j}),
    }

    if kabupaten is None:  # bawaan: kabupaten dengan jumlah laporan terbanyak
        teratas = (
            db.query(Project.kabupaten, func.coalesce(func.sum(Case.jumlah_kasus), 0).label("total"))
            .join(Case, Case.project_id == Project.id)
            .filter(Project.status == TERBIT, Project.kabupaten.isnot(None))
            .group_by(Project.kabupaten)
            .order_by(desc("total"))
            .first()
        )
        kabupaten = teratas[0] if teratas else None

    hasil = {
        "filter": {"kabupaten": kabupaten, "jenis": jenis, "kategori": kategori.value if kategori else None},
        "pilihan": pilihan,
        "periode": None,
        "satuan": "kasus",
        "data_bertanggal": False,
        "total_laporan": 0,
        "tren": [],
        "arah_tren": None,
        "perubahan_pekan_terakhir_persen": None,
        "laporan_terbanyak": [],
        "ringkasan_terbanyak": None,
        "baris_tanpa_tanggal": 0,
        "pesan": None,
    }
    if kabupaten is None:
        hasil["pesan"] = "Belum ada project terbit."
        return hasil

    kueri = (
        db.query(Case.tanggal, Case.wilayah, Case.jumlah_kasus, Project.kategori)
        .join(Project, Case.project_id == Project.id)
        .filter(Project.status == TERBIT, func.lower(Project.kabupaten) == kabupaten.strip().lower())
    )
    if jenis and jenis.strip():
        kueri = kueri.filter(func.lower(Project.jenis) == jenis.strip().lower())
    if kategori:
        kueri = kueri.filter(Project.kategori == kategori)
    baris = kueri.all()

    if not baris:
        hasil["pesan"] = "Belum ada data terbit untuk pilihan ini."
        return hasil

    if all(b[3] == KategoriProject.bencana for b in baris):
        hasil["satuan"] = "kejadian"

    bertanggal = [b for b in baris if b[0] is not None]
    hasil["baris_tanpa_tanggal"] = len(baris) - len(bertanggal)

    if not bertanggal:  # tidak ada tanggal sama sekali: tren dan periode tidak bisa dihitung
        per_wilayah: dict = {}
        for _t, wilayah, kasus, _k in baris:
            per_wilayah[wilayah] = per_wilayah.get(wilayah, 0) + kasus
        total = sum(per_wilayah.values())
        hasil["total_laporan"] = total
        hasil["laporan_terbanyak"], hasil["ringkasan_terbanyak"] = _terbanyak(per_wilayah, total)
        hasil["pesan"] = "Data belum memiliki kolom tanggal, jadi tren per pekan tidak dapat dihitung."
        return hasil

    hasil["data_bertanggal"] = True
    akhir = sampai or max(b[0] for b in bertanggal)
    mulai = akhir - timedelta(days=hari - 1)
    jumlah_pekan = math.ceil(hari / 7)
    hasil["periode"] = {"hari": hari, "mulai": mulai, "sampai": akhir}

    pekan = [0] * jumlah_pekan
    per_wilayah = {}
    for tanggal, wilayah, kasus, _k in bertanggal:
        if not (mulai <= tanggal <= akhir):
            continue
        pekan[(tanggal - mulai).days // 7] += kasus
        per_wilayah[wilayah] = per_wilayah.get(wilayah, 0) + kasus

    total = sum(pekan)
    hasil["total_laporan"] = total
    hasil["tren"] = [
        {
            "pekan": i + 1,
            "mulai": mulai + timedelta(days=7 * i),
            "sampai": min(mulai + timedelta(days=7 * i + 6), akhir),
            "total": jumlah,
        }
        for i, jumlah in enumerate(pekan)
    ]

    if jumlah_pekan >= 2:
        terakhir, sebelumnya = pekan[-1], pekan[-2]
        if sebelumnya > 0:
            perubahan = round((terakhir - sebelumnya) / sebelumnya * 100, 1)
            hasil["perubahan_pekan_terakhir_persen"] = perubahan
            hasil["arah_tren"] = "naik" if perubahan > 0 else "turun" if perubahan < 0 else "stabil"
        else:
            hasil["arah_tren"] = "naik" if terakhir > 0 else "stabil"

    hasil["laporan_terbanyak"], hasil["ringkasan_terbanyak"] = _terbanyak(per_wilayah, total)
    if total == 0:
        hasil["pesan"] = "Tidak ada laporan pada periode ini."
    return hasil