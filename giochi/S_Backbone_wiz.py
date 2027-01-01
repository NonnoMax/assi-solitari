from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Backbone_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 costole da una carta (8 in tutto) e una spina dorsale di 2 pile da 10 carte (20 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 75 carte coperte.\n"
        "- Altre zone: il coccige, una carta in fondo alla spina dorsale; pozzo e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni costola, il coccige, la cima del pozzo e, dopo il coccige, l'ultima delle due pile della spina dorsale.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulle costole in discesa per seme.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una costola vuota va qualsiasi carta della spina dorsale, del coccige o del pozzo; la spina dorsale non si riempie.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: finché il coccige è al suo posto, la spina dorsale è bloccata.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: tutte le carte della spina dorsale sono scoperte; fra le costole si muove una carta alla volta.\n"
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
                "nome": "basi_a",
                "tipo": "basi_seme",
                "etichetta": "Basi (primo mazzo)"
            },
            {
                "nome": "basi_b",
                "tipo": "basi_seme",
                "etichetta": "Basi (secondo mazzo)"
            },
            {
                "nome": "costole",
                "tipo": "colonne",
                "etichetta": "Costole",
                "n": 8
            },
            {
                "nome": "dorso",
                "tipo": "colonne",
                "etichetta": "Spina dorsale",
                "n": 2
            },
            {
                "nome": "coccige",
                "tipo": "pila",
                "etichetta": "Coccige"
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Backbone_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BackboneWiz:
    """Logica di una singola partita a S_Backbone_wiz."""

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
        self.basi_a: dict = {s: [] for s in semi}  # basi per seme
        self.basi_b: dict = {s: [] for s in semi}  # basi per seme
        self.costole: list = [[] for _ in range(8)]  # 8 pile
        self.dorso: list = [[] for _ in range(2)]  # 2 pile
        self.coccige: list = []  # pila singola
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # dorso: per_pila (10)
        for _i in range(len(self.dorso)):
            self.dorso[_i].extend(_carte[_pos:_pos + 10])
            _pos += 10
        # coccige: n_carte (1)
        self.coccige.extend(_carte[_pos:_pos + 1])
        _pos += 1
        # costole: per_pila (1)
        for _i in range(len(self.costole)):
            self.costole[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_backbone_wiz",
                    "data": {
                        "basi_a": {s: list(v) for s, v in getattr(self, "basi_a", {}).items()},
                        "basi_b": {s: list(v) for s, v in getattr(self, "basi_b", {}).items()},
                        "costole": [list(c) for c in getattr(self, "costole", [])],
                        "dorso": [list(c) for c in getattr(self, "dorso", [])],
                        "coccige": list(getattr(self, "coccige", [])),
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA coccige_base_a       cima(zona)(coccige) -> base_del_seme(zona)(basi_a)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA coccige_base_b       cima(zona)(coccige) -> base_del_seme(zona)(basi_b)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA dorso_base_a         ogni_pila(zona)(dorso) -> base_del_seme(zona)(basi_a)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA dorso_base_b         ogni_pila(zona)(dorso) -> base_del_seme(zona)(basi_b)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA costola_base_a       ogni_pila(zona)(costole) -> base_del_seme(zona)(basi_a)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA costola_base_b       ogni_pila(zona)(costole) -> base_del_seme(zona)(basi_b)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_base_a         pozzo(pozzo) -> base_del_seme(zona)(basi_a)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_base_b         pozzo(pozzo) -> base_del_seme(zona)(basi_b)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA coccige_costola      cima(zona)(coccige) -> ogni_pila(zona)(costole)  SE scende_stesso_seme o zona_vuota  EFF nessuno
    # MOSSA dorso_costola        ogni_pila(zona)(dorso) -> ogni_pila(zona)(costole)  SE scende_stesso_seme o zona_vuota  EFF nessuno
    # MOSSA costola_costola      ogni_pila(zona)(costole) -> ogni_pila(zona)(costole)  SE scende_stesso_seme  EFF nessuno
    # MOSSA pozzo_costola        pozzo(pozzo) -> ogni_pila(zona)(costole)  SE scende_stesso_seme o zona_vuota  EFF nessuno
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

    def _mosse_coccige_base_a(self, stato) -> list:
        """Mosse legali: coccige_base_a - cima(zona)(coccige) -> base_del_seme(zona)(basi_a) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.coccige, 1)] if self.coccige else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('coccige_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_coccige_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.coccige
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_coccige_base_b(self, stato) -> list:
        """Mosse legali: coccige_base_b - cima(zona)(coccige) -> base_del_seme(zona)(basi_b) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.coccige, 1)] if self.coccige else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('coccige_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_coccige_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.coccige
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_dorso_base_a(self, stato) -> list:
        """Mosse legali: dorso_base_a - ogni_pila(zona)(dorso) -> base_del_seme(zona)(basi_a) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.dorso) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('dorso_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_dorso_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.dorso[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _ammesse_dorso_base_a(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.coccige)):
            return []
        return mosse

    def _mosse_dorso_base_b(self, stato) -> list:
        """Mosse legali: dorso_base_b - ogni_pila(zona)(dorso) -> base_del_seme(zona)(basi_b) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.dorso) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('dorso_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_dorso_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.dorso[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _ammesse_dorso_base_b(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.coccige)):
            return []
        return mosse

    def _mosse_costola_base_a(self, stato) -> list:
        """Mosse legali: costola_base_a - ogni_pila(zona)(costole) -> base_del_seme(zona)(basi_a) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.costole) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('costola_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_costola_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.costole[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_costola_base_b(self, stato) -> list:
        """Mosse legali: costola_base_b - ogni_pila(zona)(costole) -> base_del_seme(zona)(basi_b) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.costole) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('costola_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_costola_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.costole[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_a(self, stato) -> list:
        """Mosse legali: pozzo_base_a - pozzo(pozzo) -> base_del_seme(zona)(basi_a) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_b(self, stato) -> list:
        """Mosse legali: pozzo_base_b - pozzo(pozzo) -> base_del_seme(zona)(basi_b) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_coccige_costola(self, stato) -> list:
        """Mosse legali: coccige_costola - cima(zona)(coccige) -> ogni_pila(zona)(costole) se scende_stesso_seme o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.coccige, 1)] if self.coccige else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.costole))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('coccige_costola', _i_da, _k, _i_a))
        return mosse

    def _applica_coccige_costola(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.coccige
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.costole[_i_a].extend(_carte)
        return stato

    def _mosse_dorso_costola(self, stato) -> list:
        """Mosse legali: dorso_costola - ogni_pila(zona)(dorso) -> ogni_pila(zona)(costole) se scende_stesso_seme o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.dorso) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.costole))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('dorso_costola', _i_da, _k, _i_a))
        return mosse

    def _applica_dorso_costola(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.dorso[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.costole[_i_a].extend(_carte)
        return stato

    def _ammesse_dorso_costola(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.coccige)):
            return []
        return mosse

    def _mosse_costola_costola(self, stato) -> list:
        """Mosse legali: costola_costola - ogni_pila(zona)(costole) -> ogni_pila(zona)(costole) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.costole) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.costole))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('costola_costola', _i_da, _k, _i_a))
        return mosse

    def _applica_costola_costola(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.costole[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.costole[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_costola(self, stato) -> list:
        """Mosse legali: pozzo_costola - pozzo(pozzo) -> ogni_pila(zona)(costole) se scende_stesso_seme o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.costole))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('pozzo_costola', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_costola(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.costole[_i_a].extend(_carte)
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
        mosse += self._mosse_coccige_base_a(stato)
        mosse += self._mosse_coccige_base_b(stato)
        mosse += self._ammesse_dorso_base_a(self._mosse_dorso_base_a(stato))
        mosse += self._ammesse_dorso_base_b(self._mosse_dorso_base_b(stato))
        mosse += self._mosse_costola_base_a(stato)
        mosse += self._mosse_costola_base_b(stato)
        mosse += self._mosse_pozzo_base_a(stato)
        mosse += self._mosse_pozzo_base_b(stato)
        mosse += self._mosse_coccige_costola(stato)
        mosse += self._ammesse_dorso_costola(self._mosse_dorso_costola(stato))
        mosse += self._mosse_costola_costola(stato)
        mosse += self._mosse_pozzo_costola(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'coccige_base_a':
            stato = self._applica_coccige_base_a(stato, mossa)
        elif tipo == 'coccige_base_b':
            stato = self._applica_coccige_base_b(stato, mossa)
        elif tipo == 'dorso_base_a':
            stato = self._applica_dorso_base_a(stato, mossa)
        elif tipo == 'dorso_base_b':
            stato = self._applica_dorso_base_b(stato, mossa)
        elif tipo == 'costola_base_a':
            stato = self._applica_costola_base_a(stato, mossa)
        elif tipo == 'costola_base_b':
            stato = self._applica_costola_base_b(stato, mossa)
        elif tipo == 'pozzo_base_a':
            stato = self._applica_pozzo_base_a(stato, mossa)
        elif tipo == 'pozzo_base_b':
            stato = self._applica_pozzo_base_b(stato, mossa)
        elif tipo == 'coccige_costola':
            stato = self._applica_coccige_costola(stato, mossa)
        elif tipo == 'dorso_costola':
            stato = self._applica_dorso_costola(stato, mossa)
        elif tipo == 'costola_costola':
            stato = self._applica_costola_costola(stato, mossa)
        elif tipo == 'pozzo_costola':
            stato = self._applica_pozzo_costola(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_a': {_s: list(_p) for _s, _p in self.basi_a.items()},
            'basi_b': {_s: list(_p) for _s, _p in self.basi_b.items()},
            'costole': [list(_p) for _p in self.costole],
            'dorso': [list(_p) for _p in self.dorso],
            'coccige': list(self.coccige),
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.basi_a = {_s: list(_p) for _s, _p in salvato['basi_a'].items()}
        self.basi_b = {_s: list(_p) for _s, _p in salvato['basi_b'].items()}
        self.costole = [list(_p) for _p in salvato['costole']]
        self.dorso = [list(_p) for _p in salvato['dorso']]
        self.coccige = list(salvato['coccige'])
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_a.values()), tuple(tuple(_p) for _p in self.basi_b.values()), tuple(map(tuple, self.costole)), tuple(map(tuple, self.dorso)), tuple(self.coccige), tuple(self.tallone), tuple(self.pozzo),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_a.values()) + sum(len(p) for p in self.basi_b.values()))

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
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.costole):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) == self._rango(_sotto) - 1:
                    n += 1
        return n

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

    engine = GameEngine(game_class=BackboneWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Backbone_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 340
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.5), max(_sc, 0.94)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_a (basi_seme) ──
    _basi_a_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_a_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_a_w, _basi_a_h = int(132 * _sc), int(64 * _sc)
    _basi_a_dx, _basi_a_dy = max(_basi_a_w // 4, CARD_W + 4), 0
    _basi_a_nc, _basi_a_dr = 4, 0   # una sola fila
    basi_a_raw = data.get("basi_a", {})
    _semi_ord_basi_a = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_a):
        _p = basi_a_raw.get(_s, []) if isinstance(basi_a_raw, dict) \
            else (basi_a_raw[_i] if _i < len(basi_a_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_a_x0 + (_i % _basi_a_nc) * _basi_a_dx,
            "y":          _basi_a_y0 + (_i // _basi_a_nc) * _basi_a_dr + _i * _basi_a_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_b (basi_seme) ──
    _basi_b_x0 = margin_x + int((175 - BB_X) * _sx)
    _basi_b_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_b_w, _basi_b_h = int(132 * _sc), int(64 * _sc)
    _basi_b_dx, _basi_b_dy = max(_basi_b_w // 4, CARD_W + 4), 0
    _basi_b_nc, _basi_b_dr = 4, 0   # una sola fila
    basi_b_raw = data.get("basi_b", {})
    _semi_ord_basi_b = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_b):
        _p = basi_b_raw.get(_s, []) if isinstance(basi_b_raw, dict) \
            else (basi_b_raw[_i] if _i < len(basi_b_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_b_x0 + (_i % _basi_b_nc) * _basi_b_dx,
            "y":          _basi_b_y0 + (_i // _basi_b_nc) * _basi_b_dr + _i * _basi_b_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── costole (colonne) ──
    _costole_x0 = margin_x + int((12 - BB_X) * _sx)
    _costole_y0 = margin_y + int((89 - BB_Y) * _sy)
    _costole_w, _costole_h = int(296 * _sc), int(190 * _sc)
    _costole_dx, _costole_dy = max(_costole_w // 8, CARD_W + 4), 0
    _costole_nc, _costole_dr = 8, 0   # una sola fila
    costole_raw = data.get("costole", [])
    _costole_lst = costole_raw if isinstance(costole_raw, list) else []
    _costole_cop = data.get("costole_coperte", [0] * len(_costole_lst))
    _costole_sot = data.get("costole_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _costole_lst[_ci] if _ci < len(_costole_lst) else []
        _nc  = _costole_cop[_ci] if _ci < len(_costole_cop) else 0
        _ns  = _costole_sot[_ci] if _ci < len(_costole_sot) else 0
        _x   = _costole_x0 + (_ci % _costole_nc) * _costole_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _costole_y0 + (_ci // _costole_nc) * _costole_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _costole_y0 + (_ci // _costole_nc) * _costole_dr
        for _k, _carta in enumerate(_col):
            _coperta = _ns <= _k < _nc
            nodi.append({
                "carta":      "##" if _coperta else _carta,
                "x":          _x,
                "y":          _y,
                "visibile":   True,
                "cliccabile": True,
                "vuoto":      False,
                "depth":      _k,
                "carte":      len(_col) if _k == len(_col) - 1 else 0,
            })
            _y += 8 if _coperta else 40   # il valore della carta resta leggibile

    # ── dorso (colonne) ──
    _dorso_x0 = margin_x + int((130 - BB_X) * _sx)
    _dorso_y0 = margin_y + int((89 - BB_Y) * _sy)
    _dorso_w, _dorso_h = int(58 * _sc), int(178 * _sc)
    _dorso_dx, _dorso_dy = max(_dorso_w // 2, CARD_W + 4), 0
    _dorso_nc, _dorso_dr = 2, 0   # una sola fila
    dorso_raw = data.get("dorso", [])
    _dorso_lst = dorso_raw if isinstance(dorso_raw, list) else []
    _dorso_cop = data.get("dorso_coperte", [0] * len(_dorso_lst))
    _dorso_sot = data.get("dorso_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(2):
        _col = _dorso_lst[_ci] if _ci < len(_dorso_lst) else []
        _nc  = _dorso_cop[_ci] if _ci < len(_dorso_cop) else 0
        _ns  = _dorso_sot[_ci] if _ci < len(_dorso_sot) else 0
        _x   = _dorso_x0 + (_ci % _dorso_nc) * _dorso_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _dorso_y0 + (_ci // _dorso_nc) * _dorso_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _dorso_y0 + (_ci // _dorso_nc) * _dorso_dr
        for _k, _carta in enumerate(_col):
            _coperta = _ns <= _k < _nc
            nodi.append({
                "carta":      "##" if _coperta else _carta,
                "x":          _x,
                "y":          _y,
                "visibile":   True,
                "cliccabile": True,
                "vuoto":      False,
                "depth":      _k,
                "carte":      len(_col) if _k == len(_col) - 1 else 0,
            })
            _y += 8 if _coperta else 40   # il valore della carta resta leggibile

    # ── coccige (pila) ──
    _coccige_x0 = margin_x + int((139 - BB_X) * _sx)
    _coccige_y0 = margin_y + int((287 - BB_Y) * _sy)
    _coccige_w, _coccige_h = int(40 * _sc), int(64 * _sc)
    _coccige_dx, _coccige_dy = max(_coccige_w // 5, CARD_W + 4), 0
    _coccige_nc, _coccige_dr = 5, 0   # una sola fila
    coccige_raw = data.get("coccige", [])
    _coccige_lst = coccige_raw if isinstance(coccige_raw, list) else []
    _coccige_top = _coccige_lst[-1] if _coccige_lst else None
    nodi.append({
        "carta":      _coccige_top,
        "x":          _coccige_x0,
        "y":          _coccige_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _coccige_top is None,
        "depth":      len(_coccige_lst),
        "carte":      len(_coccige_lst),   # numero di carte (opzione del tavolo)
    })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((216 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((288 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(64 * _sc)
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
    _pozzo_x0 = margin_x + int((264 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((288 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(64 * _sc)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Spina dorsale di due pile da 10 carte più il coccige (21 carte): la pagina non dice quante carte contiene.", "Ogni Costola parte con una carta scoperta e il tallone ha quindi 75 carte: la pagina non dice quante carte ricevono le 8 pile.", "Tutte le carte della Spina dorsale sono scoperte e si gioca solo quella in cima a ciascuna pila.", "Tra le Costole si sposta una carta alla volta: la pagina non parla di sequenze.", "Una Costola vuota accetta le carte della Spina dorsale (coccige compreso) e la cima del pozzo, ma non quelle di un'altra Costola: la pagina nomina solo «Backbone or pack», intendendo con «pack» il tallone.", "Le carte girate dal tallone vanno in un pozzo, di cui si gioca la cima. I due passaggi consentiti corrispondono a un solo ribaltamento del pozzo.", "Le carte sulle basi non tornano sul tavolo.", "Si segue la regola principale e non la variante Aisleriot, che vieta di mettere le carte della Spina dorsale in una pila vuota."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 8 costole da una carta (8 in tutto) e una spina dorsale di 2 pile da 10 carte (20 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 75 carte coperte.\n- Altre zone: il coccige, una carta in fondo alla spina dorsale; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni costola, il coccige, la cima del pozzo e, dopo il coccige, l'ultima delle due pile della spina dorsale.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle costole in discesa per seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una costola vuota va qualsiasi carta della spina dorsale, del coccige o del pozzo; la spina dorsale non si riempie.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: finché il coccige è al suo posto, la spina dorsale è bloccata.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: tutte le carte della spina dorsale sono scoperte; fra le costole si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 8 costole da una carta (8 in tutto) e una spina dorsale di 2 pile da 10 carte (20 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 75 carte coperte.\n- Altre zone: il coccige, una carta in fondo alla spina dorsale; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni costola, il coccige, la cima del pozzo e, dopo il coccige, l'ultima delle due pile della spina dorsale.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle costole in discesa per seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una costola vuota va qualsiasi carta della spina dorsale, del coccige o del pozzo; la spina dorsale non si riempie.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: finché il coccige è al suo posto, la spina dorsale è bloccata.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: tutte le carte della spina dorsale sono scoperte; fra le costole si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Backbone_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Backbone", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Tra le Costole si sposta una carta alla volta: la pagina non parla di sequenze.", "modifiche": [["m", "costola_costola", {"da": "sequenza(zona)"}]], "frasi": [["Tra le Costole si sposta una carta alla volta: la pagina non parla di sequenze.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}, {"assunzione": "Le carte sulle basi non tornano sul tavolo.", "modifiche": [["cp", "costola_costola", "riporta_basi_a", {"da": "base_del_seme(zona)", "da_zona": "basi_a", "effetto": "nessuno"}], ["cp", "riporta_basi_a", "riporta_basi_b", {"da": "base_del_seme(zona)", "da_zona": "basi_b", "effetto": "nessuno"}]], "frasi": [["Le carte sulle basi non tornano sul tavolo.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Una Costola vuota accetta le carte della Spina dorsale (coccige compreso) e la cima del pozzo, ma non quelle di un'altra Costola: la pagina nomina solo «Backbone or pack», intendendo con «pack» il tallone.", "modifiche": [["m", "costola_costola", {"condizione2": "zona_vuota", "op": "o"}]], "frasi": [["Una Costola vuota accetta le carte della Spina dorsale (coccige compreso) e la cima del pozzo, ma non quelle di un'altra Costola: la pagina nomina solo «Backbone or pack», intendendo con «pack» il tallone.", "Risposta «No»: una Costola vuota accetta anche la carta di un'altra Costola."]]}], "note": ["Le carte girate dal tallone vanno in un pozzo, di cui si gioca la cima. I due passaggi consentiti corrispondono a un solo ribaltamento del pozzo.", "Tutte le carte della Spina dorsale sono scoperte e si gioca solo quella in cima a ciascuna pila."]}, "builder_originale": {"codice": "def build_s_backbone_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Backbone_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 339\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.6), max(_sc, 0.94)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── basi_a (basi_seme) ──\n    _basi_a_x0 = margin_x + int((12 - BB_X) * _sx)\n    _basi_a_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_a_w, _basi_a_h = int(132 * _sc), int(64 * _sc)\n    _basi_a_dx, _basi_a_dy = max(_basi_a_w // 4, CARD_W + 4), 0\n    _basi_a_nc, _basi_a_dr = 4, 0   # una sola fila\n    basi_a_raw = data.get(\"basi_a\", {})\n    _semi_ord_basi_a = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_a):\n        _p = basi_a_raw.get(_s, []) if isinstance(basi_a_raw, dict) \\\n            else (basi_a_raw[_i] if _i < len(basi_a_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_a_x0 + (_i % _basi_a_nc) * _basi_a_dx,\n            \"y\":          _basi_a_y0 + (_i // _basi_a_nc) * _basi_a_dr + _i * _basi_a_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── basi_b (basi_seme) ──\n    _basi_b_x0 = margin_x + int((175 - BB_X) * _sx)\n    _basi_b_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_b_w, _basi_b_h = int(132 * _sc), int(64 * _sc)\n    _basi_b_dx, _basi_b_dy = max(_basi_b_w // 4, CARD_W + 4), 0\n    _basi_b_nc, _basi_b_dr = 4, 0   # una sola fila\n    basi_b_raw = data.get(\"basi_b\", {})\n    _semi_ord_basi_b = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_b):\n        _p = basi_b_raw.get(_s, []) if isinstance(basi_b_raw, dict) \\\n            else (basi_b_raw[_i] if _i < len(basi_b_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_b_x0 + (_i % _basi_b_nc) * _basi_b_dx,\n            \"y\":          _basi_b_y0 + (_i // _basi_b_nc) * _basi_b_dr + _i * _basi_b_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── costole (colonne) ──\n    _costole_x0 = margin_x + int((12 - BB_X) * _sx)\n    _costole_y0 = margin_y + int((89 - BB_Y) * _sy)\n    _costole_w, _costole_h = int(296 * _sc), int(190 * _sc)\n    _costole_dx, _costole_dy = max(_costole_w // 8, CARD_W + 4), 0\n    _costole_nc, _costole_dr = 8, 0   # una sola fila\n    costole_raw = data.get(\"costole\", [])\n    _costole_lst = costole_raw if isinstance(costole_raw, list) else []\n    _costole_cop = data.get(\"costole_coperte\", [0] * len(_costole_lst))\n    _costole_sot = data.get(\"costole_scoperte_sotto\", [])   # scoperte posate sotto le coperte\n    for _ci in range(8):\n        _col = _costole_lst[_ci] if _ci < len(_costole_lst) else []\n        _nc  = _costole_cop[_ci] if _ci < len(_costole_cop) else 0\n        _ns  = _costole_sot[_ci] if _ci < len(_costole_sot) else 0\n        _x   = _costole_x0 + (_ci % _costole_nc) * _costole_dx\n        if not _col:\n            nodi.append({\"carta\": None, \"x\": _x, \"y\": _costole_y0 + (_ci // _costole_nc) * _costole_dr, \"visibile\": True,\n                         \"cliccabile\": False, \"vuoto\": True, \"depth\": 0})\n        _y = _costole_y0 + (_ci // _costole_nc) * _costole_dr\n        for _k, _carta in enumerate(_col):\n            _coperta = _ns <= _k < _nc\n            nodi.append({\n                \"carta\":      \"##\" if _coperta else _carta,\n                \"x\":          _x,\n                \"y\":          _y,\n                \"visibile\":   True,\n                \"cliccabile\": True,\n                \"vuoto\":      False,\n                \"depth\":      _k,\n                \"carte\":      len(_col) if _k == len(_col) - 1 else 0,\n            })\n            _y += 8 if _coperta else 40   # il valore della carta resta leggibile\n\n    # ── dorso (colonne) ──\n    _dorso_x0 = margin_x + int((130 - BB_X) * _sx)\n    _dorso_y0 = margin_y + int((89 - BB_Y) * _sy)\n    _dorso_w, _dorso_h = int(58 * _sc), int(178 * _sc)\n    _dorso_dx, _dorso_dy = max(_dorso_w // 2, CARD_W + 4), 0\n    _dorso_nc, _dorso_dr = 2, 0   # una sola fila\n    dorso_raw = data.get(\"dorso\", [])\n    _dorso_lst = dorso_raw if isinstance(dorso_raw, list) else []\n    _dorso_cop = data.get(\"dorso_coperte\", [0] * len(_dorso_lst))\n    _dorso_sot = data.get(\"dorso_scoperte_sotto\", [])   # scoperte posate sotto le coperte\n    for _ci in range(2):\n        _col = _dorso_lst[_ci] if _ci < len(_dorso_lst) else []\n        _nc  = _dorso_cop[_ci] if _ci < len(_dorso_cop) else 0\n        _ns  = _dorso_sot[_ci] if _ci < len(_dorso_sot) else 0\n        _x   = _dorso_x0 + (_ci % _dorso_nc) * _dorso_dx\n        if not _col:\n            nodi.append({\"carta\": None, \"x\": _x, \"y\": _dorso_y0 + (_ci // _dorso_nc) * _dorso_dr, \"visibile\": True,\n                         \"cliccabile\": False, \"vuoto\": True, \"depth\": 0})\n        _y = _dorso_y0 + (_ci // _dorso_nc) * _dorso_dr\n        for _k, _carta in enumerate(_col):\n            _coperta = _ns <= _k < _nc\n            nodi.append({\n                \"carta\":      \"##\" if _coperta else _carta,\n                \"x\":          _x,\n                \"y\":          _y,\n                \"visibile\":   True,\n                \"cliccabile\": True,\n                \"vuoto\":      False,\n                \"depth\":      _k,\n                \"carte\":      len(_col) if _k == len(_col) - 1 else 0,\n            })\n            _y += 8 if _coperta else 40   # il valore della carta resta leggibile\n\n    # ── coccige (pila) ──\n    _coccige_x0 = margin_x + int((139 - BB_X) * _sx)\n    _coccige_y0 = margin_y + int((287 - BB_Y) * _sy)\n    _coccige_w, _coccige_h = int(40 * _sc), int(64 * _sc)\n    _coccige_dx, _coccige_dy = max(_coccige_w // 5, CARD_W + 4), 0\n    _coccige_nc, _coccige_dr = 5, 0   # una sola fila\n    coccige_raw = data.get(\"coccige\", [])\n    _coccige_lst = coccige_raw if isinstance(coccige_raw, list) else []\n    _coccige_top = _coccige_lst[-1] if _coccige_lst else None\n    nodi.append({\n        \"carta\":      _coccige_top,\n        \"x\":          _coccige_x0,\n        \"y\":          _coccige_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _coccige_top is None,\n        \"depth\":      len(_coccige_lst),\n        \"carte\":      len(_coccige_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((255 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((287 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(64 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((210 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((287 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(64 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_s_backbone_wiz"}, "designer": [{"h": 64, "label": "Basi (primo mazzo)", "nome": "basi_a", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 132, "x": 12, "y": 12}, {"h": 64, "label": "Basi (secondo mazzo)", "nome": "basi_b", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 132, "x": 175, "y": 12}, {"h": 190, "label": "Costole", "nome": "costole", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 89}, {"h": 178, "label": "Spina dorsale", "nome": "dorso", "props": {"n": 2, "tipo_zona": "colonne"}, "tipo": "riga", "w": 58, "x": 130, "y": 89}, {"h": 64, "label": "Coccige", "nome": "coccige", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 139, "y": 287}, {"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 216, "y": 288}, {"h": 64, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 264, "y": 288}], "distrib": [{"carte": 10, "coperte": "nessuna", "schema": "per_pila", "zona": "dorso"}, {"carte": 1, "coperte": "nessuna", "schema": "n_carte", "zona": "coccige"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "costole"}, {"carte": 75, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 8 costole da una carta (8 in tutto) e una spina dorsale di 2 pile da 10 carte (20 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 75 carte coperte.\n- Altre zone: il coccige, una carta in fondo alla spina dorsale; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni costola, il coccige, la cima del pozzo e, dopo il coccige, l'ultima delle due pile della spina dorsale.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle costole in discesa per seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una costola vuota va qualsiasi carta della spina dorsale, del coccige o del pozzo; la spina dorsale non si riempie.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: finché il coccige è al suo posto, la spina dorsale è bloccata.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: tutte le carte della spina dorsale sono scoperte; fra le costole si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Backbone_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "coccige", "effetto": "nessuno", "nome": "coccige_base_a", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "coccige", "effetto": "nessuno", "nome": "coccige_base_b", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "dorso", "effetto": "nessuno", "nome": "dorso_base_a", "op": "o", "param": "| vuote:coccige"}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "dorso", "effetto": "nessuno", "nome": "dorso_base_b", "op": "o", "param": "| vuote:coccige"}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "costole", "effetto": "nessuno", "nome": "costola_base_a", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "costole", "effetto": "nessuno", "nome": "costola_base_b", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_a", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_b", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "costole", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "coccige", "effetto": "nessuno", "nome": "coccige_costola", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "costole", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "dorso", "effetto": "nessuno", "nome": "dorso_costola", "op": "o", "param": "| vuote:coccige"}, {"a": "ogni_pila(zona)", "a_zona": "costole", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "costole", "effetto": "nessuno", "nome": "costola_costola", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "costole", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_costola", "op": "o", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi (primo mazzo)", "nome": "basi_a", "tipo": "basi_seme"}, {"etichetta": "Basi (secondo mazzo)", "nome": "basi_b", "tipo": "basi_seme"}, {"etichetta": "Costole", "n": 8, "nome": "costole", "tipo": "colonne"}, {"etichetta": "Spina dorsale", "n": 2, "nome": "dorso", "tipo": "colonne"}, {"etichetta": "Coccige", "nome": "coccige", "tipo": "pila"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}]}
