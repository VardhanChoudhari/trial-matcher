# pipeline/search.py
import os, re
import psycopg2
from sentence_transformers import SentenceTransformer

DB = dict(host=os.environ.get("DB_HOST", "127.0.0.1"),
          port=int(os.environ.get("DB_PORT", "5433")),
          dbname="postgres", user="postgres",
          password=os.environ.get("DB_PASSWORD", "postgres"))
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
RRF_K = 60
VEC_WEIGHT = 1.0
FTS_WEIGHT = 0.5

STOP = {"year", "years", "old", "man", "woman", "male", "female", "with",
        "patient", "patients", "subject", "subjects", "have", "has", "the",
        "and", "for", "who", "are", "was", "not", "any", "history", "no",
        "diagnosed", "diagnosis", "participants", "participant", "adult",
        "adults", "type"}

model = SentenceTransformer("BAAI/bge-small-en-v1.5")

FILTERS = """
    t.status = 'RECRUITING'
    AND c.chunk_type IN ('summary', 'inclusion')
    AND (t.min_age_years IS NULL OR t.min_age_years <= %(age)s)
    AND (t.max_age_years IS NULL OR t.max_age_years >= %(age)s)
    AND t.sex IN ('ALL', %(sex)s)
    AND (%(country)s::text IS NULL OR EXISTS (
          SELECT 1 FROM trial_locations l
          WHERE l.nct_id = t.nct_id AND l.country = %(country)s))
"""

VECTOR_SQL = f"""
    SELECT c.nct_id, t.title, c.chunk_type, c.chunk_text
    FROM trial_chunks c JOIN trials t USING (nct_id)
    WHERE {FILTERS}
    ORDER BY c.embedding <=> %(v)s::vector
    LIMIT 300
"""

FTS_SQL = f"""
    SELECT c.nct_id, t.title, c.chunk_type, c.chunk_text
    FROM trial_chunks c JOIN trials t USING (nct_id)
    WHERE {FILTERS}
      AND c.tsv @@ to_tsquery('english', %(q)s)
    ORDER BY ts_rank_cd(c.tsv, to_tsquery('english', %(q)s)) DESC
    LIMIT 300
"""


def db_connect():
    """Connect and make pgvector keep scanning the index until filters are satisfied."""
    conn = psycopg2.connect(**DB)
    with conn.cursor() as cur:
        cur.execute("SET hnsw.iterative_scan = strict_order")
        cur.execute("SET hnsw.ef_search = 200")
    return conn


def to_or_query(text):
    """Keep only meaningful words, joined with OR."""
    words = {w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", text)}
    words = {w for w in words if w not in STOP}
    return " | ".join(sorted(words))


def best_per_trial(rows):
    """Keep the first (best-ranked) chunk of each trial, in rank order."""
    best = {}
    for nct, title, ctype, ctext in rows:
        if nct not in best:
            best[nct] = (title, ctype, ctext)
    return best


def search(text, age, sex, country=None, top_k=5, mode="vector"):
    """mode: 'vector' (default) or 'hybrid' (vector + keyword, weighted RRF)."""
    vec = model.encode(QUERY_PREFIX + text, normalize_embeddings=True)
    vec_str = "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
    params = {"v": vec_str, "age": age, "sex": sex.upper(),
              "country": country, "q": to_or_query(text)}

    conn = db_connect()
    try:
        with conn.cursor() as cur:
            cur.execute(VECTOR_SQL, params)
            vec_best = best_per_trial(cur.fetchall())
            fts_best = {}
            if mode == "hybrid" and params["q"]:
                cur.execute(FTS_SQL, params)
                fts_best = best_per_trial(cur.fetchall())
    finally:
        conn.close()

    scores, info = {}, {}
    for source, weight in ((vec_best, VEC_WEIGHT), (fts_best, FTS_WEIGHT)):
        for rank, (nct, data) in enumerate(source.items(), start=1):
            scores[nct] = scores.get(nct, 0) + weight / (RRF_K + rank)
            info.setdefault(nct, data)

    ranked = sorted(scores, key=scores.get, reverse=True)[:top_k]
    return [(nct, *info[nct], scores[nct]) for nct in ranked]


if __name__ == "__main__":
    query = ("45 year old woman with type 2 diabetes on metformin, "
             "no kidney problems")
    for mode in ("vector", "hybrid"):
        print(f"\n===== {mode.upper()} =====")
        for nct, title, ctype, ctext, score in search(
                query, age=45, sex="FEMALE", country=None, mode=mode):
            print(f"{nct}  ({score:.4f})\n  {title}\n  [{ctype}] {ctext[:150]}\n")