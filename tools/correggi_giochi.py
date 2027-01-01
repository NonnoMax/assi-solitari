"""
tools/correggi_giochi.py
========================

Analizza un gioco, mostra le correzioni del suo tutorial e, se confermato,
le applica automaticamente dopo aver fatto una copia di backup dei file
toccati. Le modifiche si possono annullare ripristinando il backup.

Uso:
    .venv/bin/python -m tools.correggi_giochi                    # stato di tutti i giochi
    .venv/bin/python -m tools.correggi_giochi analizza D_Otto    # mostra problemi e correzioni
    .venv/bin/python -m tools.correggi_giochi correggi D_Otto    # chiede conferma passo per passo
    .venv/bin/python -m tools.correggi_giochi correggi D_Otto --tutte   # senza chiedere
    .venv/bin/python -m tools.correggi_giochi annulla D_Otto     # ripristina l'ultimo backup
    .venv/bin/python -m tools.correggi_giochi backup [D_Otto]    # elenca i backup
    .venv/bin/python -m tools.correggi_giochi conferma [D_Otto]  # rende definitive le correzioni

I backup sono in backup_correzioni/<gioco>/<data-ora>/, con un file
manifest.json che elenca i file salvati e le correzioni applicate. Un backup
ripristinato prende il suffisso -ripristinato; uno confermato (correzioni rese
definitive, non più annullabili da qui) prende il suffisso -confermato. In
entrambi i casi la cartella resta, ma non viene più proposta per l'annullamento.
Il catalogo delle correzioni è in tools/correzioni.py.

Dopo ogni correzione il tutorial del gioco viene rigenerato con i soli passi
rimasti (tools/genera_tutorial.py), o eliminato se non resta nulla; il tutorial
di prima è salvato nel backup e l'annullamento lo ripristina.

Le stesse operazioni sono disponibili nella GUI (scheda Log → «Correggi
struttura…», ui/finestra_correzioni.py): entrambe le strade usano le funzioni
della sezione «API» qui sotto, quindi catalogo e backup sono condivisi.
"""

import argparse
import datetime
import difflib
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.correzioni import CORREZIONI, Correzione  # noqa: E402

from core import giochi_installati, percorsi  # noqa: E402


def cartella_backup() -> str:
    """Cartella dei backup delle correzioni (menu File → Percorsi…, predefinita backup_correzioni/)."""
    return percorsi.cartella("backup_correzioni")


# Stati di una correzione rispetto al codice attuale
DA_APPLICARE = "da applicare"
APPLICATA = "già applicata"
NON_APPLICABILE = "non applicabile"

# ── Colori ANSI solo se l'uscita è un terminale ──────────────────────────────
_TTY = bool(sys.stdout and sys.stdout.isatty())   # senza terminale (Windows) stdout è None


def _c(testo: str, codice: str) -> str:
    return f"\033[{codice}m{testo}\033[0m" if _TTY else testo


def rosso(t): return _c(t, "31")
def verde(t): return _c(t, "32")
def giallo(t): return _c(t, "33")
def grassetto(t): return _c(t, "1")


# =============================================================================
# File e stato delle correzioni
# =============================================================================

def _gioco_del_percorso(percorso: str) -> str:
    """Nome del gioco di «giochi/<Nome>.py», come sta scritto nel catalogo e nei backup."""
    return os.path.splitext(os.path.basename(percorso))[0]


def _leggi(percorso: str) -> str:
    return giochi_installati.sorgente(_gioco_del_percorso(percorso))


def _scrivi(percorso: str, testo: str):
    giochi_installati.scrivi(_gioco_del_percorso(percorso), testo)


def _impronta(percorso: str) -> str:
    return giochi_installati.impronta(giochi_installati.percorso(_gioco_del_percorso(percorso)))


