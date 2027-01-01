"""
tools/genera_tutorial.py
========================

Genera i tutorial in tutorials/ a partire dai sorgenti in
tools/tutorial_sorgenti/ e dallo stato attuale dei giochi.

Ogni tutorial per gioco documenta solo le correzioni del catalogo
(tools/correzioni.py) non ancora applicate; i passi conservano il numero del
catalogo, lo stesso mostrato da tools.correggi_giochi e dalla GUI. Se tutte le
correzioni sono applicate il tutorial non serve più e viene eliminato.

Lo usano anche tools/correggi_giochi.py e la GUI dopo ogni correzione.

Uso:
    .venv/bin/python -m tools.genera_tutorial              # tutti i giochi e la struttura comune
    .venv/bin/python -m tools.genera_tutorial D_Otto       # un solo gioco
    .venv/bin/python -m tools.genera_tutorial --prova      # mostra cosa farebbe, senza scrivere

Richiede pandoc (https://pandoc.org).
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.correzioni import CORREZIONI                     # noqa: E402
from tools.tutorial_sorgenti.contenuti import GIOCHI        # noqa: E402

CARTELLA_TUTORIAL = os.path.join(ROOT, "tutorials")
SORGENTI = os.path.join(ROOT, "tools", "tutorial_sorgenti")
RIFERIMENTO = os.path.join(SORGENTI, "riferimento.docx")

# Esiti di aggiorna_tutorial()
RIGENERATO = "rigenerato"
ELIMINATO = "eliminato"
NESSUNO = "nessun tutorial"      # nessuna correzione da fare e nessun file da togliere


class TutorialNonGenerato(RuntimeError):
    """pandoc mancante o fallito, oppure sorgenti non allineati al catalogo."""


def percorso_tutorial(gioco: str) -> str:
    """Percorso relativo alla root del tutorial del gioco."""
    return os.path.join("tutorials", f"tutorial_{gioco}.docx")


def _normalizza(titolo: str) -> str:
    return re.sub(r"[`\"]", "", titolo).strip().lower()


def _controlla_allineamento(gioco: str):
    """I passi di contenuti.py devono corrispondere uno a uno al catalogo."""
    passi = [_normalizza(p[0]) for p in GIOCHI[gioco]["passi"]]
    catalogo = [_normalizza(c.titolo) for c in CORREZIONI[gioco]]
    if passi != catalogo:
        raise TutorialNonGenerato(
            f"{gioco}: i passi di tools/tutorial_sorgenti/contenuti.py non corrispondono "
            f"a quelli di tools/correzioni.py (stesso ordine e stesso titolo)")


# =============================================================================
# Markdown
# =============================================================================

def _blocco(codice: str, lingua: str = "python") -> str:
    return f"```{lingua}\n{codice}\n```\n"


def markdown_tutorial(gioco: str, stati: list[str]) -> str:
    """Markdown del tutorial; `stati` è lo stato di ogni passo del catalogo."""
    from tools.correggi_giochi import APPLICATA, DA_APPLICARE
    g = GIOCHI[gioco]
    passi = [(i, p, s) for i, (p, s) in enumerate(zip(g["passi"], stati), 1) if s != APPLICATA]
    fatte = len(g["passi"]) - len(passi)
    righe = [
        f"# Tutorial: correzioni per {gioco}",
        "",
        f"*{g['sottotitolo']}*",
        "",
        f"**Priorità:** {g['priorita']} · **Tempo stimato:** {g['tempo']} · "
        f"**Correzioni da fare:** {len(passi)} di {len(g['passi'])}",
        "",
        "La struttura di riferimento è descritta in `tutorial_struttura_comune.docx`. "
        "Questo tutorial elenca solo ciò che manca a questo gioco per rispettarla.",
        "",
    ]
    if fatte:
        gia = "L'altra correzione è già applicata" if fatte == 1 \
            else f"Le altre {fatte} correzioni sono già applicate"
        righe += [f"{gia}; i passi conservano il numero che hanno nello strumento di "
                  "correzione.", ""]
    righe += [
        "## Prima di iniziare",
        "",
        "Guarda i problemi attuali:",
        "",
        _blocco(f".venv/bin/python -m tools.verifica_struttura {gioco}", "bash"),
        "Nella GUI gli stessi problemi compaiono nella scheda Log quando selezioni il gioco.",
        "",
        "## Correzione automatica",
        "",
        "I passi segnati come automatici si possono applicare senza modificare il codice a "
        "mano. Prima della prima modifica viene salvata una copia dei file in "
        "`backup_correzioni/`, insieme a questo tutorial; dopo la correzione il tutorial viene "
        "rigenerato (o eliminato se non resta nulla da fare) e l'annullamento ripristina "
        "entrambi.",
        "",
        "- **Dalla GUI:** seleziona il gioco, poi nella scheda Log premi «Correggi struttura…»; "
        "per tornare indietro «Annulla ultima correzione». Il gioco viene ricaricato senza "
        "riavviare l'applicazione.",
        "- **Dal terminale:**",
        "",
        _blocco(f".venv/bin/python -m tools.correggi_giochi analizza {gioco}   # solo analisi\n"
                f".venv/bin/python -m tools.correggi_giochi correggi {gioco}   # applica, con conferma\n"
                f".venv/bin/python -m tools.correggi_giochi annulla {gioco}    # ripristina il backup",
                "bash"),
        "Le due strade usano lo stesso catalogo e gli stessi backup: si può correggere "
        "dalla GUI e annullare dal terminale, o viceversa. Se correggi a mano, fai prima una "
        "copia del file.",
        "",
    ]
    if g.get("nota"):
        righe += [f"> **Nota.** {g['nota']}", ""]
    righe += ["## Correzioni", ""]
    for i, (titolo, perche, prima, dopo), stato in passi:
        righe += [f"### Passo {i} — {titolo}", "", perche, ""]
        if stato == DA_APPLICARE:
            righe += ["*Automatica.*", ""]
        else:
            righe += ["*Da fare a mano:* il codice attuale non corrisponde più a quello "
                      "previsto, quindi lo strumento non può applicarla.", ""]
        righe += ["**Codice attuale**", "", _blocco(prima), "**Correzione**", "", _blocco(dopo)]
    attesa = f"{gioco}: OK"
    if gioco == "D_Orologio":
        attesa = "D_Orologio: OK (eccezioni: formato_snapshot)"
    righe += [
        "## Verifica",
        "",
        "Al termine lo strumento deve stampare `OK`:",
        "",
        _blocco(f".venv/bin/python -m tools.verifica_struttura {gioco}", "bash"),
        f"Uscita attesa: `{attesa}`.",
        "",
        "Poi esegui qualche partita del gioco e rivedi un mazzo notevole nella tab Partita: "
        "il tavolo deve aggiornarsi a ogni mossa e l'ultimo snapshot deve mostrare l'esito.",
    ]
    for m in g.get("manuale", []):
        righe += ["", m]
    righe += ["", "## Checklist", ""]
    righe += [f"- ☐ Passo {i}: {p[0].replace('`', '')}" for i, p, _ in passi]
    righe += ["- ☐ `tools.verifica_struttura` stampa OK",
              "- ☐ Replay controllato nella tab Partita", "",
              f"*Tutorial {gioco} · Analizzatore Solitari*", ""]
    return "\n".join(righe)


# =============================================================================
# Conversione e aggiornamento
# =============================================================================

def _pandoc(markdown: str, destinazione: str):
    """Converte il Markdown in .docx con gli stili di riferimento."""
    if shutil.which("pandoc") is None:
        raise TutorialNonGenerato("pandoc non è installato: il tutorial non è stato rigenerato")
    with tempfile.TemporaryDirectory() as tmp:
        sorgente = os.path.join(tmp, "tutorial.md")
        with open(sorgente, "w", encoding="utf-8") as f:
            f.write(markdown)
        r = subprocess.run(["pandoc", sorgente, "-f", "markdown", "-o", destinazione,
                            "--reference-doc", RIFERIMENTO, "--columns", "30",
                            "--highlight-style", "tango"], capture_output=True, text=True)
    if r.returncode != 0:
        raise TutorialNonGenerato(f"pandoc non riuscito: {r.stderr.strip()}")


def azione_prevista(gioco: str) -> str:
    """Cosa farebbe aggiorna_tutorial() sul gioco, senza scrivere nulla."""
    from tools.correggi_giochi import APPLICATA, gioco_presente, stati_correzioni
    if gioco not in GIOCHI or not gioco_presente(gioco):
        return NESSUNO   # anche un gioco disinstallato non ha tutorial
    if all(s == APPLICATA for *_, s in stati_correzioni(gioco)):
        return ELIMINATO if os.path.exists(os.path.join(ROOT, percorso_tutorial(gioco))) else NESSUNO
    return RIGENERATO


def aggiorna_tutorial(gioco: str) -> str:
    """
    Rigenera il tutorial del gioco con le correzioni non ancora applicate, o lo
    elimina se sono tutte applicate. Restituisce RIGENERATO, ELIMINATO o NESSUNO;
    solleva TutorialNonGenerato se non può generarlo.
    """
    from tools.correggi_giochi import gioco_presente, stati_correzioni
    if gioco not in GIOCHI or not gioco_presente(gioco):
        return NESSUNO
    _controlla_allineamento(gioco)
    azione = azione_prevista(gioco)
    destinazione = os.path.join(ROOT, percorso_tutorial(gioco))
    if azione == ELIMINATO:
        os.remove(destinazione)
    elif azione == RIGENERATO:
        stati = [s for *_, s in stati_correzioni(gioco)]
        os.makedirs(CARTELLA_TUTORIAL, exist_ok=True)
        _pandoc(markdown_tutorial(gioco, stati), destinazione)
    return azione


def genera_struttura_comune():
    with open(os.path.join(SORGENTI, "struttura_comune.md"), encoding="utf-8") as f:
        _pandoc(f.read(), os.path.join(CARTELLA_TUTORIAL, "tutorial_struttura_comune.docx"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Rigenera i tutorial con le correzioni non ancora applicate.")
    parser.add_argument("giochi", nargs="*", choices=sorted(GIOCHI),
                        help="giochi da aggiornare (predefinito: tutti, più la struttura comune)")
    parser.add_argument("--prova", action="store_true", help="mostra cosa farebbe, senza scrivere")
    args = parser.parse_args(argv)
    giochi = args.giochi or sorted(GIOCHI)

    errori = 0
    for gioco in giochi:
        try:
            _controlla_allineamento(gioco)
            azione = azione_prevista(gioco) if args.prova else aggiorna_tutorial(gioco)
        except TutorialNonGenerato as exc:
            print(f"{gioco}: ERRORE — {exc}")
            errori += 1
            continue
        verbo = {RIGENERATO: "da rigenerare", ELIMINATO: "da eliminare"}.get(azione, azione) \
            if args.prova else azione
        print(f"{gioco}: {verbo}  ({percorso_tutorial(gioco)})")
    if not args.giochi:
        if args.prova:
            print("struttura comune: da rigenerare  (tutorials/tutorial_struttura_comune.docx)")
        else:
            try:
                genera_struttura_comune()
                print("struttura comune: rigenerato  (tutorials/tutorial_struttura_comune.docx)")
            except TutorialNonGenerato as exc:
                print(f"struttura comune: ERRORE — {exc}")
                errori += 1
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main())
