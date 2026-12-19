# Vendored verbatim excerpts from TheItalianLawmakingProcessDataset
# Sources:
#   - pipeline/04_post-processing/postprocess_results.py
#   - pipeline/04_post-processing/build_master_bill_registry.py
# Commit: d9a1cf076f668f47f64edb4246db70f665d153d9 (branch: reviewer-revisions)
# Copied: 2026-12-19

import re

# ==============================================================================
# From pipeline/04_post-processing/postprocess_results.py
# ==============================================================================

FIELD_MAPPING_TO_ENGLISH = {
    "sequence_id": "sequence_id",
    "activity": "activity",
    "date": "date",
    "commissions": "commissions",
    "sede": "procedural_mode",
    "persons": "sponsors",
    "co_firmatari": "has_co_sponsors",
    "con_modificazioni": "with_amendments",
    "atti_unificati": "unified_bills",
    "chamber": "chamber",
}
FIELD_MAPPING_TO_ITALIAN = {en: it for it, en in FIELD_MAPPING_TO_ENGLISH.items()}

ACTIVITY_TO_ENGLISH = {
    "presentazione": "presentation",
    "assegnazione": "assignment",
    "richiesta_parere": "opinion_request",
    "esame_commissione": "committee_examination",
    "esame_aula": "floor_examination",
    "approvazione": "approval",
    "relazione": "report",
    "stralcio": "severance",
}
ACTIVITY_TO_ITALIAN = {en: it for it, en in ACTIVITY_TO_ENGLISH.items()}

PROCEDURAL_MODE_TO_ENGLISH = {
    "referente": "referral",
    "legislativa": "legislative",
    "deliberante": "deliberative",
    "redigente": "drafting",
    "consultiva": "advisory",
}
PROCEDURAL_MODE_TO_ITALIAN = {en: it for it, en in PROCEDURAL_MODE_TO_ENGLISH.items()}

ROMAN_TO_ARABIC = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10,
    "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15
}

TITLES_REGEX = re.compile(
    r'^(?:(?:sen|on)\.|\b(?:senatore|onorevole|ministro\s+della\s+\w+|ministro\s+degli\s+\w+|ministro\s+per\s+\w+|ministro|presidente\s+del\s+consiglio(?:\s+dei\s+ministri)?|presidente)\b)\s*',
    re.IGNORECASE
)


def canonicalize_commission_name(c_text: str) -> str:
    """
    - Convert roman, cardinal or ordinal numbers to the canonical UPPERCASE form "COMMISSIONE X".
    - Keep unnumbered bodies, strictly in UPPERCASE (e.g. "GIUNTA PER IL REGOLAMENTO").
    """
    if not isinstance(c_text, str) or not c_text.strip():
        return c_text

    text = c_text.strip()
    text_no_parentheses = re.sub(r'\s*\([^)]*\)', '', text).strip()

    roman_match = re.search(r'\b(XV|XIV|XIII|XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)\b', text_no_parentheses, re.IGNORECASE)
    if roman_match and re.search(r'commissione', text_no_parentheses, re.IGNORECASE):
        rom = roman_match.group(1).upper()
        if rom in ROMAN_TO_ARABIC:
            return f"COMMISSIONE {ROMAN_TO_ARABIC[rom]}"

    arabic_match = re.search(r'\b(\d{1,2})\b', text_no_parentheses)
    if arabic_match and (re.search(r'commissione', text_no_parentheses, re.IGNORECASE) or text_no_parentheses.upper().startswith("COMMISSIONE")):
        return f"COMMISSIONE {arabic_match.group(1)}"

    text_clean = re.sub(r'^(alla|dalla|delle|della|la|il|del|dal)\s+', '', text_no_parentheses, flags=re.IGNORECASE).strip()
    return text_clean.upper()


def clean_persons(ev: dict) -> list:
    """
    Strip honorific titles and spurious phrases ("ED ALTRI"); keep NAME SURNAME in UPPERCASE.
    """
    cleaned = []
    for p in ev.get("persons") or []:
        if not isinstance(p, str) or not p.strip():
            continue
        p_clean = TITLES_REGEX.sub('', p).strip()
        p_clean = re.sub(r'[\(\)]', '', p_clean).strip()
        p_clean = re.sub(r'\b(ed\s+altri|ed\.\s*altri)\b.*$', '', p_clean, flags=re.IGNORECASE).strip()
        p_clean = re.sub(r'\s+', ' ', p_clean).upper()
        if p_clean and p_clean not in cleaned:
            cleaned.append(p_clean)
    return cleaned


# ==============================================================================
# From pipeline/04_post-processing/build_master_bill_registry.py
# ==============================================================================

MONTHS_IT = {
    'gennaio': '01', 'febbraio': '02', 'marzo': '03', 'aprile': '04',
    'maggio': '05', 'giugno': '06', 'luglio': '07', 'agosto': '08',
    'settembre': '09', 'ottobre': '10', 'novembre': '11', 'dicembre': '12'
}
