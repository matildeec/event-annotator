# Italian Lawmaking Event Annotator

[![Live Demo](https://img.shields.io/badge/DEMO-LAUNCH_LIVE-success?style=for-the-badge&logo=github)](https://matildeec.github.io/italian-lawmaking-event-annotator/)

---
**Developed by:** [Matilde Contestabile](https://github.com/matildeec) \
**License:** [MIT](LICENSE)

---

## Project Description

**Italian Lawmaking Event Annotator** is a browser tool to reconstruct, by hand, the **legislative process (*iter legis*) of Italian laws** from the text of their *lavori preparatori* (preparatory works). Each law becomes an ordered sequence of procedural events: presentation, assignment to committees, requests for opinions, committee and floor examination, reports, approval and severance, each with its date, chamber, committees and people.

*Ricostruisci a mano l'iter legis di una legge italiana a partire dai lavori preparatori pubblicati in Gazzetta Ufficiale e su Normattiva.*

It works for a single law as well as for hundreds: paste the text into a CSV, open the page, and annotate. Nothing to install.

> 🔒 **Privacy:** the page is fully static. Texts and annotations stay in your browser and are never sent anywhere.

> 🧪 **Try it now:** download [`example-to-annotate.csv`](https://matildeec.github.io/italian-lawmaking-event-annotator/example-to-annotate.csv) (5 laws from 1985 to 2024, texts from Normattiva), open the [live app](https://matildeec.github.io/italian-lawmaking-event-annotator/) and load it in the first box.

## Features

- **Review mode**: open an existing annotation file together with the CSV to check and correct it.
- **Team annotation**: several annotators can work independently on the same CSV and compare their exports afterwards (e.g. with Cohen's kappa).

## How It Works

### Where to find the *lavori preparatori*

The text to annotate is the *lavori preparatori* note published in the Gazzetta Ufficiale with each law. The easiest place to copy it from is [**Normattiva**](https://www.normattiva.it), the official portal of Italian legislation:

1. search for the law and open it;
2. in the **Approfondimenti** panel on the right, click **lavori preparatori**: a window opens with the text;
3. copy the text from the first *"Camera dei deputati (atto n. …)"* or *"Senato della Repubblica (atto n. …)"* to the end, and paste it into the `lavori_preparatori` column of the CSV.

The entry is shown only for laws that have it. The full parliamentary documents (bills, amendments, debates) are on the websites of the [Camera dei deputati](https://www.camera.it) and the [Senato della Repubblica](https://www.senato.it).

### Annotating

1. **Prepare a CSV** (UTF-8, comma-separated, one row per law) with these columns:

   ```csv
   case_id,titolo,data,num_articoli,descrizione,lavori_preparatori,legislature
   26G00248,L. 230/2026,15/12/2026,1,"Conversione in legge, con modificazioni, del decreto-legge 16 ottobre 2026, n. 185, ...","Senato della Repubblica (atto n. 2065): Presentato dal Presidente del Consiglio ... il 19 ottobre 2026. ...",XIX
   ```

   | Column | Required | Content | On Normattiva |
   |---|---|---|---|
   | `case_id` | **yes** | unique identifier of the law | the *codice redazionale*, e.g. `26G00248` |
   | `lavori_preparatori` | **yes** | the text to annotate | **Approfondimenti → lavori preparatori** |
   | `titolo` | no | short reference of the law, e.g. `L. 230/2026` | the act's heading (*LEGGE 14 dicembre 2026, n. 230*) |
   | `data` | no | Gazzetta Ufficiale publication date, `GG/MM/AAAA` | *GU n. 291 del 15-12-2026* |
   | `num_articoli` | no | number of articles | the act's text |
   | `descrizione` | no | the law's title | the line under the act's heading |
   | `legislature` | no | legislature in Roman numerals, e.g. `XIX` | — |

   Only `case_id` and `lavori_preparatori` are required: the other columns only help to recognise the law while annotating, and any further column is shown as well. Column order does not matter. Texts with commas, quotes or line breaks must be enclosed in double quotes, as spreadsheet programs do automatically when saving as CSV.

2. **Open the [live app](https://matildeec.github.io/italian-lawmaking-event-annotator/)**, choose the CSV and enter an annotator ID (e.g. your initials; it names the exported files). To resume a draft or review an existing file, also choose the `.json` file in the second box.
3. **Annotate**: select a phrase in the text and press `1–8` to create an event, then fill in its fields. Click a highlighted date to put it into the selected event.
4. **Save**: the work saves itself in the browser and reopens when you come back. Click **Bozza** to download a draft and continue on another computer.
5. **Export**: click **Esporta** to download `annotation_<ID>.json`. Export is blocked while any law has errors.

In the app, press `?` for the keyboard shortcuts and `G` for the guidelines, which are also in [`docs/guidelines.md`](docs/guidelines.md) (Italian).

## Output Format

Each law is a list of events, ordered as in the text. All 10 keys are always present:

| Attribute | Type | Rules |
|---|---|---|
| `sequence_id` | `int` | `1..n`, assigned automatically from the order of the events |
| `activity` | enum | `presentazione`, `assegnazione`, `richiesta_parere`, `esame_commissione`, `relazione`, `esame_aula`, `approvazione`, `stralcio` |
| `date` | `str \| null` | real calendar date `YYYY-MM-DD`, from 1948 to today; `null` only if the text gives none |
| `commissions` | `list[str]` | uppercase; numbered committees as `COMMISSIONE <n>` |
| `sede` | enum \| `null` | `referente`, `legislativa`, `deliberante`, `redigente`, `consultiva` |
| `persons` | `list[str]` | uppercase names as written in the text, no titles, no `"ed altri"` |
| `co_firmatari` | `bool` | `true` for "ed altri" and similar |
| `con_modificazioni` | `bool` | `true` if approved "con modificazioni" |
| `atti_unificati` | `list[str]` | numbers of bills merged into the main bill |
| `chamber` | enum | `camera`, `senato` |

The export is a JSON file with one entry per law:

```json
{"casi": [{"case_id": "26G00248", "eventi": [
  {"sequence_id": 1, "activity": "presentazione", "date": "2026-10-19", "commissions": [], "sede": null,
   "persons": ["GIORGIA MELONI", "ADOLFO URSO", "MARINA ELVIRA CALDERONE", "GILBERTO PICHETTO FRATIN"],
   "co_firmatari": false, "con_modificazioni": false, "atti_unificati": [], "chamber": "senato"}
]}]}
```

The **draft** file `bozza_<ID>.json` has the same structure and also stores the linked phrases and the status of each law.

## Run Locally

No installation or build step: the app is plain HTML, CSS and JavaScript. To run it on your computer, serve the `docs/` folder:

```sh
git clone https://github.com/matildeec/italian-lawmaking-event-annotator.git
cd italian-lawmaking-event-annotator
python3 -m http.server 8000 -d docs
```

Then open <http://127.0.0.1:8000>. Opening `index.html` directly from disk does not work, because browsers block JavaScript modules loaded from `file://`.

## Requirements

A recent Chrome, Firefox or Safari on a computer. The layout also adapts to tablets and phones, but annotating needs a keyboard.
