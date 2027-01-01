from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Grandfathers_Patience_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ridistribuzioni (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 20 pile da una carta (20 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 84 carte coperte.\n"
        "- Altre zone: pozzo e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle delle pile e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: la cima del pozzo va su una pila qualsiasi, fino a 2 carte per pila; le pile danno carte solo alle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: una pila vuota si riempie subito dal tallone o, se è finito, con la cima del pozzo.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ridistribuzioni» volte; con «Con rimescolamento» prima si mescola.\n"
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
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 0, "max": 99, "default": 1},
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
                "nome": "basi_su",
                "tipo": "griglia",
                "etichetta": "Basi in salita",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "basi_giu",
                "tipo": "griglia",
                "etichetta": "Basi in discesa",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "tableau",
                "tipo": "colonne",
                "etichetta": "Tableau",
                "n": 20
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Grandfathers_Patience_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class GrandfathersPatienceWiz:
    """Logica di una singola partita a S_Grandfathers_Patience_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=1, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.basi_su: list = [[] for _ in range(4)]  # 4 pile
        self.basi_giu: list = [[] for _ in range(4)]  # 4 pile
        self.tableau: list = [[] for _ in range(20)]  # 20 pile
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # tableau: per_pila (1)
        for _i in range(len(self.tableau)):
            self.tableau[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_grandfathers_patience_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi_su": [list(c) for c in getattr(self, "basi_su", [])],
                        "basi_giu": [list(c) for c in getattr(self, "basi_giu", [])],
                        "tableau": [list(c) for c in getattr(self, "tableau", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA tableau_basi_su      ogni_carta(zona)(tableau) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_seme  EFF nessuno
    # MOSSA tableau_apre_basi_su ogni_carta(zona)(tableau) -> ogni_pila(zona)(basi_su)  SE base_unica e valori_elenco  PAR 1  EFF nessuno
    # MOSSA tableau_basi_giu     ogni_carta(zona)(tableau) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA tableau_apre_basi_giu ogni_carta(zona)(tableau) -> ogni_pila(zona)(basi_giu)  SE base_unica e valori_elenco  PAR K  EFF nessuno
    # MOSSA pozzo_basi_su        pozzo(pozzo) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_seme  EFF nessuno
    # MOSSA pozzo_apre_basi_su   pozzo(pozzo) -> ogni_pila(zona)(basi_su)  SE base_unica e valori_elenco  PAR 1  EFF nessuno
    # MOSSA pozzo_basi_giu       pozzo(pozzo) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA pozzo_apre_basi_giu  pozzo(pozzo) -> ogni_pila(zona)(basi_giu)  SE base_unica e valori_elenco  PAR K  EFF nessuno
    # MOSSA riempi_vuoto_tallone cima(zona)(tallone) -> ogni_pila(zona)(tableau)  SE zona_vuota  EFF obbligatoria
    # MOSSA riempi_vuoto_pozzo   pozzo(pozzo) -> ogni_pila(zona)(tableau)  SE zona_vuota  EFF obbligatoria
    # MOSSA pozzo_tableau        pozzo(pozzo) -> ogni_pila(zona)(tableau)  SE sempre  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone_n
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

    def _mosse_tableau_basi_su(self, stato) -> list:
        """Mosse legali: tableau_basi_su - ogni_carta(zona)(tableau) -> ogni_pila(zona)(basi_su)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.tableau)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('tableau_basi_su', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_tableau_basi_su(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = [_pila_da.pop(_j)]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_apre_basi_su(self, stato) -> list:
        """Mosse legali: tableau_apre_basi_su - ogni_carta(zona)(tableau) -> ogni_pila(zona)(basi_su)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.tableau)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_su if _p)) and (_da_carta[0] in ('1',)):
                    mosse.append(('tableau_apre_basi_su', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_tableau_apre_basi_su(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = [_pila_da.pop(_j)]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_basi_giu(self, stato) -> list:
        """Mosse legali: tableau_basi_giu - ogni_carta(zona)(tableau) -> ogni_pila(zona)(basi_giu)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.tableau)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('tableau_basi_giu', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_tableau_basi_giu(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = [_pila_da.pop(_j)]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_apre_basi_giu(self, stato) -> list:
        """Mosse legali: tableau_apre_basi_giu - ogni_carta(zona)(tableau) -> ogni_pila(zona)(basi_giu)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.tableau)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_giu if _p)) and (_da_carta[0] in ('K',)):
                    mosse.append(('tableau_apre_basi_giu', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_tableau_apre_basi_giu(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = [_pila_da.pop(_j)]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_basi_su(self, stato) -> list:
        """Mosse legali: pozzo_basi_su - pozzo(pozzo) -> ogni_pila(zona)(basi_su) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('pozzo_basi_su', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_basi_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_apre_basi_su(self, stato) -> list:
        """Mosse legali: pozzo_apre_basi_su - pozzo(pozzo) -> ogni_pila(zona)(basi_su) se base_unica e valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_su if _p)) and (_da_carta[0] in ('1',)):
                    mosse.append(('pozzo_apre_basi_su', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_apre_basi_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_basi_giu(self, stato) -> list:
        """Mosse legali: pozzo_basi_giu - pozzo(pozzo) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('pozzo_basi_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_basi_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_apre_basi_giu(self, stato) -> list:
        """Mosse legali: pozzo_apre_basi_giu - pozzo(pozzo) -> ogni_pila(zona)(basi_giu) se base_unica e valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_giu if _p)) and (_da_carta[0] in ('K',)):
                    mosse.append(('pozzo_apre_basi_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_apre_basi_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_vuoto_tallone(self, stato) -> list:
        """Mosse legali: riempi_vuoto_tallone - cima(zona)(tallone) -> ogni_pila(zona)(tableau) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_vuoto_tallone', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_vuoto_tallone(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tableau[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_vuoto_pozzo(self, stato) -> list:
        """Mosse legali: riempi_vuoto_pozzo - pozzo(pozzo) -> ogni_pila(zona)(tableau) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_vuoto_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_vuoto_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tableau[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_tableau(self, stato) -> list:
        """Mosse legali: pozzo_tableau - pozzo(pozzo) -> ogni_pila(zona)(tableau) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('pozzo_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tableau[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_tableau(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.tableau[_m[3]]) + _m[2] <= 2]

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
        mosse += self._mosse_tableau_basi_su(stato)
        mosse += self._mosse_tableau_apre_basi_su(stato)
        mosse += self._mosse_tableau_basi_giu(stato)
        mosse += self._mosse_tableau_apre_basi_giu(stato)
        mosse += self._mosse_pozzo_basi_su(stato)
        mosse += self._mosse_pozzo_apre_basi_su(stato)
        mosse += self._mosse_pozzo_basi_giu(stato)
        mosse += self._mosse_pozzo_apre_basi_giu(stato)
        _obbligate = self._mosse_riempi_vuoto_tallone(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_riempi_vuoto_pozzo(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_pozzo_tableau(self._mosse_pozzo_tableau(stato))
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'tableau_basi_su':
            stato = self._applica_tableau_basi_su(stato, mossa)
        elif tipo == 'tableau_apre_basi_su':
            stato = self._applica_tableau_apre_basi_su(stato, mossa)
        elif tipo == 'tableau_basi_giu':
            stato = self._applica_tableau_basi_giu(stato, mossa)
        elif tipo == 'tableau_apre_basi_giu':
            stato = self._applica_tableau_apre_basi_giu(stato, mossa)
        elif tipo == 'pozzo_basi_su':
            stato = self._applica_pozzo_basi_su(stato, mossa)
        elif tipo == 'pozzo_apre_basi_su':
            stato = self._applica_pozzo_apre_basi_su(stato, mossa)
        elif tipo == 'pozzo_basi_giu':
            stato = self._applica_pozzo_basi_giu(stato, mossa)
        elif tipo == 'pozzo_apre_basi_giu':
            stato = self._applica_pozzo_apre_basi_giu(stato, mossa)
        elif tipo == 'riempi_vuoto_tallone':
            stato = self._applica_riempi_vuoto_tallone(stato, mossa)
        elif tipo == 'riempi_vuoto_pozzo':
            stato = self._applica_riempi_vuoto_pozzo(stato, mossa)
        elif tipo == 'pozzo_tableau':
            stato = self._applica_pozzo_tableau(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi_su': [list(_p) for _p in self.basi_su],
            'basi_giu': [list(_p) for _p in self.basi_giu],
            'tableau': [list(_p) for _p in self.tableau],
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi_su = [list(_p) for _p in salvato['basi_su']]
        self.basi_giu = [list(_p) for _p in salvato['basi_giu']]
        self.tableau = [list(_p) for _p in salvato['tableau']]
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.basi_su)), tuple(map(tuple, self.basi_giu)), tuple(map(tuple, self.tableau)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su) + sum(len(p) for p in self.basi_giu))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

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

    engine = GameEngine(game_class=GrandfathersPatienceWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Grandfathers_Patience_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 348
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.97), max(_sc, 0.96)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((26 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((29 - BB_Y) * _sy)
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
    _pozzo_x0 = margin_x + int((62 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((29 - BB_Y) * _sy)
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

    # ── basi_su (griglia) ──
    _basi_su_x0 = margin_x + int((100 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(97 * _sc), int(71 * _sc)
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // 4, CARD_W + 4), 0
    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila
    basi_su_raw = data.get("basi_su", [])
    _basi_su_lst = basi_su_raw if isinstance(basi_su_raw, list) else []
    for _ci in range(4):
        _col = _basi_su_lst[_ci] if _ci < len(_basi_su_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_su_x0 + (_ci % _basi_su_nc) * _basi_su_dx,
            "y":          _basi_su_y0 + (_ci // _basi_su_nc) * _basi_su_dr + _ci * _basi_su_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi_giu (griglia) ──
    _basi_giu_x0 = margin_x + int((207 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(97 * _sc), int(71 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 4, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", [])
    _basi_giu_lst = basi_giu_raw if isinstance(basi_giu_raw, list) else []
    for _ci in range(4):
        _col = _basi_giu_lst[_ci] if _ci < len(_basi_giu_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_giu_x0 + (_ci % _basi_giu_nc) * _basi_giu_dx,
            "y":          _basi_giu_y0 + (_ci // _basi_giu_nc) * _basi_giu_dr + _ci * _basi_giu_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── tableau (colonne) ──
    _tableau_x0 = margin_x + int((12 - BB_X) * _sx)
    _tableau_y0 = margin_y + int((104 - BB_Y) * _sy)
    _tableau_w, _tableau_h = int(296 * _sc), int(256 * _sc)
    _tableau_dx, _tableau_dy = max(_tableau_w // 20, CARD_W + 4), 0
    _tableau_nc, _tableau_dr = 20, 0   # una sola fila
    tableau_raw = data.get("tableau", [])
    _tableau_lst = tableau_raw if isinstance(tableau_raw, list) else []
    _tableau_cop = data.get("tableau_coperte", [0] * len(_tableau_lst))
    _tableau_sot = data.get("tableau_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(20):
        _col = _tableau_lst[_ci] if _ci < len(_tableau_lst) else []
        _nc  = _tableau_cop[_ci] if _ci < len(_tableau_cop) else 0
        _ns  = _tableau_sot[_ci] if _ci < len(_tableau_sot) else 0
        _x   = _tableau_x0 + (_ci % _tableau_nc) * _tableau_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _tableau_y0 + (_ci // _tableau_nc) * _tableau_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _tableau_y0 + (_ci // _tableau_nc) * _tableau_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le basi partono vuote: si aprono con un Asso o un Re, uno per seme in ciascuna fila."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ridistribuzioni (1).\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile da una carta (20 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle delle pile e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la cima del pozzo va su una pila qualsiasi, fino a 2 carte per pila; le pile danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone o, se è finito, con la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ridistribuzioni» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ridistribuzioni (1).\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile da una carta (20 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle delle pile e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la cima del pozzo va su una pila qualsiasi, fino a 2 carte per pila; le pile danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone o, se è finito, con la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ridistribuzioni» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://www.solavant.com/solitaire/grandfathers_patience.php", "regole_non_esprimibili": [], "titolo": "Grandfather's Patience", "verifiche": [{"accettata": true, "nota": ""}]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 26, "y": 29}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 62, "y": 29}, {"h": 71, "label": "Basi in salita", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 97, "x": 100, "y": 12}, {"h": 71, "label": "Basi in discesa", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 97, "x": 207, "y": 12}, {"h": 256, "label": "Tableau", "nome": "tableau", "props": {"n": 10, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 104}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tableau"}, {"carte": 84, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ridistribuzioni (1).\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile da una carta (20 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle delle pile e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la cima del pozzo va su una pila qualsiasi, fino a 2 carte per pila; le pile danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone o, se è finito, con la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ridistribuzioni» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Grandfathers_Patience_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_basi_su", "op": "", "param": "sale,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "ogni_carta(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_apre_basi_su", "op": "e", "param": "1"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_basi_giu", "op": "", "param": "scende,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "ogni_carta(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_apre_basi_giu", "op": "e", "param": "K"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_basi_su", "op": "", "param": "sale,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_apre_basi_su", "op": "e", "param": "1"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_basi_giu", "op": "", "param": "scende,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_apre_basi_giu", "op": "e", "param": "K"}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi_vuoto_tallone", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "obbligatoria", "nome": "riempi_vuoto_pozzo", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "sempre", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_tableau", "op": "", "param": "| max:2"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 1, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Basi in salita", "n": 4, "nome": "basi_su", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Basi in discesa", "n": 4, "nome": "basi_giu", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Tableau", "n": 20, "nome": "tableau", "tipo": "colonne"}]}
