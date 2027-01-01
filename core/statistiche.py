"""
core/statistiche.py
===================

Funzioni statistiche usate da ``core.game_engine.GameEngine.run``:

- ``intervallo_wilson``: intervallo di confidenza al 95% di una proporzione
  (percentuale di vittorie), corretto anche con 0 o tutte vittorie;
- ``partite_per_margine``: quante partite servono perché il margine al 95%
  della percentuale di vittorie sia di ±``margine`` punti;
- ``mcnemar``: test di McNemar per il confronto appaiato di due livelli di
  look-ahead giocati sugli stessi mazzi (binomiale esatto con pochi casi
  discordanti, chi quadro con correzione di continuità altrimenti).

Solo libreria standard: nessuna dipendenza da scipy.
"""

import math

# Quantile della normale standard per il 95% bilaterale
Z95 = 1.959963984540054

# Sotto questa soglia di casi discordanti si usa il binomiale esatto
SOGLIA_MCNEMAR_ESATTO = 25

# Livello di significatività usato nei messaggi
ALFA = 0.05


def intervallo_wilson(successi: int, n: int, z: float = Z95):
    """
    Intervallo di Wilson per la proporzione ``successi / n``.

    Restituisce ``(minimo, massimo)`` in punti percentuali (0–100), oppure
    ``(None, None)`` se ``n`` è 0.
    """
    if n <= 0:
        return None, None
    p = successi / n
    z2 = z * z
    den = 1 + z2 / n
    centro = (p + z2 / (2 * n)) / den
    semi = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / den
    return 100 * max(0.0, centro - semi), 100 * min(1.0, centro + semi)


def partite_per_margine(successi: int, n: int, margine_punti: float = 2.0,
                        z: float = Z95):
    """
    Numero di partite necessarie perché l'intervallo al 95% della
    percentuale di vittorie sia largo ±``margine_punti`` punti.

    La proporzione è stimata con la correzione di Agresti–Coull
    ((successi + 2) / (n + 4)), così anche 0 vittorie o tutte vittorie
    danno una stima utile invece di 0. ``None`` se ``n`` è 0.
    """
    if n <= 0:
        return None
    p = (successi + 2) / (n + 4)
    e = margine_punti / 100
    return math.ceil(z * z * p * (1 - p) / (e * e))


def _binomiale_due_code(k: int, n: int) -> float:
    """p bilaterale esatto di ``k`` successi su ``n`` con probabilità 1/2."""
    if n == 0:
        return 1.0
    k = min(k, n - k)
    coda = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * coda)


def mcnemar(solo_a: int, solo_b: int):
    """
    Test di McNemar sui casi discordanti di un confronto appaiato.

    ``solo_a``: mazzi vinti solo dal primo livello; ``solo_b``: solo dal
    secondo. Restituisce ``(p, metodo)`` con ``metodo`` = ``"esatto"``
    (binomiale) o ``"chi2"``; ``p`` è 1.0 se non ci sono casi discordanti.
    """
    n = solo_a + solo_b
    if n == 0:
        return 1.0, "esatto"
    if n < SOGLIA_MCNEMAR_ESATTO:
        return _binomiale_due_code(min(solo_a, solo_b), n), "esatto"
    chi2 = (abs(solo_a - solo_b) - 1) ** 2 / n
    # Coda destra della chi quadro con 1 grado di libertà
    return math.erfc(math.sqrt(chi2 / 2)), "chi2"


def mediana(valori):
    """Mediana di una lista di numeri (``None`` se vuota)."""
    s = sorted(valori)
    n = len(s)
    if n == 0:
        return None
    m = n // 2
    return s[m] if n % 2 else (s[m - 1] + s[m]) / 2


#: vittorie e sconfitte che servono perché la % di una soglia sia significativa
MINIMO_SIGNIFICATIVO = 30


def valuta_soglie(punti: list, soglie) -> list:
    """Per ogni soglia: partite vinte (punti >= soglia), % con intervallo di Wilson,
    se la statistica è significativa (almeno ``MINIMO_SIGNIFICATIVO`` vittorie e
    altrettante sconfitte) e, se non lo è, quante partite servirebbero circa
    (None se non si può stimare: sempre vinta o sempre persa)."""
    n, righe = len(punti), []
    for soglia in soglie:
        vinte = sum(p >= soglia for p in punti)
        rari = min(vinte, n - vinte)
        pct_min, pct_max = intervallo_wilson(vinte, n)
        righe.append({
            "soglia": soglia, "vinte": vinte, "pct": 100 * vinte / n if n else 0,
            "pct_min": pct_min, "pct_max": pct_max,
            "significativa": rari >= MINIMO_SIGNIFICATIVO,
            "partite_servono": -(-MINIMO_SIGNIFICATIVO * n // rari) if rari else None,
        })
    return righe
