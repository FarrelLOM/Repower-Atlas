"""Pekerjaan berat dari laptop terhadap database di .env (yang sama dengan Vercel):
python -m app.refresh        -> sumber cepat, berita, dan peta PLTU (beberapa menit)
python -m app.refresh --ml   -> ditambah pelatihan model dan deteksi anomali"""
import sys
from . import db, ingest, ml, news
def main():
    db.init(); ingest.run_all(); news.run(); ingest.plants()
    if "--ml" in sys.argv: ml.train()
    print("selesai; periksa log di halaman Data")
if __name__ == "__main__":
    main()
