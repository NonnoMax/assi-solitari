"""
ui/finestra_info.py
===================
Finestre del menu Aiuto: «Scopo…» (a cosa serve il programma), «Analizzare
un nuovo gioco con Claude…» (come ottenere da un'altra conversazione Claude
il file di analisi di un solitario e importarlo), «Database Solitari»
(analisi a comando, accesso a Claude e costi) e «Autore e versione…».
"""
import html
import os

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QApplication, QDialog, QVBoxLayout, QHBoxLayout, QTextBrowser,
                             QDialogButtonBox, QMessageBox, QPushButton, QLabel)

from core import info_app, percorsi
from core.testo_scopo import scopo
from core.lingua import testi_html, tr, tr_html
from ui import analisi_gioco as ag


def mostra_scopo(parent=None):
    """Finestra con lo scopo del programma."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(tr("Scopo — {nome}", nome=tr(info_app.NOME)))
    dlg.resize(640, 600)
    lay = QVBoxLayout(dlg)
    testo = QTextBrowser()
    testo.setOpenExternalLinks(True)
    testo.setHtml(scopo())
    lay.addWidget(testo)
    bottoni = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    bottoni.rejected.connect(dlg.reject)
    lay.addWidget(bottoni)
    dlg.exec()


_server_guida = None


def _servi_guida(cartella: str) -> str:
    """Indirizzo locale della guida, servita solo a questo computer finché l'app è aperta."""
    global _server_guida
    if _server_guida is None:
        import functools
        import threading
        from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

        class Gestore(SimpleHTTPRequestHandler):
            def log_message(self, *_):
                pass                      # niente righe nel terminale

        _server_guida = ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Gestore, directory=cartella))
        threading.Thread(target=_server_guida.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{_server_guida.server_address[1]}/"


def apri_documentazione_sphinx(parent=None, pagina: str = "index.html"):
    """Apre nel browser una pagina della guida; se non è stata generata dice come farlo."""
    guida = percorsi.guida()
    if guida is None:
        QMessageBox.information(
            parent, tr("Documentazione"),
            tr("La documentazione Sphinx non è ancora stata generata.\n\n"
               "Dalla cartella del progetto:\n  cd docs && make html"))
        return
    pagina = percorsi.pagina_guida(pagina)
    indice = os.path.join(guida, pagina)
    indirizzo = QUrl.fromLocalFile(indice)
    if percorsi.APPIMAGE:     # Firefox «snap» non può leggere i file dentro l'AppImage
        indirizzo = QUrl(_servi_guida(guida) + pagina)
    if not QDesktopServices.openUrl(indirizzo):
        QMessageBox.warning(parent, tr("Documentazione"), tr("Non riesco ad aprire:\n{indice}", indice=indice))


_DOC = os.path.relpath(ag.FILE_DOCUMENTO, ag.ROOT)

ANALISI_CLAUDE_HTML = testi_html("""
<h2>Analizzare un nuovo gioco con Claude</h2>
<p>Da una pagina web con le regole di un solitario, Claude (in un'altra conversazione)
scrive l'<b>analisi del gioco</b>: un file JSON che il wizard sa caricare e da cui genera
il gioco.</p>
<p><b>Claude non è obbligatorio né consigliato:</b> va bene la chat di qualsiasi IA, e un gioco si
può sempre descrivere a mano nel wizard, senza nessuna IA.</p>
<p><b>La via più breve, per chi ha già Claude Code:</b> Strumenti → Database Solitari → <b>Nuovo gioco
con IA</b> fa tutto da solo. Qui sotto c'è la
procedura a mano.</p>

<h3>1. Chiedere l'analisi</h3>
<ol>
  <li><b>Allega il documento del formato</b>: <code>@DOC@</code> (pulsante
      «Apri la cartella del documento» qui sotto). Contiene il formato, i valori ammessi, le
      regole più comuni già tradotte e un esempio completo. Usa sempre la versione attuale del
      file: si rigenera quando il wizard impara qualcosa di nuovo.</li>
  <li><b>Copia questa richiesta</b> (pulsante «Copia la richiesta») e metti il link della
      pagina al posto di &lt;LINK&gt;:
      <blockquote><i>@RICHIESTA@</i></blockquote></li>
  <li><b>Se la conversazione non può aprire siti web</b>, incolla al posto del link tutto il
      testo della pagina, comprese le «istruzioni rapide» o le FAQ in fondo: lì ci sono spesso
      differenze da chiarire.</li>
  <li><b>Leggi le «assunzioni»</b> nella risposta: sono le scelte fatte dove la pagina era
      vaga o si contraddiceva. Se una non ti va bene, chiedi di cambiarla prima di
      salvare.</li>
</ol>
<p>Con Claude Code aperto nella cartella del progetto basta chiedere
«analizza &lt;LINK&gt; e aggiungilo agli esempi»: scrive il file in <code>analisi/</code>,
lo verifica e lo prova da solo.</p>

<h3>2. Il file e come importarlo</h3>
<p>L'altra conversazione produce <b>un solo file</b>: il blocco JSON. Salvalo in UTF-8 con il
nome del gioco, per esempio <code>S_Golf.json</code>: <b>S_</b> se il gioco richiede scelte,
<b>D_</b> se è deterministico.</p>
<p>Per controllarlo prima di importarlo (facoltativo), da terminale:<br>
<code>.venv/bin/python -m ui.analisi_gioco /percorso/S_Golf.json</code></p>
<p>Per importarlo nel wizard (<b>Strumenti → Wizard Nuovo Gioco…</b>, Ctrl+N):</p>
<table border="1" cellspacing="0" cellpadding="6">
  <tr><th>Come</th><th>Cosa fa</th></tr>
  <tr><td><b>Esempi → Esempi…</b> (Ctrl+Maiusc+E) → <b>Importa…</b></td>
      <td>Controlla il file e lo copia in <code>analisi/</code>: resta nell'elenco degli esempi
      e si carica con «Carica nel wizard». È la strada da usare se vuoi tenerlo.</td></tr>
  <tr><td><b>Esempi → Importa da esempio…</b> o <b>Importa da database…</b> (Ctrl+I)</td>
      <td>Carica il file direttamente nel wizard, senza aggiungerlo agli esempi: va bene per
      una prova veloce.</td></tr>
</table>

<h3>3. Dal file al gioco</h3>
<ol>
  <li>Le note dell'analisi (fonte, assunzioni, regole da completare a mano) sono nella scheda
      <b>«Assunzioni»</b> del wizard, che si apre da sola dopo l'importazione e resta con il
      gioco.</li>
  <li>Apri la scheda <b>«Cosa resta da fare»</b>: deve essere vuota, oppure riportare solo
      quello che è già in <code>regole_non_esprimibili</code>.</li>
  <li>Premi <b>Controlla compatibilità</b>: deve passare.</li>
  <li>Premi <b>Salva e installa</b>. Il wizard crea <code>giochi/&lt;nome&gt;.py</code> e
      aggiunge da solo il builder del tavolo, la sua registrazione e la voce del tavolo
      grafico, con un backup in <code>backup_giochi/</code>. Il gioco compare subito
      nell'elenco dell'Analizzatore.</li>
  <li><b>Gioca qualche centinaio di partite.</b> Se vinci sempre o non vinci mai, di solito
      c'è una regola tradotta male: ricontrolla le mosse nel wizard o le assunzioni.</li>
  <li><b>Controlla le assunzioni a mano:</b> click destro sul gioco → «Gioca una partita…» e
      gioca confrontando con il gioco vero (le assunzioni sono elencate a lato). Se il gioco
      vero si comporta diversamente, nel wizard (Esporta in Wizard…) togli la spunta
      «Accettata» all'assunzione nella scheda Assunzioni e scrivi cosa succede davvero; poi
      «Esporta l'analisi e copia la richiesta di correzione…» prepara il file e la richiesta da
      fare a Claude per correggere l'analisi.</li>
</ol>
<p>Per salvare o condividere l'analisi usa <b>Esporta…</b> nella finestra Esempi.</p>
""")


def mostra_analisi_claude(parent=None):
    """Istruzioni per far analizzare un nuovo gioco a Claude e importarlo."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(tr("Analizzare un nuovo gioco con Claude — {nome}", nome=tr(info_app.NOME)))
    dlg.resize(720, 680)
    lay = QVBoxLayout(dlg)
    testo = QTextBrowser()
    testo.setHtml(tr_html(ANALISI_CLAUDE_HTML).replace("@DOC@", _DOC)
                  .replace("@RICHIESTA@", html.escape(ag.RICHIESTA_CLAUDE)))
    lay.addWidget(testo)

    esito = QLabel()
    riga = QHBoxLayout()
    btn_copia = QPushButton(tr("Copia la richiesta"))
    btn_copia.setToolTip(tr("Copia negli appunti la richiesta da incollare nella conversazione"))

    def copia():
        QApplication.clipboard().setText(ag.RICHIESTA_CLAUDE)
        esito.setText(tr("Richiesta copiata: incollala e metti il link al posto di <LINK>."))
    btn_copia.clicked.connect(copia)
    btn_cartella = QPushButton(tr("Apri la cartella del documento"))
    btn_cartella.setToolTip(tr("Apre la cartella che contiene {doc}, da allegare alla conversazione", doc=_DOC))
    btn_cartella.clicked.connect(lambda: QDesktopServices.openUrl(
        QUrl.fromLocalFile(os.path.dirname(ag.FILE_DOCUMENTO))))
    riga.addWidget(btn_copia)
    riga.addWidget(btn_cartella)
    riga.addWidget(esito, 1)
    lay.addLayout(riga)

    bottoni = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    bottoni.rejected.connect(dlg.reject)
    lay.addWidget(bottoni)
    dlg.exec()


_ARTICOLO_PIANO = ("https://support.claude.com/en/articles/"
                   "15036540-use-the-claude-agent-sdk-with-your-claude-plan")

DATABASE_HTML = testi_html("""
<h2>Database Solitari</h2>
<p><b>Strumenti → Database Solitari</b> contiene i solitari elencati da Wikipedia. Per
ognuno conserva il nome, la descrizione, il file JSON dell'analisi e se è codificabile col
wizard. I giochi che hai già sono indicati e non si analizzano.</p>
<p><b>L'IA è facoltativa, e Claude non è obbligatorio né consigliato.</b> Tutto il resto del
programma funziona senza. Per analizzare regole nuove si può usare la chat di qualsiasi IA, anche
gratuita, Ollama sul proprio computer o Gemini; oppure descrivere il gioco a mano nel wizard. Chi
non ha un abbonamento Claude può ignorare le parti che lo riguardano.</p>
<p>I comandi stanno in un pannello a lato (<b>Sposta a destra</b> o <b>a sinistra</b>, in
fondo al pannello, lo cambia di lato), nei riquadri <b>Elenco</b>, <b>Gioco
selezionato</b>, <b>Analisi</b> e <b>Wizard</b>; in basso la riga di stato dice quale
operazione è in corso e a che punto è. Nella riga in alto ci sono il menu <b>File</b>
(<b>Aggiorna elenco</b>, <b>Archivio…</b>, <b>Backup ora</b>, <b>Recupera…</b>) e <b>Aiuto</b>.</p>
<ol>
  <li>In alto a destra si vede chi fa le analisi e quale chat si apre; <b>Cambia IA…</b> le
      cambia (sono le stesse voci del menu Opzioni).</li>
  <li><b>Modifica…</b> (o doppio clic sulla riga) cambia a mano i campi del gioco, tranne il
      nome. La <b>Fonte</b> può essere un collegamento o un <b>testo scritto a mano</b>, che poi
      l'analisi legge come regole; «Aggiorna elenco» non la sovrascrive.</li>
  <li><b>Elimina…</b> toglie i giochi selezionati, dopo conferma: file di analisi e giochi
      installati restano, e «Aggiorna elenco» non li rimette. Prima si salva un backup del
      database.</li>
  <li><b>Archivia…</b> accantona i giochi selezionati (anche più di uno): escono dall'elenco ma
      restano nell'<b>Archivio…</b>, da cui si riportano nel database scegliendone uno o più.</li>
  <li><b>Backup ora</b> salva una copia del database (cartella «Backup del database dei
      solitari», visibile in File → File salvati…). <b>Recupera…</b> riporta nel database uno o
      più giochi di un backup, o dei giochi già eliminati; un gioco già presente si sostituisce
      solo se lo si conferma.</li>
  <li><b>File → Aggiorna elenco</b> scarica i nomi. La pagina da cui prenderli si sceglie in
      <b>Opzioni → Fonte dei giochi…</b>: di norma è Wikipedia; con un altro sito l'elenco lo
      legge Claude.</li>
  <li><b>Nuovo gioco con IA</b>: scrivi il nome e il link delle regole (o incolla il
      testo). Fa da solo quello che descrive <i>Aiuto → Analizza un nuovo gioco con
      l'IA</i>: analisi, controllo e prova. L'installazione resta a comando.</li>
  <li><b>Analizza selezionati</b> o <b>Analizza i prossimi</b> chiede a Claude di analizzare i
      giochi. <b>Ferma</b> interrompe: le analisi finite restano salvate.</li>
  <li>L'avanzamento compare nel pannello a destra, e la riga del gioco in analisi è
      evidenziata nella tabella.</li>
  <li>Prima e dopo ogni analisi vi compare la percentuale usata del limite di 5 ore del
      piano; la differenza resta nella colonna <b>%C</b> (numero intero: un'analisi leggera può
      dare 0; conta anche il resto che fai con Claude nel frattempo).</li>
  <li><b>Installa…</b> aggiunge all'Analizzatore il gioco selezionato. Nessun gioco si installa
      da solo.</li>
  <li><b>Modifica Wizard</b>, per un gioco non codificabile: la prima volta Claude analizza se
      e come estendere il wizard (senza cambiare nulla) e salva l'analisi; dalla volta dopo non
      la ripete ed esegue la modifica in un terminale, chiedendo prima di cambiare i file. Dice
      sempre quale assistente userà, o avvisa se non è disponibile.</li>
  <li><b>Analisi Wizard</b> rilegge, copia o salva il prompt e l'analisi, anche se il gioco non
      è installato.</li>
</ol>

<h3>Il messaggio «Not logged in · Please run /login»</h3>
<p>L'analisi non è partita perché il comando <code>claude</code> (Claude Code), che il programma
usa per parlare con Claude, non è ancora collegato al tuo account. Non si è rotto niente e non
hai consumato nulla. L'accesso si fa una volta sola:</p>
<ol>
  <li>apri un terminale ed esegui<br><code>@CLAUDE@</code></li>
  <li>scrivi <code>/login</code> e premi Invio;</li>
  <li>scegli l'accesso con <b>l'abbonamento Claude</b> (non «Console» o «API») e conferma nel
      browser;</li>
  <li>chiudi con <code>/exit</code> e rilancia l'analisi.</li>
</ol>

<h3>Quanto costa</h3>
<p>Con l'abbonamento <b>non si paga niente in più</b>: le analisi
<a href="@ARTICOLO@">consumano i limiti d'uso del piano</a>. Si paga a consumo se si accede con
l'account Console (API), se è impostata la variabile <code>ANTHROPIC_API_KEY</code> o se è
attivo l'uso extra oltre i limiti del piano.</p>
<p>Analizzare tutti i giochi consuma parecchio: conviene procedere a gruppi di 5. Se si
raggiunge il limite l'analisi si ferma e si rilancia più tardi.</p>

<h3>Analisi automatiche gratuite con Gemini</h3>
<p>Al posto di Claude Code si può usare l'API di Google, che ha un piano gratuito:</p>
<ol>
  <li>crea una chiave su <a href="https://aistudio.google.com/apikey">aistudio.google.com/apikey</a>;</li>
  <li>scegli <b>Opzioni → Analisi automatica con → Gemini (API gratuita)</b> e incolla la
      chiave (si cambia poi con <b>Chiave Gemini…</b>);</li>
  <li>usa <b>Analizza selezionati</b> o <b>Analizza i prossimi</b> come sempre.</li>
</ol>
<p>Il piano gratuito ha un limite di richieste al giorno: quando è raggiunto l'analisi si
ferma e si rilancia più tardi. Un modello «flash-lite» permette più richieste ma sbaglia di
più. La colonna %C resta vuota. Nel piano gratuito Google può usare ciò che invii per
migliorare i suoi modelli. La chiave è salvata in chiaro in <code>impostazioni.json</code>,
solo su questo computer.</p>

<h3>Con un account gratuito</h3>
<p>L'analisi automatica non funziona, perché il piano gratuito non comprende Claude Code. Si fa
con la chat di claude.ai, pochi giochi al giorno:</p>
<p>La chat può essere anche di un'altra IA (Gemini, ChatGPT, Le Chat, DeepSeek): si sceglie in
<b>Opzioni → IA per la chat</b> e il pulsante <b>Apri…</b> prende il suo nome. Per un'IA che
non c'è, <b>Aggiungi un'IA…</b> chiede nome e indirizzo della chat.</p>
<p>Scegliendo <b>Ollama (locale)</b> il modello gira sul tuo computer, gratis e senza limiti:
serve <a href="https://ollama.com">Ollama</a> con almeno un modello scaricato. Nella finestra si
sceglie il modello e si preme <b>Chiedi a Ollama</b>, senza copiare niente. La richiesta è lunga:
un modello piccolo, o un computer senza scheda grafica adatta, può metterci molto e sbagliare.</p>
<ol>
  <li>seleziona un gioco e premi <b>Analizza via chat IA</b> (per un gioco nuovo:
      <b>Nuovo gioco con IA</b> → <b>Con la chat…</b>);</li>
  <li>premi <b>Apri claude.ai</b> e trascina nella chat il riquadro col nome del file: la
      richiesta si allega (se non va, <b>Apri la cartella</b> e allegala da lì);</li>
  <li><b>Copia la frase</b>, incollala accanto al file e invia;</li>
  <li>copia tutta la risposta di Claude, incollala nella finestra e premi
      <b>Importa la risposta</b>.</li>
</ol>
<p>I controlli sono gli stessi dell'analisi automatica: se la risposta non va bene compare il
motivo, da copiare nella chat perché la corregga. Anche l'elenco preso da un sito diverso da
Wikipedia si può leggere con la chat (<b>File → Aggiorna elenco</b> → <b>Chat</b>). La modifica del
wizard invece richiede Claude Code o un programmatore, perché bisogna cambiare il codice.</p>
<p><b>Cerca regole via chat IA</b> serve quando la pagina del gioco non dà le regole: la
richiesta, col formato dell'analisi, chiede all'IA per la chat di cercarle in rete (nella chat
deve essere attiva la ricerca; con Ollama non si può). Importando la risposta si salva
l'analisi e la pagina trovata diventa la <b>Fonte</b>: conviene aprirla e controllare che
parli davvero di quel gioco. Se l'IA non trova le regole, il database non cambia.</p>
""")


def mostra_database(parent=None):
    """Come usare il database dei solitari: analisi, accesso a Claude e costi."""
    from tools import database_giochi as dbg
    try:
        comando = dbg.trova_claude()
    except dbg.ErroreClaude:
        comando = "claude"
    dlg = QDialog(parent)
    dlg.setWindowTitle(tr("Database Solitari — {nome}", nome=tr(info_app.NOME)))
    dlg.resize(680, 640)
    lay = QVBoxLayout(dlg)
    testo = QTextBrowser()
    testo.setOpenExternalLinks(True)
    testo.setHtml(tr_html(DATABASE_HTML).replace("@CLAUDE@", html.escape(comando))
                  .replace("@ARTICOLO@", _ARTICOLO_PIANO))
    lay.addWidget(testo)
    bottoni = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    bottoni.rejected.connect(dlg.reject)
    lay.addWidget(bottoni)
    dlg.exec()


def mostra_autore_versione(parent=None, scrivi=None):
    """Finestra con autore, versione, modalità e cartelle in uso; `scrivi` apre «Scrivi all'autore…»."""
    if percorsi.in_sviluppo():
        giochi = (tr("Modificando un gioco cambia direttamente il suo file in "
                     "<code>giochi/</code>: niente segno ✎ né «Torna all'originale…»."))
    else:
        giochi = (tr("Modificando un gioco fornito nasce una tua copia, segnata ✎ nella lista; "
                     "clic destro → «Torna all'originale…» la toglie."))
    cartelle = "".join(
        tr("<br>{titolo}: <code>{con_tilde}</code>", titolo=titolo, con_tilde=html.escape(percorsi.con_tilde(c)))
        for titolo, c in ((tr("Programma"), percorsi.APPIMAGE or percorsi.PROGRAMMA), (tr("Dati"), percorsi.DATI),
                          (tr("Giochi tuoi o modificati"), percorsi.GIOCHI_UTENTE)))
    riquadro = QMessageBox(parent)
    riquadro.setWindowTitle(tr("Autore e versione — {nome}", nome=tr(info_app.NOME)))
    riquadro.setIconPixmap(QApplication.windowIcon().pixmap(64, 64))
    riquadro.setText(
        tr("<h3>{nome}</h3>"
           "<p>Versione <b>{versione}</b></p>"
           "<p>Autore: <b>{autore}</b> — {anno}</p>"
           "<p>Modalità: <b>{nome_modalita}</b>{cartelle}</p><p>{giochi}</p>"
           "<p>Analisi statistica dei solitari e wizard per codificarne di nuovi.</p>",
           nome=tr(info_app.NOME), versione=info_app.VERSIONE, autore=info_app.AUTORE, anno=info_app.ANNO, nome_modalita=percorsi.nome_modalita(), cartelle=cartelle, giochi=giochi)
        + "<p>" + tr("Software libero, con licenza GNU GPL versione 3, senza alcuna garanzia. Il testo è nel file LICENSE "
                     "che accompagna il programma; i componenti di altri, con le loro licenze, in THIRD_PARTY.md.") + "</p>")
    riquadro.addButton(QMessageBox.StandardButton.Ok)
    b_scrivi = riquadro.addButton(tr("Scrivi all'autore…"), QMessageBox.ButtonRole.ActionRole) if scrivi else None
    riquadro.exec()
    if scrivi and riquadro.clickedButton() is b_scrivi:
        scrivi()
