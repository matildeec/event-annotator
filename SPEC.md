# Event Annotator — Specification (v1)

Status: **M1 implemented and tested** (36 pytest tests passing); M2 and M3 planned.
Working name: **Event Annotator**. Standalone public repository for annotating procedural events in Italian legislation (*lavori preparatori*).

## 1. Purpose

A local web tool for annotating **ordered sequences of procedural events** in Italian legislative texts, compatible with the dataset *"The Italian lawmaking process: a unified and structured dataset"* (repository `TheItalianLawmakingProcessDataset`, below "the dataset repository").

Design goal: **the fast path is the correct path, with zero automation bias.** Structured UI controls (activity keys `1–8`, Italian `GG · Mese · AAAA` date picker, `1–14` committee toggles, auto-uppercased chips, real-time Pydantic validation) eliminate transcription errors without relying on regex/LLM prefill that could inflate inter-annotator agreement. (Motivation: the dataset's 100-law reference was hand-edited in JSON and contained 71 transcription errors across 29 laws.)

**Two UI modes + one CLI analysis workflow:**

| Workflow | Input | What the user does |
|---|---|---|
| **annotate** (UI) | texts CSV (uploaded from browser or via `annotator init`) | reads each law and records events from scratch (blind by construction) |
| **review** (UI, M2) | texts CSV + 1 annotation file (+ optional `notes.csv`) | reviews, corrects, or adjudicates disagreements shown as badges/filters |
| **agreement** (CLI, M3) | texts CSV + ≥2 frozen annotation files | computes IAA metrics, CIs, confusion matrices, and exports `disagreements.csv` (usable directly as `notes.csv` in review mode) |

## 2. Non-goals (v1)

- **No generic profile engine**: v1 is built directly for Italian lawmaking using Python/Pydantic schemas. Generalization happens only if a second domain is needed.
- **No regex/model prefill in v1**: deferred to avoid automation bias in blind IAA studies; transcription errors are prevented via guided UI widgets and live schema validation instead.
- **No third UI for compare/adjudication**: agreement is computed via CLI; adjudication reuses `review` mode fed with `disagreements.csv`.
- **No hosting, accounts, or network access**: binds to `127.0.0.1` only; all data stays on disk.
- **No hidden inputs**: in `annotate` mode the server only opens the texts CSV and the user's own outputs (blind by construction). Starting `review` from a model output is allowed, recorded as `"blind": false`, and flagged in the UI.
- **No keystroke logging, mouse tracking, or granular field telemetry**.
- **No Node.js, npm, build step, or CDN**: pure Python backend + Vue 3 browser build vendored locally.
- **No runtime dependency on the dataset repository** (section 11).

## 3. Architecture and Stack

- **Python 3.10+**, packaged via `pyproject.toml` (`pip install -e .`, `pip install -e ".[dev]"`, `pip install -e ".[agreement]"`), console entry point `annotator`.
- **Backend**: **FastAPI + Uvicorn + Pydantic v2** — concise routing, automatic request/response typing, and single-source-of-truth schema validation.
- **Agreement extra** (`[agreement]`): `numpy`, `scipy` (Hungarian assignment, bootstrap). `annotate` and `review` work without it.
- **Frontend**: **Vue 3** (`vue.esm-browser.prod.js`, MIT, vendored in `annotator/static/vendor/`), one HTML file, ES2020 JS module, one CSS file. Zero build step, works offline in current Chrome, Firefox, and Safari.
- **License**: MIT (matching the dataset repository).

```
event-annotator/
  pyproject.toml, README.md, LICENSE, SPEC.md, .gitignore
  annotator/
    __main__.py, cli.py      # init, serve, export, freeze (M3: agreement)
    server.py                # FastAPI app, launcher + locked mode, API routes, static files
    models.py                # Pydantic schemas (Event, CaseAnnotation, validation)
    project.py               # project.json, mode derivation, reproducible random assignments
    storage.py               # atomic JSON writes, .bak backup, sidecars, export, freeze
    segment.py               # Chamber section splitting with exact CSV offsets
    checks.py                # non-blocking warnings (vendored flag.py + heuristics + date spans)
    guidelines.md            # annotation codebook rendered in UI Guidelines modal
    vendored/                # minimal copied code from dataset repo + VENDORED.md
    static/
      index.html
      app.js
      style.css
      vendor/vue.esm-browser.prod.js
    adapters.py              # (M2) loaders for gold_standard, dataset JSONL, extraction JSONL
    agreement.py             # (M3) Jaccard, alignment, F1, kappa, bootstrap, disagreements.csv
  tests/
```

CLI entry points:
```bash
annotator serve                                                        # web launcher (upload CSV / resume / export)
annotator init --texts <csv> --users A B C D --per-doc 2 --seed 2027 --out <dir>
annotator serve --project <dir>/project.json --user <ID>               # locked blind session
annotator export --project <dir>/project.json --user <ID> --output <file.json>
annotator freeze --project <dir>/project.json
annotator agreement --texts <csv> --files <dir>/frozen/*.json --out <report_dir>   # M3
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

### 4.2 Annotation Rules (`annotator/guidelines.md`)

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

- **Sections** (`segment.py`): split at `Camera dei deputati (atto n. ...):` / `Senato della Repubblica (atto n. ...):` (tolerate typos such as `"Sentato"`), mapped to `camera` / `senato`, preserving exact CSV character offsets. No sentence splitting (keeps browser offset computation simple and exact).
- **Strata** (for agreement/bootstrap in M3): `legislature <= 12` → `"pre-1996"`, otherwise `"post-1996"`.

## 5. Data and Project Files

### 5.1 Inputs

- **Texts CSV** (required): columns `case_id` and `lavori_preparatori` (overridable). Extra columns (`titolo`, `data`, `num_articoli`, `descrizione`, `legislature`) are preserved as metadata; `data` is labeled `G.U.` (Gazzetta Ufficiale publication date, not an event).
- **Annotation file** (optional, M2 `review`): native format, or converted on load via `adapters.py`:
  - published event log `dataset/preparatory_work.jsonl` (`law_id`, `events`, English keys/values);
  - raw LLM extraction JSONL (`id`, `output.events` or `output.eventi`).
- **Notes CSV** (optional, M2 `review`): columns `doc_id,ref_event,pred_event,attribute,verdict,note` (accept `law_id` alias).

### 5.2 Project Configuration (`project.json`)

Created either by `annotator init` or via the browser CSV launcher (stored in `./annotator_projects/<name>/`, excluded from git):
- 0 annotation files → `mode: "annotate"`, `blind: true`
- 1 annotation file → `mode: "review"`, `blind: false`

```json
{
  "name": "test60",
  "texts": {"path": "/abs/path/test_sample_60.csv", "id_column": "case_id", "text_column": "lavori_preparatori"},
  "annotation": null,
  "notes": null,
  "mode": "annotate",
  "blind": true,
  "assignments": {"A": ["092G0004"], "B": ["092G0004"]},
  "output_dir": "/abs/path/test60",
  "seed": 2027
}
```

Users only ever see documents listed in their `assignments`.

### 5.3 Outputs and Sidecars (all inside `output_dir`)

Input files are never modified. Per user `<ID>`:
- `annotation_<ID>.json`: working file in output schema format (only assigned documents).
- `annotation_<ID>.json.bak`: automatic backup of the previous saved state.
- `spans_<ID>.json`: `{"<case_id>": [{"sequence_id": 1, "spans": [[start, end], ...]}]}` (exact CSV character offsets).
- `status_<ID>.json`: per document `{"status": "todo|in_progress|done", "uncertain": false, "note": "", "started_at": "...", "updated_at": "..."}`.

## 6. User Interface (Vue 3)

### 6.1 Launcher Screen (when started with `annotator serve` without `--project`)
- Upload a local CSV (`file.text()` sent as JSON, zero extra backend dependencies), pick project name and user ID, and start immediately.
- Resume any saved project in the workspace folder with one click.
- Disabled (`403`) when launched in locked blind mode (`annotator serve --project ... --user ...`).

### 6.2 Fixed 2-Row Header
- **Row 1 (fixed dark navigation bar)**: `← Progetti` (when unlocked), project/user badge, centered document selector (`← [4 / 60 — 089G0172 (in_progress)] →`), error/warning pills, autosave indicator (tooltip shows exact disk path), **`Export JSON`** button, **`Guidelines`** button (`G`), and **`?`** shortcuts button.
- **Row 2 (law metadata & status)**: `case_id`, prominent **`Leg. <N>`** badge, law number, `G.U.` date, article count, plus `todo / in_progress / done` selector, `uncertain` toggle, and document note.

### 6.3 Left Panel: Text
- Top card showing the full, untruncated law description (`Oggetto della legge`).
- Sections grouped by `CAMERA` / `SENATO` badge; 1-to-1 display sanitization converts legacy control character `\x9b` to `°` while preserving exact CSV character offsets.
- **Warm yellow highlight** marks dates in the text not yet covered by any event date or linked phrase; disappears automatically as soon as that date is entered on an event card.
- **Soft blue highlight** marks phrases linked to events (vivid blue on hover/select; clicking selects the card).

### 6.4 Right Panel: Activity-Tailored Event Cards
- Quick-add bar `1–8` color-coded per activity + `Undo` / `Redo` (50 snapshots).
- Each card has a clean **card header** (`⋮⋮` drag-and-drop handle, `#N`, `activity`, `chamber` on the left; `Collega frase / + Frase`, `Scollega`, `Dup`, `×` on the right) and **structured fields below**:
  - **Date**: Italian 3-part selector `GG · Mese (gen..dic) · AAAA` + `×` clear button (days automatically clamped to month/leap year).
  - **Activity-specific visibility**: shows only relevant fields per activity (e.g., `presentazione` shows `Proponenti` + `co_firmatari`; `assegnazione` shows `Sede` + `Comm 1–14` + custom anchored `+ organo` dropdown; `richiesta_parere` shows fixed `consultiva` badge + `Comm`). Any non-empty field remains visible if activity is changed so no data is ever hidden.
  - **Auto-uppercase chips** (`persons`, `commissions`) committed on `Enter`, comma, or `blur` (zero lost inputs).
  - **Auto-scroll + focus on `GG`** on row creation and duplication (`Dup` / `Ctrl+D`) for rapid entry of consecutive examination dates.
- **Browser Export (`Export JSON`)**: validates all assigned documents and downloads `annotation_<ID>.json`; if errors exist, opens a clickable list of documents to fix plus a secondary option to download an unvalidated draft backup (`draft_annotation_<ID>.json`).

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

## 7. Validation (`models.py` + `checks.py`)

- **Errors** (block marking document `"done"` and block validated export):
  Pydantic validation in `models.py` (all 10 required keys, types, enums, real calendar date in `1948-01-01..2027-12-31`, uppercase, no `"ed altri"`, cross-field `sede` constraints) + document has 0 events.
- **Warnings** (never block, implemented in `checks.py`):
  - anomaly checks from vendored `flag.py` (sequence–date mismatch, chronology inversion, approval without prior committee/floor examination in the same chamber);
  - `date is None`;
  - dates in the text not yet covered by an event date or linked phrase;
  - `esame_aula` without `approvazione` in the same chamber, or plenary `approvazione` (no `commissions` and `sede` not `deliberante`/`legislativa`) without `esame_aula`;
  - duplicate identical events;
  - `con_modificazioni=True` outside `approvazione`;
  - title prefixes (`ON.`, `SEN.`, `MINISTRO`, ...) in `persons` via vendored `TITLES_REGEX`.

Parity requirement (M2): on the dataset repository's `gold_standard.json`, validation must reject exactly the events rejected by `verify_event_schema` (two events in `088G0216` missing keys) and nothing else.

## 8. Persistence and Safety

- Debounced autosave (500 ms) via `PUT /api/doc/{doc_id}` protected by a `threading.Lock`, with a `beforeunload` warning while saving.
- Atomic writes (`tempfile` + `os.fsync` + `os.replace`) keeping a `.bak` copy of the previous state.
- Reopening the app restores the last document; if `status="done"` is sent while validation errors exist, edits are still saved and status stays `"in_progress"` (`done_blocked: true`).

## 9. Freeze, Agreement, and Adjudication (CLI)

### 9.1 Freeze (implemented in M1)
`annotator freeze --project <dir>/project.json` copies every user's working annotation file into `output_dir/frozen/` and writes SHA-256 checksums to `frozen/manifest.json`. Run once blind annotation finishes and before any discussion.

### 9.2 Agreement & Adjudication (M3)
`annotator agreement` verifies frozen SHA-256 hashes and computes metrics matching the dataset repository's evaluation scripts:
- **Canonical form** (excludes `sequence_id`): `activity`, `sede`, `chamber` stripped & lowercased; `commissions`, `persons` stripped, uppercased, sorted tuples; `atti_unificati` stripped, sorted tuple; `date` stripped; booleans as `bool`; `null` stays `null`.
- **Exact Jaccard per document**: set of canonical events, `|A ∩ B| / |A ∪ B|` (`1.0` if both empty), averaged over documents.
- **Hungarian alignment**: maximize matching canonical attributes; retain pairs matching on `activity` or `date`.
- **Per-attribute precision, recall, micro-F1** + **Cohen's kappa** on `activity` over aligned pairs + **stratified bootstrap CIs** (10,000 resamples within `pre-1996`/`post-1996` strata, percentiles 2.5/97.5, seed `42`).
- Outputs `agreement.csv`, `agreement.txt`, and `disagreements.csv` formatted directly as a `review`-mode `notes.csv` so adjudication runs inside `review` mode without a third UI.

## 10. HTTP API (`127.0.0.1` only)

| Method & Path | Purpose |
|---|---|
| `GET /api/projects` | launcher: list saved projects in workspace (`locked: true` hides workspace) |
| `POST /api/projects/upload` | launcher: create project from uploaded CSV text (`403` when locked) |
| `POST /api/projects/open` | launcher: activate a saved project (`403` when locked) |
| `POST /api/projects/close` | launcher: return to project picker (`403` when locked) |
| `GET /api/project` | active project metadata, user, mode, blind, locked, output path, enums, document list, guidelines |
| `GET /api/doc/{doc_id}` | text, metadata, chamber sections, date entries, events, spans, status, validation (`403` if unassigned) |
| `PUT /api/doc/{doc_id}` | save events, spans, status atomically; return validation |
| `POST /api/validate` | validate events list → per-row errors and warnings |
| `GET /api/export` | download validated JSON (`400` with structured error list if invalid; `?draft=true` for unvalidated draft) |

Strict path containment: reject `..` or absolute paths; serve only files inside the workspace/project directory and declared inputs.

## 11. Relationship with the Dataset Repository

- **No runtime dependency**: this repo never imports from `TheItalianLawmakingProcessDataset`.
- **Minimal vendored code** in `annotator/vendored/` with `VENDORED.md` (pinned commit `d9a1cf076f668f47f64edb4246db70f665d153d9`, branch `reviewer-revisions`):
  - `flag.py` (whole file, stdlib only);
  - `text_rules.py`: `FIELD_MAPPING_*`, `ACTIVITY_*`, `PROCEDURAL_MODE_*`, `ROMAN_TO_ARABIC`, `TITLES_REGEX`, `canonicalize_commission_name`, `clean_persons`, `MONTHS_IT`.
- **Parity & drift tests** (M2/M3) run when `DATASET_REPO` is set in the environment (skipped cleanly otherwise).

## 12. Tests and Acceptance Criteria

Automated (`pytest`):
- **M1 (implemented, 36 tests passing)**:
  - Schema & validation (`test_models.py`): key order, missing keys rejected, calendar date bounds, uppercase & `"ed altri"`, cross-field `sede` constraints, empty/mixed document validation.
  - Section segmentation (`test_segment.py`): Camera/Senato + typo tolerance, exact character offsets.
  - Project & storage (`test_project_storage.py`): balanced reproducible assignments, mode derivation, atomic save + `.bak`, byte-compatible export, freeze SHA-256 manifest, invalid export refusal.
  - Warnings (`test_checks.py`): `flag.py` anomalies, committee approval with `sede=null`, title prefix warning, duplicates, uncovered date detection.
  - Server & security (`test_server.py`): blindness/403 on unassigned docs, `done_blocked` on errors, launcher upload/resume/export (valid, 400 errors, draft), locked-mode 403, path traversal rejection.
- **M2/M3 (planned, parity tests gated on `DATASET_REPO`)**:
  - Adapters parity (`gold_standard.json`, `preparatory_work.jsonl`, extraction JSONL).
  - Round-trip byte-identity and validation parity on `gold_standard.json`.
  - Agreement parity (`0.9273` mean Jaccard, per-attribute P/R to 4 decimals), partial coverage, tampered frozen file refusal, and `disagreements.csv` → `review` integration.

## 13. Milestones

1. **M1 — Annotate MVP (done)**: Pydantic schema, chamber segmentation, non-blocking warnings, FastAPI server (launcher + locked blind mode), modern Vue 3 UI (2-row fixed header, Italian date picker, activity-tailored cards, drag-and-drop, text linking, formatted Guidelines modal, browser Export JSON), atomic autosave, `freeze`, 36 tests.
2. **M2 — Review & Adapters**: `review` mode, `notes.csv` badges/filters, dataset/extraction adapters, `DATASET_REPO` parity tests.
3. **M3 — Agreement & Release**: `agreement.py` CLI + `disagreements.csv` adjudication bridge, `demo/` sample dataset, `README.md` with quickstart, v1.0 tag.
