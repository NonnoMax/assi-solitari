"""
web/wizard.py
=============
Il wizard nella pagina: la configurazione di un gioco sta nel browser, qui si legge, si completa
e si trasforma in codice con lo stesso generatore della finestra (``core/generatore_gioco.py``).

La configurazione ha il formato di ``core/configurazione_wizard.py``, con due differenze:
``descrizione`` ha le voci separate (None se il testo non è nel formato a voci), e al posto del
disegno del gioco aperto c'è ``base``, il nome del gioco: dalla pagina non arriva mai codice.

«Prova il gioco» carica il gioco da un file temporaneo e gli dà un nome (``prova-…``) con cui la
pagina lo usa come gli altri, senza installarlo.
"""
import hashlib
import json
import os
import re
import tempfile

from core import azioni_pulsante, descrizione, giochi_installati
from core.configurazione_wizard import (AIUTI, aiuto, passo, METRICHE, PASSI, TIPI_PARAMETRO, GeneratoreDaConfigurazione,
                                        allinea_designer, completa, con_tavolo_predefinito,
                                        conteggi_possibili, ha_tavolo_predefinito, nuova,
                                        riga_distribuzione, riga_fine, riga_mossa, riga_parametro,
                                        riga_zona)
from core.elementi_designer import (TIPI_ELEMENTO, TIPI_NON_ZONA, _TIPO_ICON, _TIPO_LABEL, _TIPO_PROPS,
                                    _TIPO_SIZE, _zona_tipo, chiave_regola, elemento_da_zona,
                                    pile_del_widget)
from core.motori_bt import MOTORI
from core.output_config import DESCRIZIONI_METRICHE
from core.partita_mano import motivo_non_giocabile, regola_a_pulsante
from core.tavolo_mano import _ALTO_CONTATORE
from core.vocabolario_wizard import (BT_MODELLI, GENERI, LAYOUT_TIPI, TIPI_DISPOSIZIONE, TIPI_MULTI,
                                     TIPI_SISTEMATE)
from core.lingua import testi, tr, traduci
from ui import analisi_gioco, glossario_mosse, palette
from ui.esporta_wizard import con_pulsanti_mancanti, configurazione_completa, designer_da_zone
from web import mano
from web.rifiuto import Rifiuto

#: come comincia il nome con cui la pagina chiama un gioco in prova
PROVA = "prova-"
#: giochi in prova che si tengono
PROVE_TENUTE = 12
#: righe ammesse in una configurazione (la più lunga dei giochi forniti ne ha meno di 40)
RIGHE_MASSIME = 300


# =============================================================================
# Vocabolario: le voci delle tendine e le spiegazioni dei campi
# =============================================================================

_CAMPI_MOSSA = dict(zip(("nome", "da", "da_zona", "a", "a_zona", "condizione", "op", "condizione2",
                         "param", "effetto"), (testo for _, _, testo in glossario_mosse.CAMPI)))


def _palette_widget() -> list:
    """I widget della palette: l'elemento del Designer e la riga di zona che ne nascono."""
    significati = {v: d for v, d, _ in analisi_gioco.vocabolario()["zone.tipo"]}
    widget = []
    for tipo in TIPI_ELEMENTO:
        nome, props, zona = _TIPO_LABEL[tipo], dict(_TIPO_PROPS.get(tipo, {})), None
        if tipo not in TIPI_NON_ZONA:
            tipo_zona = props["tipo_zona"] = _zona_tipo(tipo)
            if tipo_zona in TIPI_MULTI:
                props["n"] = pile_del_widget(props)
            zona = riga_zona(tipo, tipo_zona, nome, props.get("n", 7), props.get("conta", "a_mano"),
                             props.get("lati", ""))
        w, h = _TIPO_SIZE[tipo]
        widget.append({"nome": nome, "icona": _TIPO_ICON[tipo], "colore": palette.TINTE_WIDGET[tipo],
                       "che": tr(significati.get(zona["tipo"], "")) if zona else
                       tr("Pulsante della partita: ridistribuisce, mescola, semina… e crea la sua regola."),
                       "elemento": {"tipo": tipo, "nome": tipo, "label": nome, "x": 16, "y": 16, "w": w,
                                    "h": h, "props": props}, "zona": zona})
    return widget


