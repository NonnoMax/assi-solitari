"""
ui/analisi_gioco.py
===================
Formato «analisi del gioco»: la descrizione di un solitario in un file JSON
che il wizard importa (Esempi → Importa da esempio… o da database…) ed esporta.

Il formato serve a far analizzare a Claude, o a chiunque, un solitario
qualsiasi a partire dalle sue regole (per esempio una pagina web): il
documento docs/formato_analisi_gioco.md descrive i campi e i valori ammessi
ed è generato da questo modulo, così resta allineato al wizard:

    .venv/bin/python -m ui.analisi_gioco --doc          # rigenera il documento
    .venv/bin/python -m ui.analisi_gioco analisi/S_Spider1seme_wiz.json   # verifica un'analisi

I valori ammessi (tipi di zona, sorgenti, condizioni, effetti…) sono quelli
delle liste del wizard (core/vocabolario_wizard.py), con la descrizione presa dal
commento accanto a ogni voce; la colonna «generato» dice se il wizard scrive
davvero il codice di quella voce o la lascia «DA COMPLETARE».
"""
from __future__ import annotations

import copy
import json
import os
import textwrap
import re
import sys

from core import descrizione, percorsi, vocabolario_wizard as vw
from core import alternative
from core.lingua import testi, tr

FORMATO = "analisi-solitario"
VERSIONE = 1
ROOT = percorsi.PROGRAMMA
#: esempi forniti con il programma, ed esempi aggiunti dall'utente (in modalità sviluppo
#: sono la stessa cartella): si legge da entrambe, si scrive solo nella seconda
CARTELLA_FORNITI = os.path.join(ROOT, "analisi")
CARTELLA_ANALISI = os.path.join(percorsi.DATI, "analisi")
FILE_DOCUMENTO = os.path.join(ROOT, "docs", "formato_analisi_gioco.md")

# Posizioni delle zone: frazioni (0–1) del tavolo, riportate a quest'area del Designer
_AREA_W, _AREA_H, _MARGINE = 320, 380, 12

# ---------------------------------------------------------------------------
# Cosa il generatore del wizard scrive davvero (il resto è «DA COMPLETARE»)
# ---------------------------------------------------------------------------

_ZONE_GENERATE = {
    "pila": "pila di carte (lista); la cima è l'ultima",
    "pila_coperta": "pila di carte coperte (tallone)",
    "scarti": "pila delle carte uscite dal gioco: contano come sistemate",
    "colonne": "zona a più pile (lista di liste), disegnate a ventaglio",
    "righe": "zona a più pile disegnate in verticale",
    "griglia": "zona a più pile (o posti da una carta) disposte a griglia",
    "flauto_di_pan": "zona a più pile di altezza crescente",
    "basi_seme": "una base per seme (dizionario seme → pila)",
    "contatore": "numero mostrato sul tavolo: con `conta` lo calcola il wizard",
    "circolare": "pile disposte in cerchio (Orologio): una lista di pile",
    "cornice": "pile lungo i lati di un rettangolo (`lati`: con un lato aperto, a «C» o a «U», o tutti e quattro); le zone che stanno dentro il suo rettangolo (le basi del Crescent) restano al centro; una lista di pile, di ognuna si vede solo la carta in cima con il numero di carte",
    "piramide": "file di posti che si coprono a vicenda; carte libere con `esposta(zona)`",
    "tripeaks": "tre picchi con la base condivisa (28 carte con 4 file: 3, 6, 9, 10); le carte coperte da altre sono girate e si liberano togliendo le due che le coprono; carte libere con `esposta(zona)`",
    "file_aperte": "file di carte tutte scoperte (`pile` = numero di file): si prendono con `ogni_carta(zona)` o con i gruppi, libere le carte ai due capi",
    "carta_pensata": "carta pensata dal giocatore, non sta sul tavolo: la sceglie il gioco a caso tra quelle non ancora indovinate",
}
_SORGENTI_GENERATE = ("cima(zona)", "pozzo", "ogni_pila(zona)", "sequenza(zona)",
                      "carta_e_sopra(zona)", "base_del_seme(zona)", "tallone", "coppia(zona)", "terna(zona)", "gruppo(zona)",
                      "ogni_carta(zona)", "tutta(zona)", "esposta(zona)")
_DESTINAZIONI_GENERATE = ("cima(zona)", "pozzo", "ogni_pila(zona)", "base_del_seme(zona)",
                          "fuori_gioco", "sotto(zona)", "posto_della_carta(zona)")
_EFFETTI_GENERATI = ("nessuno", "scopri_sotto", "scarta_in_pozzo", "segna_vuoto",
                     "ricicla_tallone", "ricicla_tallone_n", "ricicla_illimitato",
                     "elimina_coppia", "rimuovi_sequenza", "scambia_cima", "mescola",
                     "capovolgi", "obbligatoria", "ridistribuisci", "ruota", "automatica",
                     "porta_al_posto", "compatta", "nuova_riga", "semina", "esilio",
                     "cribbage", "cerca_reale", "scambia_re", "gira_sotto", "sostituisce")
_FINE_GENERATE = ("zona_vuota", "tutte_zone_vuote", "n_carte_rimaste", "basi_complete",
                  "nessuna_mossa", "tallone_esaurito", "coincidenza", "risultato_zero", "quarto_re",
                  "punti_a_zero")
_DISTRIB_GENERATE = ("resto", "n_carte", "per_pila", "scala", "assi", "a_giro",
                     "in_fila", "prima_carta", "piramide", "tripeaks", "re", "re_sulle_prime",
                     "scelte", "in_fondo", "per_pila_distinte", "fino_a", "becco",
                  "quante", "di_mezzo", "in_base", "con_basi", "esilio", "doppio", "al_posto")


def componi_descrizione(regole: str, assunzioni=(), non_simulate=()) -> str:
    """Descrizione completa del gioco. Quella nel formato standard (core/descrizione.py) è
    già completa; a quelle vecchie, con le sole sezioni 1-4, si aggiunge «5. Assunzioni» con
    le assunzioni e, come «Non simulato: …», le regole che il wizard non sa esprimere."""
    if descrizione.e_standard(regole):
        return regole.strip()
    voci = [f"- {a}" for a in assunzioni] + [
        f"- Non simulato: {r[:1].lower() + r[1:] if r[1:2].islower() else r}" for r in non_simulate]
    return (regole.strip() + f"\n\n{descrizione.SEZIONI[4]}\n"
            + ("\n".join(voci) if voci else "Nessuna."))


#: riga di titolo di una sezione della descrizione: «3. Mosse ammesse»
_TITOLO_SEZIONE = re.compile(r"^\d+\.\s+[^.\-][^.]{1,50}$")


def descrizione_html(testo: str, mostra_na: bool = True) -> str:
    """La descrizione di un gioco in HTML per le finestre, nella lingua in uso: i titoli numerati delle sezioni
    in grassetto e nel colore d'accento, staccati dal testo; i punti «- » come elenco, con
    il nome della voce in grassetto nel formato standard.

    Le voci «non applicabile», e i titoli delle sezioni che hanno solo quelle, portano la classe «na»
    (la pagina web le nasconde da sé); con `mostra_na` falso non ci sono proprio."""
    import html
    from ui.palette import ACCENT, MUTED
    standard = descrizione.e_standard(textwrap.dedent(str(testo or "")))
    testo = descrizione.nella_lingua(textwrap.dedent(str(testo or "")).strip())
    parti, primo = [], True
    spento = f": {tr(descrizione.NON_APPLICABILE)}."
    righe = testo.split("\n")
    for i, riga in enumerate(righe):
        pulita = riga.strip()
        if _TITOLO_SEZIONE.match(pulita):
            voci = []
            for seguente in map(str.strip, righe[i + 1:]):
                if _TITOLO_SEZIONE.match(seguente):
                    break
                if seguente:
                    voci.append(seguente)
            na = standard and bool(voci) and all(v.endswith(spento) for v in voci)
            if na and not mostra_na:
                continue
            classe = " class='na'" if na else ""
            parti.append(("" if primo else f"<div{classe} style='margin-top:10px'></div>")
                         + f"<div{classe} style='color:{ACCENT}; font-weight:bold; font-size:105%'>"
                         f"{html.escape(pulita)}</div>")
        elif pulita.startswith("- "):
            voce, due_punti, resto = pulita[2:].partition(": ")
            classe = ""
            if standard and due_punti:
                spenta = resto == f"{tr(descrizione.NON_APPLICABILE)}."
                if spenta:
                    if not mostra_na:
                        continue
                    classe = " class='na'"
                corpo = (f"<b>{html.escape(voce)}:</b> "
                         + (f"<span style='color:{MUTED}'>{html.escape(resto)}</span>" if spenta
                            else html.escape(resto)))
            else:
                corpo = html.escape(pulita[2:])
            parti.append(f"<div{classe} style='margin-left:22px; text-indent:-10px'>• {corpo}</div>")
        elif pulita:
            parti.append(f"<div>{html.escape(riga.rstrip())}</div>")
        primo = False
    return "".join(parti)


def _descrizioni(nome_lista: str) -> dict:
    """{valore: commento} di una lista del wizard, letti dal sorgente."""
    sorgente = open(os.path.join(ROOT, "core", "vocabolario_wizard.py"), encoding="utf-8").read()
    m = re.search(rf"^{nome_lista}\s*=\s*\[(.*?)^\]", sorgente, re.S | re.M)
    if not m:
        return {}
    voci = re.findall(r'^\s*"([^"]+)",[ \t]*(?:#[ \t]*(.*))?$', m.group(1), re.M)
    return {v: (c or "").strip() or _SENZA_COMMENTO.get(v, "") for v, c in voci}


#: descrizioni delle voci che nel wizard non hanno un commento
_SENZA_COMMENTO = {"nessuno": "nessun effetto: le carte vanno nella destinazione"}


def vocabolario() -> dict:
    """
    Valori ammessi per ogni campo: {campo: [(valore, descrizione, generato)]}.
    Le descrizioni vengono dai commenti delle liste del wizard.
    """
    from core.generatore_gioco import GeneratoreGioco
    desc_cond = _descrizioni("_DSL_CONDIZIONI")
    cond_generate = {c for c in vw._DSL_CONDIZIONI
                     if GeneratoreGioco._espr_condizione(None, c, "", "x", "y")}
    cond_generate.add("nessuna_pila_vuota")   # vale nelle distribuzioni dal tallone
    bt = [(m["id"], m["label"] + (" — richiede lookahead_max" if m["lk"] else ""),
           m["id"] in ("nessuno", "lookahead_regole")) for m in vw.BT_MODELLI]
    return {
        "zone.tipo": [(t, _ZONE_GENERATE.get(t, "solo disegno: distribuzione e mosse da scrivere"),
                       t in _ZONE_GENERATE) for t in vw.TIPI_ZONA],
        "mosse.da": [(v, d, v in _SORGENTI_GENERATE)
                     for v, d in _descrizioni("_DSL_ZONE_TIPI").items()],
        "mosse.a": [(v, d, v in _DESTINAZIONI_GENERATE)
                    for v, d in _descrizioni("_DSL_ZONE_TIPI").items()],
        "mosse.condizione": [(c, desc_cond.get(c, ""), c in cond_generate)
                             for c in vw._DSL_CONDIZIONI],
        "mosse.effetto": [(e, d, e in _EFFETTI_GENERATI)
                          for e, d in _descrizioni("_DSL_EFFETTI").items()],
        "distribuzione.schema": [(v, d, v in _DISTRIB_GENERATE)
                                 for v, d in _descrizioni("_DISTRIB_SCHEMI").items()],
        "distribuzione.coperte": [(v, d, True)
                                  for v, d in _descrizioni("_DISTRIB_COPERTE").items()],
        "zone.conta": [(v, d, True) for v, d in _descrizioni("_CONTEGGI_CONTATORE").items()],
        "zone.lati": [(v, d, True) for v, d in _descrizioni("_LATI_CORNICE").items()],
        "zone.disposizione": [(v, d, True) for v, d in _descrizioni("_DISPOSIZIONI").items()],
        "fine.tipo": [(v, d, v in _FINE_GENERATE)
                      for v, d in _descrizioni("_DSL_FINE_TIPI").items()],
        "output.risultato": [(v, d, True) for v, d in _descrizioni("_RISULTATI").items()],
        "strategia.modello": bt,
    }


