"""
core/percorsi.py
================
Unico punto che sa dove stanno i file: il programma (che si legge e basta) e i dati
dell'utente (tutto ciò che l'applicazione scrive).

Tre modalità, decise all'avvio:

* **sviluppo**: nella cartella del programma c'è ``.git``. I dati stanno nella cartella
  del progetto e i giochi si correggono direttamente in ``giochi/``;
* **portatile**: accanto al programma c'è il file ``portatile.txt``. I dati stanno in
  ``dati/``, accanto al programma;
* **installata**: in tutti gli altri casi. I dati stanno nella cartella dell'utente
  (``~/.local/share/AnalizzatoreSolitari``, su Windows ``%APPDATA%``).

La variabile d'ambiente ``SOLITARI_DATI=<cartella>`` ha la precedenza: vale come
«installata» con i dati in quella cartella (prove, sottoprocessi).

Le cartelle dei singoli tipi di file si cambiano in Opzioni → Percorsi… (valgono anche per
i comandi da terminale ``tools.*``) e sono salvate in ``percorsi.json``, fra i dati. Una
voce assente usa il valore predefinito. Sono lette a ogni uso: una modifica vale subito.
"""
import json
import os
import shutil
import sys

SVILUPPO, PORTATILE, INSTALLATA = "sviluppo", "portatile", "installata"

#: cartella del programma: non ci si scrive mai, tranne che in modalità sviluppo
PROGRAMMA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: file che, accanto al programma, attiva la modalità portatile
SEGNAPOSTO_PORTATILE = "portatile.txt"

_NOME_CARTELLA_DATI = "AnalizzatoreSolitari"


def _cartella_utente() -> str:
    """La cartella dei dati dell'utente secondo il sistema operativo."""
    if sys.platform.startswith("win") and os.environ.get("APPDATA"):
        return os.path.join(os.environ["APPDATA"], _NOME_CARTELLA_DATI)
    try:
        from PyQt6.QtCore import QStandardPaths
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    except ImportError:         # strumenti da terminale senza Qt
        base = os.environ.get("XDG_DATA_HOME", "")
    return os.path.join(base or os.path.expanduser("~/.local/share"), _NOME_CARTELLA_DATI)


def _file_appimage() -> str:
    """
    Il file AppImage da cui gira l'applicazione, o "". Le variabili passano anche ai
    programmi avviati da un'altra AppImage: valgono solo se il programma sta lì dentro.
    """
    file, montata = os.environ.get("APPIMAGE", ""), os.environ.get("APPDIR", "")
    if file and montata and PROGRAMMA.startswith(os.path.realpath(montata) + os.sep):
        return os.path.abspath(file)
    return ""


APPIMAGE = _file_appimage()


def _decidi() -> tuple[str, str]:
    """(modalità, cartella dei dati)."""
    scelta = os.environ.get("SOLITARI_DATI")
    if scelta:
        return INSTALLATA, os.path.abspath(os.path.expanduser(scelta))
    if os.path.exists(os.path.join(PROGRAMMA, SEGNAPOSTO_PORTATILE)):
        return PORTATILE, os.path.join(PROGRAMMA, "dati")
    accanto = os.path.join(os.path.dirname(APPIMAGE), "dati")
    if APPIMAGE and os.path.isdir(accanto):       # AppImage usata come portatile
        return PORTATILE, accanto
    if os.path.exists(os.path.join(PROGRAMMA, ".git")):
        return SVILUPPO, PROGRAMMA
    return INSTALLATA, _cartella_utente()


#: modalità di questa esecuzione e cartella dei dati dell'utente
MODALITA, DATI = _decidi()

#: giochi forniti con il programma, e giochi creati o modificati dall'utente (in modalità
#: sviluppo sono la stessa cartella)
GIOCHI_FORNITI = os.path.join(PROGRAMMA, "giochi")
GIOCHI_UTENTE = os.path.join(DATI, "giochi")


def con_tilde(percorso: str) -> str:
    """Il percorso intero, con «~» al posto della cartella personale."""
    casa = os.path.expanduser("~")
    return "~" + percorso[len(casa):] if percorso.startswith(casa + os.sep) else percorso