def stato_correzione(c: Correzione, testi: dict) -> str:
    """Confronta una correzione con il contenuto attuale dei file (`testi`)."""
    def applicata(s):
        # Il testo vecchio non c'è più (o è contenuto nel nuovo, quando la
        # correzione aggiunge righe) e il testo nuovo è presente.
        testo = testi[s.percorso]
        vecchio_sparito = s.vecchio not in testo or s.vecchio in s.nuovo
        return vecchio_sparito and (not s.nuovo or s.nuovo in testo)

    if all(applicata(s) for s in c.sostituzioni):
        return APPLICATA
    if all(testi[s.percorso].count(s.vecchio) == 1 for s in c.sostituzioni):
        return DA_APPLICARE
    return NON_APPLICABILE


def applica_in_memoria(c: Correzione, testi: dict) -> dict:
    """Restituisce i nuovi contenuti dei file; solleva ValueError se non applicabile."""
    nuovi = dict(testi)
    for s in c.sostituzioni:
        n = nuovi[s.percorso].count(s.vecchio)
        if n != 1:
            raise ValueError(f"{s.percorso}: testo da sostituire trovato {n} volte")
        nuovi[s.percorso] = nuovi[s.percorso].replace(s.vecchio, s.nuovo, 1)
    return nuovi


def file_della_correzione(gioco: str) -> list[str]:
    return sorted({s.percorso for c in CORREZIONI[gioco] for s in c.sostituzioni})


# =============================================================================
# API — usate sia dalla riga di comando sia dalla GUI (niente input/print)
# =============================================================================

def gioco_presente(gioco: str) -> bool:
    """False se il gioco è stato disinstallato (tools/installa_gioco.py)."""
    return giochi_installati.esiste(gioco)


def stati_correzioni(gioco: str) -> list[tuple[int, Correzione, str]]:
    """[(numero del passo, correzione, stato)] per tutte le correzioni del gioco."""
    testi = {p: _leggi(p) for p in file_della_correzione(gioco)}
    return [(i, c, stato_correzione(c, testi)) for i, c in enumerate(CORREZIONI[gioco], 1)]


def diff_correzione(c: Correzione) -> list[str]:
    """Righe del diff unificato che la correzione produrrebbe sui file attuali."""
    testi = {p: _leggi(p) for p in sorted({s.percorso for s in c.sostituzioni})}
    nuovi = applica_in_memoria(c, testi)
    righe = []
    for percorso in testi:
        righe += difflib.unified_diff(
            testi[percorso].splitlines(), nuovi[percorso].splitlines(),
            fromfile=f"{percorso} (attuale)", tofile=f"{percorso} (corretto)",
            lineterm="", n=2)
    return righe


def aggiorna_tutorial_gioco(gioco: str) -> str:
    """
    Rigenera o elimina il tutorial del gioco (tools/genera_tutorial.py) e
    restituisce una frase per l'utente; non solleva eccezioni, perché un
    tutorial non aggiornato non deve impedire la correzione.
    """
    if not percorsi.in_sviluppo():
        return ""       # i tutorial si generano solo dalla cartella di sviluppo
    from tools.genera_tutorial import ELIMINATO, RIGENERATO, percorso_tutorial, aggiorna_tutorial
    try:
        azione = aggiorna_tutorial(gioco)
    except Exception as exc:
        return f"Tutorial non aggiornato: {exc}"
    if azione == RIGENERATO:
        return f"Tutorial rigenerato: {percorso_tutorial(gioco)}"
    if azione == ELIMINATO:
        return f"Tutorial eliminato (nessuna correzione rimasta): {percorso_tutorial(gioco)}"
    return "Nessun tutorial da aggiornare."


