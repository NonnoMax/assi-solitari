"""
tools/confronta_versioni.py
===========================
Rete di sicurezza per le modifiche alla struttura del progetto: controlla che i giochi
diano gli stessi risultati e gli stessi tavoli di un'altra versione del programma.

«salva» gioca ogni gioco di una cartella del programma su mazzi fissi e ne scrive il
riferimento: risultati, istantanee delle partite notevoli e nodi disegnati dal builder a
due misure di finestra. «confronta» rifà lo stesso su un'altra cartella (di solito questa)
e dice che cosa è cambiato.

    .venv/bin/python -m tools.confronta_versioni salva prima.json --radice <cartella>
    .venv/bin/python -m tools.confronta_versioni confronta prima.json [S_Golf_wiz …]

Ogni gioco gira in un processo suo. Quello che supera il tempo massimo è segnalato a
parte: non vale come «uguale».
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: processi contemporanei al massimo (il computer resta usabile)
PROCESSI = 6

#: programma eseguito per ogni gioco con la radice della versione da provare: sa leggere
#: sia i giochi con il disegno nel file sia quelli con il builder in layout_manager
_PROVA = r'''
import hashlib, importlib.util, json, os, random, sys
radice, nome, partite = sys.argv[1], sys.argv[2], int(sys.argv[3])
sys.path.insert(0, radice)
from core import impostazioni
impostazioni._leggi = lambda: {}            # le preferenze personali non contano
import core.layout_manager as lm
spec = importlib.util.spec_from_file_location(nome, os.path.join(radice, "giochi", nome + ".py"))
modulo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(modulo)
disegno = getattr(modulo, "disegna_tavolo", None) or getattr(lm, "build_" + nome.lower(), None)
if disegno is not None:
    lm.LAYOUT_REGISTRY[nome.lower()] = disegno
gestore = lm.LayoutManager()

def impronta(dati):
    testo = json.dumps(dati, default=repr, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(testo.encode()).hexdigest()[:16]

def gioca(params, seme):
    righe, distribuzioni, notevoli, istantanee = [], [], [], []
    random.seed(seme)
    modulo.gioca_n_partite_gui(
        params, callback_partita=lambda s: istantanee.append(json.loads(json.dumps(s, default=repr))
                                                             if "zones" not in s else (s, impronta(s))),
        callback_stat=lambda r: righe.append({k: v for k, v in r.items()
                                              if k not in ("tempo", "memoria_mb")}),
        callback_distribuzione=lambda *a: distribuzioni.append(a[:2]),
        callback_mazzo_vinto=lambda d, *a: notevoli.append(d))
    return righe, distribuzioni, notevoli, istantanee

predefiniti = {p["chiave"]: p.get("default") for p in modulo.GIOCO_INFO["input"]}
if "lookahead_max" in predefiniti:
    predefiniti["lookahead_max"] = 1
righe, distribuzioni, notevoli, _ = gioca(dict(predefiniti, n_partite=partite, _seme=12345), 12345)
istantanee, nodi, disegni = [], [], 0
for d in notevoli:
    params = dict(predefiniti, n_partite=1, _mazzo_fisso=list(d[1]))
    if len(d) > 3 and d[3]:
        params["_storia"] = d[3]
    for s in gioca(params, 1)[3]:
        if not isinstance(s, tuple):
            istantanee.append(impronta(s))
            continue
        istantanee.append(s[1])
        for misura in ((900, 600), (1400, 850)):
            nodi.append(impronta(gestore.build(s[0], *misura)))
            disegni += 1
print("\n@@" + json.dumps({
    "risultati": json.loads(json.dumps([righe, distribuzioni], default=repr)),
    "notevoli": impronta(notevoli), "istantanee": [len(istantanee), impronta(istantanee)],
    "tavolo": [disegni, impronta(nodi)]}))
'''


def giochi(radice: str) -> list[str]:
    """Nomi dei giochi forniti con la versione del programma in `radice`."""
    return sorted(f[:-3] for f in os.listdir(os.path.join(radice, "giochi"))
                  if re.fullmatch(r"[DS]_.*\.py", f))


def prova(radice: str, nome: str, partite: int, tempo: int) -> dict:
    """Esito di un gioco: risultati e impronte, oppure {"errore": …} / {"scaduto": …}."""
    ambiente = dict(os.environ, PYTHONHASHSEED="0", QT_QPA_PLATFORM="offscreen",
                    PYTHONPYCACHEPREFIX=os.path.join(tempfile.gettempdir(), "confronta_versioni"))
    ambiente.pop("PYTHONDONTWRITEBYTECODE", None)     # senza, ogni gioco ricompila tutto
    inizio = time.monotonic()
    try:
        r = subprocess.run([sys.executable, "-c", _PROVA, radice, nome, str(partite)],
                           cwd=radice, capture_output=True, text=True, timeout=tempo, env=ambiente)
    except subprocess.TimeoutExpired:
        return {"scaduto": tempo}
    righe = [x for x in r.stdout.splitlines() if x.startswith("@@")]
    if not righe:
        return {"errore": r.stderr.strip()[-600:]}
    return dict(json.loads(righe[-1][2:]), secondi=round(time.monotonic() - inizio, 1))


def prova_tutti(radice: str, nomi: list[str], partite: int, tempo: int, durate=None) -> dict:
    """{gioco: esito}. Con le `durate` di una prova precedente i più lunghi partono per primi,
    così alla fine nessun processo resta ad aspettarne uno solo."""
    nomi = sorted(nomi, key=lambda n: -(durate or {}).get(n, 0))
    with ThreadPoolExecutor(PROCESSI) as gruppo:
        return dict(zip(nomi, gruppo.map(lambda n: prova(radice, n, partite, tempo), nomi)))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("azione", choices=("salva", "confronta"))
    p.add_argument("file", help="file JSON del riferimento")
    p.add_argument("giochi", nargs="*", help="solo questi giochi (predefinito: tutti)")
    p.add_argument("--radice", default=ROOT, help="cartella del programma da provare")
    p.add_argument("--partite", type=int, default=5, help="mazzi per gioco (solo «salva»)")
    p.add_argument("--tempo", type=int, default=60, help="secondi al massimo per gioco")
    a = p.parse_args(argv)
    radice = os.path.abspath(a.radice)

    if a.azione == "salva":
        nomi = a.giochi or giochi(radice)
        esiti = prova_tutti(radice, nomi, a.partite, a.tempo)
        with open(a.file, "w", encoding="utf-8") as f:
            json.dump({"partite": a.partite, "giochi": esiti}, f, indent=1, ensure_ascii=False)
        cattivi = {n: e for n, e in esiti.items() if "errore" in e or "scaduto" in e}
        print(f"Riferimento di {len(esiti)} giochi in {a.file}; non misurati: {len(cattivi)}")
        for n, e in cattivi.items():
            print(f"  {n}: {e}")
        return 0

    with open(a.file, encoding="utf-8") as f:
        dati = json.load(f)
    prima = {n: e for n, e in dati["giochi"].items() if not a.giochi or n in a.giochi}
    presenti = set(giochi(radice))
    dopo = prova_tutti(radice, [n for n in prima if n in presenti], dati["partite"], a.tempo,
                       {n: e.get("secondi", 0) for n, e in prima.items()})
    uguali, diversi, incerti = 0, [], []
    for nome, vecchio in prima.items():
        nuovo = dopo.get(nome, {"errore": "il gioco non c'è più"})
        vecchio, nuovo = ({k: v for k, v in e.items() if k != "secondi"} for e in (vecchio, nuovo))
        if "scaduto" in vecchio or "scaduto" in nuovo:
            incerti.append(nome)
        elif "errore" in vecchio or "errore" in nuovo:
            diversi.append(f"{nome}: errore: {nuovo.get('errore') or vecchio.get('errore')}")
        elif vecchio == nuovo:
            uguali += 1
        else:
            diversi.append(f"{nome}: cambiano " + ", ".join(k for k in vecchio
                                                           if vecchio[k] != nuovo.get(k)))
    print(f"Uguali: {uguali} di {len(prima)}")
    for titolo, elenco in (("DIVERSI", diversi), ("Oltre il tempo massimo, non confrontati", incerti),
                           ("Nuovi, senza riferimento",
                            sorted(presenti - set(dati["giochi"])) if not a.giochi else [])):
        if elenco:
            print(f"{titolo}: {len(elenco)}")
            for riga in elenco:
                print("  " + riga)
    return 1 if diversi or incerti else 0


if __name__ == "__main__":
    sys.exit(main())
