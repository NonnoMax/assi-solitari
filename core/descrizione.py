"""
core/descrizione.py
===================
Formato standard della descrizione di un gioco (``GIOCO_INFO["descrizione"]``).

Cinque sezioni, ognuna con le sue voci, sempre tutte e nello stesso ordine; una voce
che per quel gioco non ha senso vale «non applicabile»::

    1. Tipo mazzo
    - Carte: 52, un mazzo.
    - Ordine dei valori: dall'Asso (basso) al Re.
    ...

Il testo descrive il gioco installato: quello che fa il programma, non quello che dice
la fonte. Niente Qt. Da riga di comando: ``python -m tools.descrizioni``.
"""
from __future__ import annotations

import re
from core.lingua import riga_descrizione, testi, tr

NON_APPLICABILE = "non applicabile"
#: voce ancora vuota nel wizard
DA_COMPILARE = "da compilare"

#: titolo della sezione → voci, con che cosa ci va scritto
FORMATO = {
    "1. Tipo mazzo": {
        "Carte": testi("quante carte, quanti mazzi, quali semi se non sono tutti"),
        "Ordine dei valori": testi("Asso basso o alto, se dopo il Re si riparte dall'Asso"),
        "Opzioni": testi("i parametri che cambiano le regole, con il valore predefinito fra parentesi"),
    },
    "2. Preparazione del tavolo": {
        "Tavolo": testi("pile, colonne o griglia e quante carte"),
        "Carte coperte": testi("quali carte del tavolo sono coperte all'inizio"),
        "Tallone": testi("quante carte restano da pescare"),
        "Altre zone": testi("basi, celle, riserva, scarti"),
    },
    "3. Mosse ammesse": {
        "Carte giocabili": testi("quali carte si possono prendere"),
        "Eliminazioni": testi("quali carte o combinazioni si tolgono dal gioco"),
        "Basi": testi("da che carta partono e come crescono"),
        "Spostamenti": testi("dove si può posare una carta"),
        "Gruppi di carte": testi("se si muovono più carte insieme, e quali"),
        "Posti vuoti": testi("che cosa va in un posto o in una colonna vuota"),
        "Uso del tallone": testi("quante carte si girano, quando e dove vanno"),
        "Giri del tallone": testi("quante volte si ricomincia"),
        "Regole particolari": testi("tutto ciò che è solo di questo gioco"),
    },
    "4. Condizione di vittoria": {
        "Vittoria": testi("quando si vince"),
        "Sconfitta": testi("quando si perde"),
        "Risultato": testi("che cosa misura il numero della partita (0 = vittoria)"),
    },
    "5. Assunzioni": {
        "Scelte fatte": testi("come il programma risolve i punti che le regole lasciano dubbi"),
        "Regole non applicate": testi("regole del solitario che il programma salta"),
    },
}
SEZIONI = tuple(FORMATO)
VOCI = tuple(v for voci in FORMATO.values() for v in voci)
#: titolo della sezione → nome breve, per i pulsanti del wizard
BREVI = testi({"1. Tipo mazzo": "Mazzo", "2. Preparazione del tavolo": "Preparazione", "3. Mosse ammesse": "Mosse",
               "4. Condizione di vittoria": "Vittoria", "5. Assunzioni": "Assunzioni"})
#: titoli e nomi delle voci stanno in italiano nella descrizione salvata: si traducono quando si mostrano
testi(("1. Tipo mazzo", "2. Preparazione del tavolo", "3. Mosse ammesse", "4. Condizione di vittoria",
       "5. Assunzioni", "Carte", "Ordine dei valori", "Opzioni", "Tavolo", "Carte coperte", "Tallone", "Altre zone",
       "Carte giocabili", "Eliminazioni", "Basi", "Spostamenti", "Gruppi di carte", "Posti vuoti",
       "Uso del tallone", "Giri del tallone", "Regole particolari", "Vittoria", "Sconfitta", "Risultato",
       "Scelte fatte", "Regole non applicate"))

#: un esempio per voce (da giochi diversi), per chi compila la descrizione nel wizard
ESEMPI = {
    "Carte": testi("52, un mazzo"),
    "Ordine dei valori": testi("dall'Asso (basso) al Re"),
    "Opzioni": testi("Carte per pescata, da 1 a 5 (1); Max ribaltamenti (3)"),
    "Tavolo": testi("7 colonne, da 1 a 7 carte (28 in tutto)"),
    "Carte coperte": testi("tutte tranne l'ultima di ogni colonna"),
    "Tallone": testi("24 carte coperte"),
    "Altre zone": testi("pozzo e 4 basi, vuoti"),
    "Carte giocabili": testi("l'ultima di ogni colonna e la cima del pozzo"),
    "Eliminazioni": testi("due carte giocabili che insieme fanno 13"),
    "Basi": testi("una per seme, dall'Asso al Re"),
    "Spostamenti": testi("sulle colonne in discesa a colori alterni"),
    "Gruppi di carte": testi("sequenze ordinate, intere o in parte"),
    "Posti vuoti": testi("in una colonna vuota va solo un Re"),
    "Uso del tallone": testi("si gira una carta alla volta sul pozzo"),
    "Giri del tallone": testi("uno solo"),
    "Regole particolari": testi("sul Re va solo la Donna, sull'Asso solo il 2"),
    "Vittoria": testi("le 52 carte sono tutte sulle basi"),
    "Sconfitta": testi("nessuna mossa porta più a una situazione nuova"),
    "Risultato": testi("carte non arrivate sulle basi (0 = vittoria)"),
    "Scelte fatte": testi("si può distribuire dal tallone anche quando ci sono altre mosse"),
    "Regole non applicate": testi("la partita a più mani, con la somma dei risultati"),
}

