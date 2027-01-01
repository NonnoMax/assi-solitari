"""
ui/guida_costruzione.py
=======================

Guida passo passo per costruire nel wizard un gioco descritto da una «analisi del gioco»
(JSON di ``analisi/``), scritta senza intelligenza artificiale: segue le schede del wizard
(Gioco, Tavolo, Distribuzione, Mosse, Fine partita, Strategia) e per ogni campo dice che
cosa scrivere, con i significati delle voci presi dal vocabolario del wizard.
Qui non c'è nulla di Qt.

Uso: ``.venv/bin/python -m ui.guida_costruzione S_Klondike_wiz``
"""
import json
import os
import sys

from core import percorsi
from core.lingua import tr
from ui import analisi_gioco, glossario_mosse, spiega_regole


def _voci(campo: str) -> dict:
    return {v: d for v, d, _gen in analisi_gioco.vocabolario()[campo]}


def _sig(voci: dict, voce: str) -> str:
    """Il significato di una voce, o la voce stessa se il vocabolario non la conosce."""
    base = voce if voce in voci else voce.split("(")[0] + "(zona)" if "(" in voce else voce
    return tr(voci.get(base) or voci.get(voce) or "")


def _par(voce: str) -> str:
    return f" ({voce})" if voce else ""


def _sezione_gioco(a: dict) -> list[str]:
    g, mz = a.get("gioco", {}), a.get("mazzo", {})
    righe = [tr("PASSO 1 · scheda «Gioco»"), ""]
    righe.append(tr("- Nome: «{nome}» (il wizard lo corregge con il prefisso S_ o D_ e il "
                    "suffisso _wiz secondo la strategia scelta al passo 6).", nome=g.get('nome', '')))
    righe.append(tr("- Titolo/descrizione: «{titolo}».", titolo=g.get('titolo', '')))
    valori = str(mz.get("valori", "52"))
    righe.append(tr("- Mazzo: {valori} carte", valori=valori.replace('|', tr(' o ')))
                 + (tr(" (la prima scelta è quella predefinita, parametro «Tipo mazzo»)") if "|" in valori else "")
                 + tr(", semi «{semi}», {copie} mazzo/i.", semi=mz.get('semi', 'cqfp'), copie=mz.get('copie', 1)))
    for p in a.get("parametri") or []:
        extra = tr(", predefinito {default}", default=p['default']) if "default" in p else ""
        righe.append(tr("- Parametro «{valore}» "
                        "(chiave {chiave}, tipo {tipo}{extra}).",
                        valore=p.get('etichetta') or p.get('chiave'), chiave=p.get('chiave'), tipo=p.get('tipo'), extra=extra))
    if not a.get("parametri"):
        righe.append(tr("- Nessun parametro da aggiungere."))
    return righe + [""]


def _sezione_tavolo(a: dict) -> list[str]:
    tipi, disp = _voci("zone.tipo"), _voci("zone.disposizione")
    righe = [tr("PASSO 2 · scheda «Tavolo»: una riga per ogni zona, nell'ordine"), ""]
    for n, z in enumerate(a.get("zone") or [], 1):
        dati = [tr("nome «{nome}»", nome=z['nome']), tr("tipo «{tipo}»", tipo=z['tipo'])]
        if z.get("etichetta"):
            dati.append(tr("etichetta «{etichetta}»", etichetta=z['etichetta']))
        if z.get("pile"):
            dati.append(tr("{pile} pile", pile=z['pile']))
        if z.get("lati"):
            dati.append(tr("lati «{lati}»", lati=z['lati']))
        if z.get("disposizione") and z["disposizione"] != "normale":
            dati.append(tr("disposizione «{disposizione}»", disposizione=z['disposizione']))
        if z.get("conta"):
            dati.append(tr("conta «{conta}»", conta=z['conta']))
        if z.get("sistemate"):
            dati.append(tr("spunta «sistemate» (le sue carte non contano tra quelle rimaste)"))
        righe.append(f"{n}. " + ", ".join(dati) + ".")
        sig = _sig(tipi, z["tipo"])
        if sig:
            righe.append(tr("   Il tipo «{tipo}» è: {sig}.", tipo=z['tipo'], sig=sig))
        if z.get("disposizione") and z["disposizione"] != "normale" and _sig(disp, z["disposizione"]):
            righe.append(tr("   La disposizione è: {sig}.", sig=_sig(disp, z['disposizione'])))
    righe.append("")
    righe.append(tr("Nel Designer (a destra) trascina ogni zona dove sta sul tavolo: la riga si "
                    "crea da sola. Il disegno non cambia le regole."))
    return righe + [""]


