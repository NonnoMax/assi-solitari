"""
web/solitari.py
===============
«Database Solitari» nella pagina: elenco, scheda, modifica a mano, archivio e analisi fatta
con la chat di un'IA. Il lavoro lo fa ``tools/database_giochi.py``, lo stesso dell'applicazione.

Con il server il database è quello dell'applicazione. Senza server è una copia del visitatore,
che parte da quella del sito e resta nel suo browser (``web/statico/browser/python.js``). Le
analisi automatiche (Claude, Gemini), i backup e l'installazione restano nell'applicazione: qui
un gioco analizzato si apre nel wizard o si mette tra «I tuoi giochi».
"""
import contextlib
import re
import sqlite3
import sys

from core import impostazioni, percorsi
from core.lingua import tr
from tools import database_giochi as dbg
from web.rifiuto import Rifiuto

#: senza server le pagine degli altri siti non si leggono: il testo lo porta la pagina
NEL_BROWSER = sys.platform == "emscripten"
TESTO_MASSIMO = 200_000


@contextlib.contextmanager
def _database():
    try:
        yield
    except dbg.ErroreAnalisi as e:
        testo = str(e)
        raise Rifiuto(testo[:1].upper() + testo[1:]) from None
    except (sqlite3.Error, OSError, ValueError) as e:
        raise Rifiuto(tr("Il database dei solitari non si legge o non si scrive: {errore}", errore=e)) from None


def _testo(dati: dict, chiave: str, massimo: int = 2000) -> str:
    valore = dati.get(chiave, "")
    if not isinstance(valore, str) or len(valore) > massimo:
        raise Rifiuto(tr("Richiesta non valida."))
    return valore.strip()


def _nomi(dati: dict) -> list[str]:
    nomi = dati.get("nomi")
    if not isinstance(nomi, list) or not nomi or not all(isinstance(n, str) for n in nomi):
        raise Rifiuto(tr("Scegli almeno un gioco."))
    return nomi


def _gioco(dati: dict) -> dict:
    return dbg.trova(_testo(dati, "nome"))


def _da_giocare(g: dict) -> str:
    """Il file del gioco installato con queste regole ('' se non c'è)."""
    return g["esistente"] or (dbg.nome_modulo(g) if dbg.installato(g) else "")


def _tinta(g: dict, stato: str) -> str:
    """Il colore della riga, come nell'applicazione."""
    if g["codificabile"] == "no":
        return "no"
    if stato == "analizzato" and g["codificabile"] == "si":
        return "si"
    return "attesa" if stato in ("da analizzare", "errore") else ""


def elenco(_dati: dict | None = None) -> dict:
    with _database():
        righe = []
        for g in dbg.tutti():
            stato = dbg.stato(g)
            righe.append({
                "nome": g["nome"], "stato": tr(stato), "tinta": _tinta(g, stato),
                "codificabile": {"si": tr("sì"), "no": tr("no")}.get(g["codificabile"], ""),
                "da": g["analizzato_da"], "fonte": dbg.fonte(g),
                "vedi": g["esistente"] or g["vedi"] or (g["alias_di"] if stato == "stessa pagina" else ""),
                "filtri": [f for f in dbg.FILTRI if dbg.passa_filtro(g, f)]})
    return {"righe": righe, "filtri": [(f, tr(f).replace("-", " ")) for f in dbg.FILTRI]}


def scheda(dati: dict) -> dict:
    """Tutto quello che si mostra di un gioco, e i campi per «Modifica…»."""
    from ui.analisi_gioco import descrizione_html
    with _database():
        g = _gioco(dati)
        campi = {k: g[k] for k in ("nome", "pagina", "codificabile", "esistente", "vedi", "analizzato_da",
                                   "motivo", "errore", "descrizione")}
        return {**campi, "stato": tr(dbg.stato(g)), "link": dbg.link(g), "fonte": dbg.fonte(g),
                "manuale": g["pagina"].startswith("file:"),
                "testo": "" if dbg.solo_fonte(g) else dbg.testo_manuale(g),
                "analisi": bool(g["file_analisi"]), "gioco": _da_giocare(g),
                "html": descrizione_html(g["descrizione"]) if g["descrizione"] else ""}


def analisi(dati: dict) -> dict:
    """L'analisi del gioco: si apre nel wizard o si scarica."""
    from ui import analisi_gioco
    with _database():
        g = _gioco(dati)
        if not g["file_analisi"]:
            raise Rifiuto(tr("{nome} non è ancora stato analizzato.", nome=g['nome']))
        return {"analisi": analisi_gioco.leggi(percorsi.trova(g["file_analisi"])),
                "file": g["file_analisi"].rsplit("/", 1)[-1]}


