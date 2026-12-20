# Linee Guida di Annotazione — Eventi Legislativi

## Codebook delle 8 attività (tasti 1–8)

1. **presentazione**
   Presentazione del disegno di legge da parte dei proponenti (es. *"Presentato dal Ministro..."*, *"Presentato dall'on. ..."*). Di norma compare una volta sola, nella prima camera. `sede` sempre `null`.
2. **assegnazione**
   Assegnazione alla commissione referente/deliberante/legislativa/redigente (es. *"Assegnato alla Commissione X, in sede referente"*). Anche *"Trasferito"* va registrato come `assegnazione`. Nella seconda camera l'iter riparte da un'`assegnazione`.
3. **richiesta_parere**
   Richiesta di parere ad altre commissioni (es. *"con pareri delle Commissioni I e V"*). `sede` è **sempre** `consultiva`.
4. **esame_commissione**
   Esame in commissione in un dato giorno (incluso l'esame in sede consultiva delle commissioni chiamate a esprimere parere). Un evento separato per ciascuna data di esame.
5. **relazione**
   Presentazione/annuncio della relazione della commissione all'Assemblea (es. *"Relazione scritta annunciata il..."*). I relatori vanno registrati in `persons`. `sede` sempre `null`.
6. **esame_aula**
   Discussione, esame o votazione in Aula / Assemblea in un dato giorno. Va **sempre** registrato separatamente da `approvazione`, anche se avvengono nello stesso giorno. `sede` sempre `null`.
7. **approvazione**
   Approvazione del disegno di legge da parte dell'Aula o, in sede `deliberante`/`legislativa`, da parte della commissione. Spunta `con_modificazioni` se approvato *"con modificazioni"*.
8. **stralcio**
   Separazione di parte di un disegno di legge in un atto distinto: va registrato sia quando l'atto origina da uno stralcio (*"risultante dallo stralcio..."*) sia quando viene deliberato uno stralcio (*"deliberato lo stralcio..."*).

---

## Regole di estrazione (allineate al prompt)

1. **Una sola data per evento**: *"esaminato il 3 e 4 maggio"* = 2 eventi; *"9, 16 e 23 marzo 2011"* = 3 eventi (i giorni ereditano il mese e l'anno seguenti). Lascia data vuota (`null`) solo se il testo non indica alcuna data.
2. **Attività diverse nello stesso giorno = eventi separati**: esame e approvazione nello stesso giorno sono sempre 2 righe distinte.
3. **Commissioni, assegnazioni e pareri**:
   - Commissioni permanenti numerate: formato `COMMISSIONE <numero arabo>` (usa i bottoni `1–14`).
   - Giunte, Comitati e Commissioni Speciali/Bicamerali: **nome esteso originario** come nel testo, in **MAIUSCOLO**, senza preposizioni iniziali (es. `COMMISSIONE PER LE QUESTIONI REGIONALI`).
   - Più commissioni nella stessa data (es. *Commissioni riunite* o *pareri delle Commissioni I, II e IV*) = **1 solo evento** con tutte le commissioni. Se divise su date diverse = 1 evento per data.
   - Assegnazione con pareri = 1 evento `assegnazione` (commissione principale) + 1 evento `richiesta_parere` (tutte le commissioni consultive, stessa data, `sede = consultiva`).
   - Se la commissione di esame non è ripetuta (*"Esaminato dalla commissione..."*), usa la commissione dell'assegnazione.
4. **Esame in Aula vs Approvazione**: *"discusso e approvato"*, *"esaminato in Aula e approvato"* = sempre 2 eventi distinti (`esame_aula` + `approvazione`).
5. **Esclusioni**: ignora *"Avvertenze"*, *Gazzetta Ufficiale*, entrate in vigore e note di coordinamento.
6. **Sede (regola rigorosa)**:
   - `richiesta_parere` → sempre `consultiva`.
   - `presentazione`, `esame_aula`, `relazione` → sempre `null`.
   - `assegnazione`, `esame_commissione`, `approvazione`, `stralcio` → imposta `sede` **solo se la parola compare esplicitamente nella frase di quell'evento**, altrimenti lascia `null` (non ereditare da eventi precedenti).
7. **Persone (`persons`) e `co_firmatari`**:
   - Inserisci nome e cognome in **MAIUSCOLO**, **senza titoli** (`on.`, `sen.`, `Ministro`, ecc.).
   - Non scrivere mai `"ed altri"` tra le persone: spunta invece `co_firmatari`.
   - Non inserire i parlamentari citati tra parentesi accanto agli atti di un *"Testo Unificato"*.
8. **Atti unificati (`atti_unificati`)**:
   - Solo i numeri degli atti unificati (es. `151`, `638`), mai i numeri di relazione (`.../A`).
   - Nell'esempio di riferimento, gli `atti_unificati` si registrano sull'evento `approvazione` (non su `esame_aula`).