# ---------------------------------------------------------------------------
# Analisi → configurazione del wizard (formato di _snap())
# ---------------------------------------------------------------------------

def _voce_ammessa(valore: str, ammessi: set) -> bool:
    """Il valore è tra gli ammessi; le voci con «(zona)» o «(regola)» accettano un nome
    (o più nomi separati da virgola) al posto della parola tra parentesi."""
    if valore in ammessi:
        return True
    voce = r"\w+(?::\w+)?"     # un nome, o nome:valore (fuori_base)
    mt = re.fullmatch(rf"(\w+)\(\s*{voce}(?:\s*,\s*{voce})*\s*\)", str(valore))
    return bool(mt) and any(re.fullmatch(rf"{mt.group(1)}\({voce}\)", a) for a in ammessi)


def senza_nulli(dati):
    """I campi scritti come null valgono come assenti (alcune IA li mettono invece di ometterli)."""
    if isinstance(dati, dict):
        return {k: senza_nulli(v) for k, v in dati.items() if v is not None}
    if isinstance(dati, list):
        return [senza_nulli(v) for v in dati if v is not None]
    return dati


def verifica(analisi: dict) -> list[str]:
    """Errori dell'analisi: campi mancanti e valori non ammessi. Vuota se va bene."""
    try:
        return _controlla(senza_nulli(analisi))
    except (AttributeError, TypeError, ValueError, KeyError) as e:
        # un campo di forma sbagliata (es. un testo al posto di un oggetto)
        return [tr("struttura non valida ({name}: {errore}): ogni campo deve avere la "
                   "forma descritta nel formato.", name=type(e).__name__, errore=e)]


def _controlla(analisi: dict) -> list[str]:
    """I controlli di verifica(), per un'analisi ben formata."""
    errori = []
    if analisi.get("formato") != FORMATO:
        errori.append(tr("«formato» deve essere «{formato}».", formato=FORMATO))
    if int(analisi.get("versione", 0) or 0) > VERSIONE:
        errori.append(tr("versione {versione} più nuova di quella del wizard "
                         "({versione2}).", versione=analisi.get('versione'), versione2=VERSIONE))
    gioco = analisi.get("gioco", {})
    nome = gioco.get("nome", "")
    if not re.fullmatch(r"[DS]_[A-Za-z0-9_]+", nome or ""):
        errori.append(tr("gioco.nome deve iniziare con D_ (deterministico) o S_ (strategico) e "
                         "contenere solo lettere, cifre e _."))
    voc = {k: {v for v, _, _ in voci} for k, voci in vocabolario().items()}
    zone = analisi.get("zone", [])
    nomi = [z.get("nome") for z in zone]
    regole = {m.get("nome") for m in analisi.get("mosse", [])}
    for b in analisi.get("pulsanti", []):
        if b.get("azione") not in regole:
            errori.append(tr("pulsante «{valore}»: «azione» deve essere "
                             "il nome di una regola di mosse[].", valore=b.get('etichetta') or b.get('azione')))
    jolly = (analisi.get("mazzo") or {}).get("jolly") or 0
    if not (isinstance(jolly, int) and 0 <= jolly <= 8):
        errori.append(tr("mazzo.jolly: un numero intero da 0 a 8."))
    if gioco.get("genere", "") not in ("", *vw.GENERI):
        errori.append(tr("gioco.genere «{genere}» non ammesso (sono: {elenco}).",
                         genere=gioco["genere"], elenco=", ".join(vw.GENERI)))
    if not zone:
        errori.append(tr("zone: almeno una zona."))
    for z in zone:
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", z.get("nome") or ""):
            errori.append(tr("zona «{nome}»: il nome diventa self.<nome>, solo minuscole, "
                             "cifre e _.", nome=z.get('nome')))
        if z.get("tipo") not in voc["zone.tipo"]:
            errori.append(tr("zona «{nome}»: tipo «{tipo}» non ammesso.", nome=z.get('nome'), tipo=z.get('tipo')))
        if "conta" in z and (z.get("tipo") != "contatore" or not _voce_ammessa(z["conta"], voc["zone.conta"])):
            errori.append(tr("zona «{nome}»: «conta» vale solo per i contatori, con un "
                             "valore di zone.conta.", nome=z.get('nome')))
        if "sistemate" in z and z.get("tipo") not in vw.TIPI_SISTEMATE:
            errori.append(tr("zona «{nome}»: «sistemate» vale solo per "
                             "{elenco}.", nome=z.get('nome'), elenco=', '.join(vw.TIPI_SISTEMATE)))
        if "lati" in z:
            from core.geometria import leggi_lati
            try:
                lati = leggi_lati(str(z["lati"]))
                somma = sum(k or 0 for _, k in lati)
                pile = int(z.get("pile", 7) or 7)
                if z.get("tipo") != "cornice":
                    errori.append(tr("zona «{nome}»: «lati» vale solo per le cornici.", nome=z.get('nome')))
                elif somma > pile or (all(k is not None for _, k in lati) and somma != pile):
                    errori.append(tr("zona «{nome}»: i lati danno {somma} pile, la zona "
                                     "ne ha {pile}.", nome=z.get('nome'), somma=somma, pile=pile))
            except ValueError as exc:
                errori.append(tr("zona «{nome}»: lati non validi ({errore}).", nome=z.get('nome'), errore=exc))
        if "disposizione" in z:
            from core.geometria import leggi_disposizione
            try:
                tipo_d, _ = leggi_disposizione(z["disposizione"])
                ammessi = vw.TIPI_DISPOSIZIONE
                if tipo_d and z.get("tipo") not in ammessi:
                    errori.append(tr("zona «{nome}»: «disposizione» vale solo per "
                                     "{elenco}.", nome=z.get('nome'), elenco=', '.join(ammessi)))
            except ValueError as exc:
                errori.append(tr("zona «{nome}»: {errore}.", nome=z.get('nome'), errore=exc))
    if len(set(nomi)) != len(nomi):
        errori.append(tr("zone: nomi ripetuti."))

    def zona_nota(campo, valore, dove):
        if valore and valore not in nomi:
            errori.append(tr("{dove}: {campo} «{valore}» non è una zona.", dove=dove, campo=campo, valore=valore))

    for d in analisi.get("distribuzione", []):
        zona_nota("zona", d.get("zona"), "distribuzione")
        for campo, chiave in (("schema", "distribuzione.schema"), ("coperte", "distribuzione.coperte")):
            if d.get(campo, "nessuna" if campo == "coperte" else None) not in voc[chiave]:
                errori.append(tr("distribuzione «{zona}»: {campo} «{valore}» non ammesso.",
                                 zona=d.get('zona'), campo=campo, valore=d.get(campo)))
    for m in analisi.get("mosse", []):
        dove = tr("mossa «{nome}»", nome=m.get('nome'))
        for campo, chiave in (("da", "mosse.da"), ("a", "mosse.a"),
                              ("condizione", "mosse.condizione"), ("effetto", "mosse.effetto")):
            if m.get(campo, "nessuno" if campo == "effetto" else None) not in voc[chiave]:
                errori.append(tr("{dove}: {campo} «{valore}» non ammesso.", dove=dove, campo=campo, valore=m.get(campo)))
        if m.get("operatore") in ("e", "o") and m.get("condizione2") not in voc["mosse.condizione"]:
            errori.append(tr("{dove}: condizione2 «{condizione2}» non ammessa.",
                             dove=dove, condizione2=m.get('condizione2')))
        from ui import dsl_vincoli
        try:
            dsl_vincoli.leggi(dsl_vincoli.dividi(m.get("parametro"))[1])
        except ValueError as exc:
            errori.append(f"{dove}: {exc}")
        if "costruzione" in (m.get("condizione"),
                             m.get("condizione2") if m.get("operatore") in ("e", "o") else None):
            from ui import dsl_costruzione
            try:
                dsl_costruzione.leggi(dsl_vincoli.dividi(m.get("parametro"))[0])
            except ValueError as exc:
                errori.append(f"{dove}: {exc}")
        for z in (m.get("da_zona") or "").split(","):  # i gruppi ammettono più zone
            zona_nota("da_zona", z.strip(), dove)
        zona_nota("a_zona", m.get("a_zona"), dove)
    for f in analisi.get("fine", []):
        if f.get("esito") not in ("vittoria", "sconfitta"):
            errori.append(tr("fine: esito «{esito}» deve essere vittoria o sconfitta.", esito=f.get('esito')))
        if f.get("tipo") not in voc["fine.tipo"]:
            errori.append(tr("fine: tipo «{tipo}» non ammesso.", tipo=f.get('tipo')))
    risultato = str(analisi.get("output", {}).get("risultato", "") or "")
    if risultato:
        mt = re.fullmatch(r"([^-]+?)\s*(?:-\s*\d+)?", risultato)
        if not mt or not _voce_ammessa(mt.group(1), voc["output.risultato"]):
            errori.append(tr("output.risultato «{risultato}» non ammesso: un valore della tabella "
                             "«output.risultato», con un eventuale « - N».", risultato=risultato))
        else:
            arg = re.search(r"\(([^)]*)\)", mt.group(1))
            for z in (arg.group(1).split(",") if arg else []):
                zona_nota("zona", z.split(":")[0].strip(), "output.risultato")
    regole = {m.get("nome") for m in analisi.get("mosse", [])}
    for z in zone:
        mt = re.fullmatch(r"(?:mosse|ribaltamenti)\((\w+)\)", str(z.get("conta", "")))
        if mt and mt.group(1) not in regole:
            errori.append(tr("zona «{nome}»: conta «{conta}», ma non c'è una mossa "
                             "«{group}».", nome=z.get('nome'), conta=z['conta'], group=mt.group(1)))
    modello = analisi.get("strategia", {}).get("modello", "")
    if modello and modello not in voc["strategia.modello"]:
        errori.append(tr("strategia.modello «{modello}» non ammesso.", modello=modello))
    motore = analisi.get("strategia", {}).get("motore", "")
    if motore:
        from core.motori_bt import MOTORI
        if motore not in MOTORI:
            errori.append(tr("strategia.motore «{motore}» non ammesso (sono: {elenco}).",
                             motore=motore, elenco=', '.join(MOTORI)))
        elif modello != "lookahead_regole":
            errori.append(tr("strategia.motore vale solo col modello «lookahead_regole»."))
    assunzioni = analisi.get("assunzioni", [])
    for r in analisi.get("assunzioni_non_accettate", []):
        if not isinstance(r, dict) or r.get("assunzione") not in assunzioni:
            errori.append(tr("assunzioni_non_accettate: ogni voce è {\"assunzione\": <testo uguale a "
                             "una voce di assunzioni>, \"nota\": <cosa fa il gioco vero>}."))
            break
    return errori