# ── Modifiche ─────────────────────────────────────────────────────────

def modifica(dati: dict) -> dict:
    campi = {k: _testo(dati, k, 20_000) for k in ("codificabile", "esistente", "vedi", "analizzato_da",
                                                  "motivo", "errore", "descrizione")}
    if campi["codificabile"] not in ("", "si", "no"):
        raise Rifiuto(tr("Richiesta non valida."))
    with _database():
        g = _gioco(dati)
        manuale, testo = dati.get("manuale") is True, _testo(dati, "testo", TESTO_MASSIMO)
        if manuale and not testo and dbg.solo_fonte(g):
            testo = dbg.testo_manuale(g)            # la pagina non l'ha potuto mostrare: resta com'è
        dbg.modifica(g, campi, manuale, _testo(dati, "link"), testo)
    return {}


def nuovo(dati: dict) -> dict:
    with _database():
        return {"nome": dbg.aggiungi_gioco(_testo(dati, "nome", 100), _testo(dati, "link"),
                                           _testo(dati, "testo", TESTO_MASSIMO))}


def archivia(dati: dict) -> dict:
    with _database():
        return {"quanti": dbg.archivia(_nomi(dati))}


def elimina(dati: dict) -> dict:
    with _database():
        return {"quanti": dbg.elimina(_nomi(dati))}


def _tabella(dati: dict) -> str:
    if dati.get("da") not in ("archiviati", "eliminati"):
        raise Rifiuto(tr("Richiesta non valida."))
    return dati["da"]


def fuori(dati: dict) -> dict:
    """I giochi archiviati o eliminati, da riportare nel database."""
    with _database():
        return {"righe": [{"nome": g["nome"], "quando": g["archiviato_il"][:16].replace("T", " ")}
                          for g in dbg.archiviati(_tabella(dati))]}


def riporta(dati: dict) -> dict:
    with _database():
        quanti, saltati = dbg.riporta(_nomi(dati), _tabella(dati))
    return {"quanti": quanti, "saltati": saltati}


def aggiorna_elenco(_dati: dict) -> dict:
    """I nomi nuovi dalla pagina di Wikipedia (solo con il server)."""
    if impostazioni.fonte_giochi() != impostazioni.PREDEFINITE["fonte_giochi"]:
        raise Rifiuto(tr("Nell'applicazione hai scelto un'altra fonte dei giochi: con quella l'elenco si "
                         "aggiorna solo da lì."))
    with _database():
        return dbg.estrai()


# ── Analisi con la chat di un'IA ──────────────────────────────────────

def richiesta(dati: dict) -> dict:
    """Il testo da dare alla chat. ``serve_testo``: le regole le deve portare la pagina."""
    with _database():
        g = _gioco(dati)
        if dati.get("cerca") is True:
            testo = dbg.componi_ricerca(g)
        else:
            regole = _testo(dati, "testo", TESTO_MASSIMO) or None
            if regole is None:
                if NEL_BROWSER and not g["pagina"].startswith("file:") or dbg.solo_fonte(g):
                    wiki = not g["pagina"].startswith("file:") and not dbg.e_web(g["pagina"])
                    return {"serve_testo": True, "wikipedia": g["pagina"] if wiki else "", "link": dbg.link(g)}
            testo = dbg.componi_richiesta(g, regole)
    return {"testo": testo, "file": "richiesta_" + re.sub(r"\W+", "_", g["nome"]) + ".md"}


def importa(dati: dict) -> dict:
    """La risposta della chat: si controlla, e se va bene entra nel database."""
    ia, risposta = _testo(dati, "ia", 60) or "chat", _testo(dati, "risposta", TESTO_MASSIMO)
    with _database():
        g = _gioco(dati)
        if dati.get("cerca") is True:
            esito = dbg.registra_ricerca(g, risposta, ia)
        else:
            esito = dbg.registra_risposta(g, dbg.estrai_json(risposta), ia)
    return {"esito": f"{g['nome']}: {esito}"}


#: le azioni della pagina: ``/api/solitari/<nome>`` con il server, ``solitari_<nome>`` senza
AZIONI = {"elenco": elenco, "scheda": scheda, "analisi": analisi, "modifica": modifica, "nuovo": nuovo,
          "archivia": archivia, "elimina": elimina, "fuori": fuori, "riporta": riporta,
          "aggiorna": aggiorna_elenco, "richiesta": richiesta, "importa": importa}
