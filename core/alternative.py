"""
Alternative alle assunzioni di un'analisi: che cosa cambia nel gioco se la risposta è «No».

Ogni voce di ``analisi["alternative"]`` è::

    {"assunzione": testo dell'assunzione, "modifiche": [operazioni], "frasi": [[prima, dopo]]}

Le operazioni lavorano sulla configurazione del wizard (quella di ``_snap()``):

* ``["m", regola, {campo: valore}]``: cambia i campi di una regola delle mosse;
* ``["q", regola, quando]``: cambia «Quando vale» (scelta, obbligatoria, ripiego);
* ``["+v", regola, vincolo]`` / ``["-v", regola, vincolo]``: aggiunge o toglie un vincolo;
* ``["-m", regola]``: toglie la regola;
* ``["cp", regola, nuovo_nome, {campo: valore}]``: copia la regola subito dopo, con modifiche;
* ``["d", zona, {campo: valore}]``: cambia la distribuzione di una zona;
* ``["+d", zona, {passo}]``: aggiunge un passo di distribuzione prima degli altri;
* ``["p", chiave, {campo: valore}]``: cambia un parametro (es. il numero di ridistribuzioni);
* ``["z", zona, {campo: valore}]``: cambia una zona (es. la disposizione delle pile);
* ``["t", zona, {campo: valore}]``: cambia il suo posto nel disegno del tavolo
  (le voci di ``props`` si aggiungono a quelle che ci sono).

Regola per i tavoli: pile verticali che diventano orizzontali in due ali si scrivono con
tipo «righe» e disposizione «specchio» (l'ala sinistra si apre verso sinistra, con
l'indice delle carte a destra), non con una figura.

``frasi`` sono le sostituzioni nella descrizione del gioco. Senza Qt.
"""

import copy
import math

from ui import dsl_vincoli

#: parti della configurazione che un'alternativa può cambiare
SEZIONI = ("mosse", "distrib", "params", "zone", "designer")


def _regola(config: dict, nome: str) -> int:
    for i, m in enumerate(config["mosse"]):
        if m["nome"] == nome:
            return i
    raise ValueError(f"regola «{nome}» assente")


def _cambia_vincolo(regola: dict, vincolo: str, aggiungi: bool):
    parametro, testo = dsl_vincoli.dividi(regola.get("param"))
    voci = [v for v in testo.replace(";", ",").split(",") if v.strip()]
    voci = [v.strip() for v in voci]
    nome = vincolo.partition(":")[0]
    presenti = [v for v in voci if v.partition(":")[0] == nome]
    if aggiungi:
        voci = [v for v in voci if v not in presenti] + [vincolo]
    elif not presenti:
        raise ValueError(f"vincolo «{vincolo}» assente da «{regola['nome']}»")
    else:
        voci = [v for v in voci if v not in presenti]
    regola["param"] = f"{parametro} |{','.join(voci)}".strip() if voci else parametro


_RIPIEGO = "nessuna_altra_mossa"


def vincoli(regola: dict) -> list[str]:
    return [v.strip() for v in dsl_vincoli.dividi(regola.get("param"))[1].replace(";", ",").split(",")
            if v.strip()]


def ha_vincolo(regola: dict, vincolo: str) -> bool:
    nome = vincolo.partition(":")[0]
    return any(v.partition(":")[0] == nome for v in vincoli(regola))


def imposta_vincolo(regola: dict, vincolo: str, acceso: bool):
    if acceso or ha_vincolo(regola, vincolo):
        _cambia_vincolo(regola, vincolo, acceso)


def quando(regola: dict) -> str:
    """«obbligatoria», «ripiego» (solo se non c'è altro) o «scelta»."""
    if regola.get("effetto") == "obbligatoria" or ha_vincolo(regola, "unica"):
        return "obbligatoria"
    if regola.get("condizione") == _RIPIEGO or (regola.get("op") and regola.get("condizione2") == _RIPIEGO):
        return "ripiego"
    return "scelta"


def imposta_quando(regola: dict, valore: str):
    """Cambia condizione, effetto e vincoli perché la regola valga come dice `valore`;
    ValueError se la seconda condizione è già occupata."""
    if valore == quando(regola):
        return
    da_ripiego = valore == "ripiego" and _RIPIEGO not in (regola.get("condizione"), regola.get("condizione2"))
    if da_ripiego and regola.get("op") and regola.get("condizione") != "sempre":
        raise ValueError(f"«{regola['nome']}» ha già due condizioni")
    # si toglie quello che c'è
    if regola.get("effetto") == "obbligatoria":
        regola["effetto"] = "nessuno"
    imposta_vincolo(regola, "unica", False)
    if regola.get("condizione") == _RIPIEGO:
        regola["condizione"] = regola.get("condizione2", "sempre") if regola.get("op") else "sempre"
        regola["op"], regola["condizione2"] = "", "sempre"
    elif regola.get("op") and regola.get("condizione2") == _RIPIEGO:
        regola["op"], regola["condizione2"] = "", "sempre"
    if valore != "ripiego":
        imposta_vincolo(regola, "in_tondo", False)
    if valore == "obbligatoria":
        if regola.get("effetto", "nessuno") == "nessuno":
            regola["effetto"] = "obbligatoria"
        else:
            imposta_vincolo(regola, "unica", True)
    elif valore == "ripiego":
        if regola.get("condizione", "sempre") == "sempre" and not regola.get("op"):
            regola["condizione"] = _RIPIEGO
        else:
            regola["op"], regola["condizione2"] = "e", _RIPIEGO


