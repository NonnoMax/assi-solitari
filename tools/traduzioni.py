"""
tools/traduzioni.py
===================
Controlla e aggiorna i file delle traduzioni (``lingue/<codice>.json`` e, per le descrizioni dei giochi,
``lingue/descrizioni_<codice>.json``; vedi ``core/lingua.py``)::

    .venv/bin/python -m tools.traduzioni [controlla]     # testi senza traduzione, voci in più, errori
    .venv/bin/python -m tools.traduzioni aggiorna        # aggiunge al file le voci nuove, vuote
    .venv/bin/python -m tools.traduzioni da-segnare [file…]   # testi mostrati ma non ancora dentro tr()

Legge i testi dal codice senza eseguirlo: ``tr``, ``trn`` e ``testi`` nei file Python, ``tr`` e ``trn``
nei file JavaScript, i testi di ``web/statico/index.html`` e della home page. ``da-segnare`` è una ricerca approssimata:
serve a sapere quanto manca, file per file. ``controlla`` esce con 1 se c'è un errore.
"""
import argparse
import ast
import glob
import json
import os
import re
import string
import sys
from collections import Counter
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import lingua  # noqa: E402

PAGINA = "web/statico/index.html"
HOME = "web/home/index.html"
#: attributi di HTML che si leggono (gli stessi di web/statico/lingua.js)
_ATTRIBUTI = ("title", "aria-label", "placeholder", "alt")
#: funzioni e metodi di Qt il cui testo si vede: per «da-segnare»
_MOSTRANO = {"QLabel", "QPushButton", "QCheckBox", "QRadioButton", "QGroupBox", "QAction", "setText", "setToolTip",
             "setWindowTitle", "setPlaceholderText", "setTitle", "addMenu", "addAction", "addTab", "addRow",
             "information", "warning", "critical", "question", "setHtml", "addItem", "addItems",
             "setHorizontalHeaderLabels", "setInformativeText", "addButton", "getText", "getItem", "Rifiuto"}


def _file(*schemi: str) -> list[str]:
    trovati = {os.path.relpath(f, ROOT) for s in schemi for f in glob.glob(os.path.join(ROOT, s), recursive=True)}
    return sorted(f for f in trovati if "__pycache__" not in f)


def _python() -> list[str]:
    return _file("main.py", "core/**/*.py", "ui/**/*.py", "web/**/*.py", "tools/**/*.py",
                 "giochi/[!_]*.py")


def _leggi(file: str) -> str:
    with open(os.path.join(ROOT, file), encoding="utf-8") as f:
        return f.read()


def _nome(chiamata: ast.Call) -> str:
    f = chiamata.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _stringa(nodo) -> str | None:
    return nodo.value if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str) else None


def _parole(testo: str) -> bool:
    """Non è un codice (``BG``) né solo segni, numeri o un formato (``{:.1f}%``)."""
    return bool(re.search(r"[^\W\d_]{2}", re.sub(r"\{[^}]*\}", "", testo))) and not re.fullmatch(r"[A-Z0-9_]+", testo)


def _tabella(nodo) -> list[str]:
    """I testi di una tabella segnata con ``testi``: chiavi dei dizionari escluse."""
    if isinstance(nodo, ast.Dict):
        return [t for v in nodo.values for t in _tabella(v)]
    if isinstance(nodo, (ast.Tuple, ast.List)):
        return [t for v in nodo.elts for t in _tabella(v)]
    t = _stringa(nodo)
    return [t] if t and _parole(t) else []


def _da_python(file: str, trovati: dict, errori: list):
    for nodo in ast.walk(ast.parse(_leggi(file))):
        if not isinstance(nodo, ast.Call) or not isinstance(nodo.func, ast.Name) or not nodo.args:
            continue
        dove, nome = f"{file}:{nodo.lineno}", nodo.func.id
        if nome == "testi":
            for t in _tabella(nodo.args[0]):
                trovati.setdefault(t, []).append(dove)
        elif nome == "testi_html" and _stringa(nodo.args[0]):
            for t, da_tradurre in lingua.pezzi_html(_stringa(nodo.args[0])):
                if da_tradurre:
                    trovati.setdefault(t, []).append(dove)
        elif nome in ("tr", "trn"):
            contesto = next((_stringa(k.value) or "" for k in nodo.keywords if k.arg == "contesto"), "")
            for a in nodo.args[:1 if nome == "tr" else 2]:
                t = _stringa(a)
                if t is not None:
                    trovati.setdefault(lingua.chiave(t, contesto), []).append(dove)
                elif isinstance(a, ast.JoinedStr):
                    errori.append(f"{dove}: {nome}() con una f-string: usa i nomi fra graffe")


