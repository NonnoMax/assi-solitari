"""
core/scheda_gioco.py
====================
Le parti del file di un gioco che non sono regole: la scheda e il disegno del tavolo.

La **scheda** (``SCHEDA_GIOCO``, subito dopo ``GIOCO_INFO``) dice da dove viene il gioco:

* ``id``: identificativo stabile, non cambia se il gioco viene modificato o rinominato
  («analizzatore/<Nome>» per i giochi forniti, un codice casuale per quelli dell'utente);
* ``autore`` e ``versione`` (un intero, cresce a ogni salvataggio);
* ``deriva_da``: ``None``, oppure ``id``, ``versione`` e ``impronta`` (SHA-256 del file) del
  gioco da cui è stato copiato.

Contiene solo valori semplici: si legge senza eseguire il file, quindi anche da un gioco
che non si conosce.

Il **disegno del tavolo** è la funzione ``disegna_tavolo(zona, width, height)``, prima dei
blocchi del motore BT e della configurazione del wizard.

Le funzioni lavorano sul testo del sorgente: chi le usa decide dove scriverlo.
"""
import ast
import re
import uuid

from core import info_app
from core.lingua import tr

NOME_SCHEDA = "SCHEDA_GIOCO"
NOME_DISEGNO = "disegna_tavolo"

#: righe da cui comincia la parte finale del file (motore BT, configurazione del wizard)
_ANCORE_FINALI = ("# >>> MOTORE-BT", "# Configurazione del wizard", "# WIZARD-CONFIG: ")

_TITOLO_DISEGNO = ("# " + "-" * 75 + "\n"
                   "# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita\n"
                   "# " + "-" * 75 + "\n\n")


def _nodo(sorgente: str, tipo, nome: str):
    """Il nodo di primo livello che definisce `nome`, o None."""
    if nome not in sorgente:
        return None
    for n in ast.parse(sorgente).body:
        if tipo is ast.FunctionDef and isinstance(n, tipo) and n.name == nome:
            return n
        if tipo is ast.Assign and isinstance(n, tipo) and any(
                isinstance(t, ast.Name) and t.id == nome for t in n.targets):
            return n
    return None


# =============================================================================
# Scheda
# =============================================================================

def id_fornito(nome: str) -> str:
    return f"analizzatore/{nome}"


def id_nuovo() -> str:
    return uuid.uuid4().hex


def fornita(nome: str) -> dict:
    """La scheda di partenza di un gioco fornito con il programma."""
    return {"id": id_fornito(nome), "autore": info_app.AUTORE, "versione": 1, "deriva_da": None}


def leggi(sorgente: str) -> dict:
    """La scheda scritta nel sorgente, senza eseguirlo; {} se manca o non è valida."""
    try:
        nodo = _nodo(sorgente, ast.Assign, NOME_SCHEDA)
        dati = ast.literal_eval(nodo.value) if nodo is not None else {}
    except (SyntaxError, ValueError):
        return {}
    return dati if isinstance(dati, dict) else {}


def con_scheda(sorgente: str, scheda: dict) -> str:
    """Il sorgente con la scheda al posto di quella che c'era, o dopo GIOCO_INFO."""
    testo = (f"{NOME_SCHEDA} = {{\n"
             + "".join(f"    {k!r}: {v!r},\n" for k, v in scheda.items()) + "}\n").replace("'", '"') \
        if not any('"' in str(v) or "'" in str(v) for v in _valori(scheda)) else \
        f"{NOME_SCHEDA} = {scheda!r}\n"
    righe = sorgente.splitlines(keepends=True)
    vecchia = _nodo(sorgente, ast.Assign, NOME_SCHEDA)
    if vecchia is not None:
        return "".join(righe[:vecchia.lineno - 1]) + testo + "".join(righe[vecchia.end_lineno:])
    info = _nodo(sorgente, ast.Assign, "GIOCO_INFO")
    if info is None:
        raise ValueError(tr("manca GIOCO_INFO"))
    return "".join(righe[:info.end_lineno]) + "\n" + testo + "".join(righe[info.end_lineno:])