def applica_correzioni(gioco: str, passi: list[int]) -> tuple[str | None, list[str], list[str]]:
    """
    Applica i passi indicati (numeri da 1) che sono ancora da applicare.
    Prima della prima modifica salva un backup dei file del gioco e del suo
    tutorial; poi rigenera il tutorial (vedi manifest["tutorial"]["esito"]).
    Restituisce (cartella del backup o None, passi applicati, passi saltati).
    """
    file = file_della_correzione(gioco)
    cartella = None
    applicati, saltati = [], []
    for i, c in enumerate(CORREZIONI[gioco], 1):
        if i not in passi:
            continue
        titolo = f"Passo {i} — {c.titolo}"
        testi = {p: _leggi(p) for p in file}
        if stato_correzione(c, testi) != DA_APPLICARE:
            saltati.append(titolo)
            continue
        if cartella is None:
            cartella = crea_backup(gioco, file)
        for percorso, testo in applica_in_memoria(c, testi).items():
            if testo != testi[percorso]:
                _scrivi(percorso, testo)
        applicati.append(titolo)
    if cartella is not None:
        m = _leggi_manifest(cartella)
        m["correzioni"] = applicati
        m["impronte_dopo"] = {p: _impronta(p) for p in file}
        m["tutorial"]["esito"] = aggiorna_tutorial_gioco(gioco)
        _scrivi_manifest(cartella, m)
    return cartella, applicati, saltati


def ultimo_backup(gioco: str) -> dict | None:
    """
    Ultimo backup non ancora ripristinato: {"cartella", "manifest", "modificati"},
    dove "modificati" sono i file cambiati dopo le correzioni (a mano o per un
    altro gioco), che il ripristino riporterebbe indietro.
    """
    backup = elenco_backup(gioco)
    if not backup:
        return None
    cartella = backup[-1]
    m = _leggi_manifest(cartella)
    modificati = [p for p, h in m["impronte_dopo"].items()
                  if p.startswith("giochi/") and gioco_presente(_gioco_del_percorso(p))
                  and _impronta(p) != h]
    return {"cartella": cartella, "manifest": m, "modificati": modificati}


def ripristina_backup(cartella: str) -> tuple[list[str], str]:
    """
    Ricopia i file del backup, ripristina il tutorial di prima e segna il backup
    come ripristinato. Restituisce (file ripristinati, frase sul tutorial).
    """
    from tools.installa_gioco import con_disegno_salvato
    m = _leggi_manifest(cartella)
    # i backup vecchi hanno anche core/layout_manager.py: serve solo per il disegno del gioco
    file = [p for p in m["file"] if p.startswith("giochi/")]
    for percorso in file:
        nome = _gioco_del_percorso(percorso)
        if percorso in m.get("senza_copia", []):
            giochi_installati.elimina(nome)          # torna il gioco fornito
            continue
        with open(os.path.join(cartella, percorso), encoding="utf-8") as f:
            giochi_installati.scrivi_testo(nome, con_disegno_salvato(f.read(), cartella, nome))
    tut = m.get("tutorial")
    if not percorsi.in_sviluppo():
        esito_tutorial = ""
    elif tut is None:
        # Backup creato prima che i tutorial venissero salvati: si rigenera.
        esito_tutorial = aggiorna_tutorial_gioco(m["gioco"])
    else:
        attuale = os.path.join(ROOT, tut["percorso"])
        if tut["esisteva"]:
            os.makedirs(os.path.dirname(attuale), exist_ok=True)
            shutil.copy2(os.path.join(cartella, tut["percorso"]), attuale)
            esito_tutorial = f"Tutorial ripristinato: {tut['percorso']}"
        else:
            if os.path.exists(attuale):
                os.remove(attuale)
            esito_tutorial = f"Tutorial rimosso (prima non c'era): {tut['percorso']}"
    os.rename(cartella, cartella + RIPRISTINATO)
    return file, esito_tutorial


# =============================================================================
# Verifica (tools/verifica_struttura.py in un processo separato)
# =============================================================================

def esegui_verifica(gioco: str) -> tuple[int, str]:
    """Restituisce (numero di problemi, testo dell'uscita)."""
    ambiente = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    r = subprocess.run([sys.executable, "-m", "tools.verifica_struttura", gioco],
                       cwd=ROOT, capture_output=True, text=True, env=ambiente)
    uscita = (r.stdout + r.stderr).strip()
    problemi = sum(1 for riga in uscita.splitlines() if riga.startswith("   - "))
    if r.returncode not in (0, 1):
        problemi = -1     # la verifica stessa è fallita (es. errore di sintassi)
    return problemi, uscita


