"""
tools/verifica_struttura.py
===========================

Verifica che i file in giochi/ rispettino la struttura comune descritta in
tutorials/tutorial_struttura_comune.docx.

I controlli sono di due tipi:
  • statici  (controlli_statici)  — leggono sorgente e GIOCO_INFO senza giocare;
    sono veloci e vengono usati anche da core/validator.py, cioè dalla GUI
    quando si seleziona un gioco;
  • dinamici (controlli_dinamici) — giocano una partita con un mazzo fisso,
    raccolgono gli snapshot e ne controllano il formato.

Uso:
    .venv/bin/python -m tools.verifica_struttura                 # tutti i giochi
    .venv/bin/python -m tools.verifica_struttura D_Carcerato     # un solo gioco

Codice di uscita: 0 se nessun gioco ha problemi, 1 altrimenti.
"""

import ast
import contextlib
import inspect
import io
import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.game_engine import GameResult, _costruisci_gioco      # noqa: E402
from core import giochi_installati                              # noqa: E402
from giochi.costanti import SEMI, VALORI40, VALORI52            # noqa: E402

#: Firma standard di gioca_n_partite_gui, nell'ordine.
FIRMA_GUI = ["params", "callback_partita", "callback_stat", "callback_progresso",
             "callback_distribuzione", "callback_mazzo_vinto", "callback_fine",
             "stop_flag"]

#: Chiavi ammesse in GIOCO_INFO.
CHIAVI_INFO = {"nome", "descrizione", "input", "output", "tableau_spec", "genere"}

#: Eccezioni documentate alla struttura comune: gioco → controlli da saltare.
ECCEZIONI = {
    # Snapshot piatto letto dal renderer circolare dedicato _TavoloOrologio.
    "D_Orologio": {"formato_snapshot"},
    # Gioco a due giocatori con ciclo proprio e replay da storia registrata.
    "D_Strappacamicia": {"game_engine", "parametri_gioca", "vittoria_zero"},
}


def _serializza(oggetto) -> str:
    """Serializzazione stabile, usata per accorgersi se uno snapshot cambia."""
    return json.dumps(oggetto, default=str, sort_keys=True)


def _classe_di_gioco(albero: ast.Module) -> ast.ClassDef:
    """Prima classe del modulo che definisce gioca()."""
    for nodo in albero.body:
        if isinstance(nodo, ast.ClassDef):
            if any(isinstance(f, ast.FunctionDef) and f.name == "gioca" for f in nodo.body):
                return nodo
    raise LookupError("nessuna classe con metodo gioca()")


def _metodo(classe: ast.ClassDef, nome: str):
    return next((f for f in classe.body if isinstance(f, ast.FunctionDef) and f.name == nome), None)


def _chiavi_costanti(nodo) -> set[str]:
    """Chiavi stringa dei dizionari letterali dentro `nodo`."""
    return {k.value for d in ast.walk(nodo) if isinstance(d, ast.Dict)
            for k in d.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}


def _type_snapshot(build: ast.FunctionDef):
    """Valore della chiave "type" nei dizionari di _build_snapshot(), se costante."""
    for d in ast.walk(build):
        if isinstance(d, ast.Dict):
            for k, v in zip(d.keys, d.values):
                if isinstance(k, ast.Constant) and k.value == "type" and isinstance(v, ast.Constant):
                    return v.value
    return None


# =============================================================================
# Controlli statici
# =============================================================================

