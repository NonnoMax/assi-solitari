"""
core/giochi_installati.py
=========================
Unico punto che sa quali giochi ci sono, dove stanno e come si caricano (senza Qt).

I giochi stanno in due cartelle (``core/percorsi.py``): quelli forniti con il programma,
che nelle versioni installate non si modificano, e quelli dell'utente. Un gioco
dell'utente con lo stesso nome di uno fornito ne prende il posto. In modalità sviluppo la
cartella è una sola, ``giochi/``.

Un gioco è un file solo: contiene anche ``disegna_tavolo(zona, width, height)``, che
traduce lo snapshot nei nodi del tavolo. Caricando il gioco la funzione si registra in
``core.layout_manager`` con la chiave ``type`` del suo snapshot, cioè il nome del file in
minuscolo.
"""
import hashlib
import importlib.util
import json
import os

from core import impostazioni, info_app, layout_manager, percorsi, scheda_gioco
from core.lingua import tr

#: file della cartella dei giochi che non sono giochi
_NON_GIOCHI = {"costanti"}

#: elenco dei giochi forniti che l'utente ha disinstallato
FILE_NASCOSTI = percorsi.file_dati("giochi_nascosti.json")


# =============================================================================
# Dove stanno
# =============================================================================

def in_cartella(cartella: str) -> dict[str, str]:
    """{nome: percorso} dei file di gioco di una cartella."""
    if not os.path.isdir(cartella):
        return {}
    return {f[:-3]: os.path.join(cartella, f) for f in os.listdir(cartella)
            if f.endswith(".py") and not f.startswith("_") and f[:-3] not in _NON_GIOCHI}


def forniti() -> dict[str, str]:
    """{nome: percorso} dei giochi forniti con il programma."""
    return in_cartella(percorsi.GIOCHI_FORNITI)


def dell_utente() -> dict[str, str]:
    """{nome: percorso} dei giochi creati o modificati dall'utente (vuoto in sviluppo:
    lì si lavora direttamente sui giochi forniti)."""
    return {} if percorsi.in_sviluppo() else in_cartella(percorsi.GIOCHI_UTENTE)


def elenco() -> dict[str, str]:
    """{nome: percorso} di tutti i giochi, in ordine di nome."""
    via = nascosti()
    visibili = {n: p for n, p in forniti().items() if n not in via}
    return dict(sorted({**visibili, **dell_utente()}.items()))


def percorso_fornito(nome: str) -> str:
    return os.path.join(percorsi.GIOCHI_FORNITI, f"{nome}.py")


def percorso_utente(nome: str) -> str:
    """Dove si salva il gioco `nome` (in modalità sviluppo è il file fornito)."""
    return os.path.join(percorsi.GIOCHI_UTENTE, f"{nome}.py")


def percorso(nome: str) -> str | None:
    """Il file da cui si carica il gioco, o None se non è installato."""
    if os.path.exists(percorso_utente(nome)):
        return percorso_utente(nome)
    fornito = percorso_fornito(nome)
    return fornito if os.path.exists(fornito) and nome not in nascosti() else None


#: nella pagina senza server: i giochi del sito, i cui file arrivano solo quando si aprono
DA_SCARICARE: set[str] = set()


def esiste(nome: str) -> bool:
    return nome in DA_SCARICARE or percorso(nome) is not None


def nome_file(modulo) -> str:
    """Nome del file del gioco senza estensione: lo identifica in tutto il programma."""
    return os.path.splitext(os.path.basename(getattr(modulo, "__file__", None) or ""))[0]


def sorgente(nome: str) -> str:
    """Il codice del gioco installato (FileNotFoundError se non c'è)."""
    dove = percorso(nome)
    if dove is None:
        raise FileNotFoundError(tr("{nome}: il gioco non è installato", nome=nome))
    with open(dove, encoding="utf-8") as f:
        return f.read()


def impronta(file: str) -> str:
    """SHA-256 del testo del file: non cambia fra gli a capo di Linux e di Windows."""
    with open(file, encoding="utf-8") as f:
        return hashlib.sha256(f.read().encode("utf-8")).hexdigest()


# =============================================================================
# Caricamento
# =============================================================================

def esegui(file: str, nome: str | None = None):
    """Esegue il file di un gioco e restituisce il modulo, senza registrare il suo tavolo
    (copie private: verifiche, partita a mano). Gli errori del file passano al chiamante."""
    spec = importlib.util.spec_from_file_location(
        nome or os.path.splitext(os.path.basename(file))[0], file)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def carica(file: str):
    """Come `esegui`, e registra il disegno del tavolo: è il caricamento dei giochi della
    lista, da cui dipende la scheda Partita."""
    modulo = esegui(file)
    registra_tavolo(modulo)
    return modulo


_moduli: dict[str, tuple] = {}


def modulo(nome: str):
    """Il gioco installato `nome`, riletto solo se il file è cambiato (strumenti)."""
    file = percorso(nome)
    if file is None:
        raise ImportError(tr("{nome}: il gioco non è installato", nome=nome))
    stato = os.stat(file)
    chiave = (file, stato.st_mtime_ns, stato.st_size)
    if nome not in _moduli or _moduli[nome][0] != chiave:
        _moduli[nome] = (chiave, carica(file))
    return _moduli[nome][1]


# =============================================================================
# Disegno del tavolo
# =============================================================================

def disegno(modulo):
    """La funzione ``disegna_tavolo`` del file del gioco, o None."""
    funzione = getattr(modulo, scheda_gioco.NOME_DISEGNO, None)
    return funzione if callable(funzione) else None


def registra_tavolo(modulo):
    """Registra il disegno con la chiave ``type`` dello snapshot (nome in minuscolo)."""
    funzione = disegno(modulo)
    if funzione is not None:
        layout_manager.register_layout(nome_file(modulo).lower(), funzione)


