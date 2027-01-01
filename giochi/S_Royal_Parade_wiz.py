from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SENZA = ('1',)  # valori tolti dal mazzo
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Royal_Parade_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 96, due mazzi da 52 senza gli Assi.\n"
        "- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 3 file da 8 posti, una carta ciascuno (24 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 72 carte coperte.\n"
        "- Altre zone: 8 depositi sotto le file, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima di ogni deposito e le carte ancora sole nelle file.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: per seme, di 3 in 3, sui posti che cominciano con il valore della fila: 2 nella prima, 3 nella seconda, 4 nella terza.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un posto vuoto va solo la carta che apre quella fila: 2, 3 o 4; i depositi ricevono carte solo dal tallone.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni deposito, anche se è vuoto.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non sistemate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta.\n"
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
                "nome": "fila_due",
                "tipo": "griglia",
                "etichetta": "Parade dei 2",
                "n": 8
            },
            {
                "nome": "fila_tre",
                "tipo": "griglia",
                "etichetta": "Parade dei 3",
                "n": 8
            },
            {
                "nome": "fila_quattro",
                "tipo": "griglia",
                "etichetta": "Parade dei 4",
                "n": 8
            },
            {
                "nome": "depositi",
                "tipo": "colonne",
                "etichetta": "Depositi",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Royal_Parade_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class RoyalParadeWiz:
    """Logica di una singola partita a S_Royal_Parade_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
        valori = [v for v in valori if v not in SENZA]  # mazzo ridotto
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
        self.fila_due: list = [[] for _ in range(8)]  # 8 pile
        self.fila_tre: list = [[] for _ in range(8)]  # 8 pile
        self.fila_quattro: list = [[] for _ in range(8)]  # 8 pile
        self.depositi: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # fila_due: per_pila (1)
        for _i in range(len(self.fila_due)):
            self.fila_due[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # fila_tre: per_pila (1)
        for _i in range(len(self.fila_tre)):
            self.fila_tre[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # fila_quattro: per_pila (1)
        for _i in range(len(self.fila_quattro)):
            self.fila_quattro[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # tallone: resto
        self.tallone.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_royal_parade_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "fila_due": [list(c) for c in getattr(self, "fila_due", [])],
                        "fila_tre": [list(c) for c in getattr(self, "fila_tre", [])],
                        "fila_quattro": [list(c) for c in getattr(self, "fila_quattro", [])],
                        "depositi": [list(c) for c in getattr(self, "depositi", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA deposito_fila_due    ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_due)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA deposito_apre_fila_due ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_due)  SE zona_vuota e valori_elenco  PAR 2  EFF nessuno
    # MOSSA fila_due_su_fila_due ogni_pila(zona)(fila_due) -> ogni_pila(zona)(fila_due)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA fila_tre_su_fila_due ogni_pila(zona)(fila_tre) -> ogni_pila(zona)(fila_due)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA fila_tre_apre_fila_due ogni_pila(zona)(fila_tre) -> ogni_pila(zona)(fila_due)  SE zona_vuota e valori_elenco  PAR 2  EFF nessuno
    # MOSSA fila_quattro_su_fila_due ogni_pila(zona)(fila_quattro) -> ogni_pila(zona)(fila_due)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA fila_quattro_apre_fila_due ogni_pila(zona)(fila_quattro) -> ogni_pila(zona)(fila_due)  SE zona_vuota e valori_elenco  PAR 2  EFF nessuno
    # MOSSA deposito_fila_tre    ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_tre)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA deposito_apre_fila_tre ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_tre)  SE zona_vuota e valori_elenco  PAR 3  EFF nessuno
    # MOSSA fila_due_su_fila_tre ogni_pila(zona)(fila_due) -> ogni_pila(zona)(fila_tre)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA fila_due_apre_fila_tre ogni_pila(zona)(fila_due) -> ogni_pila(zona)(fila_tre)  SE zona_vuota e valori_elenco  PAR 3  EFF nessuno
    # MOSSA fila_tre_su_fila_tre ogni_pila(zona)(fila_tre) -> ogni_pila(zona)(fila_tre)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA fila_quattro_su_fila_tre ogni_pila(zona)(fila_quattro) -> ogni_pila(zona)(fila_tre)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA fila_quattro_apre_fila_tre ogni_pila(zona)(fila_quattro) -> ogni_pila(zona)(fila_tre)  SE zona_vuota e valori_elenco  PAR 3  EFF nessuno
    # MOSSA deposito_fila_quattro ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_quattro)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA deposito_apre_fila_quattro ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_quattro)  SE zona_vuota e valori_elenco  PAR 4  EFF nessuno
    # MOSSA fila_due_su_fila_quattro ogni_pila(zona)(fila_due) -> ogni_pila(zona)(fila_quattro)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA fila_due_apre_fila_quattro ogni_pila(zona)(fila_due) -> ogni_pila(zona)(fila_quattro)  SE zona_vuota e valori_elenco  PAR 4  EFF nessuno
    # MOSSA fila_tre_su_fila_quattro ogni_pila(zona)(fila_tre) -> ogni_pila(zona)(fila_quattro)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA fila_tre_apre_fila_quattro ogni_pila(zona)(fila_tre) -> ogni_pila(zona)(fila_quattro)  SE zona_vuota e valori_elenco  PAR 4  EFF nessuno
    # MOSSA fila_quattro_su_fila_quattro ogni_pila(zona)(fila_quattro) -> ogni_pila(zona)(fila_quattro)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(depositi)  SE sempre  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se risultato_zero()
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

    def _mosse_deposito_fila_due(self, stato) -> list:
        """Mosse legali: deposito_fila_due - ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_due) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.depositi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('deposito_fila_due', _i_da, _k, _i_a))
        return mosse

    def _applica_deposito_fila_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.depositi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_due[_i_a].extend(_carte)
        return stato

    def _mosse_deposito_apre_fila_due(self, stato) -> list:
        """Mosse legali: deposito_apre_fila_due - ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_due) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.depositi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('2',)):
                    mosse.append(('deposito_apre_fila_due', _i_da, _k, _i_a))
        return mosse

    def _applica_deposito_apre_fila_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.depositi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_due[_i_a].extend(_carte)
        return stato

    def _mosse_fila_due_su_fila_due(self, stato) -> list:
        """Mosse legali: fila_due_su_fila_due - ogni_pila(zona)(fila_due) -> ogni_pila(zona)(fila_due) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_due) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_due))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('fila_due_su_fila_due', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_due_su_fila_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_due[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_due[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_due_su_fila_due(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_due[_m[1]]) <= 1]

    def _mosse_fila_tre_su_fila_due(self, stato) -> list:
        """Mosse legali: fila_tre_su_fila_due - ogni_pila(zona)(fila_tre) -> ogni_pila(zona)(fila_due) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_tre) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('fila_tre_su_fila_due', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_tre_su_fila_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_tre[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_due[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_tre_su_fila_due(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_tre[_m[1]]) <= 1]

    def _mosse_fila_tre_apre_fila_due(self, stato) -> list:
        """Mosse legali: fila_tre_apre_fila_due - ogni_pila(zona)(fila_tre) -> ogni_pila(zona)(fila_due) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_tre) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('2',)):
                    mosse.append(('fila_tre_apre_fila_due', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_tre_apre_fila_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_tre[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_due[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_tre_apre_fila_due(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_tre[_m[1]]) <= 1]

    def _mosse_fila_quattro_su_fila_due(self, stato) -> list:
        """Mosse legali: fila_quattro_su_fila_due - ogni_pila(zona)(fila_quattro) -> ogni_pila(zona)(fila_due) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_quattro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('fila_quattro_su_fila_due', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_quattro_su_fila_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_quattro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_due[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_quattro_su_fila_due(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_quattro[_m[1]]) <= 1]

    def _mosse_fila_quattro_apre_fila_due(self, stato) -> list:
        """Mosse legali: fila_quattro_apre_fila_due - ogni_pila(zona)(fila_quattro) -> ogni_pila(zona)(fila_due) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_quattro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('2',)):
                    mosse.append(('fila_quattro_apre_fila_due', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_quattro_apre_fila_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_quattro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_due[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_quattro_apre_fila_due(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_quattro[_m[1]]) <= 1]

    def _mosse_deposito_fila_tre(self, stato) -> list:
        """Mosse legali: deposito_fila_tre - ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_tre) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.depositi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('deposito_fila_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_deposito_fila_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.depositi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_tre[_i_a].extend(_carte)
        return stato

    def _mosse_deposito_apre_fila_tre(self, stato) -> list:
        """Mosse legali: deposito_apre_fila_tre - ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_tre) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.depositi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('3',)):
                    mosse.append(('deposito_apre_fila_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_deposito_apre_fila_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.depositi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_tre[_i_a].extend(_carte)
        return stato

    def _mosse_fila_due_su_fila_tre(self, stato) -> list:
        """Mosse legali: fila_due_su_fila_tre - ogni_pila(zona)(fila_due) -> ogni_pila(zona)(fila_tre) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_due) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('fila_due_su_fila_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_due_su_fila_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_due[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_tre[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_due_su_fila_tre(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_due[_m[1]]) <= 1]

    def _mosse_fila_due_apre_fila_tre(self, stato) -> list:
        """Mosse legali: fila_due_apre_fila_tre - ogni_pila(zona)(fila_due) -> ogni_pila(zona)(fila_tre) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_due) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('3',)):
                    mosse.append(('fila_due_apre_fila_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_due_apre_fila_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_due[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_tre[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_due_apre_fila_tre(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_due[_m[1]]) <= 1]

    def _mosse_fila_tre_su_fila_tre(self, stato) -> list:
        """Mosse legali: fila_tre_su_fila_tre - ogni_pila(zona)(fila_tre) -> ogni_pila(zona)(fila_tre) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_tre) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_tre))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('fila_tre_su_fila_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_tre_su_fila_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_tre[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_tre[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_tre_su_fila_tre(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_tre[_m[1]]) <= 1]

    def _mosse_fila_quattro_su_fila_tre(self, stato) -> list:
        """Mosse legali: fila_quattro_su_fila_tre - ogni_pila(zona)(fila_quattro) -> ogni_pila(zona)(fila_tre) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_quattro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('fila_quattro_su_fila_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_quattro_su_fila_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_quattro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_tre[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_quattro_su_fila_tre(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_quattro[_m[1]]) <= 1]

    def _mosse_fila_quattro_apre_fila_tre(self, stato) -> list:
        """Mosse legali: fila_quattro_apre_fila_tre - ogni_pila(zona)(fila_quattro) -> ogni_pila(zona)(fila_tre) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_quattro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_tre))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('3',)):
                    mosse.append(('fila_quattro_apre_fila_tre', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_quattro_apre_fila_tre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_quattro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_tre[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_quattro_apre_fila_tre(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_quattro[_m[1]]) <= 1]

    def _mosse_deposito_fila_quattro(self, stato) -> list:
        """Mosse legali: deposito_fila_quattro - ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_quattro) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.depositi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('deposito_fila_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_deposito_fila_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.depositi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_quattro[_i_a].extend(_carte)
        return stato

    def _mosse_deposito_apre_fila_quattro(self, stato) -> list:
        """Mosse legali: deposito_apre_fila_quattro - ogni_pila(zona)(depositi) -> ogni_pila(zona)(fila_quattro) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.depositi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('4',)):
                    mosse.append(('deposito_apre_fila_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_deposito_apre_fila_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.depositi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_quattro[_i_a].extend(_carte)
        return stato

    def _mosse_fila_due_su_fila_quattro(self, stato) -> list:
        """Mosse legali: fila_due_su_fila_quattro - ogni_pila(zona)(fila_due) -> ogni_pila(zona)(fila_quattro) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_due) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('fila_due_su_fila_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_due_su_fila_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_due[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_quattro[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_due_su_fila_quattro(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_due[_m[1]]) <= 1]

    def _mosse_fila_due_apre_fila_quattro(self, stato) -> list:
        """Mosse legali: fila_due_apre_fila_quattro - ogni_pila(zona)(fila_due) -> ogni_pila(zona)(fila_quattro) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_due) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('4',)):
                    mosse.append(('fila_due_apre_fila_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_due_apre_fila_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_due[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_quattro[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_due_apre_fila_quattro(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_due[_m[1]]) <= 1]

    def _mosse_fila_tre_su_fila_quattro(self, stato) -> list:
        """Mosse legali: fila_tre_su_fila_quattro - ogni_pila(zona)(fila_tre) -> ogni_pila(zona)(fila_quattro) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_tre) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('fila_tre_su_fila_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_tre_su_fila_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_tre[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_quattro[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_tre_su_fila_quattro(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_tre[_m[1]]) <= 1]

    def _mosse_fila_tre_apre_fila_quattro(self, stato) -> list:
        """Mosse legali: fila_tre_apre_fila_quattro - ogni_pila(zona)(fila_tre) -> ogni_pila(zona)(fila_quattro) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_tre) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_quattro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('4',)):
                    mosse.append(('fila_tre_apre_fila_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_tre_apre_fila_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_tre[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_quattro[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_tre_apre_fila_quattro(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_tre[_m[1]]) <= 1]

    def _mosse_fila_quattro_su_fila_quattro(self, stato) -> list:
        """Mosse legali: fila_quattro_su_fila_quattro - ogni_pila(zona)(fila_quattro) -> ogni_pila(zona)(fila_quattro) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila_quattro) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila_quattro))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('fila_quattro_su_fila_quattro', _i_da, _k, _i_a))
        return mosse

    def _applica_fila_quattro_su_fila_quattro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila_quattro[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila_quattro[_i_a].extend(_carte)
        return stato

    def _ammesse_fila_quattro_su_fila_quattro(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fila_quattro[_m[1]]) <= 1]

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di depositi."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.depositi)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.depositi[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_deposito_fila_due(stato)
        mosse += self._mosse_deposito_apre_fila_due(stato)
        mosse += self._ammesse_fila_due_su_fila_due(self._mosse_fila_due_su_fila_due(stato))
        mosse += self._ammesse_fila_tre_su_fila_due(self._mosse_fila_tre_su_fila_due(stato))
        mosse += self._ammesse_fila_tre_apre_fila_due(self._mosse_fila_tre_apre_fila_due(stato))
        mosse += self._ammesse_fila_quattro_su_fila_due(self._mosse_fila_quattro_su_fila_due(stato))
        mosse += self._ammesse_fila_quattro_apre_fila_due(self._mosse_fila_quattro_apre_fila_due(stato))
        mosse += self._mosse_deposito_fila_tre(stato)
        mosse += self._mosse_deposito_apre_fila_tre(stato)
        mosse += self._ammesse_fila_due_su_fila_tre(self._mosse_fila_due_su_fila_tre(stato))
        mosse += self._ammesse_fila_due_apre_fila_tre(self._mosse_fila_due_apre_fila_tre(stato))
        mosse += self._ammesse_fila_tre_su_fila_tre(self._mosse_fila_tre_su_fila_tre(stato))
        mosse += self._ammesse_fila_quattro_su_fila_tre(self._mosse_fila_quattro_su_fila_tre(stato))
        mosse += self._ammesse_fila_quattro_apre_fila_tre(self._mosse_fila_quattro_apre_fila_tre(stato))
        mosse += self._mosse_deposito_fila_quattro(stato)
        mosse += self._mosse_deposito_apre_fila_quattro(stato)
        mosse += self._ammesse_fila_due_su_fila_quattro(self._mosse_fila_due_su_fila_quattro(stato))
        mosse += self._ammesse_fila_due_apre_fila_quattro(self._mosse_fila_due_apre_fila_quattro(stato))
        mosse += self._ammesse_fila_tre_su_fila_quattro(self._mosse_fila_tre_su_fila_quattro(stato))
        mosse += self._ammesse_fila_tre_apre_fila_quattro(self._mosse_fila_tre_apre_fila_quattro(stato))
        mosse += self._ammesse_fila_quattro_su_fila_quattro(self._mosse_fila_quattro_su_fila_quattro(stato))
        mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'deposito_fila_due':
            stato = self._applica_deposito_fila_due(stato, mossa)
        elif tipo == 'deposito_apre_fila_due':
            stato = self._applica_deposito_apre_fila_due(stato, mossa)
        elif tipo == 'fila_due_su_fila_due':
            stato = self._applica_fila_due_su_fila_due(stato, mossa)
        elif tipo == 'fila_tre_su_fila_due':
            stato = self._applica_fila_tre_su_fila_due(stato, mossa)
        elif tipo == 'fila_tre_apre_fila_due':
            stato = self._applica_fila_tre_apre_fila_due(stato, mossa)
        elif tipo == 'fila_quattro_su_fila_due':
            stato = self._applica_fila_quattro_su_fila_due(stato, mossa)
        elif tipo == 'fila_quattro_apre_fila_due':
            stato = self._applica_fila_quattro_apre_fila_due(stato, mossa)
        elif tipo == 'deposito_fila_tre':
            stato = self._applica_deposito_fila_tre(stato, mossa)
        elif tipo == 'deposito_apre_fila_tre':
            stato = self._applica_deposito_apre_fila_tre(stato, mossa)
        elif tipo == 'fila_due_su_fila_tre':
            stato = self._applica_fila_due_su_fila_tre(stato, mossa)
        elif tipo == 'fila_due_apre_fila_tre':
            stato = self._applica_fila_due_apre_fila_tre(stato, mossa)
        elif tipo == 'fila_tre_su_fila_tre':
            stato = self._applica_fila_tre_su_fila_tre(stato, mossa)
        elif tipo == 'fila_quattro_su_fila_tre':
            stato = self._applica_fila_quattro_su_fila_tre(stato, mossa)
        elif tipo == 'fila_quattro_apre_fila_tre':
            stato = self._applica_fila_quattro_apre_fila_tre(stato, mossa)
        elif tipo == 'deposito_fila_quattro':
            stato = self._applica_deposito_fila_quattro(stato, mossa)
        elif tipo == 'deposito_apre_fila_quattro':
            stato = self._applica_deposito_apre_fila_quattro(stato, mossa)
        elif tipo == 'fila_due_su_fila_quattro':
            stato = self._applica_fila_due_su_fila_quattro(stato, mossa)
        elif tipo == 'fila_due_apre_fila_quattro':
            stato = self._applica_fila_due_apre_fila_quattro(stato, mossa)
        elif tipo == 'fila_tre_su_fila_quattro':
            stato = self._applica_fila_tre_su_fila_quattro(stato, mossa)
        elif tipo == 'fila_tre_apre_fila_quattro':
            stato = self._applica_fila_tre_apre_fila_quattro(stato, mossa)
        elif tipo == 'fila_quattro_su_fila_quattro':
            stato = self._applica_fila_quattro_su_fila_quattro(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'fila_due': [list(_p) for _p in self.fila_due],
            'fila_tre': [list(_p) for _p in self.fila_tre],
            'fila_quattro': [list(_p) for _p in self.fila_quattro],
            'depositi': [list(_p) for _p in self.depositi],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.fila_due = [list(_p) for _p in salvato['fila_due']]
        self.fila_tre = [list(_p) for _p in salvato['fila_tre']]
        self.fila_quattro = [list(_p) for _p in salvato['fila_quattro']]
        self.depositi = [list(_p) for _p in salvato['depositi']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.fila_due)), tuple(map(tuple, self.fila_tre)), tuple(map(tuple, self.fila_quattro)), tuple(map(tuple, self.depositi)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return self._risultato()  # nessuna zona di carte sistemate: vale il risultato

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: fuori_base(fila_due:2,fila_tre:3,fila_quattro:4)."""
        return len(self._mazzo_orig) - sum(len(_p) for _p in self.fila_due if _p and _p[0][0] == '2') - sum(len(_p) for _p in self.fila_tre if _p and _p[0][0] == '3') - sum(len(_p) for _p in self.fila_quattro if _p and _p[0][0] == '4')

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._risultato() == 0) and not (not mosse_totali) and mosse_totali:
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
        for p, c in ((p, 0) for p in self.fila_due):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) - self._rango(_sotto) == 3:
                    n += 1
        for p, c in ((p, 0) for p in self.fila_tre):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) - self._rango(_sotto) == 3:
                    n += 1
        for p, c in ((p, 0) for p in self.fila_quattro):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) - self._rango(_sotto) == 3:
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
            if self._risultato() == 0:  # vittoria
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
    valori = [v for v in valori if v not in SENZA]
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=RoyalParadeWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Royal_Parade_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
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

    # ── fila_due (griglia) ──
    _fila_due_x0 = margin_x + int((53 - BB_X) * _sx)
    _fila_due_y0 = margin_y + int((12 - BB_Y) * _sy)
    _fila_due_w, _fila_due_h = int(254 * _sc), int(64 * _sc)
    _fila_due_dx, _fila_due_dy = max(_fila_due_w // 8, CARD_W + 4), 0
    _fila_due_nc, _fila_due_dr = 8, 0   # una sola fila
    fila_due_raw = data.get("fila_due", [])
    _fila_due_lst = fila_due_raw if isinstance(fila_due_raw, list) else []
    for _ci in range(8):
        _col = _fila_due_lst[_ci] if _ci < len(_fila_due_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _fila_due_x0 + (_ci % _fila_due_nc) * _fila_due_dx,
            "y":          _fila_due_y0 + (_ci // _fila_due_nc) * _fila_due_dr + _ci * _fila_due_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── fila_tre (griglia) ──
    _fila_tre_x0 = margin_x + int((53 - BB_X) * _sx)
    _fila_tre_y0 = margin_y + int((83 - BB_Y) * _sy)
    _fila_tre_w, _fila_tre_h = int(254 * _sc), int(64 * _sc)
    _fila_tre_dx, _fila_tre_dy = max(_fila_tre_w // 8, CARD_W + 4), 0
    _fila_tre_nc, _fila_tre_dr = 8, 0   # una sola fila
    fila_tre_raw = data.get("fila_tre", [])
    _fila_tre_lst = fila_tre_raw if isinstance(fila_tre_raw, list) else []
    for _ci in range(8):
        _col = _fila_tre_lst[_ci] if _ci < len(_fila_tre_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _fila_tre_x0 + (_ci % _fila_tre_nc) * _fila_tre_dx,
            "y":          _fila_tre_y0 + (_ci // _fila_tre_nc) * _fila_tre_dr + _ci * _fila_tre_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── fila_quattro (griglia) ──
    _fila_quattro_x0 = margin_x + int((53 - BB_X) * _sx)
    _fila_quattro_y0 = margin_y + int((154 - BB_Y) * _sy)
    _fila_quattro_w, _fila_quattro_h = int(254 * _sc), int(64 * _sc)
    _fila_quattro_dx, _fila_quattro_dy = max(_fila_quattro_w // 8, CARD_W + 4), 0
    _fila_quattro_nc, _fila_quattro_dr = 8, 0   # una sola fila
    fila_quattro_raw = data.get("fila_quattro", [])
    _fila_quattro_lst = fila_quattro_raw if isinstance(fila_quattro_raw, list) else []
    for _ci in range(8):
        _col = _fila_quattro_lst[_ci] if _ci < len(_fila_quattro_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _fila_quattro_x0 + (_ci % _fila_quattro_nc) * _fila_quattro_dx,
            "y":          _fila_quattro_y0 + (_ci // _fila_quattro_nc) * _fila_quattro_dr + _ci * _fila_quattro_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── depositi (colonne) ──
    _depositi_x0 = margin_x + int((53 - BB_X) * _sx)
    _depositi_y0 = margin_y + int((232 - BB_Y) * _sy)
    _depositi_w, _depositi_h = int(254 * _sc), int(128 * _sc)
    _depositi_dx, _depositi_dy = max(_depositi_w // 8, CARD_W + 4), 0
    _depositi_nc, _depositi_dr = 8, 0   # una sola fila
    depositi_raw = data.get("depositi", [])
    _depositi_lst = depositi_raw if isinstance(depositi_raw, list) else []
    _depositi_cop = data.get("depositi_coperte", [0] * len(_depositi_lst))
    _depositi_sot = data.get("depositi_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _depositi_lst[_ci] if _ci < len(_depositi_lst) else []
        _nc  = _depositi_cop[_ci] if _ci < len(_depositi_cop) else 0
        _ns  = _depositi_sot[_ci] if _ci < len(_depositi_sot) else 0
        _x   = _depositi_x0 + (_ci % _depositi_nc) * _depositi_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _depositi_y0 + (_ci // _depositi_nc) * _depositi_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _depositi_y0 + (_ci // _depositi_nc) * _depositi_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Come nel gioco classico, una carta rimasta sola nel Parade si può spostare sulla pila o sul posto vuoto giusto.", "I depositi vuoti si riempiono solo con la distribuzione successiva."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 96, due mazzi da 52 senza gli Assi.\n- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 3 file da 8 posti, una carta ciascuno (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: 8 depositi sotto le file, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima di ogni deposito e le carte ancora sole nelle file.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: per seme, di 3 in 3, sui posti che cominciano con il valore della fila: 2 nella prima, 3 nella seconda, 4 nella terza.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va solo la carta che apre quella fila: 2, 3 o 4; i depositi ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni deposito, anche se è vuoto.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 96, due mazzi da 52 senza gli Assi.\n- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 3 file da 8 posti, una carta ciascuno (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: 8 depositi sotto le file, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima di ogni deposito e le carte ancora sole nelle file.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: per seme, di 3 in 3, sui posti che cominciano con il valore della fila: 2 nella prima, 3 nella seconda, 4 nella terza.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va solo la carta che apre quella fila: 2, 3 o 4; i depositi ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni deposito, anche se è vuoto.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Royal_Parade_%28patience%29", "regole_non_esprimibili": [], "titolo": "Royal Parade", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "I depositi vuoti si riempiono solo con la distribuzione successiva.", "modifiche": [["cp", "deposito_fila_due", "deposito_fila_due_riempi", {"da": "ogni_pila(zona)", "da_zona": "depositi", "a_zona": "depositi", "condizione": "zona_vuota", "param": ""}]], "frasi": [["I depositi vuoti si riempiono solo con la distribuzione successiva.", "Risposta «No»: un deposito vuoto si riempie con la carta di un altro deposito."]]}]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Parade dei 2", "nome": "fila_due", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 254, "x": 53, "y": 12}, {"h": 64, "label": "Parade dei 3", "nome": "fila_tre", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 254, "x": 53, "y": 83}, {"h": 64, "label": "Parade dei 4", "nome": "fila_quattro", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 254, "x": 53, "y": 154}, {"h": 128, "label": "Depositi", "nome": "depositi", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 254, "x": 53, "y": 232}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "fila_due"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "fila_tre"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "fila_quattro"}, {"carte": 72, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 96, due mazzi da 52 senza gli Assi.\n- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 3 file da 8 posti, una carta ciascuno (24 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: 8 depositi sotto le file, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima di ogni deposito e le carte ancora sole nelle file.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: per seme, di 3 in 3, sui posti che cominciano con il valore della fila: 2 nella prima, 3 nella seconda, 4 nella terza.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto va solo la carta che apre quella fila: 2, 3 o 4; i depositi ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni deposito, anche se è vuoto.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Royal_Parade_wiz", "risultato": "fuori_base(fila_due:2,fila_tre:3,fila_quattro:4)", "semi": "cqfp", "senza": "1", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "fila_due", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "depositi", "effetto": "nessuno", "nome": "deposito_fila_due", "op": "", "param": "sale,stesso_seme,passo:3,base:2"}, {"a": "ogni_pila(zona)", "a_zona": "fila_due", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "depositi", "effetto": "nessuno", "nome": "deposito_apre_fila_due", "op": "e", "param": "2"}, {"a": "ogni_pila(zona)", "a_zona": "fila_due", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila_due", "effetto": "nessuno", "nome": "fila_due_su_fila_due", "op": "", "param": "sale,stesso_seme,passo:3,base:2 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_due", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila_tre", "effetto": "nessuno", "nome": "fila_tre_su_fila_due", "op": "", "param": "sale,stesso_seme,passo:3,base:2 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_due", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "fila_tre", "effetto": "nessuno", "nome": "fila_tre_apre_fila_due", "op": "e", "param": "2 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_due", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila_quattro", "effetto": "nessuno", "nome": "fila_quattro_su_fila_due", "op": "", "param": "sale,stesso_seme,passo:3,base:2 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_due", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "fila_quattro", "effetto": "nessuno", "nome": "fila_quattro_apre_fila_due", "op": "e", "param": "2 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_tre", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "depositi", "effetto": "nessuno", "nome": "deposito_fila_tre", "op": "", "param": "sale,stesso_seme,passo:3,base:3"}, {"a": "ogni_pila(zona)", "a_zona": "fila_tre", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "depositi", "effetto": "nessuno", "nome": "deposito_apre_fila_tre", "op": "e", "param": "3"}, {"a": "ogni_pila(zona)", "a_zona": "fila_tre", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila_due", "effetto": "nessuno", "nome": "fila_due_su_fila_tre", "op": "", "param": "sale,stesso_seme,passo:3,base:3 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_tre", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "fila_due", "effetto": "nessuno", "nome": "fila_due_apre_fila_tre", "op": "e", "param": "3 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_tre", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila_tre", "effetto": "nessuno", "nome": "fila_tre_su_fila_tre", "op": "", "param": "sale,stesso_seme,passo:3,base:3 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_tre", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila_quattro", "effetto": "nessuno", "nome": "fila_quattro_su_fila_tre", "op": "", "param": "sale,stesso_seme,passo:3,base:3 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_tre", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "fila_quattro", "effetto": "nessuno", "nome": "fila_quattro_apre_fila_tre", "op": "e", "param": "3 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_quattro", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "depositi", "effetto": "nessuno", "nome": "deposito_fila_quattro", "op": "", "param": "sale,stesso_seme,passo:3,base:4"}, {"a": "ogni_pila(zona)", "a_zona": "fila_quattro", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "depositi", "effetto": "nessuno", "nome": "deposito_apre_fila_quattro", "op": "e", "param": "4"}, {"a": "ogni_pila(zona)", "a_zona": "fila_quattro", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila_due", "effetto": "nessuno", "nome": "fila_due_su_fila_quattro", "op": "", "param": "sale,stesso_seme,passo:3,base:4 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_quattro", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "fila_due", "effetto": "nessuno", "nome": "fila_due_apre_fila_quattro", "op": "e", "param": "4 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_quattro", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila_tre", "effetto": "nessuno", "nome": "fila_tre_su_fila_quattro", "op": "", "param": "sale,stesso_seme,passo:3,base:4 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_quattro", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "fila_tre", "effetto": "nessuno", "nome": "fila_tre_apre_fila_quattro", "op": "e", "param": "4 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "fila_quattro", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila_quattro", "effetto": "nessuno", "nome": "fila_quattro_su_fila_quattro", "op": "", "param": "sale,stesso_seme,passo:3,base:4 | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "depositi", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Parade dei 2", "n": 8, "nome": "fila_due", "tipo": "griglia"}, {"etichetta": "Parade dei 3", "n": 8, "nome": "fila_tre", "tipo": "griglia"}, {"etichetta": "Parade dei 4", "n": 8, "nome": "fila_quattro", "tipo": "griglia"}, {"etichetta": "Depositi", "n": 8, "nome": "depositi", "tipo": "colonne"}]}