def controlli_statici(nome: str, modulo, sorgente: str) -> list[str]:
    """
    Controlli che non eseguono il gioco. `nome` è il nome del file senza .py,
    `modulo` il modulo già importato, `sorgente` il suo testo.
    """
    problemi: list[str] = []
    salta = ECCEZIONI.get(nome, set())
    albero = ast.parse(sorgente)

    # ── Import: nessun altro gioco
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.ImportFrom) and re.match(r"giochi\.[DS]_", nodo.module or ""):
            problemi.append(f"importa un altro gioco: {nodo.module}")

    # ── GIOCO_INFO
    info = modulo.GIOCO_INFO
    extra = set(info) - CHIAVI_INFO
    if extra:
        problemi.append(f"chiavi non standard in GIOCO_INFO: {sorted(extra)}")
    if info.get("nome") != nome:
        problemi.append(f"GIOCO_INFO['nome'] = {info.get('nome')!r}, atteso {nome!r}")
    chiavi_input = [p.get("chiave") for p in info.get("input", [])]
    for p in info.get("input", []):
        if p.get("etichetta") == p.get("chiave"):
            problemi.append(f"etichetta dell'input '{p.get('chiave')}' uguale alla chiave")
    if nome.startswith("S_") and "lookahead_max" not in chiavi_input:
        problemi.append("gioco S_* senza input 'lookahead_max'")
    if nome.startswith("D_") and "lookahead_max" in chiavi_input:
        problemi.append("gioco D_* con input 'lookahead_max'")
    if "vittoria_zero" not in salta and getattr(info.get("output"), "vittoria", None) != 0:
        problemi.append("output: il valore di vittoria deve essere 0")

    # ── gioca_n_partite_gui, GameEngine, codice morto, debug
    firma = list(inspect.signature(modulo.gioca_n_partite_gui).parameters)
    if firma != FIRMA_GUI:
        problemi.append(f"firma di gioca_n_partite_gui non standard: {firma}")
    if "game_engine" not in salta:
        n_engine = sorgente.count("GameEngine(")
        if n_engine != 1:
            problemi.append(f"GameEngine(...) creato {n_engine} volte (atteso 1)")
        if "mazzo" in chiavi_input and re.search(r"GameEngine\([^)]*valori\s*=\s*VALORI(40|52)", sorgente):
            problemi.append("GameEngine creato con VALORI fissi nonostante l'input 'mazzo'")
    if "__main__" in sorgente:
        problemi.append("blocco if __name__ == '__main__'")
    if re.search(r"^\s*print\(", sorgente, re.M):
        problemi.append("print() nel modulo")
    if re.search(r"def _snapshot\(", sorgente):
        problemi.append("metodo _snapshot() obsoleto (anche se commentato)")
    if re.search(r"#\s*\"(stock|waste)\"", sorgente):
        problemi.append("righe stock/waste commentate in _build_snapshot()")

    # ── Classe di gioco
    try:
        classe = _classe_di_gioco(albero)
    except LookupError as exc:
        return problemi + [str(exc)]
    if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", classe.name):
        problemi.append(f"nome della classe non in CamelCase: {classe.name}")
    def_gioca = _metodo(classe, "gioca")
    if def_gioca.returns is not None and ast.unparse(def_gioca.returns) != "GameResult":
        problemi.append(f"gioca() annotata come -> {ast.unparse(def_gioca.returns)}")
    param_gioca = {a.arg for a in def_gioca.args.args + def_gioca.args.kwonlyargs} - {"self"}
    extra = param_gioca - {"stop_check", "callback_snapshot"}
    if "parametri_gioca" not in salta and extra:
        problemi.append(f"parametri di gioca() mai passati da GameEngine: {sorted(extra)}")
    salva_orig = any(isinstance(n, ast.Attribute) and n.attr == "_mazzo_orig"
                     and isinstance(n.ctx, ast.Store) for n in ast.walk(classe))
    if not salva_orig:
        problemi.append("la classe non salva self._mazzo_orig")

    # ── Snapshot: type registrato e zone di tableau_spec presenti
    build = _metodo(classe, "_build_snapshot")
    if build is None:
        problemi.append("la classe non ha _build_snapshot()")
    elif "formato_snapshot" not in salta:
        tipo = _type_snapshot(build)
        if tipo != nome.lower():
            problemi.append(f"type dello snapshot = {tipo!r}, atteso {nome.lower()!r}")
        if not callable(getattr(modulo, "disegna_tavolo", None)):
            problemi.append("manca disegna_tavolo(zona, width, height): il gioco non ha un tavolo")
        zone = [z.get("nome") for z in info.get("tableau_spec", {}).get("zone", [])]
        mancanti = sorted(set(zone) - _chiavi_costanti(build))
        if mancanti:
            problemi.append(f"zone di tableau_spec assenti da _build_snapshot(): {mancanti}")
    return problemi


# =============================================================================
# Controlli dinamici
# =============================================================================

