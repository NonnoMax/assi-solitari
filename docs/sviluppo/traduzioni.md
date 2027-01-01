# Lingue e traduzioni

Un meccanismo solo per applicazione, sito locale e sito: `core/lingua.py` (senza Qt), le traduzioni in
`lingue/<codice>.json` («testo italiano → testo tradotto»), la lingua in `impostazioni.json` (`lingua`).
Finché non si sceglie vale quella del computer (`lingua.del_computer`), nella pagina quella del browser: italiano se è italiano (o non si
sa), altrimenti inglese. La home page del sito manda da sé alla versione inglese chi arriva da fuori con un browser in un'altra lingua.

**Nel codice** il testo resta in italiano, dentro `tr`; i valori hanno un nome fra graffe, mai f-string:

```python
tr("Partite vinte: {n}", n=vinte)
trn("{n} gioco", "{n} giochi", quanti)
tr("Salva", contesto="sport")        # la stessa parola con due traduzioni: voce «Salva¦sport»
```

- Tabelle scritte in testa a un modulo: `testi({...})` le segna, `traduci(...)` le traduce **quando si mostrano**
  (mai `tr` all'import: nel server la lingua cambia a ogni richiesta). Le chiavi dei dizionari non si traducono. Mai `traduci` su
  tuple che contengono anche un identificatore: «ribaltamenti» o «colonne» sono pure parole tradotte, e la chiave diventa «recycles»
  (`catalogo_giochi.filtri_da_mostrare` traduce solo titoli e voci).
- Testi HTML lunghi (Guida del wizard, Scopo, istruzioni sull'IA): `testi_html("""…""")` in testa al modulo e `tr_html(…)` quando si
  mostrano. Si traducono a pezzi (un paragrafo, una voce, una cella); i pezzi di solo codice si saltano. Niente f-string:
  i valori si mettono dopo, al posto di segni come `@DOC@`.
- Voci del wizard (`_DSL_*`, `TIPI_ZONA`, tabelle di `glossario_mosse`, docstring di `dsl_costruzione` e `dsl_vincoli`): le parole del
  DSL restano in italiano, le spiegazioni le raccoglie `tools.traduzioni` da sé e si traducono dove si mostrano.
  Codice generato, analisi e avvisi salvati con il gioco sono uguali in ogni lingua.
- Testi dei campi del wizard: `configurazione_wizard.aiuto(chiave)` e `passo(chiave)`, non le tabelle `AIUTI` e `PASSI`.
- Restano in italiano anche le richieste per l'IA, `tools/correzioni.py`, `verifica_struttura` e i tutorial.
- Nomi salvati nei file o confrontati (nomi dei temi, chiavi, esiti) restano in italiano: si traduce solo quello
  che si vede (`addItem(tr(nome), nome)` e poi `currentData()`).
- Mai confrontare un testo mostrato con una stringa italiana (`b.text() == "Annulla"`, dizionari con i testi dei pulsanti come
  chiavi): in inglese non corrisponde più. Si confronta con `tr("Annulla")` o, meglio, con una chiave a parte.
- `data_ora(quando)`: 25/12/2026 08:13 in italiano, 2026-12-25 08:13 nelle altre lingue.
- `decimali(numero)`: virgola in italiano, punto in inglese. `originale(tradotto)`: il testo italiano di una voce mostrata (il
  log operazioni resta in italiano in ogni lingua). `db_partite.mazzo_leggibile`: il mazzo salvato, da mostrare.
- Etichette dei giochi (parametri, zone, assi): nei file restano in italiano e si traducono dove si mostrano;
  `tools.traduzioni` le raccoglie da `giochi/*.py`.
- Restano in italiano: nomi delle regole, identificatori, commenti, nomi dei giochi, parole del DSL, testi scritti dall'utente.

**Pagina web**: `web/statico/lingua.js` si carica per primo, mette `LINGUA`, `tr(testo, {valori})` e `trn`; se la lingua non è
l'italiano legge `testi.<codice>.js` (dal server o, nel sito, scritto da `tools.crea_sito`). `traduciPagina()` traduce
`index.html` pezzo per pezzo, con `title`, `aria-label`, `placeholder` e `alt`; con l'attributo `data-testo` tutto il contenuto
dell'elemento è una frase unica. La scelta sta nel browser e parte con ogni richiesta (`opzioni.lingua` nei POST,
`?lingua=` nei GET): Python la vede con `impostazioni.solo_qui`. Nel sito i dati già pronti (giochi, schede, menu, voci
del wizard) stanno in una cartella per lingua (`dati/<lingua>/`).

- In JavaScript i contesti si scrivono nel testo: `tr("File¦righe")`. `quanti(n, "gioco", "giochi")` (`app.js`) traduce da sé le
  due parole; numeri, date e ore con `PAESE` e `dataOra`. Non chiamare `tr` una variabile (riga di tabella): copre la funzione.
- `browser/python.js` gira in un thread a parte, senza traduzioni: manda testo italiano e valori, li traduce `ponte.js`.
- Le voci della descrizione arrivano al wizard con `nome` (la chiave, italiana) ed `etichetta` (quella da mostrare).
- `?lingua=en` nell'indirizzo sceglie la lingua (lo usa la home page).

**Home page**: un solo sorgente in italiano, `web/home/index.html`; `tools.crea_sito` ne fa `index.html` e `<lingua>/index.html`, traducendo
ogni pezzo di testo fra due tag: le frasi con un collegamento in mezzo vanno scritte in modo che ogni pezzo stia in piedi da solo.

**Applicazione**: la lingua si legge una volta sola e cambia al riavvio (`main_window._cambia_lingua`). In inglese non si
caricano le traduzioni di Qt.

**Descrizioni dei giochi**: si traducono quando si mostrano (`descrizione.nella_lingua`, chiamata da `descrizione_html`), riga per
riga, da `lingue/descrizioni_<codice>.json` («riga italiana, senza il punto → riga tradotta»). Un file a parte: «vuoto» o «nessuna»
lì hanno un senso solo, e la pagina web non lo carica. Una riga che manca (gioco dell'utente) e i testi fuori dal formato
standard restano come sono. Nel gioco, nel wizard e nel database il testo salvato è sempre quello originale. I parametri citati
fra «» devono avere lo stesso nome del campo in `en.json`. Cambiando o aggiungendo un gioco: `tools.traduzioni aggiorna`.

**Guida**: `lingue/guida_<codice>.json`, un pezzo per paragrafo, titolo o cella come li divide Sphinx (`:doc:`, `:ref:`, testo fra
\`\` e indirizzi restano uguali). `make html` genera l'italiano in `docs/build/html` e l'inglese in `en/`: con `GUIDA_LINGUA=en`
`docs/source/conf.py` ne fa il catalogo per Sphinx e lascia fuori le note per chi sviluppa, a cui i collegamenti arrivano in
italiano. La pagina del formato (`wizard_formato`) è tradotta: le parole del vocabolario e gli esempi restano uguali, le celle di solo
codice non si elencano. `docs/formato_analisi_gioco.md`, che si dà all'IA, resta in italiano. `percorsi.pagina_guida` sceglie la pagina nella lingua in uso. Schermate: `tools.schermate en` scrive
`nome.en.png`, che Sphinx e la home page inglese prendono al posto di `nome.png`.

## Procedura

```bash
.venv/bin/python -m tools.traduzioni da-segnare [file…]   # testi mostrati ma non ancora dentro tr()
.venv/bin/python -m tools.traduzioni aggiorna             # aggiunge ai file di lingue/ le voci nuove, vuote
.venv/bin/python -m tools.traduzioni [--tutto]            # che cosa manca, voci in più, graffe, tag o (descrizioni) numeri diversi
```

Cambiando un testo italiano cambia la sua voce: la vecchia compare fra «Non più nel codice», con la traduzione da spostare.
Una voce vuota si vede in italiano. Inglese americano (color, gray, center, analyze; solitaire, non patience), tallone = stock, pozzo = waste, basi = foundations,
partita = deal (gioco = game), ribaltamenti = recycles, ridistribuzioni = redeals, Database Partite = Results Database.
