"""
tools/pubblica.py
=================
Copia questo repository (l'officina) in quello pubblico, **in un verso solo**.

    .venv/bin/python -m tools.pubblica --prova          # solo i controlli: non scrive niente
    .venv/bin/python -m tools.pubblica                  # controlli, copia e commit
    .venv/bin/python -m tools.pubblica --messaggio "…" [--destinazione <cartella>]

Si copiano i file di ELENCO, meno quelli di ESCLUSI; quello che nel pubblico non è più in
elenco viene tolto. Prima di scrivere si controlla che nei file non ci siano email, percorsi di
questo computer né regole copiate da libri e siti. Il commit è firmato con l'email del progetto.
Il comando non fa mai «git push».
"""

import argparse
import datetime
import io
import os
import re
import shutil
import subprocess
import sys
import zipfile

from core import info_app
from tools import database_giochi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESTINAZIONE = os.path.join(os.path.dirname(ROOT), "analizzatore_solitari_pubblico")

#: che cosa si pubblica: file e cartelle in cima al repository
ELENCO = (".github", ".gitignore", "CONTRIBUTING.it.md", "CONTRIBUTING.md", "LICENSE", "README.it.md",
          "README.md", "THIRD_PARTY.md", "requirements.txt", "main.py", "analisi", "core", "database_giochi",
          "docs", "giochi", "lib", "lingue", "schermate", "tools", "ui", "web")
#: che cosa resta nell'officina anche se sta dentro l'elenco
ESCLUSI = ("database_giochi/richieste", "database_giochi/testi_locali", "docs/analisi_scoundrel.md",
           "docs/giro_prove_wiz.md", "docs/piano_sviluppo.md")
#: in cima al repository, lasciati fuori di proposito (gli altri fuori elenco vengono segnalati)
PRIVATI = (".idea", "CLAUDE.md", "tutorials")