def nome_modalita() -> str:
    """La modalità di questa esecuzione, in parole."""
    from core.lingua import tr          # qui: core/lingua.py importa questo modulo
    if MODALITA == INSTALLATA and os.environ.get("SOLITARI_DATI"):
        return tr("prova della versione installata")
    return {SVILUPPO: tr("sviluppo"), PORTATILE: tr("versione portatile"),
            INSTALLATA: tr("versione installata")}[MODALITA]


def titolo_modalita() -> str:
    """
    Che cosa aggiungere al titolo della finestra principale. Vuoto nella versione
    installata vera: c'è una cartella dei dati sola, non serve distinguerla.
    """
    if MODALITA == INSTALLATA and not os.environ.get("SOLITARI_DATI"):
        return ""
    from core.lingua import tr
    return " — " + tr("{modalita} — dati in {cartella}", modalita=nome_modalita(), cartella=con_tilde(DATI))


def in_sviluppo() -> bool:
    """Si lavora dalla cartella di sviluppo: i giochi forniti si modificano sul posto."""
    return MODALITA == SVILUPPO


def file_dati(nome: str) -> str:
    """Percorso di un file personale (preferenze, tema…) nella cartella dei dati."""
    try:
        os.makedirs(DATI, exist_ok=True)
    except OSError:
        pass            # la lettura darà i valori predefiniti, la scrittura l'errore
    return os.path.join(DATI, nome)


FILE_PERCORSI = file_dati("percorsi.json")


def trova(relativo: str) -> str:
    """
    Percorso assoluto di un file indicato relativo ai dati o al programma (per esempio le
    analisi scritte nel database dei solitari): prima fra i dati, poi nel programma. Se non
    c'è da nessuna parte vale il posto nei dati.
    """
    if os.path.isabs(relativo):
        return relativo
    candidati = [os.path.join(DATI, relativo), os.path.join(PROGRAMMA, relativo)]
    prima, _, resto = relativo.replace(os.sep, "/").partition("/")
    if prima == "database_giochi" and resto:      # la cartella può essere stata cambiata
        candidati.insert(0, os.path.join(cartella("database_giochi"), resto))
    return os.path.normpath(next((c for c in candidati if os.path.exists(c)), candidati[-2]))


def copia_cartella(origine: str, destinazione: str, sostituisci: bool = False, escludi=()) -> int:
    """
    Copia i file di `origine` in `destinazione` e restituisce quanti ne ha copiati. Non
    copia i permessi: quelli di un programma installato sono di sola lettura. I file che
    ci sono già restano, salvo `sostituisci`; `escludi` sono nomi di file o cartelle.
    """
    copiati = 0
    for base, cartelle, file in os.walk(origine):
        cartelle[:] = [c for c in cartelle if c not in escludi]
        dove = os.path.normpath(os.path.join(destinazione, os.path.relpath(base, origine)))
        os.makedirs(dove, exist_ok=True)
        for nome in file:
            arrivo = os.path.join(dove, nome)
            if nome in escludi or (os.path.exists(arrivo) and not sostituisci):
                continue
            da = os.path.join(base, nome)
            shutil.copyfile(da, arrivo)
            os.utime(arrivo, (os.path.getatime(da), os.path.getmtime(da)))
            copiati += 1
    return copiati


def dentro(percorso: str, base: str) -> str | None:
    """`percorso` relativo a `base`, o None se ne sta fuori."""
    try:
        rel = os.path.relpath(percorso, base)
    except ValueError:          # Windows: dischi diversi
        return None
    return None if rel.startswith("..") else rel


def relativo(percorso: str) -> str:
    """L'inverso di `trova`: relativo ai dati o al programma se ci sta dentro, sempre con
    «/»; altrimenti assoluto."""
    assoluto = os.path.normpath(os.path.abspath(percorso))
    for base in (DATI, PROGRAMMA):
        rel = dentro(assoluto, base)
        if rel is not None:
            return rel.replace(os.sep, "/")
    rel = dentro(assoluto, cartella("database_giochi"))
    return assoluto if rel is None else "database_giochi/" + rel.replace(os.sep, "/")


