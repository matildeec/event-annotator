import { createApp, ref, computed, nextTick, onMounted, onUnmounted } from "./vendor/vue.esm-browser.prod.js";

const LOCKED_NULL_SEDE = new Set(["presentazione", "esame_aula", "relazione"]);
const MAX_HISTORY = 50;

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
    // Launcher state
    const launcherMode = ref(false);
    const workspacePath = ref("");
    const savedProjects = ref([]);
    const uploadForm = ref({
      name: "",
      user: "ME",
      filename: "",
      csv_text: "",
      id_column: "case_id",
      text_column: "lavori_preparatori",
    });
    const uploadError = ref("");
    const uploading = ref(false);

    // Active project state
    const project = ref(null);
    const currentIndex = ref(0);
    const currentDoc = ref(null);

    const events = ref([]);
    const spansByRow = ref([]); // parallelo a events: [[start, end], ...] per riga
    const datePartsByRow = ref([]); // parallelo a events: { d, m, y } per selettore data
    const status = ref({ status: "todo", uncertain: false, note: "" });
    const validation = ref({ errors: [], warnings: [] });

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
    const guidelinesHtml = computed(() => renderMarkdown(project.value?.guidelines || ""));
    const filteredBodies = computed(() => {
      const q = organQuery.value.trim().toUpperCase();
      if (!q) return UNNUMBERED_BODIES;
      return UNNUMBERED_BODIES.filter((b) => b.includes(q));
    });

    function rowErrors(idx) {
      return validation.value.errors.filter((e) => e.row === idx);
    }
    function rowWarnings(idx) {
      return validation.value.warnings.filter((w) => w.row === idx);
    }

    function hasFieldValue(ev, field) {
      const val = ev[field];
      if (Array.isArray(val)) return val.length > 0;
      if (typeof val === "boolean") return val === true;
      return val !== null && val !== "";
    }

    function showField(ev, field) {
      const allowed = ACTIVITY_FIELDS[ev.activity];
      if (!allowed) return true;
      return allowed.has(field) || hasFieldValue(ev, field);
    }

    // --- Launcher actions ---
    async function loadLauncher() {
      const res = await fetch("/api/projects");
      const data = await res.json();
      workspacePath.value = data.workspace || "";
      savedProjects.value = data.projects || [];
      if (data.active) {
        launcherMode.value = false;
        await loadProject();
      } else {
        project.value = null;
        currentDoc.value = null;
        launcherMode.value = true;
      }
    }

    async function onFileSelected(domEvent) {
      uploadError.value = "";
      const file = domEvent.target.files?.[0];
      if (!file) return;
      uploadForm.value.filename = file.name;
      uploadForm.value.csv_text = await file.text();
      if (!uploadForm.value.name) {
        uploadForm.value.name = file.name.replace(/\.csv$/i, "").replace(/[^A-Za-z0-9_-]+/g, "_");
      }
    }

    async function submitUpload() {
      uploadError.value = "";
      uploading.value = true;
      try {
        const res = await fetch("/api/projects/upload", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(uploadForm.value),
        });
        const data = await res.json();
        if (!res.ok) {
          uploadError.value = data.detail || "Errore nel caricamento CSV";
          return;
        }
        launcherMode.value = false;
        await loadProject();
      } catch (err) {
        uploadError.value = String(err);
      } finally {
        uploading.value = false;
      }
    }

    async function openSavedProject(name, user) {
      uploadError.value = "";
      const res = await fetch("/api/projects/open", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, user }),
      });
      if (!res.ok) {
        const data = await res.json();
        uploadError.value = data.detail || "Impossibile aprire il progetto";
        return;
      }
      launcherMode.value = false;
      await loadProject();
    }

    async function backToLauncher() {
      if (saveTimer) await saveNow();
      await fetch("/api/projects/close", { method: "POST" });
      await loadLauncher();
    }

    // --- Export from browser ---
    async function triggerDownload(url, fallbackName) {
      const res = await fetch(url);
      if (res.status === 400) {
        const data = await res.json();
        exportErrorsModal.value = data.errors || [];
        return;
      }
      if (!res.ok) {
        alert(`Errore durante l'export (HTTP ${res.status})`);
        return;
      }
      const blob = await res.blob();
      const cd = res.headers.get("Content-Disposition") || "";
      const m = cd.match(/filename="([^"]+)"/);
      const filename = m ? m[1] : fallbackName;
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(a.href);
    }

    async function exportJson() {
      if (saveTimer) await saveNow();
      await triggerDownload("/api/export", `annotation_${project.value.user}.json`);
    }

    async function downloadDraft() {
      exportErrorsModal.value = [];
      await triggerDownload("/api/export?draft=true", `draft_annotation_${project.value.user}.json`);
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

    async function saveNow() {
      if (!currentDoc.value) return;
      if (saveTimer) {
        clearTimeout(saveTimer);
        saveTimer = null;
      }
      saveState.value = "saving";
      try {
        const res = await fetch(`/api/doc/${encodeURIComponent(currentDoc.value.case_id)}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            events: events.value,
            spans: serializeSpans(),
            status: status.value,
          }),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        validation.value = data.validation;
        if (data.status && data.status.status) {
          status.value.status = data.status.status;
          project.value.documents[currentIndex.value].status = data.status.status;
        }
        saveState.value = "saved";
      } catch (err) {
        console.error(err);
        saveState.value = "error";
      }
    }

    async function loadProject() {
      const res = await fetch("/api/project");
      if (!res.ok) {
        launcherMode.value = true;
        return;
      }
      project.value = await res.json();
      if (project.value.documents.length > 0) {
        const savedIdx = Number(localStorage.getItem(`ea_last_${project.value.name}_${project.value.user}`) || 0);
        const startIdx = savedIdx >= 0 && savedIdx < project.value.documents.length ? savedIdx : 0;
        await openDoc(startIdx);
      }
    }

    async function openDoc(idx) {
      if (saveTimer) await saveNow();
      currentIndex.value = idx;
      const docId = project.value.documents[idx].case_id;
      localStorage.setItem(`ea_last_${project.value.name}_${project.value.user}`, String(idx));

      const res = await fetch(`/api/doc/${encodeURIComponent(docId)}`);
      const data = await res.json();
      currentDoc.value = data;
      events.value = data.events || [];
      const loadedSpans = data.spans || [];
      spansByRow.value = events.value.map((_, i) => {
        const found = loadedSpans.find((s) => s.sequence_id === i + 1);
        return found ? found.spans : [];
      });
      datePartsByRow.value = events.value.map((ev) => parseDateParts(ev.date));
      status.value = {
        status: data.status?.status || "todo",
        uncertain: Boolean(data.status?.uncertain),
        note: data.status?.note || "",
      };
      validation.value = data.validation || { errors: [], warnings: [] };
      selectedRow.value = events.value.length ? 0 : null;
      hoveredRow.value = null;
      undoStack.value = [];
      redoStack.value = [];
      saveState.value = "saved";
    }

    function prevDoc() {
      if (currentIndex.value > 0) openDoc(currentIndex.value - 1);
    }
    function nextDoc() {
      if (project.value && currentIndex.value < project.value.documents.length - 1) {
        openDoc(currentIndex.value + 1);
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

      const allLinkedFlat = spansByRow.value.flat();
      const eventDates = new Set(events.value.map((e) => e.date).filter(Boolean));
      const entries = currentDoc.value?.date_entries || (currentDoc.value?.date_spans || []).map(([s, e]) => ({ start: s, end: e, dates: [] }));
      const uncoveredDates = entries
        .filter(({ start: ds, end: de, dates }) => {
          if (!(de > secStart && ds < secEnd)) return false;
          const bySpan = allLinkedFlat.some(([s, e]) => s < de && ds < e);
          const byDate = dates.length > 0 && dates.every((d) => eventDates.has(d));
          return !bySpan && !byDate;
        })
        .map(({ start, end }) => [start, end]);

      const pts = new Set([0, len]);
      linked.forEach(({ s, e }) => {
        pts.add(Math.max(0, s - secStart));
        pts.add(Math.min(len, e - secStart));
      });
      uncoveredDates.forEach(([s, e]) => {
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
        const isUncoveredDate = !isLinked && uncoveredDates.some(([s, e]) => s <= absA && e >= absB);
        chunks.push({
          text: sec.text.slice(a, b),
          isLinked,
          isActive,
          isUncoveredDate,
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
      if (saveState.value === "saving" || saveTimer !== null) {
        e.preventDefault();
        e.returnValue = "";
      }
    }

    onMounted(() => {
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
      launcherMode, workspacePath, savedProjects, uploadForm, uploadError, uploading,
      onFileSelected, submitUpload, openSavedProject, backToLauncher,
      exportJson, downloadDraft, exportErrorsModal, jumpToDocId,
      project, currentIndex, currentDoc, events, spansByRow, datePartsByRow, status, validation,
      selectedRow, hoveredRow, dragArmedRow, dragFromRow, dragOverRow, saveState, showHelp, showGuidelines,
      canUndo, canRedo, docErrors, docWarnings, docMeta,
      rowErrors, rowWarnings, showField, sectionChunks,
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
