"""
tools/crea_sito.py
==================
La versione web senza server: una cartella di file che si può mettere su GitHub Pages. I giochi
girano nel browser di chi la visita, con Pyodide (Python nel browser)::

    .venv/bin/python -m tools.crea_sito [--prova [porta]]

Il risultato va in ``distribuzione/sito/`` (non in git); con ``--prova`` lo si apre in locale.
Dentro ci sono solo i file scritti qui sotto: programma senza interfaccia Qt, giochi forniti,
carte, database dei solitari (:func:`_solitari`), documentazione, pagina. In cima c'è la home page
(:func:`_home`), l'applicazione sta in ``app/``. Dei dati dell'utente niente: elenco e schede si
preparano con una cartella dei dati vuota.
"""
import argparse
import ast
import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import info_app, lingua  # noqa: E402

DESTINAZIONE = os.path.join(ROOT, "distribuzione", "sito")
STATICO = os.path.join(ROOT, "web", "statico")
#: cartelle del programma che servono nel browser (i file che importano Qt in testa si saltano)
PACCHETTI = ("core", "ui", "web")
#: file del programma che nel browser non servono
INUTILI = {"web/server.py", "web/__main__.py"}
#: gli strumenti che la pagina usa: Database Solitari e confronto dei motori
STRUMENTI = ("tools/__init__.py", "tools/database_giochi.py", "tools/confronta_bt.py")


def _in_git(*percorsi) -> list[str]:
    """I file che stanno in git: niente prove né file personali."""
    r = subprocess.run(["git", "ls-files", "-z", "--",
                        *percorsi], cwd=ROOT, check=True, capture_output=True, text=True)
    return [f for f in r.stdout.split("\0") if f and os.path.exists(os.path.join(ROOT, f))]


def _senza_qt(file: str) -> bool:
    """Il file si importa senza PyQt6 (conta solo quello che importa in testa)."""
    with open(os.path.join(ROOT, file), encoding="utf-8") as f:
        albero = ast.parse(f.read())
    nomi = [n for nodo in albero.body if isinstance(nodo, (ast.Import, ast.ImportFrom))
            for n in ([nodo.module or ""] if isinstance(nodo, ast.ImportFrom) else [a.name for a in nodo.names])]
    return not any(n.split(".")[0] == "PyQt6" for n in nomi)


