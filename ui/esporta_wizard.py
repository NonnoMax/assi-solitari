"""
ui/esporta_wizard.py
====================
«Esporta in Wizard» (menu contestuale della lista dei giochi): ricava da un
gioco installato la configurazione del wizard, nello stesso formato di
``FinestraScaffoldGioco._snap()``.

Tre casi, dal più completo al meno completo:

1. Il gioco è stato generato dal wizard e contiene la riga
   ``# WIZARD-CONFIG: {...}``: la configurazione si rilegge per intero.
2. Il gioco è stato generato da una versione precedente del wizard: le righe
   di commento ``# MOSSA …`` e ``# VITTORIA se …`` danno regole e condizioni
   di fine; manca la distribuzione iniziale.
3. Il gioco è scritto a mano: da GIOCO_INFO si ricavano nome, descrizione,
   parametri, zone, output e tipo di mazzo; mosse, distribuzione e condizioni
   di fine vanno descritte nel wizard.
"""
import json
import os
import re
import textwrap

from core.output_config import _METRICHE_DISPONIBILI
from core.lingua import tr

#: Prefisso della riga che il wizard scrive in fondo al codice generato
MARCATORE = "# WIZARD-CONFIG: "

_RE_MOSSA = re.compile(
    r"#\s*MOSSA\s+(?P<nome>\S+)\s+(?P<da>\S+?)\((?P<da_zona>\w*)\)\s+->\s+"
    r"(?P<a>\S+?)\((?P<a_zona>\w*)\)\s+SE\s+(?P<cond>.+?)"
    r"(?:\s+PAR\s+(?P<param>\S+))?\s+EFF\s+(?P<eff>\S+)\s*$")
_RE_FINE = re.compile(r"#\s*(?P<esito>VITTORIA|SCONFITTA)\s+se\s+(?P<tipo>\w+)\((?P<zona>\w*)\)")


def riga_configurazione(snap: dict) -> str:
    """Riga di commento con la configurazione del wizard, da mettere nel codice generato."""
    return MARCATORE + json.dumps(snap, ensure_ascii=False, sort_keys=True)


def _sorgente(modulo) -> str:
    try:
        with open(modulo.__file__, encoding="utf-8") as f:
            return f.read()
    except (OSError, TypeError, AttributeError):
        return ""


def _nome_file(modulo) -> str:
    return os.path.splitext(os.path.basename(getattr(modulo, "__file__", "") or ""))[0] \
        or modulo.__name__.split(".")[-1]


