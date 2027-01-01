"""
core/configurazione_wizard.py
=============================
La configurazione di un gioco del wizard come dizionario (formato di
``GeneratoreGioco._snap()``), senza Qt: quella di un gioco nuovo, quella di un'analisi
completata e ripulita come farebbero i campi della finestra, e il generatore che la legge.

    config, note = analisi_gioco.analisi_a_config(analisi)
    codice = GeneratoreDaConfigurazione.da_esempio(config)._genera_codice()
"""

import copy
import re

from core import descrizione
from core.elementi_designer import (
    Elemento, TIPI_ELEMENTO, TIPI_NON_ZONA, elemento_da_zona, _zona_tipo,
)
from core.generatore_gioco import GeneratoreGioco
from core.vocabolario_wizard import (
    LAYOUT_TIPI, TIPI_DISPOSIZIONE, TIPI_MULTI, TIPI_SISTEMATE, TIPI_ZONA, _DISTRIB_COPERTE,
    _DISTRIB_SCHEMI, GENERI, _DSL_CONDIZIONI, _DSL_EFFETTI, _DSL_FINE_TIPI, _DSL_ZONE_TIPI, _LATI_CORNICE,
    _RISULTATI,
)
from core.lingua import testi, tr, traduci

TIPI_PARAMETRO = ["intero", "booleano", "scelta"]
METRICHE = ["vinte", "pct_vinte", "media", "std", "vmin", "vmax"]

#: i passi della costruzione e che cosa si fa in ognuno: (titolo, spiegazione)
PASSI = testi({
    "gioco": ("1 Gioco",
              "Leggi le regole e prova a giocare a mano qualche partita. Scrivi qui il nome "
              "(D_ se il giocatore non ha mai scelte, S_ se deve scegliere la mossa) e il mazzo; poi "
              "compila la descrizione, una sezione per volta, con parole tue."),
    "tavolo": ("2 Tavolo",
               "Come sono disposte le carte: ogni zona (tallone, scarto, colonne, basi…) diventa un "
               "attributo self.<nome> del gioco."),
    "distribuzione": ("3 Distribuzione",
                      "Come si distribuiscono le carte all'inizio: i passi si eseguono dall'alto in basso, "
                      "prendendo le carte dal mazzo mescolato. L'ultimo di solito è «resto»."),
    "mosse": ("4 Mosse",
              "Le mosse permesse, una regola per riga: da dove parte la carta, dove arriva, a "
              "quale condizione e con quale effetto. L'ordine conta: a parità, il gioco "
              "preferisce la regola più in alto."),
    "fine": ("5 Fine partita", "Quando la partita è vinta e quando è persa."),
    "strategia": ("6 Strategia",
                  "Come sceglie la mossa un gioco S_ (modello di ricerca), quali parametri si "
                  "possono cambiare nell'Analizzatore e quali statistiche mostrare."),
})


def passo(chiave: str) -> tuple:
    """(titolo, spiegazione) di un passo, nella lingua in uso."""
    return traduci(PASSI[chiave])