def vocabolario() -> dict:
    """Tutto quello che serve alla pagina per disegnare i campi, uguale per ogni gioco."""
    parametri = {"mosse.da": glossario_mosse.PAR_SORGENTI,
                 "mosse.condizione": glossario_mosse.PAR_CONDIZIONI,
                 "mosse.effetto": glossario_mosse.PAR_EFFETTI}
    voci = {campo: [{"v": v, "d": tr(d), **({"par": tr(p)} if (p := parametri.get(campo, {}).get(v)) else {}),
                     **({} if generato else {"a_mano": True})} for v, d, generato in elenco]
            for campo, elenco in analisi_gioco.vocabolario().items()}
    voci["mosse.op"] = [{"v": v, "d": tr(d)} for v, d in glossario_mosse.OPERATORI.items()]
    voci["params.tipo"] = [{"v": v, "d": ""} for v in TIPI_PARAMETRO]
    voci["fine.esito"] = [{"v": "vittoria", "d": tr("la partita è vinta")}, {"v": "sconfitta", "d": tr("la partita è persa")}]
    return {
        "voci": voci,
        "passi": [{"id": k, "titolo": passo(k)[0], "testo": passo(k)[1]} for k in PASSI],
        "aiuti": {**{k: aiuto(k) for k in AIUTI}, **{f"mosse.{k}": tr(v) for k, v in _CAMPI_MOSSA.items()},
                  "mosse.param": tr(_CAMPI_MOSSA["param"]),
                  "meta.motore": tr("Il motore con cui le simulazioni scelgono la mossa. Provando il gioco lo si "
                                    "può cambiare e confrontare sugli stessi mazzi, con lo stesso seme.")},
        "modelli": [{"id": m["id"], "nome": tr(m["label"]), "testo": tr(m["desc"]), "lk": m["lk"]} for m in BT_MODELLI],
        "motori": [{"id": m.id, "nome": f"{m.sigla}  {tr(m.nome)}", "testo": tr(m.breve)} for m in MOTORI.values()],
        "layout": LAYOUT_TIPI,
        "generi": [{"v": "", "nome": tr("Solitario"), "d": ""}] + [{"v": k, "nome": tr(t), "d": ""} for k, t in GENERI.items()],
        "metriche": {k: tr(DESCRIZIONI_METRICHE.get(k, "")) for k in METRICHE},
        "descrizione": [{"titolo": tr(t), "voci": [{"nome": v, "etichetta": tr(v), "che": tr(che), "esempio": tr(descrizione.ESEMPI.get(v, "")),
                                                "obbligatoria": v in descrizione.OBBLIGATORIE}
                                               for v, che in voci_.items()]}
                        for t, voci_ in descrizione.FORMATO.items()],
        "non_applicabile": descrizione.NON_APPLICABILE,
        "tipi": {"pile": TIPI_MULTI, "disposizione": TIPI_DISPOSIZIONE, "sistemate": TIPI_SISTEMATE},
        "righe": {"params": riga_parametro("param", "Parametro", default="1"),
                  "zone": riga_zona("zona", etichetta="Zona"),
                  "mosse": riga_mossa({"nome": "mossa", "da": "cima(zona)", "da_zona": "", "a": "pozzo", "a_zona": "",
                                       "condizione": "sempre", "param": "", "effetto": "nessuno"}),
                  "distrib": riga_distribuzione({"zona": "tallone", "schema": "resto", "carte": 1, "coperte": "nessuna"}),
                  "fine": riga_fine({"esito": "vittoria", "tipo": "zona_vuota", "zona": ""})},
        "palette": _palette_widget(),
        "azioni": [{"chiave": a.chiave, "etichetta": a.etichetta, "regola": a.regola,
                    "spiegazione": tr(a.spiegazione), "a_mano": traduci(a.a_mano), "aiuto_param": tr(a.aiuto_param),
                    "con_attesa": a.attesa is not None,
                    "ruoli": [{"chiave": r.chiave, "etichetta": tr(r.etichetta), "tipo": r.tipi[0],
                               "facoltativo": r.facoltativo} for r in a.ruoli]}
                   for a in azioni_pulsante.AZIONI],
        "nuovo": _per_la_pagina(completa({**nuova(), "designer": []})),
    }


