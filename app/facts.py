from sqlalchemy import text
from . import ingest
from .db import engine
def facts():
    """Fakta terbaru Indonesia dan dunia dari database -> (teks, dict). Satu-satunya konteks yang boleh dipakai AI."""
    with engine.connect() as c:
        rows = c.execute(text("SELECT s.indicator,s.country,s.year,s.value FROM series s JOIN (SELECT indicator,country,MAX(year) y FROM series WHERE country IN ('IDN','WLD') GROUP BY indicator,country) m ON s.indicator=m.indicator AND s.country=m.country AND s.year=m.y")).all()
    d = {}
    for i, co, y, v in rows: d.setdefault(i, {})[co] = (y, v)
    L = []
    for ind, label in ingest.WB.items():
        a, w = d.get(ind, {}).get("IDN"), d.get(ind, {}).get("WLD")
        if a: L.append(f"[{ind}] {label}: Indonesia {a[1]:.1f} (tahun {a[0]})" + (f"; dunia {w[1]:.1f} (tahun {w[0]})" if w else ""))
    return "\n".join(L), d
