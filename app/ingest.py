import hashlib, re, time, requests
import numpy as np
from datetime import datetime, timezone
from sqlalchemy import text
from .db import engine
WB = {"EG.ELC.COAL.ZS": "Listrik dari batu bara (%)", "EG.ELC.NUCL.ZS": "Listrik dari nuklir (%)",
      "EG.ELC.RNWX.ZS": "Listrik EBT non-hidro (%)", "EG.USE.ELEC.KH.PC": "Konsumsi listrik per kapita (kWh)",
      "EG.ELC.NGAS.ZS": "Listrik dari gas alam (%)", "EG.ELC.PETR.ZS": "Listrik dari minyak (%)", "EG.ELC.HYRO.ZS": "Listrik dari hidro (%)",
      "EG.ELC.ACCS.ZS": "Akses listrik (% populasi)", "EG.FEC.RNEW.ZS": "EBT dalam konsumsi energi final (%)",
      "EN.ATM.CO2E.PC": "Emisi CO2 per kapita (ton)", "NY.GDP.PCAP.CD": "PDB per kapita (US$)"}
COUNTRIES = ["IDN", "WLD", "CHN", "IND", "VNM", "THA", "MYS", "PHL", "JPN", "KOR", "USA"]  # Indonesia, dunia, dan pembanding Asia
from .config import UA
def log(src, url, h, n, st, note=""):
    with engine.begin() as c:
        c.execute(text("INSERT INTO ingest_log(source,url,sha256,rows_ok,status,note) VALUES(:s,:u,:h,:n,:st,:no)"),
                  dict(s=src, u=url[:512], h=h, n=n, st=st, no=note[:255]))
def _req(method, url, tries=3, wait=4, **kw):
    """HTTP dengan retry dan backoff untuk 5xx/429/jaringan; header dari kw digabung dengan UA."""
    t, h, err = kw.pop("timeout", 60), {**UA, **kw.pop("headers", {})}, "gagal"
    for i in range(tries):
        try:
            r = requests.request(method, url, headers=h, timeout=t, **kw)
            if r.ok: return r
            err = f"HTTP {r.status_code}: {r.text[:140]}"  # sertakan pesan error layanan (mis. kode NewsAPI)
            if r.status_code < 500 and r.status_code != 429: break
        except requests.RequestException as e: err = str(e)[:100]
        if i < tries - 1: time.sleep(wait * (i + 1))
    raise RuntimeError(err)
ALT = {"EN.ATM.CO2E.PC": ["EN.GHG.CO2.PC.CE.AR5", "EN.ATM.CO2E.PC"]}  # indikator yang diarsipkan/diganti World Bank
def _wb_rows(j, ind):
    """(baris, pesan). Respons error World Bank berupa list satu elemen berisi 'message'."""
    if not isinstance(j, list) or len(j) < 2 or not j[1]:
        m = j[0].get("message") if isinstance(j, list) and j and isinstance(j[0], dict) else None
        return [], str(m[0].get("value") if isinstance(m, list) and m else m or "respons kosong")[:150]
    return [(ind, d["countryiso3code"], int(d["date"]), float(d["value"])) for d in j[1] if d.get("value") is not None and d.get("countryiso3code") in COUNTRIES], ""
def worldbank():
    for ind in WB:
        msg = ""
        for code in ALT.get(ind, [ind]):
            url = f'https://api.worldbank.org/v2/country/{";".join(COUNTRIES)}/indicator/{code}?format=json&per_page=2000&date=1990:2030'
            try:
                r = _req("GET", url); h = hashlib.sha256(r.content).hexdigest(); rows, msg = _wb_rows(r.json(), ind)
                if rows:
                    with engine.begin() as c:
                        c.execute(text("REPLACE INTO series(indicator,country,year,value,src_hash) VALUES(:i,:c,:y,:v,:h)"), [dict(i=a, c=b, y=y, v=v, h=h) for a, b, y, v in rows])
                    log("worldbank", url, h, len(rows), "ok", "" if code == ind else f"memakai kode {code}"); break
            except Exception as e: msg = str(e)
        else: log("worldbank", url, "", 0, "error", f"{ind}: {msg}")
