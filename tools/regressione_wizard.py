"""
Rete di sicurezza per le modifiche al wizard.

«salva» genera il codice di tutte le analisi (analisi/ e database_giochi/analisi/) e lo
scrive in una cartella di riferimento. «confronta» lo rigenera e, per i giochi il cui
codice è cambiato, gioca vecchio e nuovo sugli stessi mazzi e confronta i risultati.

    .venv/bin/python -m tools.regressione_wizard salva <cartella>
    .venv/bin/python -m tools.regressione_wizard confronta <cartella> [--partite 20]
"""

import argparse
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_GIOCA = """
import json, sys, types
codice = open(sys.argv[1], encoding="utf-8").read()
modulo = types.ModuleType("gioco_di_prova")
exec(compile(codice, sys.argv[1], "exec"), modulo.__dict__)
params = {p["chiave"]: p.get("default") for p in modulo.GIOCO_INFO["input"].values()} \\
    if isinstance(modulo.GIOCO_INFO["input"], dict) else \\
    {p["chiave"]: p.get("default") for p in modulo.GIOCO_INFO["input"]}
params.update(n_partite=int(sys.argv[2]), _seme=12345)
if "lookahead_max" in params:
    params["lookahead_max"] = 1
esiti = []
modulo.gioca_n_partite_gui(params, callback_distribuzione=lambda *a: esiti.append(a[:2]))
print("\\n@@" + json.dumps(esiti, default=str))
"""


def analisi() -> list[str]:
    """Tutte le analisi del progetto, percorsi relativi."""
    return sorted(os.path.relpath(p, ROOT)
                  for d in ("analisi", os.path.join("database_giochi", "analisi"))
                  for p in glob.glob(os.path.join(ROOT, d, "*.json")))


def genera(percorso: str) -> str:
    """Codice e punti non risolti di un'analisi, in un testo solo."""
    from tools import database_giochi as db
    from ui import analisi_gioco as ag
    try:
        gioco = db.genera_gioco(ag.leggi(os.path.join(ROOT, percorso)))
    except Exception as e:  # anche il fallimento fa parte del riferimento
        return f"# NON GENERATO: {type(e).__name__}: {e}\n"
    return (gioco["codice"] + "\n# === DA FARE ===\n" + "".join(f"# {x}\n" for x in gioco["da_fare"]))


def esiti(file_codice: str, partite: int):
    """Distribuzione dei risultati del codice generato, con seme fisso."""
    try:
        processo = subprocess.run([sys.executable, "-c", _GIOCA, file_codice, str(partite)],
                                  cwd=ROOT, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return "tempo scaduto"
    righe = [x for x in processo.stdout.splitlines() if x.startswith("@@")]
    return json.loads(righe[-1][2:]) if righe else "errore: " + processo.stderr.strip()[-200:]


def nome_file(cartella: str, percorso: str) -> str:
    return os.path.join(cartella, percorso.replace(os.sep, "__")[:-len(".json")] + ".py")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("azione", choices=("salva", "confronta"))
    p.add_argument("cartella")
    p.add_argument("--partite", type=int, default=20)
    a = p.parse_args(argv)
    sys.dont_write_bytecode = True
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.makedirs(a.cartella, exist_ok=True)

    if a.azione == "salva":
        for percorso in analisi():
            with open(nome_file(a.cartella, percorso), "w", encoding="utf-8") as f:
                f.write(genera(percorso))
        print(f"Salvate {len(analisi())} analisi in {a.cartella}.")
        return 0

    nuovi = os.path.join(a.cartella, "nuovo")
    os.makedirs(nuovi, exist_ok=True)
    uguali, stessi, diversi, mancanti = 0, [], [], []
    for percorso in analisi():
        prima = nome_file(a.cartella, percorso)
        if not os.path.exists(prima):
            mancanti.append(percorso)
            continue
        codice = genera(percorso)
        with open(prima, encoding="utf-8") as f:
            if f.read() == codice:
                uguali += 1
                continue
        dopo = nome_file(nuovi, percorso)
        with open(dopo, "w", encoding="utf-8") as f:
            f.write(codice)
        vecchi, attuali = esiti(prima, a.partite), esiti(dopo, a.partite)
        (stessi if vecchi == attuali else diversi).append(percorso)
    print(f"Codice identico: {uguali}")
    for titolo, elenco in (("Codice cambiato, stessi risultati", stessi),
                           ("RISULTATI DIVERSI", diversi), ("Senza riferimento", mancanti)):
        print(f"{titolo}: {len(elenco)}")
        for percorso in elenco:
            print("  " + percorso)
    return 1 if diversi else 0


if __name__ == "__main__":
    sys.exit(main())
