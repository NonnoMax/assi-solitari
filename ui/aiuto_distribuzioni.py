"""
ui/aiuto_distribuzioni.py
=========================

Finestra di aiuto della scheda Frequenze: spiega in parole semplici la curva
sovrapposta all'istogramma, il significato dei parametri delle formule
(Normale, Log-normale, Gamma, Weibull, Uniforme), R² e ΔAIC, e traduce i
parametri adattati del gioco corrente in frasi sulle partite («metà delle
partite perse finisce con meno di … carte»).

Si apre dal pulsante «?» sotto il grafico o con un clic
sul riquadro delle equazioni (``ui/output_panel.py``).
"""

import html

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QTextDocument
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QTextBrowser, QDialogButtonBox

from core.adattamento import _EQUAZIONI_LATEX
from core.lingua import decimali, testi, tr, traduci
from ui.palette import TEXT, MUTED, WARN


def _n(v: float, dec: int = 1) -> str:
    """Numero con i decimali della lingua in uso (es. 14,8)."""
    return decimali(f"{v:.{dec}f}")


def _carte(v: float) -> str:
    """«14,8 carte» / «1 carta» con il numero arrotondato a un decimale."""
    t = _n(v)
    if t.endswith(",0"):
        t = t[:-2]
    return tr("{n} carta", n=t) if t == "1" else tr("{n} carte", n=t)


# ---------------------------------------------------------------------------
# Schede delle distribuzioni: che cosa sono e che cosa vogliono dire i simboli
# ---------------------------------------------------------------------------

_SCHEDE = testi({
    "Weibull": {
        "titolo": "Weibull",
        "origine": (
            "Prende il nome da <b>Waloddi Weibull</b>, ingegnere svedese che la "
            "descrisse nel 1951 per la resistenza dei materiali. Si usa per "
            "rappresentare <i>quanto dura qualcosa prima di cedere</i>: un "
            "componente prima di guastarsi, un filo prima di spezzarsi. Nei "
            "solitari si adatta bene a risultati come «quante carte restano "
            "quando il gioco si blocca», perché è molto flessibile: a seconda di "
            "k la gobba può pendere a destra, essere simmetrica o pendere a "
            "sinistra."),
        "simboli": [
            ("λ (lambda), la <b>scala</b>",
             "dice <i>dove</i> stanno i risultati: circa 63 partite perse su "
             "100 (quasi 2 su 3) finiscono con meno di λ carte."),
            ("k, la <b>forma</b>",
             "dice <i>com'è fatta</i> la gobba: con k minore di 1 le barre "
             "calano subito (i risultati piccoli sono i più frequenti); k = 1 è "
             "una discesa regolare; tra 1 e 3,6 c'è una gobba con la coda lunga "
             "verso destra (poche partite finiscono con molte carte); intorno a "
             "3,6 la gobba è quasi simmetrica; oltre 3,6 la coda lunga va verso "
             "sinistra (poche partite finiscono con poche carte). Più k è "
             "grande, più la gobba è stretta."),
        ],
    },
    "Normale": {
        "titolo": "Normale (di Gauss)",
        "origine": (
            "È la classica <b>curva a campana</b>, simmetrica, studiata da "
            "Carl Friedrich Gauss. Compare quando un risultato è la somma di "
            "tante piccole cause indipendenti, nessuna delle quali prevale: "
            "le altezze delle persone, gli errori di misura."),
        "simboli": [
            ("μ (mu), la <b>media</b>",
             "è il centro della campana: il risultato tipico."),
            ("σ (sigma), la <b>deviazione standard</b>",
             "è la larghezza della campana: circa 2 partite perse su 3 cadono "
             "tra μ − σ e μ + σ, e 95 su 100 tra μ − 2σ e μ + 2σ."),
        ],
    },
    "Log-normale": {
        "titolo": "Log-normale",
        "origine": (
            "È una campana <b>sbilanciata</b>, con la coda lunga verso destra: "
            "molti risultati piccoli o medi e pochi molto grandi. Compare "
            "quando le cause si <i>moltiplicano</i> invece di sommarsi (redditi, "
            "dimensioni di file). Il suo logaritmo ha una distribuzione Normale, "
            "da cui il nome."),
        "simboli": [
            ("μ (mu)",
             "è la media del <i>logaritmo</i> dei risultati: e<sup>μ</sup> è la "
             "mediana, cioè il valore che divide a metà le partite perse."),
            ("σ (sigma)",
             "è la dispersione del logaritmo: più è grande, più la coda verso "
             "destra è lunga e la curva sbilanciata."),
        ],
    },
    "Gamma": {
        "titolo": "Gamma",
        "origine": (
            "Nasce per i <b>tempi di attesa</b>: quanto si aspetta perché accada "
            "un certo numero di eventi (per esempio k telefonate a un "
            "centralino). Ha valori solo positivi e di solito la coda lunga "
            "verso destra; con k grande diventa quasi una campana simmetrica."),
        "simboli": [
            ("k, la <b>forma</b>",
             "con k minore o uguale a 1 le barre calano subito; con k più grande "
             "compare una gobba, sempre più simmetrica al crescere di k."),
            ("θ (theta), la <b>scala</b>",
             "allarga o stringe la curva; la media è k · θ."),
            ("Γ(k) (gamma di k)",
             "è solo un numero che fa sì che l'area sotto la curva valga 1 "
             "(per k intero, Γ(k) = (k − 1)!)."),
        ],
    },
    "Uniforme": {
        "titolo": "Uniforme",
        "origine": (
            "È una <b>retta orizzontale</b>: tutti i risultati tra a e b sono "
            "ugualmente probabili, come il numero uscito da un dado. Vuol dire "
            "che il gioco, quando si perde, non ha un risultato tipico."),
        "simboli": [
            ("a e b",
             "sono il risultato più piccolo e il più grande (mezzo punto in più "
             "per lato, perché ogni barra è larga 1)."),
            ("1 / (b − a)",
             "è la probabilità di ciascun valore: con 11 valori possibili, 1 su "
             "11."),
        ],
    },
})

