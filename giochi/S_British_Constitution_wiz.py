from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SENZA = ('Q', 'K')  # valori tolti dal mazzo
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_British_Constitution_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 88, due mazzi da 52 senza le Donne e i Re.\n"
        "- Ordine dei valori: dall'Asso (basso) al Fante.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 righe da 8 posti, una carta ciascuno (32 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 48 carte coperte.\n"
        "- Altre zone: 8 basi con gli Assi.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: sulle basi solo l'ultima di ogni posto della riga 1.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dall'Asso al Fante, solo dalla riga 1; le carte non tornano indietro.\n"
        "- Spostamenti: nella riga 1 in discesa a colori alterni, dalla riga 1 e dalla riga 2.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito: quelli delle righe 1, 2 e 3 con una carta qualsiasi della riga sotto, quelli della riga 4 dal tallone.\n"
        "- Uso del tallone: serve solo a riempire i posti vuoti della riga 4.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 88 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; se la riga sotto è vuota il posto resta vuoto.\n"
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
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "riga1",
                "tipo": "colonne",
                "etichetta": "Riga 1 (Consiglio privato)",
                "n": 8
            },
            {
                "nome": "riga2",
                "tipo": "griglia",
                "etichetta": "Riga 2",
                "n": 8
            },
            {
                "nome": "riga3",
                "tipo": "griglia",
                "etichetta": "Riga 3",
                "n": 8
            },
            {
                "nome": "riga4",
                "tipo": "griglia",
                "etichetta": "Riga 4 (Popolo)",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_British_Constitution_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BritishConstitutionWiz:
    """Logica di una singola partita a S_British_Constitution_wiz."""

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
        self.basi_a: dict = {s: [] for s in semi}  # basi per seme
        self.basi_b: dict = {s: [] for s in semi}  # basi per seme
        self.tallone: list = []  # pila singola
        self.riga1: list = [[] for _ in range(8)]  # 8 pile
        self.riga2: list = [[] for _ in range(8)]  # 8 pile
        self.riga3: list = [[] for _ in range(8)]  # 8 pile
        self.riga4: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_a: assi (1)
        for _s in self.basi_a:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_a[_s].append(_asso)
        # basi_b: assi (1)
        for _s in self.basi_b:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_b[_s].append(_asso)
        # riga1: per_pila (1)
        for _i in range(len(self.riga1)):
            self.riga1[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # riga2: per_pila (1)
        for _i in range(len(self.riga2)):
            self.riga2[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # riga3: per_pila (1)
        for _i in range(len(self.riga3)):
            self.riga3[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # riga4: per_pila (1)
        for _i in range(len(self.riga4)):
            self.riga4[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_british_constitution_wiz",
                    "data": {
                        "basi_a": {s: list(v) for s, v in getattr(self, "basi_a", {}).items()},
                        "basi_b": {s: list(v) for s, v in getattr(self, "basi_b", {}).items()},
                        "tallone": list(getattr(self, "tallone", [])),
                        "riga1": [list(c) for c in getattr(self, "riga1", [])],
                        "riga2": [list(c) for c in getattr(self, "riga2", [])],
                        "riga3": [list(c) for c in getattr(self, "riga3", [])],
                        "riga4": [list(c) for c in getattr(self, "riga4", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_riga1         ogni_pila(zona)(riga2) -> ogni_pila(zona)(riga1)  SE zona_vuota  EFF obbligatoria
    # MOSSA riempi_riga2         ogni_pila(zona)(riga3) -> ogni_pila(zona)(riga2)  SE zona_vuota  EFF obbligatoria
    # MOSSA riempi_riga3         ogni_pila(zona)(riga4) -> ogni_pila(zona)(riga3)  SE zona_vuota  EFF obbligatoria
    # MOSSA riempi_riga4         cima(zona)(tallone) -> ogni_pila(zona)(riga4)  SE zona_vuota  EFF obbligatoria
    # MOSSA riga1_base_a         ogni_pila(zona)(riga1) -> base_del_seme(zona)(basi_a)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riga1_base_b         ogni_pila(zona)(riga1) -> base_del_seme(zona)(basi_b)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riga2_riga1          ogni_pila(zona)(riga2) -> ogni_pila(zona)(riga1)  SE colore_alterno_scende  EFF nessuno
    # MOSSA riga1_riga1          ogni_pila(zona)(riga1) -> ogni_pila(zona)(riga1)  SE colore_alterno_scende  EFF nessuno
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

    def _mosse_riempi_riga1(self, stato) -> list:
        """Mosse legali: riempi_riga1 - ogni_pila(zona)(riga2) -> ogni_pila(zona)(riga1) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga2) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga1))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_riga1', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_riga1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga1[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_riga2(self, stato) -> list:
        """Mosse legali: riempi_riga2 - ogni_pila(zona)(riga3) -> ogni_pila(zona)(riga2) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga3) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga2))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_riga2', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_riga2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga2[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_riga3(self, stato) -> list:
        """Mosse legali: riempi_riga3 - ogni_pila(zona)(riga4) -> ogni_pila(zona)(riga3) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga4) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga3))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_riga3', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_riga3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga3[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_riga4(self, stato) -> list:
        """Mosse legali: riempi_riga4 - cima(zona)(tallone) -> ogni_pila(zona)(riga4) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga4))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_riga4', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_riga4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga4[_i_a].extend(_carte)
        return stato

    def _mosse_riga1_base_a(self, stato) -> list:
        """Mosse legali: riga1_base_a - ogni_pila(zona)(riga1) -> base_del_seme(zona)(basi_a) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga1) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riga1_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_riga1_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_riga1_base_b(self, stato) -> list:
        """Mosse legali: riga1_base_b - ogni_pila(zona)(riga1) -> base_del_seme(zona)(basi_b) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga1) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riga1_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_riga1_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_riga2_riga1(self, stato) -> list:
        """Mosse legali: riga2_riga1 - ogni_pila(zona)(riga2) -> ogni_pila(zona)(riga1) se colore_alterno_scende"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga2) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga1))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta):
                    mosse.append(('riga2_riga1', _i_da, _k, _i_a))
        return mosse

    def _applica_riga2_riga1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga1[_i_a].extend(_carte)
        return stato

    def _mosse_riga1_riga1(self, stato) -> list:
        """Mosse legali: riga1_riga1 - ogni_pila(zona)(riga1) -> ogni_pila(zona)(riga1) se colore_alterno_scende"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riga1) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riga1))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta):
                    mosse.append(('riga1_riga1', _i_da, _k, _i_a))
        return mosse

    def _applica_riga1_riga1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riga1[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riga1[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi_riga1(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_riempi_riga2(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_riempi_riga3(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_riempi_riga4(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_riga1_base_a(stato)
        mosse += self._mosse_riga1_base_b(stato)
        mosse += self._mosse_riga2_riga1(stato)
        mosse += self._mosse_riga1_riga1(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_riga1':
            stato = self._applica_riempi_riga1(stato, mossa)
        elif tipo == 'riempi_riga2':
            stato = self._applica_riempi_riga2(stato, mossa)
        elif tipo == 'riempi_riga3':
            stato = self._applica_riempi_riga3(stato, mossa)
        elif tipo == 'riempi_riga4':
            stato = self._applica_riempi_riga4(stato, mossa)
        elif tipo == 'riga1_base_a':
            stato = self._applica_riga1_base_a(stato, mossa)
        elif tipo == 'riga1_base_b':
            stato = self._applica_riga1_base_b(stato, mossa)
        elif tipo == 'riga2_riga1':
            stato = self._applica_riga2_riga1(stato, mossa)
        elif tipo == 'riga1_riga1':
            stato = self._applica_riga1_riga1(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_a': {_s: list(_p) for _s, _p in self.basi_a.items()},
            'basi_b': {_s: list(_p) for _s, _p in self.basi_b.items()},
            'tallone': list(self.tallone),
            'riga1': [list(_p) for _p in self.riga1],
            'riga2': [list(_p) for _p in self.riga2],
            'riga3': [list(_p) for _p in self.riga3],
            'riga4': [list(_p) for _p in self.riga4],
        }

    def _ripristina(self, salvato: dict):
        self.basi_a = {_s: list(_p) for _s, _p in salvato['basi_a'].items()}
        self.basi_b = {_s: list(_p) for _s, _p in salvato['basi_b'].items()}
        self.tallone = list(salvato['tallone'])
        self.riga1 = [list(_p) for _p in salvato['riga1']]
        self.riga2 = [list(_p) for _p in salvato['riga2']]
        self.riga3 = [list(_p) for _p in salvato['riga3']]
        self.riga4 = [list(_p) for _p in salvato['riga4']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_a.values()), tuple(tuple(_p) for _p in self.basi_b.values()), tuple(self.tallone), tuple(map(tuple, self.riga1)), tuple(map(tuple, self.riga2)), tuple(map(tuple, self.riga3)), tuple(map(tuple, self.riga4)),)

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
        for p, c in ((p, 0) for p in self.riga1):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and self._colore_alterno_e_scende(_su, _sotto):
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
    valori = [v for v in valori if v not in SENZA]
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=BritishConstitutionWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_British_Constitution_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 303, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.75), max(_sc, 1.01)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_a (basi_seme) ──
    _basi_a_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_a_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_a_w, _basi_a_h = int(124 * _sc), int(60 * _sc)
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
    _basi_b_x0 = margin_x + int((142 - BB_X) * _sx)
    _basi_b_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_b_w, _basi_b_h = int(124 * _sc), int(60 * _sc)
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

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((275 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(60 * _sc)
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

    # ── riga1 (colonne) ──
    _riga1_x0 = margin_x + int((12 - BB_X) * _sx)
    _riga1_y0 = margin_y + int((83 - BB_Y) * _sy)
    _riga1_w, _riga1_h = int(296 * _sc), int(103 * _sc)
    _riga1_dx, _riga1_dy = max(_riga1_w // 8, CARD_W + 4), 0
    _riga1_nc, _riga1_dr = 8, 0   # una sola fila
    riga1_raw = data.get("riga1", [])
    _riga1_lst = riga1_raw if isinstance(riga1_raw, list) else []
    _riga1_cop = data.get("riga1_coperte", [0] * len(_riga1_lst))
    _riga1_sot = data.get("riga1_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _riga1_lst[_ci] if _ci < len(_riga1_lst) else []
        _nc  = _riga1_cop[_ci] if _ci < len(_riga1_cop) else 0
        _ns  = _riga1_sot[_ci] if _ci < len(_riga1_sot) else 0
        _x   = _riga1_x0 + (_ci % _riga1_nc) * _riga1_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _riga1_y0 + (_ci // _riga1_nc) * _riga1_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _riga1_y0 + (_ci // _riga1_nc) * _riga1_dr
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

    # ── riga2 (griglia) ──
    _riga2_x0 = margin_x + int((12 - BB_X) * _sx)
    _riga2_y0 = margin_y + int((190 - BB_Y) * _sy)
    _riga2_w, _riga2_h = int(296 * _sc), int(56 * _sc)
    _riga2_dx, _riga2_dy = max(_riga2_w // 8, CARD_W + 4), 0
    _riga2_nc, _riga2_dr = 8, 0   # una sola fila
    riga2_raw = data.get("riga2", [])
    _riga2_lst = riga2_raw if isinstance(riga2_raw, list) else []
    for _ci in range(8):
        _col = _riga2_lst[_ci] if _ci < len(_riga2_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riga2_x0 + (_ci % _riga2_nc) * _riga2_dx,
            "y":          _riga2_y0 + (_ci // _riga2_nc) * _riga2_dr + _ci * _riga2_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── riga3 (griglia) ──
    _riga3_x0 = margin_x + int((12 - BB_X) * _sx)
    _riga3_y0 = margin_y + int((250 - BB_Y) * _sy)
    _riga3_w, _riga3_h = int(296 * _sc), int(56 * _sc)
    _riga3_dx, _riga3_dy = max(_riga3_w // 8, CARD_W + 4), 0
    _riga3_nc, _riga3_dr = 8, 0   # una sola fila
    riga3_raw = data.get("riga3", [])
    _riga3_lst = riga3_raw if isinstance(riga3_raw, list) else []
    for _ci in range(8):
        _col = _riga3_lst[_ci] if _ci < len(_riga3_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riga3_x0 + (_ci % _riga3_nc) * _riga3_dx,
            "y":          _riga3_y0 + (_ci // _riga3_nc) * _riga3_dr + _ci * _riga3_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── riga4 (griglia) ──
    _riga4_x0 = margin_x + int((12 - BB_X) * _sx)
    _riga4_y0 = margin_y + int((311 - BB_Y) * _sy)
    _riga4_w, _riga4_h = int(296 * _sc), int(56 * _sc)
    _riga4_dx, _riga4_dy = max(_riga4_w // 8, CARD_W + 4), 0
    _riga4_nc, _riga4_dr = 8, 0   # una sola fila
    riga4_raw = data.get("riga4", [])
    _riga4_lst = riga4_raw if isinstance(riga4_raw, list) else []
    for _ci in range(8):
        _col = _riga4_lst[_ci] if _ci < len(_riga4_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riga4_x0 + (_ci % _riga4_nc) * _riga4_dx,
            "y":          _riga4_y0 + (_ci // _riga4_nc) * _riga4_dr + _ci * _riga4_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si seguono le regole principali della pagina (Morehead e Mott-Smith), non la variante di Lady Cadogan, in cui ogni riga riceve carte solo dalla riga sotto e la riga 4 da un pozzo.", "Approssimazione: Donne e Re restano nel mazzo e le basi salgono fino al Re (104 carte, tallone di 64), perché il formato non permette di toglierli. Nel gioco vero il mazzo ha 88 carte, il tallone 48 e le basi finiscono al Fante.", "Il riempimento dei posti vuoti è obbligatorio e si fa subito, prima di ogni altra mossa.", "Una pila della riga 1 lascia un posto vuoto solo quando perde la sua ultima carta; quelle sotto restano al loro posto.", "Se la riga sotto non ha più carte, il posto resta vuoto e non vi si possono spostare altre carte.", "Le carte già sulle basi non tornano sul tavolo (la pagina non lo prevede)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 88, due mazzi da 52 senza le Donne e i Re.\n- Ordine dei valori: dall'Asso (basso) al Fante.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 righe da 8 posti, una carta ciascuno (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: 8 basi con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: sulle basi solo l'ultima di ogni posto della riga 1.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Fante, solo dalla riga 1; le carte non tornano indietro.\n- Spostamenti: nella riga 1 in discesa a colori alterni, dalla riga 1 e dalla riga 2.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito: quelli delle righe 1, 2 e 3 con una carta qualsiasi della riga sotto, quelli della riga 4 dal tallone.\n- Uso del tallone: serve solo a riempire i posti vuoti della riga 4.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 88 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; se la riga sotto è vuota il posto resta vuoto.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 88, due mazzi da 52 senza le Donne e i Re.\n- Ordine dei valori: dall'Asso (basso) al Fante.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 righe da 8 posti, una carta ciascuno (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: 8 basi con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: sulle basi solo l'ultima di ogni posto della riga 1.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Fante, solo dalla riga 1; le carte non tornano indietro.\n- Spostamenti: nella riga 1 in discesa a colori alterni, dalla riga 1 e dalla riga 2.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito: quelli delle righe 1, 2 e 3 con una carta qualsiasi della riga sotto, quelli della riga 4 dal tallone.\n- Uso del tallone: serve solo a riempire i posti vuoti della riga 4.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 88 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; se la riga sotto è vuota il posto resta vuoto.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/British_Constitution_%28card_game%29", "regole_non_esprimibili": [], "titolo": "British Constitution", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte già sulle basi non tornano sul tavolo (la pagina non lo prevede).", "modifiche": [["cp", "riga1_riga1", "riporta_basi_a", {"da": "base_del_seme(zona)", "da_zona": "basi_a", "effetto": "nessuno"}], ["cp", "riporta_basi_a", "riporta_basi_b", {"da": "base_del_seme(zona)", "da_zona": "basi_b", "effetto": "nessuno"}]], "frasi": [["Le carte già sulle basi non tornano sul tavolo (la pagina non lo prevede).", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Il riempimento dei posti vuoti è obbligatorio e si fa subito, prima di ogni altra mossa.", "modifiche": [["m", "riempi_riga1", {"effetto": "nessuno"}], ["m", "riempi_riga2", {"effetto": "nessuno"}], ["m", "riempi_riga3", {"effetto": "nessuno"}], ["m", "riempi_riga4", {"effetto": "nessuno"}]], "frasi": [["Il riempimento dei posti vuoti è obbligatorio e si fa subito, prima di ogni altra mossa.", "Risposta «No»: riempire i posti vuoti è facoltativo."]]}], "note": ["Se la riga sotto non ha più carte, il posto resta vuoto e non vi si possono spostare altre carte.", "Si seguono le regole principali della pagina (Morehead e Mott-Smith), non la variante di Lady Cadogan, in cui ogni riga riceve carte solo dalla riga sotto e la riga 4 da un pozzo.", "Una pila della riga 1 lascia un posto vuoto solo quando perde la sua ultima carta; quelle sotto restano al loro posto."]}, "builder_originale": null, "designer": [{"h": 60, "label": "Basi (primo mazzo)", "nome": "basi_a", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 124, "x": 12, "y": 12}, {"h": 60, "label": "Basi (secondo mazzo)", "nome": "basi_b", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 124, "x": 142, "y": 12}, {"h": 60, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 275, "y": 12}, {"h": 103, "label": "Riga 1 (Consiglio privato)", "nome": "riga1", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 83}, {"h": 56, "label": "Riga 2", "nome": "riga2", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 190}, {"h": 56, "label": "Riga 3", "nome": "riga3", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 250}, {"h": 56, "label": "Riga 4 (Popolo)", "nome": "riga4", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 311}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_a"}, {"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_b"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riga1"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riga2"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riga3"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riga4"}, {"carte": 48, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 88, due mazzi da 52 senza le Donne e i Re.\n- Ordine dei valori: dall'Asso (basso) al Fante.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 righe da 8 posti, una carta ciascuno (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: 8 basi con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: sulle basi solo l'ultima di ogni posto della riga 1.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Fante, solo dalla riga 1; le carte non tornano indietro.\n- Spostamenti: nella riga 1 in discesa a colori alterni, dalla riga 1 e dalla riga 2.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito: quelli delle righe 1, 2 e 3 con una carta qualsiasi della riga sotto, quelli della riga 4 dal tallone.\n- Uso del tallone: serve solo a riempire i posti vuoti della riga 4.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 88 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; se la riga sotto è vuota il posto resta vuoto.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_British_Constitution_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "senza": "Q,K", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "riga1", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga2", "effetto": "obbligatoria", "nome": "riempi_riga1", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riga2", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga3", "effetto": "obbligatoria", "nome": "riempi_riga2", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riga3", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga4", "effetto": "obbligatoria", "nome": "riempi_riga3", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riga4", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi_riga4", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga1", "effetto": "nessuno", "nome": "riga1_base_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga1", "effetto": "nessuno", "nome": "riga1_base_b", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riga1", "condizione": "colore_alterno_scende", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga2", "effetto": "nessuno", "nome": "riga2_riga1", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riga1", "condizione": "colore_alterno_scende", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riga1", "effetto": "nessuno", "nome": "riga1_riga1", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi (primo mazzo)", "nome": "basi_a", "tipo": "basi_seme"}, {"etichetta": "Basi (secondo mazzo)", "nome": "basi_b", "tipo": "basi_seme"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Riga 1 (Consiglio privato)", "n": 8, "nome": "riga1", "tipo": "colonne"}, {"etichetta": "Riga 2", "n": 8, "nome": "riga2", "tipo": "griglia"}, {"etichetta": "Riga 3", "n": 8, "nome": "riga3", "tipo": "griglia"}, {"etichetta": "Riga 4 (Popolo)", "n": 8, "nome": "riga4", "tipo": "griglia"}]}
