# pipeline/load.py
import json, glob, pathlib
import psycopg2
from psycopg2.extras import Json, execute_values
from clean import parse_study

# ---- connection settings (change here only) ----
DB_HOST = "127.0.0.1"
DB_PORT = 5433          # use 5433 if you moved Docker to that port
DB_NAME = "postgres"
DB_USER = "postgres"
DB_PASS = "postgres"
# ------------------------------------------------

# works no matter which folder you run it from
RAW_DIR = pathlib.Path(__file__).resolve().parent.parent / "data" / "raw"

conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, dbname=DB_NAME,
                        user=DB_USER, password=DB_PASS)
cur = conn.cursor()

n_trials = n_chunks = 0
for path in sorted(glob.glob(str(RAW_DIR / "*.json"))):
    with open(path, encoding="utf-8") as f:
        studies = json.load(f)
    for s in studies:
        trial, locations, chunks = parse_study(s)
        if not trial["nct_id"]:
            continue
        cur.execute("""
            INSERT INTO trials (nct_id, title, status, summary, conditions, sex,
                                min_age_years, max_age_years, last_updated, raw_json)
            VALUES (%(nct_id)s, %(title)s, %(status)s, %(summary)s, %(conditions)s,
                    %(sex)s, %(min_age_years)s, %(max_age_years)s, %(last_updated)s, %(raw)s)
            ON CONFLICT (nct_id) DO UPDATE SET
                title=EXCLUDED.title, status=EXCLUDED.status, summary=EXCLUDED.summary,
                conditions=EXCLUDED.conditions, sex=EXCLUDED.sex,
                min_age_years=EXCLUDED.min_age_years, max_age_years=EXCLUDED.max_age_years,
                last_updated=EXCLUDED.last_updated, raw_json=EXCLUDED.raw_json
        """, {**trial, "raw": Json(s)})

        # replace children so re-runs never create duplicates
        cur.execute("DELETE FROM trial_locations WHERE nct_id=%s", (trial["nct_id"],))
        cur.execute("DELETE FROM trial_chunks WHERE nct_id=%s", (trial["nct_id"],))
        if locations:
            execute_values(cur,
                "INSERT INTO trial_locations (nct_id, facility, city, state, country, status, lat, lon) VALUES %s",
                [(trial["nct_id"], *l) for l in locations])
        if chunks:
            execute_values(cur,
                "INSERT INTO trial_chunks (nct_id, chunk_type, chunk_text) VALUES %s",
                [(trial["nct_id"], t, x) for t, x in chunks])
        n_trials += 1
        n_chunks += len(chunks)
    conn.commit()
    print(f"{path}: done")

print(f"Loaded {n_trials} trials, {n_chunks} chunks")
conn.close()