def _trova(righe: list, campo: str, valore: str) -> dict:
    for r in righe:
        if r.get(campo) == valore:
            return r
    raise ValueError(f"«{valore}» assente")


def _cambia(riga: dict, campi: dict):
    for campo, valore in campi.items():
        if valore is None:
            riga.pop(campo, None)
        else:
            riga[campo] = valore


def _adatta_disegno(config: dict, nome: str, prima, dopo):
    """Quando cambia il numero di pile di una zona, nel disegno restano su tante file
    quante erano: senza, la pila in più finirebbe da sola sotto la prima."""
    if not (prima and dopo) or prima == dopo:
        return
    for elemento in config.get("designer", []):
        if elemento.get("nome") != nome:
            continue
        props = dict(elemento.get("props", {}))
        if props.get("n_cols"):             # griglia: stesse righe, più o meno colonne
            file = max(1, math.ceil(prima / props["n_cols"]))
            props["n_cols"] = math.ceil(dopo / file)
            if "n_rows" in props:
                props["n_rows"] = file
        file = max(1, math.ceil(prima / props["n"])) if props.get("n") else 1
        if "n" in props:
            props["n"] = math.ceil(dopo / file)
        elemento["props"] = props


def applica(config: dict, alternativa: dict):
    """Cambia `config` secondo l'alternativa; ValueError se non corrisponde più al gioco."""
    for op, *argomenti in alternativa.get("modifiche", []):
        if op == "m":
            _cambia(config["mosse"][_regola(config, argomenti[0])], argomenti[1])
        elif op == "q":
            imposta_quando(config["mosse"][_regola(config, argomenti[0])], argomenti[1])
        elif op in ("+v", "-v"):
            _cambia_vincolo(config["mosse"][_regola(config, argomenti[0])], argomenti[1], op == "+v")
        elif op == "-m":
            del config["mosse"][_regola(config, argomenti[0])]
        elif op == "cp":
            i = _regola(config, argomenti[0])
            nuova = copy.deepcopy(config["mosse"][i])
            nuova["nome"] = argomenti[1]
            _cambia(nuova, argomenti[2])
            config["mosse"].insert(i + 1, nuova)
        elif op == "d":
            _cambia(_trova(config["distrib"], "zona", argomenti[0]), argomenti[1])
        elif op == "+d":      # nuovo passo, prima degli altri (es. gli Assi tolti dal mazzo)
            config["distrib"].insert(0, {"zona": argomenti[0], **copy.deepcopy(argomenti[1])})
        elif op == "p":
            _cambia(_trova(config["params"], "chiave", argomenti[0]), argomenti[1])
        elif op == "z":
            zona = _trova(config["zone"], "nome", argomenti[0])
            prima = zona.get("n")
            _cambia(zona, argomenti[1])
            _adatta_disegno(config, argomenti[0], prima, zona.get("n"))
        elif op == "t":
            elemento = _trova(config["designer"], "nome", argomenti[0])
            campi = dict(argomenti[1])
            elemento["props"] = {**elemento.get("props", {}), **campi.pop("props", {})}
            _cambia(elemento, campi)
        else:
            raise ValueError(f"operazione «{op}» sconosciuta")
    testi = [config.get("meta", {}), config.get("analisi") or {}]
    for prima, dopo in alternativa.get("frasi", []):
        for testo, chiave in zip(testi, ("desc", "descrizione")):
            if prima in testo.get(chiave, ""):
                testo[chiave] = testo[chiave].replace(prima, dopo)


def di(analisi: dict, assunzione: str):
    """L'alternativa dell'assunzione, o None se va corretta a mano."""
    return next((a for a in (analisi or {}).get("alternative", [])
                 if a.get("assunzione") == assunzione), None)


def _parti(config: dict) -> dict:
    out = {s: copy.deepcopy(config.get(s, [])) for s in SEZIONI}
    out["desc"] = config.get("meta", {}).get("desc", "")
    out["descrizione"] = (config.get("analisi") or {}).get("descrizione", "")
    return out


def _rimetti(config: dict, parti: dict):
    for s in SEZIONI:
        config[s] = copy.deepcopy(parti[s])
    config.setdefault("meta", {})["desc"] = parti["desc"]
    config["analisi"]["descrizione"] = parti["descrizione"]


def rispondi(config: dict, indice: int, si: bool) -> bool:
    """Risposta «Sì» o «No» all'assunzione `indice`: riparte dal gioco com'era e applica
    le alternative di tutte le risposte «No». Falso se le mosse erano state ritoccate a
    mano dopo un «No» (quei ritocchi vanno persi)."""
    analisi = config["analisi"]
    verifiche = analisi["verifiche"]

    def applica_le_risposte():
        modifiche, frasi = [], []
        for testo, v in zip(analisi["assunzioni"], verifiche):
            alternativa = di(analisi, testo)
            v.pop("applicata", None)
            if not v.get("accettata", True) and alternativa:
                modifiche += alternativa.get("modifiche", [])
                frasi += alternativa.get("frasi", [])
                v["applicata"] = True
        # le regole tolte per ultime: un'altra risposta può ancora doverle cambiare
        applica(config, {"modifiche": sorted(modifiche, key=lambda m: m[0] == "-m"),
                         "frasi": frasi})

    intatto = True
    if "base" in analisi:
        ora, base = _parti(config), analisi["base"]
        _rimetti(config, base)
        applica_le_risposte()
        intatto = _parti(config)["mosse"] == ora["mosse"]
        _rimetti(config, base)
    else:
        analisi["base"] = _parti(config)
    verifiche[indice]["accettata"] = si
    applica_le_risposte()
    if not any(v.get("applicata") for v in verifiche):
        del analisi["base"]
    return intatto