def quakes():
    url = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_month.geojson"
    try:
        r = requests.get(url, headers=UA, timeout=30); r.raise_for_status()
        h = hashlib.sha256(r.content).hexdigest(); rows = []
        for f in r.json()["features"]:
            lon, lat = f["geometry"]["coordinates"][:2]
            if -11 <= lat <= 6 and 95 <= lon <= 141:
                p = f["properties"]
                rows.append(dict(i=f["id"], m=p["mag"], p=(p["place"] or "")[:255], a=lat, o=lon,
                                 t=datetime.fromtimestamp(p["time"] / 1000, timezone.utc).replace(tzinfo=None)))
        if rows:
            with engine.begin() as c:
                c.execute(text("REPLACE INTO quakes(id,mag,place,lat,lon,t) VALUES(:i,:m,:p,:a,:o,:t)"), rows)
        log("usgs", url, h, len(rows), "ok")
    except Exception as e:
        log("usgs", url, "", 0, "error", str(e))
def _mw(s):
    m = re.match(r"\s*(?:(\d+)\s*[xX*]\s*)?([\d.]+)\s*(GW|MW|kW|W)?", s or "", re.I)
    if not m: return None
    try: v = float(m.group(2)) * int(m.group(1) or 1) * {"GW": 1000, "MW": 1, "KW": .001, "W": 1e-6}[(m.group(3) or "W").upper()]
    except ValueError: return None
    return round(v, 1) if v > 0 else None
def _yr(s):
    m = re.match(r"\D*(\d{4})", s or ""); y = int(m.group(1)) if m else 0
    return y if 1850 <= y <= 2100 else None
def _qcount(rows, ev):
    """Jumlah gempa M>=5 dalam radius 100 km tiap PLTU. ev = array [[lon, lat], ...]"""
    la, lo = np.radians(ev[:, 1]), np.radians(ev[:, 0])
    for x in rows:
        p, q = np.radians(x["a"]), np.radians(x["o"])
        d = 12742 * np.arcsin(np.sqrt(np.sin((la - p) / 2) ** 2 + np.cos(p) * np.cos(la) * np.sin((lo - q) / 2) ** 2))
        x["q"] = int((d < 100).sum())
def _recent(src, days):
    with engine.connect() as c:
        return c.execute(text(f"SELECT 1 FROM ingest_log WHERE source=:s AND status='ok' AND at>NOW()-INTERVAL {int(days)} DAY LIMIT 1"), {"s": src}).first()
MIRRORS = ["https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter", "https://overpass-api.de/api/interpreter"]  # urutan berubah otomatis: mirror yang berhasil dipindah ke depan
TILES = [(la, lo, la + 7, lo + 12) for la in (-11, -4, 3) for lo in (94, 106, 118, 130)]  # kotak kecil agar tidak timeout/502
def _tile(s, w, n, e):
    q = f'[out:json][timeout:60];(nwr["power"="plant"]["plant:source"="coal"]({s},{w},{n},{e});nwr["power"="plant"]["name"~"PLTU|Coal|Batubara",i]({s},{w},{n},{e}););out center tags;'
    for _ in range(2):  # dua putaran: pindah mirror segera saat gagal, jeda sebentar sebelum putaran kedua
        for m in MIRRORS:
            try:
                els = _req("POST", m, tries=1, data={"data": q}, timeout=70).json()["elements"]
                MIRRORS.insert(0, MIRRORS.pop(MIRRORS.index(m))); return els
            except Exception: continue
        time.sleep(8)
    raise RuntimeError("semua mirror gagal")
