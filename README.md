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

Measured on this project: on a local database that already held trials, a run loaded 998 new and 181 updated trials and embedded 22,238 chunks. An immediate second run skipped all 3,000 fetched trials and embedded 0 chunks.

**Retrieval:** SQL filters (status, age, sex, optional country) combined with pgvector cosine search over summary and inclusion chunks. Exclusion chunks are left out of retrieval on purpose, because a chunk like "kidney disease" would match a patient who has kidney disease, which means the trial rejects them. Exclusions are checked in the LLM step instead.

**Answering:** for each candidate, Gemini gets the patient and the trial's inclusion and exclusion rules and returns `likely_eligible`, `likely_not_eligible` or `unclear`, with quotes. Every quote is checked against the stored rule text and marked `OK` or `UNVERIFIED`. Rejected trials are dropped and the rest are ranked.

## Data

Recruiting trials from searches for "diabetes" and "breast cancer", with one chunk per eligibility rule, all embedded.

- A fresh build with Docker Compose (empty database to finished) produced 2,994 trials and 54,354 chunks.
- The local development database had grown to 3,992 trials and 72,480 chunks after repeated incremental runs. The evaluation below was run on that one.

## Evaluation

40 synthetic queries, generated from trials' own inclusion rules (the source trial is the "correct" answer). The query set was generated when the database held about 3,000 trials, and was re-run unchanged after growing it to 3,992.

| Retrieval | Corpus | R@1 | R@5 | R@10 | MRR@10 |
|---|---|---|---|---|---|
| Vector, before iterative-scan fix | ~3,000 trials | 0.50 | 0.53 | 0.57 | 0.519 |
| Vector, after fix | ~3,000 trials | 0.60 | 0.68 | 0.75 | 0.641 |
| **Vector, after fix** | **3,992 trials** | **0.62** | **0.70** | **0.72** | **0.659** |
| Hybrid (vector + keyword, RRF) | 3,992 trials | 0.23 | 0.60 | 0.78 | 0.373 |

**Finding 1: filtered HNSW dropped relevant results.** pgvector applied the SQL filters after fetching a small batch from the index, so correct trials were discarded. Enabling `hnsw.iterative_scan` raised MRR@10 from 0.52 to 0.64.

**Finding 2: hybrid search did not help here.** I added Postgres full-text search merged with Reciprocal Rank Fusion and swept the keyword weight (0.0 to 1.0) and list length on the ~3,000-trial corpus. No setting beat vector-only on MRR, and the larger-corpus run agrees. Hybrid's R@10 is higher by about 1 to 2 queries out of 40, which is too small to count. The code is still in `search.py` (`mode="hybrid"`), but vector is the default.

**Caveat:** the queries are built from the target trial's own rule text, which favors embeddings, so this set may understate what keyword search adds on real patient descriptions. A human-labelled set would be needed to settle it.

## Limitations

- The evaluation set is synthetic, not clinician-labelled.
- Only diabetes and breast cancer trials, not the full registry.
- A trial that stops recruiting is no longer returned by the fetch, so it stays in the database with status `RECRUITING`. Stale trials are not yet marked.
- The LLM sometimes treats an unstated fact as false (for example, assuming a patient is not on a drug they never mentioned). The quote check proves a quote exists, not that the reasoning is right.
- Keyword and vector search cannot understand negation ("no kidney problems" still pulls kidney trials). The LLM step rejects them, which costs extra calls.
- The free Gemini tier is slow and sometimes returns 503, so the code retries and falls back across models. A match takes about a minute.

## Run it with Docker Compose

Requires Docker and a Gemini API key (free from Google AI Studio).

```bash
# 1. Put your key in a .env file in the project root (never commit it)
echo GEMINI_API_KEY=your-key > .env

# 2. Start the database, API and UI
docker compose up -d --build

# 3. Fill the database (fetch, load, embed; about 10 to 15 minutes on CPU)
docker compose run --rm api python pipeline/flows.py

# 4. Open the app
#    http://localhost:8501
```

Stop it with `docker compose down`. Data stays in the `pgdata` volume. The schema, including the vector index, is applied automatically on first start.

`python pipeline/flows.py --serve` runs the flow daily at 02:00 (the schedule is defined, but I have not run it over multiple days).

## Run it without Docker (Windows)

Needs Python 3.11+ and a Postgres with pgvector on port 5433. Database host, port and password come from `DB_HOST`, `DB_PORT` and `DB_PASSWORD`.

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python pipeline/flows.py
uvicorn app.main:app --port 8000
streamlit run app/ui.py
```

Run the evaluation with `python eval/build_eval.py` then `python eval/run_eval.py`.

## Design decisions

- **pgvector instead of a separate vector database:** one system for metadata, filters, full-text search and vectors, with SQL filters and vector search in a single query.
- **One chunk per eligibility rule:** retrieval stays precise and a citation points to one exact line.
- **Local embeddings (bge-small):** free, private, no API cost. Only generation uses an external API.
- **Incremental loads keyed on `last_updated`:** re-runs cost almost nothing and only changed trials are re-embedded.
- **Raw JSON saved first:** later steps can be re-run without calling the API again.
- **Configuration through environment variables:** the same code runs locally and in Compose.

## Not done yet

- Marking trials that stopped recruiting
- Reranker, and handling of negation in patient descriptions
- Human-labelled evaluation set
- Live deployment

## Stack

Python, PostgreSQL + pgvector, Prefect, sentence-transformers (BAAI/bge-small-en-v1.5), Gemini API, FastAPI, Streamlit, Docker Compose.