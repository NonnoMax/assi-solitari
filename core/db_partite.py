"""
core/db_partite.py
==================
Database delle partite (``partite.db``, cartella «partite» di core/percorsi.py).

Per ogni gioco conserva due tipi di record:

* **partite a mano**: una riga per partita, dalla prima mossa fatta a mano, con
  l'indicazione se è stata vinta;
* **partite salvate**: con «Salva partita» della partita a mano, il mazzo di
  partenza (l'ordine di tutte le carte) e i parametri, per rigiocarla quando si vuole;
* **analisi automatiche**: una riga per analisi, con la data e le statistiche
  di ogni livello di look-ahead, come nella scheda Statistiche. Le analisi
  fatte da «Piano analisi partite» portano l'etichetta del piano (colonna
  ``piano``), per confrontare più giochi analizzati insieme.

Il gioco è identificato dal nome del suo file (``S_Klondike_wiz``). I record si
cancellano a uno a uno, per gioco o tutti insieme. Qui non c'è nulla di Qt.
"""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from urllib.parse import quote

from core import percorsi
from core.lingua import data_ora, tr, trn

NOME_FILE = "partite.db"

#: tipi di record
MANO, ANALISI, SALVATA = "mano", "analisi", "salvata"

_TABELLE = {MANO: "partite_mano", ANALISI: "analisi", SALVATA: "partite_salvate"}

#: filtro per piano: ``None`` = tutte le analisi, ``SENZA_PIANO`` = solo quelle fatte a mano
SENZA_PIANO = "\x00senza piano"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS partite_mano (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    gioco     TEXT    NOT NULL,
    nome      TEXT    NOT NULL,
    data      TEXT    NOT NULL,
    vinta     INTEGER NOT NULL DEFAULT 0,
    mosse     INTEGER NOT NULL DEFAULT 0,
    risultato INTEGER,
    mazzo     TEXT
);
CREATE TABLE IF NOT EXISTS partite_salvate (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    gioco     TEXT    NOT NULL,
    nome      TEXT    NOT NULL,
    data      TEXT    NOT NULL,
    titolo    TEXT    NOT NULL,
    carte     TEXT    NOT NULL,
    parametri TEXT    NOT NULL,
    mosse     INTEGER NOT NULL DEFAULT 0,
    risultato INTEGER,
    vinta     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS analisi (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    gioco       TEXT    NOT NULL,
    nome        TEXT    NOT NULL,
    data        TEXT    NOT NULL,
    interrotta  INTEGER NOT NULL DEFAULT 0,
    statistiche TEXT    NOT NULL,
    parametri   TEXT    NOT NULL,
    frequenze   TEXT,
    piano       TEXT
);
"""


def file_db() -> str:
    """Percorso del database (la cartella si sceglie in Opzioni → Percorsi…)."""
    return os.path.join(percorsi.cartella("partite"), NOME_FILE)


@contextmanager
def _connessione():
    """Connessione con le tabelle pronte; salva all'uscita e chiude sempre."""
    percorso = file_db()
    os.makedirs(os.path.dirname(percorso), exist_ok=True)
    con = sqlite3.connect(percorso)
    try:
        con.row_factory = sqlite3.Row
        con.executescript(_SCHEMA)
        # database creati prima che ci fossero queste colonne
        for tabella, colonna in (("analisi", "frequenze"), ("partite_mano", "mazzo"),
                                 ("analisi", "piano")):
            if colonna not in [c["name"] for c in con.execute(f"PRAGMA table_info({tabella})")]:
                con.execute(f"ALTER TABLE {tabella} ADD COLUMN {colonna} TEXT")
        with con:
            yield con
    finally:
        con.close()


def _adesso() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def data_leggibile(data: str) -> str:
    """«2026-03-01 18:05:00» → «01/03/2026 18:05» (nelle altre lingue «2026-03-01 18:05»)."""
    try:
        return data_ora(datetime.fromisoformat(data))
    except ValueError:
        return data


# =============================================================================
# Scrittura
# =============================================================================

def nome_mazzo(carte: int) -> str:
    """Il tipo di mazzo come si scrive nel database: «40 carte», «104 carte»…"""
    return f"{carte} carte"


def mazzo_leggibile(nome: str | None) -> str:
    """Il tipo di mazzo del database («40 carte») nella lingua in uso; «» se manca."""
    m = re.fullmatch(r"(\d+) carte", str(nome or ""))
    return trn("{n} carta", "{n} carte", int(m[1])) if m else str(nome or "")


def nuova_partita_mano(gioco: str, nome: str, mosse: int = 1, risultato: int | None = None,
                       mazzo: str | None = None) -> int:
    """Registra una partita a mano appena cominciata; restituisce il suo id."""
    with _connessione() as con:
        return con.execute(
            "INSERT INTO partite_mano (gioco, nome, data, mosse, risultato, mazzo) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (gioco, nome, _adesso(), mosse, risultato, mazzo)).lastrowid


def aggiorna_partita_mano(id_partita: int, vinta: bool, mosse: int, risultato: int | None):
    """
    Aggiorna una partita in corso. Una partita vinta resta vinta. Se il record è
    stato cancellato nel frattempo non succede nulla.
    """
    with _connessione() as con:
        con.execute(
            "UPDATE partite_mano SET vinta = MAX(vinta, ?), mosse = ?, risultato = ? WHERE id = ?",
            (int(vinta), mosse, risultato, id_partita))


def salva_partita(gioco: str, nome: str, titolo: str, carte: list, parametri: dict,
                  mosse: int = 0, risultato: int | None = None, vinta: bool = False) -> int:
    """Salva il mazzo di partenza di una partita a mano (le carte nell'ordine del mazzo)
    e i suoi parametri, per rigiocarla; mosse, risultato ed esito sono quelli del
    momento del salvataggio. Restituisce l'id."""
    with _connessione() as con:
        return con.execute(
            "INSERT INTO partite_salvate (gioco, nome, data, titolo, carte, parametri, mosse, "
            "risultato, vinta) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (gioco, nome, _adesso(), titolo, json.dumps([list(c) for c in carte], ensure_ascii=False),
             json.dumps(parametri, ensure_ascii=False, default=str), mosse, risultato,
             int(vinta))).lastrowid


def registra_analisi(gioco: str, nome: str, righe: list[dict], parametri: dict,
                     interrotta: bool = False, frequenze: dict | None = None,
                     piano: str | None = None) -> int:
    """
    Registra un'analisi automatica: `righe` sono i dizionari delle statistiche,
    uno per livello di look-ahead; dei `parametri` si tengono quelli semplici.
    `frequenze` è il contenuto della scheda Frequenze, per ridisegnarla.
    `piano` è l'etichetta del «Piano analisi partite» che l'ha prodotta (None = analisi
    lanciata a mano).
    """
    semplici = {k: v for k, v in (parametri or {}).items()
                if (not k.startswith("_") or k in ("_seme", "_motore"))
                and isinstance(v, (str, int, float, bool))}
    with _connessione() as con:
        return con.execute(
            "INSERT INTO analisi (gioco, nome, data, interrotta, statistiche, parametri, "
            "frequenze, piano) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (gioco, nome, _adesso(), int(interrotta),
             json.dumps(righe, ensure_ascii=False, default=str),
             json.dumps(semplici, ensure_ascii=False),
             json.dumps(frequenze, ensure_ascii=False) if frequenze else None,
             (piano or "").strip() or None)).lastrowid