_STRINGA_JS = r'"(?:[^"\\\n]|\\.)*"|`(?:[^`\\]|\\.)*`'
_TR_JS = re.compile(rf"\btr\(\s*({_STRINGA_JS})")
_TRN_JS = re.compile(rf"\btrn\(\s*({_STRINGA_JS})\s*,\s*({_STRINGA_JS})")


#: quanti(n, "gioco", "giochi") di web/statico/app.js traduce le due parole
_QUANTI_JS = re.compile(rf"\bquanti\([^;\"`]*,\s*({_STRINGA_JS})\s*,\s*({_STRINGA_JS})\)")


def _da_js(file: str, trovati: dict, errori: list):
    testo = re.sub(r"^\s*//.*$", "", _leggi(file), flags=re.M)      # le righe restano al loro posto
    for m in [*_TR_JS.finditer(testo), *_TRN_JS.finditer(testo), *_QUANTI_JS.finditer(testo)]:
        dove = f"{file}:{testo.count(chr(10), 0, m.start()) + 1}"
        for s in m.groups():
            if s[0] == "`":
                errori.append(f"{dove}: tr() con una stringa fra apici inversi: usa i nomi fra graffe")
            else:
                trovati.setdefault(json.loads(s), []).append(dove)


class _Pagina(HTMLParser):
    """I testi di una pagina, divisi come fa ``traduciPagina`` (web/statico/lingua.js)."""
    _SENZA_FINE = {"input", "br", "hr", "img", "link", "meta"}

    def __init__(self, testo: str):
        super().__init__(convert_charrefs=False)
        self.trovati: list[tuple[str, int]] = []
        self._pila: list[str] = []
        self._intero: list | None = None       # dentro data-testo: [livello, riga, pezzi]
        self._pezzo = ""
        self.feed(testo)
        self.close()

    def _aggiungi(self, testo: str, riga: int):
        testo = re.sub(r"\s+", " ", testo).strip()
        if _parole(re.sub(r"@\w+@", "", testo)):              # segni come @VERSIONE@: li riempie crea_sito
            self.trovati.append((testo, riga))

    def _chiudi_pezzo(self):
        import html
        self._aggiungi(html.unescape(self._pezzo), self.getpos()[0])
        self._pezzo = ""

    def handle_starttag(self, tag, attrs):
        if self._intero:
            self._intero[2].append(self.get_starttag_text())
        else:
            self._chiudi_pezzo()
        for nome, valore in attrs:
            if valore and (nome in _ATTRIBUTI or nome == "content" and ("name", "description") in attrs):
                self._aggiungi(valore, self.getpos()[0])
        if tag in self._SENZA_FINE:
            return
        self._pila.append(tag)
        if not self._intero and "data-testo" in dict(attrs):
            self._intero = [len(self._pila), self.getpos()[0], []]

    def handle_endtag(self, tag):
        if self._intero and len(self._pila) == self._intero[0]:
            self._aggiungi("".join(self._intero[2]), self._intero[1])
            self._intero = None
        elif self._intero:
            self._intero[2].append(f"</{tag}>")
        else:
            self._chiudi_pezzo()
        if self._pila:
            self._pila.pop()

    def handle_data(self, dati):
        if self._intero:
            self._intero[2].append(dati)
        elif not self._pila or self._pila[-1] not in ("script", "style"):
            self._pezzo += dati

    def handle_entityref(self, nome):
        self.handle_data(f"&{nome};")

    def handle_charref(self, nome):
        self.handle_data(f"&#{nome};")


def _da_giochi(trovati: dict):
    """I nomi che i giochi danno a parametri, scelte, zone del tavolo, assi del grafico e vittoria
    (mostrati con ``tr(…)`` di un valore) e i nomi dei semi."""
    for f in _file("giochi/*.py"):
        for nodo in ast.walk(ast.parse(_leggi(f))):
            testi = []
            if isinstance(nodo, ast.Dict):
                voci = {_stringa(k): v for k, v in zip(nodo.keys, nodo.values)}
                if {"chiave", "tipo"} <= set(voci):
                    testi = [_stringa(voci.get("etichetta")), *_tabella(voci.get("opzioni"))]
                elif {"tipo", "label"} <= set(voci):            # i contatori disegnati sul tavolo
                    testi = [_stringa(voci["label"])]
                elif {"nome", "tipo", "etichetta"} <= set(voci):
                    testi = [_stringa(voci["etichetta"])]
            elif isinstance(nodo, ast.Call) and _nome(nodo) in ("target_valore", "istogramma"):
                testi = [_stringa(a) for a in nodo.args]
            elif isinstance(nodo, ast.Assign) and getattr(nodo.targets[0], "id", "") == "NOME_SEME":
                testi = _tabella(nodo.value)
            for t in testi:
                if t and _parole(t):
                    trovati.setdefault(t, []).append(f"{f}:{nodo.lineno}")