#: voci che ogni gioco ha per forza
OBBLIGATORIE = ("Carte", "Vittoria", "Sconfitta", "Risultato")
#: parametri dell'analisi, non delle regole: non vanno fra le opzioni
_PARAMETRI_ANALISI = ("n_partite", "lookahead_max", "mostra_log")
#: rimandi alla fonte e gergo interno, che a chi gioca non dicono niente
_VIETATE = re.compile(
    r"\b(la pagina|la fonte|il testo|il libro|wikipedia|dossena|pysol\w*|wizard|dsl|look-?ahead|"
    r"il formato|condizione «|l'originale)\b|\b[DS]_\w+", re.IGNORECASE)


def componi(voci: dict[str, str], vuote: str = NON_APPLICABILE) -> str:
    """Il testo della descrizione da {voce: testo}; le voci che mancano valgono `vuote`."""
    ignote = [v for v in voci if v not in VOCI]
    if ignote:
        raise ValueError(f"voci sconosciute: {', '.join(ignote)}")
    parti = []
    for titolo, previste in FORMATO.items():
        righe = [titolo]
        for v in previste:
            testo = " ".join(str(voci.get(v) or vuote).split()).rstrip(".")
            righe.append(f"- {v}: {testo}.")
        parti.append("\n".join(righe))
    return "\n\n".join(parti)


def leggi(testo: str) -> dict[str, str] | None:
    """{voce: testo} di una descrizione nel formato standard, None se non lo rispetta."""
    righe = [r.strip() for r in str(testo or "").strip().split("\n") if r.strip()]
    voci: dict[str, str] = {}
    attese = [r for titolo, previste in FORMATO.items() for r in (titolo, *previste)]
    if len(righe) != len(attese):
        return None
    for riga, attesa in zip(righe, attese):
        if attesa in FORMATO:
            if riga != attesa:
                return None
        elif not riga.startswith(f"- {attesa}: "):
            return None
        else:
            voci[attesa] = riga[len(attesa) + 4:].removesuffix(".")
    return voci


def nella_lingua(testo: str) -> str:
    """La descrizione come si mostra, nella lingua in uso. Si traduce riga per riga: quelle scritte
    dall'utente restano come sono, e così i testi non nel formato standard. Il testo salvato non cambia."""
    voci = leggi(testo)
    if voci is None:
        return str(testo or "")
    return "\n\n".join("\n".join([tr(titolo)] + [f"- {tr(v)}: {riga_descrizione(voci[v])}." for v in previste])
                       for titolo, previste in FORMATO.items())


def e_standard(testo: str) -> bool:
    return leggi(testo) is not None


def controlla(testo: str, parametri=(), carte=(), non_simulate=()) -> list[str]:
    """I problemi di una descrizione (lista vuota = a posto).

    `parametri`: gli ``input`` di GIOCO_INFO; `carte`: quante carte ha il mazzo, un numero
    per ogni «Tipo mazzo»; `non_simulate`: le regole che l'analisi dichiara non esprimibili."""
    voci = leggi(testo)
    if voci is None:
        return [tr("non è nel formato standard (sezioni o voci mancanti o fuori posto)")]
    problemi = [tr("«{v}» non può essere {non_applicabile}", v=tr(v), non_applicabile=tr(NON_APPLICABILE)) for v in OBBLIGATORIE
                if voci[v] == NON_APPLICABILE]
    problemi += [tr("«{v}» è da compilare", v=tr(v)) for v, t in voci.items() if t in ("", DA_COMPILARE)]
    for v, t in voci.items():
        m = _VIETATE.search(t)
        if m:
            problemi.append(tr("«{v}» cita la fonte o termini interni: «{group}»", v=tr(v), group=m.group(0)))
    if voci["Opzioni"] == DA_COMPILARE:
        parametri = ()
    regole = [p for p in parametri if p.get("chiave") not in _PARAMETRI_ANALISI]
    for p in regole:
        if p["etichetta"] not in voci["Opzioni"]:
            problemi.append(tr("«Opzioni» non cita il parametro «{etichetta}»", etichetta=p['etichetta']))
    if not regole and voci["Opzioni"] not in (NON_APPLICABILE, DA_COMPILARE):
        problemi.append(tr("«Opzioni» descrive parametri che il gioco non ha"))
    if voci["Carte"] in ("", DA_COMPILARE):
        carte = ()                         # già segnalata
    numeri = {int(n) for n in re.findall(r"\d+", voci["Carte"])}
    for n in carte:
        if n not in numeri:
            problemi.append(tr("«Carte» non dice {n}, le carte del mazzo", n=n))
    if non_simulate and voci["Regole non applicate"] == NON_APPLICABILE:
        problemi.append(tr("«Regole non applicate» tace le regole che l'analisi dichiara non esprimibili"))
    return problemi


def modello() -> str:
    """Il formato con, al posto dei testi, che cosa scrivere in ogni voce."""
    return "\n\n".join("\n".join([t, *(f"- {v}: {che}." for v, che in voci.items())])
                       for t, voci in FORMATO.items())
