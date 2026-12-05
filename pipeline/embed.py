# pipeline/embed.py
import psycopg2
from psycopg2.extras import execute_values
from load import DB

MODEL_NAME = "BAAI/bge-small-en-v1.5"   # 384-dim vectors
BATCH = 64
_model = None


def get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer(MODEL_NAME)
    return _model


def embed_pending(conn):
    """Embed every chunk that has no embedding yet. Safe to stop and re-run."""
    cur = conn.cursor()
    cur.execute("SELECT count(*) FROM trial_chunks WHERE embedding IS NULL")
    remaining = cur.fetchone()[0]
    print(f"{remaining} chunks to embed")
    if remaining == 0:
        return 0

    model = get_model()
    done = 0
    while True:
        cur.execute("""SELECT id, chunk_text FROM trial_chunks
                       WHERE embedding IS NULL ORDER BY id LIMIT %s""", (BATCH * 8,))
        rows = cur.fetchall()
        if not rows:
            break
        vecs = model.encode([r[1] for r in rows], batch_size=BATCH,
                            normalize_embeddings=True)
        data = [(r[0], "[" + ",".join(f"{x:.6f}" for x in v) + "]")
                for r, v in zip(rows, vecs)]
        execute_values(cur, """
            UPDATE trial_chunks AS t SET embedding = v.emb::vector
            FROM (VALUES %s) AS v(id, emb) WHERE t.id = v.id
        """, data)
        conn.commit()
        done += len(rows)
        print(f"{done}/{remaining} embedded")
    return done


if __name__ == "__main__":
    conn = psycopg2.connect(**DB)
    embed_pending(conn)
    conn.close()
    print("Done")