def configurazione_da_gioco(modulo, tipi_zona, layout_tipi, bt_ids) -> tuple[dict, list[str], str]:
    """
    Configurazione del wizard ricavata da `modulo`.

    Restituisce (configurazione, note, provenienza): la configurazione ha le
    chiavi di _snap() (quelle assenti restano come sono nel wizard), le note
    dicono cosa non si è potuto ricavare, la provenienza è «completa»,
    «commenti» o «GIOCO_INFO».
    """
    sorgente = _sorgente(modulo)
    for riga in sorgente.splitlines():
        if riga.startswith(MARCATORE):
            try:
                return json.loads(riga[len(MARCATORE):]), [], "completa"
            except ValueError:
                break

    info = getattr(modulo, "GIOCO_INFO", {})
    note: list[str] = []
    nome = _nome_file(modulo)

    # ── Mazzo ─────────────────────────────────────────────────────────
    params_in = [p for p in info.get("input", []) if isinstance(p, dict)]
    scelta_mazzo = next((p for p in params_in if p.get("chiave") == "mazzo"
                         and p.get("tipo") == "scelta"), None)
    doppio = "VALORI_NO_ASSI" in sorgente
    if scelta_mazzo:
        m40 = m52 = True
    else:
        m40 = "VALORI40" in sorgente and "VALORI52" not in sorgente
        m52 = not m40

    # ── Parametri ─────────────────────────────────────────────────────
    params = []
    for p in params_in:
        if p is scelta_mazzo:
            continue   # il wizard lo rigenera dalle caselle 40/52 carte
        tipo = p.get("tipo", "intero")
        if tipo == "scelta":
            note.append(tr("Parametro «{chiave}»: il wizard tiene solo il valore "
                           "predefinito, non le opzioni {opzioni}.", chiave=p.get('chiave'), opzioni=p.get('opzioni')))
        params.append({"chiave": p.get("chiave", "param"),
                       "etichetta": p.get("etichetta", p.get("chiave", "")),
                       "tipo": tipo if tipo in ("intero", "booleano", "scelta") else "intero",
                       "default": p.get("default", "")})
    lk = any(p["chiave"] == "lookahead_max" for p in params)

    # ── Zone del tavolo ───────────────────────────────────────────────
    spec = info.get("tableau_spec", {}) or {}
    zone = []
    for z in spec.get("zone", []):
        tipo = z.get("tipo", "pila")
        if tipo not in tipi_zona:
            note.append(tr("Zona «{nome}»: il tipo «{tipo}» non è tra quelli del wizard, "
                           "messo «pila».", nome=z.get('nome'), tipo=tipo))
            tipo = "pila"
        zone.append({"nome": z.get("nome", "zona"), "tipo": tipo,
                     "etichetta": z.get("etichetta", ""), "n": int(z.get("n", 7) or 7)})
    layout = spec.get("layout", "colonne")
    if layout not in layout_tipi:
        note.append(tr("Layout «{layout}» non previsto dal wizard: messo «colonne».", layout=layout))
        layout = "colonne"

    # ── Output ────────────────────────────────────────────────────────
    out = info.get("output")
    meta = {
        "nome": nome,
        "desc": textwrap.dedent(str(info.get("descrizione", ""))).strip(),
        "bt": bt_ids.index("lookahead_regole") if lk else bt_ids.index("nessuno"),
        "m40": m40, "m52": m52, "doppio": doppio,
        "layout": layout_tipi.index(layout),
    }
    if out is not None:
        meta.update({
            "vit_val": "None" if getattr(out, "vittoria", 0) is None else str(out.vittoria),
            "vit_lbl": out.vittoria_label, "asse_x": out.asse_x, "asse_y": out.asse_y,
            "metriche": {k: k in out.metriche for k in _METRICHE_DISPONIBILI},
        })

    config = {"meta": meta, "params": params, "zone": zone,
              "mosse": [], "distrib": [], "fine": []}

    # ── Regole dai commenti di un gioco generato dal wizard ───────────
    for riga in sorgente.splitlines():
        m = _RE_MOSSA.search(riga)
        if m:
            cond = m["cond"].strip()
            op, cond2 = "", "sempre"
            for o in ("o", "e"):
                if f" {o} " in cond:
                    cond, cond2 = (s.strip() for s in cond.split(f" {o} ", 1))
                    op = o
                    break
            config["mosse"].append({
                "nome": m["nome"], "da": m["da"], "da_zona": m["da_zona"],
                "a": m["a"], "a_zona": m["a_zona"], "condizione": cond, "op": op,
                "condizione2": cond2, "param": m["param"] or "", "effetto": m["eff"]})
            continue
        f = _RE_FINE.search(riga)
        if f:
            config["fine"].append({"esito": f["esito"].lower(), "tipo": f["tipo"],
                                   "zona": f["zona"]})

    if config["mosse"]:
        provenienza = "commenti"
        note.insert(0, tr("Gioco generato da una versione precedente del wizard: regole e condizioni "
                          "di fine vengono dai commenti del codice, la distribuzione iniziale va "
                          "rifatta. Se il gioco è stato modificato a mano, quelle modifiche non ci "
                          "sono."))
    else:
        provenienza = "GIOCO_INFO"
        from core.vocabolario_wizard import nome_wizard
        meta["nome"] = nome_wizard(nome, lk)
        note.insert(0, tr("Gioco scritto a mano: dal codice si ricavano nome, descrizione, "
                          "parametri, zone del tavolo, output e tipo di mazzo. Distribuzione "
                          "iniziale, regole delle mosse e condizioni di fine vanno descritte nel "
                          "wizard."))
        note.insert(1, tr("Il nome è diventato {nome}, così «Salva e installa» non "
                          "sostituisce {nome2}, che resta com'è.", nome=meta['nome'], nome2=nome))
        from core import giochi_installati
        if giochi_installati.esiste(meta["nome"]):
            note.insert(2, tr("{nome} esiste già (la versione wizard di {nome2}): "
                              "«Salva e installa» lo sostituirebbe. Se vuoi tenerlo, cambia il "
                              "nome prima di installare.", nome=meta['nome'], nome2=nome))
        if lk:
            note.append(tr("{nome} ha un suo algoritmo di ricerca; il wizard propone il modello "
                           "generico «Look-ahead sulle regole del wizard».", nome=nome))
    return config, note, provenienza


