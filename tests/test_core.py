import numpy as np
from app import quality, ingest, ml, ai
def test_quality_sempurna():
    ys = list(range(1990, 2024)); assert quality.score(ys, [10.0] * len(ys), True, 2024)["score"] == 100
def test_quality_usang_dan_tidak_valid():
    q = quality.score([2000, 2001, 2002], [5, -1, 150], True, 2025); assert q["score"] < 50 and q["validity"] < 1
def test_parser_osm():
    assert ingest._mw("2x660 MW") == 1320 and ingest._mw("1.2 GW") == 1200 and ingest._mw("abc") is None
    assert ingest._yr("1994-05") == 1994 and ingest._yr(None) is None
def test_gempa_terdekat():
    rows = [dict(a=-6.2, o=106.8), dict(a=0.0, o=130.0)]; ingest._qcount(rows, np.array([[106.9, -6.3], [130.0, 5.0]]))
    assert [r["q"] for r in rows] == [1, 0]
def test_baseline_peramalan():
    assert list(ml.predict([1, 2, 3, 4], "naive", 2)) == [4, 4] and list(ml.predict([1, 2, 3, 4], "drift", 2)) == [5, 6]
    assert abs(ml.predict(list(range(12)), "trend", 1)[0] - 12) < 1e-6
def test_mlp_butuh_data_cukup():
    assert ml.fit_mlp([[1.0] * 12], 0) is None
def test_ai_menolak_angka_asing(monkeypatch):
    monkeypatch.setattr(ai, "_chat", lambda m, t=600: "naik 99 persen"); assert ai.narrate("Indonesia 12.5")[1] == ["99"]
    monkeypatch.setattr(ai, "_chat", lambda m, t=600: "sekitar 12,5 persen"); assert ai.narrate("Indonesia 12.5")[1] == []
def test_pembulatan_sah_angka_palsu_ditolak():
    assert ai.ungrounded("sekitar 13 persen", "Indonesia 12.5") == [] and ai.ungrounded("naik 99 persen", "Indonesia 12.5") == ["99"]
def test_ask_terstruktur(monkeypatch):
    monkeypatch.setattr(ai, "_chat", lambda m, t=600, json_mode=False: '```json\n{"jawaban":"Nilainya 12,5 persen","indikator":["X"],"cukup_data":true}\n```')
    r = ai.ask("Berapa?", "[X] A: Indonesia 12.5 (tahun 2022)"); assert r["cukup_data"] and r["bad"] == [] and r["indikator"] == ["X"]
def test_ask_angka_palsu(monkeypatch):
    monkeypatch.setattr(ai, "_chat", lambda m, t=600, json_mode=False: '{"jawaban":"Nilainya 77","cukup_data":true}')
    assert ai.ask("Berapa?", "[X] A: Indonesia 12.5")["bad"] == ["77"]
def test_pencocokan_evaluasi():
    from app import evalai; assert evalai.match("sekitar 12,5 persen", 12.5) and not evalai.match("sekitar 40", 12.5)
def test_wb_respons_error_tidak_crash():
    r, m = ingest._wb_rows([{"message": [{"id": "175", "key": "Invalid format", "value": "The indicator was not found."}]}], "X"); assert r == [] and "not found" in m
    r, m = ingest._wb_rows([{"page": 1}, [{"countryiso3code": "IDN", "date": "2020", "value": 5.5}, {"countryiso3code": "IDN", "date": "2019", "value": None}]], "X"); assert r == [("X", "IDN", 2020, 5.5)]
def test_klasifikasi_berita():
    from app import news
    assert news.topic("PLTU Suralaya dipensiunkan") == "batubara" and news.topic("Pemerintah kaji PLTN pertama") == "nuklir" and news.topic("Cuaca cerah di Jakarta") is None
def test_kotak_overpass_menutup_indonesia():
    assert min(t[0] for t in ingest.TILES) <= -11 and max(t[2] for t in ingest.TILES) >= 6 and min(t[1] for t in ingest.TILES) <= 95 and max(t[3] for t in ingest.TILES) >= 141
def test_pemotong_konten_newsapi():
    from app import news; assert news._CUT.sub("", "Isi terpotong [+1234 chars]") == "Isi terpotong"
def test_user_agent_beridentitas():
    from app import config; assert "repower-atlas" in config.UA["User-Agent"] and "kontak" in config.UA["User-Agent"]
def test_tile_berpindah_mirror(monkeypatch):
    calls = []
    def fake(method, url, **kw):
        calls.append(url)
        if len(calls) == 1: raise RuntimeError("timeout")
        class R:
            def json(self): return {"elements": [{"type": "way", "id": 1}]}
        return R()
    monkeypatch.setattr(ingest, "_req", fake)
    assert ingest._tile(-11, 94, -4, 106) == [{"type": "way", "id": 1}] and len(calls) == 2 and calls[0] != calls[1]
def test_req_menyertakan_pesan_error_layanan(monkeypatch):
    class R:
        ok, status_code, text = False, 401, '{"status":"error","code":"apiKeyInvalid"}'
    monkeypatch.setattr(ingest.requests, "request", lambda *a, **k: R())
    try: ingest._req("GET", "https://x.test", tries=3)
    except RuntimeError as e: assert "apiKeyInvalid" in str(e)
    else: raise AssertionError("harus gagal")
def test_titik_masuk_vercel_mengekspos_app():
    import importlib; from app import main as m; assert importlib.import_module("main").app is m.app
def test_health_dan_cron_butuh_rahasia(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main as m
    monkeypatch.setenv("CRON_SECRET", "rahasia"); monkeypatch.setattr(m, "_ingest", lambda: None); c = TestClient(m.app)
    assert c.get("/api/health").json()["status"] == "ok"
    assert c.get("/api/cron/ingest").status_code == 401 and c.get("/api/cron/ingest", headers={"authorization": "Bearer salah"}).status_code == 401
    assert c.get("/api/cron/ingest", headers={"authorization": "Bearer rahasia"}).status_code == 200
