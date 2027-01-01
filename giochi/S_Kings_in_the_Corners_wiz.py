from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Kings_in_the_Corners_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 16 posti in quadrato 4×4, vuoti.\n"
        "- Carte coperte: tutto il mazzo.\n"
        "- Tallone: tutto il mazzo.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta girata; a quadrato pieno, le carte dall'Asso al 10.\n"
        "- Eliminazioni: a quadrato pieno, i 10 da soli e due carte che insieme fanno 10.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta girata va in un posto vuoto; poi non si muove più.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: i Re vanno solo negli angoli, le Donne solo nei due posti centrali della prima e dell'ultima fila, i Fanti solo nei due posti centrali dei lati; le altre carte dove si vuole.\n"
        "- Uso del tallone: si gira una carta alla volta, solo se c'è un posto adatto.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: il tallone è finito, quindi tutte le figure sono al loro posto.\n"
        "- Sconfitta: la carta girata non ha un posto adatto, oppure il quadrato è pieno e non si elimina niente.\n"
        "- Risultato: carte rimaste nel tallone (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: riempito il quadrato si può eliminare più di una volta prima di riprendere a girare.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste nel tallone", "Frequenza")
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
                "nome": "angoli",
                "tipo": "griglia",
                "etichetta": "Angoli (Re)",
                "n": 4
            },
            {
                "nome": "regine",
                "tipo": "griglia",
                "etichetta": "Alto e basso (Donne)",
                "n": 4
            },
            {
                "nome": "fanti",
                "tipo": "griglia",
                "etichetta": "Lati (Fanti)",
                "n": 4
            },
            {
                "nome": "centro",
                "tipo": "griglia",
                "etichetta": "Centro",
                "n": 4
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Kings_in_the_Corners_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class KingsInTheCornersWiz:
    """Logica di una singola partita a S_Kings_in_the_Corners_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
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
        self.angoli: list = [[] for _ in range(4)]  # 4 pile
        self.regine: list = [[] for _ in range(4)]  # 4 pile
        self.fanti: list = [[] for _ in range(4)]  # 4 pile
        self.centro: list = [[] for _ in range(4)]  # 4 pile
        self._serie = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._uscite: list = []  # carte uscite dal gioco (eliminate)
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
                    "type": "s_kings_in_the_corners_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "angoli": [list(c) for c in getattr(self, "angoli", [])],
                        "regine": [list(c) for c in getattr(self, "regine", [])],
                        "fanti": [list(c) for c in getattr(self, "fanti", [])],
                        "centro": [list(c) for c in getattr(self, "centro", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA re_angolo            cima(zona)(tallone) -> ogni_pila(zona)(angoli)  SE valori_elenco e zona_vuota  PAR K  EFF nessuno
    # MOSSA donna_posto          cima(zona)(tallone) -> ogni_pila(zona)(regine)  SE valori_elenco e zona_vuota  PAR Q  EFF nessuno
    # MOSSA fante_posto          cima(zona)(tallone) -> ogni_pila(zona)(fanti)  SE valori_elenco e zona_vuota  PAR J  EFF nessuno
    # MOSSA numero_centro        cima(zona)(tallone) -> ogni_pila(zona)(centro)  SE valori_elenco e zona_vuota  PAR 1,2,3,4,5,6,7,8,9,10  EFF nessuno
    # MOSSA numero_angoli        cima(zona)(tallone) -> ogni_pila(zona)(angoli)  SE valori_elenco e zona_vuota  PAR 1,2,3,4,5,6,7,8,9,10  EFF nessuno
    # MOSSA numero_regine        cima(zona)(tallone) -> ogni_pila(zona)(regine)  SE valori_elenco e zona_vuota  PAR 1,2,3,4,5,6,7,8,9,10  EFF nessuno
    # MOSSA numero_fanti         cima(zona)(tallone) -> ogni_pila(zona)(fanti)  SE valori_elenco e zona_vuota  PAR 1,2,3,4,5,6,7,8,9,10  EFF nessuno
    # MOSSA dieci_centro         ogni_pila(zona)(centro) -> fuori_gioco()  SE valori_elenco  PAR 10  EFF nessuno
    # MOSSA dieci_angoli         ogni_pila(zona)(angoli) -> fuori_gioco()  SE valori_elenco  PAR 10  EFF nessuno
    # MOSSA dieci_regine         ogni_pila(zona)(regine) -> fuori_gioco()  SE valori_elenco  PAR 10  EFF nessuno
    # MOSSA dieci_fanti          ogni_pila(zona)(fanti) -> fuori_gioco()  SE valori_elenco  PAR 10  EFF nessuno
    # MOSSA coppia_dieci         coppia(zona)(angoli,regine,fanti,centro) -> fuori_gioco()  SE somma_target  PAR 10  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se zona_vuota(tallone)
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

    def _mosse_re_angolo(self, stato) -> list:
        """Mosse legali: re_angolo - cima(zona)(tallone) -> ogni_pila(zona)(angoli) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.angoli))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('K',)) and (_a_carta is None):
                    mosse.append(('re_angolo', _i_da, _k, _i_a))
        return mosse

    def _applica_re_angolo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.angoli[_i_a].extend(_carte)
        return stato

    def _mosse_donna_posto(self, stato) -> list:
        """Mosse legali: donna_posto - cima(zona)(tallone) -> ogni_pila(zona)(regine) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.regine))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('Q',)) and (_a_carta is None):
                    mosse.append(('donna_posto', _i_da, _k, _i_a))
        return mosse

    def _applica_donna_posto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.regine[_i_a].extend(_carte)
        return stato

    def _mosse_fante_posto(self, stato) -> list:
        """Mosse legali: fante_posto - cima(zona)(tallone) -> ogni_pila(zona)(fanti) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fanti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('J',)) and (_a_carta is None):
                    mosse.append(('fante_posto', _i_da, _k, _i_a))
        return mosse

    def _applica_fante_posto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fanti[_i_a].extend(_carte)
        return stato

    def _mosse_numero_centro(self, stato) -> list:
        """Mosse legali: numero_centro - cima(zona)(tallone) -> ogni_pila(zona)(centro) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.centro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('1', '2', '3', '4', '5', '6', '7', '8', '9', '10')) and (_a_carta is None):
                    mosse.append(('numero_centro', _i_da, _k, _i_a))
        return mosse

    def _applica_numero_centro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.centro[_i_a].extend(_carte)
        return stato

    def _mosse_numero_angoli(self, stato) -> list:
        """Mosse legali: numero_angoli - cima(zona)(tallone) -> ogni_pila(zona)(angoli) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.angoli))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('1', '2', '3', '4', '5', '6', '7', '8', '9', '10')) and (_a_carta is None):
                    mosse.append(('numero_angoli', _i_da, _k, _i_a))
        return mosse

    def _applica_numero_angoli(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.angoli[_i_a].extend(_carte)
        return stato

    def _mosse_numero_regine(self, stato) -> list:
        """Mosse legali: numero_regine - cima(zona)(tallone) -> ogni_pila(zona)(regine) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.regine))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('1', '2', '3', '4', '5', '6', '7', '8', '9', '10')) and (_a_carta is None):
                    mosse.append(('numero_regine', _i_da, _k, _i_a))
        return mosse

    def _applica_numero_regine(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.regine[_i_a].extend(_carte)
        return stato

    def _mosse_numero_fanti(self, stato) -> list:
        """Mosse legali: numero_fanti - cima(zona)(tallone) -> ogni_pila(zona)(fanti) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fanti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('1', '2', '3', '4', '5', '6', '7', '8', '9', '10')) and (_a_carta is None):
                    mosse.append(('numero_fanti', _i_da, _k, _i_a))
        return mosse

    def _applica_numero_fanti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fanti[_i_a].extend(_carte)
        return stato

    def _mosse_dieci_centro(self, stato) -> list:
        """Mosse legali: dieci_centro - ogni_pila(zona)(centro) -> fuori_gioco(zona_a) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.centro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self._uscite)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('10',):
                    mosse.append(('dieci_centro', _i_da, _k, _i_a))
        return mosse

    def _applica_dieci_centro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.centro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self._uscite.extend(_carte)
        return stato

    def _ammesse_dieci_centro(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._serie or all(self.angoli) and all(self.regine) and all(self.fanti) and all(self.centro)):
            return []
        return mosse

    def _mosse_dieci_angoli(self, stato) -> list:
        """Mosse legali: dieci_angoli - ogni_pila(zona)(angoli) -> fuori_gioco(zona_a) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.angoli) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self._uscite)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('10',):
                    mosse.append(('dieci_angoli', _i_da, _k, _i_a))
        return mosse

    def _applica_dieci_angoli(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.angoli[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self._uscite.extend(_carte)
        return stato

    def _ammesse_dieci_angoli(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._serie or all(self.angoli) and all(self.regine) and all(self.fanti) and all(self.centro)):
            return []
        return mosse

    def _mosse_dieci_regine(self, stato) -> list:
        """Mosse legali: dieci_regine - ogni_pila(zona)(regine) -> fuori_gioco(zona_a) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.regine) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self._uscite)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('10',):
                    mosse.append(('dieci_regine', _i_da, _k, _i_a))
        return mosse

    def _applica_dieci_regine(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.regine[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self._uscite.extend(_carte)
        return stato

    def _ammesse_dieci_regine(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._serie or all(self.angoli) and all(self.regine) and all(self.fanti) and all(self.centro)):
            return []
        return mosse

    def _mosse_dieci_fanti(self, stato) -> list:
        """Mosse legali: dieci_fanti - ogni_pila(zona)(fanti) -> fuori_gioco(zona_a) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fanti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self._uscite)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('10',):
                    mosse.append(('dieci_fanti', _i_da, _k, _i_a))
        return mosse

    def _applica_dieci_fanti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fanti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self._uscite.extend(_carte)
        return stato

    def _ammesse_dieci_fanti(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._serie or all(self.angoli) and all(self.regine) and all(self.fanti) and all(self.centro)):
            return []
        return mosse

    def _mosse_coppia_dieci(self, stato) -> list:
        """Mosse legali: coppia_dieci - coppia(angoli, regine, fanti, centro) fuori dal gioco se somma_target"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.angoli):
            if _p:
                _libere.append((('angoli', _i, -1), _p[-1]))
        for _i, _p in enumerate(self.regine):
            if _p:
                _libere.append((('regine', _i, -1), _p[-1]))
        for _i, _p in enumerate(self.fanti):
            if _p:
                _libere.append((('fanti', _i, -1), _p[-1]))
        for _i, _p in enumerate(self.centro):
            if _p:
                _libere.append((('centro', _i, -1), _p[-1]))
        _libere = [_x for _x in _libere if self._rango(_x[1]) < 10]
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if sum(self._rango(_c) for _c in _g) == 10:
                        mosse.append(('coppia_dieci', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia_dieci(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self._uscite.append(_pila.pop(_pos))
        return stato

    def _ammesse_coppia_dieci(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._serie or all(self.angoli) and all(self.regine) and all(self.fanti) and all(self.centro)):
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_re_angolo(stato)
        mosse += self._mosse_donna_posto(stato)
        mosse += self._mosse_fante_posto(stato)
        mosse += self._mosse_numero_centro(stato)
        mosse += self._mosse_numero_angoli(stato)
        mosse += self._mosse_numero_regine(stato)
        mosse += self._mosse_numero_fanti(stato)
        mosse += self._ammesse_dieci_centro(self._mosse_dieci_centro(stato))
        mosse += self._ammesse_dieci_angoli(self._mosse_dieci_angoli(stato))
        mosse += self._ammesse_dieci_regine(self._mosse_dieci_regine(stato))
        mosse += self._ammesse_dieci_fanti(self._mosse_dieci_fanti(stato))
        mosse += self._ammesse_coppia_dieci(self._mosse_coppia_dieci(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 're_angolo':
            stato = self._applica_re_angolo(stato, mossa)
            self._serie = False
        elif tipo == 'donna_posto':
            stato = self._applica_donna_posto(stato, mossa)
            self._serie = False
        elif tipo == 'fante_posto':
            stato = self._applica_fante_posto(stato, mossa)
            self._serie = False
        elif tipo == 'numero_centro':
            stato = self._applica_numero_centro(stato, mossa)
            self._serie = False
        elif tipo == 'numero_angoli':
            stato = self._applica_numero_angoli(stato, mossa)
            self._serie = False
        elif tipo == 'numero_regine':
            stato = self._applica_numero_regine(stato, mossa)
            self._serie = False
        elif tipo == 'numero_fanti':
            stato = self._applica_numero_fanti(stato, mossa)
            self._serie = False
        elif tipo == 'dieci_centro':
            stato = self._applica_dieci_centro(stato, mossa)
            self._serie = True
        elif tipo == 'dieci_angoli':
            stato = self._applica_dieci_angoli(stato, mossa)
            self._serie = True
        elif tipo == 'dieci_regine':
            stato = self._applica_dieci_regine(stato, mossa)
            self._serie = True
        elif tipo == 'dieci_fanti':
            stato = self._applica_dieci_fanti(stato, mossa)
            self._serie = True
        elif tipo == 'coppia_dieci':
            stato = self._applica_coppia_dieci(stato, mossa)
            self._serie = True
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'angoli': [list(_p) for _p in self.angoli],
            'regine': [list(_p) for _p in self.regine],
            'fanti': [list(_p) for _p in self.fanti],
            'centro': [list(_p) for _p in self.centro],
            '_uscite': list(self._uscite),
            '_serie': self._serie,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.angoli = [list(_p) for _p in salvato['angoli']]
        self.regine = [list(_p) for _p in salvato['regine']]
        self.fanti = [list(_p) for _p in salvato['fanti']]
        self.centro = [list(_p) for _p in salvato['centro']]
        self._uscite = list(salvato['_uscite'])
        self._serie = salvato['_serie']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.angoli)), tuple(map(tuple, self.regine)), tuple(map(tuple, self.fanti)), tuple(map(tuple, self.centro)), tuple(self._uscite),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self._uscite))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone)."""
        return len(self.tallone)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (not self.tallone) and not (not mosse_totali) and mosse_totali:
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
            if not self.tallone:  # vittoria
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
        emit('VITTORIA!' if rimaste == 0 else f'Perso: risultato {rimaste}')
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
    engine = GameEngine(game_class=KingsInTheCornersWiz, semi=SEMI, valori=valori)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """Builder layout per S_Kings_in_the_Corners_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 286, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.22), max(_sc, 0.74)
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

    # ── angoli (griglia) ──
    _angoli_x0 = margin_x + int((71 - BB_X) * _sx)
    _angoli_y0 = margin_y + int((12 - BB_Y) * _sy)
    _angoli_w, _angoli_h = int(103 * _sc), int(170 * _sc)
    _angoli_nc = 2   # pile per riga
    _angoli_dx, _angoli_dy = max(_angoli_w // _angoli_nc, CARD_W + 4), 0
    _angoli_dr = max(_angoli_h // 2, CARD_H + 4)   # passo tra le righe
    angoli_raw = data.get("angoli", [])
    _angoli_lst = angoli_raw if isinstance(angoli_raw, list) else []
    for _ci in range(4):
        _col = _angoli_lst[_ci] if _ci < len(_angoli_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _angoli_x0 + (_ci % _angoli_nc) * _angoli_dx,
            "y":          _angoli_y0 + (_ci // _angoli_nc) * _angoli_dr + _ci * _angoli_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── regine (griglia) ──
    _regine_x0 = margin_x + int((195 - BB_X) * _sx)
    _regine_y0 = margin_y + int((12 - BB_Y) * _sy)
    _regine_w, _regine_h = int(103 * _sc), int(170 * _sc)
    _regine_nc = 2   # pile per riga
    _regine_dx, _regine_dy = max(_regine_w // _regine_nc, CARD_W + 4), 0
    _regine_dr = max(_regine_h // 2, CARD_H + 4)   # passo tra le righe
    regine_raw = data.get("regine", [])
    _regine_lst = regine_raw if isinstance(regine_raw, list) else []
    for _ci in range(4):
        _col = _regine_lst[_ci] if _ci < len(_regine_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _regine_x0 + (_ci % _regine_nc) * _regine_dx,
            "y":          _regine_y0 + (_ci // _regine_nc) * _regine_dr + _ci * _regine_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── fanti (griglia) ──
    _fanti_x0 = margin_x + int((71 - BB_X) * _sx)
    _fanti_y0 = margin_y + int((197 - BB_Y) * _sy)
    _fanti_w, _fanti_h = int(103 * _sc), int(170 * _sc)
    _fanti_nc = 2   # pile per riga
    _fanti_dx, _fanti_dy = max(_fanti_w // _fanti_nc, CARD_W + 4), 0
    _fanti_dr = max(_fanti_h // 2, CARD_H + 4)   # passo tra le righe
    fanti_raw = data.get("fanti", [])
    _fanti_lst = fanti_raw if isinstance(fanti_raw, list) else []
    for _ci in range(4):
        _col = _fanti_lst[_ci] if _ci < len(_fanti_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _fanti_x0 + (_ci % _fanti_nc) * _fanti_dx,
            "y":          _fanti_y0 + (_ci // _fanti_nc) * _fanti_dr + _ci * _fanti_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── centro (griglia) ──
    _centro_x0 = margin_x + int((195 - BB_X) * _sx)
    _centro_y0 = margin_y + int((197 - BB_Y) * _sy)
    _centro_w, _centro_h = int(103 * _sc), int(170 * _sc)
    _centro_nc = 2   # pile per riga
    _centro_dx, _centro_dy = max(_centro_w // _centro_nc, CARD_W + 4), 0
    _centro_dr = max(_centro_h // 2, CARD_H + 4)   # passo tra le righe
    centro_raw = data.get("centro", [])
    _centro_lst = centro_raw if isinstance(centro_raw, list) else []
    for _ci in range(4):
        _col = _centro_lst[_ci] if _ci < len(_centro_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _centro_x0 + (_ci % _centro_nc) * _centro_dx,
            "y":          _centro_y0 + (_ci // _centro_nc) * _centro_dr + _ci * _centro_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si eliminano coppie e 10 solo a griglia piena, e di seguito finché ce ne sono.", "La vittoria (tutte le figure al loro posto) è approssimata con l'esaurimento del tallone."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato 4×4, vuoti.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata; a quadrato pieno, le carte dall'Asso al 10.\n- Eliminazioni: a quadrato pieno, i 10 da soli e due carte che insieme fanno 10.\n- Basi: non applicabile.\n- Spostamenti: la carta girata va in un posto vuoto; poi non si muove più.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i Re vanno solo negli angoli, le Donne solo nei due posti centrali della prima e dell'ultima fila, i Fanti solo nei due posti centrali dei lati; le altre carte dove si vuole.\n- Uso del tallone: si gira una carta alla volta, solo se c'è un posto adatto.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: il tallone è finito, quindi tutte le figure sono al loro posto.\n- Sconfitta: la carta girata non ha un posto adatto, oppure il quadrato è pieno e non si elimina niente.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempito il quadrato si può eliminare più di una volta prima di riprendere a girare.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato 4×4, vuoti.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata; a quadrato pieno, le carte dall'Asso al 10.\n- Eliminazioni: a quadrato pieno, i 10 da soli e due carte che insieme fanno 10.\n- Basi: non applicabile.\n- Spostamenti: la carta girata va in un posto vuoto; poi non si muove più.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i Re vanno solo negli angoli, le Donne solo nei due posti centrali della prima e dell'ultima fila, i Fanti solo nei due posti centrali dei lati; le altre carte dove si vuole.\n- Uso del tallone: si gira una carta alla volta, solo se c'è un posto adatto.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: il tallone è finito, quindi tutte le figure sono al loro posto.\n- Sconfitta: la carta girata non ha un posto adatto, oppure il quadrato è pieno e non si elimina niente.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempito il quadrato si può eliminare più di una volta prima di riprendere a girare.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Elevens", "regole_non_esprimibili": [], "titolo": "Kings in the Corners", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 170, "label": "Angoli (Re)", "nome": "angoli", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 103, "x": 71, "y": 12}, {"h": 170, "label": "Alto e basso (Donne)", "nome": "regine", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 103, "x": 195, "y": 12}, {"h": 170, "label": "Lati (Fanti)", "nome": "fanti", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 103, "x": 71, "y": 197}, {"h": 170, "label": "Centro", "nome": "centro", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 103, "x": 195, "y": 197}], "distrib": [{"carte": 52, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "zona_vuota", "zona": "tallone"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste nel tallone", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re non hanno un numero.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 16 posti in quadrato 4×4, vuoti.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata; a quadrato pieno, le carte dall'Asso al 10.\n- Eliminazioni: a quadrato pieno, i 10 da soli e due carte che insieme fanno 10.\n- Basi: non applicabile.\n- Spostamenti: la carta girata va in un posto vuoto; poi non si muove più.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i Re vanno solo negli angoli, le Donne solo nei due posti centrali della prima e dell'ultima fila, i Fanti solo nei due posti centrali dei lati; le altre carte dove si vuole.\n- Uso del tallone: si gira una carta alla volta, solo se c'è un posto adatto.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: il tallone è finito, quindi tutte le figure sono al loro posto.\n- Sconfitta: la carta girata non ha un posto adatto, oppure il quadrato è pieno e non si elimina niente.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempito il quadrato si può eliminare più di una volta prima di riprendere a girare.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Kings_in_the_Corners_wiz", "risultato": "carte_in(tallone)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "angoli", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "re_angolo", "op": "e", "param": "K"}, {"a": "ogni_pila(zona)", "a_zona": "regine", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "donna_posto", "op": "e", "param": "Q"}, {"a": "ogni_pila(zona)", "a_zona": "fanti", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "fante_posto", "op": "e", "param": "J"}, {"a": "ogni_pila(zona)", "a_zona": "centro", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "numero_centro", "op": "e", "param": "1,2,3,4,5,6,7,8,9,10"}, {"a": "ogni_pila(zona)", "a_zona": "angoli", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "numero_angoli", "op": "e", "param": "1,2,3,4,5,6,7,8,9,10"}, {"a": "ogni_pila(zona)", "a_zona": "regine", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "numero_regine", "op": "e", "param": "1,2,3,4,5,6,7,8,9,10"}, {"a": "ogni_pila(zona)", "a_zona": "fanti", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "numero_fanti", "op": "e", "param": "1,2,3,4,5,6,7,8,9,10"}, {"a": "fuori_gioco", "a_zona": "", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "centro", "effetto": "nessuno", "nome": "dieci_centro", "op": "", "param": "10 | in_serie:angoli+regine+fanti+centro"}, {"a": "fuori_gioco", "a_zona": "", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "angoli", "effetto": "nessuno", "nome": "dieci_angoli", "op": "", "param": "10 | in_serie:angoli+regine+fanti+centro"}, {"a": "fuori_gioco", "a_zona": "", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "regine", "effetto": "nessuno", "nome": "dieci_regine", "op": "", "param": "10 | in_serie:angoli+regine+fanti+centro"}, {"a": "fuori_gioco", "a_zona": "", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fanti", "effetto": "nessuno", "nome": "dieci_fanti", "op": "", "param": "10 | in_serie:angoli+regine+fanti+centro"}, {"a": "fuori_gioco", "a_zona": "", "condizione": "somma_target", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "angoli,regine,fanti,centro", "effetto": "nessuno", "nome": "coppia_dieci", "op": "", "param": "10 | in_serie:angoli+regine+fanti+centro"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Angoli (Re)", "n": 4, "nome": "angoli", "tipo": "griglia"}, {"etichetta": "Alto e basso (Donne)", "n": 4, "nome": "regine", "tipo": "griglia"}, {"etichetta": "Lati (Fanti)", "n": 4, "nome": "fanti", "tipo": "griglia"}, {"etichetta": "Centro", "n": 4, "nome": "centro", "tipo": "griglia"}]}
