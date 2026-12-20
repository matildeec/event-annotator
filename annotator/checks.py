import json

from annotator.vendored.flag import ErrorCategory, flag_case
from annotator.vendored.text_rules import TITLES_REGEX

def check_warnings(
    events: list[dict],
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

    return warnings