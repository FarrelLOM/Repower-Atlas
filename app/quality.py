"""Skor kualitas data per indikator: 40% kelengkapan, 30% kesegaran, 30% validitas."""
from datetime import datetime
def score(years, vals, is_pct, now=None, start=1990):
    now = now or datetime.now().year; ys = sorted(set(years))
    if not ys: return dict(score=0, completeness=0.0, freshness=0.0, validity=0.0, n=0, last=None)
    comp = min(1.0, len(ys) / (ys[-1] - start + 1))
    fresh = max(0.0, 1 - max(0, now - ys[-1] - 1) / 6)
    bad = sum(1 for v in vals if v is None or v != v or v < 0 or (is_pct and v > 100))
    valid = 1 - bad / len(vals)
    return dict(score=round(100 * (.4 * comp + .3 * fresh + .3 * valid)), completeness=round(comp, 3), freshness=round(fresh, 3), validity=round(valid, 3), n=len(ys), last=ys[-1])
