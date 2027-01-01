"""
ui/glossario_mosse.py
=====================

Testi sui campi della scheda «4 Mosse» del wizard: documentazione dei campi, glossario
delle voci delle tendine (sezione della Guida) e tooltip. Qui non c'è nulla di Qt.

I significati delle voci sono i commenti delle liste ``_DSL_*`` di ``core/vocabolario_wizard.py``
(letti da ``ui.analisi_gioco.vocabolario``): una voce nuova entra da sola nel glossario
e nei tooltip.
"""
import html
import re
from functools import lru_cache

from ui import analisi_gioco, dsl_costruzione, dsl_vincoli
from core.lingua import testi, testi_html, tr, tr_html, traduci

#: cosa si mette in ogni campo di una riga: (campo, come si compila, cosa si scrive)
CAMPI = testi([
    ("Nome", "testo libero",
     "Nome della regola, senza spazi (es. riserva_base). Entra nei nomi dei metodi generati "
     "e si usa in contatori «mosse(nome)», fine partita e vincoli (mai:nome, dopo:nome=2)."),
    ("Da", "tendina",
     "Da quale tipo di posto parte la carta."),
    ("Zona (da)", "testo",
     "Nome di una zona della scheda Tavolo. Per coppia, terna, gruppo e tutta anche più "
     "zone separate da virgola (tavolo,pescata)."),
    ("A", "tendina",
     "Verso quale tipo di posto va la carta."),
    ("Zona (a)", "testo",
     "Nome della zona di arrivo, preso dalla scheda Tavolo. Non serve con fuori_gioco."),
    ("Se", "tendina",
     "Condizione perché la mossa sia legale."),
    ("o / e", "tendina",
     "Vuoto: vale solo la prima condizione. Altrimenti si combina la seconda."),
    ("Seconda condizione", "tendina",
     "Attiva solo se è scelto «o» oppure «e»; ha le stesse voci di «se»."),
    ("Par", "testo",
     "Parametro facoltativo: cosa si scrive dipende da sorgente, condizione ed effetto "
     "(vedi il glossario). In fondo, dopo una barra, si aggiungono i vincoli."),
    ("Effetto", "tendina",
     "Che cosa succede dopo la mossa, oltre allo spostamento."),
])

#: spiegazione generale di ogni campo, in cima al tooltip
TITOLI = testi({
    "da": "Sorgente: da dove parte la carta",
    "a": "Destinazione: dove va la carta",
    "condizione": "Condizione di legalità della mossa",
    "op": "Combina con una seconda condizione",
    "condizione2": "Seconda condizione (usata solo se è scelto «o» oppure «e»)",
    "effetto": "Effetto dopo la mossa",
})

OPERATORI = testi({
    "": "vale solo la prima condizione",
    "o": "basta che sia vera una delle due condizioni",
    "e": "devono essere vere tutte e due le condizioni",
})

# Cosa si scrive in «par», secondo la voce scelta
PAR_SORGENTI = testi({
    "sequenza(zona)": "vuoto: la sequenza ordinata più lunga; tutte: anche solo una parte; "
                      "libere(celle,…): una parte, al massimo 1 + le pile vuote di quelle zone",
    "ogni_carta(zona)": "+N: confronta la carta con quella N posti più in là; +Nm: esce la carta di mezzo tra le due (Biscione)",
    "tallone": "verso una pila: carte per pescata (1 o 3); verso più pile: per_pila:N, "
               "lascia:K (ne restano K nel tallone), salta:<zona>=N (non sulle pile il cui posto in "
               "quella zona ha già N carte), ultime:K (solo con al massimo K carte), "
               "nei_vuoti:N (una carta sulle sole pile vuote, quando sono almeno N); "
               "sul riciclo: mescola, extra:N>zona[,salvo_ultimo]",
    "tutta(zona)": "giri:N (al massimo N volte), inverso, ordine, per:N, "
                   "ordine_libero:N (dalla raccolta N le pile si prendono nell'ordine che si vuole)",
})
PAR_CONDIZIONI = testi({
    "somma_target": "la somma cercata, es. 13; «8|11» = 8 con 40 carte, 11 con 52",
    "blocco_somma": "le somme ammesse, es. 10,20,30",
    "valori_elenco": "i valori, es. J,Q,K",
    "apre_o_continua": "il valore che apre una pila nuova, es. K",
    "apre_colonna_basi": "quante basi per colonna",
    "apre_a_colori": "zona:valore,…",
    "tra_uguali": "il numero della pila che fa da prima carta",
    "stessa_riga_o_colonna": "colonne:N (larghezza della griglia)",
    "costruzione": "verso (scende, sale, su_o_giu) ed eventuali voci, es. scende,stesso_colore "
                   "(elenco nel glossario)",
})
PAR_EFFETTI = testi({
    "porta_al_posto": "+N oppure -N: di quanti posti",
    "nuova_riga": "colonne:N",
    "cribbage": "punti:4 (contatore e numero di mani)",
    "cerca_reale": "i valori del poker reale",
    "scambia_re": "il valore e la zona, es. «K | ore»",
    "ridistribuisci": "giri e ordine come per tutta(zona)",
})

