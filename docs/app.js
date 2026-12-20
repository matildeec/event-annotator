import { createApp, ref, computed, nextTick, onMounted, onUnmounted } from "./vendor/vue.esm-browser.prod.js";
import {
  ACTIVITIES, SEDI, CHAMBERS, WORK_FORMAT,
  loadTexts, segmentText, findDateSpans, validateEvents, checkWarnings,
  renumber, parseAnnotationJson, parseNotesCsv, buildExport, buildWorkFile, sha256Hex,
} from "./logic.js";

const LOCKED_NULL_SEDE = new Set(["presentazione", "esame_aula", "relazione"]);
const MAX_HISTORY = 50;
const STORAGE_KEY = "event-annotator:session";
const SAFE_USER_RE = /^[A-Za-z0-9_-]{1,64}$/;

const MONTHS_IT = [
  { val: "01", label: "gen" },
  { val: "02", label: "feb" },
  { val: "03", label: "mar" },
  { val: "04", label: "apr" },
  { val: "05", label: "mag" },
  { val: "06", label: "giu" },
  { val: "07", label: "lug" },
  { val: "08", label: "ago" },
  { val: "09", label: "set" },
  { val: "10", label: "ott" },
  { val: "11", label: "nov" },
  { val: "12", label: "dic" },
];

function parseDateParts(isoStr) {
  if (!isoStr || typeof isoStr !== "string") return { d: "", m: "", y: "" };
  const m = isoStr.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return { d: "", m: "", y: "" };
  return { y: m[1], m: m[2], d: m[3] };
}

function maxDaysInMonth(monthStr, yearStr) {
  const m = Number(monthStr);
  if (!m) return 31;
  const y = Number(yearStr) || 2000; // 2000 è bisestile: permette 29 feb prima di inserire l'anno
  return new Date(y, m, 0).getDate();
}

const UNNUMBERED_BODIES = [
  "COMMISSIONE PER LE QUESTIONI REGIONALI",
  "COMITATO PER LA LEGISLAZIONE",
  "GIUNTA PER IL REGOLAMENTO",
  "GIUNTA PER GLI AFFARI DELLE COMUNITÀ EUROPEE",
  "COMMISSIONE SPECIALE",
];

// 1-to-1 display sanitization (preserves exact character offsets for spans)
function displayText(str) {
  if (!str) return "";
  return str
    .replace(/\u009b/g, "°")
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/g, " ");
}

function escapeHtml(str) {
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function inlineMd(str) {
  return escapeHtml(str)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\*([^*]+)\*/g, "<em>$1</em>");
}

function renderMarkdown(md) {
  if (!md) return "";
  const lines = md.split("\n");
  const out = [];
  let inUl = false;
  let inOl = false;

  const closeLists = () => {
    if (inUl) { out.push("</ul>"); inUl = false; }
    if (inOl) { out.push("</ol>"); inOl = false; }
  };

  for (const raw of lines) {
    const line = raw.trim();
    if (!line) {
      closeLists();
      continue;
    }
    if (/^---+$/.test(line)) {
      closeLists();
      out.push("<hr />");
    } else if (line.startsWith("### ")) {
      closeLists();
      out.push(`<h4>${inlineMd(line.slice(4))}</h4>`);
    } else if (line.startsWith("## ")) {
      closeLists();
      out.push(`<h2>${inlineMd(line.slice(3))}</h2>`);
    } else if (line.startsWith("# ")) {
      closeLists();
      out.push(`<h1>${inlineMd(line.slice(2))}</h1>`);
    } else if (/^\d+\.\s+/.test(line)) {
      if (inUl) { out.push("</ul>"); inUl = false; }
      if (!inOl) { out.push("<ol>"); inOl = true; }
      out.push(`<li>${inlineMd(line.replace(/^\d+\.\s+/, ""))}</li>`);
    } else if (/^[-*]\s+/.test(line)) {
      if (inOl) { out.push("</ol>"); inOl = false; }
      if (!inUl) { out.push("<ul>"); inUl = true; }
      out.push(`<li>${inlineMd(line.slice(2))}</li>`);
    } else if (inOl || inUl) {
      // Continuation line of previous list item
      const last = out.pop();
      out.push(last.replace(/<\/li>$/, `<br />${inlineMd(line)}</li>`));
    } else {
      out.push(`<p>${inlineMd(line)}</p>`);
    }
  }
  closeLists();
  return out.join("\n");
}

const REQUIRED_EVENT_DEFAULTS = {
  sequence_id: 1,
  activity: "presentazione",
  date: null,
  commissions: [],
  sede: null,
  persons: [],
  co_firmatari: false,
  con_modificazioni: false,
  atti_unificati: [],
  chamber: "camera",
};