def _per_la_pagina(config: dict) -> dict:
    """La configurazione come la tiene la pagina: descrizione a voci, niente codice."""
    config = {k: v for k, v in config.items() if k != "builder_originale"}
    testo = config["meta"]["desc"]
    voci = descrizione.leggi(testo) if testo.strip() else dict.fromkeys(descrizione.VOCI, "")
    config["descrizione"] = voci and {k: "" if v == descrizione.DA_COMPILARE else v for k, v in voci.items()}
    config["meta"] = {k: v for k, v in config["meta"].items() if k != "usa_builder_orig"}
    return config


# =============================================================================
# Dalla pagina alla configurazione
# =============================================================================

_NOME = r"[A-Za-z_]\w*"
_NOMI = r"[\w ,.:;|+>*()=-]*"           # zone separate da virgola, con i loro valori
#: campi che entrano nel codice: (righe, campo) -> (forma ammessa, che cosa si può scrivere)
_FORME = {
    ("params", "chiave"): (_NOME, testi("lettere, cifre e _, senza spazi")),
    ("zone", "nome"): (_NOME, testi("lettere, cifre e _, senza spazi")),
    ("zone", "conta"): (_NOMI, testi("una voce dell'elenco")),
    ("zone", "lati"): (_NOMI, testi("lati e numeri di pile")),
    ("zone", "disposizione"): (_NOMI, testi("una voce dell'elenco, o numeri")),
    ("mosse", "nome"): (r"[A-Za-z_][\w-]*", testi("lettere, cifre, _ e -, senza spazi")),
    ("mosse", "da_zona"): (_NOMI, testi("nomi di zone")),
    ("mosse", "a_zona"): (_NOMI, testi("nomi di zone")),
    ("distrib", "zona"): (_NOMI, testi("il nome di una zona")),
    ("fine", "zona"): (_NOMI, testi("nomi di zone o numeri")),
    ("meta", "vit_val"): (r"\s*(None|-?\d+)?\s*", testi("un numero")),
    ("meta", "risultato"): (_NOMI, testi("una voce dell'elenco")),
    ("meta", "senza"): (r"[\w ,;:]*", testi("valori separati da virgola")),
    ("meta", "forza"): (r"[\w ,;=]*", testi("valori con i loro punti, es. A=14")),
    ("meta", "genere"): (r"\w*", testi("una voce dell'elenco")),
}
#: testi liberi: tutto, tranne quello che spezzerebbe la riga di codice in cui finiscono
_LIBERO = (r'[^"\\\x00-\x1f\x7f\u2028\u2029]*', testi("un testo senza virgolette doppie né barre \\"))
_TITOLI = testi({"params": "Parametro", "zone": "Zona", "mosse": "Mossa", "distrib": "Distribuzione, passo",
           "fine": "Fine partita, riga", "meta": "", "designer": "Designer, elemento"})


def _controlla_testi(quali: str, riga: dict, dove: str) -> list[str]:
    problemi = []
    for campo, valore in riga.items():
        if isinstance(valore, str) and campo != "desc":
            forma, che = _FORME.get((quali, campo), _LIBERO)
            if not re.fullmatch(forma, valore):
                problemi.append(tr("{dove}: «{valore}» non va bene, serve {che}.",
                                   dove=dove, valore=valore[:40], che=tr(che)).lstrip(": "))
        elif isinstance(valore, dict):          # le proprietà di un elemento del Designer
            problemi += _controlla_testi(quali, valore, dove)
        elif isinstance(valore, list) or valore is not None and not isinstance(valore, (str, int, float)):
            problemi.append(tr("{dove}: valore non previsto in «{campo}».", dove=dove, campo=campo))
    return problemi