#: che cosa si scrive in un campo (suggerimenti della finestra, spiegazioni della pagina web)
AIUTI = testi({
    "distrib.carte":
        "N per n_carte e per_pila; carte della prima pila per scala",
    "distrib.coperte":
        "Carte distribuite coperte (per le zone a più pile)",
    "distrib.scelte":
        "scelte: carte («5», «A:*», «K:p») · in_fondo: valori · n_carte: «1>basi» devia quei "
        "valori · becco: zona delle basi",
    "distrib.schema":
        "resto: tutte le carte rimaste · n_carte: N carte in una pila · per_pila: N carte in "
        "ogni pila · scala: 1, 2, 3, … carte per pila",
    "distrib.zona":
        "Nome della zona (attributo self.*) che riceve le carte",
    "fine.zona":
        "Zona di riferimento o valore numerico",
    "meta.doppio":
        "Due mazzi mescolati insieme, tolti tutti gli Assi (es. S_Stella: 96 carte). Per due "
        "mazzi interi, Assi compresi, lascia la casella vuota e metti Mazzi = 2.",
    "meta.gioc":
        "Numero di giocatori (>1 abilita turni alternati)",
    "meta.mazzo_def":
        "Mazzo predefinito del parametro «Tipo mazzo» (quando sono spuntati sia 40 sia 52 "
        "carte)",
    "meta.motore":
        "Il motore con cui le simulazioni scelgono la mossa. «Motore BT standard» è il look-"
        "ahead generato qui; gli altri vengono da core/motori_bt.py. Per scegliere, "
        "confrontali sugli stessi mazzi: Strumenti → «Confronta motori BT…» (che può anche "
        "installare il migliore). «Sbircia il tallone» è nel menu Opzioni dell'Analizzatore.",
    "meta.n_mazzi":
        "Copie del mazzo mescolate insieme (es. Spider: 2 mazzi, o 8 copie di un solo seme)",
    "meta.nome":
        "Il nome riceve da solo il prefisso D_ (gioco deterministico, nessun modello BT) o S_"
        " (gioco con scelte, modello BT con look-ahead) e il suffisso _wiz",
    "meta.risultato":
        "Valore di una partita (0 = vittoria): {risultati}, con un eventuale « - N» (es. carte_rimaste - 4)",
    "meta.semi":
        "Semi del mazzo: c cuori, q quadri, f fiori, p picche (es. «c» per Spider a 1 seme)",
    "meta.senza":
        "Valori tolti dal mazzo (es. «Q,K», o «2,3,4,5,6» per il picchetto); con i semi dopo i "
        "due punti solo quelle carte: «J:cq,Q:cq,K:cq,A:cq» toglie figure e Assi rossi (Scoundrel)",
    "meta.forza":
        "Valori in punti diversi dal rango, per le regole coi vincoli «punti» e «deboli» (es. "
        "«A=14» quando l'Asso è la carta più alta); senza, Asso 1, Fante 11, Donna 12, Re 13",
    "meta.genere":
        "Il genere del gioco nei filtri dell'elenco dei giochi",
    "meta.jolly":
        "Jolly aggiunti al mazzo, in tutto (es. 2 per il mazzo da 54 carte); dove possono andare "
        "lo dicono le regole con la condizione «jolly»",
    "mosse.param":
        "Parametro opzionale: 13 per somma_target (8|11 = 8 con il mazzo da 40 carte, 11 con "
        "quello da 52), per le mosse dal tallone il valore predefinito del parametro "
        "carte_pescate (1 o 3), modificabile poi nell'Analizzatore",
    "params.max":
        "Valore massimo (parametri interi)",
    "params.min":
        "Valore minimo (parametri interi)",
    "zone.conta":
        "Solo per i contatori: cosa mostra (a_mano: lo aggiorna il codice scritto a mano; "
        "carte_rimaste; carte_uscite; mosse(<regola>): quante volte si è applicata la regola; "
        "punti(20:20): punti, con la partenza e il massimo, che le regole cambiano col vincolo «punti»)",
    "zone.lati":
        "Solo per le cornici: i lati del rettangolo con le pile, nell'ordine delle pile, "
        "ognuno con :pile facoltativo (es. sinistra:3,alto:10,destra:3 = aperta in basso, "
        "come il Crescent). Senza numeri le pile si ripartiscono secondo la forma della zona "
        "nel Designer.",
    "zone.n":
        "Numero di pile (solo per colonne, righe, griglia, circolare, cornice, flauto)",
    "zone.nome":
        "Nome della zona: l'attributo self.* che la contiene; le mosse, la distribuzione e la"
        " fine partita la citano con questo nome",
    "zone.sistemate":
        "Le carte di questa zona contano come sistemate (basi senza distinzione di seme, Buco"
        " nero): non sono più «carte rimaste»",
})


def aiuto(chiave: str) -> str:
    """Che cosa si scrive in un campo, nella lingua in uso."""
    if chiave == "meta.risultato":
        return tr(AIUTI[chiave], risultati=", ".join(_RISULTATI))
    return tr(AIUTI[chiave])


# ---------------------------------------------------------------------------
# Gioco nuovo: il tavolo predefinito (nella finestra, la casella del passo 2)
# ---------------------------------------------------------------------------

#: (nome, tipo, etichetta) delle zone
ZONE_PREDEFINITE = (("tallone", "pila", "Tallone"), ("tableau", "pila", "Tableau"),
                    ("pozzo", "pila", "Pozzo"), ("basi", "basi_seme", "Basi"))
