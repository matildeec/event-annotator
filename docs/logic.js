// Logica pura del browser (nessun DOM): CSV, sezioni Camera/Senato, date, validazione, file di lavoro.
// Le regole di schema sono un port di annotator/models.py; l'autorità finale resta `annotator validate`.

export const ACTIVITIES = [
  "presentazione",
  "assegnazione",
  "richiesta_parere",
  "esame_commissione",
  "relazione",
  "esame_aula",
  "approvazione",
  "stralcio",
];
export const SEDI = ["referente", "legislativa", "deliberante", "redigente", "consultiva"];
export const CHAMBERS = ["camera", "senato"];
export const EVENT_KEYS = [
  "sequence_id",
  "activity",
  "date",
  "commissions",
  "sede",
  "persons",
  "co_firmatari",
  "con_modificazioni",
  "atti_unificati",
  "chamber",
];
export const WORK_FORMAT = "event-annotator-work";

// ---------- CSV ----------

/** Parser CSV RFC 4180 (virgolette, "" e a capo dentro i campi). Ritorna righe come array di stringhe. */
export function parseCsvRows(text) {
  const src = text.replace(/^\uFEFF/, "");
  const rows = [];
  let row = [];
  let field = "";
  let inQuotes = false;
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if (inQuotes) {
      if (c === '"') {
        if (src[i + 1] === '"') {
          field += '"';
          i++;
        } else inQuotes = false;
      } else field += c;
    } else if (c === '"') inQuotes = true;
    else if (c === ",") {
      row.push(field);
      field = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && src[i + 1] === "\n") i++;
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else field += c;
  }
  if (field !== "" || row.length) {
    row.push(field);
    rows.push(row);
  }
  return rows.filter((r) => !(r.length === 1 && r[0] === ""));
}

/** Come project.load_texts: [{case_id, text, metadata}] con controllo colonne e ID duplicati. */
export function loadTexts(csvText, idColumn = "case_id", textColumn = "lavori_preparatori") {
  const [header, ...body] = parseCsvRows(csvText);
  if (!header || !header.includes(idColumn) || !header.includes(textColumn)) {
    throw new Error(`Il CSV deve contenere le colonne "${idColumn}" e "${textColumn}"`);
  }
  const docs = [];
  const seen = new Set();
  for (const cells of body) {
    const row = Object.fromEntries(header.map((h, i) => [h, cells[i] ?? ""]));
    const id = (row[idColumn] || "").trim();
    if (!id) continue;
    if (seen.has(id)) throw new Error(`ID documento duplicato nel CSV: "${id}"`);
    seen.add(id);
    const metadata = {};
    for (const h of header) if (h !== idColumn && h !== textColumn) metadata[h] = row[h];
    docs.push({ case_id: id, text: row[textColumn] || "", metadata });
  }
  return docs;
}

// ---------- Sezioni e date ----------

const SECTION_HEADER_RE = /(Camera\s+dei\s+deputati|Sen[a-z]{1,3}to\s+della\s+Repubblica)\s*:?\s*\([^)]*\)\s*[:.]?/gi;

/** Divide il testo per camera mantenendo gli offset esatti nel testo originale. */
export function segmentText(text) {
  const matches = [...text.matchAll(SECTION_HEADER_RE)];
  if (!matches.length) return [{ chamber: null, header: "", text, start: 0, end: text.length }];
  const sections = [];
  const first = matches[0].index;
  if (first > 0 && text.slice(0, first).trim()) {
    sections.push({ chamber: null, header: "", text: text.slice(0, first), start: 0, end: first });
  }
  matches.forEach((m, i) => {
    const start = m.index + m[0].length;
    const end = i + 1 < matches.length ? matches[i + 1].index : text.length;
    sections.push({
      chamber: m[1].toLowerCase().startsWith("camera") ? "camera" : "senato",
      header: m[0].trim(),
      text: text.slice(start, end),
      start,
      end,
    });
  });
  return sections;
}

const MONTHS = "gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre";
const DATE_MENTION_RE = new RegExp(
  `(\\b\\d{1,2}(?:°|º|o|\\x9b)?(?:\\s*(?:,|e|ed)\\s*\\d{1,2}(?:°|º|o|\\x9b)?)*)\\s+(${MONTHS})\\b(?:\\s+(\\d{4})\\b)?`,
  "gi"
);

/** Intervalli [start, end] delle date nel testo, solo per evidenziarle. */
export function findDateSpans(text) {
  return [...text.matchAll(DATE_MENTION_RE)].map((m) => [m.index, m.index + m[0].length]);
}

// ---------- Validazione (port di models.py) ----------

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const isStrList = (v) => Array.isArray(v) && v.every((x) => typeof x === "string");

