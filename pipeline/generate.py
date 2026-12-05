# pipeline/generate.py
import os, re, json, time
import requests
import psycopg2
from dotenv import load_dotenv
from search import search, DB

load_dotenv()                                  # reads GEMINI_API_KEY from .env
API_KEY = os.environ.get("GEMINI_API_KEY")

BASE = "https://generativelanguage.googleapis.com/v1beta"
PREFERRED = ["gemini-2.5-flash-lite", "gemini-2.5-flash",
             "gemini-flash-lite-latest", "gemini-flash-latest", "gemini-2.0-flash"]


def get_models():
    """Models to try, in order: preferred ones your key can use, then other Flash models."""
    r = requests.get(f"{BASE}/models?pageSize=200",
                     headers={"x-goog-api-key": API_KEY}, timeout=30)
    r.raise_for_status()
    names = [m["name"].replace("models/", "") for m in r.json()["models"]
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    skip = ("preview", "exp", "image", "tts", "audio", "live", "thinking", "deep-research")
    order = [n for n in PREFERRED if n in names]
    order += [n for n in names if "flash" in n and n not in order
              and not any(s in n for s in skip)]
    if not order:
        raise SystemExit("No usable Flash model found. Available: " + ", ".join(names))
    return order


PROMPT = """You are helping check whether a patient may be eligible for a clinical trial.

PATIENT:
{patient}

TRIAL: {title}

INCLUSION RULES:
{inclusion}

EXCLUSION RULES:
{exclusion}

Instructions:
- Use ONLY the rules above. Do not invent rules.
- An exclusion rule that the patient meets means the patient is NOT eligible.
- If the patient description does not give enough information for a rule, the verdict is "unclear".
- Do not assume facts the patient did not state (for example medications or conditions not mentioned).
- Quote rules EXACTLY, word for word, copied from the lists above.

Return JSON only, in this format:
{{"verdict": "likely_eligible" | "likely_not_eligible" | "unclear",
  "explanation": "2-3 plain sentences",
  "evidence": [{{"rule_type": "inclusion" | "exclusion", "quote": "exact rule text", "effect": "supports" | "blocks" | "unknown"}}]}}"""


def get_rules(nct_id):
    with psycopg2.connect(**DB) as conn, conn.cursor() as cur:
        cur.execute("""SELECT chunk_type, chunk_text FROM trial_chunks
                       WHERE nct_id=%s AND chunk_type IN ('inclusion','exclusion')
                       ORDER BY id""", (nct_id,))
        rows = cur.fetchall()
    inc = [t for k, t in rows if k == "inclusion"]
    exc = [t for k, t in rows if k == "exclusion"]
    return inc, exc


def fmt(rules):
    return "\n".join(f"- {r}" for r in rules) if rules else "(none listed)"


def norm(s):
    s = s.replace("\\", "")          # source text stores some symbols as "\>"
    return re.sub(r"\s+", " ", s.lower()).strip()


def call_llm(prompt, models):
    """Try each model in turn. Retry briefly on busy errors, skip on 404."""
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    for model in list(models):
        url = f"{BASE}/models/{model}:generateContent"
        for attempt in range(3):
            try:
                r = requests.post(url, json=body, timeout=90,
                                  headers={"x-goog-api-key": API_KEY})
            except requests.exceptions.RequestException:
                time.sleep(3)
                continue
            if r.status_code == 404:
                print(f"   ({model} not available, trying next model)")
                break
            if r.status_code in (429, 500, 502, 503, 504):
                wait = 4 * (attempt + 1)
                print(f"   ({model} busy: {r.status_code}, retry in {wait}s)")
                time.sleep(wait)
                continue
            r.raise_for_status()
            try:
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                result = json.loads(text)
            except (KeyError, IndexError, ValueError):
                break   # bad or empty answer, try the next model
            # put the working model first so later calls use it directly
            models.remove(model)
            models.insert(0, model)
            return result
    raise RuntimeError("All models failed or are busy. Wait a few minutes and run again.")


def assess(patient, nct_id, title, models):
    inc, exc = get_rules(nct_id)
    result = call_llm(PROMPT.format(patient=patient, title=title,
                                    inclusion=fmt(inc), exclusion=fmt(exc)), models)
    # anti-hallucination check: every quote must exist in the real rules
    source = [norm(r) for r in inc + exc]
    for ev in result.get("evidence", []):
        q = norm(ev.get("quote", ""))
        ev["verified"] = bool(q) and any(q in s for s in source)
    return result


if __name__ == "__main__":
    if not API_KEY:
        raise SystemExit("No key found. Create a .env file in the project root "
                         "with the line: GEMINI_API_KEY=your-key")

    models = get_models()
    print("Models to try:", ", ".join(models[:4]))

    patient = ("45 year old woman with type 2 diabetes on metformin, "
               "no kidney problems")
    hits = search(patient, age=45, sex="FEMALE", country=None, top_k=5)

    for nct, title, ctype, ctext, score in hits:
        res = assess(patient, nct, title, models)
        print(f"\n{nct}: {title}  [model: {models[0]}]")
        print(f"  VERDICT: {res.get('verdict')}")
        print(f"  {res.get('explanation')}")
        for ev in res.get("evidence", []):
            mark = "OK " if ev["verified"] else "UNVERIFIED"
            print(f"   [{mark}] ({ev.get('rule_type')}, {ev.get('effect')}) {ev.get('quote')}")
        time.sleep(4)   # stay under free-tier limits