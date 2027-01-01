"""
tools/importa_dati.py
=====================
Copia fra i dati di questa versione del programma quelli di un'altra cartella: una copia
precedente dell'applicazione (anche di quando i dati stavano nella cartella del programma)
o una cartella dei dati. **Gli originali non si toccano mai.**

:func:`esamina` dice che cosa c'è da importare, diviso per :class:`Voce`; :func:`importa`
copia le voci scelte. Un file che qui c'è già ed è diverso è un *conflitto*: si sostituisce
solo se chi chiama lo chiede, e quello di prima va in ``backup_importazione/<data>/``.

* I database si copiano con il backup di SQLite, che è corretto anche se sono aperti.
* Impostazioni, note e log si uniscono a quelli che ci sono già.
* Dei giochi si importano quelli diversi dai giochi forniti: diventano giochi dell'utente.
  Se la cartella è di quando il disegno dei tavoli stava in ``core/layout_manager.py``, il
  disegno si prende da lì.
* La chiave di Gemini si importa solo su richiesta (`con_chiave`).

Uso (la finestra è File → «Importa dati da un'altra cartella…», ui/finestra_importa.py):
    .venv/bin/python -m tools.importa_dati <cartella>             # che cosa c'è
    .venv/bin/python -m tools.importa_dati <cartella> --importa [--sostituisci] [--chiave-gemini]
"""
import argparse
import contextlib
import datetime
import filecmp
import fnmatch
import json
import os
import shutil
import sqlite3
import sys
import urllib.parse
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import (  # noqa: E402
    db_partite, giochi_installati, log_operazioni, note_giochi, percorsi, scheda_gioco,
)
from core.lingua import tr

NUOVO, UGUALE, DIVERSO = "nuovo", "uguale", "diverso"

#: impostazioni che non si importano: la prima è un segreto, la seconda è di questa copia
CHIAVE_GEMINI = "chiave_gemini"
_SOLO_QUI = {"importazione_proposta"}

#: tipi di file (core/percorsi.py) che sono backup; quelli con una voce propria
_BACKUP = ("backup_giochi", "backup_correzioni", "backup_docstring", "backup_database")
_A_PARTE = ("partite", "note", "log_operazioni", "database_giochi", "backup_importazione")


class CartellaNonValida(ValueError):
    """Nella cartella indicata non ci sono dati dell'applicazione."""


@dataclass
class Elemento:
    """Un file da importare. `tipo`: file, json, righe, visti, database,
    percorsi, gioco, nascosto."""
    tipo: str
    da: str
    a: str
    stato: str = NUOVO
    nome: str = ""              # del gioco
    testo: str = ""             # del gioco, con il disegno del tavolo


@dataclass
class Voce:
    """Una riga della finestra: un gruppo di dati da importare tutto insieme o no."""
    chiave: str
    titolo: str
    spiegazione: str
    elementi: list[Elemento] = field(default_factory=list)
    dettaglio: str = ""

    @property
    def da_copiare(self) -> list[Elemento]:
        return [e for e in self.elementi if e.stato != UGUALE]

    @property
    def conflitti(self) -> int:
        return sum(e.stato == DIVERSO for e in self.elementi)

    @property
    def byte(self) -> int:
        return sum(os.path.getsize(e.da) for e in self.da_copiare if os.path.isfile(e.da))


# =============================================================================
# Lettura della cartella di origine
# =============================================================================

@dataclass
class Origine:
    """Dove stanno le cose nella cartella da cui si importa."""
    programma: str | None       # cartella con core/ e giochi/, se c'è
    dati: str

    def cartella(self, chiave: str) -> str:
        """La cartella di un tipo di file, come l'ha scelta chi usava quella copia."""
        scelta = _json(os.path.join(self.dati, "percorsi.json")).get(chiave)
        return os.path.normpath(os.path.join(self.dati, scelta or percorsi.PERCORSI[chiave][1]))

    def esterne(self) -> dict[str, str]:
        """Le cartelle scelte in Opzioni → Percorsi… che stanno fuori da quella dei dati."""
        return {k: self.cartella(k) for k in percorsi.PERCORSI
                if percorsi.dentro(self.cartella(k), self.dati) is None}


def _json(percorso: str) -> dict:
    try:
        with open(percorso, encoding="utf-8") as f:
            dati = json.load(f)
        return dati if isinstance(dati, dict) else {}
    except (OSError, ValueError):
        return {}


