"""
web/server.py
=============
Server della versione web: porta le richieste del browser a ``web/servizio.py``.

Ascolta solo su 127.0.0.1, quindi dagli altri computer non si raggiunge. In più rifiuta
le richieste fatte con un altro nome di sito (campo Host) e quelle che partono da pagine
di altri siti aperte nello stesso browser (campo Origin).
"""
import argparse
import json
import mimetypes
import os
import re
import sys
import threading
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from core import impostazioni, info_app, lingua, percorsi
from core.lingua import tr
from ui import mazzi_carte
from web import archivio, mano, menu, piani, servizio, solitari, wizard
from web.rifiuto import Rifiuto

INDIRIZZO = "127.0.0.1"
PORTA = 8421
STATICO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "statico")
#: la richiesta più lunga è la configurazione di un gioco del wizard (30 KB nei giochi forniti)
RICHIESTA_MASSIMA = 400_000
#: secondi per cui una richiesta di novità può restare in attesa
ATTESA = 10.0

_FILE_CARTA = re.compile(r"/carte/([\w-]+)/([\w-]+\.png)")
_FILE_LINGUA = re.compile(r"/testi\.([a-z]{2})\.js")
_NOVITA = re.compile(r"/api/lavori/([0-9a-f]{32})")

#: Database Partite, piani, Database Solitari: ogni azione è una funzione che riceve i dati della pagina
_ARCHIVIO = {"/api/archivio": archivio.elenco, "/api/archivio/gioco": archivio.gioco,
             "/api/archivio/frequenze": archivio.frequenze, "/api/archivio/salvata": archivio.salvata,
             "/api/archivio/cancella": archivio.cancella, "/api/piano/avvisi": archivio.piano_avvisi,
             "/api/piano/ripeti": archivio.piano_ripeti, "/api/piano/avvia": piani.analisi.avvia,
             "/api/piano/ferma": lambda _: piani.analisi.ferma(),
             "/api/confronto/avvia": piani.confronti.avvia,
             "/api/confronto/ferma": lambda _: piani.confronti.ferma(),
             "/api/confronto/report": lambda _: piani.report(),
             **{"/api/solitari/" + nome: azione for nome, azione in solitari.AZIONI.items()}}

_CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
#: le pagine della documentazione hanno del codice dentro, e Sphinx compone così le traduzioni
_CSP_GUIDA = _CSP.replace("default-src 'self';", "default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval';")

_SENZA_GUIDA = """<!DOCTYPE html><html lang="it"><meta charset="utf-8"><title>Documentazione</title>
<h1>Documentazione</h1><p>Non è ancora stata generata. Dalla cartella del progetto:</p>
<pre>cd docs &amp;&amp; make html</pre></html>"""


