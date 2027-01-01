from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Zodiac_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (3).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 24 pile a cerchio, lo zodiaco, una carta ciascuna.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 72 carte coperte.\n"
        "- Altre zone: 8 celle di riserva, l'equatore, con una carta ciascuna; pozzo e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: prima fase: le carte dell'equatore e la cima del pozzo; seconda fase: le carte dell'equatore e l'ultima di ogni pila dello zodiaco.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: nella prima fase, sulle pile dello zodiaco per seme, in salita o in discesa; nella seconda solo sulle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una cella vuota dell'equatore va la cima del pozzo.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: la seconda fase comincia quando tallone e pozzo sono finiti; solo allora le carte vanno sulle basi.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: Asso e Re non sono vicini; riempire una cella vuota non è obbligatorio.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_round", "etichetta": "Max ribaltamenti", "tipo": "intero", "min": 0, "max": 99, "default": 3},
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
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "zodiaco",
                "tipo": "circolare",
                "etichetta": "Zodiaco",
                "n": 24,
                "sistemate": True
            },
            {
                "nome": "equatore",
                "tipo": "griglia",
                "etichetta": "Equatore",
                "n": 8
            },
            {
                "nome": "basi1",
                "tipo": "basi_seme",
                "etichetta": "Basi (prima serie)"
            },
            {
                "nome": "basi2",
                "tipo": "basi_seme",
                "etichetta": "Basi (seconda serie)"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Zodiac_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class ZodiacWiz:
    """Logica di una singola partita a S_Zodiac_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=3, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.zodiaco: list = [[] for _ in range(24)]  # 24 pile
        self.equatore: list = [[] for _ in range(8)]  # 8 pile
        self.basi1: dict = {s: [] for s in semi}  # basi per seme
        self.basi2: dict = {s: [] for s in semi}  # basi per seme
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # equatore: per_pila (1)
        for _i in range(len(self.equatore)):
            self.equatore[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # zodiaco: per_pila (1)
        for _i in range(len(self.zodiaco)):
            self.zodiaco[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_zodiac_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "zodiaco": [list(c) for c in getattr(self, "zodiaco", [])],
                        "equatore": [list(c) for c in getattr(self, "equatore", [])],
                        "basi1": {s: list(v) for s, v in getattr(self, "basi1", {}).items()},
                        "basi2": {s: list(v) for s, v in getattr(self, "basi2", {}).items()},
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA equatore_zodiaco     ogni_pila(zona)(equatore) -> ogni_pila(zona)(zodiaco)  SE adiacente_rango e stesso_seme  EFF nessuno
    # MOSSA pozzo_zodiaco        pozzo(pozzo) -> ogni_pila(zona)(zodiaco)  SE adiacente_rango e stesso_seme  EFF nessuno
    # MOSSA pozzo_equatore       pozzo(pozzo) -> ogni_pila(zona)(equatore)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_illimitato
    # MOSSA equatore_asso_basi1  ogni_pila(zona)(equatore) -> base_del_seme(zona)(basi1)  SE asso_su_vuota  EFF nessuno
    # MOSSA equatore_sale_basi1  ogni_pila(zona)(equatore) -> base_del_seme(zona)(basi1)  SE stesso_seme_sale  EFF nessuno
    # MOSSA equatore_asso_basi2  ogni_pila(zona)(equatore) -> base_del_seme(zona)(basi2)  SE asso_su_vuota  EFF nessuno
    # MOSSA equatore_sale_basi2  ogni_pila(zona)(equatore) -> base_del_seme(zona)(basi2)  SE stesso_seme_sale  EFF nessuno
    # MOSSA zodiaco_asso_basi1   ogni_pila(zona)(zodiaco) -> base_del_seme(zona)(basi1)  SE asso_su_vuota  EFF nessuno
    # MOSSA zodiaco_sale_basi1   ogni_pila(zona)(zodiaco) -> base_del_seme(zona)(basi1)  SE stesso_seme_sale  EFF nessuno
    # MOSSA zodiaco_asso_basi2   ogni_pila(zona)(zodiaco) -> base_del_seme(zona)(basi2)  SE asso_su_vuota  EFF nessuno
    # MOSSA zodiaco_sale_basi2   ogni_pila(zona)(zodiaco) -> base_del_seme(zona)(basi2)  SE stesso_seme_sale  EFF nessuno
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

    def _mosse_equatore_zodiaco(self, stato) -> list:
        """Mosse legali: equatore_zodiaco - ogni_pila(zona)(equatore) -> ogni_pila(zona)(zodiaco) se adiacente_rango e stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.equatore) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.zodiaco))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('equatore_zodiaco', _i_da, _k, _i_a))
        return mosse

    def _applica_equatore_zodiaco(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.equatore[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.zodiaco[_i_a].extend(_carte)
        return stato

    def _ammesse_equatore_zodiaco(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_pozzo_zodiaco(self, stato) -> list:
        """Mosse legali: pozzo_zodiaco - pozzo(pozzo) -> ogni_pila(zona)(zodiaco) se adiacente_rango e stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.zodiaco))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('pozzo_zodiaco', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_zodiaco(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.zodiaco[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_zodiaco(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_pozzo_equatore(self, stato) -> list:
        """Mosse legali: pozzo_equatore - pozzo(pozzo) -> ogni_pila(zona)(equatore) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.equatore))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_equatore', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_equatore(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.equatore[_i_a].extend(_carte)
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

    def _mosse_equatore_asso_basi1(self, stato) -> list:
        """Mosse legali: equatore_asso_basi1 - ogni_pila(zona)(equatore) -> base_del_seme(zona)(basi1) se asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.equatore) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == self.VALORI[0]:
                    mosse.append(('equatore_asso_basi1', _i_da, _k, _i_a))
        return mosse

    def _applica_equatore_asso_basi1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.equatore[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi1[_i_a].extend(_carte)
        return stato

    def _ammesse_equatore_asso_basi1(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_equatore_sale_basi1(self, stato) -> list:
        """Mosse legali: equatore_sale_basi1 - ogni_pila(zona)(equatore) -> base_del_seme(zona)(basi1) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.equatore) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('equatore_sale_basi1', _i_da, _k, _i_a))
        return mosse

    def _applica_equatore_sale_basi1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.equatore[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi1[_i_a].extend(_carte)
        return stato

    def _ammesse_equatore_sale_basi1(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_equatore_asso_basi2(self, stato) -> list:
        """Mosse legali: equatore_asso_basi2 - ogni_pila(zona)(equatore) -> base_del_seme(zona)(basi2) se asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.equatore) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == self.VALORI[0]:
                    mosse.append(('equatore_asso_basi2', _i_da, _k, _i_a))
        return mosse

    def _applica_equatore_asso_basi2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.equatore[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi2[_i_a].extend(_carte)
        return stato

    def _ammesse_equatore_asso_basi2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_equatore_sale_basi2(self, stato) -> list:
        """Mosse legali: equatore_sale_basi2 - ogni_pila(zona)(equatore) -> base_del_seme(zona)(basi2) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.equatore) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('equatore_sale_basi2', _i_da, _k, _i_a))
        return mosse

    def _applica_equatore_sale_basi2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.equatore[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi2[_i_a].extend(_carte)
        return stato

    def _ammesse_equatore_sale_basi2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_zodiaco_asso_basi1(self, stato) -> list:
        """Mosse legali: zodiaco_asso_basi1 - ogni_pila(zona)(zodiaco) -> base_del_seme(zona)(basi1) se asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.zodiaco) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == self.VALORI[0]:
                    mosse.append(('zodiaco_asso_basi1', _i_da, _k, _i_a))
        return mosse

    def _applica_zodiaco_asso_basi1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.zodiaco[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi1[_i_a].extend(_carte)
        return stato

    def _ammesse_zodiaco_asso_basi1(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_zodiaco_sale_basi1(self, stato) -> list:
        """Mosse legali: zodiaco_sale_basi1 - ogni_pila(zona)(zodiaco) -> base_del_seme(zona)(basi1) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.zodiaco) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('zodiaco_sale_basi1', _i_da, _k, _i_a))
        return mosse

    def _applica_zodiaco_sale_basi1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.zodiaco[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi1[_i_a].extend(_carte)
        return stato

    def _ammesse_zodiaco_sale_basi1(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_zodiaco_asso_basi2(self, stato) -> list:
        """Mosse legali: zodiaco_asso_basi2 - ogni_pila(zona)(zodiaco) -> base_del_seme(zona)(basi2) se asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.zodiaco) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == self.VALORI[0]:
                    mosse.append(('zodiaco_asso_basi2', _i_da, _k, _i_a))
        return mosse

    def _applica_zodiaco_asso_basi2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.zodiaco[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi2[_i_a].extend(_carte)
        return stato

    def _ammesse_zodiaco_asso_basi2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _mosse_zodiaco_sale_basi2(self, stato) -> list:
        """Mosse legali: zodiaco_sale_basi2 - ogni_pila(zona)(zodiaco) -> base_del_seme(zona)(basi2) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.zodiaco) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('zodiaco_sale_basi2', _i_da, _k, _i_a))
        return mosse

    def _applica_zodiaco_sale_basi2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.zodiaco[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi2[_i_a].extend(_carte)
        return stato

    def _ammesse_zodiaco_sale_basi2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone) or bool(self.pozzo)):
            return []
        return mosse

    def _casuale(self, mossa) -> bool:
        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):
        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        return (self.RIMESCOLA and mossa[0] in ('pesca',) and mossa[1] == 'ricicla')

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_equatore_zodiaco(self._mosse_equatore_zodiaco(stato))
        mosse += self._ammesse_pozzo_zodiaco(self._mosse_pozzo_zodiaco(stato))
        mosse += self._mosse_pozzo_equatore(stato)
        mosse += self._mosse_pesca(stato)
        mosse += self._ammesse_equatore_asso_basi1(self._mosse_equatore_asso_basi1(stato))
        mosse += self._ammesse_equatore_sale_basi1(self._mosse_equatore_sale_basi1(stato))
        mosse += self._ammesse_equatore_asso_basi2(self._mosse_equatore_asso_basi2(stato))
        mosse += self._ammesse_equatore_sale_basi2(self._mosse_equatore_sale_basi2(stato))
        mosse += self._ammesse_zodiaco_asso_basi1(self._mosse_zodiaco_asso_basi1(stato))
        mosse += self._ammesse_zodiaco_sale_basi1(self._mosse_zodiaco_sale_basi1(stato))
        mosse += self._ammesse_zodiaco_asso_basi2(self._mosse_zodiaco_asso_basi2(stato))
        mosse += self._ammesse_zodiaco_sale_basi2(self._mosse_zodiaco_sale_basi2(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'equatore_zodiaco':
            stato = self._applica_equatore_zodiaco(stato, mossa)
        elif tipo == 'pozzo_zodiaco':
            stato = self._applica_pozzo_zodiaco(stato, mossa)
        elif tipo == 'pozzo_equatore':
            stato = self._applica_pozzo_equatore(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        elif tipo == 'equatore_asso_basi1':
            stato = self._applica_equatore_asso_basi1(stato, mossa)
        elif tipo == 'equatore_sale_basi1':
            stato = self._applica_equatore_sale_basi1(stato, mossa)
        elif tipo == 'equatore_asso_basi2':
            stato = self._applica_equatore_asso_basi2(stato, mossa)
        elif tipo == 'equatore_sale_basi2':
            stato = self._applica_equatore_sale_basi2(stato, mossa)
        elif tipo == 'zodiaco_asso_basi1':
            stato = self._applica_zodiaco_asso_basi1(stato, mossa)
        elif tipo == 'zodiaco_sale_basi1':
            stato = self._applica_zodiaco_sale_basi1(stato, mossa)
        elif tipo == 'zodiaco_asso_basi2':
            stato = self._applica_zodiaco_asso_basi2(stato, mossa)
        elif tipo == 'zodiaco_sale_basi2':
            stato = self._applica_zodiaco_sale_basi2(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'zodiaco': [list(_p) for _p in self.zodiaco],
            'equatore': [list(_p) for _p in self.equatore],
            'basi1': {_s: list(_p) for _s, _p in self.basi1.items()},
            'basi2': {_s: list(_p) for _s, _p in self.basi2.items()},
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.zodiaco = [list(_p) for _p in salvato['zodiaco']]
        self.equatore = [list(_p) for _p in salvato['equatore']]
        self.basi1 = {_s: list(_p) for _s, _p in salvato['basi1'].items()}
        self.basi2 = {_s: list(_p) for _s, _p in salvato['basi2'].items()}
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.zodiaco)), tuple(map(tuple, self.equatore)), tuple(tuple(_p) for _p in self.basi1.values()), tuple(tuple(_p) for _p in self.basi2.values()),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi1.values()) + sum(len(p) for p in self.basi2.values()) + sum(len(p) for p in self.zodiaco))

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

    engine = GameEngine(game_class=ZodiacWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Zodiac_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.28), max(_sc, 1.43)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((90 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(64 * _sc)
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

    # ── zodiaco (circolare) ──
    _zodiaco_x0 = margin_x + int((47 - BB_X) * _sx)
    _zodiaco_y0 = margin_y + int((12 - BB_Y) * _sy)
    _zodiaco_w, _zodiaco_h = int(213 * _sc), int(356 * _sc)
    _zodiaco_dx, _zodiaco_dy = max(_zodiaco_w // 24, CARD_W + 4), 0
    _zodiaco_nc, _zodiaco_dr = 24, 0   # una sola fila
    zodiaco_raw = data.get("zodiaco", [])
    import math as _math
    _zodiaco_lst  = zodiaco_raw if isinstance(zodiaco_raw, list) else []
    _cx_zodiaco   = _zodiaco_x0 + _zodiaco_w // 2
    _cy_zodiaco   = _zodiaco_y0 + _zodiaco_h // 2
    _raggio_zodiaco = max(min(_zodiaco_w, _zodiaco_h) // 2 - CARD_H // 2, CARD_H)
    for _ci in range(24):
        _ang  = 2 * _math.pi * _ci / 24 - _math.pi / 2
        _pila = _zodiaco_lst[_ci] if _ci < len(_zodiaco_lst) else None
        # pila (lista di carte, se ne vede la cima) o carta sola
        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila
        nodi.append({
            "carta":    _carta,
            "x":        int(_cx_zodiaco + _raggio_zodiaco * _math.cos(_ang)) - 24,
            "y":        int(_cy_zodiaco + _raggio_zodiaco * _math.sin(_ang)) - 32,
            "visibile": True,
            "vuoto":    _carta is None,
            "depth":    len(_pila) if isinstance(_pila, list) else 0,
            "carte":    len(_pila) if isinstance(_pila, list) else 0,
        })

    # ── equatore (griglia) ──
    _equatore_x0 = margin_x + int((88 - BB_X) * _sx)
    _equatore_y0 = margin_y + int((157 - BB_Y) * _sy)
    _equatore_w, _equatore_h = int(130 * _sc), int(64 * _sc)
    _equatore_dx, _equatore_dy = max(_equatore_w // 8, CARD_W + 4), 0
    _equatore_nc, _equatore_dr = 8, 0   # una sola fila
    equatore_raw = data.get("equatore", [])
    _equatore_lst = equatore_raw if isinstance(equatore_raw, list) else []
    for _ci in range(8):
        _col = _equatore_lst[_ci] if _ci < len(_equatore_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _equatore_x0 + (_ci % _equatore_nc) * _equatore_dx,
            "y":          _equatore_y0 + (_ci // _equatore_nc) * _equatore_dr + _ci * _equatore_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi1 (basi_seme) ──
    _basi1_x0 = margin_x + int((266 - BB_X) * _sx)
    _basi1_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi1_w, _basi1_h = int(41 * _sc), int(170 * _sc)
    _basi1_dx, _basi1_dy = max(_basi1_w // 4, CARD_W + 4), 0
    _basi1_nc, _basi1_dr = 4, 0   # una sola fila
    basi1_raw = data.get("basi1", {})
    _semi_ord_basi1 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi1):
        _p = basi1_raw.get(_s, []) if isinstance(basi1_raw, dict) \
            else (basi1_raw[_i] if _i < len(basi1_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi1_x0 + (_i % _basi1_nc) * _basi1_dx,
            "y":          _basi1_y0 + (_i // _basi1_nc) * _basi1_dr + _i * _basi1_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi2 (basi_seme) ──
    _basi2_x0 = margin_x + int((266 - BB_X) * _sx)
    _basi2_y0 = margin_y + int((197 - BB_Y) * _sy)
    _basi2_w, _basi2_h = int(41 * _sc), int(170 * _sc)
    _basi2_dx, _basi2_dy = max(_basi2_w // 4, CARD_W + 4), 0
    _basi2_nc, _basi2_dr = 4, 0   # una sola fila
    basi2_raw = data.get("basi2", {})
    _semi_ord_basi2 = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi2):
        _p = basi2_raw.get(_s, []) if isinstance(basi2_raw, dict) \
            else (basi2_raw[_i] if _i < len(basi2_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi2_x0 + (_i % _basi2_nc) * _basi2_dx,
            "y":          _basi2_y0 + (_i // _basi2_nc) * _basi2_dr + _i * _basi2_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Nella seconda fase si muove solo verso le basi: la pagina dice che le carte di Zodiaco ed Equatore vanno direttamente sulle basi, ma dice anche che lo Zodiaco non si può toccare né usare per costruire su se stesso fino alla seconda fase, il che lascerebbe intendere che poi si possa.", "Sullo Zodiaco non si passa dal Re all'Asso né dall'Asso al Re: la pagina dice solo che si sale o si scende per seme.", "Le basi sono 8, due per seme: la pagina non ne indica il numero, che deriva dai due mazzi.", "Una carta del tallone si gira prima nel pozzo e da lì va sullo Zodiaco o sull'Equatore.", "Il pozzo si riusa come tallone senza mescolare, al massimo per il numero di ribaltamenti del parametro «Max ribaltamenti» (predefinito 3): la pagina non dà un limite.", "Si può girare una nuova carta anche se quella in cima al pozzo è giocabile.", "Le regole verso le basi sono in fondo e usano «nessuna_altra_mossa», così si attivano solo quando tallone e pozzo sono vuoti."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (3).\n\n2. Preparazione del tavolo\n- Tavolo: 24 pile a cerchio, lo zodiaco, una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: 8 celle di riserva, l'equatore, con una carta ciascuna; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: prima fase: le carte dell'equatore e la cima del pozzo; seconda fase: le carte dell'equatore e l'ultima di ogni pila dello zodiaco.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: nella prima fase, sulle pile dello zodiaco per seme, in salita o in discesa; nella seconda solo sulle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una cella vuota dell'equatore va la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: la seconda fase comincia quando tallone e pozzo sono finiti; solo allora le carte vanno sulle basi.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini; riempire una cella vuota non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (3).\n\n2. Preparazione del tavolo\n- Tavolo: 24 pile a cerchio, lo zodiaco, una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: 8 celle di riserva, l'equatore, con una carta ciascuna; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: prima fase: le carte dell'equatore e la cima del pozzo; seconda fase: le carte dell'equatore e l'ultima di ogni pila dello zodiaco.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: nella prima fase, sulle pile dello zodiaco per seme, in salita o in discesa; nella seconda solo sulle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una cella vuota dell'equatore va la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: la seconda fase comincia quando tallone e pozzo sono finiti; solo allora le carte vanno sulle basi.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini; riempire una cella vuota non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Zodiac_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Zodiac", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Le basi sono 8, due per seme: la pagina non ne indica il numero, che deriva dai due mazzi.", "Una carta del tallone si gira prima nel pozzo e da lì va sullo Zodiaco o sull'Equatore."], "alternative": [{"assunzione": "Il pozzo si riusa come tallone senza mescolare, al massimo per il numero di ribaltamenti del parametro «Max ribaltamenti» (predefinito 3): la pagina non dà un limite.", "modifiche": [["p", "n_round", {"default": 0}]], "frasi": [["Il pozzo si riusa come tallone senza mescolare, al massimo per il numero di ribaltamenti del parametro «Max ribaltamenti» (predefinito 3): la pagina non dà un limite.", "Risposta «No»: il pozzo non si ribalta: un solo passaggio."]]}, {"assunzione": "Sullo Zodiaco non si passa dal Re all'Asso né dall'Asso al Re: la pagina dice solo che si sale o si scende per seme.", "modifiche": [["m", "equatore_zodiaco", {"condizione": "adiacente_rango_circolare"}], ["m", "pozzo_zodiaco", {"condizione": "adiacente_rango_circolare"}]], "frasi": [["Sullo Zodiaco non si passa dal Re all'Asso né dall'Asso al Re: la pagina dice solo che si sale o si scende per seme.", "Risposta «No»: fra Re e Asso si può girare."]]}]}, "builder_originale": {"codice": "def build_s_zodiac_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Zodiac_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 356\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 0.28), max(_sc, 1.43)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(64 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((90 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(64 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── zodiaco (circolare) ──\n    _zodiaco_x0 = margin_x + int((47 - BB_X) * _sx)\n    _zodiaco_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _zodiaco_w, _zodiaco_h = int(213 * _sc), int(356 * _sc)\n    _zodiaco_dx, _zodiaco_dy = max(_zodiaco_w // 24, CARD_W + 4), 0\n    _zodiaco_nc, _zodiaco_dr = 24, 0   # una sola fila\n    zodiaco_raw = data.get(\"zodiaco\", [])\n    import math as _math\n    _zodiaco_lst  = zodiaco_raw if isinstance(zodiaco_raw, list) else []\n    _cx_zodiaco   = _zodiaco_x0 + _zodiaco_w // 2\n    _cy_zodiaco   = _zodiaco_y0 + _zodiaco_h // 2\n    _raggio_zodiaco = max(min(_zodiaco_w, _zodiaco_h) // 2 - CARD_H // 2, CARD_H)\n    for _ci in range(24):\n        _ang  = 2 * _math.pi * _ci / 24 - _math.pi / 2\n        _pila = _zodiaco_lst[_ci] if _ci < len(_zodiaco_lst) else None\n        # pila (lista di carte, se ne vede la cima) o carta sola\n        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila\n        nodi.append({\n            \"carta\":    _carta,\n            \"x\":        int(_cx_zodiaco + _raggio_zodiaco * _math.cos(_ang)) - 24,\n            \"y\":        int(_cy_zodiaco + _raggio_zodiaco * _math.sin(_ang)) - 32,\n            \"visibile\": True,\n            \"vuoto\":    _carta is None,\n            \"depth\":    len(_pila) if isinstance(_pila, list) else 0,\n            \"carte\":    len(_pila) if isinstance(_pila, list) else 0,\n        })\n\n    # ── equatore (griglia) ──\n    _equatore_x0 = margin_x + int((88 - BB_X) * _sx)\n    _equatore_y0 = margin_y + int((157 - BB_Y) * _sy)\n    _equatore_w, _equatore_h = int(130 * _sc), int(64 * _sc)\n    _equatore_dx, _equatore_dy = max(_equatore_w // 8, CARD_W + 4), 0\n    _equatore_nc, _equatore_dr = 8, 0   # una sola fila\n    equatore_raw = data.get(\"equatore\", [])\n    _equatore_lst = equatore_raw if isinstance(equatore_raw, list) else []\n    for _ci in range(8):\n        _col = _equatore_lst[_ci] if _ci < len(_equatore_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _equatore_x0 + (_ci % _equatore_nc) * _equatore_dx,\n            \"y\":          _equatore_y0 + (_ci // _equatore_nc) * _equatore_dr + _ci * _equatore_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── basi1 (basi_seme) ──\n    _basi1_x0 = margin_x + int((266 - BB_X) * _sx)\n    _basi1_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi1_w, _basi1_h = int(41 * _sc), int(170 * _sc)\n    _basi1_dx, _basi1_dy = max(_basi1_w // 4, CARD_W + 4), 0\n    _basi1_nc, _basi1_dr = 4, 0   # una sola fila\n    basi1_raw = data.get(\"basi1\", {})\n    _semi_ord_basi1 = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi1):\n        _p = basi1_raw.get(_s, []) if isinstance(basi1_raw, dict) \\\n            else (basi1_raw[_i] if _i < len(basi1_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi1_x0 + (_i % _basi1_nc) * _basi1_dx,\n            \"y\":          _basi1_y0 + (_i // _basi1_nc) * _basi1_dr + _i * _basi1_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── basi2 (basi_seme) ──\n    _basi2_x0 = margin_x + int((266 - BB_X) * _sx)\n    _basi2_y0 = margin_y + int((197 - BB_Y) * _sy)\n    _basi2_w, _basi2_h = int(41 * _sc), int(170 * _sc)\n    _basi2_dx, _basi2_dy = max(_basi2_w // 4, CARD_W + 4), 0\n    _basi2_nc, _basi2_dr = 4, 0   # una sola fila\n    basi2_raw = data.get(\"basi2\", {})\n    _semi_ord_basi2 = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi2):\n        _p = basi2_raw.get(_s, []) if isinstance(basi2_raw, dict) \\\n            else (basi2_raw[_i] if _i < len(basi2_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi2_x0 + (_i % _basi2_nc) * _basi2_dx,\n            \"y\":          _basi2_y0 + (_i // _basi2_nc) * _basi2_dr + _i * _basi2_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    return nodi", "nome": "build_s_zodiac_wiz"}, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 90}, {"h": 356, "label": "Zodiaco", "nome": "zodiaco", "props": {"n": 24, "tipo_zona": "circolare"}, "tipo": "circolare", "w": 213, "x": 47, "y": 12}, {"h": 64, "label": "Equatore", "nome": "equatore", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 130, "x": 88, "y": 157}, {"h": 170, "label": "Basi (prima serie)", "nome": "basi1", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 41, "x": 266, "y": 12}, {"h": 170, "label": "Basi (seconda serie)", "nome": "basi2", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 41, "x": 266, "y": 197}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "equatore"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "zodiaco"}, {"carte": 72, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (3).\n\n2. Preparazione del tavolo\n- Tavolo: 24 pile a cerchio, lo zodiaco, una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: 8 celle di riserva, l'equatore, con una carta ciascuna; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: prima fase: le carte dell'equatore e la cima del pozzo; seconda fase: le carte dell'equatore e l'ultima di ogni pila dello zodiaco.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: nella prima fase, sulle pile dello zodiaco per seme, in salita o in discesa; nella seconda solo sulle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una cella vuota dell'equatore va la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: la seconda fase comincia quando tallone e pozzo sono finiti; solo allora le carte vanno sulle basi.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini; riempire una cella vuota non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Zodiac_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "zodiaco", "condizione": "adiacente_rango", "condizione2": "stesso_seme", "da": "ogni_pila(zona)", "da_zona": "equatore", "effetto": "nessuno", "nome": "equatore_zodiaco", "op": "e", "param": "| restano:tallone+pozzo"}, {"a": "ogni_pila(zona)", "a_zona": "zodiaco", "condizione": "adiacente_rango", "condizione2": "stesso_seme", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_zodiaco", "op": "e", "param": "| restano:tallone+pozzo"}, {"a": "ogni_pila(zona)", "a_zona": "equatore", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_equatore", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_illimitato", "nome": "pesca", "op": "", "param": "1"}, {"a": "base_del_seme(zona)", "a_zona": "basi1", "condizione": "asso_su_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "equatore", "effetto": "nessuno", "nome": "equatore_asso_basi1", "op": "", "param": "| vuote:tallone+pozzo"}, {"a": "base_del_seme(zona)", "a_zona": "basi1", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "equatore", "effetto": "nessuno", "nome": "equatore_sale_basi1", "op": "", "param": "| vuote:tallone+pozzo"}, {"a": "base_del_seme(zona)", "a_zona": "basi2", "condizione": "asso_su_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "equatore", "effetto": "nessuno", "nome": "equatore_asso_basi2", "op": "", "param": "| vuote:tallone+pozzo"}, {"a": "base_del_seme(zona)", "a_zona": "basi2", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "equatore", "effetto": "nessuno", "nome": "equatore_sale_basi2", "op": "", "param": "| vuote:tallone+pozzo"}, {"a": "base_del_seme(zona)", "a_zona": "basi1", "condizione": "asso_su_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "zodiaco", "effetto": "nessuno", "nome": "zodiaco_asso_basi1", "op": "", "param": "| vuote:tallone+pozzo"}, {"a": "base_del_seme(zona)", "a_zona": "basi1", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "zodiaco", "effetto": "nessuno", "nome": "zodiaco_sale_basi1", "op": "", "param": "| vuote:tallone+pozzo"}, {"a": "base_del_seme(zona)", "a_zona": "basi2", "condizione": "asso_su_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "zodiaco", "effetto": "nessuno", "nome": "zodiaco_asso_basi2", "op": "", "param": "| vuote:tallone+pozzo"}, {"a": "base_del_seme(zona)", "a_zona": "basi2", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "zodiaco", "effetto": "nessuno", "nome": "zodiaco_sale_basi2", "op": "", "param": "| vuote:tallone+pozzo"}], "params": [{"chiave": "n_round", "default": 3, "etichetta": "Max ribaltamenti", "max": 99, "min": 0, "tipo": "intero"}, {"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Zodiaco", "n": 24, "nome": "zodiaco", "sistemate": true, "tipo": "circolare"}, {"etichetta": "Equatore", "n": 8, "nome": "equatore", "tipo": "griglia"}, {"etichetta": "Basi (prima serie)", "nome": "basi1", "tipo": "basi_seme"}, {"etichetta": "Basi (seconda serie)", "nome": "basi2", "tipo": "basi_seme"}]}