def _sezione_distribuzione(a: dict) -> list[str]:
    sch, cop = _voci("distribuzione.schema"), _voci("distribuzione.coperte")
    righe = [tr("PASSO 3 · scheda «Distribuzione»: i passi nell'ordine in cui si distribuiscono le carte"), ""]
    for n, d in enumerate(a.get("distribuzione") or [], 1):
        righe.append(tr("{n}. Zona «{zona}», schema «{schema}», carte {carte}, "
                        "coperte «{coperte}».",
                        n=n, zona=d['zona'], schema=d['schema'], carte=d.get('carte', 1), coperte=d.get('coperte', 'nessuna')))
        if _sig(sch, d["schema"]):
            righe.append(tr("   Schema: {sig}.", sig=_sig(sch, d['schema'])))
        if d.get("coperte", "nessuna") != "nessuna" and _sig(cop, d["coperte"]):
            righe.append(tr("   Coperte: {sig}.", sig=_sig(cop, d['coperte'])))
        for chiave in ("scelte",):
            if d.get(chiave):
                righe.append(tr("   Campo «{chiave}»: {d}.", chiave=chiave, d=d[chiave]))
    if not a.get("distribuzione"):
        righe.append(tr("Nessun passo: il tavolo parte vuoto."))
    righe.append("")
    righe.append(tr("L'ultimo passo di solito è «resto» sul tallone, che raccoglie le carte avanzate."))
    return righe + [""]


def _sezione_mosse(a: dict) -> list[str]:
    da, cond, eff = _voci("mosse.da"), _voci("mosse.condizione"), _voci("mosse.effetto")
    righe = [tr("PASSO 4 · scheda «Mosse»: una riga per regola; il gioco prova le regole nell'ordine"), ""]
    for n, m in enumerate(a.get("mosse") or [], 1):
        par = str(m.get("parametro") or "")
        righe.append(tr("{n}. Regola «{nome}»", n=n, nome=m['nome']))
        righe.append(tr("   Da: «{da}», Zona (da): «{da_zona}»", da=m['da'], da_zona=m.get('da_zona', ''))
                     + (f" — {_sig(da, m['da'])}" if _sig(da, m["da"]) else ""))
        righe.append(tr("   A: «{a}», Zona (a): «{a_zona}»", a=m['a'], a_zona=m.get('a_zona', ''))
                     + (f" — {_sig(da, m['a'])}" if _sig(da, m["a"]) else ""))
        pezzi = []
        for chiave in ("condizione", "condizione2"):
            c = m.get(chiave)
            if c:
                pezzi.append((c, spiega_regole.testo_condizione(c, par)))
        if pezzi:
            primo = pezzi[0]
            righe.append(tr("   Se: «{primo}» — {primo2}", primo=primo[0], primo2=primo[1]))
            if len(pezzi) > 1 and pezzi[1][0] != "sempre":
                op = tr("oppure") if m.get("operatore") == "o" else tr("e inoltre")
                righe.append(tr("   Operatore «{operatore}» ({op}), seconda condizione "
                                "«{pezzi}» — {pezzi2}",
                                operatore=m.get('operatore', ''), op=op, pezzi=pezzi[1][0], pezzi2=pezzi[1][1]))
        if par:
            testo, vincoli = par.split("|", 1) if "|" in par else (par, "")
            if testo.strip():
                aiuto = tr(glossario_mosse.PAR_SORGENTI.get(m["da"]) or "")
                righe.append(tr("   Par: «{par}»", par=testo.strip()) + (tr(" — nel campo si scrive: {aiuto}", aiuto=aiuto) if aiuto else ""))
            for v in spiega_regole.testo_vincoli(par):
                righe.append(tr("   Vincolo: {v}", v=v))
        if m.get("effetto") not in (None, "", "nessuno"):
            righe.append(tr("   Effetto: «{effetto}» — {sig}", effetto=m['effetto'], sig=_sig(eff, m['effetto'])))
    return righe + [""]


