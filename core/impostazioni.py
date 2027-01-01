"""
core/impostazioni.py
====================
Preferenze dell'utente che non hanno un file proprio (menu Opzioni).

Stanno in ``impostazioni.json`` nella cartella dei dati dell'utente (``core/percorsi.py``). Si leggono a ogni uso: una modifica vale subito, senza riavvio.
Una voce assente usa il valore predefinito di ``PREDEFINITE``.
"""
import contextlib
import contextvars
import json
import os
from urllib.parse import urlparse

from core import percorsi
from core.lingua import del_computer, testi, tr, traduci

FILE_IMPOSTAZIONI = percorsi.file_dati("impostazioni.json")

#: la voce di CHAT_IA che non è un sito: un modello che gira su questo computer
OLLAMA = "Ollama (locale)"

#: IA che si possono usare in «Analizza via chat IA»: nome → indirizzo della chat
#: (per Ollama l'indirizzo del suo server locale, a cui il programma scrive da solo)
CHAT_IA = {
    "claude.ai": "https://claude.ai/new",
    "Gemini": "https://gemini.google.com/app",
    "ChatGPT": "https://chatgpt.com/",
    "Le Chat (Mistral)": "https://chat.mistral.ai/chat",
    "DeepSeek": "https://chat.deepseek.com/",
    OLLAMA: "http://127.0.0.1:11434",
}

#: chiave → valore predefinito
PREDEFINITE = {
    # lingua dei testi (una chiave di core.lingua.LINGUE); nell'applicazione vale dal riavvio.
    # None: quella del computer (core.lingua.del_computer)
    "lingua": None,
    # nome scritto come autore nei giochi creati o modificati (core/scheda_gioco.py)
    "autore": "",
    # al primo avvio di una versione installata o portatile si è già proposto di
    # importare i dati da un'altra cartella (main.py)
    "importazione_proposta": False,
    # numero di carte su tutte le pile (tavolo della partita a mano e scheda Partita);
    # spento: solo sulle pile di cui si vede la sola carta in cima
    "conta_carte": True,
    # descrizioni dei giochi nelle finestre: si vedono anche le voci «non applicabile»
    "mostra_non_applicabili": False,
    # database dei solitari: pannello dei comandi a destra (spento: a sinistra)
    "comandi_db_a_destra": False,
    # le ricerche dei giochi S_ del wizard possono usare l'ordine delle carte coperte
    # del tallone; spento (predefinito): giocano come un giocatore che non lo conosce
    "sbircia_tallone": False,
    # giochi con un pozzo degli scarti riutilizzabile: le ricerche ricordano le carte
    # del pozzo sotto quella in cima; spento (predefinito): come chi non le ricorda
    "sbircia_scarti": False,
    # semi dei giochi a 1, 2 e 3 semi (codici «c q f p», es. "p" o "cp");
    # "": quelli scritti nel gioco (core/semi.py)
    "semi_1": "",
    "semi_2": "",
    "semi_3": "",
    # motori BT spuntati all'apertura del confronto (id di core.motori_bt.MOTORI);
    # None: quelli di partenza (core.motori_bt.MOTIVI_PREDEFINITI)
    "motori_confronto": None,
    # partita a mano: le carte che spariscono esplodono, quelle spostate con il doppio
    # clic (o pescate dal tallone) volano fino alla pila d'arrivo
    "effetti_carte": True,
    # partita a mano: riquadro «Opzioni» aperto o chiuso
    "partita_opzioni_aperte": False,
    # partita a mano: i vuoti che per regola vanno riempiti subito dal tallone, dal pozzo
    # o dalla riserva si riempiono da soli
    "riempi_vuoti": True,
    # partita a mano: le mosse obbligate che non lasciano scelta (le carte del tallone
    # divise nelle riserve di La Chatelaine, la carta data a turno) si fanno da sole
    "mosse_obbligate": True,
    # scheda Partita (replay dei mazzi notevoli): carte con le immagini della
    # partita a mano; spento (predefinito): carte scritte
    "replay_realistico": False,
    # pagina da cui «Database Solitari» prende l'elenco dei giochi
    "fonte_giochi": "https://en.wikipedia.org/wiki/List_of_solitaire_games",
    # IA a cui dare a mano le richieste (una chiave di chat_ia())
    "ia_chat": "claude.ai",
    # IA aggiunte dall'utente: {nome: indirizzo della chat}
    "ia_chat_mie": {},
    # chi fa le analisi automatiche del database: "claude" (Claude Code, con
    # l'abbonamento) o "gemini" (API di Google, ha un piano gratuito)
    "ia_automatica": "claude",
    # chiave dell'API di Gemini (resta solo in impostazioni.json) e modello usato
    "chiave_gemini": "",
    "modello_gemini": "gemini-flash-latest",
}