_ORDINE = testi(("Weibull", "Normale", "Log-normale", "Gamma", "Uniforme"))


# ---------------------------------------------------------------------------
# Lettura in parole delle curve del gioco corrente
# ---------------------------------------------------------------------------

def _forma_in_parole(ad) -> str:
    """Una frase sulla forma della curva adattata, secondo i parametri."""
    p = list(ad.parametri.values())
    if ad.nome == "Uniforme":
        return tr("Le barre sono quasi tutte alla stessa altezza: nessun risultato prevale.")
    if ad.nome == "Normale":
        return tr("La curva è una campana simmetrica.")
    if ad.nome == "Log-normale":
        return (tr("La curva è una gobba con la coda lunga verso destra: poche "
                   "partite finiscono con molte carte."))
    k = p[0]
    if ad.nome == "Gamma":
        if k <= 1:
            return tr("Le barre calano subito: i risultati piccoli sono i più frequenti.")
        return (tr("La curva è una gobba con la coda verso destra, quasi simmetrica.") if k > 10 else
                tr("La curva è una gobba con la coda verso destra."))
    # Weibull
    if k < 1:
        return tr("Le barre calano subito: i risultati piccoli sono i più frequenti.")
    if k < 3.2:
        return (tr("La curva è una gobba con la coda lunga verso destra: poche "
                   "partite finiscono con molte carte."))
    if k <= 4:
        return tr("La curva è una gobba quasi simmetrica, simile a una campana.")
    return (tr("La curva è una gobba con la coda lunga verso sinistra: le partite "
               "perse si ammassano verso i valori alti e poche finiscono con poche carte."))


