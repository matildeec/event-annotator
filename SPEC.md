# Event Annotator — Specification (v1)

Status: **M1 implemented**, migrated to a static web app for GitHub Pages (no server); M2 partially done (review mode, adapters); M3 planned.
Working name: **Event Annotator**. Standalone public repository for annotating procedural events in Italian legislation (*lavori preparatori*).

## 1. Purpose

A static web app (GitHub Pages, runs entirely in the browser) for annotating **ordered sequences of procedural events** in Italian legislative texts, compatible with the dataset *"The Italian lawmaking process: a unified and structured dataset"* (repository `TheItalianLawmakingProcessDataset`, below "the dataset repository").

Design goal: **the fast path is the correct path, with zero automation bias.** Structured UI controls (activity keys `1–8`, Italian `GG · Mese · AAAA` date picker, `1–14` committee toggles, auto-uppercased chips, real-time Pydantic validation) eliminate transcription errors without relying on regex/LLM prefill that could inflate inter-annotator agreement. (Motivation: the dataset's 100-law reference was hand-edited in JSON and contained 71 transcription errors across 29 laws.)

**Two UI modes + one CLI analysis workflow:**

| Workflow | Input | What the user does |
|---|---|---|
| **annotate** (UI) | the annotator's own texts CSV (from `annotator split`) | reads each law and records events from scratch (blind by construction) |
| **review** (UI) | texts CSV + 1 native annotation JSON (+ optional `notes.csv`) | reviews, corrects, or adjudicates disagreements shown as badges/filters |
| **agreement** (CLI, M3) | texts CSV + ≥2 frozen annotation files | computes IAA metrics, CIs, confusion matrices, and exports `disagreements.csv` (usable directly as `notes.csv` in review mode) |

## 2. Non-goals (v1)

- **No generic profile engine**: v1 is built directly for Italian lawmaking using Python/Pydantic schemas. Generalization happens only if a second domain is needed.
- **No regex/model prefill in v1**: deferred to avoid automation bias in blind IAA studies; transcription errors are prevented via guided UI widgets and live schema validation instead.
- **No third UI for compare/adjudication**: agreement is computed via CLI; adjudication reuses `review` mode fed with `disagreements.csv`.
- **No backend, accounts, or network access**: the page is static; CSV and annotations never leave the browser (localStorage + downloaded files).
- **No hidden inputs**: blindness comes from `annotator split` giving each annotator a CSV with only their laws. Starting `review` from an existing annotation file is allowed, recorded as `"blind": false`, and flagged in the UI.
- **No keystroke logging, mouse tracking, or granular field telemetry**.
- **No npm, build step, or CDN**: Vue 3 browser build vendored locally. Node.js is used only to run the JS unit tests.
- **No runtime dependency on the dataset repository** (section 11).

## 3. Architecture and Stack

Two parts, no server:

- **`docs/` — web app for annotators (GitHub Pages)**: `index.html`, `app.js` (Vue 3 UI), `logic.js` (pure functions: CSV parsing, Camera/Senato segmentation, date highlighting, schema validation ported from `models.py`, non-blocking warnings, export and draft files), `style.css`, `guidelines.md`, `vendor/vue.esm-browser.prod.js`. Publish with *Settings → Pages → Deploy from a branch → `main` / `docs`*. Locally: `python -m http.server -d docs` then open `http://127.0.0.1:8000` (ES modules do not load from `file://`).
- **`annotator/` — Python CLI for the coordinator** (Python 3.10+, `pip install -e .`, only dependency Pydantic v2): splitting texts, authoritative validation of returned files, format conversion, freezing, and (M3) agreement.

```
event-annotator/
  pyproject.toml, SPEC.md, .gitignore
  docs/                      # GitHub Pages site (see above)
  annotator/
    __main__.py, cli.py      # split, validate, convert, freeze (M3: agreement)
    models.py                # Pydantic schemas (authoritative validation)
    project.py               # load_texts, reproducible assignments, split_texts
    storage.py               # byte-compatible JSON, validate_annotation_file, freeze
    checks.py                # non-blocking warnings (vendored flag.py + heuristics)
    adapters.py              # native JSON, dataset JSONL, extraction JSONL, notes CSV
    vendored/                # minimal copied code from dataset repo + VENDORED.md
  tests/
    fixtures/validation_cases.json   # shared by pytest and the JS tests (parity)
    logic.test.mjs                   # node --test tests/logic.test.mjs
```

CLI entry points:
```bash
annotator split --texts all.csv --users A B C D --per-doc 2 --seed 2027 --out batch/   # texts_<ID>.csv + assignments.json
annotator validate --texts batch/texts_A.csv --annotation annotation_A.json             # exit 1 on errors
annotator convert --input preparatory_work.jsonl --output native.json                  # JSONL -> JSON the web app reads
annotator freeze --files annotation_*.json --out frozen/                               # copies + SHA-256 manifest
annotator agreement --texts <csv> --files frozen/*.json --out <report_dir>             # M3
```

## 4. Domain Schema and Guidelines

### 4.1 Event Schema (`models.py`)

Field order matches `pipeline/data/gold_standard.json` in the dataset repository (byte-compatible output: `indent=2`, `ensure_ascii=False`, no trailing newline). All 10 keys are required (no defaults) so missing keys are strictly rejected:

| Attribute | Type | Rules / Allowed values |
|---|---|---|
| `sequence_id` | `int` | Assigned automatically `1..n` from row order (never hand-edited) |
| `activity` | `enum` (req.) | `presentazione`, `assegnazione`, `richiesta_parere`, `esame_commissione`, `relazione`, `esame_aula`, `approvazione`, `stralcio` (order = keys `1–8`) |
| `date` | `str \| null` | Valid ISO calendar date `YYYY-MM-DD`, range `1948-01-01`..`2027-12-31`; `null` only if text gives no date |
| `commissions` | `list[str]` | Uppercase; numbered committees formatted as `COMMISSIONE <arabic>`; unnumbered bodies in source wording uppercase |
| `sede` | `enum \| null` | `referente`, `legislativa`, `deliberante`, `redigente`, `consultiva` |
| `persons` | `list[str]` | Uppercase, name + surname, no titles, must not contain `"ed altri"` (case-insensitive) |
| `co_firmatari` | `bool` | `true` only if "ed altri" or similar |
| `con_modificazioni` | `bool` | `true` if approved "con modificazioni" |
| `atti_unificati` | `list[str]` | Numbers of bills merged into the main bill |
| `chamber` | `enum` (req.) | `camera`, `senato` (defaulted from text section) |

Cross-field schema constraints (enforced by Pydantic):
- `activity == "richiesta_parere"` ⇒ `sede == "consultiva"`
- `activity in {"presentazione", "esame_aula", "relazione"}` ⇒ `sede is None`

Output JSON envelope:
```json
{
  "casi": [
    {
      "case_id": "088G0238",
      "eventi": [
        {
          "sequence_id": 1,
          "activity": "presentazione",
          "date": "1988-01-18",
          "commissions": [],
          "sede": null,
          "persons": ["ANDREOTTI"],
          "co_firmatari": false,
          "con_modificazioni": false,
          "atti_unificati": [],
          "chamber": "senato"
        }
      ]
    }
  ]
}
```

### 4.2 Annotation Rules (`docs/guidelines.md`)

Aligned with Table 5 (Codebook) and `event_extraction_instruct.txt`:
1. One date per event (`"3 e 4 maggio"` = 2 events; days inherit following month and year).
2. Different activities on the same day are separate events.
3. Assignment with opinions = one `assegnazione` (lead committee) + one `richiesta_parere` (consulted committees, same day, `sede="consultiva"`). `"Trasferito"` = `assegnazione`. Unnumbered bodies use **source wording uppercase** (matching `event_extraction_instruct.txt` and `postprocess_results.py`, e.g., `COMMISSIONE PER LE QUESTIONI REGIONALI`).
4. Any discussion, examination, or vote in Aula/Assemblea = `esame_aula`, always separate from `approvazione`.
5. Ignore `"Avvertenze"`, Gazzetta Ufficiale, entry into force, coordination notes.
6. `sede`: `richiesta_parere` → `consultiva`; `presentazione`/`esame_aula`/`relazione` → `null`; other activities → only if explicitly stated in the event's sentence, never inherited.
7. `stralcio`: recorded both when a bill originates from a severance (*"risultante dallo stralcio..."*) and when part of a bill is severed (*"deliberato lo stralcio..."*).
8. `persons`: name and surname in uppercase, no titles, no `"ed altri"`, never extract merged-bill sponsors.

Remaining open guideline decisions (documented in `guidelines.md`, not hard-coded):
- `sede` on committee approval in `"esaminato, in sede legislativa, e approvato"`.
- Whether `atti_unificati` is recorded only on the unifying approval (as in the prompt example) or also on subsequent events.
- Multiple reports on the same day: one event or one per report.
- Parent bill approval mentioned inside a severance sentence: record or omit.

### 4.3 Segmentation and Strata

- **Sections** (`docs/logic.js`, `segmentText`): split at `Camera dei deputati (atto n. ...):` / `Senato della Repubblica (atto n. ...):` (tolerate typos such as `"Sentato"` and a colon before the parenthesis, `Camera dei deputati: (atto n. ...).`), mapped to `camera` / `senato`, preserving exact CSV character offsets. No sentence splitting. Offsets are JavaScript string indices (UTF-16 code units), the same unit used by text selections.
- **Strata** (for agreement/bootstrap in M3): `legislature <= 12` → `"pre-1996"`, otherwise `"post-1996"`.

## 5. Data Files

### 5.1 Inputs

- **Texts CSV** (required): columns `case_id` and `lavori_preparatori` (overridable in the UI). Extra columns (`titolo`, `data`, `num_articoli`, `descrizione`, `legislature`) are shown as metadata; `data` is labeled `G.U.` (Gazzetta Ufficiale publication date, not an event). Each annotator receives their own `texts_<ID>.csv` from `annotator split` (rows copied verbatim).
- **Annotation file** (optional, `review`): native JSON `{"casi": [...]}`. Dataset `preparatory_work.jsonl` and raw LLM extraction JSONL are converted first with `annotator convert`.
- **Notes CSV** (optional, `review`): columns `doc_id,ref_event,pred_event,attribute,verdict,note` (accept `law_id` alias).

### 5.2 Outputs (downloaded from the browser)

- **`annotation_<ID>.json`** — validated final export, byte-compatible with `gold_standard.json`. Blocked while any law has errors or no events. This is what the annotator sends back.
- **`bozza_<ID>.json`** — work file to resume later or on another computer: `{"format": "event-annotator-work", "version": 1, "user", "csv_name", "csv_sha256", "mode", "blind", "spans", "status", "notes", "casi": [...]}`. It is also a native annotation file, so `annotator validate` accepts it. `spans` = `{"<case_id>": [{"sequence_id": 1, "spans": [[start, end], ...]}]}`; `status` = per law `{"status": "todo|in_progress|done", "uncertain", "note", "started_at", "updated_at"}`.

### 5.3 Coordinator files

`annotator split` writes `assignments.json` (`source`, `users`, `per_doc`, `seed`, `assignments`) next to the per-user CSVs, so assignments are reproducible and documented.

## 6. User Interface (Vue 3)

### 6.1 Home Screen
- **Continua il lavoro**: shown when this browser holds a saved session (one slot): CSV name, annotator ID, laws done, last change, and a warning if changes have not been downloaded as a draft.
- **Inizia / riprendi da file**: texts CSV (required), optional JSON (a draft → resume with spans/status/notes; a native annotation file → `review` mode, `blind: false`, with optional notes CSV), annotator ID, advanced column names. Replacing a session with undownloaded changes asks for confirmation; a draft made from a different CSV (SHA-256 mismatch) asks before loading.

### 6.2 Fixed 2-Row Header
- **Row 1 (fixed dark navigation bar)**: `← Home`, CSV/user badge, centered document selector (`← [4 / 60 — 089G0172 (in_progress)] →`), error/warning pills, autosave indicator, **`Bozza`** (downloads the work file; a dot marks undownloaded changes), **`Export JSON`**, **`Guidelines`** (`G`), and **`?`** shortcuts button.
- **Row 2 (law metadata & status)**: `case_id`, prominent **`Leg. <N>`** badge, law number, `G.U.` date, article count, plus `todo / in_progress / done` selector, `uncertain` toggle, and document note.

### 6.3 Left Panel: Text
- Top card showing the full, untruncated law description (`Oggetto della legge`).
- Sections grouped by `CAMERA` / `SENATO` badge; 1-to-1 display sanitization converts legacy control character `\x9b` to `°` while preserving exact CSV character offsets.
- **Warm yellow highlight** marks every date mention in the text (readability aid only, no coverage check).
- **Soft blue highlight** marks phrases linked to events (vivid blue on hover/select; clicking selects the card).

### 6.4 Right Panel: Activity-Tailored Event Cards
- Quick-add bar `1–8` color-coded per activity + `Undo` / `Redo` (50 snapshots).
- Each card has a clean **card header** (`⋮⋮` drag-and-drop handle, `#N`, `activity`, `chamber` on the left; `Collega frase / + Frase`, `Scollega`, `Dup`, `×` on the right) and **structured fields below**:
  - **Date**: Italian 3-part selector `GG · Mese (gen..dic) · AAAA` + `×` clear button (days automatically clamped to month/leap year).
  - **Activity-specific visibility**: shows only relevant fields per activity (e.g., `presentazione` shows `Proponenti` + `co_firmatari`; `assegnazione` shows `Sede` + `Comm 1–14` + custom anchored `+ organo` dropdown; `richiesta_parere` shows fixed `consultiva` badge + `Comm`). Any non-empty field remains visible if activity is changed so no data is ever hidden.
  - **Auto-uppercase chips** (`persons`, `commissions`) committed on `Enter`, comma, or `blur` (zero lost inputs).
  - **Auto-scroll + focus on `GG`** on row creation and duplication (`Dup` / `Ctrl+D`) for rapid entry of consecutive examination dates.
- **Browser Export (`Export JSON`)**: validates all documents and downloads `annotation_<ID>.json`; if errors exist, opens a clickable list of documents to fix plus an option to download the work file (`bozza_<ID>.json`).

### 6.5 Keyboard Shortcuts

| Key | Action |
|---|---|
| `1–8` | Create event of the n-th activity from current text selection |
| `L` | Link current text selection to selected event |
| `J` / `K` | Next / previous event |
| `Alt+↑` / `Alt+↓` | Move event up / down (alongside `⋮⋮` drag-and-drop) |
| `Ctrl/Cmd+D` | Duplicate event (focuses day selector) |
| `Ctrl/Cmd+Z` / `Shift+Ctrl/Cmd+Z` | Undo / redo |
| `Ctrl/Cmd+←` / `→` | Previous / next document |
| `Del` | Delete selected event (undoable) |
| `G` | Open / close Guidelines & Codebook |
| `?` | Open / close Shortcuts & file path |

## 7. Validation

- **In the browser** (`docs/logic.js`), live while annotating:
  - **Errors** (block marking a law `done` and block export): port of the Pydantic rules in `models.py` (all 10 keys, no extra keys, types, enums, real calendar date in `1948-01-01..2027-12-31`, uppercase, no `"ed altri"`, cross-field `sede` constraints) + law with 0 events.
  - **Warnings** (never block): `date is None`; `esame_aula` without `approvazione` in the same chamber, or plenary `approvazione` without `esame_aula`; duplicate identical events; `con_modificazioni=True` outside `approvazione`; title prefixes in `persons`.
- **In the CLI** (`annotator validate`), authoritative, on every returned file: Pydantic `models.py` + every law of the annotator's CSV must be present + all warnings above **plus** the vendored `flag.py` anomaly checks (sequence–date mismatch, chronology inversion, approval without prior committee/floor examination).
- **Parity**: `tests/fixtures/validation_cases.json` runs in both pytest and `node --test`. Known difference: Pydantic's lax mode also accepts e.g. `"true"` for a boolean; the UI cannot produce such values.

Parity requirement (M2): on the dataset repository's `gold_standard.json`, validation must reject exactly the events rejected by `verify_event_schema` (two events in `088G0216` missing keys) and nothing else.

## 8. Persistence and Safety

- Debounced autosave (500 ms) of the whole session into `localStorage` (one slot: CSV text + annotations, spans, status, notes); pending changes are flushed on page close.
- The browser cannot write to disk: the downloaded **draft** is the durable copy. The UI marks undownloaded changes and the help dialog says to download the draft at the end of each session. If `localStorage` is full, the save indicator says so.
- If `status="done"` is set while validation errors exist, edits are still saved and status stays `"in_progress"`.

## 9. Freeze, Agreement, and Adjudication (CLI)

### 9.1 Freeze
`annotator freeze --files annotation_*.json --out frozen/` copies the returned (validated) files and writes SHA-256 checksums to `frozen/manifest.json`. Run once blind annotation finishes and before any discussion.

### 9.2 Agreement & Adjudication (M3)
`annotator agreement` verifies frozen SHA-256 hashes and computes metrics matching the dataset repository's evaluation scripts:
- **Canonical form** (excludes `sequence_id`): `activity`, `sede`, `chamber` stripped & lowercased; `commissions`, `persons` stripped, uppercased, sorted tuples; `atti_unificati` stripped, sorted tuple; `date` stripped; booleans as `bool`; `null` stays `null`.
- **Exact Jaccard per document**: set of canonical events, `|A ∩ B| / |A ∪ B|` (`1.0` if both empty), averaged over documents.
- **Hungarian alignment**: maximize matching canonical attributes; retain pairs matching on `activity` or `date`.
- **Per-attribute precision, recall, micro-F1** + **Cohen's kappa** on `activity` over aligned pairs + **stratified bootstrap CIs** (10,000 resamples within `pre-1996`/`post-1996` strata, percentiles 2.5/97.5, seed `42`).
- Outputs `agreement.csv`, `agreement.txt`, and `disagreements.csv` formatted directly as a `review`-mode `notes.csv` so adjudication runs inside `review` mode without a third UI.

## 10. Relationship with the Dataset Repository

- **No runtime dependency**: this repo never imports from `TheItalianLawmakingProcessDataset`.
- **Minimal vendored code** in `annotator/vendored/` with `VENDORED.md` (pinned commit `d9a1cf076f668f47f64edb4246db70f665d153d9`, branch `reviewer-revisions`):
  - `flag.py` (whole file, stdlib only);
  - `text_rules.py`: `FIELD_MAPPING_*`, `ACTIVITY_*`, `PROCEDURAL_MODE_*`, `ROMAN_TO_ARABIC`, `TITLES_REGEX`, `canonicalize_commission_name`, `clean_persons`, `MONTHS_IT`.
- **Parity & drift tests** (M2/M3) run when `DATASET_REPO` is set in the environment (skipped cleanly otherwise).

## 11. Tests and Acceptance Criteria

Automated:
- **pytest** (`tests/`): schema & validation (`test_models.py`), warnings (`test_checks.py`), adapters and notes (`test_adapters_review.py`), assignments, `split`, `validate` (incl. browser draft files), byte-compatible format and freeze (`test_project_storage.py`), shared validation cases; parity tests gated on `DATASET_REPO` (`test_parity.py`).
- **node** (`node --test tests/logic.test.mjs`): CSV parsing (quotes, newlines, BOM, duplicates), Camera/Senato segmentation with exact offsets, date mentions, warnings, export blocking/renumbering/format, draft round-trip, notes CSV, shared validation cases.
- **M3 (planned)**: agreement parity (`0.9273` mean Jaccard, per-attribute P/R to 4 decimals), partial coverage, tampered frozen file refusal, and `disagreements.csv` → `review` integration.

## 12. Milestones

1. **M1 — Annotate MVP (done)**: Pydantic schema, chamber segmentation, non-blocking warnings, Vue 3 UI (2-row fixed header, Italian date picker, activity-tailored cards, drag-and-drop, text linking, Guidelines modal, Export JSON), `freeze`. Migrated from a FastAPI server to a static GitHub Pages app + coordinator CLI (`split`, `validate`, `convert`).
2. **M2 — Review & Adapters**: `review` mode, `notes.csv` badges/filters, dataset/extraction adapters, `DATASET_REPO` parity tests.
3. **M3 — Agreement & Release**: `agreement.py` CLI + `disagreements.csv` adjudication bridge, `demo/` sample dataset, `README.md` with quickstart, v1.0 tag.
