import os
from urllib.parse import quote_plus
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
load_dotenv()
E = os.environ
engine = create_engine(
    f"mysql+pymysql://{E['DB_USER']}:{quote_plus(E['DB_PASSWORD'])}@{E['DB_HOST']}:{E.get('DB_PORT','3306')}/{E['DB_NAME']}?charset=utf8mb4",
    pool_size=1 if E.get("VERCEL") else 10, max_overflow=2 if E.get("VERCEL") else 20, pool_pre_ping=True, pool_recycle=300 if E.get("VERCEL") else 1800,
    connect_args=({"ssl": {"ca": __import__("certifi").where()}} if (E.get("DB_SSL") or "").lower() in ("1", "true", "yes") else {}))
DDL = [
 "CREATE TABLE IF NOT EXISTS users(id INT AUTO_INCREMENT PRIMARY KEY, username VARCHAR(64) UNIQUE, pw_hash VARCHAR(255))",
 "CREATE TABLE IF NOT EXISTS series(indicator VARCHAR(32), country VARCHAR(8), year SMALLINT, value DOUBLE, src_hash CHAR(64), PRIMARY KEY(indicator,country,year))",
 "CREATE TABLE IF NOT EXISTS quakes(id VARCHAR(32) PRIMARY KEY, mag FLOAT, place VARCHAR(255), lat DOUBLE, lon DOUBLE, t DATETIME, INDEX(t))",
 "CREATE TABLE IF NOT EXISTS forecasts(indicator VARCHAR(32), country VARCHAR(8), year SMALLINT, yhat DOUBLE, lo DOUBLE, hi DOUBLE, model VARCHAR(16), PRIMARY KEY(indicator,country,year))",
 "CREATE TABLE IF NOT EXISTS model_cards(indicator VARCHAR(32), country VARCHAR(8), model VARCHAR(16), mae_naive DOUBLE, mae_model DOUBLE, n_test INT, trained_at DATETIME, PRIMARY KEY(indicator,country))",
 "CREATE TABLE IF NOT EXISTS ingest_log(id BIGINT AUTO_INCREMENT PRIMARY KEY, source VARCHAR(32), url VARCHAR(512), sha256 CHAR(64), rows_ok INT, status VARCHAR(16), note VARCHAR(255), at DATETIME DEFAULT CURRENT_TIMESTAMP, INDEX(at))",
 "CREATE TABLE IF NOT EXISTS media(id INT AUTO_INCREMENT PRIMARY KEY, url VARCHAR(512), public_id VARCHAR(255), bytes INT, mime VARCHAR(32), name VARCHAR(160), at DATETIME DEFAULT CURRENT_TIMESTAMP)",
 "CREATE TABLE IF NOT EXISTS plants(id VARCHAR(24) PRIMARY KEY, name VARCHAR(160), lat DOUBLE, lon DOUBLE, mw FLOAT NULL, start_year SMALLINT NULL, elev FLOAT NULL, quake_n INT NULL)",
 "CREATE TABLE IF NOT EXISTS anomalies(indicator VARCHAR(32), country VARCHAR(8), year SMALLINT, yoy DOUBLE, score DOUBLE, PRIMARY KEY(indicator,country,year))",
 "CREATE TABLE IF NOT EXISTS ai_log(id BIGINT AUTO_INCREMENT PRIMARY KEY, at DATETIME DEFAULT CURRENT_TIMESTAMP, kind VARCHAR(16), version VARCHAR(8), ms INT, pt INT, ct INT, ok TINYINT, bad VARCHAR(120), INDEX(at))",
 "CREATE TABLE IF NOT EXISTS ai_eval_runs(id INT AUTO_INCREMENT PRIMARY KEY, at DATETIME DEFAULT CURRENT_TIMESTAMP, version VARCHAR(8), n INT, grounded DOUBLE, acc_answer DOUBLE, acc_abstain DOUBLE, p50 INT, p95 INT, tokens INT)",
 "CREATE TABLE IF NOT EXISTS news(id CHAR(16) PRIMARY KEY, title VARCHAR(300), url VARCHAR(600), source VARCHAR(80), scope VARCHAR(8), topic VARCHAR(16), published DATETIME, summary TEXT, image VARCHAR(600), fetched DATETIME DEFAULT CURRENT_TIMESTAMP, INDEX(published))",
 "CREATE TABLE IF NOT EXISTS reports(id INT AUTO_INCREMENT PRIMARY KEY, at DATETIME DEFAULT CURRENT_TIMESTAMP, body MEDIUMBLOB, sha256 CHAR(64))",
]
def init():
    with engine.begin() as c:
        for s in DDL: c.execute(text(s))
    try:  # migrasi tabel media lama
        with engine.begin() as c: c.execute(text("ALTER TABLE media ADD COLUMN name VARCHAR(160)"))
    except Exception: pass
