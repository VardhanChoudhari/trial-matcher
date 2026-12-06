# pipeline/load.py
import os, json, glob, pathlib
import psycopg2
from psycopg2.extras import Json, execute_values
from clean import parse_study

DB = dict(host=os.environ.get("DB_HOST", "127.0.0.1"),
          port=int(os.environ.get("DB_PORT", "5433")),
          dbname="postgres", user="postgres",
          password=os.environ.get("DB_PASSWORD", "postgres"))
RAW_DIR = pathlib.Path(__file__).resolve().parent.parent / "data" / "raw"


def load_studies(studies, conn):
    """Upsert studies. A trial whose last_updated date is unchanged is skipped.
    Changed trials get their chunks recreated with embedding = NULL (embedded later)."""
    cur = conn.cursor()
    cur.execute("SELECT nct_id, last_updated FROM trials")
    known = {n: (str(d) if d else None) for n, d in cur.fetchall()}
    stats = {"new": 0, "updated": 0, "skipped": 0}

    for s in studies:
        trial, locations, chunks = parse_study(s)
        nct = trial["nct_id"]
        if not nct:
            continue
        if nct in known and trial["last_updated"] and known[nct] == trial["last_updated"]:
            stats["skipped"] += 1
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

        cur.execute("DELETE FROM trial_locations WHERE nct_id=%s", (nct,))
        cur.execute("DELETE FROM trial_chunks WHERE nct_id=%s", (nct,))
        if locations:
            execute_values(cur,
                "INSERT INTO trial_locations (nct_id, facility, city, state, country, status, lat, lon) VALUES %s",
                [(nct, *l) for l in locations])
        if chunks:
            execute_values(cur,
                "INSERT INTO trial_chunks (nct_id, chunk_type, chunk_text) VALUES %s",
                [(nct, t, x) for t, x in chunks])

        stats["updated" if nct in known else "new"] += 1
        known[nct] = trial["last_updated"]   # duplicates later in the same run get skipped

    conn.commit()
    return stats


if __name__ == "__main__":
    conn = psycopg2.connect(**DB)
    total = {"new": 0, "updated": 0, "skipped": 0}
    for path in sorted(glob.glob(str(RAW_DIR / "*.json"))):
        with open(path, encoding="utf-8") as f:
            stats = load_studies(json.load(f), conn)
        for k in total:
            total[k] += stats[k]
        print(f"{path}: {stats}")
    print("Total:", total)
    conn.close()