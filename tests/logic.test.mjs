// Test della logica del browser: node --test tests/logic.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  loadTexts, segmentText, findDateSpans, validateEvents, checkWarnings,
  parseAnnotationJson, parseNotesCsv, buildExport, buildWorkFile, formatAnnotationJson,
} from "../docs/logic.js";

const cases = JSON.parse(readFileSync(new URL("./fixtures/validation_cases.json", import.meta.url), "utf-8"));
const ev = (o = {}) => ({ ...cases[0].event, ...o });

for (const c of cases) {
  test(`shared validation: ${c.name}`, () => {
    assert.equal(validateEvents([c.event]).length === 0, c.valid, JSON.stringify(validateEvents([c.event])));
  });
}

test("CSV with quotes, commas, newlines and BOM", () => {
  const csv = '\uFEFFcase_id,lavori_preparatori,legislature\r\nL1,"Testo, con ""virgolette""\nsu due righe",13\r\n\r\nL2,Semplice,14\n';
  const docs = loadTexts(csv);
  assert.deepEqual(docs.map((d) => d.case_id), ["L1", "L2"]);
  assert.equal(docs[0].text, 'Testo, con "virgolette"\nsu due righe');
  assert.deepEqual(docs[1].metadata, { legislature: "14" });
  assert.throws(() => loadTexts("id,x\n1,2"), /colonne/);
  assert.throws(() => loadTexts("case_id,lavori_preparatori\nA,x\nA,y"), /duplicato/);
});

test("chamber sections, including 'deputati: (atto ...)' and typos", () => {
  const raw = "Senato della Repubblica (atto n. 772): Presentato. Camera dei deputati: (atto n. 2654). Assegnato. Sentato della Repubblica (atto n. 1): Fine.";
  const secs = segmentText(raw);
  assert.deepEqual(secs.map((s) => s.chamber), ["senato", "camera", "senato"]);
  assert.equal(secs[1].text, " Assegnato. ");
  for (const s of secs) assert.equal(raw.slice(s.start, s.end), s.text);
  assert.deepEqual(segmentText("Senza intestazione").map((s) => s.chamber), [null]);
});

test("date mentions", () => {
  const text = "Presentato il 10 gennaio 2000; esaminato il 3 e 4 Maggio 2000, il 1\u009b giugno.";
  assert.deepEqual(findDateSpans(text).map(([s, e]) => text.slice(s, e)), ["10 gennaio 2000", "3 e 4 Maggio 2000", "1\u009b giugno"]);
});

test("warnings", () => {
  const msgs = checkWarnings([ev({ date: null }), ev({ date: null }), ev({ persons: ["ON. ROSSI"] })]).map((w) => w.message);
  assert.ok(msgs.includes("Date is null"));
  assert.ok(msgs.includes("Duplicate identical event"));
  assert.ok(msgs.some((m) => m.includes("title prefix")));
  const aula = checkWarnings([ev({ activity: "esame_aula" })]).map((w) => w.message);
  assert.deepEqual(aula, ["esame_aula without approvazione in camera"]);
});

test("export: blocks empty/invalid docs, renumbers, byte format like Python", () => {
  assert.equal(validateEvents([])[0].row, null);
  const bad = buildExport(["L1", "L2"], { L1: [ev()] });
  assert.equal(bad.content, null);
  assert.deepEqual(bad.errors.map((e) => e.case_id), ["L2"]);
  const good = buildExport(["L1"], { L1: [ev({ sequence_id: 7, persons: ["NICOLÒ"] })] });
  assert.equal(JSON.parse(good.content).casi[0].eventi[0].sequence_id, 1);
  assert.ok(good.content.includes("NICOLÒ") && !good.content.endsWith("\n"));
  assert.equal(formatAnnotationJson([]), '{\n  "casi": []\n}');
});

test("draft file round-trips and native files enable review", () => {
  const session = { user: "A", mode: "annotate", blind: true, annotations: { L1: [ev()] }, spans: { L1: [{ sequence_id: 1, spans: [[0, 5]] }] }, status: {}, notes: {} };
  const work = buildWorkFile(session, ["L1", "L2"]);
  const back = parseAnnotationJson(work, new Set(["L1", "L2"]));
  assert.ok(back.work);
  assert.deepEqual(back.annotations, { L1: [ev()] });
  assert.deepEqual(back.work.spans, session.spans);
  const native = parseAnnotationJson(formatAnnotationJson([{ case_id: "L1", eventi: [ev()] }]), new Set(["L1"]));
  assert.equal(native.work, null);
  assert.throws(() => parseAnnotationJson('{"casi":[{"case_id":"X","eventi":[]}]}', new Set(["L1"])), /X/);
  assert.throws(() => parseAnnotationJson('{"law_id":1}\n', new Set()), /JSON|casi/);
});

test("notes CSV", () => {
  const notes = parseNotesCsv("law_id,ref_event,pred_event,attribute,verdict,note\nL1,2-3,,date,wrong,Check\nL1,,,activity,missing,Manca\n");
  assert.deepEqual(notes.L1.map((n) => n.rows), [[1, 2], []]);
  assert.throws(() => parseNotesCsv("x,y\n1,2"), /doc_id/);
});