def _sezione_fine(a: dict) -> list[str]:
    fine = _voci("fine.tipo")
    righe = [tr("PASSO 5 · scheda «Fine partita»"), ""]
    for f in a.get("fine") or []:
        zona = tr(" sulla zona «{zona}»", zona=f['zona']) if f.get("zona") not in (None, "") else ""
        righe.append("- " + tr("{esito}: «{tipo}»", esito=tr(f['esito'].capitalize()), tipo=f['tipo']) + zona
                     + (f" — {_sig(fine, f['tipo'])}" if _sig(fine, f["tipo"]) else "") + ".")
    o = a.get("output") or {}
    risultato = o.get("risultato")
    if risultato:
        righe.append(tr("- Risultato (scheda Output): «{risultato}»; 0 vale vittoria.", risultato=risultato))
    elif o.get("vittoria_valore") is not None:
        righe.append(tr("- Valore di vittoria: {vittoria_valore} («{vittoria_etichetta}»).",
                        vittoria_valore=o['vittoria_valore'], vittoria_etichetta=o.get('vittoria_etichetta', '')))
    return righe + [""]


def _sezione_strategia(a: dict) -> list[str]:
    s = a.get("strategia") or {}
    mod = _voci("strategia.modello")
    righe = [tr("PASSO 6 · scheda «Strategia»"), ""]
    righe.append(tr("- Modello «{modello}»", modello=s.get('modello', 'nessuno'))
                 + (f" — {_sig(mod, s.get('modello', ''))}" if _sig(mod, s.get("modello", "")) else "") + ".")
    if s.get("lookahead_max"):
        righe.append(tr("- Look-ahead massimo {lookahead_max}.", lookahead_max=s['lookahead_max']))
    if s.get("partite"):
        righe.append(tr("- Partite predefinite: {partite}.", partite=s['partite']))
    righe += ["", tr("Poi «Cosa resta da fare» elenca ciò che il wizard non sa generare; con «Simulazione "
                 "tavolo» (F6) provi il gioco a mano e con «Salva e installa» lo aggiungi all'elenco (passo 7).")]
    return righe + [""]


def avvisi(a: dict) -> list[str]:
    note = [tr("Assunzione: {t}", t=t) for t in a.get("assunzioni") or []]
    note += [tr("Non simulato: {t}", t=t) for t in a.get("regole_non_esprimibili") or []]
    return note


def guida(a: dict) -> str:
    """La guida passo passo per costruire nel wizard il gioco descritto dall'analisi `a`."""
    titolo = (a.get("gioco") or {}).get("titolo") or (a.get("gioco") or {}).get("nome", "")
    righe = [tr("COME COSTRUIRE «{titolo}» NEL WIZARD", titolo=titolo), "=" * 40, "",
             tr("Strumenti → Wizard Nuovo Gioco (oppure Ctrl+I per caricare direttamente l'analisi)."),
             tr("Le schede si compilano nell'ordine; ogni riga qui sotto è un campo del wizard."), ""]
    for sezione in (_sezione_gioco, _sezione_tavolo, _sezione_distribuzione, _sezione_mosse,
                    _sezione_fine, _sezione_strategia):
        righe += sezione(a)
    note = avvisi(a)
    if note:
        righe += [tr("DA SAPERE"), ""] + [f"- {n}" for n in note] + [""]
    return "\n".join(righe)


def analisi_del_gioco(modulo) -> dict | None:
    """L'analisi di un gioco installato: il suo file in `analisi/`, o la configurazione del
    wizard scritta in fondo al codice generato. None per i giochi scritti a mano."""
    from ui import esporta_wizard
    nome = esporta_wizard._nome_file(modulo)
    percorso = percorsi.trova(f"analisi/{nome}.json")
    if os.path.exists(percorso):
        with open(percorso, encoding="utf-8") as f:
            return json.load(f)
    for riga in esporta_wizard._sorgente(modulo).splitlines():
        if riga.startswith(esporta_wizard.MARCATORE):
            try:
                return analisi_gioco.config_a_analisi(json.loads(riga[len(esporta_wizard.MARCATORE):]))
            except (ValueError, KeyError):
                return None
    return None


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    nome = argv[0].removesuffix(".json")
    percorso = nome if os.path.exists(nome) else percorsi.trova(f"analisi/{nome}.json")
    with open(percorso, encoding="utf-8") as f:
        print(guida(json.load(f)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
