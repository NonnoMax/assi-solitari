"""
giochi/costanti.py
==================
Costanti condivise da tutti i moduli nella cartella giochi/.
Importare con:  from giochi.costanti import SEMI, VALORI52, VALORI40, semi_icon
"""

# Codici interni dei semi (usati internamente dal motore di gioco)
SEMI = ['c', 'q', 'f', 'p']

# Mazzi
VALORI52 = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K']
VALORI40 = ['1', '2', '3', '4', '5', '6', '7', 'J', 'Q', 'K']

DEFAULT_N_PARTITE = 100
DEFAULT_NMAX_PARTITE = 1000000

# Mappa codice → icona Unicode per il log
SEMI_ICON = {
    'c': '♥',   # coppe  → clubs
    'q': '♦',   # quadri → diamonds
    'f': '♣',   # fiori  → hearts
    'p': '♠',   # picche → spades
    'j': '★',   # la carta jolly, ('JO', 'j')
}
NOME_SEME = {'c': 'Cuori', 'q': 'Quadri', 'f': 'Fiori', 'p': 'Picche', 'j': 'Jolly'}

SEMI_COLOR = {
    'c': '#ff262e',  # Cuori: Rosso vivace
    'q': '#ff262e',  # Quadri: Rosso vivace
    'f': '#4db8ff',  # Fiori: Celeste/Azzurro (sostituisce il grigio scuro)
    'p': '#4db8ff',  # Picche: Celeste/Azzurro (sostituisce il grigio scuro)
    'j': '#4db8ff',
}


LK_MAX = 10 # valore max del lookahead per i giochi deterministici

def semi_icon(seme: str) -> str:
    """Restituisce l'icona Unicode del seme. Es: 'c' → '♣'"""
    return SEMI_ICON.get(seme, seme)


def semi_color(seme: str) -> str:
    """Restituisce il colore HTML del seme per il log."""
    return SEMI_COLOR.get(seme, '#dde1ed')


def carta_str(carta: tuple) -> str:
    """
    Formatta una carta (valore, seme) come stringa leggibile con icona.
    Es: ('K', 'p') → 'K♠'
    """
    v, s = carta
    return f"{v}{SEMI_ICON.get(s, s)}"


def mazzo_str(mazzo: list) -> str:
    """Formatta una lista di carte come stringa. Es: 'K♠ A♥ 3♦ ...'"""
    return ' '.join(carta_str(c) for c in mazzo)


def tableau_str(tableau: list) -> str:
    """
    Formatta il tableau di AcesUp (lista di 4 colonne) come stringa
    su più righe, una per colonna.
    """
    righe = []
    for k, col in enumerate(tableau):
        carte = ' '.join(carta_str(c) for c in col)
        righe.append(f"  col{k}: {carte}")
    return '\n'.join(righe)


def nome_carta(carta) -> str:
    """La carta come si legge nei testi: «Q♠», «A♥»."""
    return f"{'A' if str(carta[0]) == '1' else carta[0]}{SEMI_ICON.get(carta[1], carta[1])}"