def testi(struttura):
    """Segna una tabella da tradurre, come `core.lingua.testi` (che qui non si può importare:
    `core.lingua` ha bisogno di questo modulo)."""
    return struttura


#: chiave → (etichetta, cartella predefinita relativa a DATI, descrizione).
#: Una voce per ogni tipo di file: l'ordine è quello di Opzioni → Percorsi… e di
#: File → File salvati… (vedi core/file_salvati.py).
PERCORSI = testi({
    "statistiche": (
        "Statistiche esportate",
        "esportazioni/statistiche",
        "Tabelle delle statistiche salvate dalla scheda Statistiche (CSV o TXT).",
    ),
    "grafici": (
        "Grafici delle frequenze",
        "esportazioni/grafici",
        "Pagine, grafici (PNG, SVG, PDF) e dati (CSV) salvati dalla scheda Frequenze.",
    ),
    "mazzi": (
        "Mazzi salvati",
        "esportazioni/mazzi",
        "Mazzi dei replay salvati dalla scheda Partita, da rigiocare.",
    ),
    "confronti_bt": (
        "Confronti dei motori BT",
        "esportazioni/confronti_bt",
        "CSV di «Confronta motori BT» e di tools.confronta_bt, una riga per partita.",
    ),
    "piani_confronto": (
        "Piani di confronto",
        "esportazioni/piani_confronto",
        "Report e CSV scritti alla fine di ogni «Piano confronto motori BT».",
    ),
    "partite": (
        "Database delle partite",
        "database_partite",
        "Partite giocate a mano e analisi automatiche di ogni gioco (Strumenti → Database Partite).",
    ),
    "log_operazioni": (
        "Log delle operazioni",
        "log_operazioni",
        "Le operazioni ordinate in tutte le finestre (menu, pulsanti, tasti) e i comandi visti, "
        "per il collaudo (Strumenti → Log operazioni…).",
    ),
    "analisi_esportate": (
        "Analisi esportate",
        "esportazioni/analisi",
        "Analisi dei giochi (JSON) esportate dal wizard e dagli Esempi.",
    ),
    "riferimento_wizard": (
        "Riferimento del wizard",
        "esportazioni/riferimento_wizard",
        "Codice generato dal wizard prima di una correzione, per controllare in sfondo che "
        "le altre analisi non cambino (tools.regressione_wizard).",
    ),
    "richieste_ia": (
        "Richieste per l'IA",
        "esportazioni/richieste_ia",
        "Richieste, prompt e analisi del wizard salvati dal database dei solitari.",
    ),
    "note": (
        "Note dei giochi",
        "note",
        "Gli appunti scritti con «Scrivi nota…» nel menu di un gioco (note.json).",
    ),
    "note_esportate": (
        "Note esportate",
        "esportazioni/note",
        "File di testo con tutte le note, scritti da Strumenti → «Esporta note…».",
    ),
    "report": (
        "Report degli strumenti",
        "giochi_new",
        "Report di tools.migra_giochi.",
    ),
    "bozze_tableau": (
        "Bozze dei tavoli",
        "giochi_new/tableau",
        "Bozze di tableau_spec e builder scritte da tools.builder_tableau.",
    ),
    "backup_giochi": (
        "Backup dei giochi",
        "backup_giochi",
        "Installazioni, disinstallazioni e cambi di motore dei giochi, "
        "da cui si annullano e si ripristinano.",
    ),
    "backup_correzioni": (
        "Backup delle correzioni",
        "backup_correzioni",
        "Copie dei giochi prima di «Correggi struttura…», da cui si annullano le correzioni.",
    ),
    "backup_docstring": (
        "Backup delle docstring",
        "giochi_bak",
        "Copie dei giochi prima di tools.genera_docstrings.",
    ),
    "backup_database": (
        "Backup del database dei solitari",
        "backup_database_giochi",
        "Copie del database dei solitari (Strumenti → Database Solitari), da cui si "
        "recuperano i giochi eliminati.",
    ),
    "backup_importazione": (
        "Dati sostituiti importando",
        "backup_importazione",
        "I file che c'erano già quando si importano i dati da un'altra cartella (File → "
        "«Importa dati da un'altra cartella…») e si sceglie di sostituirli.",
    ),
    "schermate": (
        "Schermate dei giochi",
        "schermate",
        "La distribuzione iniziale di ogni gioco, un file JSON per gioco («Screenshot» nel menu "
        "di un gioco).",
    ),
    "database_giochi": (
        "Database Solitari",
        "database_giochi",
        "Database dei solitari di Wikipedia e le loro analisi (Strumenti → Database Solitari).",
    ),
})


