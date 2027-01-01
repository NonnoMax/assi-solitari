from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Guardian_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 pile da una carta in tre file sovrapposte: 3 pile nella prima, 4 nella seconda, sopra di lei, e 5 nella terza, sopra a tutte.\n"
        "- Carte coperte: le 7 delle prime due file.\n"
        "- Tallone: 40 carte coperte.\n"
        "- Altre zone: un pozzo e 4 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila non coperta e l'ultima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulle pile non coperte, in discesa a colori alterni.\n"
        "- Gruppi di carte: sequenze ordinate a colori alterni, intere o in parte.\n"
        "- Posti vuoti: nei tre posti della prima fila va qualsiasi carta o sequenza; gli altri non si riempiono.\n"
        "- Uso del tallone: tre carte alla volta sul pozzo; si gioca l'ultima.\n"
        "- Giri del tallone: senza limite nelle regole; qui il numero massimo si sceglie, di solito 3.\n"
        "- Regole particolari: una pila si scopre quando le due che la coprono sono vuote.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: i giri del tallone hanno un massimo.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 3},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Max ribaltamenti", "tipo": "intero", "min": 0, "max": 99, "default": 3},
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
                "tipo": "basi_seme",
                "etichetta": "Basi"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Pile",
                "n": 12,
                "disposizione": "figura:-1.3,0,0,basso;0,0,0,basso;1.3,0,0,basso;-1.95,0.8,0,basso;-0.65,0.8,0,basso;0.65,0.8,0,basso;1.95,0.8,0,basso;-2.6,1.6,0,basso;-1.3,1.6,0,basso;0,1.6,0,basso;1.3,1.6,0,basso;2.6,1.6,0,basso"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Guardian_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class GuardianWiz:
    """Logica di una singola partita a S_Guardian_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=3, carte_pescate=3, rimescola=False, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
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
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(12)]  # 12 pile
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # colonne: per_pila (1)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_guardian_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "colonne_girate": self.colonne_girate,
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base         ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_base           pozzo(pozzo) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA colonna_colonna      sequenza(zona)(colonne) -> ogni_pila(zona)(colonne)  SE colore_alterno_scende  PAR tutte  EFF nessuno
    # MOSSA pozzo_colonna        pozzo(pozzo) -> ogni_pila(zona)(colonne)  SE colore_alterno_scende  EFF nessuno
    # MOSSA colonna_vuota        sequenza(zona)(colonne) -> ogni_pila(zona)(colonne)  SE zona_vuota  PAR tutte  EFF nessuno
    # MOSSA pozzo_vuota          pozzo(pozzo) -> ogni_pila(zona)(colonne)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 3  EFF ricicla_illimitato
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

    @property
    def colonne_girate(self) -> list:
        """Per ogni pila, i posti (dal fondo) delle carte a faccia in giù."""
        return [tuple(_j for _j in range(len(_p)) if any(self.colonne[_k] for _k in ((3, 4), (4, 5), (5, 6), (7, 8), (8, 9), (9, 10), (10, 11), (), (), (), (), ())[_i]))
                for _i, _p in enumerate(self.colonne)]

    def _mosse_colonna_base(self, stato) -> list:
        """Mosse legali: colonna_base - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('colonna_base', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _ammesse_colonna_base(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        _sopra = ((3, 4), (4, 5), (5, 6), (7, 8), (8, 9), (9, 10), (10, 11), (), (), (), (), ())  # le pile che coprono ogni pila
        return [_m for _m in mosse
                if not any(self.colonne[_j] for _j in _sopra[_m[1]])]

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _ordinata_colonna_colonna(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and self._colore_alterno_e_scende(_s[_j + 1], _s[_j])) for _j in range(len(_s) - 1))

    def _mosse_colonna_colonna(self, stato) -> list:
        """Mosse legali: colonna_colonna - sequenza(zona)(colonne) -> ogni_pila(zona)(colonne) se colore_alterno_scende"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.colonne)
                     for _j in range(0, len(_p))
                     if self._ordinata_colonna_colonna(_p[_j:])]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta):
                    mosse.append(('colonna_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _ammesse_colonna_colonna(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        _sopra = ((3, 4), (4, 5), (5, 6), (7, 8), (8, 9), (9, 10), (10, 11), (), (), (), (), ())  # le pile che coprono ogni pila
        return [_m for _m in mosse
                if not any(self.colonne[_j] for _j in _sopra[_m[1]])
                and not any(self.colonne[_j] for _j in _sopra[_m[3]])]

    def _mosse_pozzo_colonna(self, stato) -> list:
        """Mosse legali: pozzo_colonna - pozzo(pozzo) -> ogni_pila(zona)(colonne) se colore_alterno_scende"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta):
                    mosse.append(('pozzo_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_colonna(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        _sopra = ((3, 4), (4, 5), (5, 6), (7, 8), (8, 9), (9, 10), (10, 11), (), (), (), (), ())  # le pile che coprono ogni pila
        return [_m for _m in mosse
                if not any(self.colonne[_j] for _j in _sopra[_m[3]])]

    def _ordinata_colonna_vuota(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and self._colore_alterno_e_scende(_s[_j + 1], _s[_j])) for _j in range(len(_s) - 1))

    def _mosse_colonna_vuota(self, stato) -> list:
        """Mosse legali: colonna_vuota - sequenza(zona)(colonne) -> ogni_pila(zona)(colonne) se zona_vuota"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.colonne)
                     for _j in range(0, len(_p))
                     if self._ordinata_colonna_vuota(_p[_j:])]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('colonna_vuota', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_vuota(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _ammesse_colonna_vuota(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        _sopra = ((3, 4), (4, 5), (5, 6), (7, 8), (8, 9), (9, 10), (10, 11), (), (), (), (), ())  # le pile che coprono ogni pila
        return [_m for _m in mosse
                if _m[3] in {0, 1, 2}
                and not any(self.colonne[_j] for _j in _sopra[_m[1]])
                and not any(self.colonne[_j] for _j in _sopra[_m[3]])]

    def _mosse_pozzo_vuota(self, stato) -> list:
        """Mosse legali: pozzo_vuota - pozzo(pozzo) -> ogni_pila(zona)(colonne) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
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
        self.colonne[_i_a].extend(_carte)
        return stato

    def _ammesse_pozzo_vuota(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        _sopra = ((3, 4), (4, 5), (5, 6), (7, 8), (8, 9), (9, 10), (10, 11), (), (), (), (), ())  # le pile che coprono ogni pila
        return [_m for _m in mosse
                if _m[3] in {0, 1, 2}
                and not any(self.colonne[_j] for _j in _sopra[_m[3]])]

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
        mosse += self._ammesse_colonna_base(self._mosse_colonna_base(stato))
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._ammesse_colonna_colonna(self._mosse_colonna_colonna(stato))
        mosse += self._ammesse_pozzo_colonna(self._mosse_pozzo_colonna(stato))
        mosse += self._ammesse_colonna_vuota(self._mosse_colonna_vuota(stato))
        mosse += self._ammesse_pozzo_vuota(self._mosse_pozzo_vuota(stato))
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base':
            stato = self._applica_colonna_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'colonna_colonna':
            stato = self._applica_colonna_colonna(stato, mossa)
        elif tipo == 'pozzo_colonna':
            stato = self._applica_pozzo_colonna(stato, mossa)
        elif tipo == 'colonna_vuota':
            stato = self._applica_colonna_vuota(stato, mossa)
        elif tipo == 'pozzo_vuota':
            stato = self._applica_pozzo_vuota(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'colonne': [list(_p) for _p in self.colonne],
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.colonne)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (all(len(b) == len(self.VALORI) for b in self.basi.values())) and not (not mosse_totali) and mosse_totali:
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
        for p, c in ((p, 0) for p in self.colonne):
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
            if all(len(b) == len(self.VALORI) for b in self.basi.values()):  # vittoria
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
    engine = GameEngine(game_class=GuardianWiz, semi=SEMI, valori=valori)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,
    )


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """Builder layout per S_Guardian_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 265, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.73), max(_sc, 0.81)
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

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((145 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(118 * _sc), int(71 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0
    _basi_nc, _basi_dr = 4, 0   # una sola fila
    basi_raw = data.get("basi", {})
    _semi_ord_basi = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi):
        _p = basi_raw.get(_s, []) if isinstance(basi_raw, dict) \
            else (basi_raw[_i] if _i < len(basi_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_x0 + (_i % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_i // _basi_nc) * _basi_dr + _i * _basi_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((41 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((101 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(236 * _sc), int(267 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 12, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 12, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _fig_x0 = margin_x + int((159.0 - BB_X) * _sx) - int(0.0000 * CARD_W)
    _fig_y0 = margin_y + int((101 - BB_Y) * _sy) - int(-0.6667 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(-1.3, 0.0, 0.0), (0.0, 0.0, 0.0), (1.3, 0.0, 0.0), (-1.95, 0.8, 0.0), (-0.65, 0.8, 0.0), (0.65, 0.8, 0.0), (1.95, 0.8, 0.0), (-2.6, 1.6, 0.0), (-1.3, 1.6, 0.0), (0.0, 1.6, 0.0), (1.3, 1.6, 0.0), (2.6, 1.6, 0.0)]):
        _pila = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _colonne_cop[_ci] if isinstance(_colonne_cop, list) and _ci < len(_colonne_cop) else 0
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
        _dx, _dy, _spazio = [(0, 1, 0.33), (0, 1, 0.33), (0, 1, 0.33), (0, 1, 99), (0, 1, 99), (0, 1, 99), (0, 1, 99), (0, 1, 99), (0, 1, 0.33), (0, 1, 0.33), (0, 1, 0.33), (0, 1, 99)][_ci]
        if _dx or _dy:          # centrate sul posto, senza coprire altre pile
            _primo, _salti = nodi.pop(), max(1, len(_pila) - 1)
            _passo = min(16, _spazio * CARD_W / _salti)
            if _dx:
                _passo = max(4, min(_passo, 2 * (_primo["x"] - margin_x - CARD_W - 8) / _salti))
            _meta = _passo * (len(_pila) - 1) / 2 if _pila else 0
            for _j, _c in enumerate(_pila or [None]):
                nodi.append(dict(_primo, carta="##" if _c is not None and _j < _nc else _c,
                                 x=_primo["x"] + int(_dx * (_passo * _j - _meta)),
                                 y=_primo["y"] + int(_dy * (_passo * _j - _meta)), carte=0))

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Ribaltamenti senza limite: il numero massimo è un parametro, di solito 3."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile da una carta in tre file sovrapposte: 3 pile nella prima, 4 nella seconda, sopra di lei, e 5 nella terza, sopra a tutte.\n- Carte coperte: le 7 delle prime due file.\n- Tallone: 40 carte coperte.\n- Altre zone: un pozzo e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila non coperta e l'ultima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle pile non coperte, in discesa a colori alterni.\n- Gruppi di carte: sequenze ordinate a colori alterni, intere o in parte.\n- Posti vuoti: nei tre posti della prima fila va qualsiasi carta o sequenza; gli altri non si riempiono.\n- Uso del tallone: tre carte alla volta sul pozzo; si gioca l'ultima.\n- Giri del tallone: senza limite nelle regole; qui il numero massimo si sceglie, di solito 3.\n- Regole particolari: una pila si scopre quando le due che la coprono sono vuote.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i giri del tallone hanno un massimo.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile da una carta in tre file sovrapposte: 3 pile nella prima, 4 nella seconda, sopra di lei, e 5 nella terza, sopra a tutte.\n- Carte coperte: le 7 delle prime due file.\n- Tallone: 40 carte coperte.\n- Altre zone: un pozzo e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila non coperta e l'ultima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle pile non coperte, in discesa a colori alterni.\n- Gruppi di carte: sequenze ordinate a colori alterni, intere o in parte.\n- Posti vuoti: nei tre posti della prima fila va qualsiasi carta o sequenza; gli altri non si riempiono.\n- Uso del tallone: tre carte alla volta sul pozzo; si gioca l'ultima.\n- Giri del tallone: senza limite nelle regole; qui il numero massimo si sceglie, di solito 3.\n- Regole particolari: una pila si scopre quando le due che la coprono sono vuote.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i giri del tallone hanno un massimo.\n- Regole non applicate: non applicabile.", "fonte": "https://pysolfc.sourceforge.io/doc/rules/guardian.html", "regole_non_esprimibili": [], "titolo": "Guardian", "verifiche": [{"accettata": true, "nota": ""}], "note": ["Ribaltamenti senza limite: il numero massimo è un parametro, di solito 3."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 71, "label": "Basi", "nome": "basi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 145, "y": 12}, {"h": 267, "label": "Pile", "nome": "colonne", "props": {"disposizione": "figura:-1.3,0,0,basso;0,0,0,basso;1.3,0,0,basso;-1.95,0.8,0,basso;-0.65,0.8,0,basso;0.65,0.8,0,basso;1.95,0.8,0,basso;-2.6,1.6,0,basso;-1.3,1.6,0,basso;0,1.6,0,basso;1.3,1.6,0,basso;2.6,1.6,0,basso", "n": 12, "tipo_zona": "colonne"}, "tipo": "riga", "w": 236, "x": 41, "y": 101}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 40, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 pile da una carta in tre file sovrapposte: 3 pile nella prima, 4 nella seconda, sopra di lei, e 5 nella terza, sopra a tutte.\n- Carte coperte: le 7 delle prime due file.\n- Tallone: 40 carte coperte.\n- Altre zone: un pozzo e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila non coperta e l'ultima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle pile non coperte, in discesa a colori alterni.\n- Gruppi di carte: sequenze ordinate a colori alterni, intere o in parte.\n- Posti vuoti: nei tre posti della prima fila va qualsiasi carta o sequenza; gli altri non si riempiono.\n- Uso del tallone: tre carte alla volta sul pozzo; si gioca l'ultima.\n- Giri del tallone: senza limite nelle regole; qui il numero massimo si sceglie, di solito 3.\n- Regole particolari: una pila si scopre quando le due che la coprono sono vuote.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i giri del tallone hanno un massimo.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Guardian_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base", "op": "o", "param": "| sovrapposte:3+4+5"}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "colore_alterno_scende", "condizione2": "sempre", "da": "sequenza(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_colonna", "op": "", "param": "tutte | sovrapposte:3+4+5"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "colore_alterno_scende", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_colonna", "op": "", "param": "| sovrapposte:3+4+5"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "zona_vuota", "condizione2": "sempre", "da": "sequenza(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_vuota", "op": "", "param": "tutte | sovrapposte:3+4+5, posti_arrivo:1+2+3, ordine:colore_alterno_scende"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_vuota", "op": "", "param": "| sovrapposte:3+4+5, posti_arrivo:1+2+3"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_illimitato", "nome": "pesca", "op": "", "param": "3"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 3, "etichetta": "Max ribaltamenti", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"disposizione": "figura:-1.3,0,0,basso;0,0,0,basso;1.3,0,0,basso;-1.95,0.8,0,basso;-0.65,0.8,0,basso;0.65,0.8,0,basso;1.95,0.8,0,basso;-2.6,1.6,0,basso;-1.3,1.6,0,basso;0,1.6,0,basso;1.3,1.6,0,basso;2.6,1.6,0,basso", "etichetta": "Pile", "n": 12, "nome": "colonne", "tipo": "colonne"}]}
