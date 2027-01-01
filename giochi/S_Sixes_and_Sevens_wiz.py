from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Sixes_and_Sevens_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dal 7 in salita fino al Re e dal 6 in discesa fino all'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 9 posti di riserva in quadrato 3×3, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 79 carte coperte.\n"
        "- Altre zone: 16 basi, con gli otto 6 e gli otto 7; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della riserva e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme dal 6 all'Asso e due per seme dal 7 al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulla riserva non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un posto vuoto va una carta del pozzo o del tallone.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: riempire un posto vuoto non è obbligatorio.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "basi_sei_a",
                "tipo": "basi_seme",
                "etichetta": "Basi dei 6 (prima serie)"
            },
            {
                "nome": "basi_sei_b",
                "tipo": "basi_seme",
                "etichetta": "Basi dei 6 (seconda serie)"
            },
            {
                "nome": "riserva",
                "tipo": "griglia",
                "etichetta": "Riserva",
                "n": 9
            },
            {
                "nome": "basi_sette_a",
                "tipo": "basi_seme",
                "etichetta": "Basi dei 7 (prima serie)"
            },
            {
                "nome": "basi_sette_b",
                "tipo": "basi_seme",
                "etichetta": "Basi dei 7 (seconda serie)"
            },
            {
                "nome": "rimaste",
                "tipo": "contatore",
                "etichetta": "Carte rimaste",
                "conta": "carte_rimaste"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Sixes_and_Sevens_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SixesAndSevensWiz:
    """Logica di una singola partita a S_Sixes_and_Sevens_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.LOOKAHEAD = max(1, int(lookahead))
        self.STALLO = 300  # mosse senza migliorare il punteggio prima di arrendersi
        self.PESCA_DOPO = 3  # mosse senza migliorare prima di preferire il tallone
        self.GIRO_A_VUOTO = 30  # mosse senza record: si pesca anche se una mossa migliora la posizione
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.basi_sei_a: dict = {s: [] for s in semi}  # basi per seme
        self.basi_sei_b: dict = {s: [] for s in semi}  # basi per seme
        self.riserva: list = [[] for _ in range(9)]  # 9 pile
        self.basi_sette_a: dict = {s: [] for s in semi}  # basi per seme
        self.basi_sette_b: dict = {s: [] for s in semi}  # basi per seme
        self.rimaste: int = 0  # contatore
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_sei_a: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('6', 'c', False), ('6', 'q', False), ('6', 'f', False), ('6', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _c in _scelte:
            self.basi_sei_a[_c[1]].append(_c)
        # basi_sei_b: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('6', 'c', False), ('6', 'q', False), ('6', 'f', False), ('6', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _c in _scelte:
            self.basi_sei_b[_c[1]].append(_c)
        # basi_sette_a: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('7', 'c', False), ('7', 'q', False), ('7', 'f', False), ('7', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _c in _scelte:
            self.basi_sette_a[_c[1]].append(_c)
        # basi_sette_b: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('7', 'c', False), ('7', 'q', False), ('7', 'f', False), ('7', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _c in _scelte:
            self.basi_sette_b[_c[1]].append(_c)
        # riserva: per_pila (1)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # tallone: resto, coperte: tutte
        self.tallone.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_sixes_and_sevens_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi_sei_a": {s: list(v) for s, v in getattr(self, "basi_sei_a", {}).items()},
                        "basi_sei_b": {s: list(v) for s, v in getattr(self, "basi_sei_b", {}).items()},
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "basi_sette_a": {s: list(v) for s, v in getattr(self, "basi_sette_a", {}).items()},
                        "basi_sette_b": {s: list(v) for s, v in getattr(self, "basi_sette_b", {}).items()},
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riserva_base_sei_a   ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_sei_a)  SE scende_stesso_seme  EFF nessuno
    # MOSSA riserva_base_sei_b   ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_sei_b)  SE scende_stesso_seme  EFF nessuno
    # MOSSA riserva_base_sette_a ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_sette_a)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riserva_base_sette_b ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_sette_b)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pozzo_base_sei_a     pozzo(pozzo) -> base_del_seme(zona)(basi_sei_a)  SE scende_stesso_seme  EFF nessuno
    # MOSSA pozzo_base_sei_b     pozzo(pozzo) -> base_del_seme(zona)(basi_sei_b)  SE scende_stesso_seme  EFF nessuno
    # MOSSA pozzo_base_sette_a   pozzo(pozzo) -> base_del_seme(zona)(basi_sette_a)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pozzo_base_sette_b   pozzo(pozzo) -> base_del_seme(zona)(basi_sette_b)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pozzo_riserva        pozzo(pozzo) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF nessuno
    # MOSSA tallone_riserva      cima(zona)(tallone) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se n_carte_rimaste(0)
    # SCONFITTA    se nessuna_mossa()

    def _rango(self, carta) -> int:
        # Rango numerico: posizione del valore nel mazzo (Asso = 1, Re = len(VALORI)).
        if carta is None: return 0
        ranghi = self.__dict__.get('_ranghi')
        if ranghi is None:  # tabella calcolata una volta sola: è chiamata molto spesso
            ranghi = self._ranghi = {v: i + 1 for i, v in enumerate(self.VALORI)}
        return ranghi.get(carta[0], 0)

    def _colore_alterno_e_scende(self, da, a) -> bool:
        # Colori alterni (cuori e quadri rossi) e rango che scende di 1.
        if da is None or a is None: return False
        rossi = {'c', 'q'}
        return (da[1] in rossi) != (a[1] in rossi) and self._rango(da) == self._rango(a) - 1

    def _mosse_riserva_base_sei_a(self, stato) -> list:
        """Mosse legali: riserva_base_sei_a - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_sei_a) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_sei_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('riserva_base_sei_a', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_sei_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sei_a[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_sei_b(self, stato) -> list:
        """Mosse legali: riserva_base_sei_b - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_sei_b) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_sei_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('riserva_base_sei_b', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_sei_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sei_b[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_sette_a(self, stato) -> list:
        """Mosse legali: riserva_base_sette_a - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_sette_a) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_sette_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_base_sette_a', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_sette_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sette_a[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_sette_b(self, stato) -> list:
        """Mosse legali: riserva_base_sette_b - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_sette_b) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_sette_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_base_sette_b', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_sette_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sette_b[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_sei_a(self, stato) -> list:
        """Mosse legali: pozzo_base_sei_a - pozzo(pozzo) -> base_del_seme(zona)(basi_sei_a) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_sei_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('pozzo_base_sei_a', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_sei_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sei_a[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_sei_b(self, stato) -> list:
        """Mosse legali: pozzo_base_sei_b - pozzo(pozzo) -> base_del_seme(zona)(basi_sei_b) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_sei_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('pozzo_base_sei_b', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_sei_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sei_b[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_sette_a(self, stato) -> list:
        """Mosse legali: pozzo_base_sette_a - pozzo(pozzo) -> base_del_seme(zona)(basi_sette_a) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_sette_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('pozzo_base_sette_a', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_sette_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sette_a[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_sette_b(self, stato) -> list:
        """Mosse legali: pozzo_base_sette_b - pozzo(pozzo) -> base_del_seme(zona)(basi_sette_b) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_sette_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('pozzo_base_sette_b', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_sette_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sette_b[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_riserva(self, stato) -> list:
        """Mosse legali: pozzo_riserva - pozzo(pozzo) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_riserva(self, stato) -> list:
        """Mosse legali: tallone_riserva - cima(zona)(tallone) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('tallone_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        if self.pozzo and self._giri_pesca < 1:
            return [('pesca', 'ricicla', 0, None)]
        return []

    def _applica_pesca(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pozzo.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pozzo[::-1]
            self.pozzo.clear()
            if self.RIMESCOLA:  # «Con rimescolamento»
                self._rng.shuffle(self.tallone)  # il nuovo tallone si rimescola
            self._giri_pesca += 1
        return stato

    def _casuale(self, mossa) -> bool:
        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):
        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        return (self.RIMESCOLA and mossa[0] in ('pesca',) and mossa[1] == 'ricicla')

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_riserva_base_sei_a(stato)
        mosse += self._mosse_riserva_base_sei_b(stato)
        mosse += self._mosse_riserva_base_sette_a(stato)
        mosse += self._mosse_riserva_base_sette_b(stato)
        mosse += self._mosse_pozzo_base_sei_a(stato)
        mosse += self._mosse_pozzo_base_sei_b(stato)
        mosse += self._mosse_pozzo_base_sette_a(stato)
        mosse += self._mosse_pozzo_base_sette_b(stato)
        mosse += self._mosse_pozzo_riserva(stato)
        mosse += self._mosse_tallone_riserva(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riserva_base_sei_a':
            stato = self._applica_riserva_base_sei_a(stato, mossa)
        elif tipo == 'riserva_base_sei_b':
            stato = self._applica_riserva_base_sei_b(stato, mossa)
        elif tipo == 'riserva_base_sette_a':
            stato = self._applica_riserva_base_sette_a(stato, mossa)
        elif tipo == 'riserva_base_sette_b':
            stato = self._applica_riserva_base_sette_b(stato, mossa)
        elif tipo == 'pozzo_base_sei_a':
            stato = self._applica_pozzo_base_sei_a(stato, mossa)
        elif tipo == 'pozzo_base_sei_b':
            stato = self._applica_pozzo_base_sei_b(stato, mossa)
        elif tipo == 'pozzo_base_sette_a':
            stato = self._applica_pozzo_base_sette_a(stato, mossa)
        elif tipo == 'pozzo_base_sette_b':
            stato = self._applica_pozzo_base_sette_b(stato, mossa)
        elif tipo == 'pozzo_riserva':
            stato = self._applica_pozzo_riserva(stato, mossa)
        elif tipo == 'tallone_riserva':
            stato = self._applica_tallone_riserva(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi_sei_a': {_s: list(_p) for _s, _p in self.basi_sei_a.items()},
            'basi_sei_b': {_s: list(_p) for _s, _p in self.basi_sei_b.items()},
            'riserva': [list(_p) for _p in self.riserva],
            'basi_sette_a': {_s: list(_p) for _s, _p in self.basi_sette_a.items()},
            'basi_sette_b': {_s: list(_p) for _s, _p in self.basi_sette_b.items()},
            'rimaste': self.rimaste,
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi_sei_a = {_s: list(_p) for _s, _p in salvato['basi_sei_a'].items()}
        self.basi_sei_b = {_s: list(_p) for _s, _p in salvato['basi_sei_b'].items()}
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.basi_sette_a = {_s: list(_p) for _s, _p in salvato['basi_sette_a'].items()}
        self.basi_sette_b = {_s: list(_p) for _s, _p in salvato['basi_sette_b'].items()}
        self.rimaste = salvato['rimaste']
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(tuple(_p) for _p in self.basi_sei_a.values()), tuple(tuple(_p) for _p in self.basi_sei_b.values()), tuple(map(tuple, self.riserva)), tuple(tuple(_p) for _p in self.basi_sette_a.values()), tuple(tuple(_p) for _p in self.basi_sette_b.values()), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_sei_a.values()) + sum(len(p) for p in self.basi_sei_b.values()) + sum(len(p) for p in self.basi_sette_a.values()) + sum(len(p) for p in self.basi_sette_b.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() <= 0) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato()

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return len(self.tallone)

    def _valuta(self, profondita: int, viste: set, memo: dict) -> int:
        """Miglior punteggio raggiungibile da qui in al più `profondita` mosse."""
        chiave = (self._chiave_posizione(), profondita)
        if chiave in memo:
            return memo[chiave]
        migliore = self._punteggio()
        if profondita > 0 and self._risultato() > 0:
            salvato = self._salva()
            for mossa in self._mosse_da_stato(None):
                if self._casuale(mossa):
                    continue  # mossa a caso: il look-ahead non la esplora
                self._applica_mossa(None, mossa)
                k = self._chiave_posizione()
                if k not in viste:
                    viste.add(k)
                    migliore = max(migliore, self._valuta(profondita - 1, viste, memo))
                    viste.discard(k)
                self._ripristina(salvato)
        memo[chiave] = migliore
        return migliore

    def _piu_vicina(self, mosse: list, valore: int, viste: set, memo: dict):
        """Tra mosse che valgono `valore`, quella che lo raggiunge in meno mosse
        (a parità la prima). Senza, un miglioramento che resta a portata qualunque
        cosa si faccia viene rimandato per sempre: vince sempre la prima mossa."""
        salvato = self._salva()
        scelta, distanza = mosse[0], None
        for mossa in mosse:
            if self._casuale(mossa):
                continue  # mossa a caso: il suo esito non si conosce prima
            self._applica_mossa(None, mossa)
            chiave = self._chiave_posizione()
            viste.add(chiave)
            d = next((d for d in range(self.LOOKAHEAD)
                      if self._valuta(d, viste, memo) >= valore), self.LOOKAHEAD)
            viste.discard(chiave)
            self._ripristina(salvato)
            if distanza is None or d < distanza:
                scelta, distanza = mossa, d
        return scelta

    def gioca(self, stop_check=None, callback_snapshot=None):
        """Esegue una partita ed emette uno snapshot per ogni mossa."""
        def emit(label=''):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        stato = None  # i metodi generati dal DSL lavorano direttamente su self.*
        emit('Inizio')
        viste = {self._chiave_posizione()}
        interrotta = False  # fermata con STOP
        memo = {}  # valutazioni del look-ahead, valide per tutta la partita
        record, stallo = self._punteggio(), 0  # miglior punteggio e mosse senza migliorarlo

        for _ in range(10_000):  # limite di sicurezza
            if stop_check and stop_check():
                interrotta = True
                break

            mosse_totali = self._mosse_da_stato(stato)
            if self._carte_rimaste() <= 0:  # vittoria
                break
            if not mosse_totali:  # sconfitta
                break

            # Scelta con look-ahead: per ogni mossa che porta a una posizione
            # mai vista, il miglior punteggio raggiungibile in LOOKAHEAD mosse.
            # A parità vince la prima nell'ordine delle regole. Se nessuna
            # mossa porta a una posizione nuova la partita è bloccata.
            # Da PESCA_DOPO mosse senza un nuovo record: se una mossa supera il
            # record ci si va per la strada più corta; se si è fermi si pesca dal
            # tallone (se si può) invece di spostare carte a vuoto.
            # Dopo STALLO mosse senza record la partita è bloccata.
            scelta, valore, pesca = None, None, None
            pari = []  # le mosse che valgono quanto la migliore
            attuale, tallone = self._punteggio(), self._carte_tallone()
            salvato = self._salva()
            for mossa in mosse_totali:
                stato = self._applica_mossa(stato, mossa)
                chiave = self._chiave_posizione()
                if chiave not in viste:
                    if pesca is None and self._carte_tallone() != tallone:
                        pesca = mossa
                    viste.add(chiave)
                    # l'esito di una mossa a caso non si conosce prima: vale
                    # la posizione di partenza (il look-ahead non la esplora)
                    if self._casuale(mossa):
                        v = attuale
                    else:
                        v = self._valuta(self.LOOKAHEAD - 1, viste, memo)
                    viste.discard(chiave)
                    if valore is None or v > valore:
                        scelta, valore, pari = mossa, v, []
                    if v == valore:
                        pari.append(mossa)
                self._ripristina(salvato)
            if scelta is None:
                break  # nessuna mossa utile: partita bloccata
            # fermo: nessuna mossa migliora la posizione o, dopo GIRO_A_VUOTO mosse,
            # nessuna supera il record (si gira tra posizioni che non portano avanti)
            fermo = stallo >= self.PESCA_DOPO and (valore <= attuale or
                                                   (stallo >= self.GIRO_A_VUOTO and valore <= record))
            if stallo >= self.PESCA_DOPO and valore > record and len(pari) > 1:
                scelta = self._piu_vicina(pari, valore, viste, memo)
            if fermo and pesca is not None:
                scelta = pesca
            stato = self._applica_mossa(stato, scelta)
            viste.add(self._chiave_posizione())
            if self._punteggio() > record:
                record, stallo = self._punteggio(), 0
            else:
                stallo += 1
                if stallo >= self.STALLO:
                    break  # si gira a vuoto: partita bloccata
            emit(str(scelta))

        # Esito: anche con STOP la partita vale per il suo risultato,
        # ma non risulta mai vinta se non è finita.
        rimaste = self._risultato()
        if interrotta and rimaste == 0:
            rimaste = 1  # fermata prima della fine: non è una vittoria
        emit('VITTORIA!' if rimaste == 0 else f'Perso: {rimaste} carte rimaste')
        return GameResult(rimaste == 0, rimaste)


# ---------------------------------------------------------------------------
# Interfaccia GUI - firma STANDARD
# ---------------------------------------------------------------------------

def gioca_n_partite_gui(
    params,
    callback_partita=None, callback_stat=None,
    callback_progresso=None, callback_distribuzione=None,
    callback_mazzo_vinto=None, callback_fine=None,
    stop_flag=None,
):
    valori = VALORI52
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=SixesAndSevensWiz, semi=SEMI, valori=valori)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
        generator_fn=_genera_mazzo,
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """Builder layout per S_Sixes_and_Sevens_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 348
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.21), max(_sc, 0.73)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(71 * _sc)
    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0
    _tallone_nc, _tallone_dr = 5, 0   # una sola fila
    tallone_raw = data.get("tallone", [])
    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []
    _tallone_top = _tallone_lst[-1] if _tallone_lst else None
    nodi.append({
        "carta":      "##" if _tallone_lst else None,
        "x":          _tallone_x0,
        "y":          _tallone_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _tallone_top is None,
        "depth":      len(_tallone_lst),
        "carte":      len(_tallone_lst),   # numero di carte (opzione del tavolo)
    })

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)
    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0
    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila
    pozzo_raw = data.get("pozzo", [])
    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []
    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None
    nodi.append({
        "carta":      _pozzo_top,
        "x":          _pozzo_x0,
        "y":          _pozzo_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pozzo_top is None,
        "depth":      len(_pozzo_lst),
        "carte":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi_sei_a (basi_seme) ──
    _basi_sei_a_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_sei_a_y0 = margin_y + int((111 - BB_Y) * _sy)
    _basi_sei_a_w, _basi_sei_a_h = int(88 * _sc), int(113 * _sc)
    _basi_sei_a_dx, _basi_sei_a_dy = max(_basi_sei_a_w // 4, CARD_W + 4), 0
    _basi_sei_a_nc, _basi_sei_a_dr = 4, 0   # una sola fila
    basi_sei_a_raw = data.get("basi_sei_a", {})
    _semi_ord_basi_sei_a = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_sei_a):
        _p = basi_sei_a_raw.get(_s, []) if isinstance(basi_sei_a_raw, dict) \
            else (basi_sei_a_raw[_i] if _i < len(basi_sei_a_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_sei_a_x0 + (_i % _basi_sei_a_nc) * _basi_sei_a_dx,
            "y":          _basi_sei_a_y0 + (_i // _basi_sei_a_nc) * _basi_sei_a_dr + _i * _basi_sei_a_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_sei_b (basi_seme) ──
    _basi_sei_b_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_sei_b_y0 = margin_y + int((246 - BB_Y) * _sy)
    _basi_sei_b_w, _basi_sei_b_h = int(88 * _sc), int(113 * _sc)
    _basi_sei_b_dx, _basi_sei_b_dy = max(_basi_sei_b_w // 4, CARD_W + 4), 0
    _basi_sei_b_nc, _basi_sei_b_dr = 4, 0   # una sola fila
    basi_sei_b_raw = data.get("basi_sei_b", {})
    _semi_ord_basi_sei_b = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_sei_b):
        _p = basi_sei_b_raw.get(_s, []) if isinstance(basi_sei_b_raw, dict) \
            else (basi_sei_b_raw[_i] if _i < len(basi_sei_b_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_sei_b_x0 + (_i % _basi_sei_b_nc) * _basi_sei_b_dx,
            "y":          _basi_sei_b_y0 + (_i // _basi_sei_b_nc) * _basi_sei_b_dr + _i * _basi_sei_b_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── riserva (griglia) ──
    _riserva_x0 = margin_x + int((115 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((111 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(88 * _sc), int(249 * _sc)
    _riserva_nc = 3   # pile per riga
    _riserva_dx, _riserva_dy = max(_riserva_w // _riserva_nc, CARD_W + 4), 0
    _riserva_dr = max(_riserva_h // 3, CARD_H + 4)   # passo tra le righe
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    for _ci in range(9):
        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx,
            "y":          _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr + _ci * _riserva_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi_sette_a (basi_seme) ──
    _basi_sette_a_x0 = margin_x + int((219 - BB_X) * _sx)
    _basi_sette_a_y0 = margin_y + int((111 - BB_Y) * _sy)
    _basi_sette_a_w, _basi_sette_a_h = int(88 * _sc), int(113 * _sc)
    _basi_sette_a_dx, _basi_sette_a_dy = max(_basi_sette_a_w // 4, CARD_W + 4), 0
    _basi_sette_a_nc, _basi_sette_a_dr = 4, 0   # una sola fila
    basi_sette_a_raw = data.get("basi_sette_a", {})
    _semi_ord_basi_sette_a = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_sette_a):
        _p = basi_sette_a_raw.get(_s, []) if isinstance(basi_sette_a_raw, dict) \
            else (basi_sette_a_raw[_i] if _i < len(basi_sette_a_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_sette_a_x0 + (_i % _basi_sette_a_nc) * _basi_sette_a_dx,
            "y":          _basi_sette_a_y0 + (_i // _basi_sette_a_nc) * _basi_sette_a_dr + _i * _basi_sette_a_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_sette_b (basi_seme) ──
    _basi_sette_b_x0 = margin_x + int((219 - BB_X) * _sx)
    _basi_sette_b_y0 = margin_y + int((246 - BB_Y) * _sy)
    _basi_sette_b_w, _basi_sette_b_h = int(88 * _sc), int(113 * _sc)
    _basi_sette_b_dx, _basi_sette_b_dy = max(_basi_sette_b_w // 4, CARD_W + 4), 0
    _basi_sette_b_nc, _basi_sette_b_dr = 4, 0   # una sola fila
    basi_sette_b_raw = data.get("basi_sette_b", {})
    _semi_ord_basi_sette_b = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_sette_b):
        _p = basi_sette_b_raw.get(_s, []) if isinstance(basi_sette_b_raw, dict) \
            else (basi_sette_b_raw[_i] if _i < len(basi_sette_b_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_sette_b_x0 + (_i % _basi_sette_b_nc) * _basi_sette_b_dx,
            "y":          _basi_sette_b_y0 + (_i // _basi_sette_b_nc) * _basi_sette_b_dr + _i * _basi_sette_b_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((145 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = data.get("rimaste_detto") or (rimaste_raw if isinstance(rimaste_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Carte rimaste",
        "valore":     _rimaste_v,
        "x":          _rimaste_x0,
        "y":          _rimaste_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina descrive la variante in una sola frase: riserva di 9 carte in griglia 3×3 e basi che partono dai 6 (a scendere) e dai 7 (a salire). Il resto è ripreso da Contradance.", "Due mazzi e 16 basi (due per seme per i 6, due per seme per i 7), come in Contradance, con tutti i 6 e i 7 tolti dal mazzo prima di giocare.", "Le basi dei 6 scendono fino all'Asso e quelle dei 7 salgono fino al Re, per seme: la pagina non indica dove finiscono. In Contradance le basi dei 5 proseguono dall'Asso al Re, ma qui così ogni coppia di basi copre le 13 carte del seme.", "Le 9 carte della riserva si distribuiscono scoperte, una per posto, all'inizio. Ogni posto vuoto si riempie con la cima del pozzo o, se il pozzo è vuoto, del tallone. La pagina non dice come si riempie la riserva.", "Si gira una carta alla volta e si può ridistribuire una sola volta, come nelle regole prevalenti di Contradance.", "Sulla riserva non si costruisce e le carte non tornano dalle basi: la pagina non prevede queste mosse.", "Approssimazione per il limite del formato: le 16 basi partono vuote, accettano un 6 o un 7 dalla riserva o dal pozzo, e nella distribuzione restano 95 carte nel tallone invece di 79."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dal 7 in salita fino al Re e dal 6 in discesa fino all'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti di riserva in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 79 carte coperte.\n- Altre zone: 16 basi, con gli otto 6 e gli otto 7; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme dal 6 all'Asso e due per seme dal 7 al Re; le carte non tornano indietro.\n- Spostamenti: sulla riserva non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va una carta del pozzo o del tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire un posto vuoto non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dal 7 in salita fino al Re e dal 6 in discesa fino all'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti di riserva in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 79 carte coperte.\n- Altre zone: 16 basi, con gli otto 6 e gli otto 7; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme dal 6 all'Asso e due per seme dal 7 al Re; le carte non tornano indietro.\n- Spostamenti: sulla riserva non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va una carta del pozzo o del tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire un posto vuoto non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Contradance_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Sixes and Sevens", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si gira una carta alla volta e si può ridistribuire una sola volta, come nelle regole prevalenti di Contradance.", "modifiche": [["m", "pesca", {"effetto": "nessuno"}]], "frasi": [["Si gira una carta alla volta e si può ridistribuire una sola volta, come nelle regole prevalenti di Contradance.", "Risposta «No»: il pozzo non si ribalta."]]}, {"assunzione": "Sulla riserva non si costruisce e le carte non tornano dalle basi: la pagina non prevede queste mosse.", "modifiche": [["cp", "pozzo_riserva", "pozzo_riserva_riporta_basi_sei_a", {"da": "base_del_seme(zona)", "da_zona": "basi_sei_a", "effetto": "nessuno", "param": ""}], ["cp", "pozzo_riserva", "pozzo_riserva_riporta_basi_sei_b", {"da": "base_del_seme(zona)", "da_zona": "basi_sei_b", "effetto": "nessuno", "param": ""}], ["cp", "pozzo_riserva", "pozzo_riserva_riporta_basi_sette_a", {"da": "base_del_seme(zona)", "da_zona": "basi_sette_a", "effetto": "nessuno", "param": ""}], ["cp", "pozzo_riserva", "pozzo_riserva_riporta_basi_sette_b", {"da": "base_del_seme(zona)", "da_zona": "basi_sette_b", "effetto": "nessuno", "param": ""}]], "frasi": [["Sulla riserva non si costruisce e le carte non tornano dalle basi: la pagina non prevede queste mosse.", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}], "note": ["Due mazzi e 16 basi (due per seme per i 6, due per seme per i 7), come in Contradance, con tutti i 6 e i 7 tolti dal mazzo prima di giocare."]}, "builder_originale": {"codice": "def build_s_sixes_and_sevens_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Sixes_and_Sevens_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 348\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 2.21), max(_sc, 0.73)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(71 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── basi_sei_a (basi_seme) ──\n    _basi_sei_a_x0 = margin_x + int((12 - BB_X) * _sx)\n    _basi_sei_a_y0 = margin_y + int((111 - BB_Y) * _sy)\n    _basi_sei_a_w, _basi_sei_a_h = int(88 * _sc), int(113 * _sc)\n    _basi_sei_a_dx, _basi_sei_a_dy = max(_basi_sei_a_w // 4, CARD_W + 4), 0\n    _basi_sei_a_nc, _basi_sei_a_dr = 4, 0   # una sola fila\n    basi_sei_a_raw = data.get(\"basi_sei_a\", {})\n    _semi_ord_basi_sei_a = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_sei_a):\n        _p = basi_sei_a_raw.get(_s, []) if isinstance(basi_sei_a_raw, dict) \\\n            else (basi_sei_a_raw[_i] if _i < len(basi_sei_a_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_sei_a_x0 + (_i % _basi_sei_a_nc) * _basi_sei_a_dx,\n            \"y\":          _basi_sei_a_y0 + (_i // _basi_sei_a_nc) * _basi_sei_a_dr + _i * _basi_sei_a_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── basi_sei_b (basi_seme) ──\n    _basi_sei_b_x0 = margin_x + int((12 - BB_X) * _sx)\n    _basi_sei_b_y0 = margin_y + int((246 - BB_Y) * _sy)\n    _basi_sei_b_w, _basi_sei_b_h = int(88 * _sc), int(113 * _sc)\n    _basi_sei_b_dx, _basi_sei_b_dy = max(_basi_sei_b_w // 4, CARD_W + 4), 0\n    _basi_sei_b_nc, _basi_sei_b_dr = 4, 0   # una sola fila\n    basi_sei_b_raw = data.get(\"basi_sei_b\", {})\n    _semi_ord_basi_sei_b = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_sei_b):\n        _p = basi_sei_b_raw.get(_s, []) if isinstance(basi_sei_b_raw, dict) \\\n            else (basi_sei_b_raw[_i] if _i < len(basi_sei_b_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_sei_b_x0 + (_i % _basi_sei_b_nc) * _basi_sei_b_dx,\n            \"y\":          _basi_sei_b_y0 + (_i // _basi_sei_b_nc) * _basi_sei_b_dr + _i * _basi_sei_b_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── riserva (griglia) ──\n    _riserva_x0 = margin_x + int((115 - BB_X) * _sx)\n    _riserva_y0 = margin_y + int((111 - BB_Y) * _sy)\n    _riserva_w, _riserva_h = int(88 * _sc), int(249 * _sc)\n    _riserva_nc = 3   # pile per riga\n    _riserva_dx, _riserva_dy = max(_riserva_w // _riserva_nc, CARD_W + 4), 0\n    _riserva_dr = max(_riserva_h // 3, CARD_H + 4)   # passo tra le righe\n    riserva_raw = data.get(\"riserva\", [])\n    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []\n    for _ci in range(9):\n        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx,\n            \"y\":          _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr + _ci * _riserva_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── basi_sette_a (basi_seme) ──\n    _basi_sette_a_x0 = margin_x + int((219 - BB_X) * _sx)\n    _basi_sette_a_y0 = margin_y + int((111 - BB_Y) * _sy)\n    _basi_sette_a_w, _basi_sette_a_h = int(88 * _sc), int(113 * _sc)\n    _basi_sette_a_dx, _basi_sette_a_dy = max(_basi_sette_a_w // 4, CARD_W + 4), 0\n    _basi_sette_a_nc, _basi_sette_a_dr = 4, 0   # una sola fila\n    basi_sette_a_raw = data.get(\"basi_sette_a\", {})\n    _semi_ord_basi_sette_a = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_sette_a):\n        _p = basi_sette_a_raw.get(_s, []) if isinstance(basi_sette_a_raw, dict) \\\n            else (basi_sette_a_raw[_i] if _i < len(basi_sette_a_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_sette_a_x0 + (_i % _basi_sette_a_nc) * _basi_sette_a_dx,\n            \"y\":          _basi_sette_a_y0 + (_i // _basi_sette_a_nc) * _basi_sette_a_dr + _i * _basi_sette_a_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── basi_sette_b (basi_seme) ──\n    _basi_sette_b_x0 = margin_x + int((219 - BB_X) * _sx)\n    _basi_sette_b_y0 = margin_y + int((246 - BB_Y) * _sy)\n    _basi_sette_b_w, _basi_sette_b_h = int(88 * _sc), int(113 * _sc)\n    _basi_sette_b_dx, _basi_sette_b_dy = max(_basi_sette_b_w // 4, CARD_W + 4), 0\n    _basi_sette_b_nc, _basi_sette_b_dr = 4, 0   # una sola fila\n    basi_sette_b_raw = data.get(\"basi_sette_b\", {})\n    _semi_ord_basi_sette_b = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_sette_b):\n        _p = basi_sette_b_raw.get(_s, []) if isinstance(basi_sette_b_raw, dict) \\\n            else (basi_sette_b_raw[_i] if _i < len(basi_sette_b_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_sette_b_x0 + (_i % _basi_sette_b_nc) * _basi_sette_b_dx,\n            \"y\":          _basi_sette_b_y0 + (_i // _basi_sette_b_nc) * _basi_sette_b_dr + _i * _basi_sette_b_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── rimaste (contatore) ──\n    _rimaste_x0 = margin_x + int((145 - BB_X) * _sx)\n    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)\n    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0\n    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila\n    rimaste_raw = data.get(\"rimaste\", [])\n    _rimaste_v = rimaste_raw if isinstance(rimaste_raw, int) else 0\n    nodi.append({\n        \"tipo\":       \"contatore\",\n        \"label\":      \"Carte rimaste\",\n        \"valore\":     _rimaste_v,\n        \"x\":          _rimaste_x0,\n        \"y\":          _rimaste_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n    })\n\n    return nodi", "nome": "build_s_sixes_and_sevens_wiz"}, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 113, "label": "Basi dei 6 (prima serie)", "nome": "basi_sei_a", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 88, "x": 12, "y": 111}, {"h": 113, "label": "Basi dei 6 (seconda serie)", "nome": "basi_sei_b", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 88, "x": 12, "y": 246}, {"h": 249, "label": "Riserva", "nome": "riserva", "props": {"n": 9, "n_cols": 3, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 88, "x": 115, "y": 111}, {"h": 113, "label": "Basi dei 7 (prima serie)", "nome": "basi_sette_a", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 88, "x": 219, "y": 111}, {"h": 113, "label": "Basi dei 7 (seconda serie)", "nome": "basi_sette_b", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 88, "x": 219, "y": 246}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 145, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "6:c,6:q,6:f,6:p", "schema": "scelte", "zona": "basi_sei_a"}, {"carte": 1, "coperte": "nessuna", "scelte": "6:c,6:q,6:f,6:p", "schema": "scelte", "zona": "basi_sei_b"}, {"carte": 1, "coperte": "nessuna", "scelte": "7:c,7:q,7:f,7:p", "schema": "scelte", "zona": "basi_sette_a"}, {"carte": 1, "coperte": "nessuna", "scelte": "7:c,7:q,7:f,7:p", "schema": "scelte", "zona": "basi_sette_b"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 79, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dal 7 in salita fino al Re e dal 6 in discesa fino all'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti di riserva in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 79 carte coperte.\n- Altre zone: 16 basi, con gli otto 6 e gli otto 7; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme dal 6 all'Asso e due per seme dal 7 al Re; le carte non tornano indietro.\n- Spostamenti: sulla riserva non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va una carta del pozzo o del tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire un posto vuoto non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Sixes_and_Sevens_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_sei_a", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_sei_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_sei_b", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_sei_b", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_sette_a", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_sette_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_sette_b", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_sette_b", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_sei_a", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_sei_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_sei_b", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_sei_b", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_sette_a", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_sette_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_sette_b", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_sette_b", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_riserva", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_riserva", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Basi dei 6 (prima serie)", "nome": "basi_sei_a", "tipo": "basi_seme"}, {"etichetta": "Basi dei 6 (seconda serie)", "nome": "basi_sei_b", "tipo": "basi_seme"}, {"etichetta": "Riserva", "n": 9, "nome": "riserva", "tipo": "griglia"}, {"etichetta": "Basi dei 7 (prima serie)", "nome": "basi_sette_a", "tipo": "basi_seme"}, {"etichetta": "Basi dei 7 (seconda serie)", "nome": "basi_sette_b", "tipo": "basi_seme"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