function fieldErrors(ev) {
  const errs = [];
  for (const k of Object.keys(ev)) if (!EVENT_KEYS.includes(k)) errs.push(`${k}: Extra inputs are not permitted`);
  for (const k of EVENT_KEYS) if (!(k in ev)) errs.push(`${k}: Field required`);
  const has = (k) => k in ev;

  if (has("sequence_id") && !(Number.isInteger(ev.sequence_id) && ev.sequence_id >= 1))
    errs.push("sequence_id: must be an integer >= 1");
  if (has("activity") && !ACTIVITIES.includes(ev.activity)) errs.push(`activity: must be one of ${ACTIVITIES.join(", ")}`);
  if (has("date") && ev.date !== null) {
    if (typeof ev.date !== "string" || !ISO_DATE_RE.test(ev.date)) errs.push("date: date must be YYYY-MM-DD");
    else {
      const [y, m, d] = ev.date.split("-").map(Number);
      const real = new Date(Date.UTC(y, m - 1, d));
      if (real.getUTCFullYear() !== y || real.getUTCMonth() !== m - 1 || real.getUTCDate() !== d)
        errs.push("date: not a real calendar date");
      else if (ev.date < "1948-01-01" || ev.date > "2027-12-31")
        errs.push("date: date must be between 1948-01-01 and 2027-12-31");
    }
  }
  if (has("commissions")) {
    if (!isStrList(ev.commissions)) errs.push("commissions: must be a list of strings");
    else for (const c of ev.commissions) if (!c || c !== c.toUpperCase()) errs.push(`commissions: commission must be non-empty uppercase: '${c}'`);
  }
  if (has("sede") && ev.sede !== null && !SEDI.includes(ev.sede)) errs.push(`sede: must be null or one of ${SEDI.join(", ")}`);
  if (has("persons")) {
    if (!isStrList(ev.persons)) errs.push("persons: must be a list of strings");
    else
      for (const p of ev.persons) {
        if (!p || p !== p.toUpperCase()) errs.push(`persons: person must be non-empty uppercase: '${p}'`);
        else if (p.toLowerCase().includes("ed altri")) errs.push("persons: persons must not contain 'ed altri' (use co_firmatari)");
      }
  }
  for (const k of ["co_firmatari", "con_modificazioni"]) if (has(k) && typeof ev[k] !== "boolean") errs.push(`${k}: must be true or false`);
  if (has("atti_unificati") && !isStrList(ev.atti_unificati)) errs.push("atti_unificati: must be a list of strings");
  if (has("chamber") && !CHAMBERS.includes(ev.chamber)) errs.push("chamber: must be camera or senato");
  return errs;
}

/** Lista di {row, message}; row=null per errori di documento. Come models.validate_events. */
export function validateEvents(events) {
  if (!events || !events.length) return [{ row: null, message: "Document must contain at least one event" }];
  const out = [];
  events.forEach((ev, row) => {
    if (!ev || typeof ev !== "object" || Array.isArray(ev)) {
      out.push({ row, message: "Event must be an object" });
      return;
    }
    const errs = fieldErrors(ev);
    // Come il model_validator Pydantic: i vincoli incrociati solo se i campi sono validi
    if (!errs.length) {
      if (ev.activity === "richiesta_parere" && ev.sede !== "consultiva") errs.push("richiesta_parere requires sede='consultiva'");
      if (["presentazione", "esame_aula", "relazione"].includes(ev.activity) && ev.sede !== null)
        errs.push(`${ev.activity} requires sede=null`);
    }
    errs.forEach((message) => out.push({ row, message }));
  });
  return out;
}

// ---------- Avvisi (sottoinsieme di checks.py; i controlli di flag.py restano in `annotator validate`) ----------

const TITLES_RE =
  /^(?:(?:sen|on)\.|\b(?:senatore|onorevole|ministro\s+della\s+\w+|ministro\s+degli\s+\w+|ministro\s+per\s+\w+|ministro|presidente\s+del\s+consiglio(?:\s+dei\s+ministri)?|presidente)\b)\s*/i;

const canonical = (ev) =>
  JSON.stringify(Object.keys(ev).filter((k) => k !== "sequence_id").sort().map((k) => [k, ev[k]]));

export function checkWarnings(events) {
  const warnings = [];
  const seen = new Set();
  const aula = new Set();
  const approv = new Set();
  const plenary = [];
  (events || []).forEach((ev, row) => {
    if (!ev || typeof ev !== "object") return;
    if (ev.date === null || ev.date === undefined) warnings.push({ row, message: "Date is null" });
    if (ev.con_modificazioni && ev.activity !== "approvazione")
      warnings.push({ row, message: "con_modificazioni is normally true only on approvazione" });
    for (const p of ev.persons || [])
      if (typeof p === "string" && TITLES_RE.test(p.trim()))
        warnings.push({ row, message: `Person contains title prefix (remove title): '${p}'` });
    const key = canonical(ev);
    if (seen.has(key)) warnings.push({ row, message: "Duplicate identical event" });
    seen.add(key);
    if (ev.chamber && ev.activity === "esame_aula") aula.add(ev.chamber);
    if (ev.chamber && ev.activity === "approvazione") {
      approv.add(ev.chamber);
      if (!["deliberante", "legislativa"].includes(ev.sede) && !(ev.commissions || []).length) plenary.push([row, ev.chamber]);
    }
  });
  for (const ch of [...aula].filter((c) => !approv.has(c)).sort())
    warnings.push({ row: null, message: `esame_aula without approvazione in ${ch}` });
  for (const [row, ch] of plenary)
    if (!aula.has(ch)) warnings.push({ row, message: `Plenary approvazione without esame_aula in ${ch}` });
  return warnings;
}