def riconosci(cartella: str) -> Origine:
    """Capisce se `cartella` è il programma, una versione portatile o una cartella dei dati."""
    cartella = os.path.abspath(os.path.expanduser(cartella))
    if not os.path.isdir(cartella):
        raise CartellaNonValida(tr("La cartella non c'è: {cartella}", cartella=cartella))
    programma = cartella if all(os.path.isdir(os.path.join(cartella, d))
                                for d in ("core", "giochi")) else None
    dati = cartella
    if programma and os.path.exists(os.path.join(cartella, percorsi.SEGNAPOSTO_PORTATILE)):
        dati = os.path.join(cartella, "dati")
    if programma is None and not any(os.path.exists(os.path.join(cartella, n)) for n in (
            "impostazioni.json", "preferenze.json", "database_partite", "note", "giochi",
            "backup_giochi", "esportazioni", "tema.json")):
        raise CartellaNonValida(tr("In {cartella} non trovo dati dell'Analizzatore Solitari.", cartella=cartella))
    for qui in (percorsi.DATI, percorsi.PROGRAMMA if percorsi.in_sviluppo() else percorsi.DATI):
        if os.path.realpath(dati) == os.path.realpath(qui):
            raise CartellaNonValida(tr("È già la cartella dei dati di questa copia del programma."))
    return Origine(programma, dati)


# =============================================================================
# Confronto con quello che c'è già
# =============================================================================

def _elemento_file(da: str, a: str) -> Elemento:
    if not os.path.exists(a):
        return Elemento("file", da, a)
    return Elemento("file", da, a, UGUALE if filecmp.cmp(da, a, shallow=False) else DIVERSO)


def _elemento_json(da: str, a: str) -> Elemento:
    """Conflitto solo se una stessa voce ha due valori diversi: il resto si unisce."""
    nuovi = {k: v for k, v in _json(da).items() if k not in _SOLO_QUI | {CHIAVE_GEMINI}}
    qui = _json(a)
    if any(k in qui and qui[k] != v for k, v in nuovi.items()):
        return Elemento("json", da, a, DIVERSO)
    return Elemento("json", da, a, UGUALE if all(k in qui for k in nuovi) else NUOVO)


@contextlib.contextmanager
def _in_lettura(percorso: str):
    db = sqlite3.connect(f"file:{urllib.parse.quote(percorso)}?mode=ro", uri=True, timeout=30)
    try:
        yield db
    finally:
        db.close()


def _contenuto(percorso: str) -> tuple[list[str], int]:
    """(istruzioni che ricreano il database, righe che contiene)."""
    with _in_lettura(percorso) as db:
        testo = list(db.iterdump())
    return testo, sum(r.startswith("INSERT INTO") and "sqlite_sequence" not in r for r in testo)


def _elemento_database(da: str, a: str, fornito: str = "") -> Elemento:
    """Un database vuoto, o ancora com'è fornito con il programma, si può sostituire."""
    if not os.path.exists(a) or (fornito and os.path.exists(fornito)
                                 and filecmp.cmp(a, fornito, shallow=False)):
        return Elemento("database", da, a)
    qui, righe = _contenuto(a)
    if qui == _contenuto(da)[0]:
        return Elemento("database", da, a, UGUALE)
    return Elemento("database", da, a, DIVERSO if righe else NUOVO)


def _albero(da: str, a: str, escludi=()) -> list[Elemento]:
    """Tutti i file di una cartella, sottocartelle comprese."""
    elementi = []
    for base, cartelle, file in os.walk(da):
        cartelle.sort()
        dove = os.path.normpath(os.path.join(a, os.path.relpath(base, da)))
        elementi += [_elemento_file(os.path.join(base, f), os.path.join(dove, f))
                     for f in sorted(file) if f not in escludi]
    return elementi


# =============================================================================
# Che cosa c'è da importare
# =============================================================================

def _voce_impostazioni(o: Origine) -> Voce:
    v = Voce("impostazioni", tr("Preferenze"),
             tr("Opzioni, tema e colori, filtri della lista, mazzo di carte scelto"))
    for nome in ("impostazioni.json", "preferenze.json", "tema.json", "mazzo_carte.json"):
        da = os.path.join(o.dati, nome)
        if os.path.exists(da):
            v.elementi.append(_elemento_json(da, percorsi.file_dati(nome)))
    return v