def _lettura(nome_serie: str, ad) -> str:
    """Paragrafo che traduce i parametri adattati in frasi sulle partite."""
    p = ad.parametri
    righe = [_forma_in_parole(ad)]
    moda = ad.moda()
    if moda is not None and moda > 0:
        righe.append(tr("Il risultato più frequente è intorno a <b>{carte}</b>.", carte=_carte(moda)))
    righe.append(tr("Metà delle partite perse finisce con meno di "
                    "<b>{carte}</b>; la media è "
                    "{carte2}.", carte=_carte(ad.quantile(0.5)), carte2=_carte(ad.media())))
    righe.append(tr("Una partita persa su 10 finisce con meno di "
                    "<b>{carte}</b>, 9 su 10 con meno di "
                    "<b>{carte2}</b>.", carte=_carte(ad.quantile(0.1)), carte2=_carte(ad.quantile(0.9))))
    # i parametri della formula, con il loro valore
    if ad.nome == "Weibull":
        righe.append(tr("Nella formula: λ = {scala} perché circa 63 partite perse su 100 finiscono con meno di "
                        "{carte}; k = {forma} descrive la forma appena detta.",
                        scala=_n(p["λ"]), carte=_carte(p["λ"]), forma=_n(p["k"], 2)))
    elif ad.nome == "Normale":
        righe.append(tr("Nella formula: μ = {centro} è il centro, σ = {larghezza} la larghezza: 2 partite perse su "
                        "3 tra {da} e {a}.", centro=_n(p["μ"]), larghezza=_n(p["σ"]),
                        da=_carte(p["μ"] - p["σ"]), a=_carte(p["μ"] + p["σ"])))
    elif ad.nome == "Log-normale":
        righe.append(tr("Nella formula: e<sup>μ</sup> = {mediana} è la mediana; σ = {sigma} misura quanto è lunga "
                        "la coda verso destra.", mediana=_n(ad.quantile(0.5)), sigma=_n(p["σ"], 2)))
    elif ad.nome == "Gamma":
        righe.append(tr("Nella formula: k = {forma} è la forma, θ = {scala} la scala; la media è k · θ = {media}.",
                        forma=_n(p["k"], 2), scala=_n(p["θ"], 2), media=_n(p["k"] * p["θ"])))
    else:
        righe.append(tr("Nella formula: ogni valore tra {da} e {a} ha probabilità {p}.",
                        da=_n(p["a"]), a=_n(p["b"]), p=_n(ad.passo / (p["b"] - p["a"]), 3)))
    if ad.gruppo is not None:
        righe.append(tr("Questa curva descrive solo le partite perse con un numero dispari di carte.")
                     if ad.gruppo else
                     tr("Questa curva descrive solo le partite perse con un numero pari di carte."))
    elif ad.passo > 1:
        righe.append(tr("I risultati di questo gioco vanno di {passo} in {passo}: l'altezza della curva "
                        "è N · {passo} · f(x).", passo=ad.passo))
    if ad.r2 is not None and ad.nome != "Uniforme":
        giudizio = (tr("molto bene") if ad.r2 >= 0.9 else tr("bene") if ad.r2 >= 0.7
                    else tr("abbastanza") if ad.r2 >= 0.5 else tr("poco"))
        righe.append(tr("La curva segue <b>{giudizio}</b> le barre "
                        "(R² = {n}).", giudizio=giudizio, n=_n(ad.r2, 2)))
    escluse = (" " + tr("(le partite vinte, a 0 carte, sono escluse: sono un picco a sé)")
               if ad.escluso is not None else "")
    titolo = tr("{serie} — {curva}, su {n} partite", serie=html.escape(nome_serie), curva=tr(ad.nome), n=ad.n)
    return f"<h4>{titolo}{escluse}</h4><ul>" + "".join(f"<li>{r}</li>" for r in righe) + "</ul>"


# ---------------------------------------------------------------------------
# Testo completo e finestra
# ---------------------------------------------------------------------------