#: (nome, da, da_zona, a, a_zona, condizione, param, effetto) delle mosse
MOSSE_PREDEFINITE = (
    ("gioca_su_pozzo", "cima(zona)", "tableau", "pozzo", "pozzo",
     "adiacente_rango", "", "scarta_in_pozzo"),
    ("pesca_tallone", "tallone", "tallone", "pozzo", "pozzo", "sempre", "", "nessuno"))
#: (zona, schema, carte, coperte) dei passi della distribuzione
DISTRIB_PREDEFINITA = (("tableau", "n_carte", 1, "nessuna"),
                       ("tallone", "resto", 1, "nessuna"))
#: posto di ogni zona predefinita nel Designer
POSTI_PREDEFINITI = {"tallone": (16, 16), "tableau": (112, 16),
                     "pozzo": (208, 16), "basi": (16, 144)}


def elementi_predefiniti() -> list[dict]:
    """I widget del Designer delle zone predefinite."""
    return [elemento_da_zona({"nome": nome, "tipo": tipo, "etichetta": etichetta},
                             *POSTI_PREDEFINITI[nome])
            for nome, tipo, etichetta in ZONE_PREDEFINITE]


def nome_libero(nome: str, usati) -> str:
    """«nome_2», «nome_3»…: il primo non ancora usato."""
    base = re.sub(r"_\d+$", "", nome)
    n = 2
    while f"{base}_{n}" in usati:
        n += 1
    return f"{base}_{n}"


def ha_tavolo_predefinito(zone: list) -> bool:
    """Ci sono tutte le zone predefinite, con il loro tipo."""
    righe = {(z["nome"], z["tipo"]) for z in zone}
    return all((nome, tipo) in righe for nome, tipo, _ in ZONE_PREDEFINITE)