def configurazione_completa(modulo, fase=lambda: None) -> tuple[dict, list[str], str, dict]:
    """
    Un gioco installato pronto per il wizard: :func:`configurazione_da_gioco` con il disegno
    del gioco, le pile e la distribuzione ricavate dal tavolo e le posizioni del Designer.

    Restituisce (configurazione, note, provenienza, rettangoli delle zone). ``fase`` è
    chiamata prima di ognuna delle quattro parti del lavoro.
    """
    from core.vocabolario_wizard import BT_MODELLI, LAYOUT_TIPI, TIPI_MULTI, TIPI_ZONA
    fase()
    config, note, provenienza = configurazione_da_gioco(
        modulo, TIPI_ZONA, LAYOUT_TIPI, [m["id"] for m in BT_MODELLI])
    fase()
    if not config.get("builder_originale"):
        # Il tavolo resta quello del gioco: si porta dietro il suo builder
        config["builder_originale"] = builder_del_gioco(modulo, config)
        config.setdefault("meta", {})["usa_builder_orig"] = bool(config["builder_originale"])
        if config["builder_originale"] and provenienza != "completa":
            note.append(
                tr("Tavolo: il wizard usa il builder del gioco "
                   "({nome}), quindi la disposizione delle carte è "
                   "quella della rigiocata. Quel builder legge i dati di _build_snapshot nel "
                   "formato del gioco originale: il codice generato deve produrli uguali. "
                   "Altrimenti togli la spunta «Disegna il tavolo come il gioco esportato» "
                   "(scheda 2 Tavolo) e usa il Designer.", nome=config['builder_originale']['nome']))
    if not config["builder_originale"]:
        note.append(tr("Tavolo: il gioco non usa un builder del tavolo registrato (ha un "
                       "widget suo nella scheda Partita): il tavolo è disegnato dal Designer."))
    fase()
    tab = _snapshot_iniziale(modulo, config)
    if provenienza != "completa" and tab:
        # Pile delle zone che il gioco non dichiara: quante ne ha davvero il tavolo
        dichiarate = {z.get("nome"): z.get("n") for z in
                      getattr(modulo, "GIOCO_INFO", {}).get("tableau_spec", {}).get("zone", [])}
        for z in config.get("zone", []):
            v = tab.get("data", {}).get(z["nome"])
            if z["tipo"] in TIPI_MULTI and not dichiarate.get(z["nome"]) \
                    and isinstance(v, list) and v:
                z["n"] = len(v)
        if not config.get("distrib"):
            config["distrib"], note_d = distribuzione_da_tavolo(config.get("zone", []), tab)
            note += note_d
    fase()
    rettangoli = rettangoli_zone(modulo, config)
    if not config.get("designer"):
        # Designer tavolo: le zone dove le mette il builder del gioco
        config["designer"] = designer_da_zone(config.get("zone", []), rettangoli)
        fuori = [z["nome"] for z in config.get("zone", []) if z["nome"] not in rettangoli]
        if fuori:
            note.append(tr("Designer tavolo: ") + ", ".join(fuori) + (
                tr(" non compare") if len(fuori) == 1 else tr(" non compaiono"))
                + tr(" nel tavolo disegnato dal gioco: messe in fila sotto le altre zone."))
    return config, note, provenienza, rettangoli


# ---------------------------------------------------------------------------
# Designer tavolo: posizioni delle zone ricavate dal builder del gioco
# ---------------------------------------------------------------------------

#: area del builder usata per misurare le zone, e area del Designer in cui riportarle
_MISURA_W, _MISURA_H = 900, 600
_DESIGNER_W, _DESIGNER_H, _MARGINE = 320, 380, 12   # area visibile del Designer nel wizard


def _classe_gioco(modulo):
    import inspect
    for v in vars(modulo).values():
        if inspect.isclass(v) and v.__module__ == modulo.__name__ and hasattr(v, "gioca"):
            return v
    return None


