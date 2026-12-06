"""Uji semua kredensial: python -m app.check
Tiap pemeriksaan berdiri sendiri (satu gagal tidak menghentikan yang lain). Untuk Azure OpenAI, tes mencoba
beberapa bentuk permintaan dan menampilkan pesan error ASLI dari Azure beserta saran."""
import os, time
from urllib.parse import urlparse
import requests
from . import config as C

def row(n, ok, note=""): print(f"[{'OK' if ok else 'GAGAL'}] {n} {note}".rstrip())

def _err(r):
    """(kode, pesan) dari badan error Azure; formatnya bisa {"error":{...}} atau {"statusCode":..,"message":..}."""
    try:
        j = r.json(); e = j.get("error") if isinstance(j, dict) else None
        if isinstance(e, dict): return str(e.get("code") or ""), str(e.get("message") or "")[:220]
        return "", str(j.get("message") if isinstance(j, dict) else j)[:220]
    except Exception:
        return "", (r.text or "")[:220]

def azure():
    k3 = ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_KEY", "AZURE_OPENAI_DEPLOYMENT")
    e = {k: os.environ.get(k, "") for k in k3 + ("AZURE_OPENAI_API_VERSION",)}
    if not any(e.values()): return row("Azure OpenAI (opsional)", True, "belum diisi")
    miss = [k for k in k3 if not e[k].strip()]
    if miss: return row("Azure OpenAI", False, "belum diisi: " + ", ".join(miss))
    warn = [f"{k} mengandung spasi, tanda kutip, atau <>; hapus karakter itu di .env" for k, v in e.items() if v != v.strip() or any(c in v for c in "\"'<> ")]
    u = urlparse(e["AZURE_OPENAI_ENDPOINT"].strip().strip("\"'"))
    if u.scheme != "https" or not u.netloc:
        return row("Azure OpenAI", False, "AZURE_OPENAI_ENDPOINT harus berbentuk https://NAMA-RESOURCE.openai.azure.com")
    host = f"https://{u.netloc}"
    if u.path.strip("/"): warn.append(f"endpoint berisi path ({u.path}); isi .env hanya dengan {host}")
    key, dep = e["AZURE_OPENAI_KEY"].strip(), e["AZURE_OPENAI_DEPLOYMENT"].strip()
    ver = e["AZURE_OPENAI_API_VERSION"].strip() or "2024-06-01"
    print(f"    host={host} deployment={dep} api-version={ver} panjang key={len(key)} (huruf/angka saja: {'ya' if key.isalnum() else 'tidak'})")
    cl = lambda v: f"{host}/openai/deployments/{dep}/chat/completions?api-version={v}"
    V = [("klasik+max_tokens (seperti app saat ini)", cl(ver), "max_tokens"), ("klasik+max_completion_tokens", cl(ver), "max_completion_tokens"),
         ("klasik api 2024-10-21", cl("2024-10-21"), "max_completion_tokens"), ("klasik api 2025-04-01-preview", cl("2025-04-01-preview"), "max_completion_tokens"),
         ("v1", f"{host}/openai/v1/chat/completions", "max_completion_tokens")]
    seen, good = [], None
    for name, url, tok in V:
        b = {"messages": [{"role": "user", "content": "Balas: ok"}], tok: 32}
        if name == "v1": b["model"] = dep
        try: r = requests.post(url, headers={"api-key": key}, json=b, timeout=45)
        except requests.RequestException as ex:
            row(f"Azure {name}", False, f"tidak terhubung ke host: {str(ex)[:120]}"); seen.append((0, "")); break
        if r.ok: row(f"Azure {name}", True, f"HTTP {r.status_code}"); good = (name, url, tok, b); break
        c, m = _err(r); row(f"Azure {name}", False, f"HTTP {r.status_code} {c}: {m}"); seen.append((r.status_code, c))
    for w in warn: print("    PERINGATAN:", w)
    if good:
        name, url, tok, b = good
        r = requests.post(url, headers={"api-key": key}, json={**b, "temperature": 0.2}, timeout=45)
        row("Azure temperature=0.2", r.ok, "" if r.ok else f"ditolak ({_err(r)[1][:90]}); model ini tidak mendukung temperature")
        if name.startswith("klasik api"):
            print(f"    CATATAN: kredensial BENAR. AZURE_OPENAI_API_VERSION di .env ({ver}) tidak dikenal Azure (itu mirip versi MODEL, bukan versi API). Ganti menjadi {name.split()[-1]}.")
        elif not name.startswith("klasik+max_tokens") or not r.ok:
            print(f"    CATATAN: kredensial BENAR, tetapi model ini butuh varian '{name}'" + ("" if r.ok else " tanpa temperature") + ". Pastikan app/ai.py versi terbaru.")
        return
    st, codes = {s for s, _ in seen}, {c for _, c in seen}
    if 0 in st: hint = "host tidak terjangkau: periksa ejaan endpoint, VPN/proxy, atau firewall kantor"
    elif 401 in st: hint = "key ditolak: salin Key 1 dari halaman Keys and Endpoint pada resource yang SAMA dengan Endpoint (key dan endpoint dari resource berbeda akan 401)"
    elif 403 in st: hint = "akses diblokir: cek Networking resource (Selected networks/IP Anda) dan apakah akses key dinonaktifkan"
    elif "DeploymentNotFound" in codes or 404 in st: hint = "AZURE_OPENAI_DEPLOYMENT harus NAMA deployment (kolom Deployment name), bukan nama model; deployment baru bisa butuh beberapa menit"
    elif 429 in st: hint = "kuota/rate limit deployment habis: naikkan TPM atau tunggu"
    else: hint = "baca pesan error di atas; kirim ke saya jika belum jelas"
    print("    SARAN:", hint)

