from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models.case import Case
from app.models.project import Project, StatusProject
from app.services.peta import LABEL_TINGKAT, satuan_kasus, tingkat_titik


def _naif(waktu):
    """Samakan zona waktu supaya tanggal bisa dibandingkan."""
    return waktu.replace(tzinfo=None) if waktu is not None else None


def susun_insight(db: Session, owner_id: int) -> dict:
    """Ringkasan dan insight dari semua project milik satu owner (draft maupun terbit)."""
    proyek = (
        db.query(
            Project.id, Project.nama, Project.kategori, Project.jenis, Project.status,
            Project.created_at, Project.data_diperbarui_pada,
            func.count(Case.id),
            func.coalesce(func.sum(Case.jumlah_kasus), 0),
            func.coalesce(func.sum(case((Case.level_status == "merah", 1), else_=0)), 0),
        )
        .outerjoin(Case, Case.project_id == Project.id)
        .filter(Project.owner_id == owner_id)
        .group_by(Project.id)
        .all()
    )

    total_project = len(proyek)
    terbit = sum(1 for p in proyek if p[4] == StatusProject.terbit.value)
    titik = sum(int(p[7]) for p in proyek)
    kasus = sum(int(p[8]) for p in proyek)
    waspada = sum(int(p[9]) for p in proyek)

    per_kategori = {k: {"kategori": k, "jumlah_project": 0, "total_titik": 0, "total_kasus": 0, "titik_waspada": 0}
                    for k in ("penyakit", "bencana")}
    per_jenis: dict = {}
    for _id, _nama, kat, jenis, _st, _c, _d, n_titik, n_kasus, n_merah in proyek:
        kat_nilai = kat.value if kat else None
        if kat_nilai:
            k = per_kategori[kat_nilai]
            k["jumlah_project"] += 1
            k["total_titik"] += int(n_titik)
            k["total_kasus"] += int(n_kasus)
            k["titik_waspada"] += int(n_merah)
        j = per_jenis.setdefault((kat_nilai, jenis), {
            "kategori": kat_nilai, "jenis": jenis or "Tanpa jenis",
            "jumlah_project": 0, "total_kasus": 0, "titik_waspada": 0,
        })
        j["jumlah_project"] += 1
        j["total_kasus"] += int(n_kasus)
        j["titik_waspada"] += int(n_merah)
    daftar_jenis = sorted(per_jenis.values(), key=lambda x: x["total_kasus"], reverse=True)[:10]

    teratas = (
        db.query(Case.id, Case.wilayah, Case.jumlah_kasus, Case.level_status, Project.id, Project.nama,
                 Project.kategori, Project.kabupaten)
        .join(Project, Case.project_id == Project.id)
        .filter(Project.owner_id == owner_id)
        .order_by(Case.jumlah_kasus.desc(), Case.id)
        .limit(5)
        .all()
    )
    wilayah_teratas = []
    for case_id, wilayah, jumlah, level, pid, pnama, pkat, pkab in teratas:
        tingkat = tingkat_titik(level)
        wilayah_teratas.append({
            "case_id": case_id, "wilayah": wilayah, "kabupaten_kota": pkab,
            "kategori": pkat.value if pkat else None, "total_kasus": jumlah,
            "tingkat": tingkat, "status": LABEL_TINGKAT[tingkat],
            "project_id": pid, "project_nama": pnama,
        })

    waspada_terbanyak = [
        {"project_id": p[0], "nama": p[1], "titik_waspada": int(p[9]), "total_titik": int(p[7])}
        for p in sorted((p for p in proyek if int(p[9]) > 0), key=lambda p: int(p[9]), reverse=True)[:3]
    ]

    aktivitas = []
    for p in sorted(proyek, key=lambda p: _naif(p[6] or p[5]) or 0, reverse=True)[:5]:
        aktivitas.append({
            "project_id": p[0], "nama": p[1], "status": p[4],
            "aktivitas": "Data diperbarui" if p[6] else "Project dibuat",
            "waktu": p[6] or p[5],
        })

    kalimat = []
    if total_project == 0:
        kalimat.append("Belum ada project. Buat project pertamamu untuk mulai memantau.")
    else:
        kalimat.append(f"Kamu punya {total_project} project: {terbit} sudah terbit dan {total_project - terbit} masih draft.")
        if titik:
            persen = round(waspada / titik * 100, 1)
            kalimat.append(f"{waspada} dari {titik} titik ({persen}%) berstatus Tinggi.")
        if wilayah_teratas:
            w = wilayah_teratas[0]
            satuan = satuan_kasus(w["kategori"] or "penyakit")
            kalimat.append(f"Angka tertinggi ada di {w['wilayah']}, {w['kabupaten_kota']} ({w['total_kasus']} {satuan}).")
        berjenis = [j for j in daftar_jenis if j["jenis"] != "Tanpa jenis" and j["total_kasus"] > 0]
        if berjenis:
            kalimat.append(f"Jenis dengan angka terbanyak: {berjenis[0]['jenis']} ({berjenis[0]['total_kasus']}).")
        kosong = sum(1 for p in proyek if int(p[7]) == 0)
        if kosong:
            kalimat.append(f"{kosong} project belum punya data titik.")

    return {
        "ringkasan": {
            "total_project": total_project,
            "project_terbit": terbit,
            "project_draft": total_project - terbit,
            "total_titik": titik,
            "total_kasus": kasus,
            "titik_waspada": waspada,
            "titik_aman": titik - waspada,
            "persen_waspada": round(waspada / titik * 100, 1) if titik else 0.0,
            "titik_waspada_bencana": per_kategori["bencana"]["titik_waspada"],
        },
        "per_kategori": list(per_kategori.values()),
        "per_jenis": daftar_jenis,
        "wilayah_teratas": wilayah_teratas,
        "project_waspada_terbanyak": waspada_terbanyak,
        "aktivitas_terakhir": aktivitas,
        "insight": kalimat,
    }