"""
tools/sposta_builder.py
=======================
Porta nei file dei giochi i disegni dei tavoli che stavano in ``core/layout_manager.py``:
ogni ``build_<nome>`` diventa ``disegna_tavolo`` di ``giochi/<Nome>.py``, che riceve anche la
sua scheda (``core/scheda_gioco.py``) se non ce l'ha.

Si può ripetere: una seconda esecuzione non cambia nulla. Prima prepara e compila tutto in
memoria, poi scrive; se qualcosa non va non scrive nessun file.

Serve ancora finché ``master`` lavora con i disegni in ``core/layout_manager.py``: dopo un
``git merge master`` si tiene la versione di qui di ``core/layout_manager.py`` e si lancia
con ``--da master``, che prende da quel ramo solo i disegni cambiati dall'etichetta
``--rispetto-a``.

    .venv/bin/python -m tools.sposta_builder [--prova]
    .venv/bin/python -m tools.sposta_builder --da master [--rispetto-a prima-della-separazione]
"""
import argparse
import ast
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import giochi_installati, percorsi, scheda_gioco  # noqa: E402

LAYOUT_MANAGER = "core/layout_manager.py"


def _leggi(percorso: str) -> str:
    with open(percorso, encoding="utf-8") as f:
        return f.read()


def _da_git(riferimento: str) -> str:
    return subprocess.run(["git", "show", f"{riferimento}:{LAYOUT_MANAGER}"], cwd=ROOT, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


def builder(sorgente: str) -> dict[str, str]:
    """{nome del gioco in minuscolo: codice} dei build_<nome> di un layout_manager.py."""
    return {n.removeprefix("build_"): c for n, c in scheda_gioco.estrai_funzioni(sorgente).items()
            if n.startswith("build_")}


def senza_builder(sorgente: str) -> str:
    """layout_manager.py senza i build_<nome> e le righe vuote che li seguono."""
    righe = sorgente.splitlines(keepends=True)
    for nodo in reversed(ast.parse(sorgente).body):
        if isinstance(nodo, ast.FunctionDef) and nodo.name.startswith("build_"):
            fine = nodo.end_lineno
            while fine < len(righe) and not righe[fine].strip():
                fine += 1
            del righe[nodo.lineno - 1:fine]
    return "".join(righe)


def prepara(disegni: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """({file: nuovo testo} dei giochi da cambiare, builder senza gioco)."""
    nuovi = {}
    resto = dict(disegni)
    for nome, percorso in sorted(giochi_installati.forniti().items()):
        prima = testo = _leggi(percorso)
        codice = resto.pop(nome.lower(), None)
        if codice is not None:
            testo = scheda_gioco.con_disegno(testo, codice)
        if not scheda_gioco.leggi(testo):
            testo = scheda_gioco.con_scheda(testo, scheda_gioco.fornita(nome))
        if testo != prima:
            compile(testo, percorso, "exec")
            nuovi[percorso] = testo
    return nuovi, sorted(resto)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Porta i disegni dei tavoli nei file dei giochi.")
    ap.add_argument("--da", metavar="RAMO", help="legge i disegni da quel ramo di git")
    ap.add_argument("--rispetto-a", default="prima-della-separazione", metavar="RIFERIMENTO",
                    help="con --da: solo i disegni cambiati da qui (predefinito: %(default)s)")
    ap.add_argument("--prova", action="store_true", help="dice che cosa farebbe, senza scrivere")
    args = ap.parse_args(argv)
    if not percorsi.in_sviluppo():
        print("Si usa solo dalla cartella di sviluppo.")
        return 1

    centrale = os.path.join(ROOT, LAYOUT_MANAGER)
    qui = _leggi(centrale)
    if args.da:
        vecchi = builder(_da_git(args.rispetto_a))
        disegni = {n: c for n, c in builder(_da_git(args.da)).items() if vecchi.get(n) != c}
    else:
        disegni = builder(qui)
    nuovi, orfani = prepara(disegni)
    if orfani:
        print("Disegni senza il loro gioco, non scrivo nulla: " + ", ".join(orfani))
        return 1
    if not args.da and disegni:
        nuovi[centrale] = senza_builder(qui)
        compile(nuovi[centrale], centrale, "exec")
    print(f"{len(disegni)} disegni da portare, {len(nuovi)} file da cambiare.")
    if not args.prova:
        for percorso, testo in nuovi.items():
            with open(percorso, "w", encoding="utf-8") as f:
                f.write(testo)
    senza = [n for n, p in giochi_installati.forniti().items()
             if not scheda_gioco.disegno(nuovi.get(p) or _leggi(p))]
    if senza:
        print("Giochi senza disegno del tavolo: " + ", ".join(senza))
    return 0


if __name__ == "__main__":
    sys.exit(main())