#: avviso salvato con il gioco (in italiano) per una voce che il wizard non genera
_NON_GENERATO = testi("«{v}» ({campo}) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE.")


def avviso_tradotto(avviso: str) -> str:
    """Un avviso salvato, nella lingua in uso."""
    m = re.fullmatch(r"«(.+)» \((.+?)\) è previsto ma .*", str(avviso))
    return tr(_NON_GENERATO, v=m[1], campo=m[2]) if m else avviso


def analisi_a_config(analisi: dict) -> tuple[dict, list[str]]:
    """
    Configurazione del wizard (formato di _snap(), per _carica_esempio) e note
    da mostrare: assunzioni e regole che il wizard non sa codificare.
    Solleva ValueError se l'analisi non passa verifica().
    """
    errori = verifica(analisi)
    if errori:
        raise ValueError("\n".join(errori))
    from core.output_config import _METRICHE_DISPONIBILI
    from core.elementi_designer import elemento_da_zona
    gioco, mazzo = analisi["gioco"], analisi.get("mazzo", {})
    strategia, output = analisi.get("strategia", {}), analisi.get("output", {})
    deterministico = gioco["nome"].startswith("D_")
    modello = strategia.get("modello") or ("nessuno" if deterministico else "lookahead_regole")
    ids_bt = [m["id"] for m in vw.BT_MODELLI]
    valori = str(mazzo.get("valori", "52"))

    # Descrizione: regole (sezioni 1-4), poi «5. Assunzioni» con le regole non esprimibili
    desc = componi_descrizione(gioco.get("descrizione", ""), analisi.get("assunzioni", []),
                               analisi.get("regole_non_esprimibili", []))

    metriche = output.get("metriche")
    meta = {
        "nome": gioco["nome"], "desc": desc,
        "bt": ids_bt.index(modello),
        **({"motore": strategia["motore"]} if strategia.get("motore") else {}),
        "m40": "40" in valori, "m52": "52" in valori or "40" not in valori,
        "mazzo_def": "40 carte" if valori.startswith("40|") else "52 carte",
        "doppio": bool(mazzo.get("senza_assi_doppio", False)),
        "n_mazzi": int(mazzo.get("copie", 1) or 1),
        "semi": "".join(s for s in vw.SEMI_WIZARD if s in str(mazzo.get("semi", "cqfp"))) or "cqfp",
        **({"senza": str(mazzo["senza"])} if mazzo.get("senza") else {}),
        **({"jolly": int(mazzo["jolly"])} if mazzo.get("jolly") else {}),
        **({"forza": str(mazzo["forza"])} if mazzo.get("forza") else {}),
        **({"genere": str(gioco["genere"])} if gioco.get("genere") else {}),
        "gioc": int(gioco.get("giocatori", 1) or 1),
        "vit_val": str(output.get("vittoria_valore", 0)),
        "vit_lbl": output.get("vittoria_etichetta", "Vittoria"),
        "asse_x": output.get("asse_x", "Carte rimaste"),
        "asse_y": output.get("asse_y", "Frequenza"),
        "risultato": str(output.get("risultato", "") or "carte_rimaste"),
        "layout": 0,
        "usa_builder_orig": False,
    }
    if metriche:
        meta["metriche"] = {k: k in metriche for k in _METRICHE_DISPONIBILI}

    params = [{"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero",
               "default": int(strategia.get("partite", 100) or 100)}]
    if vw.BT_MODELLI[ids_bt.index(modello)]["lk"]:
        params.append({"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero",
                       "default": int(strategia.get("lookahead_max", 2) or 2),
                       "min": int(strategia.get("lookahead_min_max", [1, 8])[0]),
                       "max": int(strategia.get("lookahead_min_max", [1, 8])[1])})
    for p in analisi.get("parametri", []):
        params.append({"chiave": p["chiave"], "etichetta": p.get("etichetta", p["chiave"]),
                       "tipo": p.get("tipo", "intero"), "default": p.get("default", ""),
                       **({"min": int(p["min"])} if "min" in p else {}),
                       **({"max": int(p["max"])} if "max" in p else {})})

    zone, designer = [], []
    for z in analisi["zone"]:
        zona = {"nome": z["nome"], "tipo": z["tipo"],
                "etichetta": z.get("etichetta") or z["nome"].replace("_", " ").title(),
                "n": int(z.get("pile", 7) or 7)}
        if z.get("conta", "a_mano") != "a_mano":
            zona["conta"] = z["conta"]
        if z.get("tipo") == "cornice":
            zona["lati"] = str(z.get("lati", "")).replace(" ", "") or "alto,destra,basso,sinistra"
        if str(z.get("disposizione", "")).replace(" ", "") not in ("", "normale"):
            zona["disposizione"] = str(z["disposizione"]).replace(" ", "")
        if z.get("sistemate"):
            zona["sistemate"] = True
        zone.append(zona)
        pos = z.get("posizione")
        if pos:
            larg, alt = _AREA_W - 2 * _MARGINE, _AREA_H - 2 * _MARGINE
            forma = z.get("forma")
            designer.append(elemento_da_zona(
                zona, _MARGINE + float(pos.get("x", 0)) * larg,
                _MARGINE + float(pos.get("y", 0)) * alt,
                float(pos.get("larghezza", 0.15)) * larg, float(pos.get("altezza", 0.2)) * alt,
                forma=(forma.get("colonne", 1), forma.get("righe", 1)) if forma else None))

    for i, b in enumerate(analisi.get("pulsanti", [])):
        # pulsante della partita a mano: un elemento del Designer, non una zona
        pos = b.get("posizione") or {}
        larg, alt = _AREA_W - 2 * _MARGINE, _AREA_H - 2 * _MARGINE
        designer.append({
            "tipo": "pulsante", "nome": f"pulsante_{b['azione']}" + (f"_{i}" if i else ""),
            "label": b.get("etichetta") or b["azione"].replace("_", " ").capitalize(),
            "x": int(_MARGINE + float(pos.get("x", 0.85)) * larg),
            "y": int(_MARGINE + float(pos.get("y", 0.9)) * alt),
            "w": int(float(pos.get("larghezza", 0.15)) * larg),
            "h": int(float(pos.get("altezza", 0.08)) * alt),
            "props": {"azione": b["azione"], **({"libero": True} if b.get("libero") else {})}})

    config = {
        "meta": meta, "params": params, "zone": zone, "designer": designer,
        "builder_originale": None,
        "distrib": [{"zona": d["zona"], "schema": d["schema"], "carte": int(d.get("carte", 1) or 1),
                     "coperte": d.get("coperte", "nessuna"),
                     **({"scelte": str(d["scelte"])} if d.get("scelte") else {})}
                    for d in analisi.get("distribuzione", [])],
        "mosse": [{"nome": m["nome"], "da": m["da"], "da_zona": m.get("da_zona", ""),
                   "a": m["a"], "a_zona": m.get("a_zona", ""), "condizione": m["condizione"],
                   "op": m.get("operatore", "") if m.get("operatore") in ("e", "o") else "",
                   "condizione2": m.get("condizione2", "sempre"),
                   "param": str(m.get("parametro", "") or ""),
                   "effetto": m.get("effetto", "nessuno")}
                  for m in analisi.get("mosse", [])],
        "fine": [{"esito": f["esito"], "tipo": f["tipo"], "zona": str(f.get("zona", "") or "")}
                 for f in analisi.get("fine", [])],
    }
    note = []
    if gioco.get("fonte"):
        note.append(tr("Analisi di {valore}: {fonte}",
                       valore=gioco.get('titolo') or gioco['nome'], fonte=gioco['fonte']))
    note += [tr("Assunzione: {a}", a=a) for a in analisi.get("assunzioni", [])]
    note += [tr("Da completare a mano: {r}", r=r) for r in analisi.get("regole_non_esprimibili", [])]
    voc, avvisi = vocabolario(), []
    for campo, valori_usati in (
            ("mosse.condizione", [m["condizione"] for m in config["mosse"]]
             + [m["condizione2"] for m in config["mosse"] if m["op"]]),
            ("mosse.effetto", [m["effetto"] for m in config["mosse"]]),
            ("fine.tipo", [f["tipo"] for f in config["fine"]]),
            ("zone.tipo", [z["tipo"] for z in zone])):
        non_generati = {v for v, _, g in voc[campo] if not g} & set(valori_usati)
        for v in sorted(non_generati):
            avvisi.append(_NON_GENERATO.format(v=v, campo=campo))
    note += map(avviso_tradotto, avvisi)
    # Le note restano nella configurazione del wizard (scheda «Assunzioni»), così
    # si salvano con il gioco installato e tornano nell'analisi esportata
    config["analisi"] = {
        "titolo": gioco.get("titolo", ""),
        "fonte": gioco.get("fonte", ""),
        "descrizione": gioco.get("descrizione", "").strip(),
        "desc_generata": desc,
        "assunzioni": list(analisi.get("assunzioni", [])),
        "regole_non_esprimibili": list(analisi.get("regole_non_esprimibili", [])),
        "avvisi": avvisi,
        # una voce per assunzione: accettata dopo il controllo umano? (di partenza sì)
        "verifiche": [{"accettata": True, "nota": ""} for _ in analisi.get("assunzioni", [])],
        # cosa cambia nel gioco se la risposta a un'assunzione è «No» (core/alternative.py)
        **({"alternative": copy.deepcopy(analisi["alternative"])} if analisi.get("alternative") else {}),
        # assunzioni che sono solo informazioni: non hanno un contrario da accettare
        **({"note": list(analisi["note"])} if analisi.get("note") else {}),
    }
    respinte = {r["assunzione"]: r.get("nota", "") for r in analisi.get("assunzioni_non_accettate", [])}
    for a, v in zip(config["analisi"]["assunzioni"], config["analisi"]["verifiche"]):
        if a in respinte:
            v.update(accettata=False, nota=respinte[a])
    # le risposte «No» che hanno un'alternativa cambiano subito le mosse
    for i, (a, v) in enumerate(zip(config["analisi"]["assunzioni"], config["analisi"]["verifiche"])):
        if not v["accettata"] and alternative.di(config["analisi"], a):
            alternative.rispondi(config, i, False)
    return config, note


# ---------------------------------------------------------------------------
# Configurazione del wizard → analisi (Esporta analisi gioco…)
# ---------------------------------------------------------------------------

def assunzioni_non_accettate(origine: dict) -> list[dict]:
    """Assunzioni che il controllo umano non ha accettato, con la nota di cosa fa il
    gioco vero: [{"assunzione": testo, "nota": testo}]."""
    return [{"assunzione": a, "nota": v.get("nota", "")}
            for a, v in zip(origine.get("assunzioni", []), origine.get("verifiche", []))
            if not v.get("accettata", True)]


def richiesta_correzione(origine: dict, file_analisi: str = "") -> str:
    """Richiesta da fare a Claude per correggere l'analisi dopo il controllo umano."""
    righe = [f"Nell'analisi allegata{f' ({file_analisi})' if file_analisi else ''}, nel formato "
             "descritto nel documento formato_analisi_gioco.md, queste assunzioni non sono state "
             "accettate dopo aver giocato a mano una partita vera:", ""]
    for i, r in enumerate(assunzioni_non_accettate(origine), 1):
        righe.append(f"{i}. «{r['assunzione']}»")
        righe.append(f"   Cosa succede nel gioco vero: {r['nota'] or '(non indicato)'}")
    righe += ["", "Correggi l'analisi: per ognuna cambia zone, distribuzione o mosse perché il gioco "
              "segua la regola vera, usando solo i valori ammessi dal documento. Se il formato non "
              "sa esprimerla, mettila in «regole_non_esprimibili» e scrivi in «assunzioni» "
              "l'approssimazione più vicina. Togli «assunzioni_non_accettate» e rispondi con un "
              "solo blocco JSON completo."]
    return "\n".join(righe)


