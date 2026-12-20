# Vendored verbatim excerpts from TheItalianLawmakingProcessDataset
# Source: pipeline/04_post-processing/postprocess_results.py (only the parts this project uses)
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

TITLES_REGEX = re.compile(
    r'^(?:(?:sen|on)\.|\b(?:senatore|onorevole|ministro\s+della\s+\w+|ministro\s+degli\s+\w+|ministro\s+per\s+\w+|ministro|presidente\s+del\s+consiglio(?:\s+dei\s+ministri)?|presidente)\b)\s*',
    re.IGNORECASE
)