def _valori(dati):
    """Tutti i valori semplici, anche dentro i dizionari."""
    for v in dati.values():
        yield from _valori(v) if isinstance(v, dict) else (v,)


# =============================================================================
# Disegno del tavolo
# =============================================================================

def estrai_funzione(sorgente: str, nome: str) -> str | None:
    """Il codice della funzione di primo livello `nome`, o None."""
    nodo = _nodo(sorgente, ast.FunctionDef, nome)
    if nodo is None:
        return None
    return "\n".join(sorgente.splitlines()[nodo.lineno - 1:nodo.end_lineno]) + "\n"


def estrai_funzioni(sorgente: str) -> dict[str, str]:
    """{nome: codice} di tutte le funzioni di primo livello, con una sola lettura."""
    righe = sorgente.splitlines()
    return {n.name: "\n".join(righe[n.lineno - 1:n.end_lineno]) + "\n"
            for n in ast.parse(sorgente).body if isinstance(n, ast.FunctionDef)}


def parti(sorgente: str) -> tuple[list[str], list[str]]:
    """
    (righe delle regole, righe del disegno) senza le righe vuote e senza la scheda: due
    giochi con le stesse parti sono lo stesso gioco, chiunque lo abbia salvato.
    """
    righe, tolte = sorgente.splitlines(), set()
    funzione = _nodo(sorgente, ast.FunctionDef, NOME_DISEGNO)
    for nodo in (funzione, _nodo(sorgente, ast.Assign, NOME_SCHEDA)):
        if nodo is not None:
            tolte.update(range(nodo.lineno - 1, nodo.end_lineno))
    if funzione is not None:                # il titolo sopra la funzione
        i, titolo = funzione.lineno - 2, set(_TITOLO_DISEGNO.splitlines())
        while i >= 0 and righe[i] in titolo:
            tolte.add(i)
            i -= 1
    regole = [r.rstrip() for i, r in enumerate(righe) if i not in tolte and r.strip()]
    codice = [] if funzione is None else righe[funzione.lineno - 1:funzione.end_lineno]
    return regole, [r.rstrip() for r in codice if r.strip()]


def disegno(sorgente: str) -> str | None:
    """Il codice di disegna_tavolo() nel sorgente del gioco, o None."""
    return estrai_funzione(sorgente, NOME_DISEGNO)


def come_disegno(codice: str) -> str:
    """Una funzione che disegna un tavolo (``build_<nome>``) con il nome disegna_tavolo."""
    return re.sub(r"^def\s+\w+\(", f"def {NOME_DISEGNO}(", codice.strip("\n"), count=1,
                  flags=re.M) + "\n"


def blocco_disegno(codice: str) -> str:
    """La parte del file con il disegno del tavolo: titolo e funzione."""
    return _TITOLO_DISEGNO + come_disegno(codice)


def con_disegno(sorgente: str, codice: str) -> str:
    """
    Il sorgente con `codice` (una funzione, con qualunque nome) come disegna_tavolo: al
    posto di quella che c'è, o prima dei blocchi del motore BT e del wizard, o in fondo.
    """
    righe = sorgente.splitlines(keepends=True)
    vecchia = _nodo(sorgente, ast.FunctionDef, NOME_DISEGNO)
    if vecchia is not None:
        return "".join(righe[:vecchia.lineno - 1]) + come_disegno(codice) + "".join(righe[vecchia.end_lineno:])
    inizio = next((i for i, r in enumerate(righe) if r.startswith(_ANCORE_FINALI)), len(righe))
    testa, coda = "".join(righe[:inizio]).rstrip("\n"), "".join(righe[inizio:])
    return testa + "\n\n\n" + blocco_disegno(codice) + ("\n\n" + coda if coda else "")
