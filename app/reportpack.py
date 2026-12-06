"""Paket laporan di laptop Anda: python -m app.reportpack [--refresh] [--train] [--draws 50000]
Menjalankan pipeline (opsional), lalu menyusun PDF: ringkasan, kualitas data, tren+proyeksi, anomali, ranking PLTU (Monte Carlo), berita.
PDF disimpan di folder laporan/ dan diunggah ke Cloudinary agar muncul di Lampiran. Semua angka dihitung kode dari database."""
import hashlib, io, sys, textwrap
from datetime import datetime, timezone
import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from sqlalchemy import text
from . import ingest, ml, news, quality, media
from .db import engine
def arg(k, d): return sys.argv[sys.argv.index(k) + 1] if k in sys.argv[:-1] else d
def page(pdf, title, lines):
    f = plt.figure(figsize=(8.27, 11.69)); f.text(.07, .95, title, fontsize=16, weight="bold", va="top")
    f.text(.07, .91, "\n".join(textwrap.fill(x, 100) for x in lines), fontsize=8.5, va="top", family="monospace"); pdf.savefig(f); plt.close(f)
def main():
    if "--refresh" in sys.argv: ingest.run_all(); news.run(); ingest.plants()
    if "--train" in sys.argv: ml.train()
    N, now = int(arg("--draws", 50000)), datetime.now(timezone.utc)
    with engine.connect() as c:
        ser = c.execute(text("SELECT indicator,country,year,value FROM series WHERE country IN ('IDN','WLD') ORDER BY year")).all()
        fc = c.execute(text("SELECT indicator,year,yhat FROM forecasts WHERE country='IDN' ORDER BY year")).all()
        an = c.execute(text("SELECT indicator,country,year,yoy FROM anomalies ORDER BY score DESC LIMIT 12")).all()
        pl = c.execute(text("SELECT name,mw,start_year,elev,quake_n FROM plants")).all()
        nw = c.execute(text("SELECT title,source,published FROM news ORDER BY published DESC LIMIT 12")).all()
    if not ser: sys.exit("Data kosong: jalankan python -m app.reportpack --refresh --train")
    d = {}
    for i, co, y, v in ser: d.setdefault((i, co), {})[y] = v
    fp = hashlib.sha256(repr(ser).encode()).hexdigest()[:16]; name = f"laporan-analisis-{now:%Y%m%d-%H%M}.pdf"; buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        L = [f"Dibuat {now:%Y-%m-%d %H:%M} UTC | sidik data {fp} | {len(ser)} observasi", "Sumber: World Bank WDI, USGS, OpenStreetMap, Wikidata, Open-Meteo, NewsAPI/GDELT.", ""]
        for i, lb in ingest.WB.items():
            a = d.get((i, "IDN")); w = d.get((i, "WLD"))
            if a: y = max(a); L.append(f"- {lb}: Indonesia {a[y]:.1f} ({y})" + (f", dunia {w[max(w)]:.1f} ({max(w)})" if w else ""))
        page(pdf, "Ringkasan analisis energi Indonesia", L)
        Q = [(lb, quality.score(list(d.get((i, "IDN"), {})), list(d.get((i, "IDN"), {}).values()), "%" in lb)) for i, lb in ingest.WB.items()]
        page(pdf, "Kualitas data (Indonesia)", [f"{lb[:44]:44} skor {q['score']:3} | tahun terakhir {q['last']} | {q['n']} titik" for lb, q in Q] + ["", "Skor: 40% kelengkapan, 30% kesegaran, 30% validitas."])
        f, ax = plt.subplots(3, 2, figsize=(8.27, 11.69)); f.suptitle("Tren dan proyeksi", weight="bold")
        for a, (i, lb) in zip(ax.ravel(), list(ingest.WB.items())[:6]):
            for co, cl in (("IDN", "#0a7"), ("WLD", "#888")):
                s = d.get((i, co), {}); a.plot(list(s), list(s.values()), color=cl, label=co)
            p = [(y, v) for k, y, v in fc if k == i]
            if p: a.plot(*zip(*p), "--", color="#d90", label="proyeksi")
            a.set_title(lb, fontsize=8); a.legend(fontsize=6)
        pdf.savefig(f); plt.close(f)
        page(pdf, "Anomali dan berita terbaru", ["Anomali (Isolation Forest, tinjau manual):"] + [f"- {ingest.WB.get(i, i)} {co} {y}: perubahan {v:+.2f}" for i, co, y, v in an] + ["", "Berita terbaru:"] + [f"- {t[:90]} ({s}, {p:%Y-%m-%d})" for t, s, p in nw])
        if pl:
            yr, cl = now.year, lambda x: min(1, max(0, x))
            X = np.array([[.5 if m is None else cl(m / 1000), .5 if y is None else cl((yr - y) / 40), .5 if e is None else cl(e / 50), .5 if q is None else cl(1 - q / 400)] for _, m, y, e, q in pl])
            S = X @ np.random.default_rng(0).random((N, 4)).T; top = np.argsort(-S, axis=0)[:10]; st = np.bincount(top.ravel(), minlength=len(pl)) / N
            base = X.mean(axis=1); idx = np.argsort(-base)[:15]
            page(pdf, f"Skrining PLTU ({len(pl)} pembangkit, {N} bobot acak)", [f"{pl[k][0][:42]:42} skor {base[k]*100:3.0f} | stabil top10 {st[k]*100:3.0f}% | MW {pl[k][1]} | tahun {pl[k][2]}" for k in idx] + ["", "Alat skrining demonstrasi, bukan studi kelayakan. Data OSM sering tidak lengkap."])
        page(pdf, "Metodologi dan keterbatasan", ["Proyeksi: baseline naif/drift/tren/MLP global dipilih lewat backtest rolling-origin; interval dari RMSE.", "Statistik resmi tahunan dan tertinggal; korelasi bukan kausalitas.", "Data PLTU dari OpenStreetMap/Wikidata terbatas; nilai kosong dinilai netral.", "Berita bersifat konteks, bukan masukan numerik."])
    data = buf.getvalue(); open(f"laporan/{name}", "wb").write(data); print(f"Tersimpan lokal: laporan/{name}")
    try:
        url, pid, n = media.upload(data, name, "application/pdf")
        with engine.begin() as c: c.execute(text("INSERT INTO media(url,public_id,bytes,mime,name) VALUES(:u,:p,:b,'application/pdf',:n)"), dict(u=url, p=pid, b=n, n=name))
        print("Terunggah ke Lampiran:", url)
    except Exception as e: print("Unggah Cloudinary gagal (file lokal tetap ada); periksa python -m app.check:", str(e)[:120])
if __name__ == "__main__":
    main()