def etichetta(chiave: str) -> str:
    """Il nome del tipo di file, nella lingua scelta."""
    from core.lingua import tr
    return tr(PERCORSI[chiave][0])


def descrizione(chiave: str) -> str:
    """Che cosa contiene la cartella, nella lingua scelta."""
    from core.lingua import tr
    return tr(PERCORSI[chiave][2])


def predefinito(chiave: str) -> str:
    """Cartella predefinita (assoluta) per la chiave."""
    return os.path.normpath(os.path.join(DATI, PERCORSI[chiave][1]))


def _leggi() -> dict:
    try:
        with open(FILE_PERCORSI, encoding="utf-8") as f:
            dati = json.load(f)
        return dati if isinstance(dati, dict) else {}
    except (OSError, ValueError):
        return {}


def guida() -> str | None:
    """La cartella con la documentazione in HTML, o None se non è stata generata."""
    # «make html» scrive in docs/build/html; si accetta anche la vecchia docs/build
    for c in (os.path.join(PROGRAMMA, "docs", "build", "html"), os.path.join(PROGRAMMA, "docs", "build")):
        if os.path.exists(os.path.join(c, "index.html")):
            return c
    return None


def pagina_guida(nome: str = "index.html") -> str:
    """Il percorso di una pagina dentro guida(), nella lingua in uso se la guida c'è in quella lingua."""
    from core import lingua
    radice, codice = guida(), lingua.corrente()
    if radice and codice != lingua.ORIGINALE and os.path.exists(os.path.join(radice, codice, nome.split("#")[0])):
        return f"{codice}/{nome}"
    return nome


def cartella(chiave: str) -> str:
    """Cartella assoluta scelta per la chiave (quella predefinita se non è stata cambiata)."""
    scelta = _leggi().get(chiave)
    if not scelta:
        return predefinito(chiave)
    return os.path.normpath(scelta if os.path.isabs(scelta) else os.path.join(DATI, scelta))


def proposta(chiave: str, nome: str) -> str:
    """Percorso da proporre per salvare il file `nome`: crea la cartella se manca."""
    base = cartella(chiave)
    try:
        os.makedirs(base, exist_ok=True)
    except OSError:
        pass          # la finestra di salvataggio lascia scegliere un'altra cartella
    return os.path.join(base, nome)


def tutte() -> dict:
    """{chiave: cartella assoluta} per tutte le voci."""
    return {k: cartella(k) for k in PERCORSI}


def salva(scelte: dict):
    """
    Salva le cartelle scelte ({chiave: percorso}). Una cartella uguale alla
    predefinita non viene scritta; dentro i dati è salvata relativa a quelli.
    """
    dati = {}
    for chiave, percorso in scelte.items():
        if chiave not in PERCORSI or not percorso:
            continue
        assoluto = os.path.normpath(os.path.abspath(percorso))
        if assoluto == predefinito(chiave):
            continue
        dati[chiave] = dentro(assoluto, DATI) or assoluto
    if dati:
        with open(FILE_PERCORSI, "w", encoding="utf-8") as f:
            json.dump(dati, f, indent=2, ensure_ascii=False)
            f.write("\n")
    elif os.path.exists(FILE_PERCORSI):
        os.remove(FILE_PERCORSI)


def mostra(percorso: str) -> str:
    """Percorso da mostrare all'utente: in modalità sviluppo relativo al progetto, se ci
    sta dentro; altrimenti intero, perché la cartella dei dati va saputa trovare."""
    if in_sviluppo():
        return dentro(percorso, PROGRAMMA) or percorso
    return percorso