def con_tavolo_predefinito(config: dict, acceso: bool, disegna: bool = True) -> dict:
    """La casella «Tavolo predefinito». Accesa: aggiunge le zone predefinite che mancano, con i
    loro widget (se ``disegna``), mosse, distribuzione e vittoria. Spenta: toglie quelle rimaste
    come erano. La configurazione ricevuta non cambia."""
    config = copy.deepcopy(config)
    zone, mosse, distrib, fine = (config[k] for k in ("zone", "mosse", "distrib", "fine"))
    if acceso:
        nomi = {z["nome"] for z in zone}
        zone += [riga_zona(*z) for z in ZONE_PREDEFINITE if z[0] not in nomi]
        nomi = {m["nome"] for m in mosse}
        mosse += [riga_mossa(dict(zip(_CAMPI_MOSSA, m))) for m in MOSSE_PREDEFINITE if m[0] not in nomi]
        nomi = {d["zona"] for d in distrib}
        distrib += [riga_distribuzione(dict(zip(("zona", "schema", "carte", "coperte"), d)))
                    for d in DISTRIB_PREDEFINITA if d[0] not in nomi]
        if not any(f["esito"] == "vittoria" for f in fine):
            fine.append(riga_fine({"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}))
        if disegna:
            righe, disegnate = {z["nome"] for z in zone}, {e["nome"] for e in config["designer"]}
            config["designer"] += [e for e in elementi_predefiniti()
                                   if e["nome"] in righe and e["nome"] not in disegnate]
        return config
    tipi = {(nome, tipo) for nome, tipo, _ in ZONE_PREDEFINITE}
    tolte = {z["nome"] for z in zone if (z["nome"], z["tipo"]) in tipi}
    mosse_loro = {(m[0], m[2], m[4]) for m in MOSSE_PREDEFINITE}
    passi_loro = {d[:2] for d in DISTRIB_PREDEFINITA}
    config["zone"] = [z for z in zone if z["nome"] not in tolte]
    config["mosse"] = [m for m in mosse if (m["nome"], m["da_zona"], m["a_zona"]) not in mosse_loro]
    config["distrib"] = [d for d in distrib if (d["zona"], d["schema"]) not in passi_loro]
    config["fine"] = [f for f in fine if (f["tipo"], f["zona"]) != ("basi_complete", "basi")]
    config["designer"] = [e for e in config["designer"] if e["nome"] not in tolte]
    return config


def conteggi_possibili(mosse: list) -> list:
    """Che cosa può contare un contatore: [(testo, valore del campo «conta»)]."""
    return ([(tr("A mano (lo aggiorna il codice scritto a mano)"), "a_mano"),
             (tr("Carte rimaste (0 = vittoria)"), "carte_rimaste"),
             (tr("Carte uscite (basi, scarti, fuori gioco)"), "carte_uscite"),
             (tr("Punti: partenza e massimo, li cambiano le regole"), "punti(20:20)")]
            + [(tr("Volte che si fa «{nome}»", nome=m['nome']), f"mosse({m['nome']})") for m in mosse]
            + [(tr("Ribaltamenti del pozzo fatti da «{nome}»", nome=m['nome']), f"ribaltamenti({m['nome']})")
               for m in mosse if GeneratoreGioco._regola_ribalta(m)])


#: campi di una mossa nell'ordine di MOSSE_PREDEFINITE
_CAMPI_MOSSA = ("nome", "da", "da_zona", "a", "a_zona", "condizione", "param", "effetto")


def nuova() -> dict:
    """La configurazione di un gioco nuovo."""
    return {
        "meta": {
            "nome": "", "desc": "", "bt": 0, "motore": "gioco", "m40": False, "m52": True,
            "mazzo_def": "52 carte", "doppio": False, "n_mazzi": 1, "semi": "cqfp", "gioc": 1,
            "vit_val": "0", "vit_lbl": "Vittoria", "asse_x": "Carte rimaste", "asse_y": "Frequenza",
            "risultato": "carte_rimaste", "metriche": dict.fromkeys(METRICHE, True), "layout": 0,
            "usa_builder_orig": False},
        "params": [
            {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "default": 100},
            {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "default": 2}],
        "zone": [dict(zip(("nome", "tipo", "etichetta"), z)) for z in ZONE_PREDEFINITE],
        "mosse": [dict(zip(_CAMPI_MOSSA, m)) for m in MOSSE_PREDEFINITE],
        "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"},
                 {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}],
        "distrib": [dict(zip(("zona", "schema", "carte", "coperte"), d)) for d in DISTRIB_PREDEFINITA],
        "designer": elementi_predefiniti(),
        "builder_originale": None,
        "analisi": None,
    }


# ---------------------------------------------------------------------------
# Righe: dal testo dei campi ai valori (le stesse per la finestra e per i dizionari)
# ---------------------------------------------------------------------------

def _intero(testo, altrimenti: int) -> int:
    try:
        return int(testo)
    except (TypeError, ValueError):
        return altrimenti


def _tra(valore, minimo: int, massimo: int) -> int:
    return max(minimo, min(massimo, int(valore)))


def _voce(valore, ammesse) -> str:
    """Il valore, o la prima voce della tendina se non è tra quelle ammesse."""
    return valore if valore in ammesse else ammesse[0]


def riga_parametro(chiave="", etichetta="", tipo="intero", default="", minimo=1, massimo=999999) -> dict:
    """Un parametro del gioco."""
    chiave = str(chiave).strip() or "param"
    voce = {"chiave": chiave, "etichetta": str(etichetta).strip() or chiave.capitalize(),
            "tipo": _voce(tipo, TIPI_PARAMETRO)}
    testo = str(default).strip()
    if voce["tipo"] == "intero":
        minimo = _intero(minimo, 1)
        return {**voce, "min": minimo, "max": max(minimo, _intero(massimo, 999999)),
                "default": _intero(testo, 100)}
    if voce["tipo"] == "booleano":
        return {**voce, "default": testo.lower() in ("true", "1", "yes", "si")}
    return {**voce, "opzioni": [testo or "opzione1", "opzione2"], "default": testo or "opzione1"}


def riga_zona(nome="", tipo="pila", etichetta="", n=7, conta="a_mano", lati="", disposizione="",
              sistemate=False) -> dict:
    """Una zona del tavolo, con i soli campi che valgono per il suo tipo."""
    d = {"nome": str(nome).strip() or "zona", "tipo": _voce(tipo, TIPI_ZONA),
         "etichetta": str(etichetta).strip()}
    if d["tipo"] in TIPI_MULTI:
        d["n"] = _tra(n or 7, 1, 104)       # trapunte e griglie con più posti di un mazzo
    if d["tipo"] == "contatore" and conta != "a_mano":
        d["conta"] = conta
    if d["tipo"] == "cornice":
        d["lati"] = str(lati).replace(" ", "") or _LATI_CORNICE[0]
    disposizione = str(disposizione).replace(" ", "")
    if d["tipo"] in TIPI_DISPOSIZIONE and disposizione not in ("", "normale"):
        d["disposizione"] = disposizione
    if d["tipo"] in TIPI_SISTEMATE and sistemate:
        d["sistemate"] = True
    return d


def riga_mossa(d: dict) -> dict:
    """Una regola di mossa."""
    return {"nome": d["nome"].strip() or "mossa",
            "da": _voce(d["da"], _DSL_ZONE_TIPI), "da_zona": d["da_zona"].strip(),
            "a": _voce(d["a"], _DSL_ZONE_TIPI), "a_zona": d["a_zona"].strip(),
            "condizione": _voce(d["condizione"], _DSL_CONDIZIONI),
            "op": _voce(d.get("op", ""), ("", "o", "e")),
            "condizione2": _voce(d.get("condizione2", "sempre"), _DSL_CONDIZIONI),
            "param": d["param"].strip(), "effetto": _voce(d["effetto"], _DSL_EFFETTI)}


def riga_distribuzione(d: dict) -> dict:
    """Un passo della distribuzione."""
    scelte = d.get("scelte", "").strip()
    return {"zona": d["zona"].strip(), "schema": _voce(d["schema"], _DISTRIB_SCHEMI),
            "carte": _tra(d["carte"] or 1, 1, 104), "coperte": _voce(d["coperte"], _DISTRIB_COPERTE),
            **({"scelte": scelte} if scelte else {})}


def riga_fine(d: dict) -> dict:
    """Una condizione di fine partita."""
    return {"esito": "vittoria" if d["esito"] == "vittoria" else "sconfitta",
            "tipo": _voce(d["tipo"], _DSL_FINE_TIPI), "zona": d["zona"].strip()}


def testo_descrizione(testo: str) -> str:
    """La descrizione nel formato a voci, con «da compilare» in quelle vuote; un testo in un
    altro formato resta com'è."""
    testo = str(testo or "").strip()
    voci = descrizione.leggi(testo)
    if voci is None and testo:
        return testo
    vuote = (descrizione.DA_COMPILARE, descrizione.NON_APPLICABILE)
    return descrizione.componi(
        {n: v for n, v in (voci or {}).items()
         if v not in vuote or (v == descrizione.NON_APPLICABILE and n not in descrizione.OBBLIGATORIE)},
        descrizione.DA_COMPILARE)


# ---------------------------------------------------------------------------
# Configurazione completa
# ---------------------------------------------------------------------------

def _meta_pulita(meta: dict) -> dict:
    from core.motori_bt import MOTORI
    m = dict(meta)
    m["desc"] = testo_descrizione(m["desc"])
    m["motore"] = m["motore"] if m["motore"] in MOTORI else "gioco"
    m["mazzo_def"] = _voce(m["mazzo_def"], ("52 carte", "40 carte"))
    m["n_mazzi"] = _tra(m["n_mazzi"] or 1, 1, 8)
    m["gioc"] = _tra(m["gioc"], 1, 4)
    m["semi"] = m["semi"] or "cqfp"
    m["genere"] = m.get("genere") if m.get("genere") in GENERI else ""
    m["metriche"] = {k: bool(m["metriche"].get(k, True)) for k in METRICHE}
    m["layout"] = m["layout"] if 0 <= m["layout"] < len(LAYOUT_TIPI) else 0
    return m


def _si_toccano(a: dict, b: dict) -> bool:
    return (a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
            and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"])


def allinea_designer(zone: list, designer: list, cambiate) -> list:
    """Il Designer dopo una modifica delle righe delle zone, per chi non ha la tela sotto mano:
    via gli elementi delle zone tolte; per le zone ``cambiate`` (nomi) etichetta, pile, lati e
    disposizione come nella riga, e un widget nuovo se è cambiato il tipo, nello stesso posto se
    ci sta. Le altre non si toccano: le loro pile possono stare su più file (18 pile, 6 per
    fila). Le zone senza elemento le aggiunge ``con_zone_mancanti``."""
    per_nome = {z["nome"]: z for z in zone}
    fermi, cambiati = [], []
    for e in copy.deepcopy(designer):
        z = per_nome.get(e["nome"])
        if e["tipo"] in TIPI_NON_ZONA:
            fermi.append(e)
        elif z is None:
            continue
        elif e["nome"] not in cambiate:
            fermi.append(e)
        elif (e.setdefault("props", {}).get("tipo_zona") or _zona_tipo(e["tipo"])) != z["tipo"]:
            cambiati.append(elemento_da_zona(z, e["x"], e["y"]))
        else:
            e["label"] = z.get("etichetta") or e.get("label", e["nome"])
            props = e["props"]
            if z["tipo"] == "contatore":
                props["conta"] = z.get("conta", "a_mano")
            if z["tipo"] in TIPI_MULTI:
                props["n"] = n = int(z.get("n", 7))
                if e["tipo"] == "griglia":
                    colonne = max(1, int(props.get("n_cols", 4)))
                    if colonne * int(props.get("n_rows", 1)) != n:
                        props["n_rows"] = -(-n // colonne)
            if z["tipo"] == "cornice":
                props["lati"] = z["lati"]
            if z.get("disposizione"):
                props["disposizione"] = z["disposizione"]
            else:
                props.pop("disposizione", None)
            fermi.append(e)
    for e in cambiati:
        if not any(_si_toccano(e, f) for f in fermi):
            fermi.append(e)
    return fermi


def completa(esempio: dict) -> dict:
    """Un esempio (``analisi_gioco.analisi_a_config``) completato con i valori di un gioco nuovo
    e ripulito: le voci sconosciute e i numeri fuori limite diventano quelli dei campi."""
    from ui.esporta_wizard import con_pulsanti_mancanti, con_zone_mancanti
    base = {**nuova(), "designer": []}
    config = copy.deepcopy({**base, **{k: v for k, v in esempio.items() if k != "meta"}})
    config["meta"] = _meta_pulita({**base["meta"], **copy.deepcopy(esempio.get("meta", {}))})
    config["designer"] = [
        d for d in con_pulsanti_mancanti(
            config["mosse"], con_zone_mancanti(config["zone"], config["designer"]))
        if d.get("tipo") in TIPI_ELEMENTO]
    config["params"] = [
        riga_parametro(d["chiave"], d["etichetta"], d["tipo"], d["default"],
                       d.get("min", 1), d.get("max", 999999))
        for d in config["params"] if d["chiave"] != "mostra_log"]   # tolto: non faceva nulla
    config["zone"] = [
        riga_zona(d["nome"], d["tipo"], d["etichetta"] or d["nome"].replace("_", " ").title(),
                  d.get("n", 7), d.get("conta", "a_mano"), d.get("lati", ""),
                  d.get("disposizione", ""), d.get("sistemate", False))
        for d in config["zone"]]
    config["mosse"] = [riga_mossa(d) for d in config["mosse"]]
    config["distrib"] = [riga_distribuzione(d) for d in config["distrib"]]
    config["fine"] = [riga_fine(d) for d in config["fine"]]
    generatore = GeneratoreDaConfigurazione(config)
    config["meta"]["nome"] = generatore._get_nome()
    for i, quante in generatore._carte_dei_resto():
        if quante is not None:
            config["distrib"][i]["carte"] = _tra(quante, 1, 104)
    return config


class GeneratoreDaConfigurazione(GeneratoreGioco):
    """Il generatore su una configurazione già completa (:func:`completa`)."""

    def __init__(self, config: dict):
        self.config = config
        self._builder_orig = config.get("builder_originale")
        self._analisi = config.get("analisi")

    @classmethod
    def da_esempio(cls, esempio: dict) -> "GeneratoreDaConfigurazione":
        """Il generatore di un'analisi convertita, dell'esempio o di un gioco esportato."""
        return cls(completa(esempio))

    def _meta(self, chiave: str):
        if chiave == "motore" and self._bt_corrente()["id"] != "lookahead_regole":
            return "gioco"
        return self.config["meta"].get(chiave, "")

    def _righe(self, quali: str) -> list[dict]:
        return copy.deepcopy(self.config[quali])

    def _elementi(self) -> list[Elemento]:
        return [Elemento.from_dict(d) for d in self.config["designer"]]