def _programma(destinazione: str):
    """Il codice che il Python del browser scompatta all'avvio."""
    file = [f for f in _in_git(*PACCHETTI) if f.endswith(".py") and f not in INUTILI and _senza_qt(f)]
    file += [f for f in ("giochi/__init__.py", "giochi/costanti.py") if os.path.exists(os.path.join(ROOT, f))]
    file += STRUMENTI
    file += [f for f in _in_git("lingue") if f.endswith(".json") and "guida_" not in f]
    with zipfile.ZipFile(destinazione, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(file):
            z.write(os.path.join(ROOT, f), f)
        z.writestr("giochi_del_sito.json", json.dumps(_giochi()))


def _giochi() -> list[str]:
    """I nomi dei file dei giochi forniti."""
    return [os.path.basename(f)[:-3] for f in _in_git("giochi")
            if f.endswith(".py") and os.path.basename(f) not in ("__init__.py", "costanti.py")]


def _solitari(destinazione: str):
    """Il database dei solitari per i visitatori: elenco, descrizioni e analisi. Restano fuori i
    testi delle regole presi da libri e siti (di quelli c'è solo la riga con la fonte), le
    valutazioni sul wizard e i giochi eliminati o archiviati."""
    from tools import database_giochi as dbg
    fornita = os.path.join(ROOT, "database_giochi")
    with tempfile.TemporaryDirectory() as d, zipfile.ZipFile(destinazione, "w", zipfile.ZIP_DEFLATED) as z:
        copia = os.path.join(d, "solitari.db")
        origine, db = sqlite3.connect(f"file:{fornita}/solitari.db?mode=ro", uri=True), sqlite3.connect(copia)
        origine.backup(db)
        origine.close()
        db.execute("UPDATE giochi SET prompt_wizard = '', analisi_wizard = '', analisi_wizard_il = '', errore = ''")
        for tabella in ("eliminati", "archiviati"):
            db.execute(f"DELETE FROM {tabella}")
        db.commit()
        db.execute("VACUUM")
        righe = db.execute("SELECT nome, pagina, file_analisi FROM giochi").fetchall()
        db.close()
        z.write(copia, "database_giochi/solitari.db")
        for f in sorted({f for _, _, f in righe if f}):
            z.write(os.path.join(ROOT, f), f)
        for nome, pagina, _ in righe:
            if pagina.startswith("file:"):
                z.writestr(pagina[5:], dbg.testo_da_distribuire(pagina))
        z.writestr("database_giochi/" + dbg.PRESENTI, dbg._giochi_presenti())
        z.write(os.path.join(ROOT, "docs", "formato_analisi_gioco.md"), "docs/formato_analisi_gioco.md")


def _dati(cartella: str):
    """Elenco dei giochi, schede, menu, mazzi di carte e voci del wizard, in una cartella per lingua
    (gira con una cartella dei dati vuota)."""
    from core import impostazioni
    from core.lingua import tr
    from web import menu, servizio, wizard

    def scrivi(nome, dati):
        with open(os.path.join(cartella, nome), "w", encoding="utf-8") as f:
            json.dump(dati, f, ensure_ascii=False, separators=(",", ":"), default=str)

    for codice in lingua.LINGUE:
        os.makedirs(os.path.join(cartella, codice, "schede"))
        with impostazioni.solo_qui({"lingua": codice}):
            elenco = servizio.elenco_giochi()
            if elenco["errori"]:
                raise SystemExit("Giochi che non si caricano:\n" + "\n".join(elenco["errori"]))
            elenco["modalita"] = tr("prova nel browser")
            scrivi(f"{codice}/giochi.json", elenco)
            scrivi(f"{codice}/mazzi.json", servizio.elenco_mazzi())
            scrivi(f"{codice}/wizard.json", wizard.vocabolario())
            voci = menu.menu()
            del voci["dati"]                # una cartella di questo computer
            scrivi(f"{codice}/menu.json", voci)
            for g in elenco["giochi"]:
                scrivi(f"{codice}/schede/{g['file']}.json", servizio.scheda_gioco(g["file"]))
    with open(os.path.join(os.path.dirname(cartella), "tema.css"), "w", encoding="utf-8") as f:
        f.write(servizio.tema_css())
    _solitari(os.path.join(os.path.dirname(cartella), "solitari.zip"))


def _nella_lingua(pagina: str) -> str:
    """La home page nella lingua in uso: ogni pezzo di testo fra due tag e gli attributi che si leggono."""
    def attributo(m):
        return f'{m[1]}="{html.escape(lingua.tr(m[2]))}"' if m[2] else m[0]

    pezzi = re.split(r"(<style.*?</style>|<[^>]*>)", pagina, flags=re.S)
    for k, pezzo in enumerate(pezzi):
        if k % 2:
            pezzi[k] = re.sub(r'\b(alt|aria-label|content)="([^"]*)"', attributo, pezzo)
        elif pezzo.strip():
            pezzi[k] = pezzo.replace(pezzo.strip(), lingua.tr(" ".join(pezzo.split())))
    return "".join(pezzi)


#: chi arriva da fuori con il browser in un'altra lingua va alla pagina inglese; da lì il collegamento
#: «Italiano» (stesso sito) riporta qui e ci resta
_SCEGLI_LINGUA = ('<script>if (!document.referrer.startsWith(location.origin + "/") && location.protocol !== "file:" '
                  '&& !/^it\\b/i.test(navigator.language || "it")) location.replace("en/" + location.hash);</script>')


def _home(cartella: str):
    """La home page (web/home/index.html), in cima al sito in italiano e in una cartella per ogni
    altra lingua: numero dei giochi, versione e pulsanti per scaricare."""
    from core import impostazioni
    with open(os.path.join(ROOT, "web", "home", "index.html"), encoding="utf-8") as f:
        originale = f.read()
    for codice in lingua.LINGUE:
        in_cima = codice == lingua.ORIGINALE
        with impostazioni.solo_qui({"lingua": codice}):
            pagina = originale if in_cima else _nella_lingua(originale)
            if info_app.SCARICA:
                tasto = f'<a class="apri" href="{html.escape(info_app.SCARICA)}">{lingua.tr("Scarica")}</a>'
            else:                       # la pagina da cui scaricare non c'è ancora
                tasto = f'<span class="presto">{lingua.tr("Disponibile a breve")}</span>'
        altre = "".join(f'<a href="{"./" if in_cima else "../"}{"" if c == lingua.ORIGINALE else c + "/"}" lang="{c}" hreflang="{c}">{nome}</a>'
                        for c, nome in lingua.LINGUE.items() if c != codice)
        for segno, testo in {"@GIOCHI@": str(len(_giochi())), "@VERSIONE@": info_app.VERSIONE,
                             "@ANNO@": info_app.ANNO, "@AUTORE@": info_app.AUTORE,
                             "@LINGUA@": codice, "@ALTRE_LINGUE@": altre,
                             "@SCEGLI_LINGUA@": _SCEGLI_LINGUA if in_cima else "",
                             "@SCARICA_WINDOWS@": tasto, "@SCARICA_LINUX@": tasto,
                             "@SCARICA_APPIMAGE@": tasto, "@SCARICA_MAC@": tasto}.items():
            if segno not in pagina:
                raise SystemExit(f"Nella home page ({codice}) manca {segno}.")
            pagina = pagina.replace(segno, testo)
        if not in_cima:                 # app/ e immagini/ sono una cartella più su
            pagina = pagina.replace('<html lang="it">', f'<html lang="{codice}">')
            pagina = pagina.replace('href="app/guida/', f'href="app/guida/{codice}/')
            pagina = re.sub(r'src="immagini/([\w-]+)\.png"', rf'src="immagini/\1.{codice}.png"', pagina)
            pagina = re.sub(r'\b(src|href)="(?=app/|immagini/)', r'\1="../', pagina)
            os.makedirs(os.path.join(cartella, codice))
        with open(os.path.join(cartella, "" if in_cima else codice, "index.html"), "w", encoding="utf-8") as f:
            f.write(pagina)
    immagini = os.path.join(cartella, "immagini")
    os.makedirs(immagini)
    for nome in sorted(set(re.findall(r'src="immagini/([\w.]+)"', originale))):
        for codice in lingua.LINGUE:        # le schermate le fa tools.schermate
            sua = nome if codice == lingua.ORIGINALE else nome.replace(".png", f".{codice}.png")
            shutil.copy(os.path.join(ROOT, "docs", "source", "_static", "schermate", sua), immagini)


def crea(guida: bool = True) -> str:
    """Prepara il sito in una cartella nuova e poi la mette al posto della vecchia: la home page in
    cima, l'applicazione in «app/»."""
    nuovo = DESTINAZIONE + ".nuovo"
    shutil.rmtree(nuovo, ignore_errors=True)
    lavoro = os.path.join(nuovo, "app")
    os.makedirs(os.path.join(lavoro, "dati"))
    shutil.copytree(os.path.join(STATICO, "browser"), os.path.join(lavoro, "browser"))
    for nome in ("app.js", "mano.js", "wizard.js", "designer.js", "palette.js", "miei_giochi.js", "lingua.js", "tema.js",
                 "menu.js", "archivio.js", "piani.js", "confronto.js", "solitari.js", "scrivi.js", "stile.css"):
        shutil.copy(os.path.join(STATICO, nome), lavoro)
    with open(os.path.join(STATICO, "index.html"), encoding="utf-8") as f:
        pagina = f.read()
    segno = '<script src="app.js"></script>'
    if segno not in pagina:
        raise SystemExit("index.html è cambiata: non trovo dove mettere ponte.js.")
    with open(os.path.join(lavoro, "index.html"), "w", encoding="utf-8") as f:
        f.write(pagina.replace(segno, '<script src="browser/ponte.js"></script>\n' + segno))
    shutil.copy(os.path.join(ROOT, "ui", "icona.png"), lavoro)
    for nome in ("LICENSE", "THIRD_PARTY.md"):
        shutil.copy(os.path.join(ROOT, nome), lavoro)
    for codice in lingua.LINGUE:
        if codice != lingua.ORIGINALE:
            with open(os.path.join(lavoro, f"testi.{codice}.js"), "w", encoding="utf-8") as f:
                f.write(lingua.per_la_pagina(codice))
    for f in _in_git("ui/carte"):
        parti = f.split("/")
        if len(parti) == 4 and parti[3].endswith(".png"):
            os.makedirs(os.path.join(lavoro, "carte", parti[2]), exist_ok=True)
            shutil.copy(os.path.join(ROOT, f), os.path.join(lavoro, "carte", parti[2]))
    os.makedirs(os.path.join(lavoro, "giochi"))
    for nome in _giochi():
        shutil.copy(os.path.join(ROOT, "giochi", nome + ".py"), os.path.join(lavoro, "giochi"))
    open(os.path.join(nuovo, ".nojekyll"), "w").close()        # GitHub Pages: file così come sono
    with tempfile.TemporaryDirectory() as vuota:
        subprocess.run([sys.executable, "-m", "tools.crea_sito", "--dati", os.path.join(lavoro, "dati")],
                       cwd=ROOT, check=True, env={**os.environ, "SOLITARI_DATI": vuota})
    _programma(os.path.join(lavoro, "programma.zip"))
    if guida:
        from tools.crea_portatile import genera_guida
        shutil.move(genera_guida(), os.path.join(lavoro, "guida"))
    _home(nuovo)
    shutil.rmtree(DESTINAZIONE, ignore_errors=True)
    os.rename(nuovo, DESTINAZIONE)
    return DESTINAZIONE


def prova(porta: int):
    """Serve la cartella a questo computer, come farebbe GitHub Pages."""
    import functools
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    class Silenzioso(SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass

    print(f"Sito di prova: http://127.0.0.1:{porta}/  (Ctrl+C per chiudere)", flush=True)
    server = ThreadingHTTPServer(("127.0.0.1", porta), functools.partial(Silenzioso, directory=DESTINAZIONE))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools.crea_sito", description=__doc__.split("\n\n")[0])
    p.add_argument("--prova", nargs="?", type=int, const=8422, metavar="PORTA",
                   help="dopo averlo creato, lo apre in locale (porta predefinita 8422)")
    p.add_argument("--senza-guida", action="store_true", help="non rigenera la documentazione (prove veloci)")
    p.add_argument("--dati", help=argparse.SUPPRESS)        # uso interno: vedi crea()
    scelte = p.parse_args(argv)
    if scelte.dati:
        _dati(scelte.dati)
        return 0
    cartella = crea(not scelte.senza_guida)
    peso = sum(os.path.getsize(os.path.join(a, f)) for a, _, ff in os.walk(cartella) for f in ff)
    print(f"Sito pronto in {cartella} ({peso / 1e6:.1f} MB)")
    if scelte.prova:
        prova(scelte.prova)
    return 0


if __name__ == "__main__":
    sys.exit(main())