def richiesta_correzione_completa(origine: dict, analisi: dict) -> str:
    """Richiesta di correzione in un solo file da allegare alla chat: istruzioni, formato e
    analisi da correggere (non servono altri allegati)."""
    righe = ["Questa è un'analisi di un solitario nel formato descritto nel documento "
             "«formato_analisi_gioco.md» qui sotto. Queste assunzioni non sono state accettate "
             "dopo aver giocato a mano una partita vera:", ""]
    for i, r in enumerate(assunzioni_non_accettate(origine), 1):
        righe.append(f"{i}. «{r['assunzione']}»")
        righe.append(f"   Cosa succede nel gioco vero: {r['nota'] or '(non indicato)'}")
    righe += ["", "Correggi l'analisi: per ognuna cambia zone, distribuzione o mosse perché il gioco "
              "segua la regola vera, usando solo i valori ammessi dal documento. Se il formato non "
              "sa esprimerla, mettila in «regole_non_esprimibili» e scrivi in «assunzioni» "
              "l'approssimazione più vicina. Togli «assunzioni_non_accettate». Non hai strumenti: "
              "lavora sul testo che hai. Rispondi con UN SOLO blocco JSON completo, senza altro "
              "testo.", "", "===== formato_analisi_gioco.md ====="]
    with open(FILE_DOCUMENTO, encoding="utf-8") as f:
        righe.append(f.read())
    righe += ["", "===== analisi da correggere =====",
              json.dumps(analisi, ensure_ascii=False, indent=2)]
    return "\n".join(righe)


def config_a_analisi(snap: dict) -> dict:
    """Analisi equivalente alla configurazione corrente del wizard (formato di _snap())."""
    m = snap["meta"]
    ids_bt = [b["id"] for b in vw.BT_MODELLI]
    modello = ids_bt[m.get("bt", 0)] if 0 <= m.get("bt", 0) < len(ids_bt) else "nessuno"
    lk = next((p for p in snap["params"] if p["chiave"] == "lookahead_max"), None)
    partite = next((p for p in snap["params"] if p["chiave"] == "n_partite"), None)
    designer = {d["nome"]: d for d in snap.get("designer", [])}
    larg, alt = _AREA_W - 2 * _MARGINE, _AREA_H - 2 * _MARGINE

    def posizione(nome):
        d = designer.get(nome)
        if not d:
            return {}
        out = {"posizione": {k: round(v, 3) for k, v in (
            ("x", (d["x"] - _MARGINE) / larg), ("y", (d["y"] - _MARGINE) / alt),
            ("larghezza", d["w"] / larg), ("altezza", d["h"] / alt))}}
        props = d.get("props", {})
        if d["tipo"] == "griglia":
            out["forma"] = {"colonne": props.get("n_cols", 1), "righe": props.get("n_rows", 1)}
        elif d["tipo"] in ("riga", "colonna") and props.get("n"):
            out["forma"] = ({"colonne": props["n"], "righe": 1} if d["tipo"] == "riga"
                            else {"colonne": 1, "righe": props["n"]})
        return out

    # con entrambi i mazzi il primo è il predefinito del parametro «Tipo mazzo»
    valori = (("40|52" if m.get("mazzo_def") == "40 carte" else "52|40")
              if m.get("m40") and m.get("m52") else ("40" if m.get("m40") else "52"))
    origine = snap.get("analisi") or {}
    respinte = assunzioni_non_accettate(origine)
    base = origine.get("base")
    if base:    # si esporta il gioco del «Sì»: i «No» li riapplica l'importazione
        snap = {**snap, **{s: base[s] for s in alternative.SEZIONI}}
        m = {**m, "desc": base["desc"]}
        origine = {**origine, "descrizione": base["descrizione"]}
    desc = m.get("desc", "")
    if origine and desc == origine.get("desc_generata"):
        desc = origine.get("descrizione", desc)   # senza le assunzioni aggiunte all'importazione
    return {
        "formato": FORMATO, "versione": VERSIONE,
        "gioco": {"nome": m.get("nome", "S_Gioco"),
                  "titolo": origine.get("titolo") or m.get("nome", ""),
                  "fonte": origine.get("fonte", ""), "descrizione": desc,
                  **({"genere": m["genere"]} if m.get("genere") else {}),
                  "giocatori": m.get("gioc", 1)},
        "mazzo": {"valori": valori, "semi": m.get("semi", "cqfp"),
                  **({"senza": m["senza"]} if m.get("senza") else {}),
                  **({"jolly": m["jolly"]} if m.get("jolly") else {}),
                  **({"forza": m["forza"]} if m.get("forza") else {}),
                  "copie": m.get("n_mazzi", 1), "senza_assi_doppio": m.get("doppio", False)},
        "parametri": [{"chiave": p["chiave"], "etichetta": p["etichetta"], "tipo": p["tipo"],
                       "default": p["default"],
                       **({"min": p["min"]} if p.get("min", 1) != 1 else {}),
                       **({"max": p["max"]} if p.get("max", 999999) != 999999 else {})}
                      for p in snap["params"]
                      if p["chiave"] not in ("n_partite", "lookahead_max", "mostra_log")],
        "zone": [{"nome": z["nome"], "tipo": z["tipo"], "etichetta": z.get("etichetta", ""),
                  **({"pile": z.get("n", 7)} if z["tipo"] in ("colonne", "righe", "griglia",
                                                              "circolare", "cornice",
                                                              "flauto_di_pan", "file_aperte") else {}),
                  **({"conta": z["conta"]} if z.get("conta") else {}),
                  **({"lati": z["lati"]} if z["tipo"] == "cornice" and z.get("lati") else {}),
                  **({"disposizione": z["disposizione"]} if z.get("disposizione") else {}),
                  **({"sistemate": True} if z.get("sistemate") else {}),
                  **posizione(z["nome"])} for z in snap["zone"]],
        **({"pulsanti": [{"azione": d.get("props", {}).get("azione", ""), "etichetta": d.get("label", ""),
                          "posizione": {k: round(v, 3) for k, v in (
                              ("x", (d["x"] - _MARGINE) / larg), ("y", (d["y"] - _MARGINE) / alt),
                              ("larghezza", d["w"] / larg), ("altezza", d["h"] / alt))},
                          **({"libero": True} if d.get("props", {}).get("libero") else {})}
                         for d in snap.get("designer", []) if d.get("tipo") == "pulsante"]}
           if any(d.get("tipo") == "pulsante" for d in snap.get("designer", [])) else {}),
        "distribuzione": [dict(d) for d in snap.get("distrib", [])],
        "mosse": [{"nome": x["nome"], "da": x["da"], "da_zona": x["da_zona"], "a": x["a"],
                   "a_zona": x["a_zona"], "condizione": x["condizione"],
                   **({"operatore": x["op"], "condizione2": x["condizione2"]} if x.get("op") else {}),
                   **({"parametro": x["param"]} if x.get("param") else {}),
                   "effetto": x["effetto"]} for x in snap.get("mosse", [])],
        "fine": [dict(f) for f in snap.get("fine", [])],
        "strategia": {"modello": modello,
                      **({"motore": m["motore"]} if modello == "lookahead_regole"
                         and m.get("motore", "gioco") != "gioco" else {}),
                      **({"lookahead_max": lk["default"]} if lk else {}),
                      **({"lookahead_min_max": [lk.get("min", 1), lk["max"]]}
                         if lk and (lk.get("min", 1), lk.get("max", 8)) != (1, 8) else {}),
                      **({"partite": partite["default"]} if partite else {})},
        "output": {"vittoria_valore": m.get("vit_val", "0"),
                   "vittoria_etichetta": m.get("vit_lbl", "Vittoria"),
                   "asse_x": m.get("asse_x", ""), "asse_y": m.get("asse_y", ""),
                   **({"risultato": m["risultato"]}
                      if m.get("risultato", "carte_rimaste") != "carte_rimaste" else {}),
                   "metriche": [k for k, v in m.get("metriche", {}).items() if v]},
        "assunzioni": list(origine.get("assunzioni", [])),
        **({"alternative": origine["alternative"]} if origine.get("alternative") else {}),
        **({"note": origine["note"]} if origine.get("note") else {}),
        **({"assunzioni_non_accettate": respinte} if respinte else {}),
        "regole_non_esprimibili": list(origine.get("regole_non_esprimibili", [])),
    }


def leggi(percorso: str) -> dict:
    with open(percorso, encoding="utf-8") as f:
        return senza_nulli(json.load(f))


def scrivi(analisi: dict, percorso: str):
    os.makedirs(os.path.dirname(os.path.abspath(percorso)), exist_ok=True)
    with open(percorso, "w", encoding="utf-8") as f:
        json.dump(analisi, f, indent=2, ensure_ascii=False)
        f.write("\n")


def analisi_disponibili() -> list[tuple[str, str]]:
    """[(titolo, percorso)] degli esempi, in ordine di nome del file. Un esempio dell'utente
    prende il posto di quello fornito con lo stesso nome."""
    file = {}
    for cartella in (CARTELLA_FORNITI, CARTELLA_ANALISI):
        if os.path.isdir(cartella):
            file.update({n: os.path.join(cartella, n) for n in os.listdir(cartella)
                         if n.endswith(".json")})
    out = []
    for nome, percorso in sorted(file.items()):
        try:
            titolo = leggi(percorso).get("gioco", {}).get("titolo") or nome[:-5]
        except (OSError, ValueError):
            continue
        out.append((titolo, percorso))
    return out


def si_puo_togliere(percorso: str) -> bool:
    """Gli esempi forniti non si cancellano, tranne che in modalità sviluppo."""
    return os.path.dirname(os.path.abspath(percorso)) == os.path.abspath(CARTELLA_ANALISI)


# ---------------------------------------------------------------------------
# Documento del formato (docs/formato_analisi_gioco.md)
# ---------------------------------------------------------------------------

#: Richiesta da fare a Claude in un'altra conversazione, con questo documento
#: allegato (anche nel menu Aiuto → Analizza un nuovo gioco con l'IA)
RICHIESTA_CLAUDE = (
    "Leggi la pagina <LINK> con le regole di un solitario e scrivi la sua analisi "
    "nel formato descritto nel documento allegato (formato_analisi_gioco.md), "
    "seguendo la sezione «Ricavare l'analisi da una pagina web». Rispondi con un "
    "solo blocco JSON valido. Usa solo i valori ammessi dalle tabelle; ciò che le "
    "regole chiedono e il formato non sa dire va in «regole_non_esprimibili»; ciò "
    "che la pagina non dice, o dice in modi diversi, e hai dovuto decidere va in "
    "«assunzioni»."
)