def _wikidata():
    q = 'SELECT ?i ?l ?c ?cap ?inc WHERE{?i wdt:P31/wdt:P279* wd:Q159719;wdt:P17 wd:Q252;wdt:P625 ?c;rdfs:label ?l.FILTER(LANG(?l) IN("id","en"))FILTER(REGEX(?l,"PLTU|coal|batu ?bara","i"))OPTIONAL{?i wdt:P2109 ?cap}OPTIONAL{?i wdt:P571 ?inc}}'
    out = {}
    for b in _req("GET", "https://query.wikidata.org/sparql", params={"query": q, "format": "json"}).json()["results"]["bindings"]:
        m = re.match(r"Point\(([-\d.]+) ([-\d.]+)\)", b["c"]["value"])
        if m: i = b["i"]["value"].rsplit("/", 1)[-1]; out[i] = dict(i=i, n=b["l"]["value"][:160], a=float(m.group(2)), o=float(m.group(1)), m=_mw(b["cap"]["value"] + " MW") if "cap" in b else None, y=_yr(b["inc"]["value"]) if "inc" in b else None, e=None, q=None)
    return out
def plants():
    if _recent("overpass", 7): return
    log("overpass", MIRRORS[0], "", 0, "berjalan", f"memproses {len(TILES)} kotak peta, beberapa menit")
    rows, bad = {}, []
    for t in TILES:
        try:
            for e in _tile(*t):
                c, g = e.get("center") or e, e.get("tags", {}); i = e["type"][0] + str(e["id"])
                if "lat" in c: rows[i] = dict(i=i, n=(g.get("name") or "PLTU tanpa nama")[:160], a=c["lat"], o=c["lon"], m=_mw(g.get("plant:output:electricity")), y=_yr(g.get("start_date")), e=None, q=None)
        except Exception: bad.append(f"{t[0]},{t[1]}")
        time.sleep(1.5)
    n_osm = len(rows)
    try:
        near = {(round(r["a"], 2), round(r["o"], 2)) for r in rows.values()}
        for i, r in _wikidata().items():
            if (round(r["a"], 2), round(r["o"], 2)) not in near: rows[i] = r
        log("wikidata", "sparql", "", len(rows) - n_osm, "ok")
    except Exception as ex: log("wikidata", "sparql", "", 0, "error", str(ex))
    log("overpass", MIRRORS[0], "", n_osm, ("ok" if not bad else "partial") if n_osm else "error", f"kotak gagal: {'; '.join(bad)}" if bad else "")
    rows = list(rows.values())
    if not rows: return
    try:
        for k in range(0, len(rows), 100):
            b = rows[k:k + 100]
            r = _req("GET", "https://api.open-meteo.com/v1/elevation", params={"latitude": ",".join(f"{x['a']:.4f}" for x in b), "longitude": ",".join(f"{x['o']:.4f}" for x in b)}, timeout=30)
            for x, v in zip(b, r.json()["elevation"]): x["e"] = v
        log("open-meteo", "elevation", "", len(rows), "ok")
    except Exception as ex: log("open-meteo", "elevation", "", 0, "error", str(ex))
    try:
        u = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&minmagnitude=5&minlatitude=-11&maxlatitude=6&minlongitude=95&maxlongitude=141"
             f"&starttime={datetime.now(timezone.utc).year - 10}-01-01")
        r = _req("GET", u, timeout=90); ev = np.array([f["geometry"]["coordinates"][:2] for f in r.json()["features"]], float)
        if len(ev): _qcount(rows, ev)
        log("usgs-history", u[:200], hashlib.sha256(r.content).hexdigest(), len(ev), "ok")
    except Exception as ex: log("usgs-history", "fdsnws", "", 0, "error", str(ex))
    with engine.begin() as c:
        c.execute(text("REPLACE INTO plants(id,name,lat,lon,mw,start_year,elev,quake_n) VALUES(:i,:n,:a,:o,:m,:y,:e,:q)"), rows)
def run_all():  # sumber cepat; plants() yang lambat dijalankan terpisah agar tidak menahan berita
    worldbank(); quakes()