_EMAIL = re.compile(r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_EMAIL_DI_ESEMPIO = re.compile(r"@(?:[\w-]+\.)*example\.(?:com|org|net)$")
#: cartelle personali di Linux, macOS e Windows («/home/pyodide» è quella finta del browser)
_PERCORSO = re.compile(r"(?<![\w.-])(?:/home/(?!pyodide\b)|/Users/)[A-Za-z_][\w.-]*|[A-Za-z]:\\+Users\\+\w+")


def _git(cartella: str, *argomenti: str, **altro) -> str:
    esito = subprocess.run(["git", "-C", cartella, "-c", "core.quotepath=off", *argomenti],
                           capture_output=True, text=True, **altro)
    if esito.returncode:
        raise SystemExit(f"git {argomenti[0]} in {cartella}: {esito.stderr.strip()}")
    return esito.stdout


def _sotto(file: str, voci) -> bool:
    return any(file == v or file.startswith(v + "/") for v in voci)


def scegli_file():
    """(da pubblicare, fuori elenco): i file seguiti da git o nuovi e non ignorati."""
    tutti = _git(ROOT, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    tutti = sorted({f for f in tutti if f and os.path.lexists(os.path.join(ROOT, f))})
    scelti = [f for f in tutti if _sotto(f, ELENCO) and not _sotto(f, ESCLUSI)]
    ignoti = [f for f in tutti if not _sotto(f, ELENCO) and not _sotto(f, PRIVATI)]
    return scelti, ignoti


def _vietati() -> set:
    """Testi che non devono comparire nemmeno nei file binari: cartella personale ed email dei commit."""
    email = set(_git(ROOT, "log", "--all", "--format=%ae%n%ce").split())
    email.discard(info_app.CONTATTO)
    return {e for e in email if not e.endswith("noreply.github.com")} | {os.path.expanduser("~")}


def _controlla_contenuto(nome: str, dati: bytes, vietati: set) -> list:
    if dati[:4] == b"PK\x03\x04":                       # docx e altri archivi: si guarda dentro
        with zipfile.ZipFile(io.BytesIO(dati)) as archivio:
            return [p for m in archivio.namelist()
                    for p in _controlla_contenuto(f"{nome}:{m}", archivio.read(m), vietati)]
    problemi = [f"{nome}: contiene «{v}»" for v in sorted(vietati) if v.encode() in dati]
    if b"\0" not in dati:
        testo = dati.decode("utf-8", errors="replace")
        for email in sorted(set(_EMAIL.findall(testo))):
            if email != info_app.CONTATTO and not _EMAIL_DI_ESEMPIO.search(email):
                problemi.append(f"{nome}: email «{email}»")
        problemi += [f"{nome}: percorso «{p}»" for p in sorted(set(_PERCORSO.findall(testo)))]
    return problemi


def _controlla_regole(nome: str, dati: bytes) -> list:
    """Un testo di «pagine» che dichiara una fonte non web deve avere la sola riga con la fonte."""
    if not nome.startswith("database_giochi/pagine/"):
        return []
    righe = [r for r in dati.decode("utf-8", errors="replace").splitlines() if r.strip()]
    if len(righe) > 1 and righe[0].startswith("Fonte:") and not database_giochi.e_web(righe[0][6:].strip()):
        return [f"{nome}: regole copiate ({righe[0]})"]
    return []


def controlla(file: list) -> list:
    """I motivi per non pubblicare; elenco vuoto se si può."""
    vietati, problemi = _vietati(), []
    for nome in file:
        percorso = os.path.join(ROOT, nome)
        if os.path.islink(percorso):
            problemi.append(f"{nome}: è un collegamento")
            continue
        with open(percorso, "rb") as f:
            dati = f.read()
        problemi += _controlla_contenuto(nome, dati, vietati) + _controlla_regole(nome, dati)
    return problemi


def _controlla_destinazione(cartella: str):
    if not os.path.isdir(os.path.join(cartella, ".git")):
        raise SystemExit(f"{cartella} non è un repository git.")
    if os.path.samefile(cartella, ROOT):
        raise SystemExit("La destinazione è l'officina stessa.")
    if _git(cartella, "status", "--porcelain").strip():
        raise SystemExit("Nella destinazione ci sono modifiche senza commit: la copia le cancellerebbe.")
    if _git(cartella, "rev-list", "--all", "-n", "1").strip():
        autori = set(_git(cartella, "log", "-n", "1", "--format=%ae%n%ce").split())
        if autori != {info_app.CONTATTO}:
            raise SystemExit("L'ultimo commit della destinazione non è di questo comando: riportalo prima "
                             "nell'officina, o la copia lo cancellerebbe.")


def copia(file: list, cartella: str, messaggio: str):
    """Allinea la destinazione all'elenco e, se è cambiato qualcosa, fa il commit."""
    prima = [f for f in _git(cartella, "ls-files", "-z").split("\0") if f]
    tolti = sorted(set(prima) - set(file))
    if tolti:
        _git(cartella, "rm", "-q", "--pathspec-from-file=-", input="\n".join(tolti))
    for nome in file:
        arrivo = os.path.join(cartella, nome)
        os.makedirs(os.path.dirname(arrivo), exist_ok=True)
        shutil.copy(os.path.join(ROOT, nome), arrivo)
    _git(cartella, "add", "-f", "--pathspec-from-file=-", input="\n".join(file))
    cambiati = _git(cartella, "diff", "--cached", "--name-status")
    if not cambiati:
        print("La copia pubblica è già aggiornata.")
        return
    firma = dict(os.environ, GIT_AUTHOR_NAME=info_app.AUTORE, GIT_AUTHOR_EMAIL=info_app.CONTATTO,
                 GIT_COMMITTER_NAME=info_app.AUTORE, GIT_COMMITTER_EMAIL=info_app.CONTATTO)
    _git(cartella, "-c", "commit.gpgsign=false", "commit", "-q", "-m", messaggio, env=firma)
    print(f"Commit fatto in {cartella}: {len(cambiati.splitlines())} file cambiati, {len(tolti)} tolti.")


def main():
    p = argparse.ArgumentParser(description="Copia l'officina nel repository pubblico, in un verso solo.")
    p.add_argument("--prova", action="store_true", help="solo i controlli, senza scrivere")
    p.add_argument("--destinazione", default=DESTINAZIONE)
    p.add_argument("--messaggio", default=f"Aggiornamento del {datetime.date.today():%d/%m/%Y}")
    a = p.parse_args()

    file, ignoti = scegli_file()
    print(f"File da pubblicare: {len(file)}")
    if ignoti:
        print("Fuori elenco, non si pubblicano (aggiungili a ELENCO o a PRIVATI):", *ignoti, sep="\n  ")
    problemi = controlla(file)
    if problemi:
        print(f"Non pubblico: {len(problemi)} problemi.", *problemi[:50], sep="\n  ")
        sys.exit(1)
    print("Controlli superati: nessuna email, percorso personale o regola copiata.")
    if a.prova:
        return
    if _git(ROOT, "status", "--porcelain").strip():
        raise SystemExit("Nell'officina ci sono modifiche senza commit: fai il commit e ripeti.")
    _controlla_destinazione(a.destinazione)
    copia(file, a.destinazione, a.messaggio)


if __name__ == "__main__":
    main()