# =============================================================================
# Lettura
# =============================================================================

def _condizione_piano(piano: str | None) -> tuple[str, tuple]:
    """Il pezzo di WHERE (e i suoi argomenti) che sceglie le analisi di un piano."""
    if piano is None:
        return "", ()
    if piano == SENZA_PIANO:
        return " WHERE piano IS NULL", ()
    return " WHERE piano = ?", (piano,)


def piani() -> list[dict]:
    """
    I piani registrati, dal più recente: ``{piano, giochi, analisi, ultima}``.
    """
    with _connessione() as con:
        return [dict(r) for r in con.execute(
            "SELECT piano, COUNT(DISTINCT gioco) AS giochi, COUNT(*) AS analisi, "
            "MAX(data) AS ultima FROM analisi WHERE piano IS NOT NULL "
            "GROUP BY piano ORDER BY ultima DESC")]


def scelte_del_piano(piano: str) -> dict:
    """
    Cosa è stato chiesto a un piano, per ripeterlo: ``{giochi, partite, motore, lookahead, ribaltamenti}``
    (i giochi in ordine di nome; le altre voci dall'analisi più recente che le riporta,
    ``None`` se nessuna le ha).
    """
    with _connessione() as con:
        righe = list(con.execute("SELECT gioco, parametri FROM analisi WHERE piano = ? "
                                 "ORDER BY data DESC, id DESC", (piano,)))
    scelte = {"giochi": sorted({r["gioco"] for r in righe}), "partite": None,
              "motore": None, "lookahead": None, "ribaltamenti": None}
    for r in righe:
        try:
            par = json.loads(r["parametri"])
        except ValueError:
            continue
        for voce, chiave in (("partite", "n_partite"), ("motore", "_motore"),
                             ("lookahead", "lookahead_max")):
            if scelte[voce] is None and par.get(chiave) is not None:
                scelte[voce] = par[chiave]
        if scelte["ribaltamenti"] is None and par.get("n_round_max") is not None \
                and par.get("n_round") is not None:
            scelte["ribaltamenti"] = (par["n_round"], par["n_round_max"])
    return scelte


