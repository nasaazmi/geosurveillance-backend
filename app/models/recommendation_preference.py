from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, Text
from sqlalchemy.sql import expression, func

from app.database import Base


class RecommendationPreference(Base):
    """Preferensi rekomendasi satu project: nyalakan/matikan otomatis dan teks sendiri per tingkat."""

    __tablename__ = "recommendation_preferences"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    otomatis = Column(Boolean, nullable=False, default=True, server_default=expression.true())
    peringatan_tinggi = Column(Text, nullable=True)  # kosong = pakai teks bawaan
    tindakan_tinggi = Column(JSON, nullable=True)    # daftar teks, kosong = pakai teks bawaan
    peringatan_sedang = Column(Text, nullable=True)
    tindakan_sedang = Column(JSON, nullable=True)
    peringatan_rendah = Column(Text, nullable=True)
    tindakan_rendah = Column(JSON, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())