def _configurazione(dati: dict) -> tuple[dict | None, list[str]]:
    """(configurazione completa, problemi nei testi): con dei problemi il codice non si scrive."""
    arrivata = dati.get("config")
    if not isinstance(arrivata, dict) or not isinstance(arrivata.get("meta"), dict):
        raise Rifiuto(tr("Configurazione non valida."))
    config = {"meta": dict(arrivata["meta"]), "analisi": arrivata.get("analisi")}
    problemi = _controlla_testi("meta", config["meta"], "")
    voci = arrivata.get("descrizione")
    if isinstance(voci, dict):
        config["meta"]["desc"] = descrizione.componi(
            {k: str(v) for k, v in voci.items() if k in descrizione.VOCI}, descrizione.DA_COMPILARE)
    config["meta"]["desc"] = str(config["meta"].get("desc", ""))
    for quali in ("params", "zone", "mosse", "distrib", "fine", "designer"):
        righe = arrivata.get(quali)
        if not isinstance(righe, list) or len(righe) > RIGHE_MASSIME or not all(isinstance(r, dict) for r in righe):
            raise Rifiuto(tr("Configurazione non valida."))
        for i, r in enumerate(righe, 1):
            nome = r.get("nome") or r.get("chiave") or i
            problemi += _controlla_testi(quali, r, f"{tr(_TITOLI[quali])} " + tr("«{nome}»", nome=nome) if nome != i else f"{tr(_TITOLI[quali])} {i}")
        config[quali] = righe
    for quali, chiave in (("params", "chiave"), ("zone", "nome"), ("mosse", "nome")):
        nomi = [str(r.get(chiave, "")).strip().replace("-", "_") for r in config[quali]]
        problemi += [tr("{titoli}: il nome «{n}» è usato {count} volte.",
                        titoli=tr(_TITOLI[quali]), n=n, count=nomi.count(n))
                     for n in dict.fromkeys(nomi) if nomi.count(n) > 1]
    if problemi:
        return None, problemi
    cambiate = dati.get("cambiate")
    try:
        config["designer"] = allinea_designer([riga_zona(**{k: v for k, v in z.items() if k in _CAMPI_ZONA})
                                               for z in config["zone"]], config["designer"],
                                              cambiate if isinstance(cambiate, list) else [])
        return completa(config), []
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise Rifiuto(tr("Configurazione non valida ({name}: {errore}).", name=type(e).__name__, errore=e)) from None


_CAMPI_ZONA = ("nome", "tipo", "etichetta", "n", "conta", "lati", "disposizione", "sistemate")
_disegni: dict = {}


def _disegno(modulo) -> dict | None:
    """Il disegno del tavolo del gioco aperto, finché le sue zone restano quelle."""
    if modulo is None:
        return None
    if _disegni.get("modulo") is not modulo:
        apri(modulo)
    return _disegni["disegno"]


def apri(modulo) -> dict:
    """Un gioco installato da modificare: configurazione, note e ``base``."""
    config, note, _, _ = configurazione_completa(modulo)
    config = completa(config)
    # il disegno di prima si usa solo se il gioco lo usa: può averlo ancora, ma spento
    disegno = config["builder_originale"] if config["meta"]["usa_builder_orig"] else None
    _disegni.update(modulo=modulo, disegno=disegno)
    return {"config": _per_la_pagina(config), "note": note,
            "base": giochi_installati.nome_file(modulo) if disegno else None}


def importa(dati: dict) -> dict:
    """Un gioco da un file: l'analisi JSON che scrivono :func:`esporta` e l'applicazione."""
    try:
        config, note = analisi_gioco.analisi_a_config(dati.get("analisi"))
        config = _per_la_pagina(completa(config))
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
        raise Rifiuto(tr("Il file non è l'analisi di un gioco: {errore}", errore=e)) from None
    return {"config": config, "note": note, "base": None}


def esporta(dati: dict) -> dict:
    """Il gioco come file da scaricare, che si riapre qui o nell'applicazione («Importa analisi»)."""
    config, problemi = _configurazione(dati)
    if problemi:
        raise Rifiuto(tr("Il gioco non si può scaricare. ") + " ".join(problemi))
    config["builder_originale"], config["meta"]["usa_builder_orig"] = None, False
    analisi = analisi_gioco.config_a_analisi(GeneratoreDaConfigurazione(config)._snap())
    return {"file": config["meta"]["nome"] + ".json",
            "testo": json.dumps(analisi, ensure_ascii=False, indent=2) + "\n"}


