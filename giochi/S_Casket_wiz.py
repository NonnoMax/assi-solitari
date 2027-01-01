from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Casket_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 pile della cassa da una carta (8 in tutto) e 5 posti del coperchio, una carta ciascuno.\n"
        "- Carte coperte: i gioielli.\n"
        "- Tallone: 78 carte coperte.\n"
        "- Altre zone: 13 gioielli; tre pile di scarti, posto per la carta pescata e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila della cassa, le carte del coperchio, la carta pescata e la cima degli scarti.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulla cassa in discesa per seme; la carta pescata può andare in una delle tre pile di scarti.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: il coperchio si riempie subito con un gioiello, la cassa subito dal tallone; finiti i gioielli o il tallone, ci va qualsiasi carta.\n"
        "- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; la carta pescata si può scartare anche quando ha un altro posto.\n"
        "- Regole non applicate: l'obbligo di scartare la carta pescata solo quando non può andare altrove."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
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
                "etichetta": "Basi (prima serie)"
            },
            {
                "nome": "basi_b",
                "tipo": "basi_seme",
                "etichetta": "Basi (seconda serie)"
            },
            {
                "nome": "coperchio",
                "tipo": "griglia",
                "etichetta": "Coperchio",
                "n": 5
            },
            {
                "nome": "gioielli",
                "tipo": "pila_coperta",
                "etichetta": "Gioielli"
            },
            {
                "nome": "cassa",
                "tipo": "colonne",
                "etichetta": "Cassa",
                "n": 8
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "pescata",
                "tipo": "pila",
                "etichetta": "Carta pescata"
            },
            {
                "nome": "pozzi",
                "tipo": "colonne",
                "etichetta": "Scarti",
                "n": 3
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Casket_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CasketWiz:
    """Logica di una singola partita a S_Casket_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi_a: dict = {s: [] for s in semi}  # basi per seme
        self.basi_b: dict = {s: [] for s in semi}  # basi per seme
        self.coperchio: list = [[] for _ in range(5)]  # 5 pile
        self.gioielli: list = []  # pila singola
        self.cassa: list = [[] for _ in range(8)]  # 8 pile
        self.tallone: list = []  # pila singola
        self.pescata: list = []  # pila singola
        self.pozzi: list = [[] for _ in range(3)]  # 3 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # cassa: per_pila (1)
        for _i in range(len(self.cassa)):
            self.cassa[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # coperchio: per_pila (1)
        for _i in range(len(self.coperchio)):
            self.coperchio[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # gioielli: n_carte (13), coperte: tutte
        self.gioielli.extend(_carte[_pos:_pos + 13])
        _pos += 13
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
                    "type": "s_casket_wiz",
                    "data": {
                        "basi_a": {s: list(v) for s, v in getattr(self, "basi_a", {}).items()},
                        "basi_b": {s: list(v) for s, v in getattr(self, "basi_b", {}).items()},
                        "coperchio": [list(c) for c in getattr(self, "coperchio", [])],
                        "gioielli": list(getattr(self, "gioielli", [])),
                        "cassa": [list(c) for c in getattr(self, "cassa", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                        "pescata": list(getattr(self, "pescata", [])),
                        "pozzi": [list(c) for c in getattr(self, "pozzi", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA gioiello_coperchio   cima(zona)(gioielli) -> ogni_pila(zona)(coperchio)  SE zona_vuota  EFF obbligatoria
    # MOSSA tallone_cassa        cima(zona)(tallone) -> ogni_pila(zona)(cassa)  SE zona_vuota  EFF obbligatoria
    # MOSSA coperchio_base_a     ogni_pila(zona)(coperchio) -> base_del_seme(zona)(basi_a)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA coperchio_base_b     ogni_pila(zona)(coperchio) -> base_del_seme(zona)(basi_b)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA cassa_base_a         ogni_pila(zona)(cassa) -> base_del_seme(zona)(basi_a)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA cassa_base_b         ogni_pila(zona)(cassa) -> base_del_seme(zona)(basi_b)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pescata_base_a       cima(zona)(pescata) -> base_del_seme(zona)(basi_a)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pescata_base_b       cima(zona)(pescata) -> base_del_seme(zona)(basi_b)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_base_a         ogni_pila(zona)(pozzi) -> base_del_seme(zona)(basi_a)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_base_b         ogni_pila(zona)(pozzi) -> base_del_seme(zona)(basi_b)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA coperchio_cassa      ogni_pila(zona)(coperchio) -> ogni_pila(zona)(cassa)  SE scende_stesso_seme o zona_vuota  EFF nessuno
    # MOSSA pozzo_cassa          ogni_pila(zona)(pozzi) -> ogni_pila(zona)(cassa)  SE scende_stesso_seme o zona_vuota  EFF nessuno
    # MOSSA pescata_cassa        cima(zona)(pescata) -> ogni_pila(zona)(cassa)  SE scende_stesso_seme o zona_vuota  EFF nessuno
    # MOSSA cassa_cassa          ogni_pila(zona)(cassa) -> ogni_pila(zona)(cassa)  SE scende_stesso_seme o zona_vuota  EFF nessuno
    # MOSSA pozzo_coperchio      ogni_pila(zona)(pozzi) -> ogni_pila(zona)(coperchio)  SE zona_vuota  EFF nessuno
    # MOSSA pescata_coperchio    cima(zona)(pescata) -> ogni_pila(zona)(coperchio)  SE zona_vuota  EFF nessuno
    # MOSSA cassa_coperchio      ogni_pila(zona)(cassa) -> ogni_pila(zona)(coperchio)  SE zona_vuota  EFF nessuno
    # MOSSA pescata_scarto       cima(zona)(pescata) -> ogni_pila(zona)(pozzi)  SE sempre  EFF nessuno
    # MOSSA pesca                cima(zona)(tallone) -> cima(zona)(pescata)  SE zona_vuota  EFF nessuno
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

    def _mosse_gioiello_coperchio(self, stato) -> list:
        """Mosse legali: gioiello_coperchio - cima(zona)(gioielli) -> ogni_pila(zona)(coperchio) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.gioielli, 1)] if self.gioielli else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.coperchio))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('gioiello_coperchio', _i_da, _k, _i_a))
        return mosse

    def _applica_gioiello_coperchio(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.gioielli
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.coperchio[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_cassa(self, stato) -> list:
        """Mosse legali: tallone_cassa - cima(zona)(tallone) -> ogni_pila(zona)(cassa) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.cassa))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('tallone_cassa', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_cassa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.cassa[_i_a].extend(_carte)
        return stato

    def _mosse_coperchio_base_a(self, stato) -> list:
        """Mosse legali: coperchio_base_a - ogni_pila(zona)(coperchio) -> base_del_seme(zona)(basi_a) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.coperchio) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('coperchio_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_coperchio_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.coperchio[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_coperchio_base_b(self, stato) -> list:
        """Mosse legali: coperchio_base_b - ogni_pila(zona)(coperchio) -> base_del_seme(zona)(basi_b) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.coperchio) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('coperchio_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_coperchio_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.coperchio[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_cassa_base_a(self, stato) -> list:
        """Mosse legali: cassa_base_a - ogni_pila(zona)(cassa) -> base_del_seme(zona)(basi_a) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.cassa) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('cassa_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_cassa_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.cassa[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_cassa_base_b(self, stato) -> list:
        """Mosse legali: cassa_base_b - ogni_pila(zona)(cassa) -> base_del_seme(zona)(basi_b) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.cassa) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('cassa_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_cassa_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.cassa[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_base_a(self, stato) -> list:
        """Mosse legali: pescata_base_a - cima(zona)(pescata) -> base_del_seme(zona)(basi_a) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pescata_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_base_b(self, stato) -> list:
        """Mosse legali: pescata_base_b - cima(zona)(pescata) -> base_del_seme(zona)(basi_b) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pescata_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_a(self, stato) -> list:
        """Mosse legali: pozzo_base_a - ogni_pila(zona)(pozzi) -> base_del_seme(zona)(basi_a) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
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
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_b(self, stato) -> list:
        """Mosse legali: pozzo_base_b - ogni_pila(zona)(pozzi) -> base_del_seme(zona)(basi_b) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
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
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_coperchio_cassa(self, stato) -> list:
        """Mosse legali: coperchio_cassa - ogni_pila(zona)(coperchio) -> ogni_pila(zona)(cassa) se scende_stesso_seme o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.coperchio) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.cassa))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('coperchio_cassa', _i_da, _k, _i_a))
        return mosse

    def _applica_coperchio_cassa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.coperchio[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.cassa[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_cassa(self, stato) -> list:
        """Mosse legali: pozzo_cassa - ogni_pila(zona)(pozzi) -> ogni_pila(zona)(cassa) se scende_stesso_seme o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.cassa))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('pozzo_cassa', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_cassa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.cassa[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_cassa(self, stato) -> list:
        """Mosse legali: pescata_cassa - cima(zona)(pescata) -> ogni_pila(zona)(cassa) se scende_stesso_seme o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.cassa))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('pescata_cassa', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_cassa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.cassa[_i_a].extend(_carte)
        return stato

    def _mosse_cassa_cassa(self, stato) -> list:
        """Mosse legali: cassa_cassa - ogni_pila(zona)(cassa) -> ogni_pila(zona)(cassa) se scende_stesso_seme o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.cassa) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.cassa))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('cassa_cassa', _i_da, _k, _i_a))
        return mosse

    def _applica_cassa_cassa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.cassa[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.cassa[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_coperchio(self, stato) -> list:
        """Mosse legali: pozzo_coperchio - ogni_pila(zona)(pozzi) -> ogni_pila(zona)(coperchio) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.coperchio))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_coperchio', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_coperchio(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.coperchio[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_coperchio(self, stato) -> list:
        """Mosse legali: pescata_coperchio - cima(zona)(pescata) -> ogni_pila(zona)(coperchio) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.coperchio))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pescata_coperchio', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_coperchio(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.coperchio[_i_a].extend(_carte)
        return stato

    def _mosse_cassa_coperchio(self, stato) -> list:
        """Mosse legali: cassa_coperchio - ogni_pila(zona)(cassa) -> ogni_pila(zona)(coperchio) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.cassa) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.coperchio))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('cassa_coperchio', _i_da, _k, _i_a))
        return mosse

    def _applica_cassa_coperchio(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.cassa[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.coperchio[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_scarto(self, stato) -> list:
        """Mosse legali: pescata_scarto - cima(zona)(pescata) -> ogni_pila(zona)(pozzi) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pozzi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('pescata_scarto', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_scarto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pozzi[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Mosse legali: pesca - cima(zona)(tallone) -> cima(zona)(pescata) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pescata)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pesca', _i_da, _k, _i_a))
        return mosse

    def _applica_pesca(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pescata.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_gioiello_coperchio(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_tallone_cassa(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_coperchio_base_a(stato)
        mosse += self._mosse_coperchio_base_b(stato)
        mosse += self._mosse_cassa_base_a(stato)
        mosse += self._mosse_cassa_base_b(stato)
        mosse += self._mosse_pescata_base_a(stato)
        mosse += self._mosse_pescata_base_b(stato)
        mosse += self._mosse_pozzo_base_a(stato)
        mosse += self._mosse_pozzo_base_b(stato)
        mosse += self._mosse_coperchio_cassa(stato)
        mosse += self._mosse_pozzo_cassa(stato)
        mosse += self._mosse_pescata_cassa(stato)
        mosse += self._mosse_cassa_cassa(stato)
        mosse += self._mosse_pozzo_coperchio(stato)
        mosse += self._mosse_pescata_coperchio(stato)
        mosse += self._mosse_cassa_coperchio(stato)
        mosse += self._mosse_pescata_scarto(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'gioiello_coperchio':
            stato = self._applica_gioiello_coperchio(stato, mossa)
        elif tipo == 'tallone_cassa':
            stato = self._applica_tallone_cassa(stato, mossa)
        elif tipo == 'coperchio_base_a':
            stato = self._applica_coperchio_base_a(stato, mossa)
        elif tipo == 'coperchio_base_b':
            stato = self._applica_coperchio_base_b(stato, mossa)
        elif tipo == 'cassa_base_a':
            stato = self._applica_cassa_base_a(stato, mossa)
        elif tipo == 'cassa_base_b':
            stato = self._applica_cassa_base_b(stato, mossa)
        elif tipo == 'pescata_base_a':
            stato = self._applica_pescata_base_a(stato, mossa)
        elif tipo == 'pescata_base_b':
            stato = self._applica_pescata_base_b(stato, mossa)
        elif tipo == 'pozzo_base_a':
            stato = self._applica_pozzo_base_a(stato, mossa)
        elif tipo == 'pozzo_base_b':
            stato = self._applica_pozzo_base_b(stato, mossa)
        elif tipo == 'coperchio_cassa':
            stato = self._applica_coperchio_cassa(stato, mossa)
        elif tipo == 'pozzo_cassa':
            stato = self._applica_pozzo_cassa(stato, mossa)
        elif tipo == 'pescata_cassa':
            stato = self._applica_pescata_cassa(stato, mossa)
        elif tipo == 'cassa_cassa':
            stato = self._applica_cassa_cassa(stato, mossa)
        elif tipo == 'pozzo_coperchio':
            stato = self._applica_pozzo_coperchio(stato, mossa)
        elif tipo == 'pescata_coperchio':
            stato = self._applica_pescata_coperchio(stato, mossa)
        elif tipo == 'cassa_coperchio':
            stato = self._applica_cassa_coperchio(stato, mossa)
        elif tipo == 'pescata_scarto':
            stato = self._applica_pescata_scarto(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_a': {_s: list(_p) for _s, _p in self.basi_a.items()},
            'basi_b': {_s: list(_p) for _s, _p in self.basi_b.items()},
            'coperchio': [list(_p) for _p in self.coperchio],
            'gioielli': list(self.gioielli),
            'cassa': [list(_p) for _p in self.cassa],
            'tallone': list(self.tallone),
            'pescata': list(self.pescata),
            'pozzi': [list(_p) for _p in self.pozzi],
        }

    def _ripristina(self, salvato: dict):
        self.basi_a = {_s: list(_p) for _s, _p in salvato['basi_a'].items()}
        self.basi_b = {_s: list(_p) for _s, _p in salvato['basi_b'].items()}
        self.coperchio = [list(_p) for _p in salvato['coperchio']]
        self.gioielli = list(salvato['gioielli'])
        self.cassa = [list(_p) for _p in salvato['cassa']]
        self.tallone = list(salvato['tallone'])
        self.pescata = list(salvato['pescata'])
        self.pozzi = [list(_p) for _p in salvato['pozzi']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_a.values()), tuple(tuple(_p) for _p in self.basi_b.values()), tuple(map(tuple, self.coperchio)), tuple(self.gioielli), tuple(map(tuple, self.cassa)), tuple(self.tallone), tuple(self.pescata), tuple(map(tuple, self.pozzi)),)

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
        for p, c in ((p, 0) for p in self.cassa):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) == self._rango(_sotto) - 1:
                    n += 1
        return n

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return len(self.gioielli) + len(self.tallone)

    def _valuta(self, profondita: int, viste: set, memo: dict) -> int:
        """Miglior punteggio raggiungibile da qui in al più `profondita` mosse."""
        chiave = (self._chiave_posizione(), profondita)
        if chiave in memo:
            return memo[chiave]
        migliore = self._punteggio()
        if profondita > 0 and self._risultato() > 0:
            salvato = self._salva()
            for mossa in self._mosse_da_stato(None):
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

    engine = GameEngine(game_class=CasketWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Casket_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 306, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.69), max(_sc, 0.91)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_a (basi_seme) ──
    _basi_a_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_a_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_a_w, _basi_a_h = int(40 * _sc), int(356 * _sc)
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
    _basi_b_x0 = margin_x + int((41 - BB_X) * _sx)
    _basi_b_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_b_w, _basi_b_h = int(40 * _sc), int(356 * _sc)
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

    # ── coperchio (griglia) ──
    _coperchio_x0 = margin_x + int((83 - BB_X) * _sx)
    _coperchio_y0 = margin_y + int((12 - BB_Y) * _sy)
    _coperchio_w, _coperchio_h = int(153 * _sc), int(71 * _sc)
    _coperchio_dx, _coperchio_dy = max(_coperchio_w // 5, CARD_W + 4), 0
    _coperchio_nc, _coperchio_dr = 5, 0   # una sola fila
    coperchio_raw = data.get("coperchio", [])
    _coperchio_lst = coperchio_raw if isinstance(coperchio_raw, list) else []
    for _ci in range(5):
        _col = _coperchio_lst[_ci] if _ci < len(_coperchio_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _coperchio_x0 + (_ci % _coperchio_nc) * _coperchio_dx,
            "y":          _coperchio_y0 + (_ci // _coperchio_nc) * _coperchio_dr + _ci * _coperchio_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── gioielli (pila_coperta) ──
    _gioielli_x0 = margin_x + int((145 - BB_X) * _sx)
    _gioielli_y0 = margin_y + int((93 - BB_Y) * _sy)
    _gioielli_w, _gioielli_h = int(40 * _sc), int(64 * _sc)
    _gioielli_dx, _gioielli_dy = max(_gioielli_w // 5, CARD_W + 4), 0
    _gioielli_nc, _gioielli_dr = 5, 0   # una sola fila
    gioielli_raw = data.get("gioielli", [])
    _gioielli_lst = gioielli_raw if isinstance(gioielli_raw, list) else []
    _gioielli_top = _gioielli_lst[-1] if _gioielli_lst else None
    nodi.append({
        "carta":      "##" if _gioielli_lst else None,
        "x":          _gioielli_x0,
        "y":          _gioielli_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _gioielli_top is None,
        "depth":      len(_gioielli_lst),
        "carte":      len(_gioielli_lst),   # numero di carte (opzione del tavolo)
    })

    # ── cassa (colonne) ──
    _cassa_x0 = margin_x + int((83 - BB_X) * _sx)
    _cassa_y0 = margin_y + int((172 - BB_Y) * _sy)
    _cassa_w, _cassa_h = int(153 * _sc), int(195 * _sc)
    _cassa_dx, _cassa_dy = max(_cassa_w // 8, CARD_W + 4), 0
    _cassa_nc, _cassa_dr = 8, 0   # una sola fila
    cassa_raw = data.get("cassa", [])
    _cassa_lst = cassa_raw if isinstance(cassa_raw, list) else []
    _cassa_cop = data.get("cassa_coperte", [0] * len(_cassa_lst))
    _cassa_sot = data.get("cassa_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _cassa_lst[_ci] if _ci < len(_cassa_lst) else []
        _nc  = _cassa_cop[_ci] if _ci < len(_cassa_cop) else 0
        _ns  = _cassa_sot[_ci] if _ci < len(_cassa_sot) else 0
        _x   = _cassa_x0 + (_ci % _cassa_nc) * _cassa_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _cassa_y0 + (_ci // _cassa_nc) * _cassa_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _cassa_y0 + (_ci // _cassa_nc) * _cassa_dr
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

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((248 - BB_X) * _sx)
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

    # ── pescata (pila) ──
    _pescata_x0 = margin_x + int((278 - BB_X) * _sx)
    _pescata_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pescata_w, _pescata_h = int(40 * _sc), int(71 * _sc)
    _pescata_dx, _pescata_dy = max(_pescata_w // 5, CARD_W + 4), 0
    _pescata_nc, _pescata_dr = 5, 0   # una sola fila
    pescata_raw = data.get("pescata", [])
    _pescata_lst = pescata_raw if isinstance(pescata_raw, list) else []
    _pescata_top = _pescata_lst[-1] if _pescata_lst else None
    nodi.append({
        "carta":      _pescata_top,
        "x":          _pescata_x0,
        "y":          _pescata_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pescata_top is None,
        "depth":      len(_pescata_lst),
        "carte":      len(_pescata_lst),   # numero di carte (opzione del tavolo)
    })

    # ── pozzi (colonne) ──
    _pozzi_x0 = margin_x + int((245 - BB_X) * _sx)
    _pozzi_y0 = margin_y + int((111 - BB_Y) * _sy)
    _pozzi_w, _pozzi_h = int(62 * _sc), int(256 * _sc)
    _pozzi_dx, _pozzi_dy = max(_pozzi_w // 3, CARD_W + 4), 0
    _pozzi_nc, _pozzi_dr = 3, 0   # una sola fila
    pozzi_raw = data.get("pozzi", [])
    _pozzi_lst = pozzi_raw if isinstance(pozzi_raw, list) else []
    _pozzi_cop = data.get("pozzi_coperte", [0] * len(_pozzi_lst))
    _pozzi_sot = data.get("pozzi_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(3):
        _col = _pozzi_lst[_ci] if _ci < len(_pozzi_lst) else []
        _nc  = _pozzi_cop[_ci] if _ci < len(_pozzi_cop) else 0
        _ns  = _pozzi_sot[_ci] if _ci < len(_pozzi_sot) else 0
        _x   = _pozzi_x0 + (_ci % _pozzi_nc) * _pozzi_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina non dice quante carte ricevono la cassa e il coperchio: una carta scoperta in ciascuna delle 8 pile e dei 5 posti, quindi 78 carte nel tallone.", "Ogni posto del coperchio tiene una sola carta, e il gioiello lo riempie subito e obbligatoriamente.", "La pagina dice che, finiti i gioielli, qualsiasi carta può riempire il coperchio: vale per la carta pescata, le cime degli scarti e le cime della cassa. Il riempimento è facoltativo.", "La pagina dice che il mazzo riempie da solo i vuoti della cassa: il riempimento è immediato e obbligatorio. Finito il tallone, una pila vuota accetta qualsiasi carta (la pagina non lo dice).", "Sulla cassa si sposta una carta alla volta: la pagina non parla di sequenze.", "La pagina parla di tre pozzi nella disposizione e di «Waste Pile» al singolare nel gioco: ci sono tre pozzi, il giocatore sceglie in quale scartare, qualsiasi carta può andarci e la cima di ciascuno resta giocabile su basi, cassa e coperchio.", "La pagina dice che la carta pescata va negli scarti se non ha un posto nella cassa o nel coperchio: qui il giocatore può scartarla anche se un posto c'è.", "Le carte sulle basi non tornano in gioco.", "Le 8 basi sono due gruppi da 4, uno per seme, tutte inizialmente vuote.", "La disposizione sul tavolo è adattata: basi a sinistra, tallone e scarti a destra, coperchio in alto, gioielli tra il coperchio e la cassa anziché al centro di questa."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile della cassa da una carta (8 in tutto) e 5 posti del coperchio, una carta ciascuno.\n- Carte coperte: i gioielli.\n- Tallone: 78 carte coperte.\n- Altre zone: 13 gioielli; tre pile di scarti, posto per la carta pescata e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila della cassa, le carte del coperchio, la carta pescata e la cima degli scarti.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulla cassa in discesa per seme; la carta pescata può andare in una delle tre pile di scarti.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: il coperchio si riempie subito con un gioiello, la cassa subito dal tallone; finiti i gioielli o il tallone, ci va qualsiasi carta.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la carta pescata si può scartare anche quando ha un altro posto.\n- Regole non applicate: l'obbligo di scartare la carta pescata solo quando non può andare altrove.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile della cassa da una carta (8 in tutto) e 5 posti del coperchio, una carta ciascuno.\n- Carte coperte: i gioielli.\n- Tallone: 78 carte coperte.\n- Altre zone: 13 gioielli; tre pile di scarti, posto per la carta pescata e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila della cassa, le carte del coperchio, la carta pescata e la cima degli scarti.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulla cassa in discesa per seme; la carta pescata può andare in una delle tre pile di scarti.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: il coperchio si riempie subito con un gioiello, la cassa subito dal tallone; finiti i gioielli o il tallone, ci va qualsiasi carta.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la carta pescata si può scartare anche quando ha un altro posto.\n- Regole non applicate: l'obbligo di scartare la carta pescata solo quando non può andare altrove.", "fonte": "https://en.wikipedia.org/wiki/Casket_%28solitaire%29", "regole_non_esprimibili": ["Obbligo di scartare la carta pescata solo quando non ha un posto nella cassa o nel coperchio (qui lo scarto è sempre permesso)."], "titolo": "Casket (Lo scrigno)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Sulla cassa si sposta una carta alla volta: la pagina non parla di sequenze.", "modifiche": [["m", "cassa_cassa", {"da": "sequenza(zona)"}]], "frasi": [["Sulla cassa si sposta una carta alla volta: la pagina non parla di sequenze.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}, {"assunzione": "Le carte sulle basi non tornano in gioco.", "modifiche": [["cp", "cassa_cassa", "riporta_basi_a", {"da": "base_del_seme(zona)", "da_zona": "basi_a", "effetto": "nessuno"}], ["cp", "riporta_basi_a", "riporta_basi_b", {"da": "base_del_seme(zona)", "da_zona": "basi_b", "effetto": "nessuno"}]], "frasi": [["Le carte sulle basi non tornano in gioco.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "La pagina dice che, finiti i gioielli, qualsiasi carta può riempire il coperchio: vale per la carta pescata, le cime degli scarti e le cime della cassa. Il riempimento è facoltativo.", "modifiche": [["q", "pozzo_coperchio", "obbligatoria"], ["q", "pescata_coperchio", "obbligatoria"], ["q", "cassa_coperchio", "obbligatoria"]], "frasi": [["La pagina dice che, finiti i gioielli, qualsiasi carta può riempire il coperchio: vale per la carta pescata, le cime degli scarti e le cime della cassa. Il riempimento è facoltativo.", "Risposta «No»: riempire il coperchio è obbligatorio."]]}, {"assunzione": "La pagina dice che il mazzo riempie da solo i vuoti della cassa: il riempimento è immediato e obbligatorio. Finito il tallone, una pila vuota accetta qualsiasi carta (la pagina non lo dice).", "modifiche": [["m", "tallone_cassa", {"effetto": "nessuno"}]], "frasi": [["La pagina dice che il mazzo riempie da solo i vuoti della cassa: il riempimento è immediato e obbligatorio. Finito il tallone, una pila vuota accetta qualsiasi carta (la pagina non lo dice).", "Risposta «No»: riempire i vuoti della cassa è facoltativo."]]}, {"assunzione": "La pagina dice che la carta pescata va negli scarti se non ha un posto nella cassa o nel coperchio: qui il giocatore può scartarla anche se un posto c'è.", "modifiche": [["q", "pescata_scarto", "ripiego"]], "frasi": [["La pagina dice che la carta pescata va negli scarti se non ha un posto nella cassa o nel coperchio: qui il giocatore può scartarla anche se un posto c'è.", "Risposta «No»: la pescata si scarta solo se non ha un posto."]]}], "note": ["La disposizione sul tavolo è adattata: basi a sinistra, tallone e scarti a destra, coperchio in alto, gioielli tra il coperchio e la cassa anziché al centro di questa.", "La pagina non dice quante carte ricevono la cassa e il coperchio: una carta scoperta in ciascuna delle 8 pile e dei 5 posti, quindi 78 carte nel tallone.", "Le 8 basi sono due gruppi da 4, uno per seme, tutte inizialmente vuote."]}, "builder_originale": null, "designer": [{"h": 356, "label": "Basi (prima serie)", "nome": "basi_a", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 12, "y": 12}, {"h": 356, "label": "Basi (seconda serie)", "nome": "basi_b", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 41, "y": 12}, {"h": 71, "label": "Coperchio", "nome": "coperchio", "props": {"n": 5, "tipo_zona": "griglia"}, "tipo": "riga", "w": 153, "x": 83, "y": 12}, {"h": 64, "label": "Gioielli", "nome": "gioielli", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 145, "y": 93}, {"h": 195, "label": "Cassa", "nome": "cassa", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 153, "x": 83, "y": 172}, {"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 248, "y": 12}, {"h": 71, "label": "Carta pescata", "nome": "pescata", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 278, "y": 12}, {"h": 256, "label": "Scarti", "nome": "pozzi", "props": {"n": 3, "tipo_zona": "colonne"}, "tipo": "riga", "w": 62, "x": 245, "y": 111}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "cassa"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "coperchio"}, {"carte": 13, "coperte": "tutte", "schema": "n_carte", "zona": "gioielli"}, {"carte": 78, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 pile della cassa da una carta (8 in tutto) e 5 posti del coperchio, una carta ciascuno.\n- Carte coperte: i gioielli.\n- Tallone: 78 carte coperte.\n- Altre zone: 13 gioielli; tre pile di scarti, posto per la carta pescata e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila della cassa, le carte del coperchio, la carta pescata e la cima degli scarti.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulla cassa in discesa per seme; la carta pescata può andare in una delle tre pile di scarti.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: il coperchio si riempie subito con un gioiello, la cassa subito dal tallone; finiti i gioielli o il tallone, ci va qualsiasi carta.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la carta pescata si può scartare anche quando ha un altro posto.\n- Regole non applicate: l'obbligo di scartare la carta pescata solo quando non può andare altrove.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Casket_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "coperchio", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "gioielli", "effetto": "obbligatoria", "nome": "gioiello_coperchio", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "cassa", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "tallone_cassa", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "coperchio", "effetto": "nessuno", "nome": "coperchio_base_a", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "coperchio", "effetto": "nessuno", "nome": "coperchio_base_b", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "cassa", "effetto": "nessuno", "nome": "cassa_base_a", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "cassa", "effetto": "nessuno", "nome": "cassa_base_b", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_base_a", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_base_b", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_base_a", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_base_b", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "cassa", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "coperchio", "effetto": "nessuno", "nome": "coperchio_cassa", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "cassa", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_cassa", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "cassa", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_cassa", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "cassa", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "cassa", "effetto": "nessuno", "nome": "cassa_cassa", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "coperchio", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_coperchio", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "coperchio", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_coperchio", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "coperchio", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "cassa", "effetto": "nessuno", "nome": "cassa_coperchio", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "pozzi", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_scarto", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "pescata", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi (prima serie)", "nome": "basi_a", "tipo": "basi_seme"}, {"etichetta": "Basi (seconda serie)", "nome": "basi_b", "tipo": "basi_seme"}, {"etichetta": "Coperchio", "n": 5, "nome": "coperchio", "tipo": "griglia"}, {"etichetta": "Gioielli", "nome": "gioielli", "tipo": "pila_coperta"}, {"etichetta": "Cassa", "n": 8, "nome": "cassa", "tipo": "colonne"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta pescata", "nome": "pescata", "tipo": "pila"}, {"etichetta": "Scarti", "n": 3, "nome": "pozzi", "tipo": "colonne"}]}
