"""
core/commenti.py
================
«Aiuto → Scrivi all'autore…»: il messaggio e gli indirizzi per mandarlo (niente Qt).

Il programma non invia nulla: prepara un'email o una segnalazione su GitHub, che manda la
persona. La finestra dell'applicazione è ``ui/finestra_scrivi.py``; nella pagina web è
``web/statico/scrivi.js``, che riceve da qui voci, indirizzi e limiti (:func:`per_la_pagina`) e
compone il messaggio allo stesso modo: chi cambia uno guardi l'altro.
"""
import platform
import sys
from urllib.parse import quote

from core import info_app, percorsi
from core.lingua import testi, tr, traduci

#: chiave, voce della finestra, parola nell'oggetto
TIPI = (("errore", testi("Qualcosa non funziona"), testi("Errore")),
        ("regola", testi("Una regola di un gioco è sbagliata"), testi("Regola")),
        ("idea", testi("Un'idea o una richiesta"), testi("Idea")),
        ("voto", testi("Un voto al programma"), testi("Voto")),
        ("altro", testi("Altro"), testi("Messaggio")))

NOTA = testi("Il programma non manda niente da solo: prepara il messaggio, e lo invii tu. "
             "I dati tecnici aiutano a rifare la stessa partita; se non vuoi mandarli togli la spunta.")
SUGGERIMENTO = testi("Che cosa hai fatto, che cosa è successo e che cosa ti aspettavi.")
#: per il voto il commento è facoltativo
SUGGERIMENTO_VOTO = testi("Che cosa ti piace e che cosa miglioreresti (facoltativo).")
VOTO_MASSIMO = 5
#: al posto di un messaggio troppo lungo per stare in un indirizzo
DA_INCOLLARE = testi("Il messaggio è lungo ed è già negli appunti: incollalo qui.")

# oltre queste misure alcuni programmi di posta, o GitHub, tagliano o rifiutano l'indirizzo
MASSIMO_EMAIL, MASSIMO_GITHUB = 1900, 6000


def sistema() -> str:
    """Il sistema operativo e le versioni di Python, per i dati tecnici."""
    nome = f"{platform.system()} {platform.release()}"
    if sys.platform == "linux":
        try:
            nome = f"{platform.freedesktop_os_release()['PRETTY_NAME']} ({nome})"
        except (OSError, KeyError):
            pass
    return f"{nome}, Python {platform.python_version()}"


def dati_tecnici(sistema_in_uso: str, gioco: str = "", parametri: str = "", seme=None) -> str:
    """Una riga per dato; quelli vuoti si saltano. Mai percorsi né nomi della persona."""
    righe = [(tr("Versione"), f"{info_app.VERSIONE}, {percorsi.nome_modalita()}"), (tr("Sistema"), sistema_in_uso),
             (tr("Gioco"), gioco), (tr("Parametri"), parametri), (tr("Seme dei mazzi"), seme)]
    return "\n".join(f"{nome}: {valore}" for nome, valore in righe if valore)


def componi(tipo: str, testo: str, gioco: str = "", dati: str = "", voto: int = 0) -> tuple[str, str]:
    """Oggetto e testo del messaggio; `dati` vuoto se la persona non li manda.

    Con `tipo` «voto» il punteggio va anche nell'oggetto, così i voti si contano dalla casella
    di posta, e il gioco aperto non c'entra.
    """
    parola = tr(next(t[2] for t in TIPI if t[0] == tipo))
    testo = testo.strip()
    if tipo == "voto":
        parola, gioco = f"{parola} {voto}/{VOTO_MASSIMO}", ""
        stelle = "★" * voto + "☆" * (VOTO_MASSIMO - voto)
        riga = f"{tr('Voto: {n} su {massimo}', n=voto, massimo=VOTO_MASSIMO)} {stelle}"
        testo = f"{riga}\n\n{testo}" if testo else riga
    oggetto = f"[{parola}] {gioco + ' — ' if gioco and dati else ''}{info_app.NOME} {info_app.VERSIONE}"
    return oggetto, f"{testo}\n\n---\n{tr('Dati tecnici')}\n{dati}\n" if dati else testo + "\n"


def _codifica(testo: str) -> str:
    return quote(testo, safe="!'()*")           # come encodeURIComponent della pagina


def indirizzo_email(oggetto: str, testo: str) -> tuple[str, bool]:
    """L'indirizzo ``mailto:`` e se il testo va incollato a mano perché è troppo lungo."""
    # il fine riga di Windows è quello previsto, ma in Linux mutt lo mostra come una «M» in più
    a_capo = "\n" if sys.platform == "linux" else "\r\n"

    def crea(t):
        return (f"mailto:{info_app.CONTATTO}?subject={_codifica(oggetto)}"
                f"&body={_codifica(t.replace(chr(10), a_capo))}")
    lungo = len(crea(testo)) > MASSIMO_EMAIL
    return crea(tr(DA_INCOLLARE) if lungo else testo), lungo


def indirizzo_github(oggetto: str, testo: str) -> tuple[str, bool]:
    """La pagina «nuova segnalazione» già compilata, e se il testo va incollato a mano."""
    def crea(t):
        return f"{info_app.SEGNALAZIONI}/new?title={_codifica(oggetto)}&body={_codifica(t)}"
    lungo = len(crea(testo)) > MASSIMO_GITHUB
    return crea(tr(DA_INCOLLARE) if lungo else testo), lungo


def per_la_pagina() -> dict:
    return {"tipi": [(chiave, tr(voce), tr(breve)) for chiave, voce, breve in TIPI],
            **traduci({"nota": NOTA, "suggerimento": SUGGERIMENTO, "da_incollare": DA_INCOLLARE,
                       "suggerimento_voto": SUGGERIMENTO_VOTO}),
            "voto_massimo": VOTO_MASSIMO,
            "email": info_app.CONTATTO, "github": info_app.SEGNALAZIONI, "nome": info_app.NOME,
            "massimo_email": MASSIMO_EMAIL, "massimo_github": MASSIMO_GITHUB}
