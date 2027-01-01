"""
core/log_operazioni.py
======================
Log generale delle operazioni ordinate dall'utente: voci di menu, pulsanti, tasti
rapidi e scelte negli elenchi a tendina, in tutte le finestre dell'applicazione
(le registra ``ui/log_comandi.py``, che osserva l'interfaccia). Qui non c'è nulla di Qt.

Serve anche a collaudare l'applicazione: il **catalogo dei comandi** unisce

* i comandi scritti nel codice delle finestre (``ui/*.py``): i testi passati a
  ``QAction``, ``QPushButton``, ``QCheckBox``, ``QRadioButton``, ``QToolButton`` e
  ``addAction`` (:func:`catalogo_dal_codice`);
* i comandi visti nelle finestre aperte, anche quelli costruiti al volo (pulsanti
  creati in un ciclo, menu contestuali): ``comandi_visti.json``.

:func:`mai_eseguiti` dà i comandi del catalogo che nel log non ci sono. Svuotando il
log si ricomincia il collaudo; i comandi visti restano.

Un comando è identificato da (finestra, comando): la finestra è il modulo che lo
costruisce (``ui.gioca_partita``), il comando il suo testo normalizzato
(:func:`normalizza`: senza «&», tasto rapido tra parentesi, simboli in testa e in coda, «…»).
"""
import ast
import glob
import json
import os
import re
from datetime import datetime

from core import percorsi

FILE_LOG = "operazioni.jsonl"
FILE_VISTI = "comandi_visti.json"

#: tipi di comando
MENU, PULSANTE, CASELLA, TASTO, SCELTA = "menu", "pulsante", "casella", "tasto", "scelta"

#: costruttori e metodi che ricevono il testo di un comando → tipo
_COSTRUTTORI = {"QAction": MENU, "addAction": MENU, "QPushButton": PULSANTE,
                "QToolButton": PULSANTE, "QCheckBox": CASELLA, "QRadioButton": CASELLA}

#: tasto rapido tra parentesi in fondo al testo: «(Ctrl+N)», «(F1)», «(A)», «(←)»
_TASTO_IN_FONDO = re.compile(r"\s*\((?:(?:Ctrl|Shift|Alt|Meta)\+)*(?:[A-Z0-9]|F\d{1,2}|Canc|Del|Esc|"
                             r"Invio|←|→|↑|↓|Left|Right|Up|Down|Space|Spazio|Return|Enter)\)\s*$",
                             re.IGNORECASE)

_cache_catalogo = None


def cartella() -> str:
    return percorsi.cartella("log_operazioni")


def _file(nome: str) -> str:
    return os.path.join(cartella(), nome)


def _adesso() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def data_leggibile(data: str) -> str:
    """«2026-03-01 18:05:07» → «01/03/2026 18:05:07»."""
    try:
        return datetime.fromisoformat(data).strftime("%d/%m/%Y %H:%M:%S")
    except ValueError:
        return data


def normalizza(testo: str) -> str:
    """Il testo di un comando senza ciò che cambia da una volta all'altra: «&» dei menu,
    tasto rapido tra parentesi in fondo, simboli iniziali (▶, ?, 💾), «…» finale, i nomi
    tra «» e i numeri (che dipendono dal gioco o dalla partita)."""
    t = str(testo or "").replace("&&", "\x00").replace("&", "").replace("\x00", "&")
    t = t.split("\t")[0]                       # «Apri\tCtrl+O» nei menu
    t = _TASTO_IN_FONDO.sub("", t.strip())
    t = re.sub(r"^[^\w«(]+", "", t)            # simboli in testa
    t = re.sub(r"[^\w»)….?!]+$", "", t)        # simboli in coda («Avanti ▶»)
    t = re.sub(r"(…|\.\.\.)\s*$", "", t)
    t = re.sub(r"«[^»]*»", "«…»", t)
    t = re.sub(r"\d+", "#", t)
    return re.sub(r"\s+", " ", t).strip()


# =============================================================================
# Log
# =============================================================================

def registra(finestra: str, comando: str, tipo: str, titolo: str = "", dettaglio: str = ""):
    """Aggiunge un'operazione al log. `finestra`: il modulo (``ui.main_window``);
    `titolo`: il titolo della finestra in quel momento; `dettaglio`: es. «acceso»."""
    voce = {"data": _adesso(), "finestra": finestra, "titolo": titolo, "tipo": tipo,
            "comando": comando, "chiave": normalizza(comando), "dettaglio": dettaglio}
    os.makedirs(cartella(), exist_ok=True)
    with open(_file(FILE_LOG), "a", encoding="utf-8") as f:
        f.write(json.dumps(voce, ensure_ascii=False) + "\n")


def leggi() -> list[dict]:
    """Tutte le operazioni del log, dalla più vecchia."""
    voci = []
    try:
        with open(_file(FILE_LOG), encoding="utf-8") as f:
            for riga in f:
                try:
                    voci.append(json.loads(riga))
                except ValueError:
                    pass                        # riga rovinata: si salta
    except OSError:
        pass
    return voci


