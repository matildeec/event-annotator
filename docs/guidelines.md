## Codebook delle 8 attività

| Tasto | Attività | Quando si usa | Esempio nel testo | Sede |
|---|---|---|---|---|
| 1 | **presentazione** | Il disegno di legge viene presentato dai proponenti. Di norma una sola volta, nella prima camera. | *"Presentato dal Ministro..."*, *"Presentato dall'on. ..."* | sempre `null` |
| 2 | **assegnazione** | Assegnazione alla commissione competente. Anche *"Trasferito"* è un'assegnazione. Nella seconda camera l'iter riparte da qui. | *"Assegnato alla Commissione X, in sede referente"* | solo se scritta |
| 3 | **richiesta_parere** | Richiesta di parere ad altre commissioni. | *"con pareri delle Commissioni I e V"* | sempre `consultiva` |
| 4 | **esame_commissione** | Esame in commissione in un dato giorno, compreso l'esame delle commissioni consultive. Un evento per ogni data. | *"Esaminato dalla V commissione il 15 marzo"* | solo se scritta |
| 5 | **relazione** | Presentazione o annuncio della relazione della commissione all'Assemblea. I relatori vanno in `persons`. | *"Relazione scritta annunciata il..."* | sempre `null` |
| 6 | **esame_aula** | Discussione, esame o votazione in Aula in un dato giorno. Sempre separato da `approvazione`. | *"Esaminato in Aula il..."* | sempre `null` |
| 7 | **approvazione** | Approvazione da parte dell'Aula o, in sede deliberante/legislativa, della commissione. Spunta `con_modificazioni` se approvato *"con modificazioni"*. | *"approvato il 12 aprile 1989"* | solo se scritta |
| 8 | **stralcio** | Parte di un disegno di legge separata in un atto distinto: sia quando l'atto nasce da uno stralcio, sia quando lo stralcio viene deliberato. | *"risultante dallo stralcio..."*, *"deliberato lo stralcio..."* | solo se scritta |

---

## Regole

### 1. Un evento = una data

- *"esaminato il 3 e 4 maggio"* → **2 eventi**.
- *"9, 16 e 23 marzo 2011"* → **3 eventi**: i giorni prendono mese e anno da quelli che seguono.
- Lascia la data vuota solo se il testo non ne indica nessuna.

### 2. Un evento = un'attività

- Attività diverse nello stesso giorno sono **eventi separati**.
- *"discusso e approvato"*, *"esaminato in Aula e approvato"* → sempre `esame_aula` + `approvazione`.

### 3. Commissioni

- Commissioni permanenti numerate: `COMMISSIONE <numero arabo>` (usa i bottoni `1–14`). Es. *"2a commissione"* → `COMMISSIONE 2`.
- Giunte, Comitati, Commissioni speciali o bicamerali: **nome completo** come nel testo, in **MAIUSCOLO**, senza preposizioni iniziali (es. `COMMISSIONE PER LE QUESTIONI REGIONALI`).
- Non riportare i motivi dell'assegnazione (es. *"per i presupposti di costituzionalità"*): solo il nome della commissione.
- Se chi agisce non è un organo parlamentare, lascia le commissioni vuote.
- Più commissioni nella stessa data (*Commissioni riunite*, *pareri delle Commissioni I, II e IV*) → **1 evento** con tutte le commissioni.
- Date diverse (*"parere delle Commissioni 1, 2, 3 il 3, 4, 5 giugno"*) → 1 evento per data, ciascuno **solo con la commissione di quel giorno**.
- Assegnazione con pareri → `assegnazione` (commissione principale) + `richiesta_parere` (tutte le commissioni consultive, stessa data).
- Se l'esame non ripete la commissione (*"Esaminato dalla commissione..."*), usa quella dell'assegnazione.

### 4. Sede

- `richiesta_parere` → sempre `consultiva`.
- `presentazione`, `esame_aula`, `relazione` → sempre `null`.
- Tutte le altre attività → indica la sede **solo se la parola compare nella frase di quell'evento**. Non ereditarla dagli eventi precedenti.

### 5. Persone e co-firmatari

- Il nome **così come compare nel testo** (spesso solo il cognome: *"(DE MITA)"* → `DE MITA`), in **MAIUSCOLO** e **senza titoli** (`on.`, `sen.`, `Ministro`, …). Non aggiungere nomi di battesimo che il testo non riporta.
- Mai scrivere `ed altri` tra le persone: spunta `co_firmatari`.
- Non inserire i parlamentari citati tra parentesi accanto agli atti di un *"Testo unificato"*.

### 6. Atti unificati

- Solo i numeri degli atti (es. `151`, `638`), mai quelli delle relazioni (`.../A`).
- Vanno sull'evento `approvazione`, non su `esame_aula`.

### 7. Cosa ignorare

- *Avvertenze*, *Gazzetta Ufficiale*, entrata in vigore e note di coordinamento.