def _snapshot_iniziale(modulo, config):
    """
    Tavolo a inizio partita (snap["zones"]["tableau"]), o None se il gioco non
    lo produce nel formato a zone.

    È il primo snapshot che il gioco emette giocando, cioè il tavolo dopo la
    distribuzione iniziale, come nella rigiocata: molti giochi distribuiscono
    le carte in gioca() e non in __init__ (D_Otto riempie lì il tavolo). Se il
    gioco non ne emette, vale _build_snapshot() subito dopo la costruzione.
    Il mazzo è sempre lo stesso (seme 0), così misure e immagine coincidono.
    """
    import random
    from core.game_engine import _costruisci_gioco
    from giochi.costanti import SEMI, VALORI40, VALORI52
    classe = _classe_gioco(modulo)
    if classe is None or not hasattr(classe, "_build_snapshot"):
        return None
    meta = config.get("meta", {})
    valori = VALORI40 if meta.get("m40") and not meta.get("m52") else VALORI52
    stato = random.getstate()
    try:
        random.seed(0)
        gioco = _costruisci_gioco(classe, SEMI, valori, 1, None, 2)
        primo = []

        def ricevi(snap):
            if not primo and isinstance(snap, dict) and "zones" in snap:
                primo.append(snap)

        try:
            gioco.gioca(stop_check=lambda: bool(primo), callback_snapshot=ricevi)
        except Exception:
            pass
        if primo:
            return primo[0]["zones"]["tableau"]
        random.seed(0)
        gioco = _costruisci_gioco(classe, SEMI, valori, 1, None, 2)
        snap = gioco._build_snapshot("")
        return snap["zones"]["tableau"]
    except Exception:
        return None
    finally:
        random.setstate(stato)


def _perturbazioni(valore) -> list:
    """
    Valori diversi per una zona, per vedere quali nodi del builder le
    appartengono: vuota, piena di carte finte, con i posti svuotati… Se ne
    provano più d'uno perché un solo cambio può non toccare il disegno (8
    posti vuoti restano 8 posti vuoti anche togliendoli dalla lista).
    """
    carta = ("1", "c")
    if isinstance(valore, dict):
        piene = any(v for v in valore.values() if isinstance(v, list))
        return [{k: [] if isinstance(v, list) else v for k, v in valore.items()},
                {k: [carta] if isinstance(v, list) else v for k, v in valore.items()},
                {**valore, "c": [carta, carta]}] if valore or piene else [{"c": [carta]}]
    if isinstance(valore, list):
        if valore and isinstance(valore[0], list):
            return [[[] for _ in valore], [[carta] for _ in valore],
                    [list(p) + [carta] for p in valore]]
        return [[], [carta] * max(1, len(valore)), [None] * len(valore),
                list(valore) + [carta]]
    if isinstance(valore, (int, float)) and not isinstance(valore, bool):
        return [valore + 7]
    if valore is None:
        return [carta]
    return [None]


def _chiave_nodo(nodo) -> tuple:
    return tuple(sorted((k, repr(v)) for k, v in nodo.items()))


def rettangoli_zone(modulo, config) -> dict:
    """
    {nome zona: (x, y, w, h)} nelle coordinate del builder (_MISURA_W × _MISURA_H).

    Il builder del gioco disegna il tavolo iniziale; poi lo ridisegna cambiando
    una zona alla volta (svuotata, o con una carta finta se era vuota): i nodi
    che cambiano appartengono a quella zona, e il loro riquadro ne è la
    posizione. Le zone che il builder non mostra restano fuori.
    """
    from core import giochi_installati
    tab = _snapshot_iniziale(modulo, config)
    builder = giochi_installati.disegno(modulo)
    if not tab or builder is None:
        return {}
    data = tab.get("data", {}) or {}
    try:
        base = builder(tab, _MISURA_W, _MISURA_H)
    except Exception:
        return {}
    rettangoli = {}
    for z in config.get("zone", []):
        nome = z["nome"]
        if nome not in data:
            continue
        cambiati = set()
        for valore in _perturbazioni(data[nome]):
            try:
                dopo = {_chiave_nodo(n) for n in
                        builder({**tab, "data": {**data, nome: valore}}, _MISURA_W, _MISURA_H)}
            except Exception:
                continue
            cambiati |= {_chiave_nodo(n) for n in base} - dopo
        nodi = [n for n in base if _chiave_nodo(n) in cambiati
                and isinstance(n.get("x"), (int, float)) and isinstance(n.get("y"), (int, float))]
        if not nodi:
            continue
        def dim(n):
            w, h = n.get("size") or ((64, 48) if n.get("coricata") else (48, 64))
            return w, h
        x0 = min(n["x"] for n in nodi)
        y0 = min(n["y"] for n in nodi)
        x1 = max(n["x"] + dim(n)[0] for n in nodi)
        y1 = max(n["y"] + dim(n)[1] for n in nodi)
        rettangoli[nome] = (x0, y0, x1 - x0, y1 - y0, _conta_file(n["x"] for n in nodi),
                            _conta_file(n["y"] for n in nodi))
    return rettangoli