#: significato delle voci delle tendine che non vengono dal vocabolario del wizard
SEMPLICI = {
    "esito": testi({
        "vittoria": "Se la condizione è vera la partita è vinta.",
        "sconfitta": "Se la condizione è vera la partita è persa.",
    }),
    "param.tipo": testi({
        "intero": "Un numero, con minimo, massimo e valore predefinito.",
        "booleano": "Una casella da spuntare: vero o falso.",
        "scelta": "Un elenco di opzioni tra cui scegliere.",
    }),
    "layout": testi({
        "colonne": "Carte in colonne a ventaglio, una accanto all'altra.",
        "righe": "Carte in righe, una sotto l'altra.",
        "griglia": "Posti disposti a griglia.",
        "circolare": "Pile disposte in cerchio, come nell'Orologio.",
        "strappacamicia": "Il tavolo di Strappacamicia: le mani dei giocatori e il piatto.",
        "stella": "Disposizione a stella, con un centro e anelli attorno.",
    }),
    "mazzo_def": testi({
        "52 carte": "Il gioco parte con il mazzo da 52 carte; si può cambiare nell'Analizzatore.",
        "40 carte": "Il gioco parte con il mazzo da 40 carte; si può cambiare nell'Analizzatore.",
    }),
}


def significati(campo: str) -> dict:
    """{voce: spiegazione} di una tendina: ``campo`` è un campo di
    ``analisi_gioco.vocabolario`` oppure una chiave di :data:`SEMPLICI`."""
    if campo in SEMPLICI:
        return {voce: tr(t) for voce, t in SEMPLICI[campo].items()}
    if campo == "strategia.modello":
        from core.vocabolario_wizard import BT_MODELLI
        return {m["id"]: tr(m["desc"]) for m in BT_MODELLI}
    righe = {}
    for voce, desc, generato in analisi_gioco.vocabolario()[campo]:
        testo = tr(desc)
        if not generato:
            testo = f"{testo}\n{tr(_NOTA_A_MANO)}"
        righe[voce] = testo
    return righe


_NOTA_A_MANO = testi("Il wizard non scrive il codice per questa voce: resta da completare a mano.")

#: campo del tooltip -> (campo di analisi_gioco.vocabolario, parametri delle voci)
_VOCI = {
    "da": ("mosse.da", PAR_SORGENTI),
    "a": ("mosse.a", {}),
    "condizione": ("mosse.condizione", PAR_CONDIZIONI),
    "condizione2": ("mosse.condizione", PAR_CONDIZIONI),
    "effetto": ("mosse.effetto", PAR_EFFETTI),
}


@lru_cache(maxsize=1)
def _vocabolario() -> dict:
    v = analisi_gioco.vocabolario()
    return {campo: {voce: (desc, generato) for voce, desc, generato in v[nome]}
            for campo, (nome, _par) in _VOCI.items()}


def significato(campo: str, voce: str) -> str:
    """Significato di una voce di una tendina, con il parametro e l'eventuale avviso."""
    if campo == "op":
        return tr(OPERATORI.get(voce, ""))
    desc, generato = _vocabolario()[campo].get(voce, ("", True))
    righe = [tr(desc)]
    par = _VOCI[campo][1].get(voce)
    if par:
        righe.append(tr("Par: {par}", par=tr(par)))
    if not generato:
        righe.append(tr(_NOTA_A_MANO))
    return "\n".join(r for r in righe if r)


def tooltip(campo: str, voce: str) -> str:
    """Testo del tooltip di una tendina con il contenuto scelto."""
    scelta = voce or tr("(vuoto)")
    return f"{tr(TITOLI[campo])}\n\n{scelta}: {significato(campo, voce)}"


def tooltip_parametro(generale: str, da: str, condizioni: list, effetto: str) -> str:
    """Tooltip di «par»: che cosa significa con le voci scelte nella riga."""
    usi = [(da, PAR_SORGENTI)] + [(c, PAR_CONDIZIONI) for c in condizioni] + [(effetto, PAR_EFFETTI)]
    righe = [f"{voce}: {tr(tabella[voce])}" for voce, tabella in usi if voce in tabella]
    if not righe:
        righe = [tr("Le voci scelte in questa riga non richiedono un parametro.")]
    return generale + "\n\n" + "\n".join(righe)