def _genera(dati: dict, base) -> tuple[GeneratoreDaConfigurazione | None, str, list[str]]:
    config, problemi = _configurazione(dati)
    if config is None:
        return None, "", problemi
    config["builder_originale"] = _disegno(base)
    config["meta"]["usa_builder_orig"] = bool(config["builder_originale"])
    generatore = GeneratoreDaConfigurazione(config)
    try:
        return generatore, generatore._genera_codice(), []
    except Exception as e:      # come nella finestra: un gioco a metà può non avere ancora un codice
        return generatore, "", [tr("Il codice non si può ancora scrivere: {errore}", errore=e)]


def genera(dati: dict, base=None) -> dict:
    """Il codice del gioco e che cosa resta da fare. ``base`` è il modulo del gioco aperto."""
    generatore, codice, errori = _genera(dati, base)
    if generatore is None:
        return {"errori": errori}
    config = generatore.config
    return {
        "nome": config["meta"]["nome"], "errori": errori, "codice": codice,
        "designer": config["designer"],
        "resti": dict(generatore._carte_dei_resto()),
        "a_pulsante": [chiave_regola(m["nome"]) for m in config["mosse"] if regola_a_pulsante(m)],
        "conteggi": conteggi_possibili(config["mosse"]),
        "predefinito": ha_tavolo_predefinito(config["zone"]),
        "frasi": [glossario_mosse.descrizione_mossa(m) for m in config["mosse"]],
        "manca": {} if errori else {
            "descrizione": [p.removeprefix("descrizione: ") for p in generatore._problemi_descrizione(codice)],
            "configurazione": generatore._limiti_configurazione(),
            "codice": generatore._da_completare_nel_codice(codice)},
    }


# =============================================================================
# Designer: il tavolo della partita a mano, con il riquadro di ogni zona
# =============================================================================

def pulsante(dati: dict) -> dict:
    """«Configura il pulsante» per l'elemento ``nome`` del Designer. Senza ``scelta``: le scelte
    proposte per ogni azione; con ``scelta``: la regola e le zone che ne nascono."""
    config, problemi = _configurazione(dati)
    if problemi:
        raise Rifiuto(tr("Prima correggi: ") + " ".join(problemi))
    zone, mosse, elementi = config["zone"], config["mosse"], config["designer"]
    elemento = next((e for e in elementi if e["nome"] == dati.get("nome") and e["tipo"] == "pulsante"), None)
    if elemento is None:
        raise Rifiuto(tr("Questo pulsante non è più sul tavolo."))
    posto = azioni_pulsante.regola_del_pulsante(elemento, mosse)
    regola = None if posto is None else mosse[posto]
    proposte = {a.chiave: azioni_pulsante.proposta(a, [(z["nome"], z["tipo"]) for z in zone], regola)
                for a in azioni_pulsante.AZIONI}
    scelta = dati.get("scelta")
    if scelta is None:
        return {"azioni": proposte, "attuale": regola["effetto"] if regola and regola["effetto"] in proposte else None}
    azione = azioni_pulsante.azione(scelta.get("azione")) if isinstance(scelta, dict) else None
    scelte = scelta.get("zone") if azione else None
    if not isinstance(scelte, dict) or not isinstance(scelta.get("param", ""), str):
        raise Rifiuto(tr("Scelta non valida."))
    for r in azione.ruoli:
        s = scelte.get(r.chiave)
        if not (s is None or (s == "" and r.facoltativo) or s in proposte[azione.chiave]["ruoli"][r.chiave]["adatte"]):
            raise Rifiuto(tr("{etichetta}: la zona scelta non va bene.", etichetta=tr(r.etichetta)))
    if azioni_pulsante.zone_doppie(scelte.values()):
        raise Rifiuto(tr("La stessa zona è scelta due volte."))
    nuovo = azioni_pulsante.componi(azione, scelte, azione.attesa is not None and bool(scelta.get("attesa")),
                                    scelta.get("param", ""), elemento, [z["nome"] for z in zone], mosse, elementi)
    nuovi = []
    for z in nuovo["zone"]:
        nuovi.append(elemento_da_zona(z, 16, max(e["y"] + e["h"] for e in elementi + nuovi) + 16))
    return {"zone": [riga_zona(**z) for z in nuovo["zone"]], "regola": riga_mossa(nuovo["regola"]),
            "posto": nuovo["posto"], "elementi": nuovi, "etichetta": azione.etichetta}


