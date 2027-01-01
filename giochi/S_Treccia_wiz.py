from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Treccia_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: treccia di 19 carte; 8 caselle laterali e 2 caselle d'angolo con una carta ciascuna.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 74 carte coperte.\n"
        "- Altre zone: 8 basi, una con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima della treccia, tutte quelle delle caselle e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dal valore di partenza in salita, fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle caselle non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una casella vuota va una carta del pozzo o del tallone; in una d'angolo anche l'ultima della treccia.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: riempire una casella vuota non è obbligatorio.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ribaltamenti del pozzo", "tipo": "intero", "min": 0, "max": 9, "default": 2},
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
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "treccia",
                "tipo": "pila",
                "etichetta": "Treccia"
            },
            {
                "nome": "lati",
                "tipo": "griglia",
                "etichetta": "Caselle laterali",
                "n": 8
            },
            {
                "nome": "angoli",
                "tipo": "griglia",
                "etichetta": "Caselle d'angolo",
                "n": 2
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
    "id": "analizzatore/S_Treccia_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class TrecciaWiz:
    """Logica di una singola partita a S_Treccia_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        self.treccia: list = []  # pila singola
        self.lati: list = [[] for _ in range(8)]  # 8 pile
        self.angoli: list = [[] for _ in range(2)]  # 2 pile
        self.rimaste: int = 0  # contatore
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # treccia: n_carte (19)
        self.treccia.extend(_carte[_pos:_pos + 19])
        _pos += 19
        # lati: per_pila (1)
        for _i in range(len(self.lati)):
            self.lati[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # angoli: per_pila (1)
        for _i in range(len(self.angoli)):
            self.angoli[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # basi: a_giro (1)
        for _i in range(1):  # una carta per pila, a giro
            self.basi[_i % len(self.basi)].append(_carte[_pos + _i])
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
                    "type": "s_treccia_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "treccia": list(getattr(self, "treccia", [])),
                        "lati": [list(c) for c in getattr(self, "lati", [])],
                        "angoli": [list(c) for c in getattr(self, "angoli", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA treccia_base         cima(zona)(treccia) -> ogni_pila(zona)(basi)  SE costruzione o valore_delle_basi  PAR sale,stesso_seme,giro,massimo:13  EFF nessuno
    # MOSSA lato_base            ogni_pila(zona)(lati) -> ogni_pila(zona)(basi)  SE costruzione o valore_delle_basi  PAR sale,stesso_seme,giro,massimo:13  EFF nessuno
    # MOSSA angolo_base          ogni_pila(zona)(angoli) -> ogni_pila(zona)(basi)  SE costruzione o valore_delle_basi  PAR sale,stesso_seme,giro,massimo:13  EFF nessuno
    # MOSSA pozzo_base           pozzo(pozzo) -> ogni_pila(zona)(basi)  SE costruzione o valore_delle_basi  PAR sale,stesso_seme,giro,massimo:13  EFF nessuno
    # MOSSA treccia_angolo       cima(zona)(treccia) -> ogni_pila(zona)(angoli)  SE zona_vuota  EFF nessuno
    # MOSSA pozzo_lato           pozzo(pozzo) -> ogni_pila(zona)(lati)  SE zona_vuota  EFF nessuno
    # MOSSA pozzo_angolo         pozzo(pozzo) -> ogni_pila(zona)(angoli)  SE zona_vuota  EFF nessuno
    # MOSSA tallone_lato         cima(zona)(tallone) -> ogni_pila(zona)(lati)  SE zona_vuota  EFF nessuno
    # MOSSA tallone_angolo       cima(zona)(tallone) -> ogni_pila(zona)(angoli)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone_n
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se basi_complete(basi)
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

    def _mosse_treccia_base(self, stato) -> list:
        """Mosse legali: treccia_base - cima(zona)(treccia) -> ogni_pila(zona)(basi) se costruzione o valore_delle_basi"""
        mosse = []
        _sorgenti = [(None, self.treccia, 1)] if self.treccia else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p)):
                    mosse.append(('treccia_base', _i_da, _k, _i_a))
        return mosse

    def _applica_treccia_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.treccia
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_lato_base(self, stato) -> list:
        """Mosse legali: lato_base - ogni_pila(zona)(lati) -> ogni_pila(zona)(basi) se costruzione o valore_delle_basi"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.lati) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p)):
                    mosse.append(('lato_base', _i_da, _k, _i_a))
        return mosse

    def _applica_lato_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.lati[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_angolo_base(self, stato) -> list:
        """Mosse legali: angolo_base - ogni_pila(zona)(angoli) -> ogni_pila(zona)(basi) se costruzione o valore_delle_basi"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.angoli) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p)):
                    mosse.append(('angolo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_angolo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.angoli[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> ogni_pila(zona)(basi) se costruzione o valore_delle_basi"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p)):
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_treccia_angolo(self, stato) -> list:
        """Mosse legali: treccia_angolo - cima(zona)(treccia) -> ogni_pila(zona)(angoli) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.treccia, 1)] if self.treccia else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.angoli))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('treccia_angolo', _i_da, _k, _i_a))
        return mosse

    def _applica_treccia_angolo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.treccia
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.angoli[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_lato(self, stato) -> list:
        """Mosse legali: pozzo_lato - pozzo(pozzo) -> ogni_pila(zona)(lati) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.lati))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_lato', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_lato(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.lati[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_angolo(self, stato) -> list:
        """Mosse legali: pozzo_angolo - pozzo(pozzo) -> ogni_pila(zona)(angoli) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.angoli))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_angolo', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_angolo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.angoli[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_lato(self, stato) -> list:
        """Mosse legali: tallone_lato - cima(zona)(tallone) -> ogni_pila(zona)(lati) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.lati))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('tallone_lato', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_lato(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.lati[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_angolo(self, stato) -> list:
        """Mosse legali: tallone_angolo - cima(zona)(tallone) -> ogni_pila(zona)(angoli) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.angoli))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('tallone_angolo', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_angolo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.angoli[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        if self.pozzo and self._giri_pesca < self.N_ROUND:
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
        mosse += self._mosse_treccia_base(stato)
        mosse += self._mosse_lato_base(stato)
        mosse += self._mosse_angolo_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_treccia_angolo(stato)
        mosse += self._mosse_pozzo_lato(stato)
        mosse += self._mosse_pozzo_angolo(stato)
        mosse += self._mosse_tallone_lato(stato)
        mosse += self._mosse_tallone_angolo(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'treccia_base':
            stato = self._applica_treccia_base(stato, mossa)
        elif tipo == 'lato_base':
            stato = self._applica_lato_base(stato, mossa)
        elif tipo == 'angolo_base':
            stato = self._applica_angolo_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'treccia_angolo':
            stato = self._applica_treccia_angolo(stato, mossa)
        elif tipo == 'pozzo_lato':
            stato = self._applica_pozzo_lato(stato, mossa)
        elif tipo == 'pozzo_angolo':
            stato = self._applica_pozzo_angolo(stato, mossa)
        elif tipo == 'tallone_lato':
            stato = self._applica_tallone_lato(stato, mossa)
        elif tipo == 'tallone_angolo':
            stato = self._applica_tallone_angolo(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi': [list(_p) for _p in self.basi],
            'treccia': list(self.treccia),
            'lati': [list(_p) for _p in self.lati],
            'angoli': [list(_p) for _p in self.angoli],
            'rimaste': self.rimaste,
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi = [list(_p) for _p in salvato['basi']]
        self.treccia = list(salvato['treccia'])
        self.lati = [list(_p) for _p in salvato['lati']]
        self.angoli = [list(_p) for _p in salvato['angoli']]
        self.rimaste = salvato['rimaste']
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.basi)), tuple(self.treccia), tuple(map(tuple, self.lati)), tuple(map(tuple, self.angoli)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() == 0) and not (not mosse_totali) and mosse_totali:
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
            if self._carte_rimaste() == 0:  # vittoria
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

    engine = GameEngine(game_class=TrecciaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Treccia_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 281, 317
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.68), max(_sc, 1.06)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(56 * _sc)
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
    _pozzo_x0 = margin_x + int((41 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(56 * _sc)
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

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((86 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(207 * _sc), int(56 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 8, CARD_W + 4), 0
    _basi_nc, _basi_dr = 8, 0   # una sola fila
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    for _ci in range(8):
        _col = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_x0 + (_ci % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_ci // _basi_nc) * _basi_dr + _ci * _basi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── treccia (pila) ──
    _treccia_x0 = margin_x + int((86 - BB_X) * _sx)
    _treccia_y0 = margin_y + int((80 - BB_Y) * _sy)
    _treccia_w, _treccia_h = int(118 * _sc), int(249 * _sc)
    _treccia_dx, _treccia_dy = max(_treccia_w // 5, CARD_W + 4), 0
    _treccia_nc, _treccia_dr = 5, 0   # una sola fila
    treccia_raw = data.get("treccia", [])
    _treccia_lst = treccia_raw if isinstance(treccia_raw, list) else []
    _treccia_top = _treccia_lst[-1] if _treccia_lst else None
    nodi.append({
        "carta":      _treccia_top,
        "x":          _treccia_x0,
        "y":          _treccia_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _treccia_top is None,
        "depth":      len(_treccia_lst),
        "carte":      len(_treccia_lst),   # numero di carte (opzione del tavolo)
    })

    # ── lati (griglia) ──
    _lati_x0 = margin_x + int((12 - BB_X) * _sx)
    _lati_y0 = margin_y + int((80 - BB_Y) * _sy)
    _lati_w, _lati_h = int(74 * _sc), int(213 * _sc)
    _lati_nc = 2   # pile per riga
    _lati_dx, _lati_dy = max(_lati_w // _lati_nc, CARD_W + 4), 0
    _lati_dr = max(_lati_h // 4, CARD_H + 4)   # passo tra le righe
    lati_raw = data.get("lati", [])
    _lati_lst = lati_raw if isinstance(lati_raw, list) else []
    for _ci in range(8):
        _col = _lati_lst[_ci] if _ci < len(_lati_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _lati_x0 + (_ci % _lati_nc) * _lati_dx,
            "y":          _lati_y0 + (_ci // _lati_nc) * _lati_dr + _ci * _lati_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── angoli (griglia) ──
    _angoli_x0 = margin_x + int((120 - BB_X) * _sx)
    _angoli_y0 = margin_y + int((80 - BB_Y) * _sy)
    _angoli_w, _angoli_h = int(59 * _sc), int(213 * _sc)
    _angoli_dx, _angoli_dy = max(_angoli_w // 2, CARD_W + 4), 0
    _angoli_nc, _angoli_dr = 2, 0   # una sola fila
    angoli_raw = data.get("angoli", [])
    _angoli_lst = angoli_raw if isinstance(angoli_raw, list) else []
    for _ci in range(2):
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((256 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((256 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(24 * _sc), int(24 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina non dice quanti semi o mazzi sono presenti nelle basi: con 8 basi e 104 carte si assumono due basi per seme. Ogni base prende il seme dalla prima carta posata; le 7 basi vuote si aprono con una carta del valore della prima base, di qualsiasi seme (nel formato, valore_delle_basi unito a costruzione con stesso_seme).", "La pagina mette due carte di traverso alle estremità delle colonne: si assumono due caselle d'angolo da una carta. Le due colonne da 4 sono 8 caselle laterali, per un totale di 10 caselle più la treccia di 19 carte (29 carte), più la carta della prima base (30).", "L'ordine della distribuzione (treccia, caselle laterali, angoli, prima base, poi il tallone) e quale carta della treccia sia l'ultima non sono dichiarati dalla pagina: si assume che l'ultima carta data alla treccia sia la libera. Il disegno non è leggibile nel testo.", "La pagina dice che le caselle libere «si colmano» dal tallone; il pozzo è usabile «in qualsiasi momento». Si assume che per riempire una casella vuota si preferisca la cima del pozzo, poi il tallone. Il riempimento non è reso obbligatorio, perché con più mosse possibili il giocatore sceglie.", "La priorità delle mosse scelta è: verso le basi (treccia, caselle, pozzo), treccia verso una casella d'angolo vuota, riempimento delle caselle vuote, e per ultima la pesca dal tallone. La pagina non dà un ordine.", "La ripetizione indicata dalla pagina è letta come due ribaltamenti del pozzo senza mescolare (tre passate in tutto), coerente con le tre smazzate indicate. Il parametro n_round vale 2 di partenza.", "Le caselle dei lati accettano carte solo dal tallone o dal pozzo e le loro carte vanno solo sulle basi; solo le caselle d'angolo accettano anche carte dalla treccia, come dice la pagina.", "La sequenza a cerchio chiuso delle basi è resa con la costruzione sale con giro (dopo il Re l'Asso) e massimo di 13 carte per base.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce)."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: treccia di 19 carte; 8 caselle laterali e 2 caselle d'angolo con una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 74 carte coperte.\n- Altre zone: 8 basi, una con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima della treccia, tutte quelle delle caselle e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dal valore di partenza in salita, fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle caselle non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una casella vuota va una carta del pozzo o del tallone; in una d'angolo anche l'ultima della treccia.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire una casella vuota non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: treccia di 19 carte; 8 caselle laterali e 2 caselle d'angolo con una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 74 carte coperte.\n- Altre zone: 8 basi, una con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima della treccia, tutte quelle delle caselle e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dal valore di partenza in salita, fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle caselle non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una casella vuota va una carta del pozzo o del tallone; in una d'angolo anche l'ultima della treccia.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire una casella vuota non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Treccia", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La pagina dice che le caselle libere «si colmano» dal tallone; il pozzo è usabile «in qualsiasi momento». Si assume che per riempire una casella vuota si preferisca la cima del pozzo, poi il tallone. Il riempimento non è reso obbligatorio, perché con più mosse possibili il giocatore sceglie.", "modifiche": [["q", "pozzo_lato", "obbligatoria"], ["q", "pozzo_angolo", "obbligatoria"], ["q", "tallone_lato", "obbligatoria"], ["q", "tallone_angolo", "obbligatoria"]], "frasi": [["La pagina dice che le caselle libere «si colmano» dal tallone; il pozzo è usabile «in qualsiasi momento». Si assume che per riempire una casella vuota si preferisca la cima del pozzo, poi il tallone. Il riempimento non è reso obbligatorio, perché con più mosse possibili il giocatore sceglie.", "Risposta «No»: riempire le caselle vuote è obbligatorio."]]}, {"assunzione": "La ripetizione indicata dalla pagina è letta come due ribaltamenti del pozzo senza mescolare (tre passate in tutto), coerente con le tre smazzate indicate. Il parametro n_round vale 2 di partenza.", "modifiche": [["p", "n_round", {"default": 1}]], "frasi": [["La ripetizione indicata dalla pagina è letta come due ribaltamenti del pozzo senza mescolare (tre passate in tutto), coerente con le tre smazzate indicate. Il parametro n_round vale 2 di partenza.", "Risposta «No»: un solo ribaltamento (due passaggi in tutto)."]]}], "note": ["La priorità delle mosse scelta è: verso le basi (treccia, caselle, pozzo), treccia verso una casella d'angolo vuota, riempimento delle caselle vuote, e per ultima la pesca dal tallone. La pagina non dà un ordine.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 56, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 56, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 41, "y": 12}, {"h": 56, "label": "Basi", "nome": "basi", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 207, "x": 86, "y": 12}, {"h": 249, "label": "Treccia", "nome": "treccia", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 118, "x": 86, "y": 80}, {"h": 213, "label": "Caselle laterali", "nome": "lati", "props": {"n": 8, "n_cols": 2, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 74, "x": 12, "y": 80}, {"h": 213, "label": "Caselle d'angolo", "nome": "angoli", "props": {"n": 2, "tipo_zona": "griglia"}, "tipo": "colonna", "w": 59, "x": 120, "y": 80}, {"h": 24, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 24, "x": 256, "y": 256}], "distrib": [{"carte": 19, "coperte": "nessuna", "schema": "n_carte", "zona": "treccia"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "lati"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "angoli"}, {"carte": 1, "coperte": "nessuna", "schema": "a_giro", "zona": "basi"}, {"carte": 74, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: treccia di 19 carte; 8 caselle laterali e 2 caselle d'angolo con una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 74 carte coperte.\n- Altre zone: 8 basi, una con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima della treccia, tutte quelle delle caselle e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dal valore di partenza in salita, fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle caselle non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una casella vuota va una carta del pozzo o del tallone; in una d'angolo anche l'ultima della treccia.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire una casella vuota non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Treccia_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "valore_delle_basi", "da": "cima(zona)", "da_zona": "treccia", "effetto": "nessuno", "nome": "treccia_base", "op": "o", "param": "sale,stesso_seme,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "valore_delle_basi", "da": "ogni_pila(zona)", "da_zona": "lati", "effetto": "nessuno", "nome": "lato_base", "op": "o", "param": "sale,stesso_seme,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "valore_delle_basi", "da": "ogni_pila(zona)", "da_zona": "angoli", "effetto": "nessuno", "nome": "angolo_base", "op": "o", "param": "sale,stesso_seme,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "valore_delle_basi", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "o", "param": "sale,stesso_seme,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "angoli", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "treccia", "effetto": "nessuno", "nome": "treccia_angolo", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "lati", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_lato", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "angoli", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_angolo", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "lati", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_lato", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "angoli", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_angolo", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ribaltamenti del pozzo", "max": 9, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Basi", "n": 8, "nome": "basi", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Treccia", "nome": "treccia", "tipo": "pila"}, {"etichetta": "Caselle laterali", "n": 8, "nome": "lati", "tipo": "griglia"}, {"etichetta": "Caselle d'angolo", "n": 2, "nome": "angoli", "tipo": "griglia"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
