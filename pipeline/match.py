# pipeline/match.py
import time
from search import search
from generate import get_models, assess

ORDER = {"likely_eligible": 0, "unclear": 1, "likely_not_eligible": 2}


def match(patient, age, sex, country=None, n_candidates=12, models=None):
    """Retrieve candidates, check each with the LLM, drop rejected, rank the rest."""
    models = models or get_models()
    hits = search(patient, age=age, sex=sex, country=country,
                  top_k=n_candidates, mode="vector")
    results = []
    for rank, (nct, title, ctype, ctext, score) in enumerate(hits, start=1):
        try:
            res = assess(patient, nct, title, models)
        except RuntimeError as e:
            print(f"  skipped {nct}: {e}")
            continue
        results.append({"nct_id": nct, "title": title, "retrieval_rank": rank,
                        "verdict": res.get("verdict", "unclear"),
                        "explanation": res.get("explanation", ""),
                        "evidence": res.get("evidence", [])})
        time.sleep(4)   # stay under free-tier limits
    kept = [r for r in results if r["verdict"] != "likely_not_eligible"]
    kept.sort(key=lambda r: (ORDER.get(r["verdict"], 1), r["retrieval_rank"]))
    return kept, len(results)


if __name__ == "__main__":
    patient = ("45 year old woman with type 2 diabetes on metformin, "
               "no kidney problems")
    kept, checked = match(patient, age=45, sex="FEMALE")
    print(f"\nChecked {checked} trials, {len(kept)} not rejected:\n")
    for r in kept:
        print(f"{r['nct_id']}  [{r['verdict']}]  {r['title']}")
        print(f"  {r['explanation']}")
        for ev in r["evidence"]:
            mark = "OK" if ev.get("verified") else "UNVERIFIED"
            print(f"   [{mark}] ({ev.get('effect')}) {ev.get('quote')}")
        print()
    print("Decision support only, not medical advice. A doctor should confirm eligibility.")