def codice_disegno(nome: str) -> str | None:
    """Il codice della funzione che disegna il tavolo del gioco installato, o None."""
    return scheda_gioco.disegno(sorgente(nome))


# =============================================================================
# Giochi forniti nascosti (disinstallati dove il programma è di sola lettura)
# =============================================================================

def nascosti() -> set[str]:
    """Nomi dei giochi forniti che l'utente ha disinstallato."""
    try:
        with open(FILE_NASCOSTI, encoding="utf-8") as f:
            dati = json.load(f)
        return set(dati) if isinstance(dati, list) else set()
    except (OSError, ValueError):
        return set()


def nascondi(nome: str, si: bool = True):
    """Toglie dall'elenco un gioco fornito, o ce lo rimette."""
    prima = nascosti()
    dopo = prima | {nome} if si else prima - {nome}
    if dopo != prima:
        with open(FILE_NASCOSTI, "w", encoding="utf-8") as f:
            json.dump(sorted(dopo), f, ensure_ascii=False, indent=2)


# =============================================================================
# Scrittura
# =============================================================================

def modificato(nome: str) -> bool:
    """Il gioco è una copia dell'utente di uno fornito."""
    return (not percorsi.in_sviluppo() and os.path.exists(percorso_utente(nome))
            and os.path.exists(percorso_fornito(nome)))


def avviso_copia(nome: str) -> str:
    """Che cosa dire prima di salvare una modifica che crea una copia dell'utente ('' se
    non ne nasce una: gioco dell'utente, copia già fatta, modalità sviluppo)."""
    if percorsi.in_sviluppo() or modificato(nome) or not os.path.exists(percorso_fornito(nome)):
        return ""
    return (tr("{nome} è fornito con il programma: creo una tua copia modificata, che ne prende "
               "il posto. L'originale resta: ci torni con «Torna all'originale…» (clic destro "
               "sul gioco nella lista).", nome=nome))


def scheda(nome: str) -> dict:
    """La scheda del gioco installato (quella di un gioco fornito se non è scritta)."""
    return scheda_gioco.leggi(sorgente(nome)) or scheda_gioco.fornita(nome)


def originale_aggiornato(nome: str) -> bool:
    """Una nuova versione del programma ha cambiato il gioco fornito da cui viene la copia
    dell'utente."""
    if not modificato(nome):
        return False
    with open(percorso_utente(nome), encoding="utf-8") as f:
        da = scheda_gioco.leggi(f.read()).get("deriva_da") or {}
    return (da.get("id") == _scheda_fornita(nome)["id"]
            and da.get("impronta") != impronta(percorso_fornito(nome)))


def _scheda_fornita(nome: str) -> dict:
    with open(percorso_fornito(nome), encoding="utf-8") as f:
        return scheda_gioco.leggi(f.read()) or scheda_gioco.fornita(nome)


def origine(nome: str) -> dict:
    """Il valore di ``deriva_da`` per una copia del gioco installato `nome`."""
    s = scheda(nome)
    return {"id": s["id"], "versione": s.get("versione", 1), "impronta": impronta(percorso(nome))}


def _nuova_scheda(nome: str, deriva_da: dict | None) -> dict:
    """La scheda da scrivere salvando `nome`: vedi `scrivi`."""
    in_sviluppo = percorsi.in_sviluppo()
    if os.path.exists(percorso_utente(nome)):            # si aggiorna lo stesso gioco
        with open(percorso_utente(nome), encoding="utf-8") as f:
            vecchia = scheda_gioco.leggi(f.read()) or scheda_gioco.fornita(nome)
        return {**vecchia, "versione": int(vecchia.get("versione") or 0) + 1}
    if deriva_da is None and os.path.exists(percorso_fornito(nome)):
        s = _scheda_fornita(nome)                         # copia di un gioco fornito
        deriva_da = {"id": s["id"], "versione": s.get("versione", 1),
                     "impronta": impronta(percorso_fornito(nome))}
    return {"id": scheda_gioco.id_fornito(nome) if in_sviluppo else scheda_gioco.id_nuovo(),
            "autore": info_app.AUTORE if in_sviluppo else str(impostazioni.valore("autore") or ""),
            "versione": 1, "deriva_da": deriva_da}


def scrivi(nome: str, codice: str, deriva_da: dict | None = None) -> str:
    """
    Salva il codice del gioco dove si può scrivere e restituisce il file: il gioco fornito in
    modalità sviluppo, altrimenti la copia dell'utente, che ne prende il posto. Aggiorna la
    scheda. È l'unico punto da cui si modifica un gioco: giocare, simulare e confrontare i
    motori non passa mai di qui. SyntaxError o ValueError se il codice non è valido, e in
    quel caso non scrive nulla.
    """
    codice = scheda_gioco.con_scheda(codice, _nuova_scheda(nome, deriva_da))
    compile(codice, f"{nome}.py", "exec")
    return scrivi_testo(nome, codice)


def scrivi_testo(nome: str, testo: str) -> str:
    """Scrive il file del gioco così com'è (ripristino di un backup)."""
    file = percorso_utente(nome)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    provvisorio = file + ".parte"             # mai un gioco scritto a metà
    with open(provvisorio, "w", encoding="utf-8") as f:
        f.write(testo)
    os.replace(provvisorio, file)
    nascondi(nome, False)
    return file


def elimina(nome: str):
    """Toglie il file scritto da `scrivi`: di un gioco fornito torna l'originale (in
    modalità sviluppo il file è uno solo)."""
    if os.path.exists(percorso_utente(nome)):
        os.remove(percorso_utente(nome))