def _voce_percorsi(o: Origine) -> Voce:
    esterne = o.esterne()
    v = Voce("percorsi", tr("Cartelle scelte in Opzioni → Percorsi…"),
             tr("Le cartelle fuori da quella dei dati: si continuano a usare dove sono, senza "
                "copiarle. Senza questa voce i loro file vengono copiati"))
    if esterne:
        qui = percorsi.tutte()
        diversi = any(qui[k] not in (c, percorsi.predefinito(k)) for k, c in esterne.items())
        stato = (UGUALE if all(qui[k] == c for k, c in esterne.items())
                 else DIVERSO if diversi else NUOVO)
        v.elementi.append(Elemento("percorsi", os.path.join(o.dati, "percorsi.json"),
                                   percorsi.FILE_PERCORSI, stato))
        v.dettaglio = tr("{n_esterne} cartelle", n_esterne=len(esterne))
    return v


def _disegni(programma: str | None) -> dict[str, str]:
    """{build_<nome>: codice} dei tavoli di una copia vecchia del programma."""
    if programma is None:
        return {}
    try:
        with open(os.path.join(programma, "core", "layout_manager.py"), encoding="utf-8") as f:
            funzioni = scheda_gioco.estrai_funzioni(f.read())
    except (OSError, SyntaxError):
        return {}
    return {n: c for n, c in funzioni.items() if n.startswith("build_")}


def _voce_giochi(o: Origine) -> Voce:
    v = Voce("giochi", tr("Giochi creati o modificati"),
             tr("I giochi diversi da quelli forniti con il programma: diventano tuoi giochi"))
    trovati = {}
    for base in dict.fromkeys((os.path.join(o.programma or o.dati, "giochi"),
                               os.path.join(o.dati, "giochi"))):
        trovati.update(giochi_installati.in_cartella(base))
    disegni = _disegni(o.programma)
    forniti = giochi_installati.forniti()
    nuovi = modificati = 0
    for nome, percorso in sorted(trovati.items()):
        try:
            with open(percorso, encoding="utf-8") as f:
                testo = f.read()
            if "GIOCO_INFO" not in testo or "gioca_n_partite_gui" not in testo:
                continue
            if not scheda_gioco.disegno(testo) and f"build_{nome.lower()}" in disegni:
                testo = scheda_gioco.con_disegno(testo, disegni[f"build_{nome.lower()}"])
            parti = scheda_gioco.parti(testo)
            attuale = giochi_installati.percorso_utente(nome)
            if nome in forniti and _stesse_parti(parti, forniti[nome]):
                continue
            stato = (NUOVO if not os.path.exists(attuale)
                     else UGUALE if _stesse_parti(parti, attuale) else DIVERSO)
        except (OSError, SyntaxError, ValueError):
            continue            # un file rotto non era nella lista nemmeno di là
        v.elementi.append(Elemento("gioco", percorso, attuale, stato, nome, testo))
        nuovi += nome not in forniti
        modificati += nome in forniti
    v.dettaglio = tr("{nuovi} nuovi, {modificati} modificati", nuovi=nuovi, modificati=modificati)
    nascosti = _elenco_nascosti(o)
    if nascosti:
        qui = giochi_installati.nascosti()
        v.elementi.append(Elemento("nascosto", os.path.join(o.dati, "giochi_nascosti.json"),
                                   giochi_installati.FILE_NASCOSTI,
                                   UGUALE if nascosti <= qui else NUOVO))
        v.dettaglio += tr(", {n_nascosti} disinstallati", n_nascosti=len(nascosti))
    return v


def _elenco_nascosti(o: Origine) -> set[str]:
    try:
        with open(os.path.join(o.dati, "giochi_nascosti.json"), encoding="utf-8") as f:
            return {n for n in json.load(f) if isinstance(n, str)}
    except (OSError, ValueError, TypeError):
        return set()


def _stesse_parti(parti: tuple, file: str) -> bool:
    with open(file, encoding="utf-8") as f:
        regole, disegno = scheda_gioco.parti(f.read())
    return regole == parti[0] and disegno == parti[1]


