import os, re, json, time, requests
from urllib.parse import urlparse
PROMPT_VERSION = "v1"  # naikkan setiap mengubah prompt; tercatat di ai_log dan ai_eval_runs
SYS_NARASI = "Anda analis energi. Tulis analisis 2 paragraf singkat berbahasa Indonesia HANYA dari fakta yang diberikan. Jangan menambah angka, tahun, atau klaim yang tidak ada di fakta. Sebut keterbatasan data."
SYS_TANYA = ('Anda asisten analis data energi. Jawab pertanyaan HANYA dari FAKTA yang diberikan. Balas JSON valid dengan kunci: '
             '"jawaban" (string Indonesia, maksimal 3 kalimat), "indikator" (daftar kode indikator dalam kurung siku yang dipakai), '
             '"cukup_data" (true jika fakta cukup untuk menjawab, false jika tidak). Jika fakta tidak cukup, isi cukup_data=false dan jelaskan apa yang tidak tersedia; jangan menebak atau menambah angka.')
SYS_BERITA = ('Anda editor analis energi. Gunakan HANYA teks berita yang diberikan (judul dan ringkasan yang tersedia, bukan teks penuh). Balas JSON valid dengan kunci: "jawaban" (string Indonesia, maksimal 4 kalimat), '
              '"poin" (daftar 2 sampai 4 poin kunci), "kaitan" (satu kalimat kaitan dengan sektor energi Indonesia hanya jika didukung teks, selain itu string kosong), "cukup_teks" (true jika teks cukup untuk menjawab). '
              'Jika diminta hal yang tidak ada di teks, isi cukup_teks=false dan katakan tidak tersedia; jangan menambah angka atau fakta.')
LAST = {}
def enabled(): return all(os.environ.get(k) for k in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_KEY", "AZURE_OPENAI_DEPLOYMENT"))
def _host():  # hanya skema+host; path seperti /openai/v1 yang ikut tersalin dari portal diabaikan
    return f"https://{urlparse(os.environ['AZURE_OPENAI_ENDPOINT'].strip().strip(chr(34) + chr(39))).netloc}"
def _chat(msgs, max_tokens=600, json_mode=False):
    e = os.environ; want = (e.get("AZURE_OPENAI_API_VERSION") or "").strip()
    body = {"messages": msgs, "max_completion_tokens": max_tokens, "temperature": 0.2}
    if json_mode: body["response_format"] = {"type": "json_object"}
    t0 = time.time()
    for v in dict.fromkeys([want, "2024-10-21"]):
        if not v: continue
        r = requests.post(f"{_host()}/openai/deployments/{e['AZURE_OPENAI_DEPLOYMENT'].strip()}/chat/completions?api-version={v}",
                          headers={"api-key": e["AZURE_OPENAI_KEY"].strip()}, json=body, timeout=60)
        if r.ok:
            j = r.json(); u = j.get("usage") or {}
            LAST.update(ms=int((time.time() - t0) * 1000), pt=u.get("prompt_tokens", 0), ct=u.get("completion_tokens", 0))
            return j["choices"][0]["message"]["content"]
        if r.status_code != 404: break
    raise RuntimeError(f"Azure HTTP {r.status_code}: {r.text[:200]}")
_N = re.compile(r"\d+(?:[.,]\d+)?")
def _f(s): return float(s.replace(",", "."))
def ungrounded(txt, ctx):
    """Angka di txt yang tidak ada di ctx (pembulatan ke bilangan bulat terdekat dianggap sah)."""
    ok = [_f(n) for n in _N.findall(ctx)]
    return [n for n in _N.findall(txt) if not any(abs(_f(n) - f) < 1e-9 or _f(n) == int(f + .5) for f in ok)]
def _log(kind, ok, bad=()):
    if os.environ.get("PYTEST_CURRENT_TEST"): return
    try:
        from sqlalchemy import text
        from .db import engine
        with engine.begin() as c:
            c.execute(text("INSERT INTO ai_log(kind,version,ms,pt,ct,ok,bad) VALUES(:k,:v,:m,:p,:c,:o,:b)"),
                      dict(k=kind, v=PROMPT_VERSION, m=LAST.get("ms", 0), p=LAST.get("pt", 0), c=LAST.get("ct", 0), o=int(ok), b=",".join(bad)[:120]))
    except Exception: pass
def narrate(facts):
    """Narasi dari LLM; semua angka di keluarannya harus ada di fakta, jika tidak ditolak."""
    txt = _chat([{"role": "system", "content": SYS_NARASI}, {"role": "user", "content": facts}])
    bad = ungrounded(txt, facts); _log("narasi", not bad, bad); return txt, bad
def _json(t):
    t = re.sub(r"^```(?:json)?|```$", "", t.strip(), flags=re.M).strip()
    try: return json.loads(t)
    except Exception:
        m = re.search(r"\{.*\}", t, re.S); return json.loads(m.group(0)) if m else {}
def review(item, q=""):
    task = q or "Ringkas berita ini dan jelaskan kaitannya dengan sektor energi."
    try: j = _json(_chat([{"role": "system", "content": SYS_BERITA}, {"role": "user", "content": f"BERITA:\n{item}\n\nPERMINTAAN: {task}"}], 500, True))
    except Exception: j = {}
    poin = [str(x)[:200] for x in j["poin"]][:4] if isinstance(j.get("poin"), list) else []
    ans, kaitan = str(j.get("jawaban", ""))[:700], str(j.get("kaitan", ""))[:300]; bad = ungrounded(" ".join([ans, kaitan] + poin), item + " " + task)
    _log("berita", bool(ans) and not bad, bad)
    return dict(jawaban=ans, poin=poin, kaitan=kaitan, cukup_teks=bool(j.get("cukup_teks")), bad=bad, ms=LAST.get("ms", 0), version=PROMPT_VERSION)
def ask(q, facts):
    raw = _chat([{"role": "system", "content": SYS_TANYA}, {"role": "user", "content": f"FAKTA:\n{facts}\n\nPERTANYAAN: {q}"}], 400, True)
    try: j = _json(raw)
    except Exception: j = {}
    ans = str(j.get("jawaban", ""))[:600]; bad = ungrounded(ans, facts + " " + q)
    ind = j.get("indikator"); ind = [str(x) for x in ind][:6] if isinstance(ind, list) else []
    _log("tanya", bool(ans) and not bad, bad)
    return dict(jawaban=ans, indikator=ind, cukup_data=bool(j.get("cukup_data")), bad=bad, ms=LAST.get("ms", 0), version=PROMPT_VERSION)
