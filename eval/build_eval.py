# eval/build_eval.py
import json, re, pathlib, random
import psycopg2

DB = dict(host="127.0.0.1", port=5433, dbname="postgres",
          user="postgres", password="postgres")
OUT = pathlib.Path(__file__).resolve().parent / "questions.json"
N = 40
SKIP = re.compile(r"\b(age|aged|years? old|consent|willing|able to)\b", re.I)

random.seed(42)
conn = psycopg2.connect(**DB)
cur = conn.cursor()
cur.execute("SELECT setseed(0.42)")
cur.execute("""
    SELECT t.nct_id, t.conditions, t.sex, t.min_age_years, t.max_age_years
    FROM trials t
    WHERE t.status = 'RECRUITING'
      AND cardinality(t.conditions) > 0
      AND (SELECT count(*) FROM trial_chunks c
           WHERE c.nct_id = t.nct_id AND c.chunk_type = 'inclusion') >= 2
    ORDER BY random() LIMIT 300
""")
candidates = cur.fetchall()

questions = []
for nct, conds, sex, min_age, max_age in candidates:
    if len(questions) >= N:
        break
    cur.execute("""SELECT chunk_text FROM trial_chunks
                   WHERE nct_id=%s AND chunk_type='inclusion' ORDER BY id""", (nct,))
    rules = [r[0] for r in cur.fetchall()
             if 20 <= len(r[0]) <= 160 and not SKIP.search(r[0])]
    if not rules:
        continue
    lo = int(min_age) if min_age is not None else 18
    hi = int(max_age) if max_age is not None else 80
    if lo > hi:
        continue
    age = random.randint(lo, min(hi, lo + 40))
    p_sex = sex if sex in ("MALE", "FEMALE") else random.choice(["MALE", "FEMALE"])
    who = "man" if p_sex == "MALE" else "woman"
    query = f"{age} year old {who} with {', '.join(conds[:2])}. {rules[0]}"
    questions.append({"id": len(questions) + 1, "query": query, "age": age,
                      "sex": p_sex, "relevant": [nct]})

OUT.write_text(json.dumps(questions, indent=2), encoding="utf-8")
print(f"Wrote {len(questions)} questions to {OUT}")
for q in questions[:3]:
    print(" -", q["query"])
conn.close()