def _da_vocabolario(trovati: dict):
    """Le spiegazioni delle voci del wizard, che stanno nei commenti e nelle docstring del codice."""
    from ui import analisi_gioco, dsl_costruzione, dsl_vincoli, glossario_mosse
    for campo, voci in analisi_gioco.vocabolario().items():
        for _voce, spiegazione, _generato in voci:
            if spiegazione and _parole(spiegazione):
                trovati.setdefault(spiegazione, []).append(f"vocabolario:{campo}")
    for modulo in (dsl_costruzione, dsl_vincoli):
        for t in glossario_mosse.voci_docstring(modulo.__doc__):
            trovati.setdefault(t, []).append(modulo.__name__)


def raccogli() -> tuple[dict[str, list[str]], list[str]]:
    """({testo: [dove compare]}, errori nel codice)."""
    trovati, errori = {}, []
    for f in _python():
        _da_python(f, trovati, errori)
    for f in _file("web/statico/**/*.js"):
        _da_js(f, trovati, errori)
    _da_giochi(trovati)
    _da_vocabolario(trovati)
    for file in (PAGINA, HOME):
        for testo, riga in _Pagina(_leggi(file)).trovati:
            trovati.setdefault(testo, []).append(f"{file}:{riga}")
    return trovati, errori


def raccogli_descrizioni() -> dict[str, list[str]]:
    """{riga: [giochi]} delle descrizioni dei giochi forniti."""
    from core import descrizione
    from tools.descrizioni import _descrizione_letta
    trovate = {}
    for file in _file("giochi/[!_]*.py"):
        for riga in (descrizione.leggi(_descrizione_letta(_leggi(file))) or {}).values():
            trovate.setdefault(riga, []).append(file)
    return trovate


#: celle e titoli della pagina del formato che sono solo parole del wizard: non si traducono
_SOLO_CODICE = re.compile(r"`[^`]+`(?:, `[^`]+`)*|[a-z]+\.[a-z]+")


def raccogli_guida() -> dict[str, list[str]] | None:
    """{testo: [pagine]} della guida (docs/source), come la divide Sphinx; None se Sphinx non c'è."""
    import importlib.util
    import subprocess
    import tempfile
    if not importlib.util.find_spec("sphinx"):
        return None
    from babel.messages.pofile import read_po
    with tempfile.TemporaryDirectory() as uscita:
        subprocess.run([sys.executable, "-m", "sphinx", "-b", "gettext", "-Q", "-D", "locale_dirs=", "-d", os.path.join(uscita, "d"),
                        os.path.join(ROOT, "docs", "source"), uscita], check=True,
                       env={**os.environ, "GUIDA_LINGUA": "en"})
        with open(os.path.join(uscita, "guida.pot"), "rb") as f:
            return {m.id: [f"{os.path.basename(p)}:{r}" for p, r in m.locations] for m in read_po(f)
                    if m.id and not _SOLO_CODICE.fullmatch(m.id)}


#: nella guida devono restare uguali: collegamenti, codice e indirizzi (non i tasti, come Canc)
_SEGNI_GUIDA = re.compile(r":(?:doc|ref):`[^`]+`|``(?!Canc``|Del``)[^`]+``|<https?[^>]+>|\*\*")


def _numeri(testo: str) -> Counter:
    """I numeri di una riga; «di 3 in 3» in inglese è «by 3s», quindi il secondo non conta."""
    return Counter(re.findall(r"\d+", re.sub(r"\bdi (\d+) in \1\b", r"di \1", testo)))


def _nomi(testo: str) -> set[str]:
    try:
        return {n for _, n, _, _ in string.Formatter().parse(testo) if n}
    except ValueError:
        return {"graffe non chiuse"}


