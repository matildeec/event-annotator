import json
import re

from annotator.vendored.flag import ErrorCategory, flag_case
from annotator.vendored.text_rules import MONTHS_IT, TITLES_REGEX

DATE_MENTION_RE = re.compile(
    rf"(\b\d{{1,2}}(?:°|º|o|\x9b)?(?:\s*(?:,|e|ed)\s*\d{{1,2}}(?:°|º|o|\x9b)?)*)\s+({'|'.join(MONTHS_IT.keys())})\b(?:\s+(\d{{4}})\b)?",
    re.IGNORECASE,
)


def find_date_entries(text: str) -> list[dict]:
    """Trova le menzioni di data nel testo con offset e date ISO corrispondenti."""
    raw_groups = []
    for m in DATE_MENTION_RE.finditer(text):
        days = [int(d) for d in re.findall(r"\d{1,2}", m.group(1)) if 1 <= int(d) <= 31]
        month = MONTHS_IT[m.group(2).lower()]
        year = m.group(3)
        raw_groups.append([m.start(), m.end(), days, month, year])

    # Eredita l'anno all'indietro per sequenze come "11 febbraio; 9 dicembre 1998"
    curr_year = None
    for g in reversed(raw_groups):
        if g[4]:
            curr_year = g[4]
        elif curr_year:
            g[4] = curr_year

    entries = []
    for start, end, days, month, year in raw_groups:
        iso_dates = [f"{year}-{month}-{d:02d}" for d in days] if year else []
        entries.append({"start": start, "end": end, "dates": iso_dates})
    return entries


def find_date_spans(text: str) -> list[tuple[int, int]]:
    """Trova gli intervalli (start, end) delle menzioni di data nel testo."""
    return [(e["start"], e["end"]) for e in find_date_entries(text)]


def _overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def check_warnings(
    events: list[dict],
    text: str = "",
    spans: list[dict] | None = None,
    case_id: str = "",
) -> list[tuple[int | None, str]]:
    """Ritorna warning non bloccanti come lista di (row_index | None, messaggio)."""
    warnings: list[tuple[int | None, str]] = []
    if not events:
        return warnings

    numbered = [{**ev, "sequence_id": i} for i, ev in enumerate(events, start=1)]

    # 1. Controlli critici ereditati da flag.py (escludendo date invalide già gestite da Pydantic)
    for anomaly in flag_case(numbered, case_id=case_id):
        if anomaly.category == ErrorCategory.IMPLAUSIBLE_DATE:
            continue
        row = (anomaly.sequence_id - 1) if anomaly.sequence_id and 1 <= anomaly.sequence_id <= len(events) else None
        warnings.append((row, anomaly.message))

    # 2. Controlli per singola riga + duplicati
    seen_keys: set[str] = set()
    aula_chambers: set[str] = set()
    approv_chambers: set[str] = set()
    plenary_approv_rows: list[tuple[int, str]] = []

    for idx, ev in enumerate(numbered):
        if ev.get("date") is None:
            warnings.append((idx, "Date is null"))

        if ev.get("con_modificazioni") and ev.get("activity") != "approvazione":
            warnings.append((idx, "con_modificazioni is normally true only on approvazione"))

        for person in ev.get("persons") or []:
            if isinstance(person, str) and TITLES_REGEX.match(person.strip()):
                warnings.append((idx, f"Person contains title prefix (remove title): {person!r}"))

        key_dict = {k: v for k, v in ev.items() if k != "sequence_id"}
        key = json.dumps(key_dict, sort_keys=True, ensure_ascii=False)
        if key in seen_keys:
            warnings.append((idx, "Duplicate identical event"))
        seen_keys.add(key)

        chamber = ev.get("chamber")
        act = ev.get("activity")
        if chamber:
            if act == "esame_aula":
                aula_chambers.add(chamber)
            elif act == "approvazione":
                approv_chambers.add(chamber)
                if ev.get("sede") not in {"deliberante", "legislativa"} and not ev.get("commissions"):
                    plenary_approv_rows.append((idx, chamber))

    # 3. Coerenza esame_aula <-> approvazione per camera
    for ch in sorted(aula_chambers - approv_chambers):
        warnings.append((None, f"esame_aula without approvazione in {ch}"))
    for idx, ch in plenary_approv_rows:
        if ch not in aula_chambers:
            warnings.append((idx, f"Plenary approvazione without esame_aula in {ch}"))

    # 4. Date nel testo non ancora coperte (né da una data negli eventi né da uno span collegato)
    if text:
        event_dates = {ev.get("date") for ev in numbered if ev.get("date")}
        linked: list[tuple[int, int]] = [
            (pair[0], pair[1])
            for item in (spans or [])
            for pair in item.get("spans", [])
            if len(pair) == 2
        ]
        uncovered = []
        for entry in find_date_entries(text):
            s, e, iso_list = entry["start"], entry["end"], entry["dates"]
            covered_by_span = any(_overlaps((s, e), rng) for rng in linked)
            covered_by_date = bool(iso_list) and all(d in event_dates for d in iso_list)
            if not covered_by_span and not covered_by_date:
                uncovered.append(text[s:e])
        if uncovered:
            sample = ", ".join(uncovered[:5])
            extra = f" (+{len(uncovered) - 5})" if len(uncovered) > 5 else ""
            warnings.append((None, f"Date nel testo non ancora annotate: {sample}{extra}"))

    return warnings