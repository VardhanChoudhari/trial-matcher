# eval/diagnose.py
import sys, json, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import psycopg2
import search as S

questions = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))

vec_top1 = fts_top1 = fts_missing = vec_missing = 0
print(f"{'id':>3} {'vec_rank':>8} {'fts_rank':>8} {'fts_cands':>9}  query")

for q in questions:
    vec = S.model.encode(S.QUERY_PREFIX + q["query"], normalize_embeddings=True)
    vec_str = "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
    params = {"v": vec_str, "age": q["age"], "sex": q["sex"].upper(),
              "country": None, "q": S.to_or_query(q["query"])}
    target = q["relevant"][0]

    with psycopg2.connect(**S.DB) as conn, conn.cursor() as cur:
        cur.execute(S.VECTOR_SQL, params)
        v = list(S.best_per_trial(cur.fetchall()))
        f = []
        if params["q"]:
            cur.execute(S.FTS_SQL, params)
            f = list(S.best_per_trial(cur.fetchall()))

    vr = v.index(target) + 1 if target in v else None
    fr = f.index(target) + 1 if target in f else None
    vec_top1 += vr == 1
    fts_top1 += fr == 1
    vec_missing += vr is None
    fts_missing += fr is None
    print(f"{q['id']:>3} {str(vr):>8} {str(fr):>8} {len(f):>9}  {q['query'][:60]}")

n = len(questions)
print(f"\nCorrect trial ranked #1:   vector {vec_top1}/{n},  keyword {fts_top1}/{n}")
print(f"Correct trial not in list: vector {vec_missing}/{n},  keyword {fts_missing}/{n}")