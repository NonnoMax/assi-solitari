from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Herring_Bone_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: treccia di 21 carte.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 82 carte coperte.\n"
        "- Altre zone: 8 basi, la prima con una carta che dà il valore di partenza a tutte; 4 celle della treccia, 8 celle libere e pozzo, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima della treccia, quelle delle celle e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: l'ultima della treccia va in una delle sue 4 celle, la cima del pozzo in una cella qualsiasi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: una cella vuota tiene una carta sola; riempirla non è obbligatorio.\n"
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
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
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
                "nome": "basi_a",
                "tipo": "basi_seme",
                "etichetta": "Basi (prima serie)"
            },
            {
                "nome": "celle",
                "tipo": "griglia",
                "etichetta": "Celle libere",
                "n": 8
            },
            {
                "nome": "treccia",
                "tipo": "pila",
                "etichetta": "Treccia"
            },
            {
                "nome": "celle_treccia",
                "tipo": "griglia",
                "etichetta": "Celle della treccia",
                "n": 4
            },
            {
                "nome": "basi_b",
                "tipo": "basi_seme",
                "etichetta": "Basi (seconda serie)"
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
    "id": "analizzatore/S_Herring_Bone_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class HerringBoneWiz:
    """Logica di una singola partita a S_Herring_Bone_wiz."""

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
        self.basi_a: dict = {s: [] for s in semi}  # basi per seme
        self.celle: list = [[] for _ in range(8)]  # 8 pile
        self.treccia: list = []  # pila singola
        self.celle_treccia: list = [[] for _ in range(4)]  # 4 pile
        self.basi_b: dict = {s: [] for s in semi}  # basi per seme
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        self._valore_base = 1  # valore da cui partono le basi (prima_carta)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # treccia: n_carte (21)
        self.treccia.extend(_carte[_pos:_pos + 21])
        _pos += 21
        # basi_a: prima_carta (1)
        _c = _carte[_pos]  # la prima carta va sulla base del suo seme
        _pos += 1
        self.basi_a[_c[1]].append(_c)
        self._valore_base = self._rango(_c)  # le basi partono da questo valore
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
                    "type": "s_herring_bone_wiz",
                    "data": {
                        "basi_a": {s: list(v) for s, v in getattr(self, "basi_a", {}).items()},
                        "celle": [list(c) for c in getattr(self, "celle", [])],
                        "treccia": list(getattr(self, "treccia", [])),
                        "celle_treccia": [list(c) for c in getattr(self, "celle_treccia", [])],
                        "basi_b": {s: list(v) for s, v in getattr(self, "basi_b", {}).items()},
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA treccia_base_a       cima(zona)(treccia) -> base_del_seme(zona)(basi_a)  SE sale_dalla_base  EFF nessuno
    # MOSSA treccia_base_b       cima(zona)(treccia) -> base_del_seme(zona)(basi_b)  SE sale_dalla_base  EFF nessuno
    # MOSSA cella_treccia_base_a ogni_pila(zona)(celle_treccia) -> base_del_seme(zona)(basi_a)  SE sale_dalla_base  EFF nessuno
    # MOSSA cella_treccia_base_b ogni_pila(zona)(celle_treccia) -> base_del_seme(zona)(basi_b)  SE sale_dalla_base  EFF nessuno
    # MOSSA cella_base_a         ogni_pila(zona)(celle) -> base_del_seme(zona)(basi_a)  SE sale_dalla_base  EFF nessuno
    # MOSSA cella_base_b         ogni_pila(zona)(celle) -> base_del_seme(zona)(basi_b)  SE sale_dalla_base  EFF nessuno
    # MOSSA pozzo_base_a         pozzo(pozzo) -> base_del_seme(zona)(basi_a)  SE sale_dalla_base  EFF nessuno
    # MOSSA pozzo_base_b         pozzo(pozzo) -> base_del_seme(zona)(basi_b)  SE sale_dalla_base  EFF nessuno
    # MOSSA treccia_cella        cima(zona)(treccia) -> ogni_pila(zona)(celle_treccia)  SE zona_vuota  EFF nessuno
    # MOSSA pozzo_cella          pozzo(pozzo) -> ogni_pila(zona)(celle)  SE zona_vuota  EFF nessuno
    # MOSSA pozzo_cella_treccia  pozzo(pozzo) -> ogni_pila(zona)(celle_treccia)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone_n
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

    def _mosse_treccia_base_a(self, stato) -> list:
        """Mosse legali: treccia_base_a - cima(zona)(treccia) -> base_del_seme(zona)(basi_a) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(None, self.treccia, 1)] if self.treccia else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('treccia_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_treccia_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.treccia
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_treccia_base_b(self, stato) -> list:
        """Mosse legali: treccia_base_b - cima(zona)(treccia) -> base_del_seme(zona)(basi_b) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(None, self.treccia, 1)] if self.treccia else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('treccia_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_treccia_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.treccia
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_cella_treccia_base_a(self, stato) -> list:
        """Mosse legali: cella_treccia_base_a - ogni_pila(zona)(celle_treccia) -> base_del_seme(zona)(basi_a) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle_treccia) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('cella_treccia_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_cella_treccia_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle_treccia[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_cella_treccia_base_b(self, stato) -> list:
        """Mosse legali: cella_treccia_base_b - ogni_pila(zona)(celle_treccia) -> base_del_seme(zona)(basi_b) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle_treccia) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('cella_treccia_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_cella_treccia_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle_treccia[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_cella_base_a(self, stato) -> list:
        """Mosse legali: cella_base_a - ogni_pila(zona)(celle) -> base_del_seme(zona)(basi_a) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('cella_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_cella_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_cella_base_b(self, stato) -> list:
        """Mosse legali: cella_base_b - ogni_pila(zona)(celle) -> base_del_seme(zona)(basi_b) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('cella_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_cella_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_a(self, stato) -> list:
        """Mosse legali: pozzo_base_a - pozzo(pozzo) -> base_del_seme(zona)(basi_a) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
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
        """Mosse legali: pozzo_base_b - pozzo(pozzo) -> base_del_seme(zona)(basi_b) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('pozzo_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_treccia_cella(self, stato) -> list:
        """Mosse legali: treccia_cella - cima(zona)(treccia) -> ogni_pila(zona)(celle_treccia) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.treccia, 1)] if self.treccia else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.celle_treccia))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('treccia_cella', _i_da, _k, _i_a))
        return mosse

    def _applica_treccia_cella(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.treccia
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.celle_treccia[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_cella(self, stato) -> list:
        """Mosse legali: pozzo_cella - pozzo(pozzo) -> ogni_pila(zona)(celle) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.celle))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_cella', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_cella(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.celle[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_cella_treccia(self, stato) -> list:
        """Mosse legali: pozzo_cella_treccia - pozzo(pozzo) -> ogni_pila(zona)(celle_treccia) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.celle_treccia))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_cella_treccia', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_cella_treccia(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.celle_treccia[_i_a].extend(_carte)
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
        mosse += self._mosse_treccia_base_a(stato)
        mosse += self._mosse_treccia_base_b(stato)
        mosse += self._mosse_cella_treccia_base_a(stato)
        mosse += self._mosse_cella_treccia_base_b(stato)
        mosse += self._mosse_cella_base_a(stato)
        mosse += self._mosse_cella_base_b(stato)
        mosse += self._mosse_pozzo_base_a(stato)
        mosse += self._mosse_pozzo_base_b(stato)
        mosse += self._mosse_treccia_cella(stato)
        mosse += self._mosse_pozzo_cella(stato)
        mosse += self._mosse_pozzo_cella_treccia(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'treccia_base_a':
            stato = self._applica_treccia_base_a(stato, mossa)
        elif tipo == 'treccia_base_b':
            stato = self._applica_treccia_base_b(stato, mossa)
        elif tipo == 'cella_treccia_base_a':
            stato = self._applica_cella_treccia_base_a(stato, mossa)
        elif tipo == 'cella_treccia_base_b':
            stato = self._applica_cella_treccia_base_b(stato, mossa)
        elif tipo == 'cella_base_a':
            stato = self._applica_cella_base_a(stato, mossa)
        elif tipo == 'cella_base_b':
            stato = self._applica_cella_base_b(stato, mossa)
        elif tipo == 'pozzo_base_a':
            stato = self._applica_pozzo_base_a(stato, mossa)
        elif tipo == 'pozzo_base_b':
            stato = self._applica_pozzo_base_b(stato, mossa)
        elif tipo == 'treccia_cella':
            stato = self._applica_treccia_cella(stato, mossa)
        elif tipo == 'pozzo_cella':
            stato = self._applica_pozzo_cella(stato, mossa)
        elif tipo == 'pozzo_cella_treccia':
            stato = self._applica_pozzo_cella_treccia(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_a': {_s: list(_p) for _s, _p in self.basi_a.items()},
            'celle': [list(_p) for _p in self.celle],
            'treccia': list(self.treccia),
            'celle_treccia': [list(_p) for _p in self.celle_treccia],
            'basi_b': {_s: list(_p) for _s, _p in self.basi_b.items()},
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.basi_a = {_s: list(_p) for _s, _p in salvato['basi_a'].items()}
        self.celle = [list(_p) for _p in salvato['celle']]
        self.treccia = list(salvato['treccia'])
        self.celle_treccia = [list(_p) for _p in salvato['celle_treccia']]
        self.basi_b = {_s: list(_p) for _s, _p in salvato['basi_b'].items()}
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_a.values()), tuple(map(tuple, self.celle)), tuple(self.treccia), tuple(map(tuple, self.celle_treccia)), tuple(tuple(_p) for _p in self.basi_b.values()), tuple(self.tallone), tuple(self.pozzo),)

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

    engine = GameEngine(game_class=HerringBoneWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Herring_Bone_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.64)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_a (basi_seme) ──
    _basi_a_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_a_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_a_w, _basi_a_h = int(40 * _sc), int(284 * _sc)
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

    # ── celle (griglia) ──
    _celle_x0 = margin_x + int((53 - BB_X) * _sx)
    _celle_y0 = margin_y + int((12 - BB_Y) * _sy)
    _celle_w, _celle_h = int(65 * _sc), int(284 * _sc)
    _celle_nc = 2   # pile per riga
    _celle_dx, _celle_dy = max(_celle_w // _celle_nc, CARD_W + 4), 0
    _celle_dr = max(_celle_h // 4, CARD_H + 4)   # passo tra le righe
    celle_raw = data.get("celle", [])
    _celle_lst = celle_raw if isinstance(celle_raw, list) else []
    for _ci in range(8):
        _col = _celle_lst[_ci] if _ci < len(_celle_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _celle_x0 + (_ci % _celle_nc) * _celle_dx,
            "y":          _celle_y0 + (_ci // _celle_nc) * _celle_dr + _ci * _celle_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── treccia (pila) ──
    _treccia_x0 = margin_x + int((136 - BB_X) * _sx)
    _treccia_y0 = margin_y + int((12 - BB_Y) * _sy)
    _treccia_w, _treccia_h = int(41 * _sc), int(267 * _sc)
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

    # ── celle_treccia (griglia) ──
    _celle_treccia_x0 = margin_x + int((195 - BB_X) * _sx)
    _celle_treccia_y0 = margin_y + int((83 - BB_Y) * _sy)
    _celle_treccia_w, _celle_treccia_h = int(65 * _sc), int(142 * _sc)
    _celle_treccia_nc = 2   # pile per riga
    _celle_treccia_dx, _celle_treccia_dy = max(_celle_treccia_w // _celle_treccia_nc, CARD_W + 4), 0
    _celle_treccia_dr = max(_celle_treccia_h // 2, CARD_H + 4)   # passo tra le righe
    celle_treccia_raw = data.get("celle_treccia", [])
    _celle_treccia_lst = celle_treccia_raw if isinstance(celle_treccia_raw, list) else []
    for _ci in range(4):
        _col = _celle_treccia_lst[_ci] if _ci < len(_celle_treccia_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _celle_treccia_x0 + (_ci % _celle_treccia_nc) * _celle_treccia_dx,
            "y":          _celle_treccia_y0 + (_ci // _celle_treccia_nc) * _celle_treccia_dr + _ci * _celle_treccia_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi_b (basi_seme) ──
    _basi_b_x0 = margin_x + int((278 - BB_X) * _sx)
    _basi_b_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_b_w, _basi_b_h = int(40 * _sc), int(284 * _sc)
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
    _tallone_x0 = margin_x + int((121 - BB_X) * _sx)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((165 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((296 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le celle sono 12 in tutto: la pagina dice «six free cells to the left and to the right», inteso come sei per lato. Di queste, 4 sono collegate alla treccia e 8 sono normali.", "Tutte le celle partono vuote (la pagina non dice di riempirle alla distribuzione).", "Il valore di partenza delle basi è quello della carta distribuita dopo la treccia: la pagina dice solo che le 8 basi sono circolari (wrap-around).", "Le basi si costruiscono per seme e solo in salita, con l'Asso dopo il Re: la pagina non indica né il seme né il verso. In altre versioni il giocatore sceglie se salire o scendere.", "Dal tallone si gira una carta alla volta sul pozzo, con due ribaltamenti (tre passaggi): la pagina nomina il pozzo ma non dice come si pesca né quante volte.", "La carta della treccia va solo nelle 4 celle collegate; le carte del pozzo vanno in tutte le 12 celle. Dalle celle le carte vanno solo sulle basi.", "La condizione posta dalla pagina sull'ultima carta della treccia (che non possa salire su una base) è intesa come indicazione d'uso: si può metterla in cella anche se andrebbe su una base, ma la mossa verso le basi ha la priorità.", "Una cella della treccia vuota non si riempie automaticamente: è il giocatore a decidere quando.", "Disposizione sul tavolo semplificata: le 8 celle normali stanno a sinistra della treccia e le 4 collegate a destra."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: treccia di 21 carte.\n- Carte coperte: nessuna.\n- Tallone: 82 carte coperte.\n- Altre zone: 8 basi, la prima con una carta che dà il valore di partenza a tutte; 4 celle della treccia, 8 celle libere e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima della treccia, quelle delle celle e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: l'ultima della treccia va in una delle sue 4 celle, la cima del pozzo in una cella qualsiasi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una cella vuota tiene una carta sola; riempirla non è obbligatorio.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: treccia di 21 carte.\n- Carte coperte: nessuna.\n- Tallone: 82 carte coperte.\n- Altre zone: 8 basi, la prima con una carta che dà il valore di partenza a tutte; 4 celle della treccia, 8 celle libere e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima della treccia, quelle delle celle e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: l'ultima della treccia va in una delle sue 4 celle, la cima del pozzo in una cella qualsiasi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una cella vuota tiene una carta sola; riempirla non è obbligatorio.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Herring-Bone_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Herring-Bone (Treccia)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La carta della treccia va solo nelle 4 celle collegate; le carte del pozzo vanno in tutte le 12 celle. Dalle celle le carte vanno solo sulle basi.", "modifiche": [["-m", "pozzo_cella_treccia"]], "frasi": [["La carta della treccia va solo nelle 4 celle collegate; le carte del pozzo vanno in tutte le 12 celle. Dalle celle le carte vanno solo sulle basi.", "Risposta «No»: le carte del pozzo vanno solo nelle 8 celle normali."]]}, {"assunzione": "Dal tallone si gira una carta alla volta sul pozzo, con due ribaltamenti (tre passaggi): la pagina nomina il pozzo ma non dice come si pesca né quante volte.", "modifiche": [["p", "n_round", {"default": 1}]], "frasi": [["Dal tallone si gira una carta alla volta sul pozzo, con due ribaltamenti (tre passaggi): la pagina nomina il pozzo ma non dice come si pesca né quante volte.", "Risposta «No»: un solo ribaltamento (due passaggi in tutto)."]]}], "note": ["Disposizione sul tavolo semplificata: le 8 celle normali stanno a sinistra della treccia e le 4 collegate a destra."]}, "builder_originale": {"codice": "def build_s_herring_bone_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Herring_Bone_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 306, 355\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.76), max(_sc, 0.64)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── basi_a (basi_seme) ──\n    _basi_a_x0 = margin_x + int((12 - BB_X) * _sx)\n    _basi_a_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_a_w, _basi_a_h = int(40 * _sc), int(284 * _sc)\n    _basi_a_dx, _basi_a_dy = max(_basi_a_w // 4, CARD_W + 4), 0\n    _basi_a_nc, _basi_a_dr = 4, 0   # una sola fila\n    basi_a_raw = data.get(\"basi_a\", {})\n    _semi_ord_basi_a = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_a):\n        _p = basi_a_raw.get(_s, []) if isinstance(basi_a_raw, dict) \\\n            else (basi_a_raw[_i] if _i < len(basi_a_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_a_x0 + (_i % _basi_a_nc) * _basi_a_dx,\n            \"y\":          _basi_a_y0 + (_i // _basi_a_nc) * _basi_a_dr + _i * _basi_a_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── celle (griglia) ──\n    _celle_x0 = margin_x + int((53 - BB_X) * _sx)\n    _celle_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _celle_w, _celle_h = int(65 * _sc), int(284 * _sc)\n    _celle_nc = 2   # pile per riga\n    _celle_dx, _celle_dy = max(_celle_w // _celle_nc, CARD_W + 4), 0\n    _celle_dr = max(_celle_h // 4, CARD_H + 4)   # passo tra le righe\n    celle_raw = data.get(\"celle\", [])\n    _celle_lst = celle_raw if isinstance(celle_raw, list) else []\n    for _ci in range(8):\n        _col = _celle_lst[_ci] if _ci < len(_celle_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _celle_x0 + (_ci % _celle_nc) * _celle_dx,\n            \"y\":          _celle_y0 + (_ci // _celle_nc) * _celle_dr + _ci * _celle_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── treccia (pila) ──\n    _treccia_x0 = margin_x + int((136 - BB_X) * _sx)\n    _treccia_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _treccia_w, _treccia_h = int(41 * _sc), int(267 * _sc)\n    _treccia_dx, _treccia_dy = max(_treccia_w // 5, CARD_W + 4), 0\n    _treccia_nc, _treccia_dr = 5, 0   # una sola fila\n    treccia_raw = data.get(\"treccia\", [])\n    _treccia_lst = treccia_raw if isinstance(treccia_raw, list) else []\n    _treccia_top = _treccia_lst[-1] if _treccia_lst else None\n    nodi.append({\n        \"carta\":      _treccia_top,\n        \"x\":          _treccia_x0,\n        \"y\":          _treccia_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _treccia_top is None,\n        \"depth\":      len(_treccia_lst),\n        \"carte\":      len(_treccia_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── celle_treccia (griglia) ──\n    _celle_treccia_x0 = margin_x + int((195 - BB_X) * _sx)\n    _celle_treccia_y0 = margin_y + int((83 - BB_Y) * _sy)\n    _celle_treccia_w, _celle_treccia_h = int(65 * _sc), int(142 * _sc)\n    _celle_treccia_nc = 2   # pile per riga\n    _celle_treccia_dx, _celle_treccia_dy = max(_celle_treccia_w // _celle_treccia_nc, CARD_W + 4), 0\n    _celle_treccia_dr = max(_celle_treccia_h // 2, CARD_H + 4)   # passo tra le righe\n    celle_treccia_raw = data.get(\"celle_treccia\", [])\n    _celle_treccia_lst = celle_treccia_raw if isinstance(celle_treccia_raw, list) else []\n    for _ci in range(4):\n        _col = _celle_treccia_lst[_ci] if _ci < len(_celle_treccia_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _celle_treccia_x0 + (_ci % _celle_treccia_nc) * _celle_treccia_dx,\n            \"y\":          _celle_treccia_y0 + (_ci // _celle_treccia_nc) * _celle_treccia_dr + _ci * _celle_treccia_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── basi_b (basi_seme) ──\n    _basi_b_x0 = margin_x + int((278 - BB_X) * _sx)\n    _basi_b_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_b_w, _basi_b_h = int(40 * _sc), int(284 * _sc)\n    _basi_b_dx, _basi_b_dy = max(_basi_b_w // 4, CARD_W + 4), 0\n    _basi_b_nc, _basi_b_dr = 4, 0   # una sola fila\n    basi_b_raw = data.get(\"basi_b\", {})\n    _semi_ord_basi_b = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_b):\n        _p = basi_b_raw.get(_s, []) if isinstance(basi_b_raw, dict) \\\n            else (basi_b_raw[_i] if _i < len(basi_b_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_b_x0 + (_i % _basi_b_nc) * _basi_b_dx,\n            \"y\":          _basi_b_y0 + (_i // _basi_b_nc) * _basi_b_dr + _i * _basi_b_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((121 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((296 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(71 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((165 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((296 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_s_herring_bone_wiz"}, "designer": [{"h": 284, "label": "Basi (prima serie)", "nome": "basi_a", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 12, "y": 12}, {"h": 284, "label": "Celle libere", "nome": "celle", "props": {"n": 8, "n_cols": 2, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 65, "x": 53, "y": 12}, {"h": 267, "label": "Treccia", "nome": "treccia", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 41, "x": 136, "y": 12}, {"h": 142, "label": "Celle della treccia", "nome": "celle_treccia", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 65, "x": 195, "y": 83}, {"h": 284, "label": "Basi (seconda serie)", "nome": "basi_b", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 278, "y": 12}, {"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 121, "y": 296}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 165, "y": 296}], "distrib": [{"carte": 21, "coperte": "nessuna", "schema": "n_carte", "zona": "treccia"}, {"carte": 1, "coperte": "nessuna", "schema": "prima_carta", "zona": "basi_a"}, {"carte": 82, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: treccia di 21 carte.\n- Carte coperte: nessuna.\n- Tallone: 82 carte coperte.\n- Altre zone: 8 basi, la prima con una carta che dà il valore di partenza a tutte; 4 celle della treccia, 8 celle libere e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima della treccia, quelle delle celle e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: l'ultima della treccia va in una delle sue 4 celle, la cima del pozzo in una cella qualsiasi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una cella vuota tiene una carta sola; riempirla non è obbligatorio.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Herring_Bone_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "treccia", "effetto": "nessuno", "nome": "treccia_base_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "treccia", "effetto": "nessuno", "nome": "treccia_base_b", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "celle_treccia", "effetto": "nessuno", "nome": "cella_treccia_base_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "celle_treccia", "effetto": "nessuno", "nome": "cella_treccia_base_b", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "cella_base_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "cella_base_b", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_b", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "celle_treccia", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "treccia", "effetto": "nessuno", "nome": "treccia_cella", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "celle", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_cella", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "celle_treccia", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_cella_treccia", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ribaltamenti del pozzo", "max": 9, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Basi (prima serie)", "nome": "basi_a", "tipo": "basi_seme"}, {"etichetta": "Celle libere", "n": 8, "nome": "celle", "tipo": "griglia"}, {"etichetta": "Treccia", "nome": "treccia", "tipo": "pila"}, {"etichetta": "Celle della treccia", "n": 4, "nome": "celle_treccia", "tipo": "griglia"}, {"etichetta": "Basi (seconda serie)", "nome": "basi_b", "tipo": "basi_seme"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}]}
