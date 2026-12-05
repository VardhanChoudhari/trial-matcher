# pipeline/embed.py
import psycopg2
from psycopg2.extras import execute_values
from sentence_transformers import SentenceTransformer

# ---- connection settings ----
DB_HOST = "127.0.0.1"
DB_PORT = 5433
DB_NAME = "postgres"
DB_USER = "postgres"
DB_PASS = "postgres"
# -----------------------------

MODEL_NAME = "BAAI/bge-small-en-v1.5"   # produces 384-dim vectors
BATCH = 64

model = SentenceTransformer(MODEL_NAME)
conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, dbname=DB_NAME,
                        user=DB_USER, password=DB_PASS)
cur = conn.cursor()

cur.execute("SELECT count(*) FROM trial_chunks WHERE embedding IS NULL")
remaining = cur.fetchone()[0]
print(f"{remaining} chunks to embed")

done = 0
while True:
    # only chunks without an embedding, so re-runs resume where they stopped
    cur.execute("""SELECT id, chunk_text FROM trial_chunks
                   WHERE embedding IS NULL ORDER BY id LIMIT %s""", (BATCH * 8,))
    rows = cur.fetchall()
    if not rows:
        break
    texts = [r[1] for r in rows]
    vecs = model.encode(texts, batch_size=BATCH, normalize_embeddings=True)
    data = [(r[0], "[" + ",".join(f"{x:.6f}" for x in v) + "]")
            for r, v in zip(rows, vecs)]
    execute_values(cur, """
        UPDATE trial_chunks AS t SET embedding = v.emb::vector
        FROM (VALUES %s) AS v(id, emb) WHERE t.id = v.id
    """, data)
    conn.commit()
    done += len(rows)
    print(f"{done}/{remaining} embedded")

print("Done")
conn.close()