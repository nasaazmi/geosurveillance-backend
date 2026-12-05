import csv
from datetime import date, datetime, timezone
from pathlib import Path

from passlib.context import CryptContext

from app.database import SessionLocal
from app.models.user import User                      # sesuaikan path import dengan struktur foldermu
from app.models.project import Project, StatusProject, KategoriProject
from app.models.case import Case
from app.models.recommendation import Recommendation
from app.models.recommendation_preference import RecommendationPreference
from app.services.csv_import import AMBANG_MERAH, tentukan_status
from app.services.peta import teks_template, tingkat_titik

# Kalau sudah punya fungsi hash di modul auth, pakai itu saja
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")

CSV_PATH = Path(__file__).resolve().parent.parent / "data" / "zoonosis_lampung_tengah.csv"

OWNER = {"email": "owner@geosurveillance.test", "username": "owner_demo", "password": "owner12345"}
PROVINSI = "Lampung"
KABUPATEN = "Lampung Tengah"


def seed():
    db = SessionLocal()
    try:
        # 1. Owner
        owner = db.query(User).filter_by(email=OWNER["email"]).first()
        if not owner:
            owner = User(
                email=OWNER["email"],
                username=OWNER["username"],
                hashed_password=pwd.hash(OWNER["password"]),
            )
            db.add(owner)
            db.flush()

        # 2. Project
        project = db.query(Project).filter_by(owner_id=owner.id, nama="Surveilans DBD Lampung Tengah").first()
        if not project:
            project = Project(
                owner_id=owner.id,
                nama="Surveilans Zoonosis Lampung Tengah",
                deskripsi="Pemantauan mingguan kasus gigitan hewan penular rabies per kecamatan di Kabupaten Lampung Tengah.",
                kategori=KategoriProject.penyakit,
                provinsi=PROVINSI,
                kabupaten=KABUPATEN,
                jenis="Rabies",
                latitude=-4.9900,
                longitude=105.2300,
                radius_km=15,
                status=StatusProject.terbit.value,
                nama_file=CSV_PATH.name,
                data_diperbarui_pada=datetime.now(timezone.utc),
                threshold_value=AMBANG_MERAH,
            )
            db.add(project)
            db.flush()

        # 3. Preferensi rekomendasi (kosong = pakai teks bawaan)
        if not db.query(RecommendationPreference).filter_by(project_id=project.id).first():
            db.add(RecommendationPreference(project_id=project.id, otomatis=True))

        # 4. Cases dari CSV
        if db.query(Case).filter_by(project_id=project.id).count() == 0:
            with open(CSV_PATH, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    jumlah = int(row["jumlah_kasus"])
                    status = tentukan_status(jumlah)  # hijau < 50, kuning 50-499, merah >= 500
                    case = Case(
                        project_id=project.id,
                        wilayah=row["wilayah"].strip(),
                        provinsi=PROVINSI,
                        latitude=float(row["latitude"]),
                        longitude=float(row["longitude"]),
                        jumlah_kasus=jumlah,
                        level_status=status,
                        tanggal=date.fromisoformat(row["tanggal"]),
                    )
                    db.add(case)
                    db.flush()  # supaya case.id terisi

                    # 5. Rekomendasi otomatis untuk titik kuning dan merah (teks bawaan)
                    if status != "hijau":
                        peringatan, tindakan = teks_template(
                            "penyakit", tingkat_titik(status), case.wilayah, jumlah
                        )
                        db.add(Recommendation(
                            case_id=case.id, tipe="peringatan", sumber="otomatis",
                            recommendation_text=peringatan,
                        ))
                        db.add_all([
                            Recommendation(
                                case_id=case.id, tipe="tindakan", sumber="otomatis",
                                recommendation_text=t,
                            )
                            for t in tindakan
                        ])

        db.commit()
        print("Seed selesai.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed()