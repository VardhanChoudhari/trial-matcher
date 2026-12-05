# pipeline/clean.py
import re

AGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(year|month|week|day)", re.I)
UNIT_TO_YEARS = {"year": 1.0, "month": 1 / 12, "week": 1 / 52.18, "day": 1 / 365.25}
BULLET = re.compile(r"^\s*(?:[*\-•]|\d+[.)])\s+")


def parse_age(s):
    """'55 Years' -> 55.0, '6 Months' -> 0.5, None -> None (no limit)."""
    if not s:
        return None
    m = AGE_RE.search(s)
    if not m:
        return None
    return round(float(m.group(1)) * UNIT_TO_YEARS[m.group(2).lower()], 2)


def parse_date(d):
    if not d:
        return None
    return d + "-01" if len(d) == 7 else d  # '2026-06' -> '2026-06-01'


def split_sections(text):
    """Split eligibility text into (inclusion_text, exclusion_text)."""
    text = (text or "").replace("\r", "")
    inc_m = re.search(r"inclusion criteria:?", text, re.I)
    exc_m = re.search(r"exclusion criteria:?", text, re.I)
    inc = exc = ""
    if inc_m and exc_m:
        if inc_m.start() < exc_m.start():
            inc, exc = text[inc_m.end():exc_m.start()], text[exc_m.end():]
        else:
            exc, inc = text[exc_m.end():inc_m.start()], text[inc_m.end():]
    elif inc_m:
        inc = text[inc_m.end():]
    elif exc_m:
        exc = text[exc_m.end():]
    else:
        inc = text  # no headers found, treat all as inclusion
    return inc, exc


def split_rules(section):
    """One rule per bullet; wrapped lines are joined to the previous bullet."""
    rules, cur = [], None
    for line in section.split("\n"):
        if not line.strip():
            continue
        if BULLET.match(line):
            if cur:
                rules.append(cur)
            cur = BULLET.sub("", line).strip()
        else:
            cur = (cur + " " + line.strip()) if cur else line.strip()
    if cur:
        rules.append(cur)
    return [r for r in rules if len(r) >= 3]


def parse_study(study):
    p = study.get("protocolSection", {})
    ident = p.get("identificationModule", {})
    status = p.get("statusModule", {})
    desc = p.get("descriptionModule", {})
    cond = p.get("conditionsModule", {})
    elig = p.get("eligibilityModule", {})
    loc = p.get("contactsLocationsModule", {})

    nct_id = ident.get("nctId")
    title = ident.get("briefTitle") or ident.get("officialTitle") or ""
    summary = desc.get("briefSummary") or ""

    trial = {
        "nct_id": nct_id,
        "title": title,
        "status": status.get("overallStatus"),
        "summary": summary,
        "conditions": cond.get("conditions", []),
        "sex": elig.get("sex"),
        "min_age_years": parse_age(elig.get("minimumAge")),
        "max_age_years": parse_age(elig.get("maximumAge")),
        "last_updated": parse_date(status.get("lastUpdatePostDateStruct", {}).get("date")),
    }

    locations = []
    for l in loc.get("locations", []):
        gp = l.get("geoPoint", {})
        locations.append((
            l.get("facility"), l.get("city"), l.get("state"),
            l.get("country"), l.get("status"), gp.get("lat"), gp.get("lon"),
        ))

    chunks = []  # (chunk_type, chunk_text)
    if summary.strip():
        chunks.append(("summary", f"{title}. {summary.strip()}"[:1500]))
    inc, exc = split_sections(elig.get("eligibilityCriteria"))
    chunks += [("inclusion", r) for r in split_rules(inc)]
    chunks += [("exclusion", r) for r in split_rules(exc)]

    return trial, locations, chunks 