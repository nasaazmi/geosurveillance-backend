from pydantic import BaseModel, ConfigDict, Field, field_validator


class PreferensiTingkat(BaseModel):
    """Teks rekomendasi buatan owner untuk satu tingkat. Kosong berarti pakai teks bawaan."""

    model_config = ConfigDict(str_strip_whitespace=True)

    peringatan: str | None = Field(default=None, max_length=500)
    tindakan: list[str] | None = Field(default=None, max_length=10)

    @field_validator("peringatan")
    @classmethod
    def rapikan_peringatan(cls, v):
        return v or None

    @field_validator("tindakan")
    @classmethod
    def rapikan_tindakan(cls, v):
        if v is None:
            return None
        hasil = [t.strip() for t in v if t and t.strip()]
        if any(len(t) > 500 for t in hasil):
            raise ValueError("Setiap tindakan maksimal 500 karakter.")
        return hasil or None


class PreferensiInput(BaseModel):
    otomatis: bool = True
    tinggi: PreferensiTingkat | None = None
    sedang: PreferensiTingkat | None = None
    rendah: PreferensiTingkat | None = None


class PreferensiResponse(BaseModel):
    otomatis: bool
    tinggi: PreferensiTingkat
    sedang: PreferensiTingkat
    rendah: PreferensiTingkat
    bawaan: dict                  # teks bawaan per tingkat, untuk ditampilkan sebagai contoh
    token: list[str]              # penanda yang boleh dipakai di teks
    pratinjau: dict
    diterapkan_ke_titik: int | None = None
    dilewati_manual: int | None = None