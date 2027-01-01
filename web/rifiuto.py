"""
web/rifiuto.py
==============
L'errore che la pagina mostra così com'è.
"""


class Rifiuto(Exception):
    """La richiesta non si può soddisfare: il testo è per chi usa la pagina."""

    def __init__(self, testo: str, codice: int = 400):
        super().__init__(testo)
        self.codice = codice
