# pipeline/fetch.py
import json, time, pathlib, requests

BASE = "https://clinicaltrials.gov/api/v2/studies"
RAW_DIR = pathlib.Path("data/raw")
RAW_DIR.mkdir(parents=True, exist_ok=True)

def fetch_condition(condition: str, max_trials: int = 1500, page_size: int = 100):
    params = {
        "query.cond": condition,
        "filter.overallStatus": "RECRUITING",
        "pageSize": page_size,
    }
    total, page_no, token = 0, 0, None
    while total < max_trials:
        if token:
            params["pageToken"] = token
        r = requests.get(BASE, params=params, timeout=30)
        r.raise_for_status()
        data = r.json()
        studies = data.get("studies", [])
        if not studies:
            break
        out = RAW_DIR / f"{condition.replace(' ', '_')}_{page_no:04d}.json"
        out.write_text(json.dumps(studies))
        total += len(studies)
        page_no += 1
        print(f"{condition}: {total} trials saved")
        token = data.get("nextPageToken")
        if not token:
            break
        time.sleep(0.5)  # be polite to the API

if __name__ == "__main__":
    for cond in ["diabetes", "breast cancer"]:
        fetch_condition(cond)