def _conta_file(coordinate, tolleranza: int = 12) -> int:
    """Quante colonne (o righe) distinte formano le coordinate, a meno di `tolleranza` pixel."""
    valori = sorted(coordinate)
    if not valori:
        return 0
    file, ultima = 1, valori[0]
    for v in valori[1:]:
        if v - ultima > tolleranza:
            file += 1
        ultima = v
    return file


def distribuzione_da_tavolo(zone: list, tab: dict | None) -> tuple[list, list]:
    """
    Passi della «Distribuzione iniziale» ricavati dal tavolo a inizio partita
    (primo snapshot del gioco): quante carte ha ogni zona, con le coperte se
    il gioco le indica in «<zona>_coperte». La zona pila più grande prende il
    resto del mazzo (il tallone), ed è distribuita per ultima.
    Restituisce (passi, note).
    """
    if not tab:
        return [], []
    data = tab.get("data", {}) or {}
    passi, note, singole = [], [], []

    def e_carta(c):
        return isinstance(c, (list, tuple)) and len(c) == 2 and all(isinstance(x, str) for x in c)

    for z in zone:
        nome, tipo, v = z["nome"], z["tipo"], data.get(z["nome"])
        if v is None or tipo in ("contatore", "basi_seme"):
            if tipo == "basi_seme" and isinstance(v, dict) and any(v.values()):
                pile = [p for p in v.values() if isinstance(p, list)]
                if all(len(p) == 1 and e_carta(p[0]) and p[0][0] == "1" for p in pile):
                    passi.insert(0, {"zona": nome, "schema": "assi", "carte": len(pile),
                                     "coperte": "nessuna"})
                else:
                    note.append(tr("Distribuzione: la zona «{nome}» parte con delle carte che non "
                                   "sono un asso per seme: da distribuire a mano.", nome=nome))
            continue
        if tipo in ("pila", "pila_coperta", "scarti") and isinstance(v, list):
            n = sum(1 for c in v if e_carta(c))
            if n:
                singole.append((n, nome, tipo))
        elif tipo in ("colonne", "righe", "griglia", "flauto_di_pan", "cornice") and isinstance(v, list):
            if v and all(isinstance(p, list) for p in v):
                conte = [sum(1 for c in p if e_carta(c)) for p in v]
            else:
                conte = [1 if e_carta(c) else 0 for c in v]   # posti con una carta o vuoti
            if not any(conte):
                continue
            if len(set(conte)) == 1:
                schema, n = "per_pila", conte[0]
            elif all(conte[i] == conte[0] + i for i in range(len(conte))):
                schema, n = "scala", conte[0]
            else:
                schema, n = "per_pila", max(conte)
                note.append(tr("Distribuzione: la zona «{nome}» ha pile di altezze diverse "
                               "{conte}; messo {n} per pila, da correggere.", nome=nome, conte=conte, n=n))
            coperte = "nessuna"
            cop = data.get(f"{nome}_coperte")
            if isinstance(cop, list) and len(cop) == len(conte) and any(cop):
                if all(c == max(n_ - 1, 0) for c, n_ in zip(cop, conte)):
                    coperte = "tranne_ultima"
                elif all(c == n_ for c, n_ in zip(cop, conte)):
                    coperte = "tutte"
            passi.append({"zona": nome, "schema": schema, "carte": n, "coperte": coperte})
        elif e_carta(v) or (isinstance(v, list) and any(e_carta(c) for c in v)):
            note.append(tr("Distribuzione: la zona «{nome}» ({tipo}) parte con delle carte: "
                           "da distribuire a mano.", nome=nome, tipo=tipo))
    if singole:
        resto = max(singole, key=lambda t: (t[2] == "pila_coperta", t[0]))
        for n, nome, tipo in singole:
            if (n, nome, tipo) != resto:
                passi.append({"zona": nome, "schema": "n_carte", "carte": n,
                              "coperte": "tutte" if tipo == "pila_coperta" else "nessuna"})
        passi.append({"zona": resto[1], "schema": "resto", "carte": resto[0],
                      "coperte": "tutte" if resto[2] == "pila_coperta" else "nessuna"})
    if passi:
        note.append(tr("Distribuzione: ricavata dal tavolo a inizio partita (quante carte ha ogni "
                       "zona). L'ordine in cui il gioco originale prende le carte dal mazzo può "
                       "essere diverso: per i giochi D_ conta, va controllato."))
    return passi, note


