from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c']  # semi delle carte del mazzo
N_MAZZI = 4  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Last_Chance_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 7 pile di scarto, vuote.\n"
        "- Carte coperte: tutto il mazzo.\n"
        "- Tallone: tutto il mazzo.\n"
        "- Altre zone: posto per la carta girata, posto di riserva e 4 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta girata, la carta di riserva e la cima di ogni pila di scarto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n"
        "- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi o nella riserva; pile e riserva danno carte solo alle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una pila di scarto o nella riserva vuota va la carta girata.\n"
        "- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: la riserva tiene una carta sola, ma si può riusare; i semi non contano, quindi il programma usa solo carte di cuori.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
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
                "nome": "pescata",
                "tipo": "pila",
                "etichetta": "Carta girata"
            },
            {
                "nome": "riserva",
                "tipo": "pila",
                "etichetta": "Riserva"
            },
            {
                "nome": "base1",
                "tipo": "basi_seme",
                "etichetta": "Base 1"
            },
            {
                "nome": "base2",
                "tipo": "basi_seme",
                "etichetta": "Base 2"
            },
            {
                "nome": "base3",
                "tipo": "basi_seme",
                "etichetta": "Base 3"
            },
            {
                "nome": "base4",
                "tipo": "basi_seme",
                "etichetta": "Base 4"
            },
            {
                "nome": "pozzi",
                "tipo": "colonne",
                "etichetta": "Pile di scarto",
                "n": 7
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Last_Chance_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class LastChanceWiz:
    """Logica di una singola partita a S_Last_Chance_wiz."""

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
        self.tallone: list = []  # pila singola
        self.pescata: list = []  # pila singola
        self.riserva: list = []  # pila singola
        self.base1: dict = {s: [] for s in semi}  # basi per seme
        self.base2: dict = {s: [] for s in semi}  # basi per seme
        self.base3: dict = {s: [] for s in semi}  # basi per seme
        self.base4: dict = {s: [] for s in semi}  # basi per seme
        self.pozzi: list = [[] for _ in range(7)]  # 7 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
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
                    "type": "s_last_chance_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pescata": list(getattr(self, "pescata", [])),
                        "riserva": list(getattr(self, "riserva", [])),
                        "base1": {s: list(v) for s, v in getattr(self, "base1", {}).items()},
                        "base2": {s: list(v) for s, v in getattr(self, "base2", {}).items()},
                        "base3": {s: list(v) for s, v in getattr(self, "base3", {}).items()},
                        "base4": {s: list(v) for s, v in getattr(self, "base4", {}).items()},
                        "pozzi": [list(c) for c in getattr(self, "pozzi", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA pescata_base1        cima(zona)(pescata) -> base_del_seme(zona)(base1)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pescata_base2        cima(zona)(pescata) -> base_del_seme(zona)(base2)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pescata_base3        cima(zona)(pescata) -> base_del_seme(zona)(base3)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pescata_base4        cima(zona)(pescata) -> base_del_seme(zona)(base4)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzi_base1          ogni_pila(zona)(pozzi) -> base_del_seme(zona)(base1)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzi_base2          ogni_pila(zona)(pozzi) -> base_del_seme(zona)(base2)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzi_base3          ogni_pila(zona)(pozzi) -> base_del_seme(zona)(base3)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzi_base4          ogni_pila(zona)(pozzi) -> base_del_seme(zona)(base4)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riserva_base1        cima(zona)(riserva) -> base_del_seme(zona)(base1)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riserva_base2        cima(zona)(riserva) -> base_del_seme(zona)(base2)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riserva_base3        cima(zona)(riserva) -> base_del_seme(zona)(base3)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riserva_base4        cima(zona)(riserva) -> base_del_seme(zona)(base4)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pescata_pozzi        cima(zona)(pescata) -> ogni_pila(zona)(pozzi)  SE sempre  EFF nessuno
    # MOSSA pescata_riserva      cima(zona)(pescata) -> cima(zona)(riserva)  SE zona_vuota  EFF nessuno
    # MOSSA gira                 cima(zona)(tallone) -> cima(zona)(pescata)  SE zona_vuota  EFF nessuno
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

    def _mosse_pescata_base1(self, stato) -> list:
        """Mosse legali: pescata_base1 - cima(zona)(pescata) -> base_del_seme(zona)(base1) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pescata_base1', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_base1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base1[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_base2(self, stato) -> list:
        """Mosse legali: pescata_base2 - cima(zona)(pescata) -> base_del_seme(zona)(base2) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pescata_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base2[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_base3(self, stato) -> list:
        """Mosse legali: pescata_base3 - cima(zona)(pescata) -> base_del_seme(zona)(base3) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pescata_base3', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_base3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base3[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_base4(self, stato) -> list:
        """Mosse legali: pescata_base4 - cima(zona)(pescata) -> base_del_seme(zona)(base4) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pescata_base4', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_base4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base4[_i_a].extend(_carte)
        return stato

    def _mosse_pozzi_base1(self, stato) -> list:
        """Mosse legali: pozzi_base1 - ogni_pila(zona)(pozzi) -> base_del_seme(zona)(base1) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzi_base1', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzi_base1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base1[_i_a].extend(_carte)
        return stato

    def _mosse_pozzi_base2(self, stato) -> list:
        """Mosse legali: pozzi_base2 - ogni_pila(zona)(pozzi) -> base_del_seme(zona)(base2) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzi_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzi_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base2[_i_a].extend(_carte)
        return stato

    def _mosse_pozzi_base3(self, stato) -> list:
        """Mosse legali: pozzi_base3 - ogni_pila(zona)(pozzi) -> base_del_seme(zona)(base3) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzi_base3', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzi_base3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base3[_i_a].extend(_carte)
        return stato

    def _mosse_pozzi_base4(self, stato) -> list:
        """Mosse legali: pozzi_base4 - ogni_pila(zona)(pozzi) -> base_del_seme(zona)(base4) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzi_base4', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzi_base4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base4[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base1(self, stato) -> list:
        """Mosse legali: riserva_base1 - cima(zona)(riserva) -> base_del_seme(zona)(base1) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riserva_base1', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base1[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base2(self, stato) -> list:
        """Mosse legali: riserva_base2 - cima(zona)(riserva) -> base_del_seme(zona)(base2) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riserva_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base2[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base3(self, stato) -> list:
        """Mosse legali: riserva_base3 - cima(zona)(riserva) -> base_del_seme(zona)(base3) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riserva_base3', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base3[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base4(self, stato) -> list:
        """Mosse legali: riserva_base4 - cima(zona)(riserva) -> base_del_seme(zona)(base4) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riserva_base4', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base4[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_pozzi(self, stato) -> list:
        """Mosse legali: pescata_pozzi - cima(zona)(pescata) -> ogni_pila(zona)(pozzi) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pozzi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('pescata_pozzi', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_pozzi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pozzi[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_riserva(self, stato) -> list:
        """Mosse legali: pescata_riserva - cima(zona)(pescata) -> cima(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.riserva)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pescata_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva.extend(_carte)
        return stato

    def _mosse_gira(self, stato) -> list:
        """Mosse legali: gira - cima(zona)(tallone) -> cima(zona)(pescata) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pescata)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('gira', _i_da, _k, _i_a))
        return mosse

    def _applica_gira(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pescata.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_pescata_base1(stato)
        mosse += self._mosse_pescata_base2(stato)
        mosse += self._mosse_pescata_base3(stato)
        mosse += self._mosse_pescata_base4(stato)
        mosse += self._mosse_pozzi_base1(stato)
        mosse += self._mosse_pozzi_base2(stato)
        mosse += self._mosse_pozzi_base3(stato)
        mosse += self._mosse_pozzi_base4(stato)
        mosse += self._mosse_riserva_base1(stato)
        mosse += self._mosse_riserva_base2(stato)
        mosse += self._mosse_riserva_base3(stato)
        mosse += self._mosse_riserva_base4(stato)
        mosse += self._mosse_pescata_pozzi(stato)
        mosse += self._mosse_pescata_riserva(stato)
        mosse += self._mosse_gira(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'pescata_base1':
            stato = self._applica_pescata_base1(stato, mossa)
        elif tipo == 'pescata_base2':
            stato = self._applica_pescata_base2(stato, mossa)
        elif tipo == 'pescata_base3':
            stato = self._applica_pescata_base3(stato, mossa)
        elif tipo == 'pescata_base4':
            stato = self._applica_pescata_base4(stato, mossa)
        elif tipo == 'pozzi_base1':
            stato = self._applica_pozzi_base1(stato, mossa)
        elif tipo == 'pozzi_base2':
            stato = self._applica_pozzi_base2(stato, mossa)
        elif tipo == 'pozzi_base3':
            stato = self._applica_pozzi_base3(stato, mossa)
        elif tipo == 'pozzi_base4':
            stato = self._applica_pozzi_base4(stato, mossa)
        elif tipo == 'riserva_base1':
            stato = self._applica_riserva_base1(stato, mossa)
        elif tipo == 'riserva_base2':
            stato = self._applica_riserva_base2(stato, mossa)
        elif tipo == 'riserva_base3':
            stato = self._applica_riserva_base3(stato, mossa)
        elif tipo == 'riserva_base4':
            stato = self._applica_riserva_base4(stato, mossa)
        elif tipo == 'pescata_pozzi':
            stato = self._applica_pescata_pozzi(stato, mossa)
        elif tipo == 'pescata_riserva':
            stato = self._applica_pescata_riserva(stato, mossa)
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pescata': list(self.pescata),
            'riserva': list(self.riserva),
            'base1': {_s: list(_p) for _s, _p in self.base1.items()},
            'base2': {_s: list(_p) for _s, _p in self.base2.items()},
            'base3': {_s: list(_p) for _s, _p in self.base3.items()},
            'base4': {_s: list(_p) for _s, _p in self.base4.items()},
            'pozzi': [list(_p) for _p in self.pozzi],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pescata = list(salvato['pescata'])
        self.riserva = list(salvato['riserva'])
        self.base1 = {_s: list(_p) for _s, _p in salvato['base1'].items()}
        self.base2 = {_s: list(_p) for _s, _p in salvato['base2'].items()}
        self.base3 = {_s: list(_p) for _s, _p in salvato['base3'].items()}
        self.base4 = {_s: list(_p) for _s, _p in salvato['base4'].items()}
        self.pozzi = [list(_p) for _p in salvato['pozzi']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pescata), tuple(self.riserva), tuple(tuple(_p) for _p in self.base1.values()), tuple(tuple(_p) for _p in self.base2.values()), tuple(tuple(_p) for _p in self.base3.values()), tuple(tuple(_p) for _p in self.base4.values()), tuple(map(tuple, self.pozzi)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.base1.values()) + sum(len(p) for p in self.base2.values()) + sum(len(p) for p in self.base3.values()) + sum(len(p) for p in self.base4.values()))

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

    engine = GameEngine(game_class=LastChanceWiz, semi=SEMI_USATI, valori=valori)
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
    """Builder layout per S_Last_Chance_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.68)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)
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
    _pescata_x0 = margin_x + int((56 - BB_X) * _sx)
    _pescata_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pescata_w, _pescata_h = int(40 * _sc), int(78 * _sc)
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

    # ── riserva (pila) ──
    _riserva_x0 = margin_x + int((104 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(40 * _sc), int(78 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 5, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 5, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_top = _riserva_lst[-1] if _riserva_lst else None
    nodi.append({
        "carta":      _riserva_top,
        "x":          _riserva_x0,
        "y":          _riserva_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _riserva_top is None,
        "depth":      len(_riserva_lst),
        "carte":      len(_riserva_lst),   # numero di carte (opzione del tavolo)
    })

    # ── base1 (basi_seme) ──
    _base1_x0 = margin_x + int((148 - BB_X) * _sx)
    _base1_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base1_w, _base1_h = int(40 * _sc), int(78 * _sc)
    _base1_dx, _base1_dy = max(_base1_w // 4, CARD_W + 4), 0
    _base1_nc, _base1_dr = 4, 0   # una sola fila
    base1_raw = data.get("base1", {})
    _base1_nc, _base1_dr, _base1_dx = 1, CARD_H + 6, 0
    _semi_ord_base1 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_base1):
        _p = base1_raw.get(_s, []) if isinstance(base1_raw, dict) \
            else (base1_raw[_i] if _i < len(base1_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _base1_x0 + (_i % _base1_nc) * _base1_dx,
            "y":          _base1_y0 + (_i // _base1_nc) * _base1_dr + _i * _base1_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── base2 (basi_seme) ──
    _base2_x0 = margin_x + int((189 - BB_X) * _sx)
    _base2_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base2_w, _base2_h = int(40 * _sc), int(78 * _sc)
    _base2_dx, _base2_dy = max(_base2_w // 4, CARD_W + 4), 0
    _base2_nc, _base2_dr = 4, 0   # una sola fila
    base2_raw = data.get("base2", {})
    _base2_nc, _base2_dr, _base2_dx = 1, CARD_H + 6, 0
    _semi_ord_base2 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_base2):
        _p = base2_raw.get(_s, []) if isinstance(base2_raw, dict) \
            else (base2_raw[_i] if _i < len(base2_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _base2_x0 + (_i % _base2_nc) * _base2_dx,
            "y":          _base2_y0 + (_i // _base2_nc) * _base2_dr + _i * _base2_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── base3 (basi_seme) ──
    _base3_x0 = margin_x + int((231 - BB_X) * _sx)
    _base3_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base3_w, _base3_h = int(40 * _sc), int(78 * _sc)
    _base3_dx, _base3_dy = max(_base3_w // 4, CARD_W + 4), 0
    _base3_nc, _base3_dr = 4, 0   # una sola fila
    base3_raw = data.get("base3", {})
    _base3_nc, _base3_dr, _base3_dx = 1, CARD_H + 6, 0
    _semi_ord_base3 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_base3):
        _p = base3_raw.get(_s, []) if isinstance(base3_raw, dict) \
            else (base3_raw[_i] if _i < len(base3_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _base3_x0 + (_i % _base3_nc) * _base3_dx,
            "y":          _base3_y0 + (_i // _base3_nc) * _base3_dr + _i * _base3_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── base4 (basi_seme) ──
    _base4_x0 = margin_x + int((272 - BB_X) * _sx)
    _base4_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base4_w, _base4_h = int(40 * _sc), int(78 * _sc)
    _base4_dx, _base4_dy = max(_base4_w // 4, CARD_W + 4), 0
    _base4_nc, _base4_dr = 4, 0   # una sola fila
    base4_raw = data.get("base4", {})
    _base4_nc, _base4_dr, _base4_dx = 1, CARD_H + 6, 0
    _semi_ord_base4 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_base4):
        _p = base4_raw.get(_s, []) if isinstance(base4_raw, dict) \
            else (base4_raw[_i] if _i < len(base4_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _base4_x0 + (_i % _base4_nc) * _base4_dx,
            "y":          _base4_y0 + (_i // _base4_nc) * _base4_dr + _i * _base4_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── pozzi (colonne) ──
    _pozzi_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzi_y0 = margin_y + int((118 - BB_Y) * _sy)
    _pozzi_w, _pozzi_h = int(296 * _sc), int(249 * _sc)
    _pozzi_dx, _pozzi_dy = max(_pozzi_w // 7, CARD_W + 4), 0
    _pozzi_nc, _pozzi_dr = 7, 0   # una sola fila
    pozzi_raw = data.get("pozzi", [])
    _pozzi_lst = pozzi_raw if isinstance(pozzi_raw, list) else []
    _pozzi_cop = data.get("pozzi_coperte", [0] * len(_pozzi_lst))
    _pozzi_sot = data.get("pozzi_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(7):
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice solo che Last Chance è una variante più facile di Sir Tommy, con 7 pile sul tavolo e una riserva: tutte le altre regole sono quelle di Sir Tommy.", "La riserva tiene una sola carta alla volta, presa tra quelle appena girate; la pagina non ne dice la capienza né l'uso.", "La carta della riserva può andare solo sulle basi, non sulle 7 pile.", "La riserva si può riutilizzare ogni volta che si libera.", "La riserva parte vuota: nessuna carta viene distribuita all'inizio.", "Le 7 pile si comportano come i pozzi di Sir Tommy: accettano qualsiasi carta girata, anche se vuote, e le carte non passano da una pila all'altra.", "Il tallone si usa una volta sola, senza ridistribuzioni.", "Le basi salgono dall'Asso al Re senza badare al seme: per questo il mazzo è simulato con 4 serie di un solo seme.", "Portare una carta sulle basi non è obbligatorio."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 7 pile di scarto, vuote.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: posto per la carta girata, posto di riserva e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata, la carta di riserva e la cima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi o nella riserva; pile e riserva danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila di scarto o nella riserva vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la riserva tiene una carta sola, ma si può riusare; i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 7 pile di scarto, vuote.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: posto per la carta girata, posto di riserva e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata, la carta di riserva e la cima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi o nella riserva; pile e riserva danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila di scarto o nella riserva vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la riserva tiene una carta sola, ma si può riusare; i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Sir_Tommy", "regole_non_esprimibili": [], "titolo": "Last Chance", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La carta della riserva può andare solo sulle basi, non sulle 7 pile.", "modifiche": [["cp", "pescata_pozzi", "pescata_pozzi_riserva_pozzi", {"da_zona": "riserva"}]], "frasi": [["La carta della riserva può andare solo sulle basi, non sulle 7 pile.", "Risposta «No»: la carta della riserva può andare anche sulle pile."]]}], "note": ["Le basi salgono dall'Asso al Re senza badare al seme: per questo il mazzo è simulato con 4 serie di un solo seme."]}, "builder_originale": {"codice": "def build_s_last_chance_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Last_Chance_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 355\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.76), max(_sc, 0.68)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pescata (pila) ──\n    _pescata_x0 = margin_x + int((47 - BB_X) * _sx)\n    _pescata_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _pescata_w, _pescata_h = int(40 * _sc), int(78 * _sc)\n    _pescata_dx, _pescata_dy = max(_pescata_w // 5, CARD_W + 4), 0\n    _pescata_nc, _pescata_dr = 5, 0   # una sola fila\n    pescata_raw = data.get(\"pescata\", [])\n    _pescata_lst = pescata_raw if isinstance(pescata_raw, list) else []\n    _pescata_top = _pescata_lst[-1] if _pescata_lst else None\n    nodi.append({\n        \"carta\":      _pescata_top,\n        \"x\":          _pescata_x0,\n        \"y\":          _pescata_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pescata_top is None,\n        \"depth\":      len(_pescata_lst),\n        \"carte\":      len(_pescata_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── riserva (pila) ──\n    _riserva_x0 = margin_x + int((94 - BB_X) * _sx)\n    _riserva_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _riserva_w, _riserva_h = int(40 * _sc), int(78 * _sc)\n    _riserva_dx, _riserva_dy = max(_riserva_w // 5, CARD_W + 4), 0\n    _riserva_nc, _riserva_dr = 5, 0   # una sola fila\n    riserva_raw = data.get(\"riserva\", [])\n    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []\n    _riserva_top = _riserva_lst[-1] if _riserva_lst else None\n    nodi.append({\n        \"carta\":      _riserva_top,\n        \"x\":          _riserva_x0,\n        \"y\":          _riserva_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _riserva_top is None,\n        \"depth\":      len(_riserva_lst),\n        \"carte\":      len(_riserva_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── base1 (basi_seme) ──\n    _base1_x0 = margin_x + int((148 - BB_X) * _sx)\n    _base1_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _base1_w, _base1_h = int(40 * _sc), int(78 * _sc)\n    _base1_dx, _base1_dy = max(_base1_w // 4, CARD_W + 4), 0\n    _base1_nc, _base1_dr = 4, 0   # una sola fila\n    base1_raw = data.get(\"base1\", {})\n    _semi_ord_base1 = list(base1_raw) if isinstance(base1_raw, dict) and base1_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_base1):\n        _p = base1_raw.get(_s, []) if isinstance(base1_raw, dict) \\\n            else (base1_raw[_i] if _i < len(base1_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _base1_x0 + (_i % _base1_nc) * _base1_dx,\n            \"y\":          _base1_y0 + (_i // _base1_nc) * _base1_dr + _i * _base1_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── base2 (basi_seme) ──\n    _base2_x0 = margin_x + int((189 - BB_X) * _sx)\n    _base2_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _base2_w, _base2_h = int(40 * _sc), int(78 * _sc)\n    _base2_dx, _base2_dy = max(_base2_w // 4, CARD_W + 4), 0\n    _base2_nc, _base2_dr = 4, 0   # una sola fila\n    base2_raw = data.get(\"base2\", {})\n    _semi_ord_base2 = list(base2_raw) if isinstance(base2_raw, dict) and base2_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_base2):\n        _p = base2_raw.get(_s, []) if isinstance(base2_raw, dict) \\\n            else (base2_raw[_i] if _i < len(base2_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _base2_x0 + (_i % _base2_nc) * _base2_dx,\n            \"y\":          _base2_y0 + (_i // _base2_nc) * _base2_dr + _i * _base2_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── base3 (basi_seme) ──\n    _base3_x0 = margin_x + int((231 - BB_X) * _sx)\n    _base3_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _base3_w, _base3_h = int(40 * _sc), int(78 * _sc)\n    _base3_dx, _base3_dy = max(_base3_w // 4, CARD_W + 4), 0\n    _base3_nc, _base3_dr = 4, 0   # una sola fila\n    base3_raw = data.get(\"base3\", {})\n    _semi_ord_base3 = list(base3_raw) if isinstance(base3_raw, dict) and base3_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_base3):\n        _p = base3_raw.get(_s, []) if isinstance(base3_raw, dict) \\\n            else (base3_raw[_i] if _i < len(base3_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _base3_x0 + (_i % _base3_nc) * _base3_dx,\n            \"y\":          _base3_y0 + (_i // _base3_nc) * _base3_dr + _i * _base3_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── base4 (basi_seme) ──\n    _base4_x0 = margin_x + int((272 - BB_X) * _sx)\n    _base4_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _base4_w, _base4_h = int(40 * _sc), int(78 * _sc)\n    _base4_dx, _base4_dy = max(_base4_w // 4, CARD_W + 4), 0\n    _base4_nc, _base4_dr = 4, 0   # una sola fila\n    base4_raw = data.get(\"base4\", {})\n    _semi_ord_base4 = list(base4_raw) if isinstance(base4_raw, dict) and base4_raw else [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_base4):\n        _p = base4_raw.get(_s, []) if isinstance(base4_raw, dict) \\\n            else (base4_raw[_i] if _i < len(base4_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _base4_x0 + (_i % _base4_nc) * _base4_dx,\n            \"y\":          _base4_y0 + (_i // _base4_nc) * _base4_dr + _i * _base4_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── pozzi (colonne) ──\n    _pozzi_x0 = margin_x + int((12 - BB_X) * _sx)\n    _pozzi_y0 = margin_y + int((118 - BB_Y) * _sy)\n    _pozzi_w, _pozzi_h = int(296 * _sc), int(249 * _sc)\n    _pozzi_dx, _pozzi_dy = max(_pozzi_w // 7, CARD_W + 4), 0\n    _pozzi_nc, _pozzi_dr = 7, 0   # una sola fila\n    pozzi_raw = data.get(\"pozzi\", [])\n    _pozzi_lst = pozzi_raw if isinstance(pozzi_raw, list) else []\n    _pozzi_cop = data.get(\"pozzi_coperte\", [0] * len(_pozzi_lst))\n    _pozzi_sot = data.get(\"pozzi_scoperte_sotto\", [])   # scoperte posate sotto le coperte\n    for _ci in range(7):\n        _col = _pozzi_lst[_ci] if _ci < len(_pozzi_lst) else []\n        _nc  = _pozzi_cop[_ci] if _ci < len(_pozzi_cop) else 0\n        _ns  = _pozzi_sot[_ci] if _ci < len(_pozzi_sot) else 0\n        _x   = _pozzi_x0 + (_ci % _pozzi_nc) * _pozzi_dx\n        if not _col:\n            nodi.append({\"carta\": None, \"x\": _x, \"y\": _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr, \"visibile\": True,\n                         \"cliccabile\": False, \"vuoto\": True, \"depth\": 0})\n        _y = _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr\n        for _k, _carta in enumerate(_col):\n            _coperta = _ns <= _k < _nc\n            nodi.append({\n                \"carta\":      \"##\" if _coperta else _carta,\n                \"x\":          _x,\n                \"y\":          _y,\n                \"visibile\":   True,\n                \"cliccabile\": True,\n                \"vuoto\":      False,\n                \"depth\":      _k,\n                \"carte\":      len(_col) if _k == len(_col) - 1 else 0,\n            })\n            _y += 8 if _coperta else 40   # il valore della carta resta leggibile\n\n    return nodi", "nome": "build_s_last_chance_wiz"}, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 78, "label": "Carta girata", "nome": "pescata", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 56, "y": 12}, {"h": 78, "label": "Riserva", "nome": "riserva", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 104, "y": 12}, {"h": 78, "label": "Base 1", "nome": "base1", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 148, "y": 12}, {"h": 78, "label": "Base 2", "nome": "base2", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 189, "y": 12}, {"h": 78, "label": "Base 3", "nome": "base3", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 231, "y": 12}, {"h": 78, "label": "Base 4", "nome": "base4", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 272, "y": 12}, {"h": 249, "label": "Pile di scarto", "nome": "pozzi", "props": {"n": 7, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 118}], "distrib": [{"carte": 52, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 7 pile di scarto, vuote.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: posto per la carta girata, posto di riserva e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata, la carta di riserva e la cima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi o nella riserva; pile e riserva danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila di scarto o nella riserva vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la riserva tiene una carta sola, ma si può riusare; i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 4, "nome": "S_Last_Chance_wiz", "risultato": "carte_rimaste", "semi": "c", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "base1", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_base1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base2", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_base2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base3", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_base3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base4", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_base4", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base1", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzi_base1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base2", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzi_base2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base3", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzi_base3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base4", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzi_base4", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base1", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base1", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base2", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base2", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base3", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base3", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base4", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base4", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "pozzi", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_pozzi", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_riserva", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "pescata", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta girata", "nome": "pescata", "tipo": "pila"}, {"etichetta": "Riserva", "nome": "riserva", "tipo": "pila"}, {"etichetta": "Base 1", "nome": "base1", "tipo": "basi_seme"}, {"etichetta": "Base 2", "nome": "base2", "tipo": "basi_seme"}, {"etichetta": "Base 3", "nome": "base3", "tipo": "basi_seme"}, {"etichetta": "Base 4", "nome": "base4", "tipo": "basi_seme"}, {"etichetta": "Pile di scarto", "n": 7, "nome": "pozzi", "tipo": "colonne"}]}
