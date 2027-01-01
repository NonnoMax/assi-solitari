"""
ui/spiega_regole.py
===================

Spiega, con le parole del glossario del wizard e senza intelligenza artificiale, perché le
regole di un gioco non permettono uno spostamento (partita a mano) e come si costruisce un
gioco nel wizard (vedi ``spiegazione_costruzione``). Qui non c'è nulla di Qt.
"""
import re
from functools import lru_cache

from core.lingua import testi, tr, trn
from ui import dsl_costruzione, dsl_vincoli, glossario_mosse

_SEMI_TESTO = testi({
    "stesso_seme": "dello stesso seme",
    "stesso_colore": "dello stesso colore",
    "colori_alterni": "di colore alternato",
    "seme_diverso": "di seme diverso",
})
_VERSO_TESTO = testi({
    "scende": ("un valore in meno della carta su cui va", "{n} valori in meno della carta su cui va"),
    "sale": ("un valore in più della carta su cui va", "{n} valori in più della carta su cui va"),
    "su_o_giu": ("un valore in più o in meno della carta su cui va",
                 "{n} valori in più o in meno della carta su cui va"),
})
_CONDIZIONI_VUOTO = ("re_su_vuota", "asso_su_vuota", "zona_vuota")


def _zone(testo) -> list[str]:
    return [z.strip() for z in str(testo or "").split(",") if z.strip()]


def testo_costruzione(par: str) -> str:
    """La regola «costruzione» a parole: «un valore in meno, di colore alternato»."""
    try:
        v = dsl_costruzione.leggi(dsl_vincoli.dividi(par)[0])
    except ValueError:
        return tr("la carta deve seguire la regola di costruzione del gioco")
    parti = []
    if v["sequenza"]:
        parti.append(tr("i valori si susseguono nell'ordine {ordine}", ordine=" ".join(v["sequenza"].split("."))))
    elif v["verso"]:
        passo = v["passo"]
        base = trn(*_VERSO_TESTO[v["verso"]], passo if isinstance(passo, int) else 1)
        if passo == "posto":
            base = tr("il valore uguale al posto della pila d'arrivo")
        parti.append(base)
    seme = v["seme"]
    if seme.startswith("rotazione:"):
        parti.append(tr("con i semi in rotazione {semi}", semi=seme.split(":")[1]))
    elif seme:
        parti.append(tr(_SEMI_TESTO[seme]))
    if v["giro"]:
        parti.append(tr("dopo il Re torna l'Asso"))
    if v["massimo"]:
        parti.append(tr("la pila d'arrivo ha meno di {n} carte", n=v["massimo"]))
    if v["stessa_posizione"]:
        parti.append(tr("la pila d'arrivo ha lo stesso posto di quella di partenza"))
    if v["non_su"]:
        parti.append(tr("su un {carta} non va nulla", carta=v["non_su"]))
    if v["fino"]:
        parti.append(tr("su un {carta} non va nulla", carta=v["fino"]))
    if v["fino_posto"]:
        parti.append(tr("sulla carta di valore uguale al posto della pila d'arrivo non va nulla"))
    if v["base"]:
        # in ultimo: è la voce che non si vede guardando solo la carta in cima (Devil's Grip)
        parti.append(tr("la pila d'arrivo comincia (carta in fondo) con un {carta}", carta=v["base"]))
    return ", ".join(parti)


def testo_condizione(nome: str, par: str) -> str:
    """Una condizione di legalità in italiano; quella di costruzione col suo parametro."""
    if nome == "costruzione":
        return tr("la carta è {costruzione}", costruzione=testo_costruzione(par))
    try:
        return glossario_mosse.significato("condizione", nome).split("\n")[0].rstrip(".")
    except Exception:
        return nome.replace("_", " ")