// Campi pertinenti per ciascuna attività (gli altri restano nel JSON ma nascosti se vuoti)
const ACTIVITY_FIELDS = {
  presentazione: new Set(["persons", "co_firmatari"]),
  assegnazione: new Set(["commissions", "sede"]),
  richiesta_parere: new Set(["commissions"]),
  esame_commissione: new Set(["commissions", "sede", "atti_unificati"]),
  relazione: new Set(["persons", "co_firmatari", "atti_unificati"]),
  esame_aula: new Set(["atti_unificati"]),
  approvazione: new Set(["sede", "commissions", "con_modificazioni", "atti_unificati"]),
  stralcio: new Set(["commissions", "sede", "atti_unificati"]),
};

createApp({
  setup() {
    // Home state: un solo lavoro salvato nel browser (localStorage), niente lista di progetti
    const launcherMode = ref(true);
    const savedSession = ref(null);
    const guidelines = ref("");
    const uploadForm = ref({
      user: "",
      csv_name: "",
      csv_text: "",
      json_name: "",
      json_text: "",
      json_kind: "", // "work" (bozza) | "review" (annotazioni da rivedere)
      notes_name: "",
      notes_text: "",
      id_column: "case_id",
      text_column: "lavori_preparatori",
    });
    const uploadError = ref("");
    const uploading = ref(false);
    const dirtySinceDownload = ref(false);

    // Dati della sessione (non reattivi: la UI legge project/currentDoc/events)
    let docs = [];
    let session = null;
    let csvText = "";

    // Active project state
    const project = ref(null);
    const currentIndex = ref(0);
    const currentDoc = ref(null);

    const events = ref([]);
    const spansByRow = ref([]); // parallelo a events: [[start, end], ...] per riga
    const datePartsByRow = ref([]); // parallelo a events: { d, m, y } per selettore data
    const status = ref({ status: "todo", uncertain: false, note: "" });
    const notes = ref([]);
    const validation = ref({ errors: [], warnings: [] });
    const docFilter = ref("all"); // 'all' | 'errors' | 'notes'
    const onlyFlaggedRows = ref(false);

    const selectedRow = ref(null);
    const hoveredRow = ref(null);
    const dragArmedRow = ref(null);
    const dragFromRow = ref(null);
    const dragOverRow = ref(null);
    const saveState = ref("saved");
    const showHelp = ref(false);
    const showGuidelines = ref(false);
    const exportErrorsModal = ref([]);
    const openOrganRow = ref(null);
    const organQuery = ref("");

    const undoStack = ref([]);
    const redoStack = ref([]);
    let saveTimer = null;

    const canUndo = computed(() => undoStack.value.length > 0);
    const canRedo = computed(() => redoStack.value.length > 0);
    const docErrors = computed(() => validation.value.errors.filter((e) => e.row === null));
    const docWarnings = computed(() => validation.value.warnings.filter((w) => w.row === null));
    const docNotes = computed(() => notes.value.filter((n) => !n.rows || n.rows.length === 0));
    const docsWithErrorsCount = computed(() => (project.value?.documents || []).filter((d) => d.error_count > 0).length);
    const docsWithNotesCount = computed(() => (project.value?.documents || []).filter((d) => d.note_count > 0).length);
    const filteredDocuments = computed(() => {
      const docs = project.value?.documents || [];
      const list = docs
        .map((doc, origIdx) => ({ doc, origIdx }))
        .filter(({ doc }) => {
          if (docFilter.value === "errors") return doc.error_count > 0;
          if (docFilter.value === "notes") return doc.note_count > 0;
          return true;
        });
      // Mantieni sempre selezionabile il documento corrente nel dropdown
      if (docs[currentIndex.value] && !list.some((x) => x.origIdx === currentIndex.value)) {
        list.unshift({ doc: docs[currentIndex.value], origIdx: currentIndex.value });
      }
      return list;
    });
    const currentFilterPos = computed(() => filteredDocuments.value.findIndex((x) => x.origIdx === currentIndex.value));
    const canPrevDoc = computed(() => currentFilterPos.value > 0);
    const canNextDoc = computed(() => currentFilterPos.value >= 0 && currentFilterPos.value < filteredDocuments.value.length - 1);
    const docMeta = computed(() => {
      const m = currentDoc.value?.metadata || {};
      const known = new Set([
        "legislature", "legislatura", "titolo", "law_number",
        "data", "gu_date", "num_articoli", "num_articles",
        "descrizione", "description", "title",
      ]);
      const extra = {};
      for (const [k, v] of Object.entries(m)) {
        if (!known.has(k) && v !== null && String(v).trim() !== "") extra[k] = v;
      }
      return {
        legislature: m.legislature || m.legislatura || "",
        lawNumber: m.titolo || m.law_number || "",
        guDate: m.data || m.gu_date || "",
        articles: m.num_articoli || m.num_articles || "",
        description: m.descrizione || m.description || m.title || "",
        extra,
      };
    });
    const guidelinesHtml = computed(() => renderMarkdown(guidelines.value));
    const filteredBodies = computed(() => {
      const q = organQuery.value.trim().toUpperCase();
      if (!q) return UNNUMBERED_BODIES;
      return UNNUMBERED_BODIES.filter((b) => b.includes(q));
    });

    function docOptionLabel(item) {
      const { doc, origIdx } = item;
      const total = project.value?.documents?.length || 0;
      let label = `${origIdx + 1} / ${total} — ${doc.case_id} (${doc.status})`;
      if (doc.error_count) label += ` [${doc.error_count} err]`;
      if (doc.note_count) label += ` [${doc.note_count} note]`;
      return label;
    }

    function rowErrors(idx) {
      return validation.value.errors.filter((e) => e.row === idx);
    }
    function rowWarnings(idx) {
      return validation.value.warnings.filter((w) => w.row === idx);
    }
    function rowNotes(idx) {
      return notes.value.filter((n) => Array.isArray(n.rows) && n.rows.includes(idx));
    }
    function hasMissingKeys(ev) {
      return Object.keys(REQUIRED_EVENT_DEFAULTS).some((k) => !(k in ev));
    }
    function repairMissingKeys(idx) {
      pushUndo();
      const ev = events.value[idx];
      const fixed = {};
      for (const [k, defVal] of Object.entries(REQUIRED_EVENT_DEFAULTS)) {
        if (k in ev) fixed[k] = ev[k];
        else fixed[k] = Array.isArray(defVal) ? [] : defVal;
      }
      if (fixed.activity === "richiesta_parere") fixed.sede = "consultiva";
      events.value[idx] = fixed;
      datePartsByRow.value[idx] = parseDateParts(fixed.date);
      scheduleSave();
    }
    function setDocFilter(mode) {
      docFilter.value = mode;
      const list = filteredDocuments.value;
      if (list.length > 0 && !list.some((x) => x.origIdx === currentIndex.value)) {
        openDoc(list[0].origIdx);
      } else if (mode !== "all") {
        const match = (project.value?.documents || []).findIndex((d) =>
          mode === "errors" ? d.error_count > 0 : d.note_count > 0
        );
        if (match >= 0 && match !== currentIndex.value) openDoc(match);
      }
    }

    function hasFieldValue(ev, field) {
      const val = ev[field];
      if (val === undefined || val === null) return false;
      if (Array.isArray(val)) return val.length > 0;
      if (typeof val === "boolean") return val === true;
      return val !== "";
    }

    function showField(ev, field) {
      const allowed = ACTIVITY_FIELDS[ev.activity];
      if (!allowed) return true;
      return allowed.has(field) || hasFieldValue(ev, field);
    }

    // --- Browser storage ---
    function readStored() {
      try {
        return JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      } catch {
        return null;
      }
    }

    function persist() {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({ session, csv_text: csvText }));
        return true;
      } catch (err) {
        console.error(err); // es. spazio del browser esaurito: la bozza scaricata resta la copia sicura
        return false;
      }
    }

    function hasUndownloadedWork(stored) {
      const s = stored?.session;
      return Boolean(s && Object.keys(s.annotations || {}).length && (!s.downloaded_at || s.updated_at > s.downloaded_at));
    }

    // --- Home actions ---
    function loadLauncher() {
      const stored = readStored();
      const s = stored?.session;
      savedSession.value = s
        ? {
            csv_name: s.csv_name,
            user: s.user,
            mode: s.mode,
            doc_count: s.doc_count,
            done: Object.values(s.status || {}).filter((x) => x.status === "done").length,
            updated_at: s.updated_at,
            undownloaded: hasUndownloadedWork(stored),
          }
        : null;
      project.value = null;
      currentDoc.value = null;
      launcherMode.value = true;
    }

    async function readFile(domEvent) {
      uploadError.value = "";
      const file = domEvent.target.files?.[0];
      return file ? { name: file.name, text: await file.text() } : { name: "", text: "" };
    }

    async function onFileSelected(domEvent) {
      const f = await readFile(domEvent);
      uploadForm.value.csv_name = f.name;
      uploadForm.value.csv_text = f.text;
    }

    async function onJsonSelected(domEvent) {
      const f = await readFile(domEvent);
      uploadForm.value.json_name = f.name;
      uploadForm.value.json_text = f.text;
      uploadForm.value.json_kind = "";
      if (!f.text) return;
      try {
        const parsed = JSON.parse(f.text.replace(/^\uFEFF/, ""));
        uploadForm.value.json_kind = parsed.format === WORK_FORMAT ? "work" : "review";
        if (parsed.format === WORK_FORMAT && parsed.user) uploadForm.value.user = parsed.user;
      } catch {
        uploadError.value = "Il file JSON non è valido (per i JSONL usa: annotator convert).";
      }
    }

    async function onNotesFileSelected(domEvent) {
      const f = await readFile(domEvent);
      uploadForm.value.notes_name = f.name;
      uploadForm.value.notes_text = f.text;
    }

    async function submitUpload() {
      uploadError.value = "";
      const form = uploadForm.value;
      const user = form.user.trim();
      if (!SAFE_USER_RE.test(user)) {
        uploadError.value = "ID annotatore: usa solo lettere, cifre, '-' o '_'.";
        return;
      }
      const stored = readStored();
      if (
        hasUndownloadedWork(stored) &&
        !confirm(`Nel browser c'è un lavoro su "${stored.session.csv_name}" non ancora scaricato come bozza. Verrà sostituito. Continuare?`)
      ) return;

      uploading.value = true;
      try {
        const parsedDocs = loadTexts(form.csv_text, form.id_column.trim(), form.text_column.trim());
        if (!parsedDocs.length) throw new Error("Il CSV non contiene documenti.");
        const s = {
          user,
          csv_name: form.csv_name,
          csv_sha256: await sha256Hex(form.csv_text),
          id_column: form.id_column.trim(),
          text_column: form.text_column.trim(),
          doc_count: parsedDocs.length,
          mode: "annotate",
          blind: true,
          annotations: {},
          spans: {},
          status: {},
          notes: {},
          last_index: 0,
          updated_at: new Date().toISOString(),
          downloaded_at: null,
        };
        if (form.json_text) {
          const { annotations, work } = parseAnnotationJson(form.json_text, new Set(parsedDocs.map((d) => d.case_id)));
          s.annotations = annotations;
          if (work) {
            if (
              work.csv_sha256 && s.csv_sha256 && work.csv_sha256 !== s.csv_sha256 &&
              !confirm("La bozza è stata creata con un CSV diverso: le frasi collegate potrebbero risultare sfasate. Continuare?")
            ) return;
            Object.assign(s, {
              mode: work.mode || "annotate",
              blind: work.blind ?? true,
              spans: work.spans || {},
              status: work.status || {},
              notes: work.notes || {},
              last_index: work.last_index || 0,
              downloaded_at: work.saved_at || null,
            });
          } else {
            s.mode = "review";
            s.blind = false;
          }
        }
        if (form.notes_text) s.notes = parseNotesCsv(form.notes_text);

        docs = parsedDocs;
        session = s;
        csvText = form.csv_text;
        if (!persist()) uploadError.value = "Spazio del browser insufficiente: scarica spesso la bozza.";
        dirtySinceDownload.value = !form.json_text;
        startProject();
      } catch (err) {
        uploadError.value = err.message || String(err);
      } finally {
        uploading.value = false;
      }
    }

    function resumeStored() {
      uploadError.value = "";
      const stored = readStored();
      try {
        docs = loadTexts(stored.csv_text, stored.session.id_column, stored.session.text_column);
        session = stored.session;
        csvText = stored.csv_text;
        dirtySinceDownload.value = hasUndownloadedWork(stored);
        startProject();
      } catch (err) {
        uploadError.value = `Impossibile riprendere il lavoro salvato: ${err.message || err}`;
      }
    }

    function docErrorCount(id) {
      const evs = session.annotations[id] || [];
      return evs.length || session.mode === "review" ? validateEvents(evs).length : 0;
    }

    function startProject() {
      project.value = {
        name: session.csv_name,
        user: session.user,
        mode: session.mode,
        blind: session.blind,
        enums: { activities: ACTIVITIES, sedi: SEDI, chambers: CHAMBERS },
        documents: docs.map((d) => ({
          case_id: d.case_id,
          metadata: d.metadata,
          status: session.status[d.case_id]?.status || "todo",
          uncertain: Boolean(session.status[d.case_id]?.uncertain),
          error_count: docErrorCount(d.case_id),
          note_count: (session.notes[d.case_id] || []).length,
        })),
      };
      launcherMode.value = false;
      const idx = Number(session.last_index) || 0;
      openDoc(idx >= 0 && idx < docs.length ? idx : 0);
    }

    function backToLauncher() {
      if (saveTimer) saveNow();
      uploadForm.value = { ...uploadForm.value, csv_name: "", csv_text: "", json_name: "", json_text: "", json_kind: "", notes_name: "", notes_text: "" };
      uploadError.value = "";
      loadLauncher();
    }

    // --- Download (export validato e bozza di lavoro) ---
    function download(content, filename) {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([content], { type: "application/json;charset=utf-8" }));
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(a.href);
    }

    function exportJson() {
      if (saveTimer) saveNow();
      const { content, errors } = buildExport(docs.map((d) => d.case_id), session.annotations);
      if (errors.length) {
        exportErrorsModal.value = errors;
        return;
      }
      download(content, `annotation_${session.user}.json`);
    }

    function downloadDraft() {
      if (saveTimer) saveNow();
      exportErrorsModal.value = [];
      session.downloaded_at = new Date().toISOString();
      download(buildWorkFile(session, docs.map((d) => d.case_id)), `bozza_${session.user}.json`);
      persist();
      dirtySinceDownload.value = false;
    }

    function jumpToDocId(caseId) {
      const idx = project.value.documents.findIndex((d) => d.case_id === caseId);
      exportErrorsModal.value = [];
      if (idx >= 0) openDoc(idx);
    }

    // --- Undo / Redo ---
    function snapshot() {
      return JSON.stringify({ events: events.value, spansByRow: spansByRow.value });
    }
    function pushUndo() {
      undoStack.value.push(snapshot());
      if (undoStack.value.length > MAX_HISTORY) undoStack.value.shift();
      redoStack.value = [];
    }
    function restoreSnapshot(raw) {
      const parsed = JSON.parse(raw);
      events.value = parsed.events;
      spansByRow.value = parsed.spansByRow;
      datePartsByRow.value = events.value.map((ev) => parseDateParts(ev.date));
      if (selectedRow.value !== null && selectedRow.value >= events.value.length) {
        selectedRow.value = events.value.length ? events.value.length - 1 : null;
      }
      scheduleSave();
    }
    function undo() {
      if (!undoStack.value.length) return;
      redoStack.value.push(snapshot());
      restoreSnapshot(undoStack.value.pop());
    }
    function redo() {
      if (!redoStack.value.length) return;
      undoStack.value.push(snapshot());
      restoreSnapshot(redoStack.value.pop());
    }

    function serializeSpans() {
      return spansByRow.value
        .map((list, idx) => ({ sequence_id: idx + 1, spans: list }))
        .filter((item) => item.spans.length > 0);
    }

    function scheduleSave() {
      saveState.value = "saving";
      if (saveTimer) clearTimeout(saveTimer);
      saveTimer = setTimeout(saveNow, 500);
    }

    function saveNow() {
      if (!currentDoc.value || !session) return;
      if (saveTimer) {
        clearTimeout(saveTimer);
        saveTimer = null;
      }
      const id = currentDoc.value.case_id;
      const errors = validateEvents(events.value);
      validation.value = { errors, warnings: checkWarnings(events.value) };
      if (status.value.status === "done" && errors.length) status.value.status = "in_progress"; // "fatto" solo senza errori

      session.annotations[id] = JSON.parse(JSON.stringify(renumber(events.value)));
      session.spans[id] = serializeSpans();
      const prev = session.status[id] || {};
      const now = new Date().toISOString();
      session.status[id] = {
        status: status.value.status,
        uncertain: Boolean(status.value.uncertain),
        note: String(status.value.note || ""),
        started_at: prev.started_at || now,
        updated_at: now,
      };
      const summary = project.value.documents[currentIndex.value];
      summary.error_count = errors.length;
      summary.status = status.value.status;
      session.updated_at = now;
      dirtySinceDownload.value = true;
      saveState.value = persist() ? "saved" : "error";
    }

    function openDoc(idx) {
      if (saveTimer) saveNow();
      currentIndex.value = idx;
      session.last_index = idx;
      const doc = docs[idx];
      const id = doc.case_id;

      currentDoc.value = {
        case_id: id,
        text: doc.text,
        metadata: doc.metadata,
        sections: segmentText(doc.text),
        date_spans: findDateSpans(doc.text),
      };
      events.value = JSON.parse(JSON.stringify(session.annotations[id] || []));
      const loadedSpans = session.spans[id] || [];
      spansByRow.value = events.value.map((_, i) => {
        const found = loadedSpans.find((s) => s.sequence_id === i + 1);
        return found ? found.spans : [];
      });
      datePartsByRow.value = events.value.map((ev) => parseDateParts(ev.date));
      const st = session.status[id] || {};
      status.value = { status: st.status || "todo", uncertain: Boolean(st.uncertain), note: st.note || "" };
      notes.value = session.notes[id] || [];
      validation.value = {
        errors: events.value.length || session.mode === "review" ? validateEvents(events.value) : [],
        warnings: checkWarnings(events.value),
      };
      project.value.documents[idx].error_count = validation.value.errors.length;
      selectedRow.value = events.value.length ? 0 : null;
      hoveredRow.value = null;
      undoStack.value = [];
      redoStack.value = [];
      saveState.value = "saved";
    }

    function prevDoc() {
      const pos = currentFilterPos.value;
      if (pos > 0) openDoc(filteredDocuments.value[pos - 1].origIdx);
    }
    function nextDoc() {
      const pos = currentFilterPos.value;
      if (pos >= 0 && pos < filteredDocuments.value.length - 1) {
        openDoc(filteredDocuments.value[pos + 1].origIdx);
      }
    }

    // --- Text selection & highlight chunks ---
    function getTextSelection() {
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed || sel.rangeCount === 0) return null;
      const range = sel.getRangeAt(0);
      const startEl = range.startContainer.nodeType === 1 ? range.startContainer : range.startContainer.parentElement;
      const endEl = range.endContainer.nodeType === 1 ? range.endContainer : range.endContainer.parentElement;
      const bodyStart = startEl?.closest(".section-body");
      const bodyEnd = endEl?.closest(".section-body");
      if (!bodyStart || bodyStart !== bodyEnd) return null;

      const secStart = Number(bodyStart.dataset.start);
      const pre = document.createRange();
      pre.selectNodeContents(bodyStart);
      pre.setEnd(range.startContainer, range.startOffset);
      const start = secStart + pre.toString().length;
      const end = start + range.toString().length;
      if (end <= start) return null;
      return { start, end, chamber: bodyStart.dataset.chamber || null };
    }

    function sectionChunks(sec) {
      const secStart = sec.start;
      const secEnd = sec.end;
      const len = sec.text.length;
      if (len === 0) return [];

      const activeRow = hoveredRow.value !== null ? hoveredRow.value : selectedRow.value;
      const linked = [];
      spansByRow.value.forEach((list, rowIdx) => {
        list.forEach(([s, e]) => {
          if (e > secStart && s < secEnd) linked.push({ s, e, rowIdx });
        });
      });

      const dateSpans = (currentDoc.value?.date_spans || []).filter(([ds, de]) => de > secStart && ds < secEnd);

      const pts = new Set([0, len]);
      linked.forEach(({ s, e }) => {
        pts.add(Math.max(0, s - secStart));
        pts.add(Math.min(len, e - secStart));
      });
      dateSpans.forEach(([s, e]) => {
        pts.add(Math.max(0, s - secStart));
        pts.add(Math.min(len, e - secStart));
      });

      const sorted = Array.from(pts).sort((a, b) => a - b);
      const chunks = [];
      for (let i = 0; i < sorted.length - 1; i++) {
        const a = sorted[i];
        const b = sorted[i + 1];
        if (b <= a) continue;
        const absA = secStart + a;
        const absB = secStart + b;
        const covering = linked.filter(({ s, e }) => s <= absA && e >= absB).map((x) => x.rowIdx);
        const isLinked = covering.length > 0;
        const isActive = activeRow !== null && covering.includes(activeRow);
        const isDate = !isLinked && dateSpans.some(([s, e]) => s <= absA && e >= absB);
        chunks.push({
          text: sec.text.slice(a, b),
          isLinked,
          isActive,
          isDate,
          rowIdx: isActive ? activeRow : isLinked ? covering[0] : null,
        });
      }
      return chunks;
    }

    // --- Event editing ---
    function selectRow(idx) {
      selectedRow.value = idx;
    }

    function defaultChamber() {
      const first = currentDoc.value?.sections?.find((s) => s.chamber)?.chamber;
      return first || "camera";
    }

    async function focusRowDate(idx) {
      await nextTick();
      const card = document.querySelector(`.event-card[data-row="${idx}"]`);
      if (!card) return;
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
      const dayEl = card.querySelector(".date-day");
      if (dayEl) dayEl.focus();
    }

    function daysForRow(idx) {
      const parts = datePartsByRow.value[idx] || { d: "", m: "", y: "" };
      const max = maxDaysInMonth(parts.m, parts.y);
      return Array.from({ length: max }, (_, i) => String(i + 1).padStart(2, "0"));
    }

    function onDatePartChange(idx) {
      const parts = datePartsByRow.value[idx];
      if (!parts) return;
      const yStr = String(parts.y || "").trim();
      const max = maxDaysInMonth(parts.m, yStr);
      if (parts.d && Number(parts.d) > max) {
        parts.d = String(max).padStart(2, "0");
      }
      if (!parts.d && !parts.m && !yStr) {
        events.value[idx].date = null;
        scheduleSave();
      } else if (parts.d && parts.m && /^\d{4}$/.test(yStr)) {
        events.value[idx].date = `${yStr}-${parts.m}-${parts.d}`;
        scheduleSave();
      }
    }

    function clearDate(idx) {
      pushUndo();
      datePartsByRow.value[idx] = { d: "", m: "", y: "" };
      events.value[idx].date = null;
      scheduleSave();
    }

    function createEventFromActivity(activity) {
      const sel = getTextSelection();
      pushUndo();
      const newEv = {
        sequence_id: events.value.length + 1,
        activity,
        date: null,
        commissions: [],
        sede: activity === "richiesta_parere" ? "consultiva" : null,
        persons: [],
        co_firmatari: false,
        con_modificazioni: false,
        atti_unificati: [],
        chamber: sel?.chamber || defaultChamber(),
      };
      const newSpan = sel ? [[sel.start, sel.end]] : [];
      const insertAt = selectedRow.value !== null ? selectedRow.value + 1 : events.value.length;
      events.value.splice(insertAt, 0, newEv);
      spansByRow.value.splice(insertAt, 0, newSpan);
      datePartsByRow.value.splice(insertAt, 0, { d: "", m: "", y: "" });
      selectedRow.value = insertAt;
      if (status.value.status === "todo") status.value.status = "in_progress";
      if (sel) window.getSelection()?.removeAllRanges();
      scheduleSave();
      focusRowDate(insertAt);
    }

    function linkSelectionToRow(idx) {
      const sel = getTextSelection();
      if (!sel || idx === null || idx < 0 || idx >= events.value.length) return;
      pushUndo();
      spansByRow.value[idx].push([sel.start, sel.end]);
      if (sel.chamber) events.value[idx].chamber = sel.chamber;
      window.getSelection()?.removeAllRanges();
      scheduleSave();
    }

    function clearRowSpans(idx) {
      if (idx === null || idx < 0 || idx >= spansByRow.value.length) return;
      pushUndo();
      spansByRow.value[idx] = [];
      scheduleSave();
    }

    function onDragStart(idx, domEvent) {
      dragFromRow.value = idx;
      if (domEvent.dataTransfer) {
        domEvent.dataTransfer.effectAllowed = "move";
        domEvent.dataTransfer.setData("text/plain", String(idx));
      }
    }

    function onDragOver(idx) {
      if (dragFromRow.value === null) return;
      dragOverRow.value = idx;
    }

    function onDragLeave(idx) {
      if (dragOverRow.value === idx) dragOverRow.value = null;
    }

    function onDrop(targetIdx) {
      const fromIdx = dragFromRow.value;
      dragFromRow.value = null;
      dragOverRow.value = null;
      dragArmedRow.value = null;
      if (fromIdx === null || fromIdx === targetIdx) return;

      pushUndo();
      const [ev] = events.value.splice(fromIdx, 1);
      const [sp] = spansByRow.value.splice(fromIdx, 1);
      const [dp] = datePartsByRow.value.splice(fromIdx, 1);
      events.value.splice(targetIdx, 0, ev);
      spansByRow.value.splice(targetIdx, 0, sp);
      datePartsByRow.value.splice(targetIdx, 0, dp);
      selectedRow.value = targetIdx;
      scheduleSave();
    }

    function onDragEnd() {
      dragFromRow.value = null;
      dragOverRow.value = null;
      dragArmedRow.value = null;
    }

    function onEdit() {
      pushUndo();
      scheduleSave();
    }

    function onActivityChange(ev) {
      pushUndo();
      if (ev.activity === "richiesta_parere") ev.sede = "consultiva";
      else if (LOCKED_NULL_SEDE.has(ev.activity)) ev.sede = null;
      scheduleSave();
    }

    function onSedeChange(ev, val) {
      pushUndo();
      ev.sede = val ? val : null;
      scheduleSave();
    }

    function toggleCommission(ev, num) {
      pushUndo();
      if (!Array.isArray(ev.commissions)) ev.commissions = [];
      const label = `COMMISSIONE ${num}`;
      const pos = ev.commissions.indexOf(label);
      if (pos >= 0) ev.commissions.splice(pos, 1);
      else ev.commissions.push(label);
      scheduleSave();
    }

    function addChip(ev, field, domEvent, toUpper) {
      const raw = domEvent.target.value.trim();
      if (!raw) return;
      const items = raw
        .split(",")
        .map((s) => s.trim().replace(/\s+/g, " "))
        .filter(Boolean)
        .map((s) => (toUpper ? s.toUpperCase() : s));
      if (!items.length) return;
      pushUndo();
      if (!Array.isArray(ev[field])) ev[field] = [];
      for (const val of items) {
        if (!ev[field].includes(val)) ev[field].push(val);
      }
      domEvent.target.value = "";
      scheduleSave();
    }

    function openOrganMenu(idx, initialVal) {
      openOrganRow.value = idx;
      organQuery.value = initialVal || "";
    }

    function pickOrganBody(ev, body) {
      pushUndo();
      if (!Array.isArray(ev.commissions)) ev.commissions = [];
      if (!ev.commissions.includes(body)) ev.commissions.push(body);
      organQuery.value = "";
      openOrganRow.value = null;
      scheduleSave();
    }

    function commitOrganInput(ev, domEvent) {
      addChip(ev, "commissions", domEvent, true);
      organQuery.value = "";
      openOrganRow.value = null;
    }

    function onOrganBlur(ev, domEvent) {
      addChip(ev, "commissions", domEvent, true);
      organQuery.value = "";
      openOrganRow.value = null;
    }

    function removeChip(ev, field, chipIdx) {
      pushUndo();
      ev[field].splice(chipIdx, 1);
      scheduleSave();
    }

    function moveRow(idx, delta) {
      const target = idx + delta;
      if (target < 0 || target >= events.value.length) return;
      pushUndo();
      [events.value[idx], events.value[target]] = [events.value[target], events.value[idx]];
      [spansByRow.value[idx], spansByRow.value[target]] = [spansByRow.value[target], spansByRow.value[idx]];
      [datePartsByRow.value[idx], datePartsByRow.value[target]] = [
        datePartsByRow.value[target],
        datePartsByRow.value[idx],
      ];
      selectedRow.value = target;
      scheduleSave();
    }

    function duplicateRow(idx) {
      pushUndo();
      const copyEv = JSON.parse(JSON.stringify(events.value[idx]));
      const copySpans = JSON.parse(JSON.stringify(spansByRow.value[idx]));
      const copyDate = { ...(datePartsByRow.value[idx] || parseDateParts(copyEv.date)) };
      events.value.splice(idx + 1, 0, copyEv);
      spansByRow.value.splice(idx + 1, 0, copySpans);
      datePartsByRow.value.splice(idx + 1, 0, copyDate);
      selectedRow.value = idx + 1;
      scheduleSave();
      focusRowDate(idx + 1);
    }

    function deleteRow(idx) {
      pushUndo();
      events.value.splice(idx, 1);
      spansByRow.value.splice(idx, 1);
      datePartsByRow.value.splice(idx, 1);
      selectedRow.value = events.value.length ? Math.min(idx, events.value.length - 1) : null;
      scheduleSave();
    }

    // --- Keyboard shortcuts ---
    function onKeyDown(e) {
      if (launcherMode.value) return;
      const tag = document.activeElement?.tagName;
      const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
      const mod = e.metaKey || e.ctrlKey;

      if (e.key === "Escape") {
        if (showHelp.value) showHelp.value = false;
        if (showGuidelines.value) showGuidelines.value = false;
        if (exportErrorsModal.value.length) exportErrorsModal.value = [];
        return;
      }
      if (mod && e.key === "ArrowLeft") {
        e.preventDefault();
        prevDoc();
        return;
      }
      if (mod && e.key === "ArrowRight") {
        e.preventDefault();
        nextDoc();
        return;
      }
      if (!inInput && mod && e.key.toLowerCase() === "z") {
        e.preventDefault();
        e.shiftKey ? redo() : undo();
        return;
      }
      if (mod && e.key.toLowerCase() === "d" && selectedRow.value !== null) {
        e.preventDefault();
        duplicateRow(selectedRow.value);
        return;
      }
      if (e.altKey && e.key === "ArrowUp" && selectedRow.value !== null) {
        e.preventDefault();
        moveRow(selectedRow.value, -1);
        return;
      }
      if (e.altKey && e.key === "ArrowDown" && selectedRow.value !== null) {
        e.preventDefault();
        moveRow(selectedRow.value, 1);
        return;
      }
      if (inInput) return;

      if (e.key === "?") {
        e.preventDefault();
        showHelp.value = !showHelp.value;
      } else if (e.key.toLowerCase() === "g") {
        e.preventDefault();
        showGuidelines.value = !showGuidelines.value;
      } else if (e.key >= "1" && e.key <= "8" && project.value) {
        const act = project.value.enums.activities[Number(e.key) - 1];
        if (act) {
          e.preventDefault();
          createEventFromActivity(act);
        }
      } else if (e.key.toLowerCase() === "l" && selectedRow.value !== null) {
        e.preventDefault();
        linkSelectionToRow(selectedRow.value);
      } else if (e.key.toLowerCase() === "j" && events.value.length) {
        e.preventDefault();
        selectedRow.value = selectedRow.value === null ? 0 : Math.min(events.value.length - 1, selectedRow.value + 1);
      } else if (e.key.toLowerCase() === "k" && events.value.length) {
        e.preventDefault();
        selectedRow.value = selectedRow.value === null ? 0 : Math.max(0, selectedRow.value - 1);
      } else if (e.key === "Delete" && selectedRow.value !== null) {
        e.preventDefault();
        deleteRow(selectedRow.value);
      }
    }

    function onBeforeUnload(e) {
      if (saveTimer) saveNow(); // localStorage è sincrono: basta svuotare il debounce
      if (saveState.value === "error") {
        e.preventDefault();
        e.returnValue = "";
      }
    }

    onMounted(() => {
      fetch("guidelines.md")
        .then((r) => (r.ok ? r.text() : ""))
        .then((t) => (guidelines.value = t))
        .catch(() => {});
      loadLauncher();
      window.addEventListener("keydown", onKeyDown);
      window.addEventListener("beforeunload", onBeforeUnload);
    });
    onUnmounted(() => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("beforeunload", onBeforeUnload);
    });

    return {
      MONTHS_IT, displayText, guidelinesHtml,
      openOrganRow, organQuery, filteredBodies,
      openOrganMenu, pickOrganBody, commitOrganInput, onOrganBlur,
      launcherMode, savedSession, guidelines, uploadForm, uploadError, uploading, dirtySinceDownload,
      onFileSelected, onJsonSelected, onNotesFileSelected, submitUpload, resumeStored, backToLauncher,
      exportJson, downloadDraft, exportErrorsModal, jumpToDocId,
      project, currentIndex, currentDoc, events, spansByRow, datePartsByRow, status, notes, validation,
      docFilter, onlyFlaggedRows, filteredDocuments, docsWithErrorsCount, docsWithNotesCount, canPrevDoc, canNextDoc,
      selectedRow, hoveredRow, dragArmedRow, dragFromRow, dragOverRow, saveState, showHelp, showGuidelines,
      canUndo, canRedo, docErrors, docWarnings, docNotes, docMeta, docOptionLabel,
      rowErrors, rowWarnings, rowNotes, hasMissingKeys, repairMissingKeys, setDocFilter, showField, sectionChunks,
      openDoc, prevDoc, nextDoc, scheduleSave,
      selectRow, createEventFromActivity, linkSelectionToRow, clearRowSpans,
      onDragStart, onDragOver, onDragLeave, onDrop, onDragEnd,
      daysForRow, onDatePartChange, clearDate,
      onEdit, onActivityChange, onSedeChange,
      toggleCommission, addChip, removeChip,
      moveRow, duplicateRow, deleteRow, undo, redo,
    };
  },
}).mount("#app");
