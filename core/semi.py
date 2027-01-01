"""
Scelta dei semi per i giochi che ne usano meno di quattro (menu Opzioni).

Un gioco a mazzo ridotto dichiara ``SEMI_USATI`` (es. ``['c']``, Spider a un seme).
La scelta dell'utente è una rinomina dei semi: il modulo del gioco riceve in
``SEMI_USATI`` e ``SEMI`` gli stessi elenchi di partenza con i semi permutati, così
ogni seme resta nel suo posto e le regole non cambiano (stesso seme dei mazzi,
stessi risultati). I file dei giochi non vengono toccati.

Nei giochi le cui regole guardano il colore la rinomina deve conservare «stesso
colore / colore diverso»: una scelta che non lo fa (es. cuori e quadri per due semi
di colore diverso) è ignorata e il gioco usa i suoi semi.
"""

import itertools
import re

from core import impostazioni
from core.lingua import testi, tr, trn
from giochi.costanti import SEMI, NOME_SEME, SEMI_ICON

#: nel codice generato dal wizard, le regole che guardano il colore (la definizione
#: di ``_colore_alterno_e_scende`` c'è in tutti i giochi: conta solo chi la chiama)
_USA_COLORE = re.compile(r"self\._colore_alterno_e_scende\(|in \('c', 'q'\)")

_ROSSI = {"c", "q"}


#: spiegazione della scelta, nel menu Opzioni e nella pagina web
AIUTO = testi("Vale dalla prossima analisi o partita. Le regole non cambiano; nei giochi che guardano "
         "il colore vale solo se conserva i colori.")


def titolo(quanti: int) -> str:
    """La voce di menu della scelta per i giochi a ``quanti`` semi."""
    return trn("Semi dei giochi a {n} seme", "Semi dei giochi a {n} semi", quanti)


def voci(quanti: int) -> list[tuple]:
    """[(codici, testo)]: prima i semi del gioco (codici vuoti), poi tutte le combinazioni."""
    return [("", tr("Quelli del gioco"))] + [(c, descrizione(c)) for c in combinazioni(quanti)]


def chiave(quanti: int) -> str:
    """Chiave nelle impostazioni della scelta per i giochi a ``quanti`` semi."""
    return f"semi_{quanti}"


def combinazioni(quanti: int) -> list[str]:
    """Le scelte possibili di ``quanti`` semi, come stringhe di codici («cp»)."""
    return ["".join(c) for c in itertools.combinations(SEMI, quanti)]


def descrizione(semi) -> str:
    """Es. «♥ Cuori + ♠ Picche»."""
    return " + ".join(f"{SEMI_ICON[s]} {tr(NOME_SEME[s])}" for s in semi)


def semi_originali(modulo) -> list | None:
    """I semi scritti nel gioco, se sono meno di quattro; altrimenti None."""
    if modulo is None:
        return None
    if not hasattr(modulo, "_SEMI_ORIGINALI"):
        usati = getattr(modulo, "SEMI_USATI", None)
        if not usati or len(usati) >= len(SEMI):
            return None
        modulo._SEMI_ORIGINALI = (list(usati), getattr(modulo, "SEMI", None))
    return list(modulo._SEMI_ORIGINALI[0])


def dipende_dal_colore(modulo) -> bool:
    """Le regole del gioco guardano il colore delle carte."""
    if not hasattr(modulo, "_USA_COLORE"):
        try:
            with open(modulo.__file__, encoding="utf-8") as f:
                modulo._USA_COLORE = bool(_USA_COLORE.search(f.read()))
        except (OSError, AttributeError):
            modulo._USA_COLORE = False
    return modulo._USA_COLORE


def permutazione(originali, scelti, colore: bool) -> dict | None:
    """
    Rinomina dei quattro semi che porta ``originali`` in ``scelti``. Preferisce
    quelle che conservano i rapporti di colore; con ``colore`` sono le sole ammesse
    (None se non ce ne sono).
    """
    def conserva_colore(p):
        return all(((a in _ROSSI) == (b in _ROSSI)) == ((p[a] in _ROSSI) == (p[b] in _ROSSI))
                   for a, b in itertools.combinations(SEMI, 2))

    candidate = [p for p in (dict(zip(SEMI, q)) for q in itertools.permutations(SEMI))
                 if {p[s] for s in originali} == set(scelti)]
    buone = [p for p in candidate if conserva_colore(p)]
    if colore or buone:
        candidate = buone
    if not candidate:
        return None
    # a parità, quella che tiene i semi scelti nell'ordine solito (c q f p)
    return min(candidate, key=lambda p: [SEMI.index(p[s]) for s in (*originali, *SEMI)])


def applica(modulo, mazzo=None) -> list | None:
    """
    Porta sul modulo del gioco i semi da usare e li restituisce (None se il gioco ha
    quattro semi). Con ``mazzo`` (partita da rivedere) valgono i semi delle sue carte,
    altrimenti la scelta delle Opzioni.
    """
    originali = semi_originali(modulo)
    if originali is None:
        return None
    if mazzo:
        scelti = {c[1] for c in mazzo} & set(SEMI)      # il jolly non ha un seme
    else:
        scelti = set(impostazioni.valore(chiave(len(originali))) or originali)
    perm = None
    if len(scelti) == len(originali) and scelti <= set(SEMI) and scelti != set(originali):
        perm = permutazione(originali, scelti, dipende_dal_colore(modulo))
    perm = perm or {s: s for s in SEMI}
    modulo.SEMI_USATI = [perm[s] for s in originali]
    tutti = modulo._SEMI_ORIGINALI[1]
    if tutti is not None:
        modulo.SEMI = [perm[s] for s in tutti]
    return list(modulo.SEMI_USATI)


def nota_log(modulo, mazzo=None) -> str:
    """Applica la scelta e la racconta in una riga per il Log («» a quattro semi)."""
    usati = applica(modulo, mazzo)
    if usati is None:
        return ""
    testo = tr("Semi del mazzo: {semi}", semi=descrizione(usati))
    scelti = impostazioni.valore(chiave(len(usati)))
    if not mazzo and scelti and set(scelti) != set(usati):
        testo += " " + tr("(la scelta {semi} non vale per questo gioco: le sue regole guardano il colore)",
                          semi=descrizione(scelti))
    return testo + "\n"
