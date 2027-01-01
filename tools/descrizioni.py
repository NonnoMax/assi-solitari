"""
tools/descrizioni.py
====================
Descrizioni dei giochi nel formato standard (:mod:`core.descrizione`).

    python -m tools.descrizioni controlla [S_Golf_wiz ...]   # senza nomi: tutti, con il riepilogo
    python -m tools.descrizioni modello                      # il formato, voce per voce
    python -m tools.descrizioni applica testi.json           # {"S_Golf_wiz": {"Carte": "...", ...}}

`applica` controlla prima tutti i testi e, se uno non va, non scrive niente. Poi aggiorna,
per ogni gioco, il file in giochi/ (descrizione e configurazione del wizard), le analisi
JSON in analisi/ e database_giochi/analisi/ e il database dei solitari. Il codice del gioco
non cambia.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import descrizione as ds                                  # noqa: E402
from core import giochi_installati, percorsi                        # noqa: E402
from core.lingua import tr

MARCATORE = "# WIZARD-CONFIG: "


def _percorso(nome: str) -> str:
    return giochi_installati.percorso(nome) or giochi_installati.percorso_utente(nome)


def nomi_giochi() -> list[str]:
    return [n for n in giochi_installati.elenco() if n.startswith(("D_", "S_"))]


def file_analisi(nome: str) -> list[str]:
    """Le analisi JSON del gioco (fra gli esempi e nel database)."""
    return [p for p in (percorsi.trova(f"{d}/{nome}.json")
                        for d in ("analisi", "database_giochi/analisi"))
            if os.path.exists(p)]


def _sorgente(modulo) -> str:
    with open(modulo.__file__, encoding="utf-8") as f:
        return f.read()


def _carte(modulo) -> list[int]:
    """Quante carte ha il mazzo, per ogni «Tipo mazzo»; vuoto se il gioco non si riesce a preparare."""
    from tools.confronta_bt import mazzi
    opzioni = next((p.get("opzioni") for p in modulo.GIOCO_INFO["input"] if p["chiave"] == "mazzo"), None)
    if not opzioni and MARCATORE not in _sorgente(modulo):
        return []                          # gioco scritto a mano: il mazzo si decide mentre gioca
    try:
        return [len(mazzi(modulo, 1, 0, o)[0]) for o in (opzioni or [None])]
    except Exception:                      # noqa: BLE001 — giochi non preparabili a mano
        return []


def controlla(nome: str, testo: str | None = None) -> list[str]:
    """I problemi della descrizione installata, o di `testo` se è dato."""
    modulo = giochi_installati.modulo(nome)
    info = modulo.GIOCO_INFO
    testo = info.get("descrizione", "") if testo is None else testo
    if not ds.e_standard(testo):
        return ds.controlla(testo)
    non_simulate = []
    for p in file_analisi(nome):
        with open(p, encoding="utf-8") as f:
            non_simulate += json.load(f).get("regole_non_esprimibili", [])
    return ds.controlla(testo, info["input"], _carte(modulo), non_simulate)


# ── scrittura ─────────────────────────────────────────────────────────

def _letterale(testo: str) -> str:
    """La descrizione come la scrive il wizard: una stringa per riga fra parentesi."""
    righe = testo.split("\n")
    return "(\n" + "\n".join(
        f"        {json.dumps(r + ('' if i == len(righe) - 1 else chr(10)), ensure_ascii=False)}"
        for i, r in enumerate(righe)) + "\n    )"


def con_descrizione(sorgente: str, testo: str) -> str:
    """Il sorgente del gioco con la nuova descrizione, anche nella configurazione del wizard."""
    nodo = next(n for n in ast.parse(sorgente).body if isinstance(n, ast.Assign)
                and getattr(n.targets[0], "id", "") == "GIOCO_INFO").value
    valore = next(v for k, v in zip(nodo.keys, nodo.values)
                  if isinstance(k, ast.Constant) and k.value == "descrizione")
    # il valore fra parentesi comincia sulla riga della chiave e finisce alla parentesi chiusa:
    # ast dà solo gli estremi delle stringhe
    dati = sorgente.encode("utf-8")
    inizi = [0]
    for riga in dati.split(b"\n"):
        inizi.append(inizi[-1] + len(riga) + 1)
    da = inizi[valore.lineno - 1] + valore.col_offset
    a = inizi[valore.end_lineno - 1] + valore.end_col_offset
    prima = dati[:da].rstrip()
    if prima.endswith(b"("):
        da, a = len(prima) - 1, dati.index(b")", a) + 1
    nuovo = (dati[:da] + _letterale(testo).encode("utf-8") + dati[a:]).decode("utf-8")
    righe = nuovo.split("\n")
    for i, riga in enumerate(righe):
        if riga.startswith(MARCATORE):
            config = json.loads(riga[len(MARCATORE):])
            config["meta"]["desc"] = testo
            if config.get("analisi"):
                config["analisi"]["descrizione"] = config["analisi"]["desc_generata"] = testo
            righe[i] = MARCATORE + json.dumps(config, ensure_ascii=False, sort_keys=True)
    return "\n".join(righe)


def _descrizione_letta(sorgente: str) -> str:
    """GIOCO_INFO["descrizione"] del sorgente, senza eseguirlo."""
    for n in ast.walk(ast.parse(sorgente)):
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "descrizione":
                    return ast.literal_eval(v)
    return ""


def _scrivi(percorso: str, testo: str):
    with open(percorso, "w", encoding="utf-8") as f:
        f.write(testo)


def applica(testi: dict[str, dict[str, str]]) -> dict[str, list[str]]:
    """Scrive le descrizioni; restituisce i problemi {gioco: [...]}: se ce ne sono, non ha scritto niente."""
    pronti, problemi = [], {}
    for nome, voci in testi.items():
        try:
            testo = ds.componi(voci)
            trovati = controlla(nome, testo)
            with open(_percorso(nome), encoding="utf-8") as f:
                sorgente = con_descrizione(f.read(), testo)
            if _descrizione_letta(sorgente) != testo:
                trovati.append(tr("la descrizione non si riscrive nel file del gioco"))
            analisi = []
            for p in file_analisi(nome):
                with open(p, encoding="utf-8") as f:
                    grezzo = f.read()
                vecchia = json.loads(grezzo)["gioco"].get("descrizione", "")
                # si cambia solo quella riga: il resto del file resta com'è
                cercata = f'"descrizione": {json.dumps(vecchia, ensure_ascii=False)}'
                if grezzo.count(cercata) != 1:
                    trovati.append(tr("descrizione non trovata in {mostra}", mostra=percorsi.mostra(p)))
                analisi.append((p, grezzo.replace(
                    cercata, f'"descrizione": {json.dumps(testo, ensure_ascii=False)}')))
        except (OSError, ValueError, KeyError, StopIteration, SyntaxError, ImportError) as e:
            trovati = [f"{type(e).__name__}: {e}"]
        if trovati:
            problemi[nome] = trovati
        else:
            pronti.append((nome, testo, sorgente, analisi))
    if problemi:
        return problemi
    from tools import database_giochi as dg
    for nome, testo, sorgente, analisi in pronti:
        _scrivi(_percorso(nome), sorgente)
        for p, contenuto in analisi:
            _scrivi(p, contenuto)
        with dg.database() as db:
            db.execute("UPDATE giochi SET descrizione = ? WHERE file_analisi = ?",
                       [testo, f"database_giochi/analisi/{nome}.json"])
    return {}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Descrizioni dei giochi nel formato standard.")
    sub = parser.add_subparsers(dest="comando", required=True)
    c = sub.add_parser("controlla", help="controlla le descrizioni installate")
    c.add_argument("giochi", nargs="*")
    sub.add_parser("modello", help="mostra il formato")
    a = sub.add_parser("applica", help="scrive le descrizioni di un file JSON")
    a.add_argument("file")
    args = parser.parse_args(argv)
    if args.comando == "modello":
        print(ds.modello())
        return 0
    if args.comando == "applica":
        with open(args.file, encoding="utf-8") as f:
            testi = json.load(f)
        problemi = applica(testi)
        for nome, elenco in problemi.items():
            print(nome, *(f"  - {p}" for p in elenco), sep="\n")
        print("Niente è stato scritto." if problemi else f"Aggiornati {len(testi)} giochi.")
        return 1 if problemi else 0
    nomi = args.giochi or nomi_giochi()
    esiti = {n: controlla(n) for n in nomi}
    vecchi = [n for n in nomi if not ds.e_standard(giochi_installati.modulo(n).GIOCO_INFO.get("descrizione", ""))]
    for n in nomi:
        if esiti[n] and (args.giochi or n not in vecchi):
            print(n, *(f"  - {p}" for p in esiti[n]), sep="\n")
    print(f"{sum(not e for e in esiti.values())} a posto, "
          f"{sum(bool(e) for n, e in esiti.items() if n not in vecchi)} da correggere, "
          f"{len(vecchi)} ancora da scrivere nel formato standard.")
    return 1 if any(esiti.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
