# eval/tune.py
import sys, json, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import search as S

questions = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))

# fetch both ranked lists once per query
cache = []
for q in questions:
    vec = S.model.encode(S.QUERY_PREFIX + q["query"], normalize_embeddings=True)
    params = {"v": "[" + ",".join(f"{x:.6f}" for x in vec) + "]",
              "age": q["age"], "sex": q["sex"].upper(),
              "country": None, "q": S.to_or_query(q["query"])}
    conn = S.db_connect()
    try:
        with conn.cursor() as cur:
            cur.execute(S.VECTOR_SQL, params)
            v = list(S.best_per_trial(cur.fetchall()))
            f = []
            if params["q"]:
                cur.execute(S.FTS_SQL, params)
                f = list(S.best_per_trial(cur.fetchall()))
    finally:
        conn.close()
    cache.append((q["relevant"][0], v, f))


def evaluate(weight, fts_n):
    r1 = r5 = r10 = 0
    rr = 0.0
    for target, v, f in cache:
        scores = {}
        for rank, nct in enumerate(v, 1):
            scores[nct] = scores.get(nct, 0) + 1 / (S.RRF_K + rank)
        for rank, nct in enumerate(f[:fts_n], 1):
            scores[nct] = scores.get(nct, 0) + weight / (S.RRF_K + rank)
        ranked = sorted(scores, key=scores.get, reverse=True)[:10]
        if target in ranked:
            pos = ranked.index(target) + 1
            rr += 1 / pos
            r1 += pos <= 1
            r5 += pos <= 5
            r10 += pos <= 10
    n = len(cache)
    return r1 / n, r5 / n, r10 / n, rr / n


print(f"{'fts_weight':>10} {'fts_top_n':>9} {'R@1':>6} {'R@5':>6} {'R@10':>6} {'MRR@10':>8}")
for n in (20, 300):
    for w in (0.0, 0.1, 0.2, 0.3, 0.5, 1.0):
        a, b, c, d = evaluate(w, n)
        print(f"{w:10.1f} {n:9d} {a:6.2f} {b:6.2f} {c:6.2f} {d:8.3f}")
        