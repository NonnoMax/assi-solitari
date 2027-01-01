"""
core/lingua.py
==============
Le lingue del programma: un meccanismo solo per l'applicazione, il sito locale e il sito.

Nel codice i testi restano in italiano, dentro :func:`tr`; la traduzione si cerca in
``lingue/<codice>.json``, un elenco «testo italiano → testo tradotto». Un testo senza
traduzione si vede in italiano. I valori si mettono con un nome fra graffe, mai con una
f-string: la traduzione li può spostare::

    tr("Partite vinte: {n}", n=vinte)
    trn("{n} gioco", "{n} giochi", quanti)
    tr("Salva", contesto="sport")       # la stessa parola italiana con due traduzioni

Le tabelle di testi scritte in testa a un modulo si segnano con :func:`testi` e si traducono quando
si mostrano, con :func:`traduci`: all'import la lingua della pagina web non si conosce ancora.

La lingua è quella delle Opzioni (finché non si sceglie, quella del computer: :func:`del_computer`), letta
una volta sola (nell'applicazione cambia al riavvio); nelle
richieste della pagina web è quella scelta lì (``core/impostazioni.py::solo_qui``). I testi ancora da
tradurre li elenca ``python -m tools.traduzioni``.
"""
import json
import os
import re

from core import percorsi

#: codice → nome della lingua, come si mostra nel menu
LINGUE = {"it": "Italiano", "en": "English"}
#: la lingua in cui sono scritti i testi nel codice
ORIGINALE = "it"

CARTELLA = os.path.join(percorsi.PROGRAMMA, "lingue")

_testi: dict[str, dict] = {}        # codice → traduzioni già lette
_descrizioni: dict[str, dict] = {}  # codice → righe delle descrizioni dei giochi già lette
_originali: dict[str, dict] = {}    # codice → «traduzione → testo italiano»
_dell_applicazione: str | None = None


def del_computer() -> str:
    """La lingua di partenza, finché non se ne sceglie una nelle Opzioni: l'italiano se il computer è
    in italiano o non dice in che lingua è, altrimenti l'inglese."""
    if os.name == "nt":
        import ctypes
        italiano = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x10
        return ORIGINALE if italiano else "en"
    scritta = next((v for v in map(os.environ.get, ("LC_ALL", "LC_MESSAGES", "LANG")) if v), "")
    codice = re.split(r"[_.@]", scritta)[0].lower()
    return ORIGINALE if codice in ("", "c", "posix", ORIGINALE) else "en"


def corrente() -> str:
    """Il codice della lingua in uso."""
    from core import impostazioni       # qui: impostazioni ha a sua volta testi da tradurre
    global _dell_applicazione
    scelta = impostazioni.scelte_qui().get("lingua")
    if scelta is None:
        if _dell_applicazione is None:
            _dell_applicazione = impostazioni.valore("lingua")
        scelta = _dell_applicazione
    return scelta if scelta in LINGUE else ORIGINALE


def file_lingua(codice: str) -> str:
    """Il file con le traduzioni di una lingua."""
    return os.path.join(CARTELLA, f"{codice}.json")


def file_guida(codice: str) -> str:
    """Il file con i testi della guida (docs/source), che lo legge da docs/source/conf.py."""
    return os.path.join(CARTELLA, f"guida_{codice}.json")


def file_descrizioni(codice: str) -> str:
    """Il file con le righe delle descrizioni dei giochi: a parte, perché la stessa parola lì può
    voler dire altro che in un pulsante, e la pagina web non le deve caricare."""
    return os.path.join(CARTELLA, f"descrizioni_{codice}.json")


def _lette(file: str) -> dict[str, str]:
    """Le voci già tradotte di un file."""
    try:
        with open(file, encoding="utf-8") as f:
            return {k: v for k, v in json.load(f).items() if v}
    except (OSError, ValueError):
        return {}


def traduzioni(codice: str) -> dict[str, str]:
    """«Testo italiano → traduzione» di una lingua, solo le voci già tradotte."""
    if codice not in _testi:
        _testi[codice] = _lette(file_lingua(codice))
    return _testi[codice]


def riga_descrizione(testo: str) -> str:
    """Una riga della descrizione di un gioco nella lingua in uso; se manca (gioco dell'utente) resta com'è."""
    codice = corrente()
    if codice == ORIGINALE:
        return testo
    if codice not in _descrizioni:
        _descrizioni[codice] = _lette(file_descrizioni(codice))
    return _descrizioni[codice].get(testo) or traduzioni(codice).get(testo, testo)


def chiave(testo: str, contesto: str = "") -> str:
    """La voce del file delle traduzioni."""
    return f"{testo}¦{contesto}" if contesto else testo


def tr(testo: str, /, *, contesto: str = "", **valori) -> str:
    """Il testo nella lingua in uso, con i valori al posto dei nomi fra graffe."""
    codice = corrente()
    tradotto = testo
    if codice != ORIGINALE:
        tradotto = traduzioni(codice).get(chiave(testo, contesto), testo)
    if not valori:
        return tradotto
    try:
        return tradotto.format(**valori)
    except (KeyError, IndexError, ValueError):      # traduzione sbagliata: meglio l'italiano
        return testo.format(**valori)


