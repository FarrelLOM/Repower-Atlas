"""Latih model: python -m app.ml
Kandidat per deret: naif, drift, tren linear, dan MLP global (satu jaringan saraf kecil untuk semua deret/negara).
Dipilih lewat backtest rolling-origin 5 langkah; hasilnya jujur, MLP hanya dipakai jika mengalahkan yang lain.
Juga mendeteksi anomali lonjakan tahunan dengan Isolation Forest."""
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.neural_network import MLPRegressor
from sqlalchemy import text
from .db import engine
H, LAG = 3, 8
def predict(y, kind, h=1):
    y = np.asarray(y, float); n = len(y)
    if kind == "naive": return np.repeat(y[-1], h)
    if kind == "drift": return y[-1] + (y[-1] - y[0]) / (n - 1) * np.arange(1, h + 1)
    w = min(10, n); b = np.polyfit(np.arange(w), y[-w:], 1)
    return np.polyval(b, np.arange(w, w + h))
def fit_mlp(series, cut):
    X, Y = [], []
    for ys in series:
        if len(ys) > LAG + cut + 2:
            for t in range(LAG, len(ys) - cut):
                w = np.array(ys[t - LAG:t]); m, s = w.mean(), w.std() + 1e-6
                X.append((w - m) / s); Y.append((ys[t] - m) / s)
    if len(X) < 200: return None
    return MLPRegressor((32, 16), max_iter=600, early_stopping=True, random_state=0).fit(np.array(X), np.array(Y))
def mlp_pred(m, ys, h=1):
    ys, out = list(ys), []
    for _ in range(h):
        w = np.array(ys[-LAG:]); mu, s = w.mean(), w.std() + 1e-6
        out.append(float(m.predict(((w - mu) / s).reshape(1, -1))[0] * s + mu)); ys.append(out[-1])
    return np.array(out)
def anomalies(c, d):
    c.execute(text("DELETE FROM anomalies")); by = {}
    for (i, co), p in d.items():
        dy = np.diff([v for _, v in p]); s = dy.std()
        if s == 0: continue
        for (y, _), raw in zip(p[1:], dy): by.setdefault(i, []).append((co, y, float(raw / s), float(raw)))
    for i, L in by.items():
        if len(L) < 50: continue
        X = np.array([[z] for _, _, z, _ in L]); m = IsolationForest(contamination=0.02, random_state=0).fit(X)
        for (co, y, z, raw), s, f in zip(L, -m.score_samples(X), m.predict(X)):
            if f == -1: c.execute(text("INSERT INTO anomalies VALUES(:i,:c,:y,:d,:s)"), dict(i=i, c=co, y=y, d=raw, s=float(s)))
def train():
    with engine.begin() as c:
        rows = c.execute(text("SELECT indicator,country,year,value FROM series ORDER BY year")).all()
        d = {}
        for i, co, y, v in rows: d.setdefault((i, co), []).append((y, v))
        d = {k: v for k, v in d.items() if len(v) >= 12}
        allys = [[v for _, v in p] for p in d.values()]
        mc, mf = fit_mlp(allys, 5), fit_mlp(allys, 0)
        print(f"{len(d)} deret waktu; MLP global: {'dilatih' if mc else 'dilewati (data kurang)'}")
        for (i, co), p in d.items():
            ys = [v for _, v in p]; n = len(ys)
            err = {k: [] for k in ("naive", "drift", "trend")}
            if mc and mf and n >= LAG + 6: err["mlp"] = []
            for t in range(n - 5, n):
                for k in err: err[k].append((mlp_pred(mc, ys[:t])[0] if k == "mlp" else predict(ys[:t], k)[0]) - ys[t])
            mae = {k: float(np.mean(np.abs(v))) for k, v in err.items()}; best = min(mae, key=mae.get)
            rmse = float(np.sqrt(np.mean(np.square(err[best])))); y0 = p[-1][0]
            c.execute(text("DELETE FROM forecasts WHERE indicator=:i AND country=:c"), dict(i=i, c=co))
            for k, f in enumerate(mlp_pred(mf, ys, H) if best == "mlp" else predict(ys, best, H), 1):
                w = 1.96 * rmse * k ** 0.5
                c.execute(text("INSERT INTO forecasts VALUES(:i,:c,:y,:f,:lo,:hi,:m)"), dict(i=i, c=co, y=y0 + k, f=float(f), lo=float(f - w), hi=float(f + w), m=best))
            c.execute(text("REPLACE INTO model_cards VALUES(:i,:c,:m,:a,:b,5,NOW())"), dict(i=i, c=co, m=best, a=mae["naive"], b=mae[best]))
            if co == "IDN": print(f"{i}: terbaik={best} MAE={mae[best]:.3f} (naif {mae['naive']:.3f}" + (f", mlp {mae['mlp']:.3f})" if "mlp" in mae else ")"))
        anomalies(c, d)
    print("selesai")
if __name__ == "__main__":
    train()