def _voce_mazzi(o: Origine) -> Voce:
    from ui import mazzi_carte
    v = Voce("mazzi_carte", tr("Mazzi di carte aggiunti"), tr("Le immagini delle carte non fornite "
                "con il programma"))
    basi = [os.path.join(o.dati, "carte")]
    if o.programma:
        basi.append(os.path.join(o.programma, "ui", "carte"))
    for base in basi:
        for nome in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            if (os.path.exists(os.path.join(base, nome, "mazzo.json"))
                    and not os.path.isdir(os.path.join(mazzi_carte.CARTELLA_MAZZI, nome))):
                v.elementi += _albero(os.path.join(base, nome),
                                      os.path.join(mazzi_carte.CARTELLA_MAZZI_UTENTE, nome))
    return v


def _voce_analisi(o: Origine) -> Voce:
    from ui import analisi_gioco as ag
    v = Voce("analisi", tr("Analisi aggiunte agli Esempi"), tr("I file JSON non forniti con il programma"))
    for base in dict.fromkeys((os.path.join(o.programma or o.dati, "analisi"),
                               os.path.join(o.dati, "analisi"))):
        for nome in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            da, fornito = os.path.join(base, nome), os.path.join(ag.CARTELLA_FORNITI, nome)
            if nome.endswith(".json") and not (
                    os.path.exists(fornito) and filecmp.cmp(da, fornito, shallow=False)):
                v.elementi.append(_elemento_file(da, os.path.join(ag.CARTELLA_ANALISI, nome)))
    return v


def _voci_cartelle(o: Origine, saltate: set[str]) -> list[Voce]:
    """Partite, note, database dei solitari, log, backup ed esportazioni."""
    voci = []

    def cartelle(chiave: str) -> tuple[str, str]:
        return o.cartella(chiave), percorsi.cartella(chiave)

    v = Voce("partite", tr("Partite e analisi"), tr("Le partite giocate a mano e le analisi automatiche"))
    da, a = (os.path.join(c, db_partite.NOME_FILE) for c in cartelle("partite"))
    if "partite" not in saltate and os.path.exists(da):
        v.elementi.append(_elemento_database(da, a))
        v.dettaglio = tr("{contenuto} partite e analisi", contenuto=_contenuto(da)[1])
    voci.append(v)

    v = Voce("note", tr("Note dei giochi"), tr("Gli appunti scritti con «Scrivi nota…»"))
    da, a = (os.path.join(c, note_giochi.NOME_FILE) for c in cartelle("note"))
    if "note" not in saltate and _json(da):
        v.elementi.append(_elemento_json(da, a))
        v.dettaglio = tr("{n_json} note", n_json=len(_json(da)))
    voci.append(v)

    v = Voce("database_giochi", tr("Database Solitari"), tr("L'elenco dei solitari di Wikipedia con "
                "le analisi fatte"))
    da, a = cartelle("database_giochi")
    if "database_giochi" not in saltate and os.path.exists(os.path.join(da, "solitari.db")):
        v.elementi = _albero(da, a, escludi=("solitari.db",))
        # il database per ultimo: finché manca, la copia risulta non finita
        v.elementi.append(_elemento_database(
            os.path.join(da, "solitari.db"), os.path.join(a, "solitari.db"),
            os.path.join(percorsi.PROGRAMMA, "database_giochi", "solitari.db")))
    voci.append(v)

    v = Voce("log", tr("Log delle operazioni"), tr("Le operazioni registrate per il collaudo"))
    da, a = cartelle("log_operazioni")
    if "log_operazioni" not in saltate:
        for nome, tipo in ((log_operazioni.FILE_LOG, "righe"), (log_operazioni.FILE_VISTI, "visti")):
            qui, la = os.path.join(a, nome), os.path.join(da, nome)
            if os.path.exists(la):
                mancano = (set(_righe(la)) - set(_righe(qui)) if tipo == "righe" else
                           log_operazioni.leggi_visti(la).keys() - log_operazioni.leggi_visti(qui).keys())
                v.elementi.append(Elemento(tipo, la, qui, NUOVO if mancano else UGUALE))
    voci.append(v)

    v = Voce("backup", tr("Backup"), tr("Installazioni, correzioni e versioni del database, da cui si "
                "torna indietro"))
    for chiave in _BACKUP:
        if chiave not in saltate:
            v.elementi += _albero(*cartelle(chiave))
    voci.append(v)

    v = Voce("esportazioni", tr("File esportati"), tr("Statistiche, grafici, mazzi, confronti, report…"))
    visti = set()
    for chiave in percorsi.PERCORSI:
        if chiave not in (*_BACKUP, *_A_PARTE) and chiave not in saltate:
            for e in _albero(*cartelle(chiave)):
                if e.da not in visti:           # bozze_tableau sta dentro report
                    visti.add(e.da)
                    v.elementi.append(e)
    for nome in sorted(os.listdir(o.dati)):     # dove li metteva una versione più vecchia
        if any(fnmatch.fnmatch(nome, m) for m in ("S_*.csv", "D_*.csv")):
            v.elementi.append(_elemento_file(os.path.join(o.dati, nome),
                                             os.path.join(percorsi.cartella("statistiche"), nome)))
    voci.append(v)
    return voci