// ---------- File di annotazione, note, export ----------

export const renumber = (events) => events.map((ev, i) => ({ ...ev, sequence_id: i + 1 }));

/** Byte-compatibile con gold_standard.json / storage.format_annotation_json (indent 2, nessun newline finale). */
export const formatAnnotationJson = (casi) => JSON.stringify({ casi }, null, 2);

/** Legge un JSON nativo {"casi": [...]} o un file di lavoro. Ritorna {annotations, work}. */
export function parseAnnotationJson(text, validIds) {
  let parsed;
  try {
    parsed = JSON.parse(text.replace(/^\uFEFF/, ""));
  } catch {
    throw new Error("Il file non è un JSON valido (per i JSONL usa: annotator convert)");
  }
  if (!parsed || !Array.isArray(parsed.casi)) throw new Error('Formato non riconosciuto: manca la lista "casi"');
  const annotations = {};
  parsed.casi.forEach((item, i) => {
    if (!item || typeof item.case_id !== "string" || !Array.isArray(item.eventi))
      throw new Error(`Voce "casi" non valida in posizione ${i}: servono "case_id" ed "eventi"`);
    annotations[item.case_id.trim()] = item.eventi;
  });
  const unknown = Object.keys(annotations).filter((id) => !validIds.has(id));
  if (unknown.length) throw new Error(`Il file contiene ID assenti dal CSV: ${unknown.slice(0, 8).join(", ")}`);
  return { annotations, work: parsed.format === WORK_FORMAT ? parsed : null };
}

/** ref_event "3" / "2-4" / "" → indici di riga 0-based (come adapters.parse_ref_event_rows). */
export function parseRefEventRows(ref) {
  const raw = (ref || "").trim();
  const range = raw.match(/^(\d+)\s*-\s*(\d+)$/);
  if (range) {
    const [a, b] = [Number(range[1]), Number(range[2])];
    return a >= 1 && a <= b ? Array.from({ length: b - a + 1 }, (_, i) => a - 1 + i) : [];
  }
  return /^\d+$/.test(raw) && Number(raw) >= 1 ? [Number(raw) - 1] : [];
}

/** CSV note/disaccordi (doc_id o law_id, ref_event, pred_event, attribute, verdict, note). */
export function parseNotesCsv(text) {
  const [header, ...body] = parseCsvRows(text);
  const idCol = header?.includes("doc_id") ? "doc_id" : header?.includes("law_id") ? "law_id" : null;
  if (!idCol) throw new Error('Il CSV note deve avere la colonna "doc_id" o "law_id"');
  const notes = {};
  for (const cells of body) {
    const row = Object.fromEntries(header.map((h, i) => [h, (cells[i] ?? "").trim()]));
    if (!row[idCol]) continue;
    (notes[row[idCol]] ||= []).push({
      ref_event: row.ref_event || "",
      rows: parseRefEventRows(row.ref_event),
      pred_event: row.pred_event || "",
      attribute: row.attribute || "",
      verdict: row.verdict || "",
      note: row.note || "",
    });
  }
  return notes;
}

/** Valida tutti i documenti nell'ordine del CSV. Ritorna {content, errors}. */
export function buildExport(docIds, annotations) {
  const errors = [];
  const casi = [];
  for (const id of docIds) {
    const events = renumber(annotations[id] || []);
    const errs = validateEvents(events);
    if (errs.length) errs.forEach((e) => errors.push({ case_id: id, ...e }));
    else casi.push({ case_id: id, eventi: events });
  }
  return errors.length ? { content: null, errors } : { content: formatAnnotationJson(casi), errors };
}

/** File di lavoro (bozza): JSON nativo con "casi" + metadati, frasi collegate, stato e note. */
export function buildWorkFile(session, docIds) {
  const { annotations, ...meta } = session;
  const casi = docIds.filter((id) => annotations[id]?.length).map((id) => ({ case_id: id, eventi: renumber(annotations[id]) }));
  return JSON.stringify({ ...meta, format: WORK_FORMAT, version: 1, saved_at: new Date().toISOString(), casi }, null, 2);
}

export async function sha256Hex(text) {
  if (!globalThis.crypto?.subtle) return null; // es. pagina aperta da file:// — il controllo viene saltato
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