def testo_html(serie: list, larghezze: dict | None = None, motivi: dict | None = None) -> str:
    """
    Testo della finestra. ``serie``: coppie (nome della serie, Adattamento o
    None) delle serie visibili nel grafico; ``larghezze``: larghezza in pixel
    logici dell'immagine di ogni formula (per gli schermi ad alta densità);
    ``motivi``: nome della serie → perché non ha una curva.
    """
    larghezze = larghezze or {}
    usate = [ad.nome for _, ad in serie if ad is not None]
    ordine = [n for n in _ORDINE if n in usate] + [n for n in _ORDINE if n not in usate]

    parti = [tr("""
<h2>La curva sull'istogramma</h2>
<p>L'istogramma conta quante partite sono finite con 0, 1, 2… carte rimaste.
La <b>curva</b> è una forma matematica «liscia» che riassume quelle barre: invece
di decine di numeri bastano <b>due parametri</b>, che dicono dove stanno i
risultati e com'è fatta la gobba. Il programma prova cinque forme note
(Weibull, Normale, Log-normale, Gamma, Uniforme) e tiene quella che passa più
vicino alle barre.</p>
<p>Le <b>partite vinte</b> (0 carte) restano fuori: sono un picco a parte, non
la coda della gobba. La curva descrive quindi solo le partite perse.</p>
<p>Nelle formule: <b>x</b> è il numero di carte rimaste, <b>f(x)</b> è la
frazione di partite perse che ci si aspetta con x carte, <b>e</b> ≈ 2,718 e
<b>π</b> ≈ 3,14 sono costanti, <b>ln</b> è il logaritmo naturale, <b>exp(…)</b>
è e elevato a (…). L'altezza della curva sul grafico è <b>N · f(x)</b>, dove N è il
numero di partite perse: per esempio f(10) = 0,05 con N = 1000 vuol dire circa 50
partite finite con 10 carte.</p>
""")]

    if serie:
        parti.append("<h2>" + tr("Che cosa dicono le curve di questa analisi") + "</h2>")
        for nome, ad in serie:
            if ad is None:
                parti.append(f"<h4>{html.escape(nome)}</h4><p>"
                             + html.escape((motivi or {}).get(nome, "")) + "</p>")
            else:
                parti.append(_lettura(nome, ad))

    parti.append("<h2>" + tr("Le distribuzioni e i loro simboli") + "</h2>")
    for nome in ordine:
        scheda = traduci(_SCHEDE[nome])
        segno = f" <span style='color:{MUTED}'>{tr('(usata in questa analisi)')}</span>" \
            if nome in usate else ""
        parti.append(f"<h3>{scheda['titolo']}{segno}</h3>"
                     + (f"<p><img src='formula:{nome}' width='{larghezze[nome]}'></p>"
                        if nome in larghezze else "") +
                     f"<p>{scheda['origine']}</p><ul>")
        for simbolo, spiegazione in scheda["simboli"]:
            parti.append(f"<li><b>{simbolo}</b>: {spiegazione}</li>")
        parti.append("</ul>")

    parti.append(tr("""
<h2>Gli altri numeri sotto il grafico</h2>
<ul>
<li><b>R²</b> (da 0 a 1): quanto la curva spiega le differenze di altezza tra
le barre. 0,93 vuol dire che ne spiega il 93%: la curva segue bene i dati.
Sotto 0,5 compare <span style='color:{warn}'>«approssimazione scarsa»</span>:
nessuna delle cinque forme segue bene i dati (per esempio quando le barre hanno
due gobbe, perché il gioco ha due esiti tipici).
Per l'Uniforme R² non si mostra: una retta piatta vale 0 per costruzione.</li>
<li><b>ΔAIC</b> delle altre: di quanto ciascuna delle altre forme si adatta
peggio della scelta. Sotto 2 sono praticamente equivalenti; sopra 10 la scelta
è nettamente migliore.</li>
<li><b>Adattata su N partite</b>: le partite perse usate per calcolare la curva.
Con poche partite la curva è incerta: con qualche centinaio diventa
affidabile.</li>
</ul>
""", warn=WARN))
    return "".join(parti)


def mostra_aiuto(parent, serie: list, motivi: dict | None = None):
    """
    Apre la finestra di aiuto. ``serie``: coppie (nome, Adattamento o None)
    delle serie visibili, anche vuota (solo la parte generale).
    """
    # import qui: _immagine_formula è definita nel pannello che apre l'aiuto
    from ui.output_panel import _immagine_formula

    dlg = QDialog(parent)
    dlg.setWindowTitle(tr("Che cosa vuol dire la curva — Frequenze"))
    dlg.resize(760, 720)
    lay = QVBoxLayout(dlg)
    testo = QTextBrowser()
    doc = testo.document()
    dpr = dlg.devicePixelRatioF()
    larghezze = {}
    for nome in _ORDINE:
        img = _immagine_formula(_EQUAZIONI_LATEX[nome], TEXT, dpr, 14)
        if img is not None:
            doc.addResource(QTextDocument.ResourceType.ImageResource,
                            QUrl(f"formula:{nome}"), img)
            larghezze[nome] = round(img.width() / dpr)
    testo.setHtml(testo_html(serie, larghezze, motivi))
    lay.addWidget(testo)
    bottoni = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    bottoni.button(QDialogButtonBox.StandardButton.Close).setText(tr("Chiudi"))
    bottoni.rejected.connect(dlg.reject)
    lay.addWidget(bottoni)
    dlg.exec()