#: opzioni di gioco che si accendono e si spengono, nel menu Opzioni dell'applicazione e della
#: pagina web: chiave → (voce, spiegazione, che cosa vuol dire accesa, che cosa vuol dire spenta)
OPZIONI_GIOCO = testi({
    "conta_carte": (
        "Numero di carte su tutte le pile",
        "Sul tavolo (scheda Partita e gioco a mano) mostra quante carte ha ogni pila; spento: solo "
        "sulle pile di cui si vede la sola carta in cima",
        "su tutte le pile", "solo sulle pile di cui si vede la sola carta in cima"),
    "sbircia_tallone": (
        "Sbircia il tallone",
        "Giochi S_ del wizard: acceso, la ricerca della mossa conosce l'ordine delle carte "
        "coperte del tallone (come i solutori classici: percentuali ottimistiche); spento, "
        "gioca come una persona che non lo conosce. Vale per tutte le ricerche (simulazioni, "
        "suggerimenti, gioco automatico, confronti), dalla prossima partita",
        "le ricerche conoscono l'ordine delle carte coperte",
        "le ricerche non guardano oltre le pescate dal tallone"),
    "sbircia_scarti": (
        "Sbircia gli scarti",
        "Giochi S_ del wizard con un pozzo degli scarti che torna nel tallone (Klondike, "
        "Canfield): acceso, la ricerca ricorda le carte del pozzo sotto quella in cima; "
        "spento, come una persona che non le ricorda: scoprirne una è una sorpresa e, dopo "
        "un riciclo, l'ordine del tallone è ignoto. Dalla prossima partita",
        "le ricerche ricordano le carte del pozzo",
        "le ricerche non ricordano le carte del pozzo sotto quella in cima"),
})

#: scelte che valgono solo per l'operazione in corso (vedi :func:`solo_qui`)
_solo_qui: contextvars.ContextVar = contextvars.ContextVar("solo_qui", default={})


@contextlib.contextmanager
def solo_qui(scelte: dict):
    """Dentro il ``with`` queste scelte prendono il posto di quelle salvate, che non cambiano:
    la pagina web ha le sue opzioni, diverse da quelle dell'applicazione."""
    segno = _solo_qui.set(dict(scelte))
    try:
        yield
    finally:
        _solo_qui.reset(segno)


def scelte_qui() -> dict:
    """Le scelte di :func:`solo_qui` in vigore, da passare a un altro processo."""
    return dict(_solo_qui.get())


def descrivi(chiave: str, acceso: bool) -> str:
    """Una riga per il Log dopo aver cambiato un'opzione di ``OPZIONI_GIOCO``."""
    voce, _, si, no = traduci(OPZIONI_GIOCO[chiave])
    return (tr("{voce}: acceso: {effetto}.", voce=voce, effetto=si) if acceso else
            tr("{voce}: spento: {effetto}.", voce=voce, effetto=no))


def _leggi() -> dict:
    try:
        with open(FILE_IMPOSTAZIONI, encoding="utf-8") as f:
            dati = json.load(f)
        return dati if isinstance(dati, dict) else {}
    except (OSError, ValueError):
        return {}


