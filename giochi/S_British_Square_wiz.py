from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_British_Square_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 16 pile da una carta, in quadrato 4×4.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 88 carte coperte.\n"
        "- Altre zone: pozzo e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e poi, sullo stesso seme, dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle pile per seme, in salita o in discesa: il verso scelto con la seconda carta resta quello della pila.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una pila vuota va qualsiasi carta, dal pozzo o dal tallone.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; la serie dal Re all'Asso comincia solo quando quella dello stesso seme è arrivata al Re.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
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
                "nome": "basi_su",
                "tipo": "basi_seme",
                "etichetta": "Basi in salita"
            },
            {
                "nome": "basi_giu",
                "tipo": "basi_seme",
                "etichetta": "Basi in discesa"
            },
            {
                "nome": "tavolo",
                "tipo": "griglia",
                "etichetta": "Quadrato",
                "n": 16
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_British_Square_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BritishSquareWiz:
    """Logica di una singola partita a S_British_Square_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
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
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
        self.tavolo: list = [[] for _ in range(16)]  # 16 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # tavolo: per_pila (1)
        for _i in range(len(self.tavolo)):
            self.tavolo[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_british_square_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                        "tavolo": [list(c) for c in getattr(self, "tavolo", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA tavolo_base_su       ogni_pila(zona)(tavolo) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_base_su        pozzo(pozzo) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA tavolo_base_giu      ogni_pila(zona)(tavolo) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA pozzo_base_giu       pozzo(pozzo) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA pozzo_vuota          pozzo(pozzo) -> ogni_pila(zona)(tavolo)  SE zona_vuota  EFF nessuno
    # MOSSA tallone_vuota        cima(zona)(tallone) -> ogni_pila(zona)(tavolo)  SE zona_vuota  EFF nessuno
    # MOSSA tavolo_scende        ogni_pila(zona)(tavolo) -> ogni_pila(zona)(tavolo)  SE scende_stesso_seme  EFF nessuno
    # MOSSA tavolo_sale          ogni_pila(zona)(tavolo) -> ogni_pila(zona)(tavolo)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pozzo_scende         pozzo(pozzo) -> ogni_pila(zona)(tavolo)  SE scende_stesso_seme  EFF nessuno
    # MOSSA pozzo_sale           pozzo(pozzo) -> ogni_pila(zona)(tavolo)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF nessuno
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

    def _mosse_tavolo_base_su(self, stato) -> list:
        """Mosse legali: tavolo_base_su - ogni_pila(zona)(tavolo) -> base_del_seme(zona)(basi_su) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('tavolo_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_su(self, stato) -> list:
        """Mosse legali: pozzo_base_su - pozzo(pozzo) -> base_del_seme(zona)(basi_su) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_tavolo_base_giu(self, stato) -> list:
        """Mosse legali: tavolo_base_giu - ogni_pila(zona)(tavolo) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('tavolo_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _ammesse_tavolo_base_giu(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (bool(self.basi_giu[_m[3]]) or len(self.basi_su[self.tavolo[_m[1]][-_m[2]][1]]) == len(self.VALORI))]

    def _mosse_pozzo_base_giu(self, stato) -> list:
        """Mosse legali: pozzo_base_giu - pozzo(pozzo) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('pozzo_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_base_giu(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (bool(self.basi_giu[_m[3]]) or len(self.basi_su[self.pozzo[-_m[2]][1]]) == len(self.VALORI))]

    def _mosse_pozzo_vuota(self, stato) -> list:
        """Mosse legali: pozzo_vuota - pozzo(pozzo) -> ogni_pila(zona)(tavolo) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_vuota', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_vuota(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_vuota(self, stato) -> list:
        """Mosse legali: tallone_vuota - cima(zona)(tallone) -> ogni_pila(zona)(tavolo) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('tallone_vuota', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_vuota(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _mosse_tavolo_scende(self, stato) -> list:
        """Mosse legali: tavolo_scende - ogni_pila(zona)(tavolo) -> ogni_pila(zona)(tavolo) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('tavolo_scende', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_scende(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _ammesse_tavolo_scende(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (len(self.tavolo[_m[3]]) < 2 or self._rango(self.tavolo[_m[1]][-_m[2]]) - self._rango(self.tavolo[_m[3]][-1]) == self._rango(self.tavolo[_m[3]][-1]) - self._rango(self.tavolo[_m[3]][-2]))]

    def _mosse_tavolo_sale(self, stato) -> list:
        """Mosse legali: tavolo_sale - ogni_pila(zona)(tavolo) -> ogni_pila(zona)(tavolo) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('tavolo_sale', _i_da, _k, _i_a))
        return mosse

    def _applica_tavolo_sale(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _ammesse_tavolo_sale(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (len(self.tavolo[_m[3]]) < 2 or self._rango(self.tavolo[_m[1]][-_m[2]]) - self._rango(self.tavolo[_m[3]][-1]) == self._rango(self.tavolo[_m[3]][-1]) - self._rango(self.tavolo[_m[3]][-2]))]

    def _mosse_pozzo_scende(self, stato) -> list:
        """Mosse legali: pozzo_scende - pozzo(pozzo) -> ogni_pila(zona)(tavolo) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('pozzo_scende', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_scende(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_scende(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (len(self.tavolo[_m[3]]) < 2 or self._rango(self.pozzo[-_m[2]]) - self._rango(self.tavolo[_m[3]][-1]) == self._rango(self.tavolo[_m[3]][-1]) - self._rango(self.tavolo[_m[3]][-2]))]

    def _mosse_pozzo_sale(self, stato) -> list:
        """Mosse legali: pozzo_sale - pozzo(pozzo) -> ogni_pila(zona)(tavolo) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('pozzo_sale', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_sale(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_sale(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (len(self.tavolo[_m[3]]) < 2 or self._rango(self.pozzo[-_m[2]]) - self._rango(self.tavolo[_m[3]][-1]) == self._rango(self.tavolo[_m[3]][-1]) - self._rango(self.tavolo[_m[3]][-2]))]

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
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
            self._giri_pesca += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_tavolo_base_su(stato)
        mosse += self._mosse_pozzo_base_su(stato)
        mosse += self._ammesse_tavolo_base_giu(self._mosse_tavolo_base_giu(stato))
        mosse += self._ammesse_pozzo_base_giu(self._mosse_pozzo_base_giu(stato))
        mosse += self._mosse_pozzo_vuota(stato)
        mosse += self._mosse_tallone_vuota(stato)
        mosse += self._ammesse_tavolo_scende(self._mosse_tavolo_scende(stato))
        mosse += self._ammesse_tavolo_sale(self._mosse_tavolo_sale(stato))
        mosse += self._ammesse_pozzo_scende(self._mosse_pozzo_scende(stato))
        mosse += self._ammesse_pozzo_sale(self._mosse_pozzo_sale(stato))
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'tavolo_base_su':
            stato = self._applica_tavolo_base_su(stato, mossa)
        elif tipo == 'pozzo_base_su':
            stato = self._applica_pozzo_base_su(stato, mossa)
        elif tipo == 'tavolo_base_giu':
            stato = self._applica_tavolo_base_giu(stato, mossa)
        elif tipo == 'pozzo_base_giu':
            stato = self._applica_pozzo_base_giu(stato, mossa)
        elif tipo == 'pozzo_vuota':
            stato = self._applica_pozzo_vuota(stato, mossa)
        elif tipo == 'tallone_vuota':
            stato = self._applica_tallone_vuota(stato, mossa)
        elif tipo == 'tavolo_scende':
            stato = self._applica_tavolo_scende(stato, mossa)
        elif tipo == 'tavolo_sale':
            stato = self._applica_tavolo_sale(stato, mossa)
        elif tipo == 'pozzo_scende':
            stato = self._applica_pozzo_scende(stato, mossa)
        elif tipo == 'pozzo_sale':
            stato = self._applica_pozzo_sale(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
            'tavolo': [list(_p) for _p in self.tavolo],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}
        self.tavolo = [list(_p) for _p in salvato['tavolo']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(tuple(_p) for _p in self.basi_su.values()), tuple(tuple(_p) for _p in self.basi_giu.values()), tuple(map(tuple, self.tavolo)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su.values()) + sum(len(p) for p in self.basi_giu.values()))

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
        for p, c in ((p, 0) for p in self.tavolo):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) == self._rango(_sotto) - 1:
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
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=BritishSquareWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_British_Square_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 292, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.26), max(_sc, 0.81)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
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

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((115 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(88 * _sc), int(71 * _sc)
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // 4, CARD_W + 4), 0
    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila
    basi_su_raw = data.get("basi_su", {})
    _semi_ord_basi_su = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_su):
        _p = basi_su_raw.get(_s, []) if isinstance(basi_su_raw, dict) \
            else (basi_su_raw[_i] if _i < len(basi_su_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_su_x0 + (_i % _basi_su_nc) * _basi_su_dx,
            "y":          _basi_su_y0 + (_i // _basi_su_nc) * _basi_su_dr + _i * _basi_su_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_giu (basi_seme) ──
    _basi_giu_x0 = margin_x + int((216 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(88 * _sc), int(71 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 4, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", {})
    _semi_ord_basi_giu = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_giu):
        _p = basi_giu_raw.get(_s, []) if isinstance(basi_giu_raw, dict) \
            else (basi_giu_raw[_i] if _i < len(basi_giu_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_giu_x0 + (_i % _basi_giu_nc) * _basi_giu_dx,
            "y":          _basi_giu_y0 + (_i // _basi_giu_nc) * _basi_giu_dr + _i * _basi_giu_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── tavolo (griglia) ──
    _tavolo_x0 = margin_x + int((71 - BB_X) * _sx)
    _tavolo_y0 = margin_y + int((101 - BB_Y) * _sy)
    _tavolo_w, _tavolo_h = int(177 * _sc), int(267 * _sc)
    _tavolo_nc = 4   # pile per riga
    _tavolo_dx, _tavolo_dy = max(_tavolo_w // _tavolo_nc, CARD_W + 4), 0
    _tavolo_dr = max(_tavolo_h // 4, CARD_H + 4)   # passo tra le righe
    tavolo_raw = data.get("tavolo", [])
    _tavolo_lst = tavolo_raw if isinstance(tavolo_raw, list) else []
    for _ci in range(16):
        _col = _tavolo_lst[_ci] if _ci < len(_tavolo_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _tavolo_x0 + (_ci % _tavolo_nc) * _tavolo_dx,
            "y":          _tavolo_y0 + (_ci // _tavolo_nc) * _tavolo_dr + _ci * _tavolo_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Tavolo di 16 pile da una carta in un quadrato 4×4 (regola americana). La pagina riporta anche una versione con 4 colonne da 4 carte.", "Ogni base riceve 26 carte, prima dall'Asso al Re e poi dal Re all'Asso. È rappresentata con due gruppi di basi per seme, in salita e in discesa.", "Le pile vuote si riempiono solo con la carta in cima al pozzo o al tallone, non con carte di altre pile. Il giocatore sceglie quale delle due e quando.", "La carta girata dal tallone va nel pozzo e la cima del pozzo resta giocabile.", "Si può pescare anche se ci sono altre mosse; nella priorità delle regole la pescata viene per ultima.", "Le carte sulle basi non tornano sul tavolo (la pagina non lo prevede).", "Sconfitta quando il tallone è finito e non ci sono più mosse."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 pile da una carta, in quadrato 4×4.\n- Carte coperte: nessuna.\n- Tallone: 88 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e poi, sullo stesso seme, dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile per seme, in salita o in discesa: il verso scelto con la seconda carta resta quello della pila.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la serie dal Re all'Asso comincia solo quando quella dello stesso seme è arrivata al Re.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 pile da una carta, in quadrato 4×4.\n- Carte coperte: nessuna.\n- Tallone: 88 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e poi, sullo stesso seme, dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile per seme, in salita o in discesa: il verso scelto con la seconda carta resta quello della pila.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la serie dal Re all'Asso comincia solo quando quella dello stesso seme è arrivata al Re.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/British_Square_%28card_game%29", "regole_non_esprimibili": [], "titolo": "British Square", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le pile vuote si riempiono solo con la carta in cima al pozzo o al tallone, non con carte di altre pile. Il giocatore sceglie quale delle due e quando.", "modifiche": [["cp", "tavolo_scende", "tavolo_scende_vuota", {"condizione": "zona_vuota", "param": ""}]], "frasi": [["Le pile vuote si riempiono solo con la carta in cima al pozzo o al tallone, non con carte di altre pile. Il giocatore sceglie quale delle due e quando.", "Risposta «No»: le pile vuote accettano anche le carte di altre pile."]]}, {"assunzione": "Si può pescare anche se ci sono altre mosse; nella priorità delle regole la pescata viene per ultima.", "modifiche": [["q", "pesca", "ripiego"]], "frasi": [["Si può pescare anche se ci sono altre mosse; nella priorità delle regole la pescata viene per ultima.", "Risposta «No»: si pesca solo quando non ci sono altre mosse."]]}, {"assunzione": "Le carte sulle basi non tornano sul tavolo (la pagina non lo prevede).", "modifiche": [["cp", "tavolo_scende", "tavolo_scende_riporta_su", {"da": "base_del_seme(zona)", "da_zona": "basi_su", "param": ""}], ["cp", "tavolo_sale", "tavolo_sale_riporta_giu", {"da": "base_del_seme(zona)", "da_zona": "basi_giu", "param": ""}]], "frasi": [["Le carte sulle basi non tornano sul tavolo (la pagina non lo prevede).", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}], "note": ["La carta girata dal tallone va nel pozzo e la cima del pozzo resta giocabile.", "Ogni base riceve 26 carte, prima dall'Asso al Re e poi dal Re all'Asso. È rappresentata con due gruppi di basi per seme, in salita e in discesa.", "Sconfitta quando il tallone è finito e non ci sono più mosse.", "Tavolo di 16 pile da una carta in un quadrato 4×4 (regola americana). La pagina riporta anche una versione con 4 colonne da 4 carte."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 71, "label": "Basi in salita", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 88, "x": 115, "y": 12}, {"h": 71, "label": "Basi in discesa", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 88, "x": 216, "y": 12}, {"h": 267, "label": "Quadrato", "nome": "tavolo", "props": {"n": 16, "n_cols": 4, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 177, "x": 71, "y": 101}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tavolo"}, {"carte": 88, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 16 pile da una carta, in quadrato 4×4.\n- Carte coperte: nessuna.\n- Tallone: 88 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e poi, sullo stesso seme, dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile per seme, in salita o in discesa: il verso scelto con la seconda carta resta quello della pila.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la serie dal Re all'Asso comincia solo quando quella dello stesso seme è arrivata al Re.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_British_Square_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_base_su", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_su", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_base_giu", "op": "o", "param": "| dopo_completa:basi_su"}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_giu", "op": "o", "param": "| dopo_completa:basi_su"}, {"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_vuota", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_vuota", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_scende", "op": "", "param": "| verso_fisso"}, {"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tavolo", "effetto": "nessuno", "nome": "tavolo_sale", "op": "", "param": "| verso_fisso"}, {"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_scende", "op": "", "param": "| verso_fisso"}, {"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_sale", "op": "", "param": "| verso_fisso"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Basi in salita", "nome": "basi_su", "tipo": "basi_seme"}, {"etichetta": "Basi in discesa", "nome": "basi_giu", "tipo": "basi_seme"}, {"etichetta": "Quadrato", "n": 16, "nome": "tavolo", "tipo": "griglia"}]}
