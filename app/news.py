"""Berita relevan: NewsAPI (mancanegara, perlu NEWSAPI_KEY) dan GDELT (lokal, tanpa kunci). Hanya yang cocok topik platform yang disimpan."""
import hashlib, html, os, re
from datetime import datetime
from sqlalchemy import text
from . import ingest
from .db import engine
TOPICS = {"batubara": r"batu ?bara|pltu|coal", "nuklir": r"nuklir|pltn|nuclear|reaktor|reactor|\bSMR\b|uranium",
          "transisi": r"transisi energi|energy transition|terbarukan|renewable|pensiun dini|phase.?out|net zero|JETP", "listrik": r"listrik|\bPLN\b|electricity|power grid"}
_CUT = re.compile(r"\s*\[\+\d+ chars\]$")  # NewsAPI memotong isi dengan '[+1234 chars]'
def topic(t):
    for k, p in TOPICS.items():
        if re.search(p, t or "", re.I): return k
def _js(r):
    try: return r.json()
    except ValueError: raise RuntimeError((r.text or "respons bukan JSON")[:140].strip())
def _meta(page, p):
    m = re.search(r'<meta[^>]+(?:property|name)=["\']%s["\'][^>]+content=["\']([^"\']+)' % p, page, re.I)
    return html.unescape(m.group(1)).strip() if m else ""
def _save(rows):
    if rows:
        with engine.begin() as c:
            c.execute(text("REPLACE INTO news(id,title,url,source,scope,topic,published,summary,image) VALUES(:id,:t,:u,:s,:sc,:tp,:p,:sm,:im)"), rows)
def newsapi():
    k = os.environ.get("NEWSAPI_KEY", "").strip()
    if not k: ingest.log("newsapi", "everything", "", 0, "dilewati", "NEWSAPI_KEY belum diisi di .env"); return
    qs = ['Indonesia AND (coal OR nuclear OR "energy transition" OR PLN OR "power plant")', '"coal-to-nuclear" OR "small modular reactor" OR "coal phase-out" OR "energy transition"']
    rows, note = {}, ""
    try:
        for q in qs:
            j = ingest._req("GET", "https://newsapi.org/v2/everything", tries=2, headers={"X-Api-Key": k}, params={"q": q, "language": "en", "sortBy": "publishedAt", "pageSize": 40}).json()
            for a in j.get("articles", []):
                tp = topic(f"{a.get('title')} {a.get('description')}")
                if tp and a.get("url") and a.get("title"):
                    sm = ((a.get("description") or "") + " " + _CUT.sub("", a.get("content") or "")).strip()
                    rows[a["url"]] = dict(id=hashlib.sha1(a["url"].encode()).hexdigest()[:16], t=a["title"][:300], u=a["url"][:600], s=(a.get("source") or {}).get("name", "")[:80], sc="global", tp=tp,
                                          p=datetime.strptime(a["publishedAt"][:19], "%Y-%m-%dT%H:%M:%S"), sm=sm[:2000], im=(a.get("urlToImage") or "")[:600])
        _save(list(rows.values())); ingest.log("newsapi", "everything", "", len(rows), "ok")
    except Exception as e: ingest.log("newsapi", "everything", "", 0, "error", str(e))
_gd = [0.0]  # waktu panggilan GDELT terakhir (batas: 1 permintaan per 5 detik)
def gdelt():
    import time
    time.sleep(max(0, 6 - (time.time() - _gd[0]))); _gd[0] = time.time()
    q = '(PLTU OR PLTN OR "transisi energi" OR "energi terbarukan" OR "batu bara" OR "tenaga nuklir" OR ketenagalistrikan) sourcecountry:ID'
    try:
        arts = _js(ingest._req("GET", "https://api.gdeltproject.org/api/v2/doc/doc", tries=3, wait=6, params={"query": q, "mode": "artlist", "maxrecords": 60, "format": "json", "sort": "datedesc", "timespan": "7d"})).get("articles", [])
        with engine.connect() as c: have = {r[0] for r in c.execute(text("SELECT id FROM news")).all()}
        rows, fetched = [], 0
        for a in arts:
            tp, i = topic(a.get("title")), hashlib.sha1(a["url"].encode()).hexdigest()[:16]
            if not tp or i in have: continue
            sm = im = ""
            if fetched < (8 if os.environ.get("VERCEL") else 25):  # metadata pratinjau tautan (og:description) agar kartu berita informatif
                fetched += 1
                try: pg = ingest._req("GET", a["url"], tries=1, timeout=5).text[:200000]; sm, im = _meta(pg, "og:description"), _meta(pg, "og:image")
                except Exception: pass
            rows.append(dict(id=i, t=a["title"][:300], u=a["url"][:600], s=a.get("domain", "")[:80], sc="lokal", tp=tp, p=datetime.strptime(a["seendate"], "%Y%m%dT%H%M%SZ"), sm=sm[:2000], im=im[:600]))
        _save(rows); ingest.log("gdelt", "doc api", "", len(rows), "ok")
    except Exception as e: ingest.log("gdelt", "doc api", "", 0, "error", str(e))
def run(): newsapi(); gdelt()