def controlli_dinamici(nome: str, modulo, sorgente: str) -> list[str]:
    """Gioca una partita con un mazzo fisso e controlla risultato e snapshot."""
    problemi: list[str] = []
    salta = ECCEZIONI.get(nome, set())
    info = modulo.GIOCO_INFO
    try:
        classe = getattr(modulo, _classe_di_gioco(ast.parse(sorgente)).name)
    except LookupError:
        return problemi
    param_gioca = set(inspect.signature(classe.gioca).parameters) - {"self"}

    # Come GameEngine.run: il mazzo viene sempre passato come mazzo_fisso.
    da_40 = any(p["chiave"] == "mazzo" and p.get("default") == "40 carte" for p in info["input"])
    valori = VALORI40 if da_40 else VALORI52

    def mazzo_del_gioco():
        """
        Il mazzo che il gioco si crea da solo (può avere più copie o meno semi,
        es. Spider a un seme: 104 carte di cuori); se non lo espone, il mazzo standard.
        """
        random.seed(1)
        try:
            proprio = getattr(_costruisci_gioco(classe, SEMI, valori, 1, None, 1), "_mazzo_orig", None)
        except Exception:
            proprio = None
        if proprio:
            return list(proprio)
        random.seed(1)
        mazzo = [(v, s) for v in valori for s in SEMI]
        random.shuffle(mazzo)
        return mazzo

    mazzo_fisso = mazzo_del_gioco()

    def nuova_partita():
        random.seed(1)
        return _costruisci_gioco(classe, SEMI, valori, 1, list(mazzo_fisso), 1)

    # ── STOP immediato: deve restituire un GameResult non vinto
    try:
        esito = nuova_partita().gioca(stop_check=lambda: True)
        if not isinstance(esito, GameResult):
            problemi.append(f"con STOP immediato gioca() restituisce {type(esito).__name__}")
        elif esito.vinto:
            problemi.append("con STOP immediato gioca() segnala una vittoria")
    except Exception as exc:
        problemi.append(f"con STOP immediato gioca() solleva {exc!r}")

    # ── Partita completa con raccolta degli snapshot
    snapshot, copie = [], []

    def raccogli(s):
        snapshot.append(s)
        copie.append(_serializza(s))

    uscita = io.StringIO()
    esito = None
    with contextlib.redirect_stdout(uscita):
        try:
            kwargs = {"callback_snapshot": raccogli} if "callback_snapshot" in param_gioca else {}
            esito = nuova_partita().gioca(**kwargs)
        except Exception as exc:
            problemi.append(f"gioca() solleva {exc!r}")
    if uscita.getvalue():
        problemi.append("gioca() scrive su stdout")
    if esito is not None and not isinstance(esito, GameResult):
        problemi.append(f"gioca() restituisce {type(esito).__name__} invece di GameResult")
    if not snapshot:
        problemi.append("nessuno snapshot emesso")
        return problemi

    if "formato_snapshot" not in salta:
        chiavi = set().union(*(s.keys() for s in snapshot))
        if chiavi != {"zones", "mossa"}:
            problemi.append(f"chiavi dello snapshot: {sorted(chiavi)} (attese: mossa, zones)")
        zone_snap = set().union(*(s.get("zones", {}).keys() for s in snapshot))
        if zone_snap != {"tableau"}:
            problemi.append(f"snapshot['zones'] contiene {sorted(zone_snap)} (atteso solo tableau)")
        tab = set().union(*(s.get("zones", {}).get("tableau", {}).keys() for s in snapshot))
        if tab != {"type", "data"}:
            problemi.append(f"zones['tableau'] contiene {sorted(tab)} (attesi: data, type)")

    ultima = str(snapshot[-1].get("mossa", ""))
    if not (ultima == "VITTORIA!" or ultima.startswith("Perso:")):
        problemi.append(f"ultimo snapshot senza esito standard: {ultima!r}")
    cambiati = sum(1 for s, c in zip(snapshot, copie) if _serializza(s) != c)
    if cambiati:
        problemi.append(f"{cambiati}/{len(snapshot)} snapshot modificati dopo l'emissione "
                        f"(mancano copie in _build_snapshot)")
    return problemi


def verifica_gioco(nome: str) -> list[str]:
    """Restituisce l'elenco dei problemi trovati nel gioco `nome` (es. 'D_Otto')."""
    sorgente = giochi_installati.sorgente(nome)
    modulo = giochi_installati.modulo(nome)
    return controlli_statici(nome, modulo, sorgente) + controlli_dinamici(nome, modulo, sorgente)


def main(argv: list[str]) -> int:
    if argv:
        nomi = [a.removesuffix(".py").split("/")[-1] for a in argv]
    else:
        nomi = [n for n in giochi_installati.elenco() if re.match(r"[DS]_", n)]
    totale = 0
    for nome in nomi:
        problemi = verifica_gioco(nome)
        totale += len(problemi)
        stato = "OK" if not problemi else f"{len(problemi)} problemi"
        nota = " (eccezioni: " + ", ".join(sorted(ECCEZIONI[nome])) + ")" if nome in ECCEZIONI else ""
        print(f"{nome}: {stato}{nota}")
        for p in problemi:
            print(f"   - {p}")
    return 1 if totale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