def _prima_riga(campo: str, voce: str) -> str:
    """Il significato di una voce, senza parametro né avvisi."""
    if campo == "op":
        return tr(OPERATORI.get(voce, ""))
    return tr(_vocabolario()[campo].get(voce, ("", True))[0])


def _zona_di(voce: str, nome: str) -> str:
    """La voce con il nome della zona al posto di «zona» (es. cima(zona) -> cima(tallone))."""
    return voce.replace("(zona)", f"({nome})") if "(zona)" in voce else voce


def descrivi_zona(nome: str, zone: dict, mosse: list, distrib: list, fuori: int = -1) -> str:
    """Una zona nel gioco in costruzione: tipo, pile, carte ricevute all'inizio, mosse che la usano.

    ``zone`` è nome -> zona della scheda Tavolo; ``mosse`` e ``distrib`` sono le liste di
    dizionari delle schede Mosse e Distribuzione; ``fuori`` è l'indice della mossa da
    escludere dall'elenco (quella che si sta guardando)."""
    z = zone.get(nome)
    if z is None:
        return tr("«{nome}»: non c'è nella scheda Tavolo", nome=nome)
    testo = tr("«{nome}»: zona «{valore}», tipo {tipo}", nome=nome, valore=tr(z.get('etichetta') or nome), tipo=z['tipo'])
    if z.get("n"):
        testo += tr(" con {n} pile", n=z['n'])
    passi = [d for d in distrib if d.get("zona") == nome]
    if passi:
        testo += tr(". All'inizio riceve: ") + "; ".join(
            f"{d['schema']}" + ("" if d["schema"] == "resto" else f" {d['carte']}")
            + ("" if d.get("coperte", "nessuna") == "nessuna" else f" ({d['coperte']})")
            for d in passi)
    else:
        testo += tr(". All'inizio non riceve carte")
    da = [m["nome"] for k, m in enumerate(mosse) if k != fuori and nome in _nomi(m.get("da_zona"))]
    a = [m["nome"] for k, m in enumerate(mosse) if k != fuori and nome in _nomi(m.get("a_zona"))]
    if da:
        testo += tr(". Le carte ne escono con: ") + ", ".join(da)
    if a:
        testo += tr(". Ci arrivano con: ") + ", ".join(a)
    return testo


def _nomi(zone) -> list:
    return [n.strip() for n in (zone or "").split(",") if n.strip()]


def descrizione_mossa(m: dict) -> str:
    """La regola letta come una frase: da dove a dove, a quale condizione, con quale effetto."""
    da, a = m.get("da", ""), m.get("a", "")
    frase = tr("«{regola}» prende {da} ({che_da}) e la porta a {a} ({che_a})",
               regola=m.get("nome") or tr("mossa"), da=_zona_di(da, m.get("da_zona") or "?"),
               che_da=_prima_riga("da", da), a=_zona_di(a, m.get("a_zona") or "?"),
               che_a=_prima_riga("a", a))
    cond = m.get("condizione", "")
    if cond:
        frase += tr("; è legale se {cond} ({prima_riga})", cond=cond, prima_riga=_prima_riga('condizione', cond))
        if m.get("op") and m.get("condizione2"):
            frase += (f", {tr('oppure') if m['op'] == 'o' else tr('e inoltre')} "
                      f"{m['condizione2']} ({_prima_riga('condizione2', m['condizione2'])})")
    if m.get("param"):
        frase += tr("; parametro «{param}»", param=m['param'])
    if m.get("effetto") not in (None, "", "nessuno"):
        frase += tr("; poi: {effetto} ({prima_riga})",
                    effetto=m['effetto'], prima_riga=_prima_riga('effetto', m['effetto']))
    return frase + "."


def contesto(campo: str, indice: int, mosse: list, zone: dict, distrib: list, fine: list) -> str:
    """Il tooltip del campo letto nel gioco: la frase della regola e, per i campi che
    nominano zone, cosa sono quelle zone nel gioco.

    ``indice`` è la posizione della regola nella scheda Mosse."""
    m = mosse[indice]
    righe = [tr("Nel tuo gioco:"), descrizione_mossa(m)]
    if campo in ("da", "da_zona"):
        nomi = _nomi(m.get("da_zona"))
    elif campo in ("a", "a_zona"):
        nomi = _nomi(m.get("a_zona"))
    else:
        nomi = []
    righe += [descrivi_zona(n, zone, mosse, distrib, indice) + "." for n in nomi]
    if campo == "nome":
        nome = m.get("nome") or ""
        citata = [o["nome"] for k, o in enumerate(mosse)
                  if k != indice and nome and nome in (o.get("param") or "")]
        citata += [tr("fine partita ({tipo})", tipo=f['tipo']) for f in fine if nome and nome in f.get("zona", "")]
        zone_conta = [n for n, z in zone.items() if nome and nome in str(z.get("conta", ""))]
        citata += [tr("contatore {n}", n=n) for n in zone_conta]
        righe.append(tr("Citata da: ") + ", ".join(citata) + "." if citata
                     else tr("Nessun'altra regola, contatore o fine partita la cita."))
        righe.append(tr("Priorità: è la regola n. {indice} di {n_mosse}; "
                        "il gioco prova le regole nell'ordine della lista.", indice=indice + 1, n_mosse=len(mosse)))
    return "\n".join(righe)


