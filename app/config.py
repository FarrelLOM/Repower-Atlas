import os, sys
from dotenv import load_dotenv
from cryptography.fernet import Fernet
load_dotenv()
REQUIRED = ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "JWT_SECRET", "FERNET_KEY", "ADMIN_USER",
            "ADMIN_PASSWORD", "CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"]
DEFAULTS = {"APP_ENV": "development", "APP_HOST": "127.0.0.1", "APP_PORT": "8000", "INGEST_INTERVAL_MIN": "360",
            "CLOUDINARY_FOLDER": "repower-atlas", "MAX_UPLOAD_MB": "5", "DB_PORT": "3306"}
if os.environ.get("VERCEL"): DEFAULTS["MAX_UPLOAD_MB"] = "4"  # batas isi permintaan Vercel 4,5 MB
for k, v in DEFAULTS.items(): os.environ.setdefault(k, v)
UA = {"User-Agent": "repower-atlas/1.0 (proyek portofolio; kontak: " + (os.environ.get("APP_CONTACT") or "belum diisi") + ")"}  # Overpass/Wikidata menolak User-Agent bawaan library
def get(k): return os.environ[k]
def problems():
    p = []
    for k in REQUIRED:
        v = os.environ.get(k, "").strip()
        if not v or v.startswith(("ganti", "ISI_")): p.append(f"{k} belum diisi")
    if "JWT_SECRET" not in " ".join(p) and len(os.environ["JWT_SECRET"]) < 32: p.append("JWT_SECRET minimal 32 karakter")
    if "FERNET_KEY" not in " ".join(p):
        try: Fernet(os.environ["FERNET_KEY"].encode())
        except Exception: p.append("FERNET_KEY tidak valid (lihat perintah pembuatnya di .env.example)")
    return p
def require():
    p = problems()
    if p: sys.exit("Konfigurasi .env bermasalah:\n- " + "\n- ".join(p) + "\nJalankan: python -m app.check")
