from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Heads_and_Tails_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 teste da una carta (8 in tutto), 8 mazzetti di riserva da 11 carte (88 in tutto) e 8 code da una carta (8 in tutto).\n"
        "- Carte coperte: tutte tranne l'ultima di ogni pila di riserva.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni testa e di ogni coda.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle teste e sulle code su una carta dello stesso seme che vale uno in più o in meno.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: una testa o una coda vuota si riempie subito con la cima del mazzetto della sua colonna; se è vuoto, con quella del primo mazzetto non vuoto a sinistra.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; la riserva serve solo a riempire i posti vuoti.\n"
        "- Regole non applicate: non applicabile."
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
                "nome": "crescenti",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti"
            },
            {
                "nome": "decrescenti",
                "tipo": "basi_seme",
                "etichetta": "Basi decrescenti"
            },
            {
                "nome": "teste",
                "tipo": "colonne",
                "etichetta": "Teste",
                "n": 8
            },
            {
                "nome": "riserve",
                "tipo": "griglia",
                "etichetta": "Riserve",
                "n": 8
            },
            {
                "nome": "code",
                "tipo": "colonne",
                "etichetta": "Code",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Heads_and_Tails_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class HeadsAndTailsWiz:
    """Logica di una singola partita a S_Heads_and_Tails_wiz."""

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
        self.crescenti: dict = {s: [] for s in semi}  # basi per seme
        self.decrescenti: dict = {s: [] for s in semi}  # basi per seme
        self.teste: list = [[] for _ in range(8)]  # 8 pile
        self.riserve: list = [[] for _ in range(8)]  # 8 pile
        self.riserve_coperte: list = [0] * len(self.riserve)  # quante carte coperte in fondo a ogni pila
        self.code: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # teste: per_pila (1)
        for _i in range(len(self.teste)):
            self.teste[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # riserve: per_pila (11), coperte: tranne_ultima
        for _i in range(len(self.riserve)):
            self.riserve[_i].extend(_carte[_pos:_pos + 11])
            _pos += 11
        self.riserve_coperte = [max(len(_p) - 1, 0) for _p in self.riserve]
        # code: per_pila (1)
        for _i in range(len(self.code)):
            self.code[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_heads_and_tails_wiz",
                    "data": {
                        "crescenti": {s: list(v) for s, v in getattr(self, "crescenti", {}).items()},
                        "decrescenti": {s: list(v) for s, v in getattr(self, "decrescenti", {}).items()},
                        "teste": [list(c) for c in getattr(self, "teste", [])],
                        "riserve": [list(c) for c in getattr(self, "riserve", [])],
                        "riserve_coperte": list(self.riserve_coperte),
                        "code": [list(c) for c in getattr(self, "code", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_teste         ogni_pila(zona)(riserve) -> ogni_pila(zona)(teste)  SE zona_vuota  EFF obbligatoria
    # MOSSA riempi_code          ogni_pila(zona)(riserve) -> ogni_pila(zona)(code)  SE zona_vuota  EFF obbligatoria
    # MOSSA teste_crescenti      ogni_pila(zona)(teste) -> base_del_seme(zona)(crescenti)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA code_crescenti       ogni_pila(zona)(code) -> base_del_seme(zona)(crescenti)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA teste_decrescenti    ogni_pila(zona)(teste) -> base_del_seme(zona)(decrescenti)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA code_decrescenti     ogni_pila(zona)(code) -> base_del_seme(zona)(decrescenti)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA teste_teste          ogni_pila(zona)(teste) -> ogni_pila(zona)(teste)  SE adiacente_rango e stesso_seme  EFF nessuno
    # MOSSA teste_code           ogni_pila(zona)(teste) -> ogni_pila(zona)(code)  SE adiacente_rango e stesso_seme  EFF nessuno
    # MOSSA code_teste           ogni_pila(zona)(code) -> ogni_pila(zona)(teste)  SE adiacente_rango e stesso_seme  EFF nessuno
    # MOSSA code_code            ogni_pila(zona)(code) -> ogni_pila(zona)(code)  SE adiacente_rango e stesso_seme  EFF nessuno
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

    def _mosse_riempi_teste(self, stato) -> list:
        """Mosse legali: riempi_teste - ogni_pila(zona)(riserve) -> ogni_pila(zona)(teste) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserve) if _p and len(_p) > self.riserve_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.teste))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_teste', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_teste(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserve[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.teste[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.riserve_coperte[_i_da] = min(self.riserve_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _ammesse_riempi_teste(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[1] == next((_j % len(self.riserve) for _j in range(_m[3], _m[3] - len(self.riserve), -1) if self.riserve[_j % len(self.riserve)]), None)]

    def _mosse_riempi_code(self, stato) -> list:
        """Mosse legali: riempi_code - ogni_pila(zona)(riserve) -> ogni_pila(zona)(code) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserve) if _p and len(_p) > self.riserve_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.code))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_code', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_code(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserve[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.code[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.riserve_coperte[_i_da] = min(self.riserve_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _ammesse_riempi_code(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[1] == next((_j % len(self.riserve) for _j in range(_m[3], _m[3] - len(self.riserve), -1) if self.riserve[_j % len(self.riserve)]), None)]

    def _mosse_teste_crescenti(self, stato) -> list:
        """Mosse legali: teste_crescenti - ogni_pila(zona)(teste) -> base_del_seme(zona)(crescenti) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.teste) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.crescenti[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('teste_crescenti', _i_da, _k, _i_a))
        return mosse

    def _applica_teste_crescenti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.teste[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.crescenti[_i_a].extend(_carte)
        return stato

    def _mosse_code_crescenti(self, stato) -> list:
        """Mosse legali: code_crescenti - ogni_pila(zona)(code) -> base_del_seme(zona)(crescenti) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.code) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.crescenti[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('code_crescenti', _i_da, _k, _i_a))
        return mosse

    def _applica_code_crescenti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.code[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.crescenti[_i_a].extend(_carte)
        return stato

    def _mosse_teste_decrescenti(self, stato) -> list:
        """Mosse legali: teste_decrescenti - ogni_pila(zona)(teste) -> base_del_seme(zona)(decrescenti) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.teste) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.decrescenti[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('teste_decrescenti', _i_da, _k, _i_a))
        return mosse

    def _applica_teste_decrescenti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.teste[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.decrescenti[_i_a].extend(_carte)
        return stato

    def _mosse_code_decrescenti(self, stato) -> list:
        """Mosse legali: code_decrescenti - ogni_pila(zona)(code) -> base_del_seme(zona)(decrescenti) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.code) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.decrescenti[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('code_decrescenti', _i_da, _k, _i_a))
        return mosse

    def _applica_code_decrescenti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.code[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.decrescenti[_i_a].extend(_carte)
        return stato

    def _mosse_teste_teste(self, stato) -> list:
        """Mosse legali: teste_teste - ogni_pila(zona)(teste) -> ogni_pila(zona)(teste) se adiacente_rango e stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.teste) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.teste))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('teste_teste', _i_da, _k, _i_a))
        return mosse

    def _applica_teste_teste(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.teste[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.teste[_i_a].extend(_carte)
        return stato

    def _mosse_teste_code(self, stato) -> list:
        """Mosse legali: teste_code - ogni_pila(zona)(teste) -> ogni_pila(zona)(code) se adiacente_rango e stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.teste) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.code))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('teste_code', _i_da, _k, _i_a))
        return mosse

    def _applica_teste_code(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.teste[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.code[_i_a].extend(_carte)
        return stato

    def _mosse_code_teste(self, stato) -> list:
        """Mosse legali: code_teste - ogni_pila(zona)(code) -> ogni_pila(zona)(teste) se adiacente_rango e stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.code) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.teste))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('code_teste', _i_da, _k, _i_a))
        return mosse

    def _applica_code_teste(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.code[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.teste[_i_a].extend(_carte)
        return stato

    def _mosse_code_code(self, stato) -> list:
        """Mosse legali: code_code - ogni_pila(zona)(code) -> ogni_pila(zona)(code) se adiacente_rango e stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.code) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.code))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('code_code', _i_da, _k, _i_a))
        return mosse

    def _applica_code_code(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.code[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.code[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._ammesse_riempi_teste(self._mosse_riempi_teste(stato))
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._ammesse_riempi_code(self._mosse_riempi_code(stato))
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_teste_crescenti(stato)
        mosse += self._mosse_code_crescenti(stato)
        mosse += self._mosse_teste_decrescenti(stato)
        mosse += self._mosse_code_decrescenti(stato)
        mosse += self._mosse_teste_teste(stato)
        mosse += self._mosse_teste_code(stato)
        mosse += self._mosse_code_teste(stato)
        mosse += self._mosse_code_code(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_teste':
            stato = self._applica_riempi_teste(stato, mossa)
        elif tipo == 'riempi_code':
            stato = self._applica_riempi_code(stato, mossa)
        elif tipo == 'teste_crescenti':
            stato = self._applica_teste_crescenti(stato, mossa)
        elif tipo == 'code_crescenti':
            stato = self._applica_code_crescenti(stato, mossa)
        elif tipo == 'teste_decrescenti':
            stato = self._applica_teste_decrescenti(stato, mossa)
        elif tipo == 'code_decrescenti':
            stato = self._applica_code_decrescenti(stato, mossa)
        elif tipo == 'teste_teste':
            stato = self._applica_teste_teste(stato, mossa)
        elif tipo == 'teste_code':
            stato = self._applica_teste_code(stato, mossa)
        elif tipo == 'code_teste':
            stato = self._applica_code_teste(stato, mossa)
        elif tipo == 'code_code':
            stato = self._applica_code_code(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'crescenti': {_s: list(_p) for _s, _p in self.crescenti.items()},
            'decrescenti': {_s: list(_p) for _s, _p in self.decrescenti.items()},
            'teste': [list(_p) for _p in self.teste],
            'riserve': [list(_p) for _p in self.riserve],
            'code': [list(_p) for _p in self.code],
            'riserve_coperte': list(self.riserve_coperte),
        }

    def _ripristina(self, salvato: dict):
        self.crescenti = {_s: list(_p) for _s, _p in salvato['crescenti'].items()}
        self.decrescenti = {_s: list(_p) for _s, _p in salvato['decrescenti'].items()}
        self.teste = [list(_p) for _p in salvato['teste']]
        self.riserve = [list(_p) for _p in salvato['riserve']]
        self.code = [list(_p) for _p in salvato['code']]
        self.riserve_coperte = list(salvato['riserve_coperte'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.crescenti.values()), tuple(tuple(_p) for _p in self.decrescenti.values()), tuple(map(tuple, self.teste)), tuple(map(tuple, self.riserve)), tuple(map(tuple, self.code)), tuple(self.riserve_coperte),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.crescenti.values()) + sum(len(p) for p in self.decrescenti.values()))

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
        Conta soprattutto le carte sistemate, poi le carte coperte.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() - 10 * sum(self.riserve_coperte)

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return 0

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

    engine = GameEngine(game_class=HeadsAndTailsWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Heads_and_Tails_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.43), max(_sc, 0.97)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── crescenti (basi_seme) ──
    _crescenti_x0 = margin_x + int((12 - BB_X) * _sx)
    _crescenti_y0 = margin_y + int((12 - BB_Y) * _sy)
    _crescenti_w, _crescenti_h = int(136 * _sc), int(64 * _sc)
    _crescenti_dx, _crescenti_dy = max(_crescenti_w // 4, CARD_W + 4), 0
    _crescenti_nc, _crescenti_dr = 4, 0   # una sola fila
    crescenti_raw = data.get("crescenti", {})
    _semi_ord_crescenti = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_crescenti):
        _p = crescenti_raw.get(_s, []) if isinstance(crescenti_raw, dict) \
            else (crescenti_raw[_i] if _i < len(crescenti_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _crescenti_x0 + (_i % _crescenti_nc) * _crescenti_dx,
            "y":          _crescenti_y0 + (_i // _crescenti_nc) * _crescenti_dr + _i * _crescenti_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── decrescenti (basi_seme) ──
    _decrescenti_x0 = margin_x + int((171 - BB_X) * _sx)
    _decrescenti_y0 = margin_y + int((12 - BB_Y) * _sy)
    _decrescenti_w, _decrescenti_h = int(136 * _sc), int(64 * _sc)
    _decrescenti_dx, _decrescenti_dy = max(_decrescenti_w // 4, CARD_W + 4), 0
    _decrescenti_nc, _decrescenti_dr = 4, 0   # una sola fila
    decrescenti_raw = data.get("decrescenti", {})
    _semi_ord_decrescenti = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_decrescenti):
        _p = decrescenti_raw.get(_s, []) if isinstance(decrescenti_raw, dict) \
            else (decrescenti_raw[_i] if _i < len(decrescenti_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _decrescenti_x0 + (_i % _decrescenti_nc) * _decrescenti_dx,
            "y":          _decrescenti_y0 + (_i // _decrescenti_nc) * _decrescenti_dr + _i * _decrescenti_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── teste (colonne) ──
    _teste_x0 = margin_x + int((12 - BB_X) * _sx)
    _teste_y0 = margin_y + int((86 - BB_Y) * _sy)
    _teste_w, _teste_h = int(296 * _sc), int(99 * _sc)
    _teste_dx, _teste_dy = max(_teste_w // 8, CARD_W + 4), 0
    _teste_nc, _teste_dr = 8, 0   # una sola fila
    teste_raw = data.get("teste", [])
    _teste_lst = teste_raw if isinstance(teste_raw, list) else []
    _teste_cop = data.get("teste_coperte", [0] * len(_teste_lst))
    _teste_sot = data.get("teste_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _teste_lst[_ci] if _ci < len(_teste_lst) else []
        _nc  = _teste_cop[_ci] if _ci < len(_teste_cop) else 0
        _ns  = _teste_sot[_ci] if _ci < len(_teste_sot) else 0
        _x   = _teste_x0 + (_ci % _teste_nc) * _teste_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _teste_y0 + (_ci // _teste_nc) * _teste_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _teste_y0 + (_ci // _teste_nc) * _teste_dr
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

    # ── riserve (griglia) ──
    _riserve_x0 = margin_x + int((12 - BB_X) * _sx)
    _riserve_y0 = margin_y + int((193 - BB_Y) * _sy)
    _riserve_w, _riserve_h = int(296 * _sc), int(64 * _sc)
    _riserve_dx, _riserve_dy = max(_riserve_w // 8, CARD_W + 4), 0
    _riserve_nc, _riserve_dr = 8, 0   # una sola fila
    riserve_raw = data.get("riserve", [])
    _riserve_lst = riserve_raw if isinstance(riserve_raw, list) else []
    for _ci in range(8):
        _col = _riserve_lst[_ci] if _ci < len(_riserve_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riserve_x0 + (_ci % _riserve_nc) * _riserve_dx,
            "y":          _riserve_y0 + (_ci // _riserve_nc) * _riserve_dr + _ci * _riserve_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── code (colonne) ──
    _code_x0 = margin_x + int((12 - BB_X) * _sx)
    _code_y0 = margin_y + int((268 - BB_Y) * _sy)
    _code_w, _code_h = int(296 * _sc), int(99 * _sc)
    _code_dx, _code_dy = max(_code_w // 8, CARD_W + 4), 0
    _code_nc, _code_dr = 8, 0   # una sola fila
    code_raw = data.get("code", [])
    _code_lst = code_raw if isinstance(code_raw, list) else []
    _code_cop = data.get("code_coperte", [0] * len(_code_lst))
    _code_sot = data.get("code_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _code_lst[_ci] if _ci < len(_code_lst) else []
        _nc  = _code_cop[_ci] if _ci < len(_code_cop) else 0
        _ns  = _code_sot[_ci] if _ci < len(_code_sot) else 0
        _x   = _code_x0 + (_ci % _code_nc) * _code_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _code_y0 + (_ci // _code_nc) * _code_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _code_y0 + (_ci // _code_nc) * _code_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Un buco si può riempire dalla cima di un qualsiasi mazzetto di riserva. Il gioco vero impone il mazzetto della stessa colonna; l'approssimazione dà più scelta e rende il gioco più facile.", "Se il mazzetto della colonna è vuoto la pagina riporta due regole: il mazzetto subito a sinistra (Solsuite, BVS Solitaire Collection) oppure un qualsiasi altro mazzetto (Pretty Good Solitaire). L'analisi è compatibile con la seconda.", "Il riempimento dei buchi è obbligatorio e immediato: la pagina dice che il buco «è riempito» dalla riserva.", "Nei mazzetti di riserva è scoperta solo la carta in cima: la pagina non lo dice.", "Le basi partono vuote e Assi e Re vi si portano quando diventano disponibili, come suggerisce l'obiettivo di «liberare» un Asso e un Re per seme.", "Si sposta una sola carta alla volta tra le pile di Teste e Code: la pagina non parla di spostare sequenze.", "Le carte già sulle basi non tornano in gioco e non passano da una base all'altra: la pagina non lo prevede.", "Quando tutta la riserva è finita i posti vuoti restano vuoti.", "Sconfitta quando non ci sono più mosse (la pagina non la definisce)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 teste da una carta (8 in tutto), 8 mazzetti di riserva da 11 carte (88 in tutto) e 8 code da una carta (8 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni pila di riserva.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni testa e di ogni coda.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle teste e sulle code su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una testa o una coda vuota si riempie subito con la cima del mazzetto della sua colonna; se è vuoto, con quella del primo mazzetto non vuoto a sinistra.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la riserva serve solo a riempire i posti vuoti.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 teste da una carta (8 in tutto), 8 mazzetti di riserva da 11 carte (88 in tutto) e 8 code da una carta (8 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni pila di riserva.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni testa e di ogni coda.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle teste e sulle code su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una testa o una coda vuota si riempie subito con la cima del mazzetto della sua colonna; se è vuoto, con quella del primo mazzetto non vuoto a sinistra.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la riserva serve solo a riempire i posti vuoti.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Heads_and_Tails_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Heads and Tails", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si sposta una sola carta alla volta tra le pile di Teste e Code: la pagina non parla di spostare sequenze.", "modifiche": [["m", "teste_teste", {"da": "sequenza(zona)"}], ["m", "code_code", {"da": "sequenza(zona)"}]], "frasi": [["Si sposta una sola carta alla volta tra le pile di Teste e Code: la pagina non parla di spostare sequenze.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}, {"assunzione": "Il riempimento dei buchi è obbligatorio e immediato: la pagina dice che il buco «è riempito» dalla riserva.", "modifiche": [["m", "riempi_teste", {"effetto": "nessuno"}], ["m", "riempi_code", {"effetto": "nessuno"}]], "frasi": [["Il riempimento dei buchi è obbligatorio e immediato: la pagina dice che il buco «è riempito» dalla riserva.", "Risposta «No»: riempire i buchi è facoltativo."]]}, {"assunzione": "Le carte già sulle basi non tornano in gioco e non passano da una base all'altra: la pagina non lo prevede.", "modifiche": [["cp", "teste_teste", "teste_teste_riporta_su", {"da": "base_del_seme(zona)", "da_zona": "crescenti"}], ["cp", "teste_teste", "teste_teste_riporta_giu", {"da": "base_del_seme(zona)", "da_zona": "decrescenti"}]], "frasi": [["Le carte già sulle basi non tornano in gioco e non passano da una base all'altra: la pagina non lo prevede.", "Risposta «No»: le carte delle basi possono tornare in gioco."]]}, {"assunzione": "Nei mazzetti di riserva è scoperta solo la carta in cima: la pagina non lo dice.", "modifiche": [["d", "riserve", {"coperte": "nessuna"}]], "frasi": [["Nei mazzetti di riserva è scoperta solo la carta in cima: la pagina non lo dice.", "Risposta «No»: tutte le carte dei mazzetti di riserva sono scoperte."]]}], "note": ["Sconfitta quando non ci sono più mosse (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Basi crescenti", "nome": "crescenti", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 136, "x": 12, "y": 12}, {"h": 64, "label": "Basi decrescenti", "nome": "decrescenti", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 136, "x": 171, "y": 12}, {"h": 99, "label": "Teste", "nome": "teste", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 86}, {"h": 64, "label": "Riserve", "nome": "riserve", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 193}, {"h": 99, "label": "Code", "nome": "code", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 268}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "teste"}, {"carte": 11, "coperte": "tranne_ultima", "schema": "per_pila", "zona": "riserve"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "code"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 teste da una carta (8 in tutto), 8 mazzetti di riserva da 11 carte (88 in tutto) e 8 code da una carta (8 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni pila di riserva.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni testa e di ogni coda.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle teste e sulle code su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una testa o una coda vuota si riempie subito con la cima del mazzetto della sua colonna; se è vuoto, con quella del primo mazzetto non vuoto a sinistra.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la riserva serve solo a riempire i posti vuoti.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Heads_and_Tails_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "teste", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserve", "effetto": "obbligatoria", "nome": "riempi_teste", "op": "", "param": "| riserva_vicina:riserve"}, {"a": "ogni_pila(zona)", "a_zona": "code", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserve", "effetto": "obbligatoria", "nome": "riempi_code", "op": "", "param": "| riserva_vicina:riserve"}, {"a": "base_del_seme(zona)", "a_zona": "crescenti", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "teste", "effetto": "nessuno", "nome": "teste_crescenti", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "crescenti", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "code", "effetto": "nessuno", "nome": "code_crescenti", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "decrescenti", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "teste", "effetto": "nessuno", "nome": "teste_decrescenti", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "decrescenti", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "code", "effetto": "nessuno", "nome": "code_decrescenti", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "teste", "condizione": "adiacente_rango", "condizione2": "stesso_seme", "da": "ogni_pila(zona)", "da_zona": "teste", "effetto": "nessuno", "nome": "teste_teste", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "code", "condizione": "adiacente_rango", "condizione2": "stesso_seme", "da": "ogni_pila(zona)", "da_zona": "teste", "effetto": "nessuno", "nome": "teste_code", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "teste", "condizione": "adiacente_rango", "condizione2": "stesso_seme", "da": "ogni_pila(zona)", "da_zona": "code", "effetto": "nessuno", "nome": "code_teste", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "code", "condizione": "adiacente_rango", "condizione2": "stesso_seme", "da": "ogni_pila(zona)", "da_zona": "code", "effetto": "nessuno", "nome": "code_code", "op": "e", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi crescenti", "nome": "crescenti", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti", "nome": "decrescenti", "tipo": "basi_seme"}, {"etichetta": "Teste", "n": 8, "nome": "teste", "tipo": "colonne"}, {"etichetta": "Riserve", "n": 8, "nome": "riserve", "tipo": "griglia"}, {"etichetta": "Code", "n": 8, "nome": "code", "tipo": "colonne"}]}