def svuota():
    """Svuota il log (i comandi visti restano nel catalogo)."""
    try:
        os.remove(_file(FILE_LOG))
    except FileNotFoundError:
        pass


# =============================================================================
# Catalogo dei comandi
# =============================================================================

def _testo_costante(nodo) -> str | None:
    """Il testo di un argomento se è una stringa fissa (anche un f-string senza segnaposti, o dentro
    ``tr`` senza valori)."""
    if isinstance(nodo, ast.Call) and getattr(nodo.func, "id", "") == "tr" and len(nodo.args) == 1 \
            and not nodo.keywords:
        nodo = nodo.args[0]
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        return nodo.value
    if isinstance(nodo, ast.JoinedStr) and all(isinstance(v, ast.Constant) for v in nodo.values):
        return "".join(v.value for v in nodo.values)
    return None


def catalogo_dal_codice(cartelle=("ui",)) -> dict:
    """{(modulo, comando normalizzato): {"tipo", "testo"}} dai testi dei comandi scritti
    nei file Python delle cartelle (letti una volta per sessione)."""
    global _cache_catalogo
    if _cache_catalogo is not None:
        return _cache_catalogo
    out = {}
    for c in cartelle:
        for percorso in sorted(glob.glob(os.path.join(percorsi.PROGRAMMA, c, "*.py"))):
            modulo = f"{c}.{os.path.splitext(os.path.basename(percorso))[0]}"
            try:
                with open(percorso, encoding="utf-8") as f:
                    albero = ast.parse(f.read())
            except (OSError, SyntaxError, ValueError):
                continue
            for nodo in ast.walk(albero):
                if not isinstance(nodo, ast.Call) or not nodo.args:
                    continue
                nome = (nodo.func.attr if isinstance(nodo.func, ast.Attribute)
                        else nodo.func.id if isinstance(nodo.func, ast.Name) else "")
                tipo = _COSTRUTTORI.get(nome)
                if tipo is None:
                    continue
                # addAction(icona, "testo"): il testo può essere il secondo argomento
                testi = [_testo_costante(a) for a in nodo.args[:2]]
                testo = next((t for t in testi if t), None)
                chiave = normalizza(testo) if testo else ""
                if chiave and len(chiave) > 1:
                    out.setdefault((modulo, chiave), {"tipo": tipo, "testo": testo.strip()})
    _cache_catalogo = out
    return out


def leggi_visti(percorso: str = "") -> dict:
    """{(modulo, comando normalizzato): {"tipo", "testo", "titolo"}} dei comandi visti
    nelle finestre aperte (`percorso`: un altro file, quando si importano i dati)."""
    try:
        with open(percorso or _file(FILE_VISTI), encoding="utf-8") as f:
            dati = json.load(f)
    except (OSError, ValueError):
        return {}
    return {(v["finestra"], v["chiave"]): v for v in dati if isinstance(v, dict) and "chiave" in v}


def aggiungi_visti(nuovi: dict):
    """Unisce ai comandi visti quelli nuovi ({(modulo, chiave): {"tipo", "testo", "titolo"}});
    scrive il file solo se cambia qualcosa."""
    visti = leggi_visti()
    cambiati = False
    for (modulo, chiave), v in nuovi.items():
        vecchio = visti.get((modulo, chiave))
        if vecchio is None or (v.get("titolo") and vecchio.get("titolo") != v.get("titolo")):
            visti[(modulo, chiave)] = {"finestra": modulo, "chiave": chiave, "tipo": v.get("tipo", ""),
                                       "testo": v.get("testo", chiave), "titolo": v.get("titolo", "")}
            cambiati = True
    if cambiati:
        os.makedirs(cartella(), exist_ok=True)
        with open(_file(FILE_VISTI), "w", encoding="utf-8") as f:
            json.dump(sorted(visti.values(), key=lambda v: (v["finestra"], v["chiave"])), f,
                      ensure_ascii=False, indent=1)


def catalogo() -> dict:
    """Il catalogo dei comandi: quelli del codice e quelli visti, con l'origine
    («codice», «finestra» o «codice e finestra»)."""
    out = {k: dict(v, origine="codice", titolo="") for k, v in catalogo_dal_codice().items()}
    for k, v in leggi_visti().items():
        if k in out:
            out[k].update(origine="codice e finestra", titolo=v.get("titolo", ""))
        else:
            out[k] = {"tipo": v.get("tipo", ""), "testo": v.get("testo", k[1]), "origine": "finestra",
                      "titolo": v.get("titolo", "")}
    return out


def mai_eseguiti() -> list[dict]:
    """I comandi del catalogo che nel log non ci sono, in ordine di finestra e di testo:
    ``{finestra, titolo, comando, tipo, origine}``."""
    eseguiti = {(v.get("finestra"), v.get("chiave")) for v in leggi()}
    return [{"finestra": modulo, "titolo": v.get("titolo", ""), "comando": v.get("testo", chiave),
             "tipo": v.get("tipo", ""), "origine": v.get("origine", "")}
            for (modulo, chiave), v in sorted(catalogo().items())
            if (modulo, chiave) not in eseguiti]
