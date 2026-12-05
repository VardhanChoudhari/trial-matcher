# app/main.py
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "pipeline"))

from fastapi import FastAPI
from pydantic import BaseModel
from match import match
from generate import get_models

app = FastAPI(title="Clinical Trial Matcher")
MODELS = None


class Patient(BaseModel):
    description: str
    age: int
    sex: str                      # MALE or FEMALE
    country: str | None = None
    n_candidates: int = 8


@app.post("/match")
def match_endpoint(p: Patient):
    global MODELS
    if MODELS is None:
        MODELS = get_models()
    kept, checked = match(p.description, p.age, p.sex, p.country,
                          p.n_candidates, MODELS)
    return {"checked": checked, "results": kept,
            "disclaimer": "Decision support only, not medical advice."}