class Richiesta(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "AnalizzatoreSolitari"
    sys_version = ""

    def log_message(self, *_):
        pass

    # ── risposte ──────────────────────────────────────────────────────────
    def _rispondi(self, corpo: bytes, tipo: str, codice: int = 200, conserva: bool = False,
                  csp: str = _CSP):
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "max-age=86400" if conserva else "no-store")
        self.send_header("Content-Security-Policy", csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, dati, codice: int = 200):
        self._rispondi(json.dumps(dati, ensure_ascii=False, default=str).encode(),
                       "application/json; charset=utf-8", codice)

    def _file(self, percorso: str, conserva: bool = False, csp: str = _CSP):
        try:
            with open(percorso, "rb") as f:
                corpo = f.read()
        except OSError:
            raise Rifiuto(tr("Non trovato."), 404) from None
        tipo = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}.get(
            os.path.splitext(percorso)[1], mimetypes.guess_type(percorso)[0] or "application/octet-stream")
        if tipo.startswith("text/"):
            tipo += "; charset=utf-8"
        self._rispondi(corpo, tipo, conserva=conserva, csp=csp)

    def _guida(self, nome: str):
        """Una pagina della documentazione (docs/build/html), e solo quello che sta lì dentro."""
        cartella = percorsi.guida()
        if cartella is None:
            self._rispondi(_SENZA_GUIDA.encode(), "text/html; charset=utf-8", 404)
            return
        radice = os.path.realpath(cartella)
        percorso = os.path.realpath(os.path.join(radice, nome or "index.html"))
        prima, _, resto = nome.partition("/")
        if prima in lingua.LINGUE and not os.path.isdir(os.path.join(radice, prima)):
            percorso = os.path.realpath(os.path.join(radice, resto or "index.html"))    # c'è solo in italiano
        if not percorso.startswith(radice + os.sep):
            raise Rifiuto(tr("Non trovato."), 404)
        self._file(percorso, csp=_CSP_GUIDA)

    # ── ingresso ──────────────────────────────────────────────────────────
    def _controlla_provenienza(self):
        porta = self.server.server_address[1]
        ammessi = {f"{h}:{porta}" for h in (INDIRIZZO, "localhost")}
        origine = self.headers.get("Origin")
        if (self.headers.get("Host") not in ammessi
                or origine is not None and origine not in {f"http://{h}" for h in ammessi}):
            raise Rifiuto(tr("Richiesta rifiutata."), 403)

    def _servi(self, metodo):
        try:
            self._controlla_provenienza()
            metodo()
        except Rifiuto as e:
            self.close_connection = True
            self._json({"errore": str(e)}, e.codice)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True        # la pagina è stata chiusa
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.close_connection = True
            self._json({"errore": tr("Errore del programma: {errore}", errore=e)}, 500)

    def do_GET(self):
        self._servi(self._get)

    def do_POST(self):
        self._servi(self._post)

    def _get(self):
        parti = urlsplit(self.path)
        via = unquote(parti.path)
        domande = {k: v[0] for k, v in parse_qs(parti.query).items()}
        with impostazioni.solo_qui(menu.opzioni({"lingua": domande.get("lingua", lingua.ORIGINALE)})):
            self._leggi(via, domande)

    def _leggi(self, via: str, domande: dict):
        """Un file o dei dati da mostrare, nella lingua della pagina."""
        if via in ("/", "/index.html"):
            self._file(os.path.join(STATICO, "index.html"))
        elif via in ("/app.js", "/mano.js", "/wizard.js", "/designer.js", "/palette.js", "/miei_giochi.js",
                     "/lingua.js", "/tema.js", "/menu.js", "/archivio.js", "/piani.js", "/confronto.js",
                     "/solitari.js", "/scrivi.js", "/stile.css"):
            self._file(os.path.join(STATICO, via[1:]))
        elif (m := _FILE_LINGUA.fullmatch(via)) and m[1] in lingua.LINGUE:
            self._rispondi(lingua.per_la_pagina(m[1]).encode(), "text/javascript; charset=utf-8")
        elif via == "/tema.css":
            self._rispondi(servizio.tema_css().encode(), "text/css; charset=utf-8")
        elif via.startswith("/guida/"):
            self._guida(via.removeprefix("/guida/"))
        elif via == "/icona.png":
            self._file(os.path.join(os.path.dirname(mazzi_carte.CARTELLA_MAZZI), "icona.png"), True)
        elif m := _FILE_CARTA.fullmatch(via):
            mazzo = next((x for x in mazzi_carte.elenco_mazzi() if x.id == m[1]), None)
            if mazzo is None:
                raise Rifiuto(tr("Non trovato."), 404)
            self._file(os.path.join(mazzo.cartella, m[2]), True)
        elif via == "/api/stato":
            self._json({"applicazione": info_app.NOME, "versione": info_app.VERSIONE})
        elif via == "/api/giochi":
            self._json(servizio.elenco_giochi())
        elif via == "/api/mazzi":
            self._json(servizio.elenco_mazzi())
        elif via == "/api/menu":
            self._json(menu.menu())
        elif via == "/api/piano":
            self._json(piani.analisi.stato())
        elif via == "/api/confronto":
            self._json(piani.confronti.stato())
        elif via == "/api/wizard":
            self._json(wizard.vocabolario())
        elif via.startswith("/api/giochi/"):
            self._json(servizio.scheda_gioco(via.removeprefix("/api/giochi/")))
        elif m := _NOVITA.fullmatch(via):
            da = domande.get("da", "0")
            self._json(servizio.lavoro(m[1]).novita(int(da) if da.isdecimal() else 0, ATTESA))
        else:
            raise Rifiuto(tr("Non trovato."), 404)

    def _post(self):
        # il tipo JSON obbliga il browser a chiedere il permesso alle pagine di altri siti
        if self.headers.get_content_type() != "application/json":
            raise Rifiuto(tr("Richiesta non valida."), 415)
        lunghezza = self.headers.get("Content-Length", "")
        if not lunghezza.isdecimal() or int(lunghezza) > RICHIESTA_MASSIMA:
            raise Rifiuto(tr("Richiesta troppo grande."), 413)
        try:
            dati = json.loads(self.rfile.read(int(lunghezza)) or b"{}")
        except ValueError:
            dati = None
        if not isinstance(dati, dict):
            raise Rifiuto(tr("Richiesta non valida."))
        with impostazioni.solo_qui(menu.opzioni(dati.get("opzioni"))):
            self._esegui(urlsplit(self.path).path, dati)

    def _esegui(self, via: str, dati: dict):
        """Un'azione della pagina, con le opzioni scelte lì."""
        if via == "/api/analisi":
            self._json(servizio.avvia_analisi(dati.get("gioco"), dati.get("params")))
        elif via == "/api/replay":
            self._json(servizio.avvia_replay(dati.get("analisi"), dati.get("tipo"), dati.get("area")))
        elif via == "/api/mazzo":
            self._json(servizio.salva_mazzo(dati.get("analisi"), dati.get("tipo")))
        elif via == "/api/mano":
            self._json(servizio.gioca_a_mano(dati))
        elif via == "/api/mano/azione":
            self._json(mano.azione(dati))
        elif via == "/api/mano/salva":
            self._json(mano.salva(dati))
        elif via in _ARCHIVIO:
            self._json(_ARCHIVIO[via](dati))
        elif via == "/api/wizard/apri":
            self._json(servizio.wizard_apri(dati))
        elif via == "/api/wizard/genera":
            self._json(servizio.wizard_genera(dati))
        elif via == "/api/wizard/prova":
            self._json(servizio.wizard_prova(dati))
        elif via == "/api/wizard/tavolo":
            self._json(servizio.wizard_tavolo(dati))
        elif via == "/api/wizard/pulsante":
            self._json(wizard.pulsante(dati))
        elif via == "/api/wizard/predefinito":
            self._json(wizard.predefinito(dati))
        elif via == "/api/wizard/esporta":
            self._json(wizard.esporta(dati))
        elif via == "/api/wizard/importa":
            self._json(wizard.importa(dati))
        elif via == "/api/ferma":
            servizio.lavoro(dati.get("id")).ferma()
            self._json({})
        elif via == "/api/spegni":
            self._json({})
            threading.Thread(target=self.server.shutdown).start()
        else:
            raise Rifiuto(tr("Non trovato."), 404)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # su Windows «riusare» l'indirizzo vorrebbe dire dividerlo con un altro programma
    allow_reuse_address = sys.platform != "win32"


