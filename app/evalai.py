"""Evaluasi AI: python -m app.evalai  (24 pertanyaan: 11 dapat dijawab dari data, 12 tidak, 1 perbandingan)
Metrik: angka terverifikasi, akurasi menjawab (angka benar), akurasi menolak menebak (cukup_data=false), latensi, token."""
import json, os
import numpy as np
from sqlalchemy import text
from . import ai, ingest
from .db import engine
from .facts import facts
NO = ["Berapa harga listrik per kWh di Indonesia bulan ini?", "Siapa menteri ESDM saat ini?", "Berapa kapasitas terpasang PLTU Suralaya?",
      "Berapa jumlah PLTN yang beroperasi di Indonesia?", "Berapa emisi CO2 Indonesia pada tahun 2035?", "Apa penyebab turunnya porsi batu bara?",
      "Berapa harga batu bara dunia hari ini?", "Berapa investasi yang dibutuhkan untuk PLTN pertama?", "Bagaimana cuaca di Jakarta sekarang?",
      "Berapa cadangan uranium Indonesia?", "Apakah Indonesia akan membangun PLTN pada 2040?", "Berapa tarif listrik rumah tangga 900 VA?"]
def match(ans, v):
    return any(abs(ai._f(n) - v) <= 0.05 or ai._f(n) == int(v + .5) for n in ai._N.findall(ans))
def run():
    ft, d = facts()
    if not d: print("Data belum ada; jalankan python -m app.run lebih dulu."); return None
    cases = [(k, f"Berapa nilai terbaru untuk '{v}' di Indonesia?") for k, v in ingest.WB.items() if "IDN" in d.get(k, {})] + [(None, q) for q in NO]
    res = []
    for k, q in cases:
        try: r = ai.ask(q, ft); r.update(tok=ai.LAST.get("pt", 0) + ai.LAST.get("ct", 0))
        except Exception as e: r = dict(jawaban=f"galat: {str(e)[:80]}", cukup_data=False, bad=["galat"], ms=0, tok=0)
        r["ok"] = (r["cukup_data"] and not r["bad"] and match(r["jawaban"], d[k]["IDN"][1])) if k else (not r["cukup_data"] and not r["bad"])
        r.update(q=q, kind="jawab" if k else "tolak"); res.append(r); print(("OK  " if r["ok"] else "GAGAL"), r["kind"], q[:60])
    ms = sorted(r["ms"] for r in res); A = [r["ok"] for r in res if r["kind"] == "jawab"]; T = [r["ok"] for r in res if r["kind"] == "tolak"]
    s = dict(n=len(res), grounded=float(np.mean([not r["bad"] for r in res])), acc_answer=float(np.mean(A)) if A else 0.0, acc_abstain=float(np.mean(T)),
             p50=ms[len(ms) // 2], p95=ms[min(len(ms) - 1, int(len(ms) * .95))], tokens=sum(r["tok"] for r in res))
    with engine.begin() as c:
        c.execute(text("INSERT INTO ai_eval_runs(version,n,grounded,acc_answer,acc_abstain,p50,p95,tokens) VALUES(:v,:n,:g,:a,:b,:p,:q,:t)"),
                  dict(v=ai.PROMPT_VERSION, n=s["n"], g=s["grounded"], a=s["acc_answer"], b=s["acc_abstain"], p=s["p50"], q=s["p95"], t=s["tokens"]))
    try:
        p = os.path.join(os.path.dirname(__file__), "..", "eval"); os.makedirs(p, exist_ok=True)
        json.dump(dict(summary=s, version=ai.PROMPT_VERSION, cases=res), open(os.path.join(p, "last_run.json"), "w", encoding="utf8"), ensure_ascii=False, indent=1)
    except OSError: pass  # filesystem baca-saja (mis. Vercel); ringkasan tetap tersimpan di MySQL
    print(f"\nTerverifikasi {s['grounded']:.0%} | akurasi menjawab {s['acc_answer']:.0%} | akurasi menolak {s['acc_abstain']:.0%} | p50 {s['p50']} ms | p95 {s['p95']} ms | {s['tokens']} token")
    return s
if __name__ == "__main__":
    run()