_INTRO = """\
# Formato «analisi del gioco» (versione {versione})

Questo documento descrive un file JSON che riassume l'analisi di un solitario
di carte: mazzo, zone del tavolo, distribuzione iniziale, mosse, fine partita e
strategia. Il wizard dell'Analizzatore Solitari lo importa (*Esempi → Esempi…*,
pulsante *Importa…*, oppure *Esempi → Importa da esempio…* / *Importa da database…*) e ne genera il
gioco; il pulsante *Esporta…* della finestra Esempi e *Esporta analisi gioco…* fanno il contrario.

Il documento basta da solo: si può dare a Claude (o a chi analizza il gioco)
insieme al link delle regole, senza altro contesto. **Generato da
`ui/analisi_gioco.py`** (`.venv/bin/python -m ui.analisi_gioco --doc`): i valori
ammessi sono quelli del wizard.

## Ricavare l'analisi da una pagina web

### La richiesta da fare a Claude

{richiesta}

Con Claude Code nella cartella del progetto basta chiedere «analizza <LINK> e
aggiungilo agli esempi»: legge questo documento, scrive il file in `analisi/`,
lo verifica e lo prova (passi 6–7 qui sotto).

### Procedura

1. **Leggi tutta la pagina**: il testo principale, gli esempi, le «istruzioni
   rapide» o FAQ in fondo. Le pagine spesso ripetono le regole in più punti e
   non sempre in modo uguale.
2. **Raccogli i fatti**, uno per riga del modello qui sotto. Per ognuno annota
   se la pagina lo dice, lo mostra solo in un esempio, o non lo dice.
   - *Mazzo*: quante carte, quali semi (`c q f p`), quante copie. Se la pagina
     dà solo i totali (es. 54 sul tavolo + 50 nel tallone = 104), ricavali.
   - *Zone*: ogni pila o gruppo di pile del tavolo, con nome, tipo e numero di
     pile: colonne, celle libere (`griglia` con una pila per cella), basi per
     seme (`basi_seme`), basi che raccolgono sequenze complete (`scarti`),
     tallone (`pila_coperta`), pozzo (`pila`).
   - *Distribuzione*: quante carte in ogni zona, in che ordine, quali coperte.
     Ricorda che il mazzo si distribuisce dalla carta di sopra e che `resto`
     posa il resto del mazzo come tallone.
   - *Mosse*: per ogni movimento consentito, da dove a dove, a quale condizione
     (seme, colore, ordine crescente o decrescente, cosa accetta una pila
     vuota), quante carte insieme, cosa succede dopo (carta scoperta, sequenza
     completa che esce).
   - *Fine*: quando si vince; quando si perde (spesso la pagina non lo dice:
     di solito `nessuna_mossa`).
   - *Strategia*: `nessuno` (gioco `D_`, senza scelte) o `lookahead_regole`
     (gioco `S_`, con scelte).
3. **Traduci ogni regola** con la tabella «Come rendere le regole più comuni»
   e i valori ammessi. Le mosse sono in ordine di priorità: prima quelle verso
   le basi, poi gli spostamenti sul tavolo, per ultime le pescate dal tallone.
4. **Risolvi le ambiguità** con la regola più specifica e coerente con il
   resto della pagina (o con la versione classica del gioco) e scrivi la scelta
   in `assunzioni`, con le due versioni della pagina. Esempi reali: FreeCell
   conta le carte spostabili insieme dalle sole celle libere nel testo e anche
   dalle colonne vuote nelle istruzioni rapide; Eight Off ammette su una
   colonna vuota un Re nelle istruzioni rapide e anche una sequenza che inizia
   con un Re nel testo; Spider a 2 semi accetta su una colonna vuota «qualsiasi
   sequenza» o solo «sequenze dello stesso seme».
5. **Ciò che il formato non sa dire** (es. punteggio, limite di tempo, regole
   di un secondo giocatore) va in `regole_non_esprimibili`; non serve per
   giocare se non cambia le mosse possibili. Se cambia le mosse, scegli
   l'approssimazione più vicina e spiegala in `assunzioni`.
6. **Salva e verifica**: scrivi il file come `analisi/<nome>.json` (il nome è
   quello del gioco, `D_…` o `S_…`) e controllalo con
   `.venv/bin/python -m ui.analisi_gioco analisi/<nome>.json`.
7. **Prova nel wizard**: *Esempi → Esempi…*, scegli il gioco, *Carica nel
   wizard*. «Cosa resta da fare» deve essere vuoto o contenere solo ciò che è in
   `regole_non_esprimibili`; *Controlla compatibilità* deve passare. Infine
   *Salva e installa* e gioca qualche partita nell'Analizzatore: una
   percentuale di vittorie 0 o 100 di solito indica una regola sbagliata.

Il file in `analisi/` compare nella finestra *Esempi* del wizard, da cui si
carica, si esporta in un altro file o si reimporta.

## Come ragiona il gioco generato

- Le carte sono coppie `(valore, seme)`: valori `1 2 … 10 J Q K` (52 carte) o
  `1 … 7 J Q K` (40 carte); semi `c` cuori, `q` quadri, `f` fiori, `p` picche.
  Il rango va da 1 (Asso) al numero di valori (Re).
- Ogni zona diventa un attributo `self.<nome>` del gioco. Le zone a più pile
  (colonne, righe, griglia, circolare, cornice, flauto_di_pan) sono liste di pile; la cima di una
  pila è l'ultima carta.
- A ogni passo il gioco elenca le mosse legali di tutte le regole, **nell'ordine
  delle regole**. Un gioco D_ (deterministico) esegue la prima mossa legale che
  non riporta a una posizione già vista; un gioco S_ (strategico) sceglie con la
  strategia (look-ahead sulle regole). L'ordine delle regole è quindi la
  priorità: mettete prima le mosse da fare per prime.
- Il nome del gioco (`gioco.nome`) ha il prefisso D_ se non c'è scelta, S_ se
  le regole lasciano scegliere tra più mosse, e il suffisso `_wiz`: il wizard lo
  corregge da solo se non corrisponde alla strategia (`strategia.modello`).
- Il look-ahead valuta le posizioni così: carte sistemate (molto), carte
  coperte (meno), carte già in ordine secondo la regola di costruzione
  (`scende`, `scende_stesso_seme`, `colore_alterno_scende` tra pile della
  stessa zona). Se per qualche mossa nulla migliora, pesca dal tallone; se per
  pescare non devono esserci pile vuote (`nessuna_pila_vuota`), prima le
  riempie. Dopo 300 mosse senza migliorare si arrende.
- La partita finisce quando vale una condizione di vittoria o di sconfitta, o
  quando non c'è una mossa che porti a una posizione nuova.
- Risultato = carte rimaste: il mazzo meno le carte nelle basi (`basi_seme`) e
  quelle uscite dal gioco (zona `scarti`, destinazione `fuori_gioco`, gruppi
  `coppia`/`terna`/`gruppo`, effetti `elimina_coppia` / `rimuovi_sequenza`).
  0 = vittoria.
- Carte libere: la carta in cima a ogni pila scoperta (pile singole non coperte
  e zone a più pile). Con `coppia(zona)`, `terna(zona)` e `gruppo(zona)` le
  condizioni valgono per **tutto il gruppo**: `stesso_valore`, `stesso_seme`,
  `seme_o_valore`, `somma_target` (somma dei ranghi, Asso = 1, J = 11, Q = 12,
  K = 13 nel mazzo da 52), `somma_target_variabile`, `valori_elenco`, `sempre`.
  Un solo `parametro` per regola: non si combinano `somma_target` e
  `valori_elenco`. Con più di 12 carte libere `gruppo` cerca solo gruppi di 2 o
  3 carte (salvo con sole condizioni di valore o seme).
- Le carte coperte si tengono solo per le zone a più pile: la distribuzione
  dice quante sono coperte, e la carta che resta in cima si scopre da sola.
- Mazzo e tallone si trattano come a mano. Il mazzo mescolato è in mano coperto
  e si distribuisce dalla carta di sopra; le carte date una alla volta su una
  pila finiscono una sopra l'altra. Lo schema `resto` posa le carte rimaste
  così come sono: la prossima carta del mazzo è la cima del tallone, e si pesca
  sempre da sopra. Gli scarti (pozzo) si impilano scoperti; quando si riusano
  come tallone (`ricicla_*`) si capovolgono, così la prima carta scartata torna
  in cima. La destinazione `sotto(zona)` mette le carte sotto la pila, coperte,
  nell'ordine in cui sono (es. le carte vinte sotto il tallone).

## Struttura

```json
{{
  "formato": "analisi-solitario",
  "versione": {versione},
  "gioco": {{
    "nome": "S_NomeGioco_wiz",
    "titolo": "Nome leggibile",
    "fonte": "https://… (pagina delle regole)",
    "descrizione": "1. Tipo mazzo\\n- Carte: 52, un mazzo.\\n- Ordine dei valori: …\\n- Opzioni: …\\n\\n2. Preparazione del tavolo\\n- Tavolo: …",
    "giocatori": 1
  }},
  "mazzo": {{"valori": "52", "semi": "cqfp", "copie": 1, "senza_assi_doppio": false}},
  "parametri": [{{"chiave": "n_round", "etichetta": "Giri", "tipo": "intero", "default": 3}}],
  "zone": [
    {{"nome": "tallone", "tipo": "pila_coperta", "etichetta": "Tallone",
      "posizione": {{"x": 0.0, "y": 0.0, "larghezza": 0.1, "altezza": 0.2}}}},
    {{"nome": "colonne", "tipo": "colonne", "etichetta": "Colonne", "pile": 7,
      "posizione": {{"x": 0.0, "y": 0.3, "larghezza": 1.0, "altezza": 0.7}},
      "forma": {{"colonne": 7, "righe": 1}}}}
  ],
  "distribuzione": [{{"zona": "colonne", "schema": "scala", "carte": 1, "coperte": "tranne_ultima"}}],
  "mosse": [
    {{"nome": "colonna_base", "da": "ogni_pila(zona)", "da_zona": "colonne",
      "a": "base_del_seme(zona)", "a_zona": "basi",
      "condizione": "stesso_seme_sale", "operatore": "o", "condizione2": "asso_su_vuota",
      "parametro": "", "effetto": "nessuno"}}
  ],
  "fine": [{{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}},
           {{"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}}],
  "strategia": {{"modello": "lookahead_regole", "lookahead_max": 3, "partite": 100}},
  "output": {{"vittoria_valore": 0, "vittoria_etichetta": "Vittoria",
             "asse_x": "Carte rimaste", "asse_y": "Frequenza",
             "metriche": ["lookahead", "n", "vinte", "pct_vinte", "media", "std", "vmin", "vmax"]}},
  "assunzioni": ["…cosa la fonte non dice e come lo si è deciso…"],
  "regole_non_esprimibili": ["…regole che il formato non sa dire…"]
}}
```

### Descrizione del gioco

Sempre queste cinque sezioni e queste 21 voci, nell'ordine; una riga per voce, frasi brevi
e schematiche. Se una voce non ha senso per il gioco si scrive «non applicabile».

```text
{modello_descrizione}
```

- Descrive **il gioco come lo gioca il programma** (zone, distribuzione, mosse e fine di
  questa analisi), non come lo racconta la fonte: se i due differiscono, la differenza va in
  «Scelte fatte» o in «Regole non applicate».
- Parole proprie: niente frasi prese o tradotte dalla fonte, né rimandi («la pagina dice…»),
  né termini interni del programma.
- «Opzioni» elenca con la loro etichetta i parametri che cambiano le regole, compresi quelli
  che si aggiungono da soli («Tipo mazzo», «Carte per pescata», «Con rimescolamento»,
  «Max ribaltamenti»); non «Partite» e «Look-ahead Max».

### Campi

| Campo | Significato |
|---|---|
| `gioco.nome` | Nome del file del gioco: `D_` se il giocatore non ha scelte, `S_` se le ha (allora serve una strategia). Lettere, cifre, `_`. |
| `gioco.descrizione` | Le regole in italiano nel formato standard: le cinque sezioni e le 21 voci di «Descrizione del gioco», tutte e nell'ordine. Finisce nel gioco e nella documentazione; la fonte resta in `gioco.fonte`. |
| `mazzo.valori` | `"52"`, `"40"`, oppure `"40\\|52"` / `"52\\|40"`: il gioco chiede quale mazzo usare, il primo è il predefinito. |
| `mazzo.semi` | Semi delle carte: lettere tra `c q f p` (es. `"c"` per un solo seme). |
| `mazzo.copie` | Quante copie del mazzo, con quei semi, si mescolano insieme (es. Spider 1 seme: semi `"c"`, copie 8 = 104 carte). |
| `gioco.genere` | Facoltativo: `"avventura"` per le avventure con le carte (Scoundrel); senza, è un solitario. |
| `mazzo.senza` | Facoltativo: valori tolti dal mazzo (`"Q,K"`) o solo alcune carte, col seme dopo i due punti (`"J:cq,A:cq"` = niente Fanti e Assi rossi). |
| `mazzo.forza` | Facoltativo: valori in punti diversi dal rango, per i vincoli `punti` e `deboli` (`"A=14"`; senza, Asso 1, Fante 11, Donna 12, Re 13). |
| `mazzo.jolly` | Quanti jolly si aggiungono al mazzo, in tutto (facoltativo, da 0 a 8). |
| `mazzo.senza_assi_doppio` | Caso speciale: due mazzi da 52 senza assi (Stella). |
| `parametri` | Parametri in più chiesti all'utente (`intero`, `booleano`, `scelta`). Partite, look-ahead e log li aggiunge il wizard. `n_round` dà il numero di ribaltamenti a `ricicla_tallone_n`; `carte_pescate` le carte per pescata; `rimescola` (booleano) il predefinito di «Con rimescolamento» dei giochi con `ricicla_*`. Gli interi possono avere `min` e `max` (es. giri da 2 a 9). |
| `zone[].nome` | Nome dell'attributo `self.<nome>`: minuscole, cifre, `_`. |
| `zone[].tipo` | Vedi tabella «zone.tipo». |
| `zone[].pile` | Numero di pile, per le zone a più pile. |
| `zone[].conta` | Solo per i `contatore`: cosa mostra (tabella «zone.conta»). Facoltativo, predefinito `a_mano`. |
| `zone[].lati` | Solo per le `cornice`: i lati del rettangolo con le pile, nell'ordine delle pile (alto da sinistra a destra, destra dall'alto in basso, basso da destra a sinistra, sinistra dal basso in alto), ognuno con `:pile` facoltativo; esempi nella tabella «zone.lati». Le file (alto, basso) prendono gli angoli. Senza numeri le pile si ripartiscono secondo la forma della `posizione`. Predefinito: tutti e quattro i lati. |
| `zone[].disposizione` | Facoltativa, solo per `pila`, `colonne`, `righe`, `griglia`, `file_aperte`: come si disegnano le pile, senza cambiare le regole (tabella «zone.disposizione»). `stella:N`: le pile sull'anello N attorno al centro di una stella (angoli e metà dei lati; 9 pile sull'anello 1 = griglia 3×3); più zone `stella` sono anelli concentrici con lo stesso centro, nel rettangolo che le contiene tutte (Stella: basi `stella:3`, cornice `stella:2`, mazzetti `stella:1`); `stella:0` è il centro, una pila sola (il centro delle figure della Stella). `serpente`: carte affiancate da sinistra a destra senza sovrapporsi, al bordo si scende sotto l'ultima e si torna indietro, piccole quanto serve perché stia tutto il mazzo (Serpentone). |
| `zone[].sistemate` | Facoltativa (`true`), solo per `pila`, `colonne`, `righe`, `griglia`, `circolare`, `file_aperte`: le carte della zona contano come sistemate, non più «carte rimaste» (basi senza distinzione di seme o due per seme, Buco nero). Serve quando la zona non è `basi_seme` né `scarti`; con `basi_complete` su una zona così la vittoria è «nessuna carta rimasta». |
| `zone[].posizione` | Dove sta la zona sul tavolo, in frazioni (0–1) di larghezza e altezza del tavolo: angolo in alto a sinistra (`x`, `y`) e dimensioni. Facoltativa. |
| `zone[].forma` | Come sono disposte le pile della zona: `colonne` × `righe` (es. 8 posti su 2 righe: 4 × 2). Facoltativa. |
| `pulsanti[]` | Facoltativo: pulsanti sul tavolo della partita a mano, per le mosse che non si fanno trascinando una carta (ridistribuire, rimescolare). `azione` = nome di una regola di `mosse[]`, `etichetta` = testo del pulsante, `posizione` come per le zone; con `libero: true` (messo da sé quando lo si sposta nel Designer) sta esattamente lì, anche sopra le carte. Il pulsante si accende quando la mossa è permessa e mostra i rimescolamenti rimasti; senza pulsanti la partita a mano ne mette uno da sola per le mosse `tutta(zona)` → `ogni_pila(zona)`. |
| `distribuzione[]` | Passi della distribuzione iniziale, nell'ordine: ognuno prende le carte dal mazzo mescolato, dall'inizio. `carte` = quante carte (per pila con `per_pila`, la prima pila con `scala`). Il passo `resto` va per ultimo. |
| `mosse[]` | Regole delle mosse, in ordine di priorità. `da`/`a` dicono quali carte si muovono e dove, `da_zona`/`a_zona` in quale zona; `condizione` (con `operatore` `e`/`o` e `condizione2`) quando è legale; `parametro` un numero per la condizione o la pesca (`somma_target`: la somma, `"8\\|11"` = 8 con il mazzo da 40 carte e 11 con quello da 52; pesca: carte per volta); `effetto` cosa succede dopo. |
| `fine[]` | Condizioni di vittoria e sconfitta. `zona` è la zona controllata; per `n_carte_rimaste` è il numero di carte. |
| `strategia.modello` | Come si sceglie la mossa: `nessuno` per i D_, `lookahead_regole` per gli S_. |
| `strategia.motore` | Motore di ricerca delle simulazioni (`core/motori_bt.py`), solo con `lookahead_regole`. Facoltativo: di solito si omette (il motore standard) e si sceglie dopo un confronto dei motori. |
| `strategia.lookahead_max`, `strategia.lookahead_min_max` | Look-ahead predefinito e i limiti del parametro, `[min, max]` (predefinito `[1, 8]`). |
| `output` | Grafico delle statistiche: valore che vale vittoria (0 carte rimaste), etichette degli assi, metriche mostrate. |
| `output.risultato` | Il valore di una partita (0 = vittoria), tabella «output.risultato». Facoltativo, predefinito `carte_rimaste`. Si può togliere un numero fisso: `"carte_rimaste - 4"` (Aces up: i 4 assi restano). |
| `assunzioni` | Ciò che la fonte non specifica e l'analisi ha deciso (es. «distribuzione solo se nessuna colonna è vuota, regola classica»). Nella descrizione, voce «Scelte fatte», solo quelle che cambiano il gioco. |
| `regole_non_esprimibili` | Regole che il formato non sa dire, da scrivere a mano nel codice. Vanno riassunte anche nella voce «Regole non applicate» della descrizione. |
| `assunzioni_non_accettate` | Facoltativo, lo scrive il wizard: le assunzioni che chi ha controllato l'analisi giocando una partita vera non ha accettato, come `{{"assunzione": <testo identico a una voce di assunzioni>, "nota": <cosa fa il gioco vero>}}`. Chi corregge l'analisi cambia zone, distribuzione o mosse secondo la nota e toglie la voce. |
| `alternative` | Facoltativo: che cosa cambia nel gioco se a un'assunzione si risponde «No», come `{{"assunzione": <testo identico>, "modifiche": [[operazione, …]], "frasi": [[prima, dopo]]}}`; le operazioni sono descritte in `core/alternative.py`. Chi scrive o corregge un'analisi conserva quelle già presenti. |
| `note` | Facoltativo: le voci di `assunzioni` (testo identico) che sono solo informazioni, senza un contrario da accettare. |

### Come rendere le regole più comuni

| Regola | Come si scrive |
|---|---|
| Carta dalla cima di una pila singola (scarto, riserva) | `da: "cima(zona)"` o `"pozzo"`, `da_zona: "<pila>"` |
| Carta libera in fondo a ogni colonna | `da: "ogni_pila(zona)"` |
| Spostare una sequenza ordinata | `da: "sequenza(zona)"`: la condizione dice anche come le carte devono seguirsi. Senza parametro si sposta la sequenza più lunga; `parametro: "tutte"` anche solo una parte |
| Spostare una carta scoperta con tutte quelle che la coprono, anche in disordine (Yukon, Scorpion) | `da: "carta_e_sopra(zona)"`: la condizione vale solo tra la carta più bassa e la destinazione |
| Vincere con le serie Re→Asso lasciate sul tavolo (Scorpion, Wasp) | `output.risultato: "fuori_serie(colonne)"` e `fine` di vittoria `risultato_zero`; niente effetto `rimuovi_sequenza` |
| Basi senza distinzione di seme | zona `griglia` con `sistemate: true`; per farle partire dagli Assi, passo di distribuzione `assi` |
| Spostare al massimo celle libere + 1 carte (FreeCell, Eight Off) | `da: "sequenza(zona)"`, `parametro: "libere(celle)"`; `"libere(celle,colonne)"` conta anche le colonne vuote |
| Il valore o il seme di partenza delle basi lo sceglie la prima carta che ci va | condizione `valore_delle_basi` (o `seme_delle_basi`) per aprire una base vuota, unita con `o` alla regola di salita; `valore_basi_avviate` se da quella sorgente si può solo dopo che una base è iniziata |
| Basi che si aprono con vincoli sulle altre basi | `base_unica` (nessuna comincia con la stessa carta: due basi per seme), `base_in_sequenza` (un valore sotto la base a sinistra), `apre_a_colori` con `parametro` `"base2:2,base3:3"` (colori alternati tra le basi), `apre_colonna_basi` con `parametro` = basi per colonna (Moojub), `osmosi`; `colore_diverso` per alternare i colori sopra la carta di arrivo. Le basi a più pile vanno in una zona `griglia` con `sistemate: true` |
| Raccogliere o ridistribuire solo N volte, senza mescolare, in mazzetti da N | `da: "tutta(zona)"` con `parametro`: `giri:2` (limite, anche per `capovolgi` e `mescola`), `inverso` (pile dall'ultima alla prima), `ordine` (con `ridistribuisci`: senza mescolare), `per:3` (mazzetti da 3, gli altri restano vuoti) |
| Il pozzo si rimescola prima di ogni giro | `parametro: "mescola"` sulla mossa dal tallone con `ricicla_*`: accende di partenza il parametro «Con rimescolamento», che ogni gioco con `ricicla_*` ha comunque (spento) |
| La stessa distribuzione mette carte anche nella riserva | `parametro: "extra:2>riserva"` (`salvo_ultimo` = non nell'ultimo giro); riserva giocabile a tallone finito con `tallone_vuoto` |
| Durante la distribuzione le carte giocabili vanno subito sulle basi e il mazzetto non si salta | distribuzione come mossa obbligatoria `cima(zona)` del tallone → `ogni_pila(zona)` con `a_turno`, dopo le regole obbligatorie delle basi; le altre mosse con `tallone_vuoto` |
| Basi con un ordine di valori qualsiasi | `costruzione` con `sequenza:K.1.J.2.10` al posto del verso |
| Basi in un ordine qualsiasi di valori, uguale per tutte; basi che salgono o scendono, ma tutte nello stesso verso | condizione `ordine_comune` (Genesis); vincolo `verso_comune` con `costruzione` `su_o_giu,stesso_seme,giro` (The Little Corporal). Se all'inizio ci vanno le quattro carte di un valore scelto a caso: distribuzione `prima_carta` con `scelte: "tutte"` |
| Carte date a una scoperta e una coperta (Trillium) | `coperte: "alternate"` nella distribuzione: l'ultima di ogni pila è scoperta, quella sotto coperta, e così via |
| Una colonna vuota prende le carte di quella accanto (Moving Left) | vincolo `riempi_da_destra` in tutte le regole che tolgono carte dalle colonne |
| Una cella occupata blocca la colonna vicina (Flipper) | vincolo `bloccata_da:celle` nelle regole che prendono o posano sulle colonne; le due zone hanno le stesse pile |
| Pile in file sovrapposte, che si scoprono quando le due sopra sono vuote e su cui si costruisce (Guardian) | una zona sola `colonne` con le pile contate dalla fila più bassa, vincolo `sovrapposte:3+4+5` nelle regole che la usano, `posti_arrivo:1+2+3` per le pile che si riempiono da vuote, `disposizione: "figura:…"` per il disegno. Se sulle carte non si costruisce, basta una `piramide` |
| Quando o dove una regola vale (fasi, limiti) | vincoli dopo una barra in fondo a `parametro`, es. `"tutte \\| vuote:tallone+riserva"`. Partita: `vuote:z1+z2`, `restano:z1+z2`, `volte:N`, `mai:<regola>`, `dopo:<regola>=N`, `restano_giri:<regola>` (non più dopo l'ultima ridistribuzione), `turno:N` e `fine_turno:<regola>`, `mai_di_fila`. Mossa: `max:N`, `min:N`, `da_max:N`, `carte:N`, `a_sinistra`, `semi:cq`, `posti:1+2` (con `finche:<regola>`), `riserva_vicina:<zona>`, `verso_fisso`, `dopo_completa:<basi>`, `dopo_prima_completa`, `sotto_le_basi:<zona>`, `valore_basi_o_completa:<zona>`, `prima_se_vuota:<zona>`. Dopo la mossa: `porta:N` (riempie la pila dal tallone fino a N) |
| Trapunte, piramide rovesciata, capi delle colonne | vincoli `trapunta:8` (griglia a carte alternate), `rovesciata:<griglia>` (file 7…1), `estremi` (con `ogni_carta`), `corta` (solo sulla colonna più corta). Griglie fino a 104 posti |
| Gruppi vicini, blocchi, birilli | `adiacenti:N`, `di:N`, `birilli:<zona>` con `primo_tiro`, `tutte_le_pile`; blocco di carte vicine: `da: "ogni_carta(zona)"` con condizione `blocco_somma` e `parametro: "10,20,30"` |
| Vuoti che accettano solo certe carte (Gaps, Maze) | `zona_vuota` con `accanto:13` o `labirinto`; risultato `fuori_fila(griglia:13)` o `fuori_labirinto(griglia)`; ridistribuzione che lascia le sequenze: `ridistribuisci` con `parametro: "righe:13,giri:2"` |
| Punteggi e vittorie speciali | risultato `somma_cime(zona:91)`, `fuori_torre(zona)`, `punti_poker(griglia:200)`, `punti_cribbage(griglia:61,starter:1)` (lo starter è la seconda zona); il valore è quanto manca (0 = vittoria) |
| Gruppi di soli certi valori, eliminazioni a griglia piena, carta «detta» | vincoli `solo:1+2+3`, `di:2+3+4`, `in_serie:z1+z2`, `contato:<contatore>`, `vicina:N`, `azzera:<regola>`, `a_vuoto:<regola>`; con `ogni_carta(zona)` la condizione `tra_uguali` (parametro: la pila che fa da prima carta) |
| Sequenze con una regola d'ordine diversa da quella di posa; gruppi e coppie composte; basi per colore | vincoli `ordine:<condizione>`, `figura_e_somma:18`, `diversi`, `per_colore:2` (con `costruzione` `sale,stesso_colore`); per scartare a scelta una serie completa: `sequenza` → `fuori_gioco` con `carte:13` e `ordine:` |
| Pile di lunghezze date, o scambio nella pila con tre carte di un valore | distribuzione `quante` con `scelte: "8,7,6,5"`; `di_mezzo` con `carte: 3`, `scelte: "J>riserva"` |
| Colonne coi buchi che restano (Babette) | colonne in una `griglia` di 104 posti, vincolo `sotto_libera:8`, effetto `nuova_riga` con `parametro: "colonne:8"`; per raccoglierle per colonna `capovolgi` con `colonne:8` |
| Intreccio che può girare in tondo (Leoni's Own) | effetto `scambia_cima` col vincolo `catena:basi_su+basi_giu`: legale solo se arriva a una carta da giocare |
| Carte che vanno sulle basi mentre si distribuisce; esilio | distribuzioni `con_basi` (`scelte: "basi_asso,basi_re"`), `in_base` (`scelte: "J:c,10:f>basi"`, dopo `per_pila`), `esilio` (`scelte: "tredicesima>esiliate"`) |
| Ridistribuzioni particolari | effetto `semina` (un mazzetto alla volta dall'ultimo, con `vuote:tallone`) ed `esilio` (raccoglie e ridistribuisce con l'esilio, `n_round` volte) |
| Scarto nel crib e punti del cribbage | `ogni_carta` di una pila verso il crib con `max:2` / `min:2,max:4`; effetto `cribbage` (`tutta(crib,mano1,mano2)`, `parametro: "punti:4"`) e risultato `punti_mancanti(punti:101)` |
| Scambio con la carta indicata (Pas de Deux) | distribuzione `doppio`; `scambia_cima` tra i posti della griglia con `indicata:pozzo,in_linea:13,volte:1` e `azzera:scambia` sulla pesca |
| Coppie che aprono insieme una base | `coppia(zona)` con destinazione `base_del_seme(zona)` |
| Vuoti che accettano solo un seme o un valore, una sola sequenza per seme | vincoli `su_vuota:c` (seme), `apre_con:6` (valore), `seme_unico` (nella zona di arrivo un seme solo in una pila), `da_min:N` (pila di partenza di almeno N carte) |
| Re scoperto che va in fondo alla sua pila | vincolo `re_in_fondo:<zona>` sulle regole che scoprono carte (vale anche alla distribuzione) |
| Gruppo di carte uguali di cui una resta sul tavolo | `gruppo(zona)` con `stesso_valore` e vincolo `tiene_una` |
| Posti di due zone legati uno all'altro (la base sopra la sua Donna, Donna e Re accanto all'Asso) | vincoli `legata:<zona>`, `legata:<zona>=seme`; attorno a una carta estratta a caso `apre_prima:<zona>` e `apre_dopo:<zona>` |
| Pozzi riempiti a turno; pile ricaricate una volta ciascuna nell'ordine che si vuole | vincoli `a_rotazione` (con `azzera:<regola>` si riparte dalla prima) e `una_per_giro` (con `turno:N`), da `cima(zona)` del tallone |
| Regole che valgono da un certo momento | vincoli `dopo_carta:7` (uscita una carta di quel valore), `progresso:N` (sistemate almeno N carte dall'ultima volta) |
| Limiti su che cosa si muove e su che cosa si posa | vincoli `intera`, `valori:2+3`, `mai_su:J+Q+K`, `al_massimo:A=1` |
| Griglie dove conta il posto vicino | vincoli `contigua:N`, `sul_bordo:N`, `arrivo_libero:N`; effetto `scivola` con `righe:N,alterna` (Sterzate Brusche) |
| Un valore per colonna e un seme per riga, scelto giocando (Sofia) | vincoli `riga_del_seme:7.8.9.10.J.Q.K.A` e `doppia_a_posto:<zona>`; risultato `fuori_riga(griglia)` |
| Due carte che vanno a posto insieme (Quattro Dame) | `costruzione` con `sale,stesso_seme,passo:2` e vincolo `ponte:<zona>` |
| Serie Re→Asso lasciate sul tavolo a colori alterni (Four Stacks, Yukon Kings) o di qualsiasi seme | risultato `fuori_serie(colonne:colori_alterni)` o `fuori_serie(colonne:qualsiasi_seme)` (contano anche le carte ancora nel tallone) e fine `risultato_zero` |
| Serie Asso→Re lasciate sul tavolo (Secondo K) | risultato `fuori_serie(colonne:sale)` e fine `risultato_zero` |
| Raccolte e ridistribuzioni con scelte | `ordine_libero:N` su `capovolgi` (dalla raccolta N, ordine delle pile a scelta), `vuoti_a_caso` con `righe:N`, `vuoti_prima` con `semina`, `salta:<zona>=N` sulla distribuzione dal tallone |
| Limite di figure sul tavolo; mazzi usati uno dopo l'altro | distribuzioni `al_massimo` (`carte: 3`, `scelte: "J,Q,K"`, dopo `per_pila`) e `mazzi_in_fila` (prima di `resto`) |
| Conteggio detto a voce che ricomincia (Uno, Due, Tre) | fine `coincidenza` con zona `banco:3` |
| Si toglie la carta di mezzo tra due vicine (Biscione) | `ogni_carta(zona)` con parametro `+2m` e condizione `seme_o_valore`; vittoria con al più N carte: fine `n_carte_rimaste` o risultato `carte_rimaste - N`; `punti_poker(griglia:200d)` conta anche le diagonali |
| Posti da riempire subito, scambi tra righe | vincoli `buchi:z1+z2`, `non_a_posto:V`, `scambio:V`, `sostituibile:riserva=R+z1=2` |
| Poker reale cercato nelle pile; Re scambiato con una coperta | effetti `cerca_reale` e `scambia_re`; risultato `coperte_o_fuori_posto(zona)` |
| Carte precise messe sul tavolo prima di distribuire (quattro 2 sulle basi, il K♠ al vertice) | distribuzione `scelte` con il campo `scelte`: `"5"` = tutte le carte di quel valore, `"A:*"` = una di seme qualsiasi, `"K:p"` = quella carta, `"a_caso:c"` = una carta a caso di quel seme (qualunque sia il mazzo), `"2-10:c"` = una a caso di quel seme con rango (posto del valore nel mazzo, Asso = 1) da 2 a 10. Vanno una per pila, per seme nelle `basi_seme`, in cima al mazzo per la `piramide`. Mettere questi passi per primi |
| I Re vanno in fondo al loro mazzetto | passo `in_fondo` con `scelte: "K"`, dopo la distribuzione della zona |
| Mai due carte dello stesso valore nella stessa colonna | distribuzione `per_pila_distinte` |
| Le carte di un valore che escono mentre si forma la riserva vanno sulle basi | passo `n_carte` con `scelte: "1>basi"` |
| Il «becco» di Penguin | passo `becco` sulle colonne con `scelte` = nome della zona basi_seme, poi `fino_a`; colonne vuote con `vuota_sotto_base` |
| Mazzo ridotto (senza Donne e Re, picchetto) | `mazzo.senza`: `"Q,K"` |
| Punti vita, mostri, armi e pozioni (Scoundrel) | contatore con `conta: "punti(20:20)"`, fine di sconfitta `punti_a_zero`; le regole cambiano i punti col vincolo `punti:vita=-valore` (o `+valore`, `-differenza` rispetto alla prima carta della pila di arrivo), `punti_volte:1` se vale una volta sola per stanza |
| Un'arma che, dopo un mostro, vale solo contro mostri più deboli | vincolo `deboli:pari`, `deboli:meno` o `deboli:scelta` (parametro booleano `pari`), con `min:1`; l'arma nuova prende il posto della vecchia con l'effetto `sostituisce`; la zona dell'arma è `sistemate` |
| Una stanza nuova quando restano pochi posti pieni | dal tallone a `ogni_pila(zona)` con parametro `nei_vuoti:3 \\| unica, azzera:<regola>` ed effetto `automatica` |
| Rimettere le carte del tavolo in fondo al tallone (fuggire) | `tutta(zona)` → `sotto(zona)` con `inverso`, vincoli `buchi:<zona>`, `volte:1`; le altre regole la riabilitano con `azzera:<regola>`; un `pulsanti[]` per farla nella partita a mano |
| Jolly: va su ogni carta e riceve ogni carta | `mazzo.jolly`: `2`, e nella regola la condizione `jolly` unita con `o` a quella normale (es. `adiacente_rango` `o` `jolly`). Senza quella condizione il jolly non si posa su nessuna carta e nessuna si posa su di lui; per dire «solo il jolly» c'è `valori_elenco` con `JO`, per «tutte tranne il jolly» `valori_elenco` con i valori normali. Se alla fine i jolly restano sul tavolo il risultato è `carte_rimaste - 2` (Thieves, Wildcards) |
| Basi che salgono ognuna con un passo diverso | `costruzione` con `passo:posto` (la prima pila di 1, la seconda di 2…) o `passo:zona=marcatori`; `fino:K` o `fino_posto` per le basi che si chiudono |
| Si distribuisce una carta alla volta e intanto si può giocare; un Re (o Donna) apre una nuova colonna | niente distribuzione delle colonne: mossa `cima(zona)` del tallone → `ogni_pila(zona)` con `apre_o_continua` e `parametro: "K"`; il primo Re con `scelte: "K:*"`; la colonna col solo Re vale vuota: `solo_carta_di_partenza` |
| Un Re già posato sulla prima base di una zona a più pile | distribuzione `re_sulle_prime` con `carte` = quante pile |
| Costruzione con verso, passo, giro o seme particolari (stesso colore, seme diverso, rotazione dei semi, salti di 2 o 3) | condizione `costruzione` con `parametro`: verso `scende`, `sale` o `su_o_giu`, poi le voci facoltative `stesso_seme`, `stesso_colore`, `colori_alterni`, `seme_diverso`, `rotazione:cfqp` (la carta mossa ha il seme che segue quello che la riceve), `passo:N` (`passo:scelta` = parametro del gioco), `giro` (dopo il Re l'Asso), `giro_salvo_base_asso`, `massimo:13` (basi che fanno il giro), `base:2` (la pila di arrivo parte da quel valore), `non_su:K`, `blocco:stesso_seme` (vincolo delle sequenze spostate insieme). Es. `"scende,stesso_seme,giro"`. Su una pila vuota è falsa: unirla con `o` a `zona_vuota` |
| Costruire su qualsiasi seme, spostare insieme solo carte dello stesso seme (Spider 2 e 4 semi) | condizione `scende_seq_stesso_seme` |
| Celle libere (una carta per cella) | zona `griglia` con `pile` = numero di celle; verso le celle `a: "ogni_pila(zona)"` con `zona_vuota`, dalle celle `da: "ogni_pila(zona)"` |
| Carte che partono nelle celle (Eight Off: 4 carte in 8 celle) | passo `a_giro` con `carte: 4` sulla zona delle celle: una carta in ciascuna delle prime 4 |
| Su una base per seme | `a: "base_del_seme(zona)"`, `stesso_seme_sale` o `asso_su_vuota` |
| Su una colonna vuota | `operatore: "o"`, `condizione2: "zona_vuota"` (qualsiasi carta) o `"re_su_vuota"` |
| Pescare dal tallone al pozzo | `da: "tallone"`, `a: "pozzo"`, `parametro`: carte per volta, effetto `ricicla_*` per i giri |
| Distribuire una carta su ogni colonna | `da: "tallone"`, `a: "ogni_pila(zona)"`, `a_zona: "<colonne>"`; `nessuna_pila_vuota` se vietato con colonne vuote |
| Distribuire più carte per pila, e le ultime altrove (Algerian) | stessa mossa con `parametro: "per_pila:2,lascia:8"` (2 carte per pila a giro, le ultime 8 restano nel tallone) e una seconda mossa verso l'altra zona con `parametro: "ultime:8"` (solo quando ne restano al massimo 8) |
| Riempire un posto vuoto dal tallone | `da: "cima(zona)"`, `da_zona: "tallone"`, `a: "ogni_pila(zona)"`, `zona_vuota` |
| Eliminare due carte libere che formano una coppia | `da: "coppia(zona)"`, `a: "fuori_gioco"`, condizione sul gruppo (`somma_target` con la somma nel parametro, `stesso_valore`…) |
| Eliminare tre carte (es. J+Q+K dello stesso seme) | `da: "terna(zona)"`, `a: "fuori_gioco"`, `valori_elenco` con parametro `"J,Q,K"`, `operatore: "e"`, `condizione2: "stesso_seme"` |
| Eliminare tutte le carte libere dello stesso valore (o seme) | `da: "gruppo(zona)"`, `a: "fuori_gioco"`, `stesso_valore` (o `stesso_seme`): il gruppo è formato da tutte le carte libere uguali, almeno due |
| Eliminare carte libere che sommano un valore | `da: "gruppo(zona)"`, `somma_target` con la somma nel parametro: si provano prima i gruppi più numerosi |
| Carte libere prese da più zone | `da_zona` con le zone separate da virgola, es. `"tavolo,pescata"` (solo per coppia, terna, gruppo) |
| Eliminare una carta da sola (es. i Re) | `da: "ogni_pila(zona)"` o `"cima(zona)"`, `a: "fuori_gioco"`, `valori_elenco` con parametro `"K"` |
| Togliere una sequenza completa Re→Asso | effetto `rimuovi_sequenza` sulle mosse che portano carte in colonna |
| Vittoria quando non restano carte | `tutte_zone_vuote`, o `n_carte_rimaste` con `zona: "0"` |
| Vittoria con le basi complete | `basi_complete` con `zona: "<basi>"` |
| Mostrare quante carte restano | zona `contatore` con `conta: "carte_rimaste"` |
| Contare le volte che si fa una mossa (il numero detto a voce) | zona `contatore` con `conta: "mosse(<nome della mossa>)"`; fine `coincidenza` con `zona: "<pila>"` perde quando la carta in cima alla pila ha il valore del contatore |
| Indovinare una carta pensata (Ferroviere) | zona `carta_pensata`: il gioco pensa a caso una carta non ancora indovinata; condizione `uguale_pensata` |
| Carte che vanno al loro posto (pila i per il valore i) | `a: "posto_della_carta(zona)"`, effetto `scambia_cima` per prendere in mano la carta che c'era; risultato `fuori_posto(zona)` |
| Eliminare una carta qualsiasi di una fila (non solo la cima) | `da: "ogni_carta(zona)"`; con zona `file_aperte` il `parametro` `"+2"` confronta la carta con quella due posti più avanti (Serpentone) |
| Eliminare coppie solo se allineate in una griglia (Aces Square; gli Assi non si eliminano) | `da: "coppia(zona)"` sulla zona `griglia`, `condizione: "stesso_seme_senza_assi"` (`"stesso_seme"` se anche gli Assi si eliminano), `operatore: "e"`, `condizione2: "stessa_riga_o_colonna"`, `parametro: "colonne:5"` |
| Compattare la griglia verso l'alto a sinistra e riempirla dal tallone | `da: "tallone"`, `a: "ogni_pila(zona)"` sulla zona `griglia`, `condizione: "sempre"`, `effetto: "compatta"`. È una mossa facoltativa (si possono eliminare altre coppie prima): va dopo le regole che eliminano |
| Spostare una carta (o la sua pila) su quella N posti prima in una fila, prendendone il posto (Accordion) | `da: "ogni_carta(zona)"` su zona `file_aperte`, `a: "fuori_gioco"`, `parametro` `"+N"`, `effetto: "porta_al_posto"`: la carta scelta è quella coperta ed esce, quella N posti più a destra viene al suo posto e le successive scorrono. Di ogni pila basta la carta in cima |
| Prendere tutta una pila (rimettere il pozzo nel tallone, rimescolare) | `da: "tutta(zona)"` con effetto `capovolgi`, `mescola` o `ridistribuisci` |
| Mossa obbligatoria appena possibile (riempire la colonna vuota dalla riserva) | effetto `obbligatoria`: se è legale si fa solo lei |
| Mossa solo quando non ce ne sono altre (ridistribuire) | condizione `nessuna_altra_mossa` |
| TriPeaks | zona `tripeaks`, distribuzione `tripeaks` con `carte` = file (4: 3, 6, 9, 10 carte); mossa `esposta(zona)` → `cima(zona)` con `adiacente_rango` |
| Piramide | zona `piramide`, distribuzione `piramide` con `carte` = file; carte libere con `da: "esposta(zona)"` o con i gruppi |

## Valori ammessi

La colonna **generato** dice se il wizard scrive il codice di quella voce. Le
voci con «no» si possono usare, ma il gioco generato le segna `# DA
COMPLETARE`: se possibile si preferiscono le altre, altrimenti la regola va
anche in `regole_non_esprimibili`.
"""