def stampa_verifica(gioco: str) -> int:
    problemi, uscita = esegui_verifica(gioco)
    for riga in uscita.splitlines():
        if riga.startswith("   - "):
            print(rosso(riga))
        elif riga.endswith(": OK") or ": OK (" in riga:
            print(verde(riga))
        else:
            print(riga)
    return problemi


# =============================================================================
# Presentazione del tutorial
# =============================================================================

def mostra_correzione(i: int, c: Correzione, stato: str):
    colore = {DA_APPLICARE: giallo, APPLICATA: verde, NON_APPLICABILE: rosso}[stato]
    print()
    print(grassetto(f"Passo {i} — {c.titolo}") + f"  [{colore(stato)}]")
    print(f"  {c.perche}")
    if stato != DA_APPLICARE:
        if stato == NON_APPLICABILE:
            print(rosso("  Il codice non corrisponde a quello previsto dal tutorial: "
                        "questo passo va fatto a mano."))
        return
    for riga in diff_correzione(c):
        if riga.startswith("+") and not riga.startswith("+++"):
            print("  " + verde(riga))
        elif riga.startswith("-") and not riga.startswith("---"):
            print("  " + rosso(riga))
        else:
            print("  " + riga)


def analizza(gioco: str) -> list[tuple[int, Correzione, str]]:
    """Mostra verifica e tutorial; restituisce [(passo, correzione, stato)]."""
    print(grassetto(f"═══ {gioco} ═══"))
    tutorial = os.path.join("tutorials", f"tutorial_{gioco}.docx")
    if os.path.exists(os.path.join(ROOT, tutorial)):
        print(f"Tutorial: {tutorial}\n")
    else:
        print("Tutorial: nessuno (tutte le correzioni sono applicate)\n")
    print(grassetto("Verifica della struttura:"))
    stampa_verifica(gioco)
    esito = stati_correzioni(gioco)
    for i, c, stato in esito:
        mostra_correzione(i, c, stato)
    return esito


# =============================================================================
# Backup e annullamento
# =============================================================================

def crea_backup(gioco: str, file: list[str]) -> str:
    """
    Copia in backup_correzioni/<gioco>/<data-ora>/ i file del gioco e, se
    esiste, il suo tutorial. Il manifest ricorda se il tutorial esisteva, così
    l'annullamento può ripristinarlo oppure eliminare quello generato dopo.
    """
    from tools.genera_tutorial import percorso_tutorial
    data = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    cartella = os.path.join(cartella_backup(), gioco, data)
    tutorial = percorso_tutorial(gioco)
    esisteva = percorsi.in_sviluppo() and os.path.exists(os.path.join(ROOT, tutorial))
    da_copiare = {p: giochi_installati.percorso(_gioco_del_percorso(p)) for p in file}
    if esisteva:
        da_copiare[tutorial] = os.path.join(ROOT, tutorial)
    for percorso, origine in da_copiare.items():
        dest = os.path.join(cartella, percorso)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(origine, dest)
    _scrivi_manifest(cartella, {"gioco": gioco, "data": data, "file": file,
                                # giochi forniti di cui la correzione crea la copia dell'utente
                                "senza_copia": [p for p in file if not os.path.exists(
                                    giochi_installati.percorso_utente(_gioco_del_percorso(p)))],
                                "tutorial": {"percorso": tutorial, "esisteva": esisteva},
                                "correzioni": [], "impronte_dopo": {}})
    return cartella