def esamina(cartella: str, tieni_percorsi: bool = True) -> list[Voce]:
    """
    Le voci da importare da `cartella` (solo quelle che contengono qualcosa). Con
    `tieni_percorsi` le cartelle esterne restano dove sono e i loro file non si copiano.
    CartellaNonValida se non ci sono dati dell'applicazione.
    """
    o = riconosci(cartella)
    saltate = set(o.esterne()) if tieni_percorsi else set()
    voci = [_voce_impostazioni(o), _voce_percorsi(o), _voce_giochi(o),
            *_voci_cartelle(o, saltate), _voce_analisi(o), _voce_mazzi(o)]
    return [v for v in voci if v.elementi]


def ha_chiave_gemini(cartella: str) -> bool:
    return bool(_json(os.path.join(riconosci(cartella).dati, "impostazioni.json")).get(CHIAVE_GEMINI))


# =============================================================================
# Copia
# =============================================================================

def _righe(percorso: str) -> list[str]:
    try:
        with open(percorso, encoding="utf-8") as f:
            return f.read().splitlines()
    except OSError:
        return []


def _scrivi_json(percorso: str, dati):
    provvisorio = percorso + ".parte"
    with open(provvisorio, "w", encoding="utf-8") as f:
        json.dump(dati, f, indent=2, ensure_ascii=False)
    os.replace(provvisorio, percorso)


def _copia_database(da: str, a: str):
    """Backup di SQLite in un file provvisorio, che poi prende il posto di quello che c'era."""
    provvisorio = a + ".parte"
    if os.path.exists(provvisorio):
        os.remove(provvisorio)
    with _in_lettura(da) as sorgente:
        copia = sqlite3.connect(provvisorio)
        try:
            sorgente.backup(copia)
        finally:
            copia.close()
    os.replace(provvisorio, a)


class _Conserva:
    """Mette in backup_importazione/<data>/ i file che stanno per essere sostituiti."""

    def __init__(self):
        self.cartella = os.path.join(percorsi.cartella("backup_importazione"),
                                     f"{datetime.datetime.now():%Y-%m-%d_%H%M%S}")
        self.usata = False

    def __call__(self, percorso: str):
        rel = percorsi.relativo(percorso)
        arrivo = os.path.join(self.cartella, os.path.basename(rel) if os.path.isabs(rel) else rel)
        os.makedirs(os.path.dirname(arrivo), exist_ok=True)
        shutil.copyfile(percorso, arrivo)
        self.usata = True


def _importa_elemento(e: Elemento, o: Origine, con_chiave: bool):
    os.makedirs(os.path.dirname(e.a), exist_ok=True)
    if e.tipo == "json":
        nuovi = {k: v for k, v in _json(e.da).items() if k not in _SOLO_QUI | {CHIAVE_GEMINI}}
        _scrivi_json(e.a, {**_json(e.a), **nuovi})
    elif e.tipo == "righe":
        vecchie = _righe(e.da)
        viste = set(vecchie)
        with open(e.a + ".parte", "w", encoding="utf-8") as f:
            f.writelines(r + "\n" for r in vecchie + [r for r in _righe(e.a) if r not in viste])
        os.replace(e.a + ".parte", e.a)
    elif e.tipo == "visti":
        log_operazioni.aggiungi_visti({k: v for k, v in log_operazioni.leggi_visti(e.da).items()
                                       if k not in log_operazioni.leggi_visti()})
    elif e.tipo == "database":
        _copia_database(e.da, e.a)
    elif e.tipo == "percorsi":
        percorsi.salva({**percorsi.tutte(), **o.esterne()})
    elif e.tipo == "nascosto":
        for nome in _elenco_nascosti(o):
            if not os.path.exists(giochi_installati.percorso_utente(nome)):
                giochi_installati.nascondi(nome)
    elif e.tipo == "gioco":
        scheda = scheda_gioco.leggi(e.testo)
        if scheda and scheda.get("id") != scheda_gioco.id_fornito(e.nome):
            compile(e.testo, f"{e.nome}.py", "exec")
            giochi_installati.scrivi_testo(e.nome, e.testo)     # è già un gioco dell'utente
        else:
            giochi_installati.scrivi(e.nome, e.testo)
    else:
        shutil.copyfile(e.da, e.a)
        os.utime(e.a, (os.path.getatime(e.da), os.path.getmtime(e.da)))


