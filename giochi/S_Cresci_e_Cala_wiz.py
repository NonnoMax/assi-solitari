from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Cresci_e_Cala_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Ribaltamenti del tallone, da 0 a 99 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una carta-indice.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 103 carte coperte: prima quelle del primo mazzo, poi quelle del secondo.\n"
        "- Altre zone: 4 basi a sinistra e 4 a destra, vuote; 4 pozzi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la prima carta del tallone e la cima di ogni pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: quelle di sinistra partono dal valore prima dell'indice e scendono, quelle di destra partono dal valore dopo e salgono; stesso seme, 12 carte ciascuna, un seme per base.\n"
        "- Spostamenti: le carte con il valore dell'indice vanno sull'indice; tra i pozzi non ci si sposta.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: una carta alla volta, su indice, basi o pozzi.\n"
        "- Giri del tallone: due: finito il tallone i pozzi si raccolgono e si ribaltano una volta, senza mescolare.\n"
        "- Regole particolari: le carte scartate vanno nei pozzi a turno, dal primo al quarto; dopo il ribaltamento si riparte dal primo.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi e sull'indice.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non ancora sistemate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: ogni sequenza fa il giro fino al valore accanto all'indice, perché i due mazzi riempiano le 8 basi; una carta si può scartare anche se avrebbe un posto.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "n_round", "etichetta": "Ribaltamenti del tallone", "tipo": "intero", "min": 0, "max": 99, "default": 1},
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
                "nome": "indice",
                "tipo": "pila",
                "etichetta": "Carta-indice",
                "sistemate": True
            },
            {
                "nome": "basi_sx",
                "tipo": "griglia",
                "etichetta": "Basi a scendere",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "basi_dx",
                "tipo": "griglia",
                "etichetta": "Basi a salire",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "pozzi",
                "tipo": "colonne",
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
    "id": "analizzatore/S_Cresci_e_Cala_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CresciECalaWiz:
    """Logica di una singola partita a S_Cresci_e_Cala_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=1, mazzo_fisso=None):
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
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.indice: list = []  # pila singola
        self.basi_sx: list = [[] for _ in range(4)]  # 4 pile
        self.basi_dx: list = [[] for _ in range(4)]  # 4 pile
        self.pozzi: list = [[] for _ in range(4)]  # 4 pile
        self.rimaste: int = 0  # contatore
        self._giri_ribalta = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._prossima_scarta = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._usi_scarta = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # indice: n_carte (1)
        self.indice.extend(_carte[_pos:_pos + 1])
        _pos += 1
        # tallone: mazzi_in_fila (1)
        # I mazzi si usano uno dopo l'altro: si separano le copie di ogni carta, a caso
        # (sempre allo stesso modo per lo stesso mazzo); quelle già date sono del primo.
        _caso, _posti = random.Random(repr(m)), {}
        for _j, _c in enumerate(_carte[_pos:]):
            _posti.setdefault(_c, []).append(_j)
        _mazzo_di = {}
        for _c, _js in _posti.items():
            _caso.shuffle(_js)
            _mazzo_di.update((_j, m.count(_c) - _k) for _k, _j in enumerate(_js))
        _resto = _carte[_pos:]
        _carte[_pos:] = [_resto[_j] for _j in sorted(range(len(_resto)), key=lambda _j: (_mazzo_di[_j], _j))]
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
                    "type": "s_cresci_e_cala_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "indice": list(getattr(self, "indice", [])),
                        "basi_sx": [list(c) for c in getattr(self, "basi_sx", [])],
                        "basi_dx": [list(c) for c in getattr(self, "basi_dx", [])],
                        "pozzi": [list(c) for c in getattr(self, "pozzi", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA pozzo_indice         ogni_pila(zona)(pozzi) -> cima(zona)(indice)  SE stesso_valore  EFF nessuno
    # MOSSA pozzo_giu            ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi_sx)  SE costruzione o prima_pila_vuota  PAR scende,stesso_seme,giro  EFF nessuno
    # MOSSA pozzo_su             ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi_dx)  SE costruzione o prima_pila_vuota  PAR sale,stesso_seme,giro  EFF nessuno
    # MOSSA tallone_indice       cima(zona)(tallone) -> cima(zona)(indice)  SE stesso_valore  EFF nessuno
    # MOSSA tallone_giu          cima(zona)(tallone) -> ogni_pila(zona)(basi_sx)  SE costruzione o prima_pila_vuota  PAR scende,stesso_seme,giro  EFF nessuno
    # MOSSA tallone_su           cima(zona)(tallone) -> ogni_pila(zona)(basi_dx)  SE costruzione o prima_pila_vuota  PAR sale,stesso_seme,giro  EFF nessuno
    # MOSSA scarta               cima(zona)(tallone) -> ogni_pila(zona)(pozzi)  SE sempre  EFF nessuno
    # MOSSA ribalta              tutta(zona)(pozzi) -> cima(zona)(tallone)  SE tallone_vuoto e nessuna_altra_mossa  PAR giri:1  EFF capovolgi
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

    def _mosse_pozzo_indice(self, stato) -> list:
        """Mosse legali: pozzo_indice - ogni_pila(zona)(pozzi) -> cima(zona)(indice) se stesso_valore"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.indice)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[0] == _a_carta[0]:
                    mosse.append(('pozzo_indice', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_indice(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.indice.extend(_carte)
        return stato

    def _mosse_pozzo_giu(self, stato) -> list:
        """Mosse legali: pozzo_giu - ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi_sx) se costruzione o prima_pila_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_sx))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1) or (_a_carta is None and all(self.basi_sx[:_i_a])):
                    mosse.append(('pozzo_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sx[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_giu(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.basi_sx[_m[3]]) + _m[2] <= 12
                and (bool(self.basi_sx[_m[3]]) or not any(_c[1] == self.pozzi[_m[1]][-_m[2]][1] for _p in self.basi_sx for _c in _p))
                and (bool(self.basi_sx[_m[3]]) or bool(self.indice) and (self._rango(self.pozzi[_m[1]][-_m[2]]) - self._rango(self.indice[0])) % len(self.VALORI) == -1 % len(self.VALORI))]

    def _mosse_pozzo_su(self, stato) -> list:
        """Mosse legali: pozzo_su - ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi_dx) se costruzione o prima_pila_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_dx))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1) or (_a_carta is None and all(self.basi_dx[:_i_a])):
                    mosse.append(('pozzo_su', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_dx[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_su(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.basi_dx[_m[3]]) + _m[2] <= 12
                and (bool(self.basi_dx[_m[3]]) or not any(_c[1] == self.pozzi[_m[1]][-_m[2]][1] for _p in self.basi_dx for _c in _p))
                and (bool(self.basi_dx[_m[3]]) or bool(self.indice) and (self._rango(self.pozzi[_m[1]][-_m[2]]) - self._rango(self.indice[0])) % len(self.VALORI) == 1 % len(self.VALORI))]

    def _mosse_tallone_indice(self, stato) -> list:
        """Mosse legali: tallone_indice - cima(zona)(tallone) -> cima(zona)(indice) se stesso_valore"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.indice)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[0] == _a_carta[0]:
                    mosse.append(('tallone_indice', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_indice(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.indice.extend(_carte)
        return stato

    def _mosse_tallone_giu(self, stato) -> list:
        """Mosse legali: tallone_giu - cima(zona)(tallone) -> ogni_pila(zona)(basi_sx) se costruzione o prima_pila_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_sx))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1) or (_a_carta is None and all(self.basi_sx[:_i_a])):
                    mosse.append(('tallone_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sx[_i_a].extend(_carte)
        return stato

    def _ammesse_tallone_giu(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.basi_sx[_m[3]]) + _m[2] <= 12
                and (bool(self.basi_sx[_m[3]]) or not any(_c[1] == self.tallone[-_m[2]][1] for _p in self.basi_sx for _c in _p))
                and (bool(self.basi_sx[_m[3]]) or bool(self.indice) and (self._rango(self.tallone[-_m[2]]) - self._rango(self.indice[0])) % len(self.VALORI) == -1 % len(self.VALORI))]

    def _mosse_tallone_su(self, stato) -> list:
        """Mosse legali: tallone_su - cima(zona)(tallone) -> ogni_pila(zona)(basi_dx) se costruzione o prima_pila_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_dx))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1) or (_a_carta is None and all(self.basi_dx[:_i_a])):
                    mosse.append(('tallone_su', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_dx[_i_a].extend(_carte)
        return stato

    def _ammesse_tallone_su(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.basi_dx[_m[3]]) + _m[2] <= 12
                and (bool(self.basi_dx[_m[3]]) or not any(_c[1] == self.tallone[-_m[2]][1] for _p in self.basi_dx for _c in _p))
                and (bool(self.basi_dx[_m[3]]) or bool(self.indice) and (self._rango(self.tallone[-_m[2]]) - self._rango(self.indice[0])) % len(self.VALORI) == 1 % len(self.VALORI))]

    def _mosse_scarta(self, stato) -> list:
        """Mosse legali: scarta - cima(zona)(tallone) -> ogni_pila(zona)(pozzi) se sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pozzi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('scarta', _i_da, _k, _i_a))
        return mosse

    def _applica_scarta(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pozzi[_i_a].extend(_carte)
        return stato

    def _ammesse_scarta(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if _m[3] == self._prossima_scarta]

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
        mosse += self._mosse_pozzo_indice(stato)
        mosse += self._ammesse_pozzo_giu(self._mosse_pozzo_giu(stato))
        mosse += self._ammesse_pozzo_su(self._mosse_pozzo_su(stato))
        mosse += self._mosse_tallone_indice(stato)
        mosse += self._ammesse_tallone_giu(self._mosse_tallone_giu(stato))
        mosse += self._ammesse_tallone_su(self._mosse_tallone_su(stato))
        mosse += self._ammesse_scarta(self._mosse_scarta(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_ribalta(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'pozzo_indice':
            stato = self._applica_pozzo_indice(stato, mossa)
        elif tipo == 'pozzo_giu':
            stato = self._applica_pozzo_giu(stato, mossa)
        elif tipo == 'pozzo_su':
            stato = self._applica_pozzo_su(stato, mossa)
        elif tipo == 'tallone_indice':
            stato = self._applica_tallone_indice(stato, mossa)
        elif tipo == 'tallone_giu':
            stato = self._applica_tallone_giu(stato, mossa)
        elif tipo == 'tallone_su':
            stato = self._applica_tallone_su(stato, mossa)
        elif tipo == 'scarta':
            stato = self._applica_scarta(stato, mossa)
            self._usi_scarta += 1
            self._prossima_scarta = (mossa[3] + 1) % len(self.pozzi)
        elif tipo == 'ribalta':
            stato = self._applica_ribalta(stato, mossa)
            self._usi_scarta = 0
            self._prossima_scarta = 0  # si riparte dalla prima pila
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'indice': list(self.indice),
            'basi_sx': [list(_p) for _p in self.basi_sx],
            'basi_dx': [list(_p) for _p in self.basi_dx],
            'pozzi': [list(_p) for _p in self.pozzi],
            'rimaste': self.rimaste,
            '_giri_ribalta': self._giri_ribalta,
            '_prossima_scarta': self._prossima_scarta,
            '_usi_scarta': self._usi_scarta,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.indice = list(salvato['indice'])
        self.basi_sx = [list(_p) for _p in salvato['basi_sx']]
        self.basi_dx = [list(_p) for _p in salvato['basi_dx']]
        self.pozzi = [list(_p) for _p in salvato['pozzi']]
        self.rimaste = salvato['rimaste']
        self._giri_ribalta = salvato['_giri_ribalta']
        self._prossima_scarta = salvato['_prossima_scarta']
        self._usi_scarta = salvato['_usi_scarta']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.indice), tuple(map(tuple, self.basi_sx)), tuple(map(tuple, self.basi_dx)), tuple(map(tuple, self.pozzi)), self.rimaste, self._prossima_scarta,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.indice) + sum(len(p) for p in self.basi_sx) + sum(len(p) for p in self.basi_dx))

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

    engine = GameEngine(game_class=CresciECalaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Cresci_e_Cala_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 0.57), max(_sc, 0.68)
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

    # ── indice (pila) ──
    _indice_x0 = margin_x + int((145 - BB_X) * _sx)
    _indice_y0 = margin_y + int((12 - BB_Y) * _sy)
    _indice_w, _indice_h = int(40 * _sc), int(71 * _sc)
    _indice_dx, _indice_dy = max(_indice_w // 5, CARD_W + 4), 0
    _indice_nc, _indice_dr = 5, 0   # una sola fila
    indice_raw = data.get("indice", [])
    _indice_lst = indice_raw if isinstance(indice_raw, list) else []
    _indice_top = _indice_lst[-1] if _indice_lst else None
    nodi.append({
        "carta":      _indice_top,
        "x":          _indice_x0,
        "y":          _indice_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _indice_top is None,
        "depth":      len(_indice_lst),
        "carte":      len(_indice_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi_sx (griglia) ──
    _basi_sx_x0 = margin_x + int((56 - BB_X) * _sx)
    _basi_sx_y0 = margin_y + int((118 - BB_Y) * _sy)
    _basi_sx_w, _basi_sx_h = int(88 * _sc), int(71 * _sc)
    _basi_sx_dx, _basi_sx_dy = max(_basi_sx_w // 4, CARD_W + 4), 0
    _basi_sx_nc, _basi_sx_dr = 4, 0   # una sola fila
    basi_sx_raw = data.get("basi_sx", [])
    _basi_sx_lst = basi_sx_raw if isinstance(basi_sx_raw, list) else []
    for _ci in range(4):
        _col = _basi_sx_lst[_ci] if _ci < len(_basi_sx_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_sx_x0 + (_ci % _basi_sx_nc) * _basi_sx_dx,
            "y":          _basi_sx_y0 + (_ci // _basi_sx_nc) * _basi_sx_dr + _ci * _basi_sx_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi_dx (griglia) ──
    _basi_dx_x0 = margin_x + int((174 - BB_X) * _sx)
    _basi_dx_y0 = margin_y + int((118 - BB_Y) * _sy)
    _basi_dx_w, _basi_dx_h = int(88 * _sc), int(71 * _sc)
    _basi_dx_dx, _basi_dx_dy = max(_basi_dx_w // 4, CARD_W + 4), 0
    _basi_dx_nc, _basi_dx_dr = 4, 0   # una sola fila
    basi_dx_raw = data.get("basi_dx", [])
    _basi_dx_lst = basi_dx_raw if isinstance(basi_dx_raw, list) else []
    for _ci in range(4):
        _col = _basi_dx_lst[_ci] if _ci < len(_basi_dx_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_dx_x0 + (_ci % _basi_dx_nc) * _basi_dx_dx,
            "y":          _basi_dx_y0 + (_ci // _basi_dx_nc) * _basi_dx_dr + _ci * _basi_dx_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── pozzi (colonne) ──
    _pozzi_x0 = margin_x + int((56 - BB_X) * _sx)
    _pozzi_y0 = margin_y + int((225 - BB_Y) * _sy)
    _pozzi_w, _pozzi_h = int(207 * _sc), int(142 * _sc)
    _pozzi_dx, _pozzi_dy = max(_pozzi_w // 4, CARD_W + 4), 0
    _pozzi_nc, _pozzi_dr = 4, 0   # una sola fila
    pozzi_raw = data.get("pozzi", [])
    _pozzi_lst = pozzi_raw if isinstance(pozzi_raw, list) else []
    _pozzi_cop = data.get("pozzi_coperte", [0] * len(_pozzi_lst))
    _pozzi_sot = data.get("pozzi_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(4):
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((272 - BB_X) * _sx)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Ogni sequenza fa il giro fino al valore accanto all'indice, perché i due mazzi riempiano le 8 basi.", "Una carta si può scartare anche se avrebbe un posto."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una carta-indice.\n- Carte coperte: nessuna.\n- Tallone: 103 carte coperte: prima quelle del primo mazzo, poi quelle del secondo.\n- Altre zone: 4 basi a sinistra e 4 a destra, vuote; 4 pozzi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la prima carta del tallone e la cima di ogni pozzo.\n- Eliminazioni: non applicabile.\n- Basi: quelle di sinistra partono dal valore prima dell'indice e scendono, quelle di destra partono dal valore dopo e salgono; stesso seme, 12 carte ciascuna, un seme per base.\n- Spostamenti: le carte con il valore dell'indice vanno sull'indice; tra i pozzi non ci si sposta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: una carta alla volta, su indice, basi o pozzi.\n- Giri del tallone: due: finito il tallone i pozzi si raccolgono e si ribaltano una volta, senza mescolare.\n- Regole particolari: le carte scartate vanno nei pozzi a turno, dal primo al quarto; dopo il ribaltamento si riparte dal primo.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi e sull'indice.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non ancora sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: ogni sequenza fa il giro fino al valore accanto all'indice, perché i due mazzi riempiano le 8 basi; una carta si può scartare anche se avrebbe un posto.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una carta-indice.\n- Carte coperte: nessuna.\n- Tallone: 103 carte coperte: prima quelle del primo mazzo, poi quelle del secondo.\n- Altre zone: 4 basi a sinistra e 4 a destra, vuote; 4 pozzi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la prima carta del tallone e la cima di ogni pozzo.\n- Eliminazioni: non applicabile.\n- Basi: quelle di sinistra partono dal valore prima dell'indice e scendono, quelle di destra partono dal valore dopo e salgono; stesso seme, 12 carte ciascuna, un seme per base.\n- Spostamenti: le carte con il valore dell'indice vanno sull'indice; tra i pozzi non ci si sposta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: una carta alla volta, su indice, basi o pozzi.\n- Giri del tallone: due: finito il tallone i pozzi si raccolgono e si ribaltano una volta, senza mescolare.\n- Regole particolari: le carte scartate vanno nei pozzi a turno, dal primo al quarto; dopo il ribaltamento si riparte dal primo.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi e sull'indice.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non ancora sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: ogni sequenza fa il giro fino al valore accanto all'indice, perché i due mazzi riempiano le 8 basi; una carta si può scartare anche se avrebbe un posto.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Cresci e Cala", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Una carta si può scartare anche se avrebbe un posto.", "modifiche": [["q", "scarta", "ripiego"]], "frasi": [["Una carta si può scartare anche se avrebbe un posto.", "Risposta «No»: una carta si scarta solo se non ha un posto."]]}], "note": ["Ogni sequenza fa il giro fino al valore accanto all'indice, perché i due mazzi riempiano le 8 basi."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Carta-indice", "nome": "indice", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 145, "y": 12}, {"h": 71, "label": "Basi a scendere", "nome": "basi_sx", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 88, "x": 56, "y": 118}, {"h": 71, "label": "Basi a salire", "nome": "basi_dx", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 88, "x": 174, "y": 118}, {"h": 142, "label": "Pozzi", "nome": "pozzi", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 207, "x": 56, "y": 225}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 272, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "n_carte", "zona": "indice"}, {"carte": 1, "coperte": "nessuna", "schema": "mazzi_in_fila", "zona": "tallone"}, {"carte": 103, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una carta-indice.\n- Carte coperte: nessuna.\n- Tallone: 103 carte coperte: prima quelle del primo mazzo, poi quelle del secondo.\n- Altre zone: 4 basi a sinistra e 4 a destra, vuote; 4 pozzi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la prima carta del tallone e la cima di ogni pozzo.\n- Eliminazioni: non applicabile.\n- Basi: quelle di sinistra partono dal valore prima dell'indice e scendono, quelle di destra partono dal valore dopo e salgono; stesso seme, 12 carte ciascuna, un seme per base.\n- Spostamenti: le carte con il valore dell'indice vanno sull'indice; tra i pozzi non ci si sposta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: una carta alla volta, su indice, basi o pozzi.\n- Giri del tallone: due: finito il tallone i pozzi si raccolgono e si ribaltano una volta, senza mescolare.\n- Regole particolari: le carte scartate vanno nei pozzi a turno, dal primo al quarto; dopo il ribaltamento si riparte dal primo.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi e sull'indice.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non ancora sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: ogni sequenza fa il giro fino al valore accanto all'indice, perché i due mazzi riempiano le 8 basi; una carta si può scartare anche se avrebbe un posto.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Cresci_e_Cala_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "indice", "condizione": "stesso_valore", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_indice", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_sx", "condizione": "costruzione", "condizione2": "prima_pila_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_giu", "op": "o", "param": "scende,stesso_seme,giro | apre_prima:indice,seme_unico,max:12"}, {"a": "ogni_pila(zona)", "a_zona": "basi_dx", "condizione": "costruzione", "condizione2": "prima_pila_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_su", "op": "o", "param": "sale,stesso_seme,giro | apre_dopo:indice,seme_unico,max:12"}, {"a": "cima(zona)", "a_zona": "indice", "condizione": "stesso_valore", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_indice", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_sx", "condizione": "costruzione", "condizione2": "prima_pila_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_giu", "op": "o", "param": "scende,stesso_seme,giro | apre_prima:indice,seme_unico,max:12"}, {"a": "ogni_pila(zona)", "a_zona": "basi_dx", "condizione": "costruzione", "condizione2": "prima_pila_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_su", "op": "o", "param": "sale,stesso_seme,giro | apre_dopo:indice,seme_unico,max:12"}, {"a": "ogni_pila(zona)", "a_zona": "pozzi", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "scarta", "op": "", "param": "| a_rotazione"}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "tallone_vuoto", "condizione2": "nessuna_altra_mossa", "da": "tutta(zona)", "da_zona": "pozzi", "effetto": "capovolgi", "nome": "ribalta", "op": "e", "param": "giri:1 | azzera:scarta"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta-indice", "nome": "indice", "sistemate": true, "tipo": "pila"}, {"etichetta": "Basi a scendere", "n": 4, "nome": "basi_sx", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Basi a salire", "n": 4, "nome": "basi_dx", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Pozzi", "n": 4, "nome": "pozzi", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
