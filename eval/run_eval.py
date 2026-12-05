# eval/run_eval.py
import sys, json, pathlib, time
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
from search import search

K = 10
questions = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))
results = {}

for mode in ("vector", "hybrid"):
    hits1 = hits5 = hits10 = 0
    rr_sum = 0.0
    t0 = time.time()
    for q in questions:
        found = search(q["query"], age=q["age"], sex=q["sex"],
                       country=None, top_k=K, mode=mode)
        ids = [r[0] for r in found]
        rank = next((i + 1 for i, n in enumerate(ids) if n in q["relevant"]), None)
        if rank:
            rr_sum += 1 / rank
            hits1 += rank <= 1
            hits5 += rank <= 5
            hits10 += rank <= 10
    n = len(questions)
    results[mode] = {"recall@1": hits1 / n, "recall@5": hits5 / n,
                     "recall@10": hits10 / n, "MRR@10": rr_sum / n,
                     "avg_ms": (time.time() - t0) / n * 1000}

print(f"\n{len(questions)} queries")
print(f"{'mode':8} {'R@1':>6} {'R@5':>6} {'R@10':>6} {'MRR@10':>8} {'ms/query':>9}")
for mode, m in results.items():
    print(f"{mode:8} {m['recall@1']:6.2f} {m['recall@5']:6.2f} {m['recall@10']:6.2f} "
          f"{m['MRR@10']:8.3f} {m['avg_ms']:9.0f}")

(ROOT / "eval" / "results.json").write_text(json.dumps(results, indent=2))