def _trasformazione(rettangoli: dict) -> tuple:
    """
    (x_min, y_min, scala, fondo): come le coordinate del builder diventano
    coordinate del Designer (x' = _MARGINE + (x - x_min) * scala); fondo è il
    bordo inferiore delle zone misurate nel Designer.
    """
    if not rettangoli:
        return 0, 0, 1.0, 0
    x_min = min(r[0] for r in rettangoli.values())
    y_min = min(r[1] for r in rettangoli.values())
    x_max = max(r[0] + r[2] for r in rettangoli.values())
    y_max = max(r[1] + r[3] for r in rettangoli.values())
    scala = min((_DESIGNER_W - 2 * _MARGINE) / max(1, x_max - x_min),
                (_DESIGNER_H - 2 * _MARGINE) / max(1, y_max - y_min), 1.0)
    return x_min, y_min, scala, _MARGINE + (y_max - y_min) * scala


def builder_del_gioco(modulo, config) -> dict | None:
    """
    Il builder con cui il gioco disegna il tavolo (lo stesso della rigiocata):
    {"nome": nome del gioco, "codice": sorgente della funzione}, o None se il gioco non
    ne ha uno. Il sorgente è letto dal file, così vale anche
    per un builder appena installato.
    """
    import ast
    import inspect
    from core import giochi_installati
    tab = _snapshot_iniziale(modulo, config)
    funzione = giochi_installati.disegno(modulo) if tab else None
    if funzione is None:
        return None
    try:
        with open(inspect.getsourcefile(funzione), encoding="utf-8") as f:
            sorgente = f.read()
        for nodo in ast.parse(sorgente).body:
            if isinstance(nodo, ast.FunctionDef) and nodo.name == funzione.__name__:
                righe = sorgente.splitlines()[nodo.lineno - 1:nodo.end_lineno]
                return {"nome": giochi_installati.nome_file(modulo), "codice": "\n".join(righe)}
    except (OSError, TypeError, SyntaxError):
        pass
    return None


