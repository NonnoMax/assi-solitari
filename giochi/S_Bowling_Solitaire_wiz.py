from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI40

import copy
import itertools
import random
SEMI_USATI = ['c', 'q']  # semi delle carte del mazzo
N_MAZZI = 1  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Bowling_Solitaire_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 20, dall'Asso al 10 di due semi.\n"
        "- Ordine dei valori: l'Asso vale 1, le altre carte il loro numero; nel programma Fante, Donna e Re valgono 8, 9 e 10.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 10 birilli da una carta, in un triangolo di file da 4, 3, 2 e 1.\n"
        "- Carte coperte: le carte delle palle, tranne la prima di ogni mazzetto.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: tre mazzetti di palle, da 5, 3 e 2 carte; birilli abbattuti, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutti i birilli e la cima dei mazzetti di palle.\n"
        "- Eliminazioni: una palla con un birillo dello stesso valore, oppure con due o tre birilli vicini, se l'ultima cifra della loro somma è il valore della palla (0 per il 10).\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: la prima palla in assoluto non può colpire la fila da 4; quando non si abbatte più niente si scarta una volta la cima di tutti i mazzetti e si gioca la seconda palla.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: i 10 birilli sono tutti abbattuti.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: birilli rimasti in piedi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: la partita in dieci riprese con il punteggio del bowling: se ne gioca una sola."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Strike o spare")
        .istogramma("Birilli rimasti", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "birilli",
                "tipo": "griglia",
                "etichetta": "Birilli",
                "n": 10,
                "disposizione": "triangolo"
            },
            {
                "nome": "palla5",
                "tipo": "pila",
                "etichetta": "Palle (5)"
            },
            {
                "nome": "palla3",
                "tipo": "pila",
                "etichetta": "Palle (3)"
            },
            {
                "nome": "palla2",
                "tipo": "pila",
                "etichetta": "Palle (2)"
            },
            {
                "nome": "abbattuti",
                "tipo": "scarti",
                "etichetta": "Abbattuti"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Bowling_Solitaire_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BowlingSolitaireWiz:
    """Logica di una singola partita a S_Bowling_Solitaire_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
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
        self.birilli: list = [[] for _ in range(10)]  # 10 pile
        self.palla5: list = []  # pila singola
        self.palla3: list = []  # pila singola
        self.palla2: list = []  # pila singola
        self.abbattuti: list = []  # pila singola (carte uscite dal gioco)
        self._usi_seconda_palla_3 = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._usi_seconda_palla_2 = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._usi_seconda_palla_1 = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # birilli: per_pila (1)
        for _i in range(len(self.birilli)):
            self.birilli[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # palla5: n_carte (5)
        self.palla5.extend(_carte[_pos:_pos + 5])
        _pos += 5
        # palla3: n_carte (3)
        self.palla3.extend(_carte[_pos:_pos + 3])
        _pos += 3
        # palla2: n_carte (2)
        self.palla2.extend(_carte[_pos:_pos + 2])
        _pos += 2
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_bowling_solitaire_wiz",
                    "data": {
                        "birilli": [list(c) for c in getattr(self, "birilli", [])],
                        "palla5": list(getattr(self, "palla5", [])),
                        "palla3": list(getattr(self, "palla3", [])),
                        "palla2": list(getattr(self, "palla2", [])),
                        "abbattuti": list(getattr(self, "abbattuti", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA abbatti_1            coppia(zona)(birilli,palla5,palla3,palla2) -> fuori_gioco(abbattuti)  SE sempre  EFF nessuno
    # MOSSA abbatti_2            terna(zona)(birilli,palla5,palla3,palla2) -> fuori_gioco(abbattuti)  SE sempre  EFF nessuno
    # MOSSA abbatti_3            gruppo(zona)(birilli,palla5,palla3,palla2) -> fuori_gioco(abbattuti)  SE sempre  EFF nessuno
    # MOSSA seconda_palla_3      gruppo(zona)(palla5,palla3,palla2) -> fuori_gioco(abbattuti)  SE nessuna_altra_mossa  EFF nessuno
    # MOSSA seconda_palla_2      gruppo(zona)(palla5,palla3,palla2) -> fuori_gioco(abbattuti)  SE nessuna_altra_mossa  EFF nessuno
    # MOSSA seconda_palla_1      gruppo(zona)(palla5,palla3,palla2) -> fuori_gioco(abbattuti)  SE nessuna_altra_mossa  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se zona_vuota(birilli)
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

    def _mosse_abbatti_1(self, stato) -> list:
        """Mosse legali: abbatti_1 - coppia(birilli, palla5, palla3, palla2) fuori dal gioco se sempre"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.birilli):
            if _p:
                _libere.append((('birilli', _i, -1), _p[-1]))
        if self.palla5:
            _libere.append((('palla5', None, -1), self.palla5[-1]))
        if self.palla3:
            _libere.append((('palla3', None, -1), self.palla3[-1]))
        if self.palla2:
            _libere.append((('palla2', None, -1), self.palla2[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if True:
                        mosse.append(('abbatti_1', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_abbatti_1(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.abbattuti.append(_pila.pop(_pos))
        return stato

    def _ammesse_abbatti_1(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        _vicini = {0: (1, 4), 1: (0, 2, 4, 5), 2: (1, 3, 5, 6), 3: (2, 6), 4: (0, 1, 5, 7),
                   5: (1, 2, 4, 6, 7, 8), 6: (2, 3, 5, 8), 7: (4, 5, 8, 9), 8: (5, 6, 7, 9), 9: (7, 8)}

        def _colpo(_posti):  # una palla e 1-3 birilli che si toccano
            _b = [_i for _z, _i, _ in _posti if _z == 'birilli']
            _palle = [_z for _z, _i, _ in _posti if _z != 'birilli']
            if len(_palle) != 1 or not 1 <= len(_b) <= 3:
                return False
            _uniti = {_b[0]}
            for _ in _b:
                _uniti |= {_i for _i in _b if any(_j in _vicini[_i] for _j in _uniti)}
            _somma = sum(self._rango(self.birilli[_i][-1]) for _i in _b)
            return len(_uniti) == len(_b) and \
                _somma % 10 == self._rango(getattr(self, _palle[0])[-1]) % 10

        return [_m for _m in mosse
                if _colpo(_m[1])
                and (len(self.palla5) + len(self.palla3) + len(self.palla2) < len(self._mazzo_orig) - len(self.birilli) or all(_p[1] > 3 for _p in _m[1] if _p[0] == 'birilli'))]

    def _mosse_abbatti_2(self, stato) -> list:
        """Mosse legali: abbatti_2 - terna(birilli, palla5, palla3, palla2) fuori dal gioco se sempre"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.birilli):
            if _p:
                _libere.append((('birilli', _i, -1), _p[-1]))
        if self.palla5:
            _libere.append((('palla5', None, -1), self.palla5[-1]))
        if self.palla3:
            _libere.append((('palla3', None, -1), self.palla3[-1]))
        if self.palla2:
            _libere.append((('palla2', None, -1), self.palla2[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (3,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if True:
                        mosse.append(('abbatti_2', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_abbatti_2(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.abbattuti.append(_pila.pop(_pos))
        return stato

    def _ammesse_abbatti_2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        _vicini = {0: (1, 4), 1: (0, 2, 4, 5), 2: (1, 3, 5, 6), 3: (2, 6), 4: (0, 1, 5, 7),
                   5: (1, 2, 4, 6, 7, 8), 6: (2, 3, 5, 8), 7: (4, 5, 8, 9), 8: (5, 6, 7, 9), 9: (7, 8)}

        def _colpo(_posti):  # una palla e 1-3 birilli che si toccano
            _b = [_i for _z, _i, _ in _posti if _z == 'birilli']
            _palle = [_z for _z, _i, _ in _posti if _z != 'birilli']
            if len(_palle) != 1 or not 1 <= len(_b) <= 3:
                return False
            _uniti = {_b[0]}
            for _ in _b:
                _uniti |= {_i for _i in _b if any(_j in _vicini[_i] for _j in _uniti)}
            _somma = sum(self._rango(self.birilli[_i][-1]) for _i in _b)
            return len(_uniti) == len(_b) and \
                _somma % 10 == self._rango(getattr(self, _palle[0])[-1]) % 10

        return [_m for _m in mosse
                if _colpo(_m[1])
                and (len(self.palla5) + len(self.palla3) + len(self.palla2) < len(self._mazzo_orig) - len(self.birilli) or all(_p[1] > 3 for _p in _m[1] if _p[0] == 'birilli'))]

    def _mosse_abbatti_3(self, stato) -> list:
        """Mosse legali: abbatti_3 - gruppo(birilli, palla5, palla3, palla2) fuori dal gioco se sempre"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.birilli):
            if _p:
                _libere.append((('birilli', _i, -1), _p[-1]))
        if self.palla5:
            _libere.append((('palla5', None, -1), self.palla5[-1]))
        if self.palla3:
            _libere.append((('palla3', None, -1), self.palla3[-1]))
        if self.palla2:
            _libere.append((('palla2', None, -1), self.palla2[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        # Con sole condizioni di valore o seme il gruppo è formato da tutte
        # le carte libere uguali.
        for _parte in _parti.values():
            for _n in (4,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if True:
                        mosse.append(('abbatti_3', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_abbatti_3(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.abbattuti.append(_pila.pop(_pos))
        return stato

    def _ammesse_abbatti_3(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        _vicini = {0: (1, 4), 1: (0, 2, 4, 5), 2: (1, 3, 5, 6), 3: (2, 6), 4: (0, 1, 5, 7),
                   5: (1, 2, 4, 6, 7, 8), 6: (2, 3, 5, 8), 7: (4, 5, 8, 9), 8: (5, 6, 7, 9), 9: (7, 8)}

        def _colpo(_posti):  # una palla e 1-3 birilli che si toccano
            _b = [_i for _z, _i, _ in _posti if _z == 'birilli']
            _palle = [_z for _z, _i, _ in _posti if _z != 'birilli']
            if len(_palle) != 1 or not 1 <= len(_b) <= 3:
                return False
            _uniti = {_b[0]}
            for _ in _b:
                _uniti |= {_i for _i in _b if any(_j in _vicini[_i] for _j in _uniti)}
            _somma = sum(self._rango(self.birilli[_i][-1]) for _i in _b)
            return len(_uniti) == len(_b) and \
                _somma % 10 == self._rango(getattr(self, _palle[0])[-1]) % 10

        return [_m for _m in mosse
                if _colpo(_m[1])
                and (len(self.palla5) + len(self.palla3) + len(self.palla2) < len(self._mazzo_orig) - len(self.birilli) or all(_p[1] > 3 for _p in _m[1] if _p[0] == 'birilli'))]

    def _mosse_seconda_palla_3(self, stato) -> list:
        """Mosse legali: seconda_palla_3 - gruppo(palla5, palla3, palla2) fuori dal gioco se nessuna_altra_mossa"""
        _libere = []  # (posto, carta) delle carte libere
        if self.palla5:
            _libere.append((('palla5', None, -1), self.palla5[-1]))
        if self.palla3:
            _libere.append((('palla3', None, -1), self.palla3[-1]))
        if self.palla2:
            _libere.append((('palla2', None, -1), self.palla2[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (3,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if True:
                        mosse.append(('seconda_palla_3', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_seconda_palla_3(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.abbattuti.append(_pila.pop(_pos))
        return stato

    def _ammesse_seconda_palla_3(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._usi_seconda_palla_3 < 1 and self._usi_seconda_palla_2 == 0 and self._usi_seconda_palla_1 == 0):
            return []
        return [_m for _m in mosse
                if len(_m[1]) == sum(map(bool, (self.palla5, self.palla3, self.palla2)))]

    def _mosse_seconda_palla_2(self, stato) -> list:
        """Mosse legali: seconda_palla_2 - gruppo(palla5, palla3, palla2) fuori dal gioco se nessuna_altra_mossa"""
        _libere = []  # (posto, carta) delle carte libere
        if self.palla5:
            _libere.append((('palla5', None, -1), self.palla5[-1]))
        if self.palla3:
            _libere.append((('palla3', None, -1), self.palla3[-1]))
        if self.palla2:
            _libere.append((('palla2', None, -1), self.palla2[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if True:
                        mosse.append(('seconda_palla_2', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_seconda_palla_2(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.abbattuti.append(_pila.pop(_pos))
        return stato

    def _ammesse_seconda_palla_2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._usi_seconda_palla_2 < 1 and self._usi_seconda_palla_3 == 0 and self._usi_seconda_palla_1 == 0):
            return []
        return [_m for _m in mosse
                if len(_m[1]) == sum(map(bool, (self.palla5, self.palla3, self.palla2)))]

    def _mosse_seconda_palla_1(self, stato) -> list:
        """Mosse legali: seconda_palla_1 - gruppo(palla5, palla3, palla2) fuori dal gioco se nessuna_altra_mossa"""
        _libere = []  # (posto, carta) delle carte libere
        if self.palla5:
            _libere.append((('palla5', None, -1), self.palla5[-1]))
        if self.palla3:
            _libere.append((('palla3', None, -1), self.palla3[-1]))
        if self.palla2:
            _libere.append((('palla2', None, -1), self.palla2[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(0, []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (1,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if True:
                        mosse.append(('seconda_palla_1', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_seconda_palla_1(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.abbattuti.append(_pila.pop(_pos))
        return stato

    def _ammesse_seconda_palla_1(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._usi_seconda_palla_1 < 1 and self._usi_seconda_palla_3 == 0 and self._usi_seconda_palla_2 == 0):
            return []
        return [_m for _m in mosse
                if len(_m[1]) == sum(map(bool, (self.palla5, self.palla3, self.palla2)))]

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_abbatti_1(self._mosse_abbatti_1(stato))
        mosse += self._ammesse_abbatti_2(self._mosse_abbatti_2(stato))
        mosse += self._ammesse_abbatti_3(self._mosse_abbatti_3(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_seconda_palla_3(self._mosse_seconda_palla_3(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_seconda_palla_2(self._mosse_seconda_palla_2(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._ammesse_seconda_palla_1(self._mosse_seconda_palla_1(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'abbatti_1':
            stato = self._applica_abbatti_1(stato, mossa)
        elif tipo == 'abbatti_2':
            stato = self._applica_abbatti_2(stato, mossa)
        elif tipo == 'abbatti_3':
            stato = self._applica_abbatti_3(stato, mossa)
        elif tipo == 'seconda_palla_3':
            stato = self._applica_seconda_palla_3(stato, mossa)
            self._usi_seconda_palla_3 += 1
        elif tipo == 'seconda_palla_2':
            stato = self._applica_seconda_palla_2(stato, mossa)
            self._usi_seconda_palla_2 += 1
        elif tipo == 'seconda_palla_1':
            stato = self._applica_seconda_palla_1(stato, mossa)
            self._usi_seconda_palla_1 += 1
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'birilli': [list(_p) for _p in self.birilli],
            'palla5': list(self.palla5),
            'palla3': list(self.palla3),
            'palla2': list(self.palla2),
            'abbattuti': list(self.abbattuti),
            '_usi_seconda_palla_3': self._usi_seconda_palla_3,
            '_usi_seconda_palla_2': self._usi_seconda_palla_2,
            '_usi_seconda_palla_1': self._usi_seconda_palla_1,
        }

    def _ripristina(self, salvato: dict):
        self.birilli = [list(_p) for _p in salvato['birilli']]
        self.palla5 = list(salvato['palla5'])
        self.palla3 = list(salvato['palla3'])
        self.palla2 = list(salvato['palla2'])
        self.abbattuti = list(salvato['abbattuti'])
        self._usi_seconda_palla_3 = salvato['_usi_seconda_palla_3']
        self._usi_seconda_palla_2 = salvato['_usi_seconda_palla_2']
        self._usi_seconda_palla_1 = salvato['_usi_seconda_palla_1']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.birilli)), tuple(self.palla5), tuple(self.palla3), tuple(self.palla2), tuple(self.abbattuti),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.abbattuti))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(birilli)."""
        return sum(len(_p) for _p in self.birilli)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (not any(self.birilli)) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato()

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return 0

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
            if not any(self.birilli):  # vittoria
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
    valori = VALORI40
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=BowlingSolitaireWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Bowling_Solitaire_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 128, 16, 336, 328
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.29), max(_sc, 0.83)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── birilli (griglia) ──
    _birilli_x0 = margin_x + int((128 - BB_X) * _sx)
    _birilli_y0 = margin_y + int((16 - BB_Y) * _sy)
    _birilli_w, _birilli_h = int(208 * _sc), int(216 * _sc)
    _birilli_nc = 4   # pile per riga
    _birilli_dx, _birilli_dy = max(_birilli_w // _birilli_nc, CARD_W + 4), 0
    _birilli_dr = max(_birilli_h // 3, CARD_H + 4)   # passo tra le righe
    birilli_raw = data.get("birilli", [])
    from core.geometria import posti_triangolo as _triangolo
    _birilli_lst = birilli_raw if isinstance(birilli_raw, list) else []
    _birilli_cop = data.get("birilli_coperte", [0] * len(_birilli_lst))
    _birilli_sx = _birilli_x0 + max(0, (_birilli_w - 4 * (CARD_W + GAP_X)) // 2)
    for _ci, (_x, _riga) in enumerate(_triangolo(10)):
        _pila = _birilli_lst[_ci] if _ci < len(_birilli_lst) else []
        _nc   = _birilli_cop[_ci] if isinstance(_birilli_cop, list) and _ci < len(_birilli_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _birilli_sx + int(_x * (CARD_W + GAP_X)),
            "y":          _birilli_y0 + _riga * (CARD_H + 4),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── palla5 (pila) ──
    _palla5_x0 = margin_x + int((160 - BB_X) * _sx)
    _palla5_y0 = margin_y + int((256 - BB_Y) * _sy)
    _palla5_w, _palla5_h = int(40 * _sc), int(88 * _sc)
    _palla5_dx, _palla5_dy = max(_palla5_w // 5, CARD_W + 4), 0
    _palla5_nc, _palla5_dr = 5, 0   # una sola fila
    palla5_raw = data.get("palla5", [])
    _palla5_lst = palla5_raw if isinstance(palla5_raw, list) else []
    _palla5_top = _palla5_lst[-1] if _palla5_lst else None
    nodi.append({
        "carta":      _palla5_top,
        "x":          _palla5_x0,
        "y":          _palla5_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _palla5_top is None,
        "depth":      len(_palla5_lst),
        "carte":      len(_palla5_lst),   # numero di carte (opzione del tavolo)
    })

    # ── palla3 (pila) ──
    _palla3_x0 = margin_x + int((216 - BB_X) * _sx)
    _palla3_y0 = margin_y + int((256 - BB_Y) * _sy)
    _palla3_w, _palla3_h = int(40 * _sc), int(88 * _sc)
    _palla3_dx, _palla3_dy = max(_palla3_w // 5, CARD_W + 4), 0
    _palla3_nc, _palla3_dr = 5, 0   # una sola fila
    palla3_raw = data.get("palla3", [])
    _palla3_lst = palla3_raw if isinstance(palla3_raw, list) else []
    _palla3_top = _palla3_lst[-1] if _palla3_lst else None
    nodi.append({
        "carta":      _palla3_top,
        "x":          _palla3_x0,
        "y":          _palla3_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _palla3_top is None,
        "depth":      len(_palla3_lst),
        "carte":      len(_palla3_lst),   # numero di carte (opzione del tavolo)
    })

    # ── palla2 (pila) ──
    _palla2_x0 = margin_x + int((272 - BB_X) * _sx)
    _palla2_y0 = margin_y + int((256 - BB_Y) * _sy)
    _palla2_w, _palla2_h = int(40 * _sc), int(88 * _sc)
    _palla2_dx, _palla2_dy = max(_palla2_w // 5, CARD_W + 4), 0
    _palla2_nc, _palla2_dr = 5, 0   # una sola fila
    palla2_raw = data.get("palla2", [])
    _palla2_lst = palla2_raw if isinstance(palla2_raw, list) else []
    _palla2_top = _palla2_lst[-1] if _palla2_lst else None
    nodi.append({
        "carta":      _palla2_top,
        "x":          _palla2_x0,
        "y":          _palla2_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _palla2_top is None,
        "depth":      len(_palla2_lst),
        "carte":      len(_palla2_lst),   # numero di carte (opzione del tavolo)
    })

    # ── abbattuti (scarti) ──
    _abbattuti_x0 = margin_x + int((384 - BB_X) * _sx)
    _abbattuti_y0 = margin_y + int((24 - BB_Y) * _sy)
    _abbattuti_w, _abbattuti_h = int(80 * _sc), int(112 * _sc)
    _abbattuti_dx, _abbattuti_dy = max(_abbattuti_w // 5, CARD_W + 4), 0
    _abbattuti_nc, _abbattuti_dr = 5, 0   # una sola fila
    abbattuti_raw = data.get("abbattuti", [])
    _abbattuti_lst = abbattuti_raw if isinstance(abbattuti_raw, list) else []
    _abbattuti_top = _abbattuti_lst[-1] if _abbattuti_lst else None
    nodi.append({
        "carta":      _abbattuti_top,
        "x":          _abbattuti_x0,
        "y":          _abbattuti_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _abbattuti_top is None,
        "depth":      len(_abbattuti_lst),
        "carte":      len(_abbattuti_lst),   # numero di carte (opzione del tavolo)
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina descrive due giochi diversi con lo stesso nome: si è analizzato quello di Sid Sackson (1969). Quello di Sierra Online (1988), in cui si riempiono dieci posti in ordine di valore, non è analizzato.", "Il mazzo da Asso a 10 è reso con il mazzo da 40 carte in due semi: J vale 8, Q vale 9 e K vale 10.", "Per il 10 come carta palla si intende che la somma dei birilli deve finire con 0: la pagina parla solo dell'ultima cifra della somma.", "La carta palla usata esce dal gioco e scopre la successiva del suo mazzetto.", "L'ultima fila è quella da 4 birilli, la più lontana dal giocatore.", "Si simula un solo frame.", "Approssimazione della mossa: si eliminano due carte libere dello stesso valore tra birilli e palle. Così il gioco permette anche di accoppiare due birilli o due palle, cosa vietata dalle regole vere.", "Si gioca un solo frame: la vittoria è abbattere tutti i birilli, con una o due palle."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 20, dall'Asso al 10 di due semi.\n- Ordine dei valori: l'Asso vale 1, le altre carte il loro numero; nel programma Fante, Donna e Re valgono 8, 9 e 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 birilli da una carta, in un triangolo di file da 4, 3, 2 e 1.\n- Carte coperte: le carte delle palle, tranne la prima di ogni mazzetto.\n- Tallone: non applicabile.\n- Altre zone: tre mazzetti di palle, da 5, 3 e 2 carte; birilli abbattuti, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutti i birilli e la cima dei mazzetti di palle.\n- Eliminazioni: una palla con un birillo dello stesso valore, oppure con due o tre birilli vicini, se l'ultima cifra della loro somma è il valore della palla (0 per il 10).\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la prima palla in assoluto non può colpire la fila da 4; quando non si abbatte più niente si scarta una volta la cima di tutti i mazzetti e si gioca la seconda palla.\n\n4. Condizione di vittoria\n- Vittoria: i 10 birilli sono tutti abbattuti.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: birilli rimasti in piedi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: la partita in dieci riprese con il punteggio del bowling: se ne gioca una sola.", "descrizione": "1. Tipo mazzo\n- Carte: 20, dall'Asso al 10 di due semi.\n- Ordine dei valori: l'Asso vale 1, le altre carte il loro numero; nel programma Fante, Donna e Re valgono 8, 9 e 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 birilli da una carta, in un triangolo di file da 4, 3, 2 e 1.\n- Carte coperte: le carte delle palle, tranne la prima di ogni mazzetto.\n- Tallone: non applicabile.\n- Altre zone: tre mazzetti di palle, da 5, 3 e 2 carte; birilli abbattuti, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutti i birilli e la cima dei mazzetti di palle.\n- Eliminazioni: una palla con un birillo dello stesso valore, oppure con due o tre birilli vicini, se l'ultima cifra della loro somma è il valore della palla (0 per il 10).\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la prima palla in assoluto non può colpire la fila da 4; quando non si abbatte più niente si scarta una volta la cima di tutti i mazzetti e si gioca la seconda palla.\n\n4. Condizione di vittoria\n- Vittoria: i 10 birilli sono tutti abbattuti.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: birilli rimasti in piedi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: la partita in dieci riprese con il punteggio del bowling: se ne gioca una sola.", "fonte": "https://en.wikipedia.org/wiki/Bowling_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Bowling Solitaire (Sid Sackson)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Il mazzo da Asso a 10 è reso con il mazzo da 40 carte in due semi: J vale 8, Q vale 9 e K vale 10.", "L'ultima fila è quella da 4 birilli, la più lontana dal giocatore.", "La carta palla usata esce dal gioco e scopre la successiva del suo mazzetto.", "La pagina descrive due giochi diversi con lo stesso nome: si è analizzato quello di Sid Sackson (1969). Quello di Sierra Online (1988), in cui si riempiono dieci posti in ordine di valore, non è analizzato.", "Si gioca un solo frame: la vittoria è abbattere tutti i birilli, con una o due palle.", "Si simula un solo frame."]}, "builder_originale": {"codice": "def build_s_bowling_solitaire_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Bowling_Solitaire_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 251, 461\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.01), max(_sc, 0.78)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── birilli (griglia) ──\n    _birilli_x0 = margin_x + int((56 - BB_X) * _sx)\n    _birilli_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _birilli_w, _birilli_h = int(207 * _sc), int(213 * _sc)\n    _birilli_nc = 4   # pile per riga\n    _birilli_dx, _birilli_dy = max(_birilli_w // _birilli_nc, CARD_W + 4), 0\n    _birilli_dr = max(_birilli_h // 3, CARD_H + 4)   # passo tra le righe\n    birilli_raw = data.get(\"birilli\", [])\n    from core.geometria import posti_triangolo as _triangolo\n    _birilli_lst = birilli_raw if isinstance(birilli_raw, list) else []\n    _birilli_cop = data.get(\"birilli_coperte\", [0] * len(_birilli_lst))\n    _birilli_sx = _birilli_x0 + max(0, (_birilli_w - 4 * (CARD_W + GAP_X)) // 2)\n    for _ci, (_x, _riga) in enumerate(_triangolo(10)):\n        _pila = _birilli_lst[_ci] if _ci < len(_birilli_lst) else []\n        _nc   = _birilli_cop[_ci] if isinstance(_birilli_cop, list) and _ci < len(_birilli_cop) else 0\n        _top  = _pila[-1] if _pila else None\n        nodi.append({\n            \"carta\":      \"##\" if _top is not None and _nc >= len(_pila) else _top,\n            \"x\":          _birilli_sx + int(_x * (CARD_W + GAP_X)),\n            \"y\":          _birilli_y0 + _riga * (CARD_H + 4),\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_pila),\n            \"carte\":      len(_pila),\n        })\n\n    # ── palla5 (pila) ──\n    _palla5_x0 = margin_x + int((71 - BB_X) * _sx)\n    _palla5_y0 = margin_y + int((268 - BB_Y) * _sy)\n    _palla5_w, _palla5_h = int(40 * _sc), int(85 * _sc)\n    _palla5_dx, _palla5_dy = max(_palla5_w // 5, CARD_W + 4), 0\n    _palla5_nc, _palla5_dr = 5, 0   # una sola fila\n    palla5_raw = data.get(\"palla5\", [])\n    _palla5_lst = palla5_raw if isinstance(palla5_raw, list) else []\n    _palla5_top = _palla5_lst[-1] if _palla5_lst else None\n    nodi.append({\n        \"carta\":      _palla5_top,\n        \"x\":          _palla5_x0,\n        \"y\":          _palla5_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _palla5_top is None,\n        \"depth\":      len(_palla5_lst),\n        \"carte\":      len(_palla5_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── palla3 (pila) ──\n    _palla3_x0 = margin_x + int((142 - BB_X) * _sx)\n    _palla3_y0 = margin_y + int((268 - BB_Y) * _sy)\n    _palla3_w, _palla3_h = int(40 * _sc), int(85 * _sc)\n    _palla3_dx, _palla3_dy = max(_palla3_w // 5, CARD_W + 4), 0\n    _palla3_nc, _palla3_dr = 5, 0   # una sola fila\n    palla3_raw = data.get(\"palla3\", [])\n    _palla3_lst = palla3_raw if isinstance(palla3_raw, list) else []\n    _palla3_top = _palla3_lst[-1] if _palla3_lst else None\n    nodi.append({\n        \"carta\":      _palla3_top,\n        \"x\":          _palla3_x0,\n        \"y\":          _palla3_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _palla3_top is None,\n        \"depth\":      len(_palla3_lst),\n        \"carte\":      len(_palla3_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── palla2 (pila) ──\n    _palla2_x0 = margin_x + int((213 - BB_X) * _sx)\n    _palla2_y0 = margin_y + int((268 - BB_Y) * _sy)\n    _palla2_w, _palla2_h = int(40 * _sc), int(85 * _sc)\n    _palla2_dx, _palla2_dy = max(_palla2_w // 5, CARD_W + 4), 0\n    _palla2_nc, _palla2_dr = 5, 0   # una sola fila\n    palla2_raw = data.get(\"palla2\", [])\n    _palla2_lst = palla2_raw if isinstance(palla2_raw, list) else []\n    _palla2_top = _palla2_lst[-1] if _palla2_lst else None\n    nodi.append({\n        \"carta\":      _palla2_top,\n        \"x\":          _palla2_x0,\n        \"y\":          _palla2_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _palla2_top is None,\n        \"depth\":      len(_palla2_lst),\n        \"carte\":      len(_palla2_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── abbattuti (scarti) ──\n    _abbattuti_x0 = margin_x + int((12 - BB_X) * _sx)\n    _abbattuti_y0 = margin_y + int((365 - BB_Y) * _sy)\n    _abbattuti_w, _abbattuti_h = int(80 * _sc), int(108 * _sc)\n    _abbattuti_dx, _abbattuti_dy = max(_abbattuti_w // 5, CARD_W + 4), 0\n    _abbattuti_nc, _abbattuti_dr = 5, 0   # una sola fila\n    abbattuti_raw = data.get(\"abbattuti\", [])\n    _abbattuti_lst = abbattuti_raw if isinstance(abbattuti_raw, list) else []\n    _abbattuti_top = _abbattuti_lst[-1] if _abbattuti_lst else None\n    nodi.append({\n        \"carta\":      _abbattuti_top,\n        \"x\":          _abbattuti_x0,\n        \"y\":          _abbattuti_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _abbattuti_top is None,\n        \"depth\":      len(_abbattuti_lst),\n        \"carte\":      len(_abbattuti_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_s_bowling_solitaire_wiz"}, "designer": [{"h": 216, "label": "Birilli", "nome": "birilli", "props": {"disposizione": "triangolo", "n": 10, "n_cols": 4, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 208, "x": 128, "y": 16}, {"h": 88, "label": "Palle (5)", "nome": "palla5", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 160, "y": 256}, {"h": 88, "label": "Palle (3)", "nome": "palla3", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 216, "y": 256}, {"h": 88, "label": "Palle (2)", "nome": "palla2", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 272, "y": 256}, {"h": 112, "label": "Abbattuti", "nome": "abbattuti", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 80, "x": 384, "y": 24}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "birilli"}, {"carte": 5, "coperte": "nessuna", "schema": "n_carte", "zona": "palla5"}, {"carte": 3, "coperte": "nessuna", "schema": "n_carte", "zona": "palla3"}, {"carte": 2, "coperte": "nessuna", "schema": "n_carte", "zona": "palla2"}], "fine": [{"esito": "vittoria", "tipo": "zona_vuota", "zona": "birilli"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Birilli rimasti", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 20, dall'Asso al 10 di due semi.\n- Ordine dei valori: l'Asso vale 1, le altre carte il loro numero; nel programma Fante, Donna e Re valgono 8, 9 e 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 birilli da una carta, in un triangolo di file da 4, 3, 2 e 1.\n- Carte coperte: le carte delle palle, tranne la prima di ogni mazzetto.\n- Tallone: non applicabile.\n- Altre zone: tre mazzetti di palle, da 5, 3 e 2 carte; birilli abbattuti, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutti i birilli e la cima dei mazzetti di palle.\n- Eliminazioni: una palla con un birillo dello stesso valore, oppure con due o tre birilli vicini, se l'ultima cifra della loro somma è il valore della palla (0 per il 10).\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la prima palla in assoluto non può colpire la fila da 4; quando non si abbatte più niente si scarta una volta la cima di tutti i mazzetti e si gioca la seconda palla.\n\n4. Condizione di vittoria\n- Vittoria: i 10 birilli sono tutti abbattuti.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: birilli rimasti in piedi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: la partita in dieci riprese con il punteggio del bowling: se ne gioca una sola.", "doppio": false, "gioc": 1, "layout": 0, "m40": true, "m52": false, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Bowling_Solitaire_wiz", "risultato": "carte_in(birilli)", "semi": "cq", "usa_builder_orig": false, "vit_lbl": "Strike o spare", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "abbattuti", "condizione": "sempre", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "birilli,palla5,palla3,palla2", "effetto": "nessuno", "nome": "abbatti_1", "op": "", "param": "| di:2, birilli:birilli, primo_tiro"}, {"a": "fuori_gioco", "a_zona": "abbattuti", "condizione": "sempre", "condizione2": "sempre", "da": "terna(zona)", "da_zona": "birilli,palla5,palla3,palla2", "effetto": "nessuno", "nome": "abbatti_2", "op": "", "param": "| di:3, birilli:birilli, primo_tiro"}, {"a": "fuori_gioco", "a_zona": "abbattuti", "condizione": "sempre", "condizione2": "sempre", "da": "gruppo(zona)", "da_zona": "birilli,palla5,palla3,palla2", "effetto": "nessuno", "nome": "abbatti_3", "op": "", "param": "| di:4, birilli:birilli, primo_tiro"}, {"a": "fuori_gioco", "a_zona": "abbattuti", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "gruppo(zona)", "da_zona": "palla5,palla3,palla2", "effetto": "nessuno", "nome": "seconda_palla_3", "op": "", "param": "| di:3, tutte_le_pile, volte:1, mai:seconda_palla_2+seconda_palla_1"}, {"a": "fuori_gioco", "a_zona": "abbattuti", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "gruppo(zona)", "da_zona": "palla5,palla3,palla2", "effetto": "nessuno", "nome": "seconda_palla_2", "op": "", "param": "| di:2, tutte_le_pile, volte:1, mai:seconda_palla_3+seconda_palla_1"}, {"a": "fuori_gioco", "a_zona": "abbattuti", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "gruppo(zona)", "da_zona": "palla5,palla3,palla2", "effetto": "nessuno", "nome": "seconda_palla_1", "op": "", "param": "| di:1, tutte_le_pile, volte:1, mai:seconda_palla_3+seconda_palla_2"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"disposizione": "triangolo", "etichetta": "Birilli", "n": 10, "nome": "birilli", "tipo": "griglia"}, {"etichetta": "Palle (5)", "nome": "palla5", "tipo": "pila"}, {"etichetta": "Palle (3)", "nome": "palla3", "tipo": "pila"}, {"etichetta": "Palle (2)", "nome": "palla2", "tipo": "pila"}, {"etichetta": "Abbattuti", "nome": "abbattuti", "tipo": "scarti"}]}
