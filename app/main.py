import os, re, time, hmac, hashlib, threading
from datetime import datetime, timedelta, timezone
import jwt, numpy as np
from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from fastapi import FastAPI, Depends, Header, HTTPException, Request, Response, BackgroundTasks
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import text
from fastapi import UploadFile, File
from starlette.concurrency import run_in_threadpool
from . import config as C
C.require()
from . import db, ingest, media
from . import ai as aimod, quality, evalai, news
from . import facts as fx
E = os.environ; PH = PasswordHasher(); DUMMY = PH.hash("x"); IS_V = bool(E.get("VERCEL"))
JWT = E["JWT_SECRET"]; FER = Fernet(E["FERNET_KEY"].encode()); PROD = E.get("APP_ENV") == "production"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=800)
CSP = ("default-src 'self'; script-src 'self' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; "
       "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; img-src 'self' data: https:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
@app.middleware("http")
async def sec(req: Request, call_next):
    if req.method == "POST" and req.headers.get("x-requested-with") != "fetch":
        return JSONResponse({"detail": "forbidden"}, 403)  # pertahanan CSRF tambahan
    r = await call_next(req)
    r.headers.update({"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                      "Referrer-Policy": "strict-origin-when-cross-origin", "Cache-Control": "no-store" if req.url.path.startswith("/api") else ("public, max-age=300" if PROD else "no-cache")})
    if PROD: r.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return r
def user(request: Request):
    try: return jwt.decode(request.cookies.get("tok", ""), JWT, algorithms=["HS256"])["sub"]
    except Exception: raise HTTPException(401)
_c = {}
def cached(k, fn, ttl=60):
    v = _c.get(k)
    if v and time.time() - v[0] < ttl: return v[1]
    d = fn(); _c[k] = (time.time(), d); return d
def load():
    with db.engine.connect() as c:
        rows = c.execute(text("SELECT indicator,country,year,value FROM series ORDER BY year")).all()
    d = {}
    for i, co, y, v in rows: d.setdefault(i, {}).setdefault(co, {})[y] = v
    return d
def overview():
    d = load(); out = []
    for ind, label in ingest.WB.items():
        s = d.get(ind, {}); it = {"id": ind, "label": label}
        for co in ("IDN", "WLD"):
            ys = s.get(co, {})
            if ys: y = max(ys); it[co] = {"year": y, "value": ys[y]}
        a, b = s.get("IDN", {}), s.get("WLD", {}); yrs = sorted(set(a) & set(b))
        if len(yrs) > 8:
            da, dw = np.diff([a[y] for y in yrs]), np.diff([b[y] for y in yrs])
            if da.std() > 0 and dw.std() > 0: it["corr"] = round(float(np.corrcoef(da, dw)[0, 1]), 2)
        out.append(it)
    return out
class Login(BaseModel):
    username: str
    password: str
_hits = {}
@app.post("/api/login")
def login(b: Login, req: Request, res: Response):
    ip = (req.headers.get("x-forwarded-for", "").split(",")[0].strip() if IS_V else "") or req.client.host; now = time.time(); h = [t for t in _hits.get(ip, []) if now - t < 60]
    if len(h) >= 5: raise HTTPException(429, "terlalu banyak percobaan")
    _hits[ip] = h + [now]
    with db.engine.connect() as c:
        row = c.execute(text("SELECT pw_hash FROM users WHERE username=:u"), {"u": b.username}).first()
    try: PH.verify(row[0] if row else DUMMY, b.password)
    except Exception: raise HTTPException(401, "login gagal")
    tok = jwt.encode({"sub": b.username, "exp": datetime.now(timezone.utc) + timedelta(hours=8)}, JWT, algorithm="HS256")
    res.set_cookie("tok", tok, httponly=True, samesite="strict", secure=PROD, max_age=28800)
    return {"ok": True}
@app.post("/api/logout")
def logout(res: Response): res.delete_cookie("tok"); return {"ok": True}
@app.get("/api/me")
def me(u=Depends(user)): return {"user": u}
@app.get("/api/overview")
def ov(u=Depends(user)): return cached("ov", overview)
@app.get("/api/series/{ind}")
def series(ind: str, u=Depends(user)):
    if ind not in ingest.WB: raise HTTPException(404)
    s = cached("series", load).get(ind, {})
    with db.engine.connect() as c:
        f = c.execute(text("SELECT year,yhat,lo,hi,model FROM forecasts WHERE indicator=:i AND country='IDN' ORDER BY year"), {"i": ind}).all()
    return {"idn": s.get("IDN", {}), "wld": s.get("WLD", {}), "fc": [list(r) for r in f]}
@app.get("/api/quakes")
def quakes(u=Depends(user)):
    with db.engine.connect() as c:
        r = c.execute(text("SELECT mag,place,lat,lon,t FROM quakes ORDER BY t DESC LIMIT 300")).all()
    return [dict(mag=a, place=b, lat=la, lon=lo, t=t.isoformat() + "Z") for a, b, la, lo, t in r]
@app.get("/api/monitor")
def monitor(u=Depends(user)):
    with db.engine.connect() as c:
        lg = c.execute(text("SELECT source,rows_ok,status,note,at,LEFT(sha256,12) FROM ingest_log ORDER BY id DESC LIMIT 12")).all()
        mc = c.execute(text("SELECT indicator,country,model,mae_naive,mae_model,n_test,trained_at FROM model_cards")).all()
    return {"log": [[a, b, s, n, t.isoformat(), h] for a, b, s, n, t, h in lg],
            "models": [[i, co, m, round(x, 3), round(y, 3), n, t.isoformat()] for i, co, m, x, y, n, t in mc]}
_pl = {"running": False}
def _plants_bg():  # peta PLTU lambat (Overpass); dijalankan di thread sendiri setelah sumber cepat dan berita selesai
    if _pl["running"]: return
    _pl["running"] = True
    def f():
        try: ingest.plants()
        finally: _pl["running"] = False; _c.clear()
    threading.Thread(target=f, daemon=True).start()
def _ingest(): ingest.run_all(); news.run(); _c.clear(); _plants_bg()
@app.post("/api/ingest")
def do_ingest(bg: BackgroundTasks, u=Depends(user)):
    if IS_V: _ingest()  # serverless: tugas latar tidak dijamin selesai, jalankan sinkron (peta PLTU tidak diambil di sini)
    else: bg.add_task(_ingest)
    return {"ok": True, "sinkron": IS_V}
@app.post("/api/report")
def report(ai: int = 0, u=Depends(user)):
    with db.engine.connect() as c:
        src = c.execute(text("SELECT at,LEFT(sha256,12) FROM ingest_log WHERE source='worldbank' AND status='ok' AND rows_ok>0 ORDER BY id DESC LIMIT 1")).first()
        q = c.execute(text("SELECT COUNT(*),MAX(mag) FROM quakes WHERE mag>=5")).first()
        mc = {i: (m, x, y) for i, m, x, y in c.execute(text("SELECT indicator,model,mae_naive,mae_model FROM model_cards WHERE country='IDN'")).all()}
        fc = {}
        for i, y, f in c.execute(text("SELECT indicator,year,yhat FROM forecasts WHERE country='IDN' ORDER BY year")).all(): fc.setdefault(i, (y, f))
    if not src: raise HTTPException(409, "data belum tersedia, tunggu ingest pertama")
    L = [f"LAPORAN ENERGI INDONESIA VS DUNIA ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)",
         f"Sumber: World Bank WDI (diambil {src[0]}, hash {src[1]}); USGS Earthquake Catalog.", ""]
    for it in cached("ov", overview):
        if "IDN" in it and "WLD" in it:
            a, w = it["IDN"], it["WLD"]
            s = f"- {it['label']}: Indonesia {a['value']:.1f} ({a['year']}) vs dunia {w['value']:.1f} ({w['year']}), selisih {a['value']-w['value']:+.1f}."
            if "corr" in it: s += f" Korelasi perubahan tahunan Indonesia-dunia: {it['corr']}."
            if it["id"] in fc: s += f" Proyeksi {fc[it['id']][0]}: {fc[it['id']][1]:.1f} (model {mc[it['id']][0]}, MAE {mc[it['id']][2]:.2f} vs naif {mc[it['id']][1]:.2f})."
            L.append(s)
    L += ["", f"Gempa M>=5 di wilayah Indonesia (30 hari, USGS): {q[0]} kejadian, magnitudo maks {q[1] or 0}.", "",
          "Catatan: data WDI tahunan dan tertinggal; korelasi bukan kausalitas; proyeksi statistik sederhana, bukan kajian kelayakan."]
    if ai:
        if not aimod.enabled(): L += ["", "Analisis AI: belum dikonfigurasi (isi AZURE_OPENAI_* di .env)."]
        else:
            try:
                t, bad = aimod.narrate("\n".join(L))
                L += ["", "Analisis AI (Azure OpenAI; angka diverifikasi terhadap data di atas):", t] if not bad else ["", f"Analisis AI ditolak otomatis karena memuat angka di luar data: {', '.join(bad[:5])}."]
            except Exception: L += ["", "Analisis AI gagal dipanggil; jalankan python -m app.check."]
    body = "\n".join(L); sha = hashlib.sha256(body.encode()).hexdigest()
    with db.engine.begin() as c:
        c.execute(text("INSERT INTO reports(body,sha256) VALUES(:b,:h)"), {"b": FER.encrypt(body.encode()), "h": sha})
    return {"text": body, "sha256": sha}
@app.get("/api/report/{rid}")
def get_report(rid: int, u=Depends(user)):
    with db.engine.connect() as c:
        r = c.execute(text("SELECT body,sha256 FROM reports WHERE id=:i"), {"i": rid}).first()
    if not r: raise HTTPException(404)
    t = FER.decrypt(bytes(r[0])).decode()
    return {"text": t, "sha256": r[1], "valid": hashlib.sha256(t.encode()).hexdigest() == r[1]}
MAGIC = {"image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8", "image/webp": b"RIFF", "application/pdf": b"%PDF"}
@app.post("/api/media")
async def media_up(file: UploadFile = File(...), u=Depends(user)):
    mx = int(C.get("MAX_UPLOAD_MB")) * 1048576
    data = await file.read(mx + 1)
    if len(data) > mx or file.content_type not in MAGIC or not data.startswith(MAGIC[file.content_type]):
        raise HTTPException(400, f"File harus PNG, JPEG, WebP, atau PDF asli dengan ukuran maksimal {C.get('MAX_UPLOAD_MB')} MB")
    nm = re.sub(r"[^\w .\-]", "_", file.filename or "lampiran")[:150]
    try: url, pid, n = await run_in_threadpool(media.upload, data, nm, file.content_type)
    except Exception: raise HTTPException(502, "Cloudinary menolak unggahan; jalankan python -m app.check")
    with db.engine.begin() as c:
        c.execute(text("INSERT INTO media(url,public_id,bytes,mime,name) VALUES(:u,:p,:b,:m,:n)"), dict(u=url, p=pid, b=n, m=file.content_type, n=nm))
    return {"url": url}
@app.get("/api/media")
def media_list(u=Depends(user)):
    with db.engine.connect() as c:
        r = c.execute(text("SELECT id,url,mime,name,bytes,at FROM media ORDER BY id DESC LIMIT 24")).all()
    return [dict(id=a, url=b, mime=m, name=n, bytes=y, at=t.isoformat()) for a, b, m, n, y, t in r]
@app.get("/api/plants")
def plants(u=Depends(user)):
    def f():
        with db.engine.connect() as c:
            r = c.execute(text("SELECT id,name,lat,lon,mw,start_year,elev,quake_n FROM plants")).all()
        return [dict(id=a, name=b, lat=la, lon=lo, mw=m, start_year=y, elev=e, quake_n=q) for a, b, la, lo, m, y, e, q in r]
    return cached("plants", f, 300)
@app.get("/api/anomalies")
def anomalies(u=Depends(user)):
    with db.engine.connect() as c:
        r = c.execute(text("SELECT indicator,country,year,yoy,score FROM anomalies ORDER BY score DESC LIMIT 10")).all()
    return [[a, b, y, round(d, 2), round(s, 3)] for a, b, y, d, s in r]
@app.get("/api/compare/{ind}")
def compare(ind: str, u=Depends(user)):
    if ind not in ingest.WB: raise HTTPException(404)
    return cached("series", load).get(ind, {})
@app.get("/api/reports")
def reports(u=Depends(user)):
    with db.engine.connect() as c:
        r = c.execute(text("SELECT id,at,LEFT(sha256,12) FROM reports ORDER BY id DESC LIMIT 15")).all()
    return [[i, t.isoformat(), h] for i, t, h in r]
@app.get("/api/quality")
def quality_api(u=Depends(user)):
    d, out = cached("series", load), []
    for ind, label in ingest.WB.items():
        s = d.get(ind, {}).get("IDN", {}); q = quality.score(list(s.keys()), list(s.values()), "%" in label); q.update(id=ind, label=label); out.append(q)
    return out
_ev, _ah = {"running": False}, {}
class Ask(BaseModel):
    q: str
@app.post("/api/ask")
def ask(b: Ask, u=Depends(user)):
    q = b.q.strip()
    if not q or len(q) > 300: raise HTTPException(400, "pertanyaan kosong atau lebih dari 300 karakter")
    if not aimod.enabled(): raise HTTPException(409, "Azure OpenAI belum dikonfigurasi (isi AZURE_OPENAI_* di .env)")
    now = time.time(); h = [t for t in _ah.get(u, []) if now - t < 60]
    if len(h) >= 10: raise HTTPException(429, "maksimal 10 pertanyaan per menit")
    _ah[u] = h + [now]; ft, d = fx.facts()
    if not d: raise HTTPException(409, "data belum tersedia; ambil data lebih dulu di halaman Data")
    try: r = aimod.ask(q, ft)
    except Exception: raise HTTPException(502, "Azure OpenAI gagal dipanggil; jalankan python -m app.check")
    if r["bad"]: r["jawaban"] = f"Jawaban ditolak otomatis karena memuat angka di luar data: {', '.join(r['bad'][:5])}."
    return r
@app.get("/api/ai/stats")
def ai_stats(u=Depends(user)):
    with db.engine.connect() as c:
        r = c.execute(text("SELECT ms,pt,ct,ok FROM ai_log ORDER BY id DESC LIMIT 500")).all()
        e = c.execute(text("SELECT version,n,grounded,acc_answer,acc_abstain,p50,p95,tokens,at FROM ai_eval_runs ORDER BY id DESC LIMIT 1")).first()
    ms = sorted(x[0] for x in r) or [0]; pt, ct = sum(x[1] for x in r), sum(x[2] for x in r)
    pin, pout = float(E.get("AZURE_PRICE_IN_PER_M") or 0), float(E.get("AZURE_PRICE_OUT_PER_M") or 0)
    return dict(version=aimod.PROMPT_VERSION, calls=len(r), p95=ms[min(len(ms) - 1, int(len(ms) * .95))], pt=pt, ct=ct,
                rej=(1 - sum(x[3] for x in r) / len(r)) if r else 0, cost=(pt * pin + ct * pout) / 1e6 if (pin or pout) else None, running=_ev["running"],
                eval=dict(zip(("version", "n", "grounded", "acc_answer", "acc_abstain", "p50", "p95", "tokens", "at"), [*e[:8], e[8].isoformat()])) if e else None)
def _eval():
    try: evalai.run()
    finally: _ev["running"] = False
@app.post("/api/ai/eval")
def ai_eval(bg: BackgroundTasks, u=Depends(user)):
    if not aimod.enabled(): raise HTTPException(409, "Azure OpenAI belum dikonfigurasi")
    if IS_V: _ev["running"] = True; _eval(); return {"running": False}
    if not _ev["running"]: _ev["running"] = True; bg.add_task(_eval)
    return {"running": True}
@app.get("/api/news")
def news_list(scope: str = "", topic: str = "", u=Depends(user)):
    sql, p = "SELECT id,title,source,scope,topic,published,summary,image FROM news WHERE 1=1", {}
    if scope in ("global", "lokal"): sql += " AND scope=:s"; p["s"] = scope
    if topic in news.TOPICS: sql += " AND topic=:t"; p["t"] = topic
    with db.engine.connect() as c: r = c.execute(text(sql + " ORDER BY published DESC LIMIT 60"), p).all()
    return [dict(id=i, title=t, source=s, scope=sc, topic=tp, published=pu.isoformat() + "Z", summary=(sm or "")[:220], image=im) for i, t, s, sc, tp, pu, sm, im in r]
def _item(nid):
    with db.engine.connect() as c: r = c.execute(text("SELECT id,title,url,source,scope,topic,published,summary,image FROM news WHERE id=:i"), {"i": nid}).first()
    if not r: raise HTTPException(404)
    return dict(zip(("id", "title", "url", "source", "scope", "topic", "published", "summary", "image"), [*r[:6], r[6].isoformat() + "Z", r[7] or "", r[8] or ""]))
@app.get("/api/news/status")
def news_status(u=Depends(user)):
    with db.engine.connect() as c:
        lg = c.execute(text("SELECT source,status,rows_ok,note,at FROM ingest_log WHERE source IN ('newsapi','gdelt') ORDER BY id DESC LIMIT 4")).all()
        n = c.execute(text("SELECT COUNT(*) FROM news")).scalar()
    return dict(total=n, key=bool((E.get("NEWSAPI_KEY") or "").strip()), log=[[s, st, r, no, t.isoformat()] for s, st, r, no, t in lg])
@app.post("/api/news/refresh")
def news_refresh(bg: BackgroundTasks, u=Depends(user)):
    if IS_V: news.run(); _c.clear()
    else: bg.add_task(lambda: (news.run(), _c.clear()))
    return {"ok": True, "sinkron": IS_V}
@app.get("/api/news/{nid}")
def news_item(nid: str, u=Depends(user)): return _item(nid)
@app.post("/api/news/{nid}/ai")
def news_ai(nid: str, b: Ask, u=Depends(user)):
    it, q = _item(nid), b.q.strip()[:300]
    if not aimod.enabled(): raise HTTPException(409, "Azure OpenAI belum dikonfigurasi (isi AZURE_OPENAI_* di .env)")
    now = time.time(); h = [t for t in _ah.get(u, []) if now - t < 60]
    if len(h) >= 10: raise HTTPException(429, "maksimal 10 permintaan AI per menit")
    _ah[u] = h + [now]
    try: r = aimod.review(f"Judul: {it['title']}\nSumber: {it['source']}\nRingkasan: {it['summary'] or '(tidak tersedia dari sumber)'}", q)
    except Exception: raise HTTPException(502, "Azure OpenAI gagal dipanggil; jalankan python -m app.check")
    if r["bad"]: r["jawaban"] = f"Jawaban ditolak otomatis karena memuat angka di luar teks: {', '.join(r['bad'][:5])}."; r["poin"] = []
    return r
CTX = {1998: "krisis moneter Asia", 2009: "krisis keuangan global", 2015: "jatuhnya harga komoditas energi", 2020: "pandemi COVID-19 yang menekan permintaan listrik dan menggeser bauran", 2021: "pemulihan pascapandemi dan lonjakan harga gas serta batu bara", 2022: "krisis energi akibat perang Rusia-Ukraina yang melonjakkan harga bahan bakar"}
@app.get("/api/insights")
def insights(u=Depends(user)):
    q = quality_api(u); now = datetime.now(timezone.utc).year; cards = []
    with db.engine.connect() as c:
        an = c.execute(text("SELECT indicator,country,year,yoy FROM anomalies ORDER BY score DESC LIMIT 1")).first()
        nw = c.execute(text("SELECT title,source,url FROM news WHERE topic IN ('transisi','listrik','batubara') ORDER BY published DESC LIMIT 3")).all()
    if q and any(r["last"] for r in q):
        qq = [r for r in q if r["last"]]; o = max(qq, key=lambda r: now - r["last"]); avg = round(100 * sum(r["freshness"] for r in qq) / len(qq))
        cards.append(dict(tag="Kesegaran", headline=f"{o['label']}: data terakhir tahun {o['last']}, tertinggal {now - o['last']} tahun",
            body="Statistik energi tahunan lembaga internasional terbit dengan jeda 1 sampai 3 tahun karena menunggu laporan resmi tiap negara. Selama tahun terbaru belum terbit, dashboard memakai titik terakhir yang tersedia dan proyeksi mengisi kekosongan.",
            impact=f"Kesegaran indikator ini {round(o['freshness'] * 100)}%; rata-rata semua indikator {avg}%."))
        m = min(qq, key=lambda r: r["completeness"]); span = m["last"] - 1990 + 1
        cards.append(dict(tag="Kelengkapan", headline=f"{m['label']}: {m['n']} titik dari {span} tahun yang diharapkan",
            body="Indikator yang baru dikumpulkan, dihentikan, atau tidak dilaporkan tiap tahun membuat deret terputus. Model proyeksi butuh minimal 12 titik, sehingga deret pendek tidak diproyeksikan.",
            impact=f"Kelengkapan {round(m['completeness'] * 100)}%; validitas rata-rata {round(100 * sum(r['validity'] for r in qq) / len(qq))}%."))
    if an:
        lb = ingest.WB.get(an[0], an[0])
        cards.append(dict(tag="Anomali", headline=f"{lb}, {an[1]} tahun {an[2]}: perubahan tahunan {an[3]:+.1f} tidak biasa",
            body=(f"Bertepatan dengan {CTX[an[2]]}. " if an[2] in CTX else "Lonjakan ditandai Isolation Forest. ") + "Ini konteks historis, bukan kesimpulan kausal dari data.",
            impact="Anomali ditinjau manual dan tidak dihapus dari data."))
    cards.append(dict(tag="Berita", headline=nw[0][0] if nw else "Belum ada berita tersimpan", body="Sorotan terbaru seputar listrik, batu bara, dan transisi energi yang membentuk konteks data." if nw else "Buka halaman Data, klik Perbarui data, lalu lihat halaman Berita.",
        impact="", links=[dict(title=t, source=s, url=url) for t, s, url in nw]))
    return cards
@app.get("/api/health")
def health():
    try:
        with db.engine.connect() as c: c.execute(text("SELECT 1"))
        d = "ok"
    except Exception as e: d = type(e).__name__
    return {"status": "ok", "vercel": IS_V, "db": d}
@app.get("/api/cron/ingest")
def cron_ingest(authorization: str | None = Header(default=None)):
    secret = E.get("CRON_SECRET", "")
    if not secret or not authorization or not hmac.compare_digest(authorization.encode(), f"Bearer {secret}".encode()): raise HTTPException(401)
    _ingest(); return {"ok": True}
def _boot():
    db.init()
    with db.engine.begin() as c:
        row = c.execute(text("SELECT pw_hash FROM users WHERE username=:u"), {"u": E["ADMIN_USER"]}).first()
        if not row:
            c.execute(text("INSERT INTO users(username,pw_hash) VALUES(:u,:h)"), {"u": E["ADMIN_USER"], "h": PH.hash(E["ADMIN_PASSWORD"])})
        else:
            try: PH.verify(row[0], E["ADMIN_PASSWORD"])
            except Exception: c.execute(text("UPDATE users SET pw_hash=:h WHERE username=:u"), {"u": E["ADMIN_USER"], "h": PH.hash(E["ADMIN_PASSWORD"])})  # sinkron dengan .env
    def loop():
        while True:
            try: _ingest()
            except Exception: pass
            time.sleep(int(E.get("INGEST_INTERVAL_MIN", "360")) * 60)
    if not IS_V: threading.Thread(target=loop, daemon=True).start()  # serverless: pengambilan data lewat Vercel Cron
@app.on_event("startup")
def start():
    try: _boot()
    except Exception as e: print("startup gagal:", type(e).__name__, str(e)[:150])  # jangan menjatuhkan seluruh fungsi
_pub = os.path.join(os.path.dirname(__file__), "..", "public")
if os.path.isdir(_pub): app.mount("/", StaticFiles(directory=_pub, html=True), name="s")  # di Vercel, public/ dilayani CDN