def analisi_del_piano(piano: str) -> list[dict]:
    """
    L'analisi più recente di ogni gioco del piano, in ordine di nome, con i dati JSON
    già letti (come :func:`analisi`).
    """
    with _connessione() as con:
        righe = [dict(r) for r in con.execute(
            "SELECT * FROM analisi WHERE piano = ? ORDER BY data DESC, id DESC", (piano,))]
    ultime: dict[str, dict] = {}
    for r in righe:
        if r["gioco"] not in ultime:
            r["statistiche"] = json.loads(r["statistiche"])
            r["parametri"] = json.loads(r["parametri"])
            r["frequenze"] = None          # per il riepilogo non servono
            ultime[r["gioco"]] = r
    return sorted(ultime.values(), key=lambda v: v["nome"].lower())


def riepilogo(piano: str | None = None) -> list[dict]:
    """
    Una voce per gioco con almeno un record, in ordine di nome:
    ``{gioco, nome, giocate, vinte, salvate, analisi, ultima}``.

    Con `piano` (vedi :func:`piani`; ``SENZA_PIANO`` per le analisi fuori da ogni
    piano) si contano le sole analisi di quel piano e si omettono le partite a mano
    e i giochi senza analisi nel piano.
    """
    voci: dict[str, dict] = {}

    def voce(riga) -> dict:
        v = voci.setdefault(riga["gioco"], {"gioco": riga["gioco"], "nome": riga["nome"],
                                            "giocate": 0, "vinte": 0, "salvate": 0, "analisi": 0,
                                            "ultima": ""})
        v["ultima"] = max(v["ultima"], riga["ultima"])
        return v

    with _connessione() as con:
        if piano is None or piano == SENZA_PIANO:
            for r in con.execute("SELECT gioco, MAX(nome) AS nome, COUNT(*) AS n, SUM(vinta) AS v, "
                                 "MAX(data) AS ultima FROM partite_mano GROUP BY gioco"):
                voce(r).update(giocate=r["n"], vinte=r["v"])
            for r in con.execute("SELECT gioco, MAX(nome) AS nome, COUNT(*) AS n, "
                                 "MAX(data) AS ultima FROM partite_salvate GROUP BY gioco"):
                voce(r)["salvate"] = r["n"]
        dove, argomenti = _condizione_piano(piano)
        for r in con.execute("SELECT gioco, MAX(nome) AS nome, COUNT(*) AS n, "
                             "MAX(data) AS ultima FROM analisi" + dove + " GROUP BY gioco", argomenti):
            voce(r)["analisi"] = r["n"]
    return sorted(voci.values(), key=lambda v: v["nome"].lower())


def partite_mano(gioco: str) -> list[dict]:
    """Le partite a mano di un gioco, dalla più recente."""
    with _connessione() as con:
        return [dict(r) for r in con.execute(
            "SELECT * FROM partite_mano WHERE gioco = ? ORDER BY data DESC, id DESC", (gioco,))]


def partite_salvate(gioco: str) -> list[dict]:
    """Le partite salvate di un gioco, dalla più recente; ``carte`` è la lista delle
    carte ``(valore, seme)`` del mazzo, ``parametri`` il dizionario dei parametri."""
    with _connessione() as con:
        voci = [dict(r) for r in con.execute(
            "SELECT * FROM partite_salvate WHERE gioco = ? ORDER BY data DESC, id DESC", (gioco,))]
    for v in voci:
        v["carte"] = [tuple(c) for c in json.loads(v["carte"])]
        v["parametri"] = json.loads(v["parametri"])
    return voci


def partita_salvata(id_partita: int) -> dict | None:
    """Una partita salvata come :func:`partite_salvate`, o None se non c'è più."""
    with _connessione() as con:
        riga = con.execute("SELECT * FROM partite_salvate WHERE id = ?", (id_partita,)).fetchone()
    if riga is None:
        return None
    v = dict(riga)
    v["carte"] = [tuple(c) for c in json.loads(v["carte"])]
    v["parametri"] = json.loads(v["parametri"])
    return v


def analisi(gioco: str, piano: str | None = None) -> list[dict]:
    """Le analisi di un gioco (di un solo `piano`, se indicato), dalla più recente,
    con i dati JSON già letti."""
    dove, argomenti = _condizione_piano(piano)
    dove = dove.replace(" WHERE ", " AND ")
    with _connessione() as con:
        voci = [dict(r) for r in con.execute(
            "SELECT * FROM analisi WHERE gioco = ?" + dove + " ORDER BY data DESC, id DESC",
            (gioco, *argomenti))]
    for v in voci:
        v["statistiche"] = json.loads(v["statistiche"])
        v["parametri"] = json.loads(v["parametri"])
        v["frequenze"] = json.loads(v["frequenze"]) if v["frequenze"] else None
    return voci


