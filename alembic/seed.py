r"""
Seeder GeoSurveillance. Letakkan di C:\PAD\backend\seed.py

Pemakaian:
  Buat akun owner saja:
    .\.venv2\Scripts\python.exe seed.py --email admin@geosurveillance.id --password GantiSandiIni123

  Buat akun owner + data contoh (project terbit, titik, rekomendasi) supaya dashboard ada isinya:
    .\.venv2\Scripts\python.exe seed.py --email admin@geosurveillance.id --password GantiSandiIni123 --demo

Aman dijalankan berulang: akun dan data contoh yang sudah ada tidak dibuat dua kali.
"""
import argparse

from app.core.security import hash_password
from app.database import SessionLocal
from app.models.case import Case
from app.models.project import Project
from app.models.user import User
from app.services.csv_import import AMBANG_MERAH_DEFAULT, tentukan_status

# (nama, kategori, jenis, provinsi, kabupaten, lat, lon, radius_km, [(wilayah, lat, lon, kasus), ...])
DATA_CONTOH = [
    (
        "Pemantauan DBD DIY", "penyakit", "DBD", "DI Yogyakarta", "Sleman", -7.7156, 110.3554, 30,
        [
            ("Sleman", -7.7156, 110.3554, 42),
            ("Bantul", -7.8875, 110.3289, 18),
            ("Kota Yogyakarta", -7.7971, 110.3708, 25),
            ("Kulon Progo", -7.8267, 110.1641, 6),
            ("Gunungkidul", -7.9690, 110.6010, 4),
        ],
    ),
    (
        "Pemantauan Banjir Jawa Tengah", "bencana", "Banjir", "Jawa Tengah", "Semarang", -7.0051, 110.4381, 40,
        [
            ("Semarang", -7.0051, 110.4381, 31),
            ("Demak", -6.8909, 110.6396, 22),
            ("Kendal", -6.9210, 110.2030, 9),
            ("Kudus", -6.8048, 110.8405, 5),
        ],
    ),
    (
        "Pemantauan Covid-19 Jawa Barat", "penyakit", "Covid-19", "Jawa Barat", "Bandung", -6.9175, 107.6191, 35,
        [
            ("Bandung", -6.9175, 107.6191, 58),
            ("Cimahi", -6.8722, 107.5420, 14),
            ("Garut", -7.2279, 107.9087, 7),
            ("Sumedang", -6.8595, 107.9237, 3),
        ],
    ),
]


def buat_owner(db, email: str, password: str, username: str) -> User:
    user = db.query(User).filter(User.email == email).first()
    if user:
        print(f"[lewati] Akun {email} sudah ada (id={user.id}).")
        return user
    user = User(email=email, username=username, hashed_password=hash_password(password))
    db.add(user)
    db.commit()
    db.refresh(user)
    print(f"[dibuat] Akun owner {email} (id={user.id}).")
    return user


def buat_data_contoh(db, owner: User) -> None:
    for nama, kategori, jenis, prov, kab, lat, lon, radius, titik in DATA_CONTOH:
        ada = db.query(Project).filter(Project.owner_id == owner.id, Project.nama == nama).first()
        if ada:
            print(f"[lewati] Project '{nama}' sudah ada.")
            continue
        project = Project(
            owner_id=owner.id, nama=nama, deskripsi=f"Data contoh {jenis} untuk uji dashboard.",
            kategori=kategori, jenis=jenis, provinsi=prov, kabupaten=kab,
            latitude=lat, longitude=lon, radius_km=radius,
            status="terbit", threshold_value=AMBANG_MERAH_DEFAULT,
        )
        db.add(project)
        db.flush()
        for wilayah, la, lo, kasus in titik:
            db.add(Case(
                project_id=project.id, wilayah=wilayah, provinsi=prov,
                latitude=la, longitude=lo, jumlah_kasus=kasus,
                level_status=tentukan_status(kasus, AMBANG_MERAH_DEFAULT),
            ))
        db.commit()
        print(f"[dibuat] Project '{nama}' dengan {len(titik)} titik.")


def main() -> None:
    p = argparse.ArgumentParser(description="Seeder GeoSurveillance")
    p.add_argument("--email", required=True)
    p.add_argument("--password", required=True)
    p.add_argument("--username", default="Admin")
    p.add_argument("--demo", action="store_true", help="isi juga data contoh")
    args = p.parse_args()

    db = SessionLocal()
    try:
        owner = buat_owner(db, args.email, args.password, args.username)
        if args.demo:
            buat_data_contoh(db, owner)
    finally:
        db.close()
    print("Selesai.")


if __name__ == "__main__":
    main()