def importa(cartella: str, voci: list[Voce], sostituisci: bool = False, con_chiave: bool = False,
            avanza=None) -> dict:
    """
    Copia le voci scelte (di :func:`esamina`). I conflitti si saltano, o si sostituiscono
    con `sostituisci`. ``avanza(fatti, totale, testo)`` è chiamata a ogni file; se
    restituisce False ci si ferma. Restituisce {"copiati": {titolo: quanti}, "saltati": n,
    "errori": [testo], "conservati": cartella o None, "fermato": bool}.
    """
    o = riconosci(cartella)
    conserva = _Conserva()
    esito = {"copiati": {}, "saltati": 0, "errori": [], "conservati": None, "fermato": False}
    lavoro = [(v, e) for v in voci for e in v.da_copiare]
    for i, (v, e) in enumerate(lavoro):
        if avanza is not None and avanza(i, len(lavoro), f"{v.titolo}: {os.path.basename(e.da)}") is False:
            esito["fermato"] = True
            break
        if e.stato == DIVERSO and not sostituisci:
            esito["saltati"] += 1
            continue
        try:
            if e.stato == DIVERSO:
                conserva(e.a)
            _importa_elemento(e, o, con_chiave)
            esito["copiati"][v.titolo] = esito["copiati"].get(v.titolo, 0) + 1
        except (OSError, ValueError, SyntaxError, sqlite3.Error) as errore:
            esito["errori"].append(f"{e.da}: {errore}")
    if con_chiave:
        chiave = _json(os.path.join(o.dati, "impostazioni.json")).get(CHIAVE_GEMINI)
        if chiave:
            from core import impostazioni
            impostazioni.imposta(CHIAVE_GEMINI, chiave)
    esito["conservati"] = conserva.cartella if conserva.usata else None
    return esito


def dimensione(byte: int) -> str:
    """Byte come li si legge: «12 KB», «3,4 MB»."""
    if byte < 1024 * 1024:
        return tr("{n} KB", n=max(1, round(byte / 1024))) if byte else tr("0 KB")
    return f"{byte / 1024 / 1024:.1f} MB".replace(".", ",")


def riepilogo(esito: dict) -> str:
    """Il risultato di :func:`importa` in parole."""
    righe = [f"{titolo}: {n}" for titolo, n in esito["copiati"].items()] or [tr("Nulla da copiare.")]
    if esito["saltati"]:
        righe.append(tr("Lasciati com'erano qui (diversi): {saltati}", saltati=esito['saltati']))
    if esito["conservati"]:
        righe.append(tr("I file sostituiti sono in {mostra}", mostra=percorsi.mostra(esito['conservati'])))
    if esito["fermato"]:
        righe.append(tr("Fermato prima della fine: ripetendo l'importazione si riprende da dov'era."))
    if esito["errori"]:
        righe += [tr("NON copiati: {n_errori}", n_errori=len(esito['errori']))] + esito["errori"][:20]
    return "\n".join(righe)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Importa i dati da un'altra cartella dell'applicazione.")
    ap.add_argument("cartella")
    ap.add_argument("--importa", action="store_true", help="copia davvero (senza: elenca)")
    ap.add_argument("--sostituisci", action="store_true",
                    help="sostituisce i file diversi, dopo averne fatto una copia")
    ap.add_argument("--chiave-gemini", action="store_true", help="importa anche la chiave di Gemini")
    args = ap.parse_args(argv)
    try:
        voci = esamina(args.cartella)
    except CartellaNonValida as e:
        print(e)
        return 1
    for v in voci:
        print(f"{v.titolo}: {len(v.da_copiare)} da copiare ({dimensione(v.byte)}), "
              f"{v.conflitti} già presenti e diversi" + (f" — {v.dettaglio}" if v.dettaglio else ""))
    if args.importa:
        esito = importa(args.cartella, voci, args.sostituisci, args.chiave_gemini)
        print("\n" + riepilogo(esito))
        return 1 if esito["errori"] else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