def frequenze(id_analisi: int) -> dict | None:
    """Il contenuto della scheda Frequenze di un'analisi, se è stato salvato."""
    with _connessione() as con:
        riga = con.execute("SELECT frequenze FROM analisi WHERE id = ?", (id_analisi,)).fetchone()
    return json.loads(riga["frequenze"]) if riga and riga["frequenze"] else None


# =============================================================================
# Unione con un altro database
# =============================================================================

def unisci(percorso: str) -> int:
    """Aggiunge i record di un altro ``partite.db``, saltando quelli già presenti (uguali in
    tutto tranne l'id); restituisce quanti ne ha aggiunti. L'altro file non cambia. Un file
    che non è un database delle partite dà ``ValueError`` e non aggiunge nulla."""
    try:
        with open(percorso, "rb") as f:
            if not f.read(16).startswith(b"SQLite format 3"):
                raise ValueError(tr("Il file non è un database delle partite."))
        altro = sqlite3.connect(f"file:{quote(os.path.abspath(percorso))}?mode=ro", uri=True)
        altro.row_factory = sqlite3.Row
        try:
            tabelle = {r[0] for r in altro.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "analisi" not in tabelle or "partite_mano" not in tabelle:
                raise ValueError(tr("Il file non è un database delle partite."))
            arrivati = {t: [dict(r) for r in altro.execute(f"SELECT * FROM {t} ORDER BY id")]
                        for t in _TABELLE.values() if t in tabelle}
        finally:
            altro.close()
    except (sqlite3.Error, UnicodeDecodeError) as e:
        raise ValueError(tr("Il file non si legge: {errore}", errore=e)) from None
    aggiunti = 0
    with _connessione() as con:
        for tabella, righe in arrivati.items():
            colonne = [c["name"] for c in con.execute(f"PRAGMA table_info({tabella})") if c["name"] != "id"]
            obbligate = [c["name"] for c in con.execute(f"PRAGMA table_info({tabella})")
                         if c["notnull"] and c["dflt_value"] is None]
            uguale = " AND ".join(f"{c} IS ?" for c in colonne)
            for r in righe:
                if any(r.get(c) is None for c in obbligate) or not _leggibile(tabella, r):
                    raise ValueError(tr("Il file contiene dati che non sono di questo programma."))
                valori = [r[c] if r.get(c) is not None else 0 if c in ("vinta", "mosse", "interrotta") else None
                          for c in colonne]
                if con.execute(f"SELECT 1 FROM {tabella} WHERE {uguale}", valori).fetchone() is None:
                    con.execute(f"INSERT INTO {tabella} ({', '.join(colonne)}) "
                                f"VALUES ({', '.join('?' * len(colonne))})", valori)
                    aggiunti += 1
    return aggiunti


def _leggibile(tabella: str, riga: dict) -> bool:
    """I campi JSON di un record arrivato da fuori hanno la forma che si aspetta chi li legge."""
    forme = {"analisi": {"statistiche": list, "parametri": dict, "frequenze": dict},
             "partite_salvate": {"carte": list, "parametri": dict}}.get(tabella, {})
    try:
        letti = {k: json.loads(riga[k]) for k in forme if riga.get(k) is not None}
    except (TypeError, ValueError):
        return False
    return (all(isinstance(v, forme[k]) for k, v in letti.items())
            and all(isinstance(s, dict) for s in letti.get("statistiche", []))
            and all(isinstance(x, list) and len(x) == 2 for x in letti.get("carte", [])))


# =============================================================================
# Cancellazione
# =============================================================================

def cancella(tipo: str, ids: list[int]) -> int:
    """Cancella i record indicati (`tipo`: MANO, ANALISI o SALVATA); restituisce quanti."""
    with _connessione() as con:
        return con.executemany(f"DELETE FROM {_TABELLE[tipo]} WHERE id = ?",
                               [(i,) for i in ids]).rowcount


def cancella_gioco(gioco: str):
    """Cancella tutti i record di un gioco."""
    with _connessione() as con:
        for tabella in _TABELLE.values():
            con.execute(f"DELETE FROM {tabella} WHERE gioco = ?", (gioco,))


def cancella_tutto():
    """Svuota il database."""
    with _connessione() as con:
        for tabella in _TABELLE.values():
            con.execute(f"DELETE FROM {tabella}")
