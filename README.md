# Clinical Trial Matcher

Describe a patient in plain English and get recruiting clinical trials from ClinicalTrials.gov, each with an eligibility verdict and **verified quotes** from the trial's own rules.

> Decision support only, not medical advice. A doctor should confirm eligibility.

![Demo](docs/demo.png)

## How it works

```mermaid
flowchart LR
    A[ClinicalTrials.gov API] --> B[Prefect flow<br/>fetch with retries]
    B --> C[clean.py<br/>parse ages, split rules]
    C --> D[(PostgreSQL + pgvector<br/>trials, locations, chunks)]
    D --> E[embed.py<br/>bge-small, 384-dim]
    E --> D
    U[Patient description] --> F[search.py<br/>SQL filters + vector search]
    D --> F
    F --> G[generate.py<br/>Gemini verdict per trial]
    G --> H[Quote check<br/>against source text]
    H --> I[match.py<br/>drop rejected, rank]
    I --> J[FastAPI + Streamlit]
```

**Pipeline (Prefect):** `flows.py` fetches recruiting trials per condition (task retries on API failure), parses ages to numbers, and splits eligibility text into one chunk per rule (inclusion / exclusion). Loading is incremental: a trial whose `last_updated` date is unchanged is skipped, and only new or changed trials are re-chunked and re-embedded. Embeddings are computed locally.

Measured on this project: the first run loaded 998 new and 181 updated trials and embedded 22,238 chunks. An immediate second run skipped all 3,000 fetched trials and embedded 0 chunks.

**Retrieval:** SQL filters (status, age, sex, optional country) combined with pgvector cosine search over summary and inclusion chunks. Exclusion chunks are left out of retrieval on purpose, because a chunk like "kidney disease" would match a patient who has kidney disease, which means the trial rejects them. Exclusions are checked in the LLM step instead.

**Answering:** for each candidate, Gemini gets the patient and the trial's inclusion and exclusion rules and returns `likely_eligible`, `likely_not_eligible` or `unclear`, with quotes. Every quote is checked against the stored rule text and marked `OK` or `UNVERIFIED`. Rejected trials are dropped and the rest are ranked.

## Data

3,992 recruiting trials (searches for "diabetes" and "breast cancer"), 72,480 rule-level chunks, all embedded.

## Evaluation

40 synthetic queries, generated from trials' own inclusion rules (the source trial is the "correct" answer). The query set was generated when the database held about 3,000 trials, and was re-run unchanged after growing it to 3,992.

| Retrieval | Corpus | R@1 | R@5 | R@10 | MRR@10 |
|---|---|---|---|---|---|
| Vector, before iterative-scan fix | ~3,000 trials | 0.50 | 0.53 | 0.57 | 0.519 |
| Vector, after fix | ~3,000 trials | 0.60 | 0.68 | 0.75 | 0.641 |
| **Vector, after fix** | **3,992 trials** | **0.62** | **0.70** | **0.72** | **0.659** |
| Hybrid (vector + keyword, RRF) | 3,992 trials | 0.23 | 0.60 | 0.78 | 0.373 |

**Finding 1: filtered HNSW dropped relevant results.** pgvector applied the SQL filters after fetching a small batch from the index, so correct trials were discarded. Enabling `hnsw.iterative_scan` raised MRR@10 from 0.52 to 0.64.

**Finding 2: hybrid search did not help here.** I added Postgres full-text search merged with Reciprocal Rank Fusion and swept the keyword weight (0.0 to 1.0) and list length on the ~3,000-trial corpus. No setting beat vector-only on MRR, and the full-corpus run agrees. Hybrid's R@10 is higher by about 1 to 2 queries out of 40, which is too small to count. The code is still in `search.py` (`mode="hybrid"`), but vector is the default.

**Caveat:** the queries are built from the target trial's own rule text, which favors embeddings, so this set may understate what keyword search adds on real patient descriptions. A human-labelled set would be needed to settle it.

## Limitations

- The evaluation set is synthetic, not clinician-labelled.
- Only diabetes and breast cancer trials, not the full registry.
- A trial that stops recruiting is no longer returned by the fetch, so it stays in the database with status `RECRUITING`. Stale trials are not yet marked.
- The LLM sometimes treats an unstated fact as false (for example, assuming a patient is not on a drug they never mentioned). The quote check proves a quote exists, not that the reasoning is right.
- Keyword and vector search cannot understand negation ("no kidney problems" still pulls kidney trials). The LLM step rejects them, which costs extra calls.
- The free Gemini tier is slow and sometimes returns 503, so the code retries and falls back across models. A match takes about a minute.

## Run it

Requires Python 3.11+, Docker, and a Gemini API key (free from Google AI Studio).

```bash
# 1. Database (port 5433 so it does not clash with a local Postgres)
docker run -d --name trialdb --restart unless-stopped -e POSTGRES_PASSWORD=postgres -p 5433:5432 pgvector/pgvector:pg16
docker cp db/schema.sql trialdb:/schema.sql
docker exec -it trialdb psql -U postgres -f /schema.sql

# 2. Python environment
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt

# 3. Key (never commit this file)
echo GEMINI_API_KEY=your-key > .env

# 4. Pipeline: fetch, load (incremental), embed
python pipeline/flows.py
docker exec -it trialdb psql -U postgres -c "CREATE INDEX IF NOT EXISTS idx_chunks_emb ON trial_chunks USING hnsw (embedding vector_cosine_ops);"

# 5. App (two terminals)
uvicorn app.main:app --port 8000
streamlit run app/ui.py
```

`python pipeline/flows.py --serve` keeps the process open and runs the flow daily at 02:00 (the schedule is defined, but I have not run it over multiple days).

Run the evaluation with `python eval/build_eval.py` then `python eval/run_eval.py`.

## Design decisions

- **pgvector instead of a separate vector database:** one system for metadata, filters, full-text search and vectors, with SQL filters and vector search in a single query.
- **One chunk per eligibility rule:** retrieval stays precise and a citation points to one exact line.
- **Local embeddings (bge-small):** free, private, no API cost. Only generation uses an external API.
- **Incremental loads keyed on `last_updated`:** re-runs cost almost nothing and only changed trials are re-embedded.
- **Raw JSON saved first:** later steps can be re-run without calling the API again.

## Not done yet

- Docker Compose for the whole stack
- Marking trials that stopped recruiting
- Reranker, and handling of negation in patient descriptions
- Human-labelled evaluation set

## Stack

Python, PostgreSQL + pgvector, Prefect, sentence-transformers (BAAI/bge-small-en-v1.5), Gemini API, FastAPI, Streamlit, Docker.