def immagine_tavolo(modulo, config, rettangoli: dict):
    """
    Il tavolo iniziale del gioco, disegnato come nella scheda Partita, con ogni
    zona riportata dentro il suo riquadro del Designer (il builder stira le
    distanze ma non le carte: una scala sola non le farebbe coincidere):
    (QPixmap, x, y) da passare a CanvasDesigner.imposta_sfondo, o None.
    """
    from PyQt6.QtCore import Qt, QRectF
    from PyQt6.QtGui import QPainter, QPixmap
    tab = _snapshot_iniziale(modulo, config)
    if not tab or not rettangoli:
        return None
    try:
        from ui.output_panel import _TavoloNodi
        tavolo = _TavoloNodi()
        # i nodi alle stesse coordinate dei rettangoli (senza la scala della scheda Partita)
        nodi = tavolo._layout.build({"zones": {"tableau": tab}, "mossa": ""},
                                    _MISURA_W, _MISURA_H)
        tavolo.resize(_MISURA_W, _MISURA_H)
        tavolo.aggiorna({"nodi": nodi, "mossa": ""})
        tavolo.resize(max(_MISURA_W, int(max(r[0] + r[2] for r in rettangoli.values())) + 8),
                      max(_MISURA_H, int(max(r[1] + r[3] for r in rettangoli.values())) + 8))
        immagine = tavolo.grab()
        tavolo.deleteLater()
    except Exception:
        return None
    x_min, y_min, scala, _ = _trasformazione(rettangoli)
    riquadri = {d.get("nome"): QRectF(d["x"], d["y"], d["w"], d["h"])
                for d in config.get("designer", [])}
    zone = {n: QRectF(*r[:4]) for n, r in rettangoli.items()}
    # una zona disegnata dentro un'altra (il Sultano tra le basi) è già nel suo ritaglio
    zone = {n: r for n, r in zone.items()
            if not any(m != n and a.contains(r) and a != r for m, a in zone.items())}
    pezzi = []                                  # (ritaglio, riquadro)
    for nome, r in zone.items():
        box = riquadri.get(nome)
        if box is None:
            box = QRectF(_MARGINE + (r.x() - x_min) * scala, _MARGINE + (r.y() - y_min) * scala,
                         r.width() * scala, r.height() * scala)
        pezzi.append((r, box.adjusted(2, 2, -2, -2)))
    if not pezzi:
        return None
    misure = [min(b.width() / r.width(), b.height() / r.height()) for r, b in pezzi]
    comune = sorted(misure)[len(misure) // 2]   # carte di misura simile in tutte le zone
    tela = QPixmap(int(max(b.right() for _, b in pezzi)) + 4,
                   int(max(b.bottom() for _, b in pezzi)) + 4)
    tela.fill(Qt.GlobalColor.transparent)
    p = QPainter(tela)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    dpr = immagine.devicePixelRatio()
    for (r, box), misura in zip(pezzi, misure):
        s = min(misura, comune)
        dove = QRectF(0, 0, r.width() * s, r.height() * s)
        dove.moveCenter(box.center())
        sorgente = QRectF(r.x() * dpr, r.y() * dpr, r.width() * dpr, r.height() * dpr)
        p.drawPixmap(dove, immagine, sorgente)
    p.end()
    return tela, 0, 0


def con_pulsanti_mancanti(mosse: list, designer: list) -> list:
    """Il Designer con un elemento «pulsante» anche per le regole che sul tavolo ne hanno
    uno (Conta di Cribbage, Mescola…) e non sono disegnate: così si vede e si sposta."""
    from core.partita_mano import regola_a_pulsante
    presenti = {str(d.get("props", {}).get("azione", "")).replace("-", "_")
                for d in designer if d.get("tipo") == "pulsante"}
    mancanti = [m["nome"].replace("-", "_") for m in mosse if regola_a_pulsante(m)]
    mancanti = [n for n in dict.fromkeys(mancanti) if n not in presenti]
    if not mancanti or not designer:
        return designer
    out = list(designer)
    y = max(d["y"] + d["h"] for d in designer) + _MARGINE
    for i, nome in enumerate(mancanti):
        out.append({"tipo": "pulsante", "nome": f"pulsante_{nome}",
                    "label": nome.replace("_", " ").capitalize(),
                    "x": _MARGINE + i * 110, "y": y, "w": 96, "h": 32, "props": {"azione": nome}})
    return out


def con_zone_mancanti(zone: list, designer: list) -> list:
    """Il Designer con un elemento anche per le zone che non ne hanno (un'analisi senza
    «posizione» per una zona): in fila sotto le altre, così si vedono e si possono spostare."""
    presenti = {d.get("nome") for d in designer}
    mancanti = [z for z in zone if z["nome"] not in presenti]
    if not mancanti or not designer:
        return designer          # Designer vuoto: resta la disposizione automatica
    sotto = max(d["y"] + d["h"] for d in designer) + _MARGINE
    nuovi = designer_da_zone(mancanti, {})
    for e in nuovi:
        e["y"] += sotto - _MARGINE
    return list(designer) + nuovi


def designer_da_zone(zone: list, rettangoli: dict) -> list:
    """
    Elementi del Designer per le zone: nella posizione misurata dal builder,
    riportata all'area del Designer; le altre in fila sotto.
    """
    from core.elementi_designer import elemento_da_zona
    elementi = []
    x_min, y_min, scala, fondo = _trasformazione(rettangoli)
    x_libero, y_libero = _MARGINE, fondo + 2 * _MARGINE if rettangoli else _MARGINE
    altezza_riga = 0
    for z in zone:
        r = rettangoli.get(z["nome"])
        if r:
            x, y, w, h = r[:4]
            elementi.append(elemento_da_zona(
                z, _MARGINE + (x - x_min) * scala, _MARGINE + (y - y_min) * scala,
                w * scala, h * scala, forma=r[4:6] if len(r) >= 6 else None))
        else:
            e = elemento_da_zona(z, x_libero, y_libero)
            if x_libero > _MARGINE and x_libero + e["w"] > _DESIGNER_W:
                # non ci sta più nella riga: si va a capo, sotto la riga più alta
                x_libero, y_libero = _MARGINE, y_libero + altezza_riga + _MARGINE
                altezza_riga = 0
                e = elemento_da_zona(z, x_libero, y_libero)
            elementi.append(e)
            x_libero += e["w"] + _MARGINE
            altezza_riga = max(altezza_riga, e["h"])
    return elementi