def predefinito(dati: dict) -> dict:
    """La casella «Tavolo predefinito»: le righe dopo averla accesa o spenta."""
    config, problemi = _configurazione(dati)
    if problemi:
        raise Rifiuto(tr("Prima correggi: ") + " ".join(problemi))
    config = con_tavolo_predefinito(config, bool(dati.get("acceso")), disegna=bool(config["designer"]))
    return {k: config[k] for k in ("zone", "mosse", "distrib", "fine", "designer")}


#: margine attorno agli elementi nella vista a schema, e la misura di uno schema con poche zone
_MARGINE_SCHEMA, _SCHEMA_MINIMO = 24, (680, 420)
_tavolo_aperto: dict = {}               # la partita disegnata sotto il Designer


def _partita_del_designer(config: dict, codice: str):
    """La partita del tavolo del Designer: si rifà solo se cambia il gioco, non le posizioni."""
    chiave = json.dumps([{k: v for k, v in config["meta"].items() if k != "desc"},
                         *(config[k] for k in ("zone", "distrib", "mosse", "fine", "params"))],
                        sort_keys=True, default=str)
    if _tavolo_aperto.get("chiave") != chiave:
        file = _scrivi("tavolo", config["meta"]["nome"], codice)
        modulo = giochi_installati.esegui(file)
        motivo = motivo_non_giocabile(modulo)
        if motivo:
            raise Rifiuto(motivo)
        partita = mano.PartitaWeb(modulo)
        partita._avvia()
        # lo stesso mazzo da un ridisegno all'altro
        prima = _tavolo_aperto.get("mazzo")
        if prima and partita._mazzo and sorted(prima) == sorted(partita._mazzo):
            partita._avvia(prima)
        _tavolo_aperto.update(chiave=chiave, partita=partita, mazzo=partita._mazzo)
    return _tavolo_aperto["partita"]


def _schema(elementi: list, avviso: str) -> dict:
    """Senza un tavolo vero: gli elementi dove li mette il Designer."""
    m, x0, y0 = _MARGINE_SCHEMA, min([0] + [d["x"] for d in elementi]), min([0] + [d["y"] for d in elementi])
    return {"avviso": avviso, "designer": elementi, "tavolo": None, "sx": 1, "sy": 1, "sh": 1,
            "origine": [x0, y0], "cima": [m, m],
            "larghezza": max([_SCHEMA_MINIMO[0]] + [d["x"] + d["w"] - x0 + 2 * m for d in elementi]),
            "altezza": max([_SCHEMA_MINIMO[1]] + [d["y"] + d["h"] - y0 + 2 * m for d in elementi]),
            "riquadri": {d["nome"]: [d["x"] - x0 + m, d["y"] - y0 + m, d["w"], d["h"]] for d in elementi}}


def tavolo(dati: dict, base=None) -> dict:
    """Il tavolo sotto il Designer e il riquadro di ogni elemento; se il gioco per ora non si
    distribuisce, lo schema degli elementi."""
    generatore, codice, errori = _genera(dati, base)
    if generatore is None:
        return {**_schema([], ""), "errori": errori}
    config = generatore.config
    elementi = config["designer"]
    if not config["zone"]:
        return _schema(elementi, tr("Il tavolo è vuoto: trascina qui i widget, ognuno crea la sua zona nel passo 2."))
    try:
        if errori:
            raise Rifiuto(errori[0])
        partita = _partita_del_designer(config, codice)
        partita.misura(dati)
        if not elementi:            # disposizione automatica: gli elementi nascono da lì
            partita.config["designer"], partita.pulsanti_designer = [], []
            posti = partita.tavolo._rettangoli_zone()
            elementi = con_pulsanti_mancanti(config["mosse"], [
                elemento_da_zona(z, *posti[z["nome"]]) for z in config["zone"] if z["nome"] in posti])
        partita.config["designer"] = elementi
        partita.pulsanti_designer = [d for d in elementi if d["tipo"] in TIPI_NON_ZONA
                                     and d.get("props", {}).get("azione")]
        partita.tavolo._trasformazione = None
        stato = partita.stato()
        vero = partita.tavolo.riquadri_designer(elementi, [
            (partita.tavolo._rettangolo_pulsante(i), i["designer"])
            for i in partita.pulsanti_tavolo() if i["designer"]])
    except Rifiuto as e:
        vero, avviso = None, tr("Vista a schema. {errore}", errore=e)
    except Exception as e:          # il gioco in costruzione non sa ancora distribuire le carte
        vero, avviso = None, (tr("Vista a schema: con la configurazione attuale le carte non si possono "
                                 "distribuire ({name}: {errore}).", name=type(e).__name__, errore=e))
    else:
        avviso = "" if vero else (tr("Vista a schema: il tavolo vero compare quando la distribuzione (passo 3) "
                                     "dà carte a tutte le zone che senza carte non si vedono."))
    if vero is None:
        return _schema(elementi or con_pulsanti_mancanti(config["mosse"], designer_da_zone(config["zone"], {})),
                       avviso)
    return {"avviso": "", "designer": elementi, "tavolo": stato, "zone": [k[0] for k in partita.pile],
            "larghezza": stato["larghezza"], "altezza": stato["altezza"],
            **{k: vero[k] for k in ("sx", "sy", "origine", "cima")},
            "sh": vero["sx"] / _ALTO_CONTATORE,      # altezza dei contatori: in scala con la larghezza
            "riquadri": {n: [round(v, 1) for v in r] for n, r in vero["riquadri"].items()}}