@lru_cache(maxsize=1)
def _vincoli_testi() -> dict:
    """Vincolo → frase, dai punti elenco della documentazione di ``dsl_vincoli``."""
    voci, corrente = [], None
    for riga in (dsl_vincoli.__doc__ or "").splitlines():
        if riga.startswith("* "):
            voci.append(riga[2:])
            corrente = len(voci) - 1
        elif riga.startswith("  ") and corrente is not None:
            voci[corrente] += " " + riga.strip()
        else:
            corrente = None
    out = {}
    for v in voci:
        testo = v.split("``: ", 1)[-1] if "``: " in v else v
        testo = re.sub(r"``(.+?)``", r"«\1»", testo).rstrip(";.")
        for tok in re.findall(r"``(.+?)``", v.split("``: ", 1)[0] + "``"):
            out.setdefault(tok.split(":")[0], testo)
    return out


def testo_vincoli(par: str) -> list[str]:
    """I vincoli messi dopo la barra del parametro, uno per riga di spiegazione."""
    testo = dsl_vincoli.dividi(par)[1]
    if not testo:
        return []
    try:
        voci = dsl_vincoli.leggi(testo)
    except ValueError:
        return []
    note = _vincoli_testi()
    return [f"{k}{'' if v is True else ':' + str(v)} → {note[k]}" if k in note else k
            for k, v in voci.items()]


def regole_tra(config: dict, zona_da: str, zona_a: str) -> list[dict]:
    """Le regole che portano carte da una zona all'altra."""
    return [m for m in config.get("mosse", [])
            if zona_da in _zone(m.get("da_zona")) and zona_a in _zone(m.get("a_zona"))]


def spiega_regola(m: dict, n_carte: int = 1) -> str:
    """Cosa chiede la regola `m` perché lo spostamento valga."""
    par = str(m.get("param") or "")
    pezzi = []
    for chiave in ("condizione", "condizione2"):
        c = m.get(chiave)
        if not c or c in ("sempre", "nessuna"):
            continue
        pezzi.append(testo_condizione(c, par))
    unione = f" {tr('oppure')} " if m.get("op") == "o" else f" {tr('e inoltre')} "
    testo = unione.join(pezzi) if pezzi else tr("la mossa non ha condizioni particolari")
    if n_carte > 1 and str(m.get("da", "")).startswith("ogni_pila"):
        testo += "; " + tr("inoltre questa regola sposta una carta alla volta (ne hai trascinate {n})", n=n_carte)
    vincoli = testo_vincoli(par)
    if vincoli:
        testo += "; " + tr("vincoli: {elenco}", elenco="; ".join(vincoli))
    return f"«{str(m.get('nome', '')).replace('_', ' ')}»: {testo}"


def perche_vietata(config: dict, zona_da: str, zona_a: str, nome_da: str, nome_a: str,
                   n_carte: int = 1) -> str:
    """Spiega perché le carte di `zona_da` non possono andare su `zona_a`: nessuna regola le
    porta lì, oppure le condizioni delle regole che lo permettono non sono rispettate."""
    regole = regole_tra(config, zona_da, zona_a)
    if not regole:
        lecite = []
        for m in config.get("mosse", []):
            if zona_da in _zone(m.get("da_zona")):
                lecite += _zone(m.get("a_zona"))
        lecite = list(dict.fromkeys(lecite))
        if lecite:
            return trn("nessuna regola porta la carta da «{da}» a «{a}»: da lì si può andare solo su {zone}.",
                       "nessuna regola porta le {n} carte da «{da}» a «{a}»: da lì si può andare solo su {zone}.",
                       n_carte, da=nome_da, a=nome_a, zone=", ".join(f"«{z}»" for z in lecite))
        return tr("nessuna regola permette di spostare carte da «{da}».", da=nome_da)
    vedute = list(dict.fromkeys(spiega_regola(m, n_carte) for m in regole))
    return trn("da «{da}» a «{a}» vale la regola {regole}. Qui non è rispettata.",
               "da «{da}» a «{a}» valgono le regole {regole}. Qui non sono rispettate.",
               len(vedute), da=nome_da, a=nome_a, regole=f" — {tr('oppure')} ".join(vedute))
