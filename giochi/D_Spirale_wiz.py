from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "D_Spirale_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: gli otto 5 e gli otto 6, che sono le basi.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 88 carte coperte.\n"
        "- Altre zone: 8 posti per i Fanti, vuoti; 4 pozzi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la prima carta del tallone e la cima di ogni pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: quelle dei 5 scendono fino al Re (5, 4, 3, 2, Asso, Re), quelle dei 6 salgono fino alla Donna saltando il Fante (6, 7, 8, 9, 10, Donna), dello stesso seme.\n"
        "- Spostamenti: nessuno tra i pozzi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un posto dei Fanti va un Fante qualsiasi.\n"
        "- Uso del tallone: una carta alla volta; se non va sulle basi va in un pozzo, a turno dal primo al quarto.\n"
        "- Giri del tallone: tre: finito il tallone i pozzi si raccolgono e si ribaltano due volte, senza mescolare.\n"
        "- Regole particolari: dopo ogni ribaltamento si riparte dal primo pozzo.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le basi sono complete e i Fanti sono al loro posto.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non ancora sistemate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: le carte vanno sulle basi appena possono, prima quelle dei pozzi.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "n_round", "etichetta": "Ribaltamenti del tallone", "tipo": "intero", "min": 0, "max": 99, "default": 2},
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
                "nome": "basi5",
                "tipo": "griglia",
                "etichetta": "Basi dei 5 (5-A-K)",
                "n": 8,
                "disposizione": "figura:-0.69,1.16,-6;0.52,-0.26,84;2.00,-1.48,-60;2.97,0.12,-4;-2.29,0.48,5;-1.97,2.33,-26;2.83,3.67,62;4.10,2.36,27",
                "sistemate": True
            },
            {
                "nome": "basi6",
                "tipo": "griglia",
                "etichetta": "Basi dei 6 (6-Q)",
                "n": 8,
                "disposizione": "figura:0.64,2.52,-82;2.41,1.93,40;-1.59,-1.21,42;0.16,-1.98,88;-0.72,3.62,-60;1.05,4.12,90;4.59,0.66,3;4.33,-1.12,-20",
                "sistemate": True
            },
            {
                "nome": "fanti",
                "tipo": "griglia",
                "etichetta": "Caselle dei J",
                "n": 8,
                "disposizione": "figura:-3.34,3.41,-24;-3.91,1.69,-10;-3.93,-0.12,9;-3.24,-1.81,33;-1.91,-3.12,57;-0.17,-3.71,85;1.66,-3.55,-72;3.28,-2.64,-50",
                "sistemate": True
            },
            {
                "nome": "pozzi",
                "tipo": "griglia",
                "etichetta": "Pozzi",
                "n": 4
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
    "id": "analizzatore/D_Spirale_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SpiraleWiz:
    """Logica di una singola partita a D_Spirale_wiz."""

    def __init__(self, semi, valori, n_round=2, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.basi5: list = [[] for _ in range(8)]  # 8 pile
        self.basi6: list = [[] for _ in range(8)]  # 8 pile
        self.fanti: list = [[] for _ in range(8)]  # 8 pile
        self.pozzi: list = [[] for _ in range(4)]  # 4 pile
        self.rimaste: int = 0  # contatore
        self._giri_ribalta = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._prossima_tallone_pozzi = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._usi_tallone_pozzi = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi5: scelte (8)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('5', 'c', False), ('5', 'c', False), ('5', 'q', False), ('5', 'q', False), ('5', 'f', False), ('5', 'f', False), ('5', 'p', False), ('5', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi5[_i % len(self.basi5)].append(_c)
        # basi6: scelte (8)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('6', 'c', False), ('6', 'c', False), ('6', 'q', False), ('6', 'q', False), ('6', 'f', False), ('6', 'f', False), ('6', 'p', False), ('6', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi6[_i % len(self.basi6)].append(_c)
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
                    "type": "d_spirale_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi5": [list(c) for c in getattr(self, "basi5", [])],
                        "basi6": [list(c) for c in getattr(self, "basi6", [])],
                        "fanti": [list(c) for c in getattr(self, "fanti", [])],
                        "pozzi": [list(c) for c in getattr(self, "pozzi", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA pozzo_basi5          ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi5)  SE costruzione  PAR scende,stesso_seme,giro,fino:K  EFF nessuno
    # MOSSA pozzo_basi6          ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi6)  SE costruzione  PAR sequenza:6.7.8.9.10.Q,stesso_seme  EFF nessuno
    # MOSSA pozzo_fanti          ogni_pila(zona)(pozzi) -> ogni_pila(zona)(fanti)  SE valori_elenco e zona_vuota  PAR J  EFF nessuno
    # MOSSA tallone_basi5        cima(zona)(tallone) -> ogni_pila(zona)(basi5)  SE costruzione  PAR scende,stesso_seme,giro,fino:K  EFF nessuno
    # MOSSA tallone_basi6        cima(zona)(tallone) -> ogni_pila(zona)(basi6)  SE costruzione  PAR sequenza:6.7.8.9.10.Q,stesso_seme  EFF nessuno
    # MOSSA tallone_fanti        cima(zona)(tallone) -> ogni_pila(zona)(fanti)  SE valori_elenco e zona_vuota  PAR J  EFF nessuno
    # MOSSA tallone_pozzi        cima(zona)(tallone) -> ogni_pila(zona)(pozzi)  SE sempre  EFF nessuno
    # MOSSA ribalta              tutta(zona)(pozzi) -> cima(zona)(tallone)  SE tallone_vuoto e nessuna_altra_mossa  PAR giri:2  EFF capovolgi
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

    def _mosse_pozzo_basi5(self, stato) -> list:
        """Mosse legali: pozzo_basi5 - ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi5) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi5))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1 and _a_carta[0] != 'K':
                    mosse.append(('pozzo_basi5', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_basi5(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi5[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_basi6(self, stato) -> list:
        """Mosse legali: pozzo_basi6 - ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi6) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi6))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and {'7': '6', '8': '7', '9': '8', '10': '9', 'Q': '10'}.get(_da_carta[0]) == _a_carta[0]:
                    mosse.append(('pozzo_basi6', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_basi6(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi6[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_fanti(self, stato) -> list:
        """Mosse legali: pozzo_fanti - ogni_pila(zona)(pozzi) -> ogni_pila(zona)(fanti) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fanti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('J',)) and (_a_carta is None):
                    mosse.append(('pozzo_fanti', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_fanti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fanti[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_basi5(self, stato) -> list:
        """Mosse legali: tallone_basi5 - cima(zona)(tallone) -> ogni_pila(zona)(basi5) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi5))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1 and _a_carta[0] != 'K':
                    mosse.append(('tallone_basi5', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_basi5(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi5[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_basi6(self, stato) -> list:
        """Mosse legali: tallone_basi6 - cima(zona)(tallone) -> ogni_pila(zona)(basi6) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi6))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and {'7': '6', '8': '7', '9': '8', '10': '9', 'Q': '10'}.get(_da_carta[0]) == _a_carta[0]:
                    mosse.append(('tallone_basi6', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_basi6(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi6[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_fanti(self, stato) -> list:
        """Mosse legali: tallone_fanti - cima(zona)(tallone) -> ogni_pila(zona)(fanti) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fanti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('J',)) and (_a_carta is None):
                    mosse.append(('tallone_fanti', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_fanti(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fanti[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_pozzi(self, stato) -> list:
        """Mosse legali: tallone_pozzi - cima(zona)(tallone) -> ogni_pila(zona)(pozzi) se sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pozzi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('tallone_pozzi', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_pozzi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pozzi[_i_a].extend(_carte)
        return stato

    def _ammesse_tallone_pozzi(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[3] == self._prossima_tallone_pozzi]

    def _mosse_ribalta(self, stato) -> list:
        """Mosse legali: ribalta - tutte le carte di pozzi -> cima(zona)(tallone)"""
        _carte = [_c for _p in self.pozzi for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if ((not self.tallone) and (True)) and self._giri_ribalta < self.N_ROUND:
                mosse.append(('ribalta', None, len(_carte), _i_a))
        return mosse

    def _applica_ribalta(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in self.pozzi:
            _carte += _p
            _p.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone.extend(_carte)
        self._giri_ribalta += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_pozzo_basi5(stato)
        mosse += self._mosse_pozzo_basi6(stato)
        mosse += self._mosse_pozzo_fanti(stato)
        mosse += self._mosse_tallone_basi5(stato)
        mosse += self._mosse_tallone_basi6(stato)
        mosse += self._mosse_tallone_fanti(stato)
        mosse += self._ammesse_tallone_pozzi(self._mosse_tallone_pozzi(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_ribalta(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'pozzo_basi5':
            stato = self._applica_pozzo_basi5(stato, mossa)
        elif tipo == 'pozzo_basi6':
            stato = self._applica_pozzo_basi6(stato, mossa)
        elif tipo == 'pozzo_fanti':
            stato = self._applica_pozzo_fanti(stato, mossa)
        elif tipo == 'tallone_basi5':
            stato = self._applica_tallone_basi5(stato, mossa)
        elif tipo == 'tallone_basi6':
            stato = self._applica_tallone_basi6(stato, mossa)
        elif tipo == 'tallone_fanti':
            stato = self._applica_tallone_fanti(stato, mossa)
        elif tipo == 'tallone_pozzi':
            stato = self._applica_tallone_pozzi(stato, mossa)
            self._usi_tallone_pozzi += 1
            self._prossima_tallone_pozzi = (mossa[3] + 1) % len(self.pozzi)
        elif tipo == 'ribalta':
            stato = self._applica_ribalta(stato, mossa)
            self._usi_tallone_pozzi = 0
            self._prossima_tallone_pozzi = 0  # si riparte dalla prima pila
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi5': [list(_p) for _p in self.basi5],
            'basi6': [list(_p) for _p in self.basi6],
            'fanti': [list(_p) for _p in self.fanti],
            'pozzi': [list(_p) for _p in self.pozzi],
            'rimaste': self.rimaste,
            '_giri_ribalta': self._giri_ribalta,
            '_prossima_tallone_pozzi': self._prossima_tallone_pozzi,
            '_usi_tallone_pozzi': self._usi_tallone_pozzi,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi5 = [list(_p) for _p in salvato['basi5']]
        self.basi6 = [list(_p) for _p in salvato['basi6']]
        self.fanti = [list(_p) for _p in salvato['fanti']]
        self.pozzi = [list(_p) for _p in salvato['pozzi']]
        self.rimaste = salvato['rimaste']
        self._giri_ribalta = salvato['_giri_ribalta']
        self._prossima_tallone_pozzi = salvato['_prossima_tallone_pozzi']
        self._usi_tallone_pozzi = salvato['_usi_tallone_pozzi']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.basi5)), tuple(map(tuple, self.basi6)), tuple(map(tuple, self.fanti)), tuple(map(tuple, self.pozzi)), self.rimaste, self._prossima_tallone_pozzi,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi5) + sum(len(p) for p in self.basi6) + sum(len(p) for p in self.fanti))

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

    def gioca(self, stop_check=None, callback_snapshot=None):
        """Esegue una partita ed emette uno snapshot per ogni mossa."""
        def emit(label=''):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        stato = None  # i metodi generati dal DSL lavorano direttamente su self.*
        emit('Inizio')
        viste = {self._chiave_posizione()}
        interrotta = False  # fermata con STOP

        for _ in range(10_000):  # limite di sicurezza
            if stop_check and stop_check():
                interrotta = True
                break

            mosse_totali = self._mosse_da_stato(stato)
            if self._carte_rimaste() <= 0:  # vittoria
                break
            if not mosse_totali:  # sconfitta
                break

            # Scelta: la prima mossa, in ordine di priorità, che porta a una
            # posizione mai vista. Così la partita non gira a vuoto: un giro del
            # tallone senza progressi riporta a una posizione già vista e finisce.
            scelta = None
            salvato = self._salva()
            for mossa in mosse_totali:
                stato = self._applica_mossa(stato, mossa)
                chiave = self._chiave_posizione()
                if chiave not in viste:
                    viste.add(chiave)
                    scelta = mossa
                    break
                self._ripristina(salvato)
            if scelta is None:
                break  # nessuna mossa utile: partita bloccata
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

    engine = GameEngine(game_class=SpiraleWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Spirale_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 306, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.22), max(_sc, 0.48)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((296 - BB_Y) * _sy)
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

    # ── basi5 (griglia) ──
    _basi5_x0 = margin_x + int((47 - BB_X) * _sx)
    _basi5_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi5_w, _basi5_h = int(224 * _sc), int(277 * _sc)
    _basi5_nc = 4   # pile per riga
    _basi5_dx, _basi5_dy = max(_basi5_w // _basi5_nc, CARD_W + 4), 0
    _basi5_dr = max(_basi5_h // 2, CARD_H + 4)   # passo tra le righe
    basi5_raw = data.get("basi5", [])
    _basi5_lst = basi5_raw if isinstance(basi5_raw, list) else []
    _basi5_cop = data.get("basi5_coperte", [0] * len(_basi5_lst))
    _fig_x0 = margin_x + int((159.0 - BB_X) * _sx) - int(0.2980 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-4.2662 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(-0.69, 1.16, -6.0), (0.52, -0.26, 84.0), (2.0, -1.48, -60.0), (2.97, 0.12, -4.0), (-2.29, 0.48, 5.0), (-1.97, 2.33, -26.0), (2.83, 3.67, 62.0), (4.1, 2.36, 27.0)]):
        _pila = _basi5_lst[_ci] if _ci < len(_basi5_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _basi5_cop[_ci] if isinstance(_basi5_cop, list) and _ci < len(_basi5_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── basi6 (griglia) ──
    _basi6_x0 = margin_x + int((47 - BB_X) * _sx)
    _basi6_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi6_w, _basi6_h = int(224 * _sc), int(277 * _sc)
    _basi6_nc = 4   # pile per riga
    _basi6_dx, _basi6_dy = max(_basi6_w // _basi6_nc, CARD_W + 4), 0
    _basi6_dr = max(_basi6_h // 2, CARD_H + 4)   # passo tra le righe
    basi6_raw = data.get("basi6", [])
    _basi6_lst = basi6_raw if isinstance(basi6_raw, list) else []
    _basi6_cop = data.get("basi6_coperte", [0] * len(_basi6_lst))
    _fig_x0 = margin_x + int((159.0 - BB_X) * _sx) - int(0.2980 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-4.2662 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(0.64, 2.52, -82.0), (2.41, 1.93, 40.0), (-1.59, -1.21, 42.0), (0.16, -1.98, 88.0), (-0.72, 3.62, -60.0), (1.05, 4.12, 90.0), (4.59, 0.66, 3.0), (4.33, -1.12, -20.0)]):
        _pila = _basi6_lst[_ci] if _ci < len(_basi6_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _basi6_cop[_ci] if isinstance(_basi6_cop, list) and _ci < len(_basi6_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── fanti (griglia) ──
    _fanti_x0 = margin_x + int((47 - BB_X) * _sx)
    _fanti_y0 = margin_y + int((12 - BB_Y) * _sy)
    _fanti_w, _fanti_h = int(224 * _sc), int(277 * _sc)
    _fanti_dx, _fanti_dy = max(_fanti_w // 8, CARD_W + 4), 0
    _fanti_nc, _fanti_dr = 8, 0   # una sola fila
    fanti_raw = data.get("fanti", [])
    _fanti_lst = fanti_raw if isinstance(fanti_raw, list) else []
    _fanti_cop = data.get("fanti_coperte", [0] * len(_fanti_lst))
    _fig_x0 = margin_x + int((159.0 - BB_X) * _sx) - int(0.2980 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-4.2662 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(-3.34, 3.41, -24.0), (-3.91, 1.69, -10.0), (-3.93, -0.12, 9.0), (-3.24, -1.81, 33.0), (-1.91, -3.12, 57.0), (-0.17, -3.71, 85.0), (1.66, -3.55, -72.0), (3.28, -2.64, -50.0)]):
        _pila = _fanti_lst[_ci] if _ci < len(_fanti_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _fanti_cop[_ci] if isinstance(_fanti_cop, list) and _ci < len(_fanti_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── pozzi (griglia) ──
    _pozzi_x0 = margin_x + int((71 - BB_X) * _sx)
    _pozzi_y0 = margin_y + int((296 - BB_Y) * _sy)
    _pozzi_w, _pozzi_h = int(177 * _sc), int(71 * _sc)
    _pozzi_dx, _pozzi_dy = max(_pozzi_w // 4, CARD_W + 4), 0
    _pozzi_nc, _pozzi_dr = 4, 0   # una sola fila
    pozzi_raw = data.get("pozzi", [])
    _pozzi_lst = pozzi_raw if isinstance(pozzi_raw, list) else []
    for _ci in range(4):
        _col = _pozzi_lst[_ci] if _ci < len(_pozzi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _pozzi_x0 + (_ci % _pozzi_nc) * _pozzi_dx,
            "y":          _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr + _ci * _pozzi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((278 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(40 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le carte vanno sulle basi appena possono, prima quelle dei pozzi."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: gli otto 5 e gli otto 6, che sono le basi.\n- Carte coperte: nessuna.\n- Tallone: 88 carte coperte.\n- Altre zone: 8 posti per i Fanti, vuoti; 4 pozzi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la prima carta del tallone e la cima di ogni pozzo.\n- Eliminazioni: non applicabile.\n- Basi: quelle dei 5 scendono fino al Re (5, 4, 3, 2, Asso, Re), quelle dei 6 salgono fino alla Donna saltando il Fante (6, 7, 8, 9, 10, Donna), dello stesso seme.\n- Spostamenti: nessuno tra i pozzi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto dei Fanti va un Fante qualsiasi.\n- Uso del tallone: una carta alla volta; se non va sulle basi va in un pozzo, a turno dal primo al quarto.\n- Giri del tallone: tre: finito il tallone i pozzi si raccolgono e si ribaltano due volte, senza mescolare.\n- Regole particolari: dopo ogni ribaltamento si riparte dal primo pozzo.\n\n4. Condizione di vittoria\n- Vittoria: le basi sono complete e i Fanti sono al loro posto.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non ancora sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le carte vanno sulle basi appena possono, prima quelle dei pozzi.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: gli otto 5 e gli otto 6, che sono le basi.\n- Carte coperte: nessuna.\n- Tallone: 88 carte coperte.\n- Altre zone: 8 posti per i Fanti, vuoti; 4 pozzi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la prima carta del tallone e la cima di ogni pozzo.\n- Eliminazioni: non applicabile.\n- Basi: quelle dei 5 scendono fino al Re (5, 4, 3, 2, Asso, Re), quelle dei 6 salgono fino alla Donna saltando il Fante (6, 7, 8, 9, 10, Donna), dello stesso seme.\n- Spostamenti: nessuno tra i pozzi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto dei Fanti va un Fante qualsiasi.\n- Uso del tallone: una carta alla volta; se non va sulle basi va in un pozzo, a turno dal primo al quarto.\n- Giri del tallone: tre: finito il tallone i pozzi si raccolgono e si ribaltano due volte, senza mescolare.\n- Regole particolari: dopo ogni ribaltamento si riparte dal primo pozzo.\n\n4. Condizione di vittoria\n- Vittoria: le basi sono complete e i Fanti sono al loro posto.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non ancora sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le carte vanno sulle basi appena possono, prima quelle dei pozzi.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Spirale", "verifiche": [{"accettata": true, "nota": ""}]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 296}, {"h": 277, "label": "Basi dei 5 (5-A-K)", "nome": "basi5", "props": {"disposizione": "figura:-0.69,1.16,-6;0.52,-0.26,84;2.00,-1.48,-60;2.97,0.12,-4;-2.29,0.48,5;-1.97,2.33,-26;2.83,3.67,62;4.10,2.36,27", "n": 8, "n_cols": 4, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 224, "x": 47, "y": 12}, {"h": 277, "label": "Basi dei 6 (6-Q)", "nome": "basi6", "props": {"disposizione": "figura:0.64,2.52,-82;2.41,1.93,40;-1.59,-1.21,42;0.16,-1.98,88;-0.72,3.62,-60;1.05,4.12,90;4.59,0.66,3;4.33,-1.12,-20", "n": 8, "n_cols": 4, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 224, "x": 47, "y": 12}, {"h": 277, "label": "Caselle dei J", "nome": "fanti", "props": {"disposizione": "figura:-3.34,3.41,-24;-3.91,1.69,-10;-3.93,-0.12,9;-3.24,-1.81,33;-1.91,-3.12,57;-0.17,-3.71,85;1.66,-3.55,-72;3.28,-2.64,-50", "n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 224, "x": 47, "y": 12}, {"h": 71, "label": "Pozzi", "nome": "pozzi", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 177, "x": 71, "y": 296}, {"h": 40, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 278, "y": 12}], "distrib": [{"carte": 8, "coperte": "nessuna", "scelte": "5:c,5:c,5:q,5:q,5:f,5:f,5:p,5:p", "schema": "scelte", "zona": "basi5"}, {"carte": 8, "coperte": "nessuna", "scelte": "6:c,6:c,6:q,6:q,6:f,6:f,6:p,6:p", "schema": "scelte", "zona": "basi6"}, {"carte": 88, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: gli otto 5 e gli otto 6, che sono le basi.\n- Carte coperte: nessuna.\n- Tallone: 88 carte coperte.\n- Altre zone: 8 posti per i Fanti, vuoti; 4 pozzi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la prima carta del tallone e la cima di ogni pozzo.\n- Eliminazioni: non applicabile.\n- Basi: quelle dei 5 scendono fino al Re (5, 4, 3, 2, Asso, Re), quelle dei 6 salgono fino alla Donna saltando il Fante (6, 7, 8, 9, 10, Donna), dello stesso seme.\n- Spostamenti: nessuno tra i pozzi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto dei Fanti va un Fante qualsiasi.\n- Uso del tallone: una carta alla volta; se non va sulle basi va in un pozzo, a turno dal primo al quarto.\n- Giri del tallone: tre: finito il tallone i pozzi si raccolgono e si ribaltano due volte, senza mescolare.\n- Regole particolari: dopo ogni ribaltamento si riparte dal primo pozzo.\n\n4. Condizione di vittoria\n- Vittoria: le basi sono complete e i Fanti sono al loro posto.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non ancora sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le carte vanno sulle basi appena possono, prima quelle dei pozzi.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "D_Spirale_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi5", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_basi5", "op": "", "param": "scende,stesso_seme,giro,fino:K"}, {"a": "ogni_pila(zona)", "a_zona": "basi6", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_basi6", "op": "", "param": "sequenza:6.7.8.9.10.Q,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "fanti", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_fanti", "op": "e", "param": "J"}, {"a": "ogni_pila(zona)", "a_zona": "basi5", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_basi5", "op": "", "param": "scende,stesso_seme,giro,fino:K"}, {"a": "ogni_pila(zona)", "a_zona": "basi6", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_basi6", "op": "", "param": "sequenza:6.7.8.9.10.Q,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "fanti", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_fanti", "op": "e", "param": "J"}, {"a": "ogni_pila(zona)", "a_zona": "pozzi", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_pozzi", "op": "", "param": "| a_rotazione"}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "tallone_vuoto", "condizione2": "nessuna_altra_mossa", "da": "tutta(zona)", "da_zona": "pozzi", "effetto": "capovolgi", "nome": "ribalta", "op": "e", "param": "giri:2 | azzera:tallone_pozzi"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"disposizione": "figura:-0.69,1.16,-6;0.52,-0.26,84;2.00,-1.48,-60;2.97,0.12,-4;-2.29,0.48,5;-1.97,2.33,-26;2.83,3.67,62;4.10,2.36,27", "etichetta": "Basi dei 5 (5-A-K)", "n": 8, "nome": "basi5", "sistemate": true, "tipo": "griglia"}, {"disposizione": "figura:0.64,2.52,-82;2.41,1.93,40;-1.59,-1.21,42;0.16,-1.98,88;-0.72,3.62,-60;1.05,4.12,90;4.59,0.66,3;4.33,-1.12,-20", "etichetta": "Basi dei 6 (6-Q)", "n": 8, "nome": "basi6", "sistemate": true, "tipo": "griglia"}, {"disposizione": "figura:-3.34,3.41,-24;-3.91,1.69,-10;-3.93,-0.12,9;-3.24,-1.81,33;-1.91,-3.12,57;-0.17,-3.71,85;1.66,-3.55,-72;3.28,-2.64,-50", "etichetta": "Caselle dei J", "n": 8, "nome": "fanti", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Pozzi", "n": 4, "nome": "pozzi", "tipo": "griglia"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