def _scrivi_manifest(cartella: str, dati: dict):
    with open(os.path.join(cartella, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=2)


def _leggi_manifest(cartella: str) -> dict:
    with open(os.path.join(cartella, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)


#: Suffissi dei backup chiusi, che non si possono più annullare
RIPRISTINATO = "-ripristinato"
CONFERMATO = "-confermato"


def elenco_backup(gioco: str, anche_chiusi: bool = False) -> list[str]:
    """Backup del gioco in ordine di data; senza anche_chiusi solo quelli annullabili."""
    base = os.path.join(cartella_backup(), gioco)
    if not os.path.isdir(base):
        return []
    nomi = sorted(n for n in os.listdir(base)
                  if anche_chiusi or not n.endswith((RIPRISTINATO, CONFERMATO)))
    return [os.path.join(base, n) for n in nomi]


def conferma_backup(gioco: str) -> list[str]:
    """
    Rende definitive le correzioni del gioco: i backup annullabili prendono il
    suffisso -confermato (restano su disco ma non vengono più proposti per
    l'annullamento). Restituisce le date dei backup confermati.
    """
    date = []
    for cartella in elenco_backup(gioco):
        os.rename(cartella, cartella + CONFERMATO)
        date.append(os.path.basename(cartella))
    return date


def annulla(gioco: str, chiedi: bool = True) -> bool:
    """Ripristina l'ultimo backup non ancora ripristinato del gioco."""
    ultimo = ultimo_backup(gioco)
    if ultimo is None:
        print(f"Nessun backup da ripristinare per {gioco}.")
        return False
    m, modificati = ultimo["manifest"], ultimo["modificati"]
    print(f"Backup del {m['data']}: {len(m['correzioni'])} correzioni applicate")
    for titolo in m["correzioni"]:
        print(f"  - {titolo}")
    if modificati:
        print(giallo("Attenzione: questi file sono cambiati dopo le correzioni (a mano o "
                     "per un altro gioco) e il ripristino annullerebbe anche quelle modifiche:"))
        for p in modificati:
            print(giallo(f"  {p}"))
    if chiedi and not conferma("Ripristino i file del backup?", predefinito=not modificati):
        print("Nessun file ripristinato.")
        return False
    file, esito_tutorial = ripristina_backup(ultimo["cartella"])
    for percorso in file:
        print(f"  ripristinato {percorso}")
    print(f"  {esito_tutorial}")
    print(verde("Ripristino completato."))
    return True


# =============================================================================
# Correzione interattiva
# =============================================================================

def conferma(domanda: str, predefinito: bool = False) -> bool:
    suff = " [S/n] " if predefinito else " [s/N] "
    risposta = input(domanda + suff).strip().lower()
    return predefinito if not risposta else risposta in ("s", "si", "sì", "y")


def correggi(gioco: str, tutte: bool = False):
    passi = analizza(gioco)
    da_fare = [(i, c) for i, c, stato in passi if stato == DA_APPLICARE]
    print()
    if not da_fare:
        print(verde("Nessuna correzione automatica da applicare."))
        return
    if not tutte and not sys.stdin.isatty():
        print("Input non interattivo: usa --tutte per applicare senza conferma.")
        return

    print(grassetto(f"{len(da_fare)} correzioni applicabili."))
    if not tutte:
        print("Per ogni passo: s = applica, n = salta, t = applica questo e tutti i "
              "successivi, q = esci.")

    problemi_prima, _ = esegui_verifica(gioco)
    scelti = []
    for i, c in da_fare:
        if not tutte:
            scelta = input(f"Passo {i} — {c.titolo}: applico? [s/n/t/q] ").strip().lower()
            if scelta == "q":
                break
            if scelta == "t":
                tutte = True
            elif scelta not in ("s", "si", "sì", "y"):
                continue
        scelti.append(i)

    cartella, applicati, saltati = applica_correzioni(gioco, scelti)
    for titolo in saltati:
        print(giallo(f"  {titolo}: saltato, il codice è cambiato nel frattempo."))
    if cartella is None:
        print("Nessuna modifica fatta.")
        return
    print(f"  Backup creato in {percorsi.mostra(cartella)}")
    for titolo in applicati:
        print(verde(f"  {titolo}: applicato."))
    print(f"  {_leggi_manifest(cartella)['tutorial']['esito']}")

    print()
    print(grassetto("Verifica dopo le correzioni:"))
    problemi_dopo = stampa_verifica(gioco)
    if problemi_dopo < 0 or problemi_dopo > problemi_prima:
        print(rosso(f"La verifica è peggiorata ({problemi_prima} → {problemi_dopo} problemi)."))
        if sys.stdin.isatty() and conferma("Annullo le modifiche?", predefinito=True):
            annulla(gioco, chiedi=False)
            return
    print(f"Per annullare: .venv/bin/python -m tools.correggi_giochi annulla {gioco}")


# =============================================================================
# Riepilogo e riga di comando
# =============================================================================

def riepilogo():
    print(grassetto(f"{'Gioco':18} {'Problemi':>8}  {'Da applicare':>12}  {'Già applicate':>13}  Backup"))
    for gioco in CORREZIONI:
        if not gioco_presente(gioco):
            print(f"{gioco:18} {'non installato':>8}")
            continue
        testi = {p: _leggi(p) for p in file_della_correzione(gioco)}
        stati = [stato_correzione(c, testi) for c in CORREZIONI[gioco]]
        problemi, _ = esegui_verifica(gioco)
        n_backup = len(elenco_backup(gioco))
        print(f"{gioco:18} {problemi:>8}  {stati.count(DA_APPLICARE):>12}  "
              f"{stati.count(APPLICATA):>13}  {n_backup or '-'}")
    print("\nDettagli: .venv/bin/python -m tools.correggi_giochi analizza <gioco>")


def elenca_backup(gioco: str | None):
    giochi = [gioco] if gioco else sorted(os.listdir(cartella_backup())) \
        if os.path.isdir(cartella_backup()) else []
    trovati = False
    for g in giochi:
        for cartella in elenco_backup(g, anche_chiusi=True):
            m = _leggi_manifest(cartella)
            stato = (" (ripristinato)" if cartella.endswith(RIPRISTINATO)
                     else " (confermato)" if cartella.endswith(CONFERMATO) else "")
            print(f"{g}  {m['data']}{stato}: {len(m['correzioni'])} correzioni, "
                  f"file: {', '.join(m['file'])}")
            trovati = True
    if not trovati:
        print("Nessun backup.")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Applica le correzioni dei tutorial ai giochi, con backup e annullamento.")
    sotto = parser.add_subparsers(dest="comando")
    for nome, aiuto in (("analizza", "mostra problemi e correzioni senza modificare nulla"),
                        ("correggi", "applica le correzioni dopo aver fatto un backup"),
                        ("annulla", "ripristina l'ultimo backup del gioco")):
        p = sotto.add_parser(nome, help=aiuto)
        p.add_argument("gioco", choices=sorted(CORREZIONI))
        if nome == "correggi":
            p.add_argument("--tutte", action="store_true", help="applica tutto senza chiedere")
        if nome == "annulla":
            p.add_argument("--si", action="store_true", help="non chiedere conferma")
    p = sotto.add_parser("backup", help="elenca i backup")
    p.add_argument("gioco", nargs="?", choices=sorted(CORREZIONI))
    p = sotto.add_parser("conferma", help="rende definitive le correzioni (non più annullabili)")
    p.add_argument("gioco", nargs="?", choices=sorted(CORREZIONI),
                   help="predefinito: tutti i giochi")
    args = parser.parse_args(argv)

    if args.comando in ("analizza", "correggi") and not gioco_presente(args.gioco):
        print(f"{args.gioco} non è installato: ripristinalo con "
              f".venv/bin/python -m tools.installa_gioco ripristina {args.gioco}")
        return
    if args.comando == "analizza":
        analizza(args.gioco)
    elif args.comando == "correggi":
        correggi(args.gioco, tutte=args.tutte)
    elif args.comando == "annulla":
        annulla(args.gioco, chiedi=not args.si)
    elif args.comando == "backup":
        elenca_backup(args.gioco)
    elif args.comando == "conferma":
        trovati = False
        for g in [args.gioco] if args.gioco else sorted(CORREZIONI):
            date = conferma_backup(g)
            if date:
                trovati = True
                print(verde(f"{g}: confermato ({', '.join(date)})"))
        if not trovati:
            print("Nessun backup da confermare.")
    else:
        riepilogo()


if __name__ == "__main__":
    main()
