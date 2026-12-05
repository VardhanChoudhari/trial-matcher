# pipeline/flows.py
import sys, json, pathlib, time
import requests
import psycopg2
from prefect import flow, task, get_run_logger
from prefect.cache_policies import NONE
from load import DB, load_studies
from embed import embed_pending

BASE = "https://clinicaltrials.gov/api/v2/studies"
RAW_DIR = pathlib.Path(__file__).resolve().parent.parent / "data" / "raw"
CONDITIONS = ["diabetes", "breast cancer"]


@task(retries=3, retry_delay_seconds=15, cache_policy=NONE)
def fetch_condition(condition, max_trials=1500, page_size=100):
    """Download recruiting trials for one condition. Retried if the API fails."""
    logger = get_run_logger()
    studies, token = [], None
    while len(studies) < max_trials:
        params = {"query.cond": condition, "filter.overallStatus": "RECRUITING",
                  "pageSize": page_size}
        if token:
            params["pageToken"] = token
        r = requests.get(BASE, params=params, timeout=30)
        r.raise_for_status()
        data = r.json()
        studies += data.get("studies", [])
        token = data.get("nextPageToken")
        if not token or not data.get("studies"):
            break
        time.sleep(0.5)
    RAW_DIR.mkdir(parents=True, exist_ok=True)       # keep raw data on disk
    (RAW_DIR / f"{condition.replace(' ', '_')}_latest.json").write_text(
        json.dumps(studies), encoding="utf-8")
    logger.info(f"{condition}: fetched {len(studies)} trials")
    return studies


@task(cache_policy=NONE)
def load_task(studies):
    conn = psycopg2.connect(**DB)
    try:
        return load_studies(studies, conn)
    finally:
        conn.close()


@task(cache_policy=NONE)
def embed_task():
    conn = psycopg2.connect(**DB)
    try:
        return embed_pending(conn)
    finally:
        conn.close()


@flow(name="update-trials")
def update_trials(conditions=CONDITIONS, max_trials=1500):
    logger = get_run_logger()
    total = {"new": 0, "updated": 0, "skipped": 0}
    for cond in conditions:
        studies = fetch_condition(cond, max_trials)
        stats = load_task(studies)
        logger.info(f"{cond}: {stats}")
        for k in total:
            total[k] += stats[k]
    embedded = embed_task()
    logger.info(f"TOTAL {total}, chunks embedded: {embedded}")
    return total


if __name__ == "__main__":
    if "--serve" in sys.argv:
        # runs every day at 02:00 while this process stays open
        update_trials.serve(name="daily-trial-update", cron="0 2 * * *")
    else:
        update_trials()