def valore(chiave: str):
    """Il valore scelto per la chiave, o il predefinito."""
    qui = _solo_qui.get()
    scelto = qui[chiave] if chiave in qui else _leggi().get(chiave, PREDEFINITE.get(chiave))
    return scelto or del_computer() if chiave == "lingua" else scelto


def imposta(chiave: str, nuovo):
    """Salva il valore della chiave (le altre restano)."""
    dati = _leggi()
    dati[chiave] = nuovo
    with open(FILE_IMPOSTAZIONI, "w", encoding="utf-8") as f:
        json.dump(dati, f, indent=2, ensure_ascii=False)


def conta_carte() -> bool:
    """Mostrare il numero di carte su tutte le pile."""
    return bool(valore("conta_carte"))


def effetti_carte() -> bool:
    """Effetti speciali sul tavolo della partita a mano (esplosioni e voli delle carte)."""
    return bool(valore("effetti_carte"))


def fonte_giochi() -> str:
    """Indirizzo della pagina con l'elenco dei solitari (vuoto = quella predefinita)."""
    return str(valore("fonte_giochi") or "").strip() or PREDEFINITE["fonte_giochi"]


def ia_aggiunte() -> dict:
    """Le IA per la chat aggiunte dall'utente, {nome: indirizzo}."""
    mie = valore("ia_chat_mie")
    if not isinstance(mie, dict):
        return {}
    return {n: i for n, i in mie.items() if n not in CHAT_IA and isinstance(i, str)}


def chat_ia() -> dict:
    """Tutte le IA per la chat: quelle previste (CHAT_IA) e poi quelle dell'utente."""
    return {**CHAT_IA, **ia_aggiunte()}


def aggiungi_ia(nome: str, indirizzo: str):
    """Aggiunge una IA per la chat e la sceglie; ValueError se i dati non vanno bene."""
    nome, indirizzo = nome.strip(), indirizzo.strip()
    if indirizzo and "://" not in indirizzo:
        indirizzo = "https://" + indirizzo
    if not nome:
        raise ValueError(tr("Scrivi il nome dell'IA."))
    if nome.casefold() in (n.casefold() for n in chat_ia()):
        raise ValueError(tr("«{nome}» è già nell'elenco.", nome=nome))
    parti = urlparse(indirizzo)
    if parti.scheme not in ("http", "https") or "." not in parti.netloc or " " in indirizzo:
        raise ValueError(tr("Scrivi l'indirizzo della chat, per esempio https://chat.z.ai"))
    imposta("ia_chat_mie", {**ia_aggiunte(), nome: indirizzo})
    imposta("ia_chat", nome)


def togli_ia(nome: str):
    """Toglie una IA aggiunta dall'utente; se era la scelta si torna alla predefinita."""
    imposta("ia_chat_mie", {n: i for n, i in ia_aggiunte().items() if n != nome})


def ia_chat() -> str:
    """Nome dell'IA scelta per la chat (una chiave di chat_ia())."""
    scelta = valore("ia_chat")
    return scelta if scelta in chat_ia() else PREDEFINITE["ia_chat"]


def usa_gemini() -> bool:
    """Le analisi automatiche del database le fa l'API di Gemini invece di Claude Code."""
    return valore("ia_automatica") == "gemini"


def chiave_gemini() -> str:
    """La chiave scritta nelle Opzioni, altrimenti la variabile GEMINI_API_KEY."""
    return str(valore("chiave_gemini") or os.environ.get("GEMINI_API_KEY", "")).strip()


def replay_realistico() -> bool:
    """La scheda Partita disegna le carte con le immagini della partita a mano."""
    return bool(valore("replay_realistico"))


def sbircia_scarti() -> bool:
    """Le ricerche ricordano le carte del pozzo riutilizzabile sotto quella in cima."""
    return bool(valore("sbircia_scarti"))


def sbircia_tallone() -> bool:
    """Le ricerche possono usare l'ordine delle carte coperte del tallone."""
    return bool(valore("sbircia_tallone"))