_ESEMPIO = """
## Esempio completo

`analisi/S_Spider1seme_wiz.json` (Spider a 1 seme, da https://www.solitalian.it/spider-1seme):

```json
{esempio}
```
"""


def genera_documento() -> str:
    """Testo di docs/formato_analisi_gioco.md."""
    richiesta = "\n".join("> " + r for r in textwrap.wrap(RICHIESTA_CLAUDE, 76))
    parti = [_INTRO.format(versione=VERSIONE, richiesta=richiesta,
                           modello_descrizione=descrizione.modello())]
    for campo, voci in vocabolario().items():
        parti.append(f"\n### {campo}\n\n| Valore | Descrizione | Generato |\n|---|---|---|")
        for valore, descr, generato in voci:
            parti.append(f"| `{valore}` | {descr.replace('|', chr(92) + '|')} | {'sì' if generato else 'no'} |")
    esempio = os.path.join(CARTELLA_FORNITI, "S_Spider1seme_wiz.json")
    if os.path.exists(esempio):
        parti.append(_ESEMPIO.format(esempio=open(esempio, encoding="utf-8").read().strip()))
    return "\n".join(parti) + "\n"


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "--doc":
        os.makedirs(os.path.dirname(FILE_DOCUMENTO), exist_ok=True)
        with open(FILE_DOCUMENTO, "w", encoding="utf-8") as f:
            f.write(genera_documento())
        print(f"Scritto {os.path.relpath(FILE_DOCUMENTO, ROOT)}")
        return 0
    esito = 0
    for percorso in argv:
        try:
            analisi = leggi(percorso)
        except (OSError, ValueError) as e:
            print(f"{percorso}: non leggibile ({e})")
            esito = 1
            continue
        errori = verifica(analisi)
        if errori:
            esito = 1
            print(f"{percorso}: {len(errori)} errori")
            for e in errori:
                print(f"  - {e}")
            continue
        _, note = analisi_a_config(analisi)
        print(f"{percorso}: valida")
        for n in note:
            print(f"  · {n}")
    return esito


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, ROOT)
    sys.exit(main(sys.argv[1:]))