MIR = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
def overpass():
    """Uji kueri kecil sungguhan di tiap mirror (halaman /api/status sering lambat saat server sibuk)."""
    ok = []
    for m in MIR:
        t0, n = time.time(), "Overpass " + m.split("/")[2]
        try:
            r = requests.post(m, data={"data": "[out:json][timeout:25];node(1);out;"}, headers=C.UA, timeout=45)
            row(n, r.ok, f"HTTP {r.status_code} ({time.time() - t0:.1f} dtk)"); ok.append(r.ok)
        except Exception as ex: row(n, False, f"{type(ex).__name__}: tidak merespons dalam 45 detik")
    if not any(ok): print("    SARAN: semua server Overpass sedang sibuk atau tidak terjangkau dari jaringan Anda. Biasanya sementara; pengambilan PLTU otomatis mencoba ulang dan berpindah mirror. Coba lagi nanti atau pakai jaringan lain.")
    elif not all(ok): print("    CATATAN: server yang gagal dilewati otomatis; pengambilan data memakai server yang berhasil.")
def main():
    p = C.problems(); row("Variabel .env", not p, "; ".join(p))
    try:
        from sqlalchemy import text
        from . import db
        with db.engine.connect() as c: row("MySQL", True, c.execute(text("SELECT VERSION()")).scalar())
    except Exception as ex: row("MySQL", False, f"{type(ex).__name__}: {str(ex)[:160]}")
    try:
        from . import media
        ok, code = media.ping(); row("Cloudinary", ok, f"HTTP {code}" + ("" if ok else " (cek cloud name, API key, API secret)"))
    except Exception as ex: row("Cloudinary", False, f"{type(ex).__name__}: {str(ex)[:160]}")
    azure()
    k = os.environ.get("NEWSAPI_KEY", "").strip()
    if k:
        try: r = requests.get("https://newsapi.org/v2/everything", params={"q": "energy", "pageSize": 1}, headers={"X-Api-Key": k}, timeout=20); j = r.json(); row("NewsAPI", r.ok, f"HTTP {r.status_code} {j.get('code', '')} {str(j.get('message', ''))[:100]}")
        except Exception as ex: row("NewsAPI", False, str(ex)[:120])
    for n, u in (("World Bank", "https://api.worldbank.org/v2/country/IDN?format=json"), ("USGS", "https://earthquake.usgs.gov/fdsnws/event/1/version"), ("GDELT", "https://api.gdeltproject.org/api/v2/doc/doc?query=energi&mode=artlist&maxrecords=1&format=json")):
        try:
            r = requests.get(u, headers=C.UA, timeout=20)
            for _ in range(2):  # 429 = batas laju (GDELT: 1 permintaan per 5 detik); coba lagi setelah jeda
                if r.status_code != 429: break
                time.sleep(7); r = requests.get(u, headers=C.UA, timeout=20)
            row(n, r.ok, f"HTTP {r.status_code}" + (" (batas laju; layanan terjangkau, coba lagi nanti)" if r.status_code == 429 else ""))
        except Exception as ex: row(n, False, f"{type(ex).__name__}: {str(ex)[:120]}")
    overpass()

if __name__ == "__main__":
    main()