def _scritte(file: str) -> dict:
    try:
        with open(file, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


#: solo i tag HTML veri: «<regola>» in una spiegazione è un segnaposto per chi legge, e si traduce
_TAG = re.compile(r"</?(?:a|b|br|code|div|h[1-6]|hr|i|img|li|ol|p|pre|span|table|td|th|tr|u|ul)\b")


def controlla(codice: str, tutto: bool = False) -> bool:
    """Scrive che cosa manca in una lingua; False se c'è un errore."""
    trovati, errori = raccogli()
    scritte = _scritte(lingua.file_lingua(codice))
    for testo, t in scritte.items():
        originale = testo.split("¦")[0]
        if not t:
            continue
        if _nomi(t) != _nomi(originale):
            errori.append(f"nomi fra graffe diversi: {originale!r} → {t!r}")
        if Counter(_TAG.findall(t)) != Counter(_TAG.findall(originale)):
            errori.append(f"tag diversi: {originale!r} → {t!r}")
    _elenca(f"{lingua.LINGUE[codice]}, testi", trovati, scritte, tutto)
    righe, scritte = raccogli_descrizioni(), _scritte(lingua.file_descrizioni(codice))
    errori += [f"numeri diversi: {r!r} → {t!r}" for r, t in scritte.items() if t and _numeri(r) != _numeri(t)]
    _elenca(f"{lingua.LINGUE[codice]}, righe delle descrizioni dei giochi", righe, scritte, tutto)
    guida, scritte = raccogli_guida(), _scritte(lingua.file_guida(codice))
    if guida is None:
        print("La guida non si controlla: manca Sphinx.")
    else:
        errori += [f"segni diversi nella guida: {o[:90]!r} → {t[:90]!r}" for o, t in scritte.items()
                   if t and Counter(_SEGNI_GUIDA.findall(o)) != Counter(_SEGNI_GUIDA.findall(t))]
        _elenca(f"{lingua.LINGUE[codice]}, guida", guida, scritte, tutto)
    if errori:
        print(f"\nErrori: {len(errori)}")
        print("\n".join("  " + e for e in errori))
    return not errori


def _elenca(nome: str, trovati: dict, scritte: dict, tutto: bool):
    """Quanti testi sono tradotti, quali mancano e quali non servono più."""
    mancano = [t for t in trovati if not scritte.get(t)]
    in_piu = [t for t in scritte if t not in trovati]
    print(f"{nome}: {len(trovati) - len(mancano)} tradotti su {len(trovati)}")
    for titolo, elenco in (("Senza traduzione", mancano), ("Non più nel codice", in_piu)):
        if elenco:
            print(f"\n{titolo}: {len(elenco)}")
            for t in elenco if tutto else elenco[:40]:
                print(f"  {(trovati.get(t) or [''])[0]}  {t!r}")
            if not tutto and len(elenco) > 40:
                print("  … (con --tutto l'elenco completo)")


def aggiorna(codice: str):
    """Aggiunge ai file le voci nuove, vuote, in ordine alfabetico. Quelle non più usate restano."""
    os.makedirs(lingua.CARTELLA, exist_ok=True)
    for file, trovati in ((lingua.file_lingua(codice), raccogli()[0]),
                          (lingua.file_descrizioni(codice), raccogli_descrizioni()),
                          (lingua.file_guida(codice), raccogli_guida() or {})):
        voci = {**dict.fromkeys(trovati, ""), **_scritte(file)}
        with open(file, "w", encoding="utf-8") as f:
            json.dump(dict(sorted(voci.items(), key=lambda v: (v[0].casefold(), v[0]))), f, ensure_ascii=False, indent=1)
            f.write("\n")
        print(f"{file}: {len(voci)} voci, {sum(not v for v in voci.values())} da tradurre")


def da_segnare(file: list[str]):
    """I testi che finiscono in una finestra o in una risposta della pagina senza passare da tr()."""
    totale = 0
    for f in file or [x for x in _python() if x.startswith(("main", "ui/", "web/"))]:
        righe = []
        for nodo in ast.walk(ast.parse(_leggi(f))):
            if isinstance(nodo, ast.Call) and _nome(nodo) in _MOSTRANO:
                for a in nodo.args:
                    for n in ([a] if not isinstance(a, (ast.List, ast.Tuple)) else a.elts):
                        t = _stringa(n) or ("".join(_stringa(p) or "{}" for p in n.values)
                                            if isinstance(n, ast.JoinedStr) else "")
                        if _parole(t.replace("{}", "")):
                            righe.append((nodo.lineno, t))
        if righe:
            totale += len(righe)
            print(f"{len(righe):5}  {f}")
            if file:
                print("\n".join(f"       {n}: {t[:110]!r}" for n, t in sorted(righe)))
    print(f"{totale:5}  in tutto (Python; ricerca approssimata)")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools.traduzioni", description=__doc__.split("::")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("comando", nargs="?", default="controlla", choices=("controlla", "aggiorna", "da-segnare"))
    p.add_argument("file", nargs="*", help="solo questi file, con l'elenco dei testi (da-segnare)")
    p.add_argument("--tutto", action="store_true", help="elenchi completi")
    scelte = p.parse_args(argv)
    if scelte.comando == "da-segnare":
        da_segnare(scelte.file)
        return 0
    a_posto = True
    for codice in lingua.LINGUE:
        if codice != lingua.ORIGINALE:
            if scelte.comando == "aggiorna":
                aggiorna(codice)
            else:
                a_posto &= controlla(codice, scelte.tutto)
    return 0 if a_posto else 1


if __name__ == "__main__":
    sys.exit(main())