def voci_docstring(testo: str) -> list[str]:
    """I punti elenco («* …») di una docstring, ognuno su una riga."""
    voci, corrente = [], None
    for riga in testo.splitlines():
        if riga.startswith("* "):
            voci.append(riga[2:])
            corrente = len(voci) - 1
        elif riga.startswith("  ") and corrente is not None:
            voci[corrente] += " " + riga.strip()
        else:
            corrente = None
    return [v.rstrip(";.") for v in voci]


def _elenco_da_docstring(testo: str) -> str:
    """I punti elenco («* …») di una docstring come lista HTML."""
    return "<ul>" + "".join(
        "<li>" + re.sub(r"``(.+?)``", r"<code>\1</code>", html.escape(tr(v), quote=False))
        + "</li>" for v in voci_docstring(testo)) + "</ul>"


def _tabella(titolo: str, campo: str, con_par: bool = True) -> str:
    voci = _vocabolario()[campo]
    parametri = _VOCI[campo][1] if con_par else {}
    righe = []
    for voce in sorted(voci):
        desc, generato = voci[voce]
        testo = html.escape(tr(desc))
        if voce in parametri:
            testo += f"<br><i>Par:</i> {html.escape(tr(parametri[voce]))}"
        righe.append(f"<tr><td><code>{html.escape(voce)}</code></td><td>{testo}</td>"
                     f"<td>{tr('sì') if generato else tr('a mano')}</td></tr>")
    return (f"<h3>{tr(titolo)}</h3>\n<table>\n<tr><th>{tr('Voce')}</th><th>{tr('Significato')}</th>"
            f"<th>{tr('Codice')}</th></tr>\n" + "\n".join(righe) + "\n</table>\n")


_TESTA_GLOSSARIO = testi_html("""<div class="section">
<a name="g_glossario"></a><h2>Campi delle mosse e glossario</h2>
<h3>Che cosa si inserisce in ogni campo</h3>
<table>
<tr><th>Campo</th><th>Tipo</th><th>Cosa si scrive</th></tr>
@CAMPI@
</table>
<p>Nella colonna <b>Codice</b> del glossario, «a mano» significa che il wizard segna la voce con <code># DA COMPLETARE</code>.</p>
""")
_TESTA_OPERATORI = testi_html("""<h3>Glossario: o / e</h3>
<table>
<tr><th>Voce</th><th>Significato</th></tr>
@OPERATORI@
</table>
""")
_TESTA_VINCOLI = testi_html("""<h3>Vincoli (in «par», dopo una barra)</h3>
<p>Esempio: <code>tutte | vuote:tallone, max:3</code>.</p>
""")


def sezione_guida() -> str:
    """La sezione della Guida: campi della scheda Mosse e glossario delle tendine."""
    campi = "\n".join(f"<tr><td><b>{c}</b></td><td>{t}</td><td>{html.escape(d)}</td></tr>"
                      for c, t, d in traduci(CAMPI))
    operatori = "\n".join(f"<tr><td><code>{o or tr('(vuoto)')}</code></td><td>{tr(d)}</td></tr>"
                          for o, d in OPERATORI.items())
    return tr_html(_TESTA_GLOSSARIO).replace("@CAMPI@", campi) \
        + _tabella(testi("Glossario: Da (sorgenti)"), "da") \
        + _tabella(testi("Glossario: A (destinazioni)"), "a", con_par=False) \
        + _tabella(testi("Glossario: Se (condizioni)"), "condizione") \
        + tr_html(_TESTA_OPERATORI).replace("@OPERATORI@", operatori) \
        + _tabella(testi("Glossario: Effetto"), "effetto") \
        + f"<h3>{tr('Voci del parametro di «costruzione»')}</h3>\n" \
        + _elenco_da_docstring(dsl_costruzione.__doc__) \
        + tr_html(_TESTA_VINCOLI) + _elenco_da_docstring(dsl_vincoli.__doc__) + "</div>\n\n"