def _gia_attivo(porta: int) -> bool:
    """Sulla porta risponde già una versione web dell'Analizzatore."""
    try:
        with urllib.request.urlopen(f"http://{INDIRIZZO}:{porta}/api/stato", timeout=2) as r:
            return json.load(r).get("applicazione") == info_app.NOME
    except (OSError, ValueError, AttributeError):
        return False


def _di(testo: str):
    if sys.stdout is not None:          # con pythonw non c'è un terminale
        print(testo, flush=True)


def main(argomenti=None) -> int:
    p = argparse.ArgumentParser(prog="python -m web", description="Versione web dell'Analizzatore "
                                "Solitari, solo per questo computer")
    p.add_argument("--porta", type=int, default=PORTA, help=f"porta da usare (predefinita {PORTA})")
    p.add_argument("--senza-browser", action="store_true", help="non aprire il browser")
    scelte = p.parse_args(argomenti)
    try:
        server = Server((INDIRIZZO, scelte.porta), Richiesta)
    except OSError:
        if _gia_attivo(scelte.porta):
            indirizzo = f"http://{INDIRIZZO}:{scelte.porta}/"
            _di(f"La versione web è già attiva: {indirizzo}")
            if not scelte.senza_browser:
                webbrowser.open(indirizzo)
            return 0
        server = Server((INDIRIZZO, 0), Richiesta)      # porta occupata da altro: una libera
    indirizzo = f"http://{INDIRIZZO}:{server.server_address[1]}/"
    _di(f"Versione web: {indirizzo}\nPer spegnerla premi Ctrl+C qui, o «Spegni» nella pagina.")
    # i giochi si caricano subito, così la prima pagina li trova pronti
    threading.Thread(target=servizio.catalogo.moduli, daemon=True).start()
    if not scelte.senza_browser:
        threading.Timer(0.3, webbrowser.open, (indirizzo,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servizio.chiudi_tutto()
        server.server_close()
    _di("Versione web spenta.")
    return 0