def trn(uno: str, molti: str, n: int, /, *, contesto: str = "", **valori) -> str:
    """Come :func:`tr`, con la frase al singolare o al plurale; il numero si scrive ``{n}``."""
    return tr(uno if n == 1 else molti, contesto=contesto, **{"n": n, **valori})


def decimali(numero: str) -> str:
    """Un numero già scritto, con il segno dei decimali della lingua in uso (in italiano la virgola)."""
    return numero.replace(".", ",") if corrente() == ORIGINALE else numero


def data_ora(quando, secondi: bool = False) -> str:
    """Data e ora (``datetime``) come si scrivono nella lingua in uso: «25/12/2026 08:13» in italiano,
    «2026-12-25 08:13» nelle altre, perché giorno e mese non si scambino."""
    forma = "%d/%m/%Y %H:%M" if corrente() == ORIGINALE else "%Y-%m-%d %H:%M"
    return quando.strftime(forma + (":%S" if secondi else ""))


def originale(tradotto: str) -> str:
    """Il testo italiano di una traduzione (o lo stesso testo, se non è una traduzione): il log delle
    operazioni è in italiano in ogni lingua."""
    codice = corrente()
    if codice == ORIGINALE:
        return tradotto
    if codice not in _originali:
        _originali[codice] = {v: k.split("¦")[0] for k, v in traduzioni(codice).items()}
    return _originali[codice].get(tradotto, tradotto)


def testi(struttura):
    """Segna una tabella di testi da tradurre (la legge tools/traduzioni.py) e la lascia com'è."""
    return struttura


def traduci(struttura):
    """Una copia della tabella con i testi tradotti: anche dentro liste, tuple e valori dei
    dizionari; le chiavi non cambiano. Non va usata sulle tuple che hanno dentro anche un identificatore:
    se è una parola tradotta altrove cambia pure lui."""
    if isinstance(struttura, str):
        return tr(struttura)
    if isinstance(struttura, dict):
        return {k: traduci(v) for k, v in struttura.items()}
    if isinstance(struttura, (list, tuple)):
        return type(struttura)(traduci(v) for v in struttura)
    return struttura


#: dove si divide un testo lungo in HTML: i tag che occupano una riga loro, gli stili, i commenti, le ancore
_DIVISIONI_HTML = re.compile(
    r"""(<style.*?</style>|<!.*?>|<a\s+name="[^"]*"></a>|</?(?:html|head|body|title|h[1-6]|p|div|ul|ol|li|table|tr|td|th"""
    r"""|hr|pre|blockquote)\b[^>]*>)""", re.S | re.I)
#: una parola del linguaggio delle regole (o un elenco): ``cima(zona)``, ``re_su_vuota, asso_su_vuota``
_VOCE_REGOLE = re.compile(r"[a-z]\w*(?:\([a-z]+\))?|(?:[a-z]+_\w+(?:, )?)+")


def _da_tradurre(pezzo: str) -> bool:
    """Il pezzo ha parole che non sono né codice né voci del linguaggio delle regole."""
    senza = re.sub(r"<code>.*?</code>|<[^>]*>|&\w+;|@[A-Z]+@", " ", pezzo, flags=re.S).strip()
    return bool(re.search(r"[^\W\d_]{2}", senza)) and not _VOCE_REGOLE.fullmatch(senza)


def pezzi_html(testo: str) -> list[tuple[str, bool]]:
    """[(pezzo, da tradurre)] di un testo lungo in HTML: un paragrafo, una voce, una casella per volta.
    Gli spazi contano solo dentro ``<pre>``."""
    pezzi, nel_pre = [], False
    for k, pezzo in enumerate(_DIVISIONI_HTML.split(testo)):
        if k % 2:
            nel_pre = pezzo.lower().startswith("<pre") or nel_pre and not pezzo.lower().startswith("</pre")
            pezzi.append((pezzo, False))
        elif _da_tradurre(pezzo):
            pezzi.append((pezzo.strip() if nel_pre else " ".join(pezzo.split()), True))
        else:
            pezzi.append((pezzo, False))
    return pezzi


def testi_html(testo: str) -> str:
    """Segna un testo lungo in HTML, scritto in testa a un modulo, e lo lascia com'è."""
    return testo


def tr_html(testo: str) -> str:
    """Un testo lungo in HTML nella lingua in uso, tradotto un pezzo per volta."""
    if corrente() == ORIGINALE:
        return testo
    return "".join(tr(p) if da_tradurre else p for p, da_tradurre in pezzi_html(testo))


def per_la_pagina(codice: str) -> str:
    """Le traduzioni come file JavaScript, da caricare prima degli altri (web/statico/lingua.js)."""
    voci = json.dumps(traduzioni(codice), ensure_ascii=False, separators=(",", ":"))
    return f'"use strict";\nwindow.TRADUZIONI = {voci};\n'