# =============================================================================
# Giochi in prova
# =============================================================================

_cartella: tempfile.TemporaryDirectory | None = None
_prove: dict = {}                       # nome della prova -> file del gioco


def _scrivi(sotto: str, nome: str, codice: str) -> str:
    """Il file temporaneo di un gioco. Ha il nome del gioco: è anche il nome del suo tavolo."""
    global _cartella
    _cartella = _cartella or tempfile.TemporaryDirectory(prefix="wizard_web_")
    cartella = os.path.join(_cartella.name, sotto)
    os.makedirs(cartella, exist_ok=True)
    file = os.path.join(cartella, nome + ".py")
    with open(file, "w", encoding="utf-8") as f:
        f.write(codice)
    return file


def prepara_prova(prova: str, nome: str, codice: str) -> str:
    """Scrive il file di un gioco in prova."""
    if prova not in _prove:
        file = _scrivi(prova, nome, codice)
        while len(_prove) >= PROVE_TENUTE:
            del _prove[next(iter(_prove))]
        _prove[prova] = file
    return _prove[prova]


def prova(dati: dict, base=None) -> dict:
    """Il gioco come lo descrive ora la pagina, pronto da simulare e giocare."""
    generatore, codice, errori = _genera(dati, base)
    if errori:
        raise Rifiuto(tr("Il gioco non si può ancora provare. ") + " ".join(errori))
    nome = generatore.config["meta"]["nome"]
    prova_ = PROVA + hashlib.sha256(codice.encode()).hexdigest()[:20]
    prepara_prova(prova_, nome, codice)
    try:
        modulo_in_prova(prova_)
    except Exception as e:
        raise Rifiuto(tr("Il gioco non parte: {name}: {errore}. Controlla «Cosa resta da fare».",
                         name=type(e).__name__, errore=e)) from None
    return {"id": prova_, "nome": nome, "codice": codice}


def e_prova(nome) -> bool:
    return str(nome).startswith(PROVA)


def file_della_prova(prova_: str) -> str:
    if prova_ not in _prove:
        raise Rifiuto(tr("Questa prova non è più in memoria: torna al wizard e rilanciala."), 404)
    return _prove[prova_]


_moduli: dict = {}


def modulo_in_prova(prova_: str):
    """Il modulo di un gioco in prova. Il tavolo non si registra: la scheda Partita lo disegna
    chi fa il replay (``web/lavoro.py``)."""
    file = file_della_prova(prova_)
    if prova_ not in _moduli:
        _moduli[prova_] = giochi_installati.esegui(file)
        for vecchia in [p for p in _moduli if p not in _prove]:
            del _moduli[vecchia]
    return _moduli[prova_]


def chiudi():
    """Toglie i file delle prove (il server si spegne)."""
    global _cartella
    if _cartella is not None:
        _cartella.cleanup()
        _cartella = None
    _prove.clear()
    _moduli.clear()
    _tavolo_aperto.clear()
