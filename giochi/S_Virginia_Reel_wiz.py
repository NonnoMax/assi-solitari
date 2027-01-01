from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Virginia_Reel_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 3 file da 8 posti, una carta ciascuno (24 in tutto); la prima comincia con un 2, la seconda con un 3, la terza con un 4.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 72 carte coperte.\n"
        "- Altre zone: 8 pile di riserva da una carta; Assi scartati, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila di riserva e le carte delle file non ancora a posto.\n"
        "- Eliminazioni: gli Assi, uno alla volta; quelli della riserva subito.\n"
        "- Basi: i 24 posti delle file, per seme e di 3 in 3, solo su una carta di partenza nella sua fila: 2, 3 o 4; le carte non tornano indietro.\n"
        "- Spostamenti: due carte di partenza che stanno ciascuna nella fila dell'altra si possono scambiare.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: un posto vuoto di una fila si riempie, prima di ogni altra mossa, con la carta di partenza di quella fila, dalla riserva o dalle altre file; la riserva solo con la distribuzione.\n"
        "- Uso del tallone: quando non ci sono altre mosse, si dà una carta scoperta a ogni pila di riserva.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: una carta lascia una fila solo se c'è subito una carta adatta a sostituirla.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non sistemate, senza contare gli Assi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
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
                "nome": "assi",
                "tipo": "scarti",
                "etichetta": "Assi scartati"
            },
            {
                "nome": "fila2",
                "tipo": "griglia",
                "etichetta": "Riga dei 2",
                "n": 8
            },
            {
                "nome": "fila3",
                "tipo": "griglia",
                "etichetta": "Riga dei 3",
                "n": 8
            },
            {
                "nome": "fila4",
                "tipo": "griglia",
                "etichetta": "Riga dei 4",
                "n": 8
            },
            {
                "nome": "riserva",
                "tipo": "colonne",
                "etichetta": "Riserva",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Virginia_Reel_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class VirginiaReelWiz:
    """Logica di una singola partita a S_Virginia_Reel_wiz."""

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
        self.tallone: list = []  # pila singola
        self.assi: list = []  # pila singola (carte uscite dal gioco)
        self.fila2: list = [[] for _ in range(8)]  # 8 pile
        self.fila3: list = [[] for _ in range(8)]  # 8 pile
        self.fila4: list = [[] for _ in range(8)]  # 8 pile
        self.riserva: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # fila2: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('2', '', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.fila2[_i % len(self.fila2)].append(_c)
        # fila3: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('3', '', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.fila3[_i % len(self.fila3)].append(_c)
        # fila4: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('4', '', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.fila4[_i % len(self.fila4)].append(_c)
        # fila2: quante (7)
        for _p, _q in zip(self.fila2, (0, 1, 1, 1, 1, 1, 1, 1)):
            _p.extend(_carte[_pos:_pos + _q])
            _pos += _q
        # fila3: quante (7)
        for _p, _q in zip(self.fila3, (0, 1, 1, 1, 1, 1, 1, 1)):
            _p.extend(_carte[_pos:_pos + _q])
            _pos += _q
        # fila4: quante (7)
        for _p, _q in zip(self.fila4, (0, 1, 1, 1, 1, 1, 1, 1)):
            _p.extend(_carte[_pos:_pos + _q])
            _pos += _q
        # riserva: per_pila (1)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_virginia_reel_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "assi": list(getattr(self, "assi", [])),
                        "fila2": [list(c) for c in getattr(self, "fila2", [])],
                        "fila3": [list(c) for c in getattr(self, "fila3", [])],
                        "fila4": [list(c) for c in getattr(self, "fila4", [])],
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA asso_riserva         ogni_pila(zona)(riserva) -> fuori_gioco(assi)  SE valori_elenco  PAR 1  EFF obbligatoria
    # MOSSA riempi2_riserva      ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila2)  SE valori_elenco e zona_vuota  PAR 2  EFF nessuno
    # MOSSA riempi2_da3          ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila2)  SE valori_elenco e zona_vuota  PAR 2  EFF nessuno
    # MOSSA riempi2_da4          ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila2)  SE valori_elenco e zona_vuota  PAR 2  EFF nessuno
    # MOSSA riempi3_riserva      ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila3)  SE valori_elenco e zona_vuota  PAR 3  EFF nessuno
    # MOSSA riempi3_da2          ogni_pila(zona)(fila2) -> ogni_pila(zona)(fila3)  SE valori_elenco e zona_vuota  PAR 3  EFF nessuno
    # MOSSA riempi3_da4          ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila3)  SE valori_elenco e zona_vuota  PAR 3  EFF nessuno
    # MOSSA riempi4_riserva      ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila4)  SE valori_elenco e zona_vuota  PAR 4  EFF nessuno
    # MOSSA riempi4_da2          ogni_pila(zona)(fila2) -> ogni_pila(zona)(fila4)  SE valori_elenco e zona_vuota  PAR 4  EFF nessuno
    # MOSSA riempi4_da3          ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila4)  SE valori_elenco e zona_vuota  PAR 4  EFF nessuno
    # MOSSA riserva_base2        ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila2)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA fila2_base2          ogni_pila(zona)(fila2) -> ogni_pila(zona)(fila2)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA fila3_base2          ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila2)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA fila4_base2          ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila2)  SE costruzione  PAR sale,stesso_seme,passo:3,base:2  EFF nessuno
    # MOSSA riserva_base3        ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila3)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA fila2_base3          ogni_pila(zona)(fila2) -> ogni_pila(zona)(fila3)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA fila3_base3          ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila3)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA fila4_base3          ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila3)  SE costruzione  PAR sale,stesso_seme,passo:3,base:3  EFF nessuno
    # MOSSA riserva_base4        ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila4)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA fila2_base4          ogni_pila(zona)(fila2) -> ogni_pila(zona)(fila4)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA fila3_base4          ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila4)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA fila4_base4          ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila4)  SE costruzione  PAR sale,stesso_seme,passo:3,base:4  EFF nessuno
    # MOSSA scambia_2_3          ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila2)  SE valori_elenco  PAR 2  EFF scambia_cima
    # MOSSA scambia_2_4          ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila2)  SE valori_elenco  PAR 2  EFF scambia_cima
    # MOSSA scambia_3_4          ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila3)  SE valori_elenco  PAR 3  EFF scambia_cima
    # MOSSA asso_fila2           ogni_pila(zona)(fila2) -> fuori_gioco(assi)  SE valori_elenco  PAR 1  EFF nessuno
    # MOSSA asso_fila3           ogni_pila(zona)(fila3) -> fuori_gioco(assi)  SE valori_elenco  PAR 1  EFF nessuno
    # MOSSA asso_fila4           ogni_pila(zona)(fila4) -> fuori_gioco(assi)  SE valori_elenco  PAR 1  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(riserva)  SE nessuna_altra_mossa  EFF nessuno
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

    def _mosse_asso_riserva(self, stato) -> list:
        """Mosse legali: asso_riserva - ogni_pila(zona)(riserva) -> fuori_gioco(assi) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.assi)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('1',):
                    mosse.append(('asso_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_asso_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.assi.extend(_carte)
        return stato

    def _ammesse_asso_riserva(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        return mosse

    def _mosse_riempi2_riserva(self, stato) -> list:
        """Mosse legali: riempi2_riserva - ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila2) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila2))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('2',)) and (_a_carta is None):
                    mosse.append(('riempi2_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi2_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila2[_i_a].extend(_carte)
        return stato

    def _mosse_riempi2_da3(self, stato) -> list:
        """Mosse legali: riempi2_da3 - ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila2) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila3) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila2))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('2',)) and (_a_carta is None):
                    mosse.append(('riempi2_da3', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi2_da3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila2[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi2_da3(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila3[_m[1]][0][0] != '3'
                and _sostituto('3', {'3'}, ('fila3', _m[1]))]

    def _mosse_riempi2_da4(self, stato) -> list:
        """Mosse legali: riempi2_da4 - ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila2) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila4) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila2))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('2',)) and (_a_carta is None):
                    mosse.append(('riempi2_da4', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi2_da4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila2[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi2_da4(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila4[_m[1]][0][0] != '4'
                and _sostituto('4', {'4'}, ('fila4', _m[1]))]

    def _mosse_riempi3_riserva(self, stato) -> list:
        """Mosse legali: riempi3_riserva - ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila3) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila3))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('3',)) and (_a_carta is None):
                    mosse.append(('riempi3_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi3_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila3[_i_a].extend(_carte)
        return stato

    def _mosse_riempi3_da2(self, stato) -> list:
        """Mosse legali: riempi3_da2 - ogni_pila(zona)(fila2) -> ogni_pila(zona)(fila3) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila2) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila3))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('3',)) and (_a_carta is None):
                    mosse.append(('riempi3_da2', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi3_da2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila3[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi3_da2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila2[_m[1]][0][0] != '2'
                and _sostituto('2', {'2'}, ('fila2', _m[1]))]

    def _mosse_riempi3_da4(self, stato) -> list:
        """Mosse legali: riempi3_da4 - ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila3) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila4) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila3))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('3',)) and (_a_carta is None):
                    mosse.append(('riempi3_da4', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi3_da4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila3[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi3_da4(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila4[_m[1]][0][0] != '4'
                and _sostituto('4', {'4'}, ('fila4', _m[1]))]

    def _mosse_riempi4_riserva(self, stato) -> list:
        """Mosse legali: riempi4_riserva - ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila4) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila4))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('4',)) and (_a_carta is None):
                    mosse.append(('riempi4_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi4_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila4[_i_a].extend(_carte)
        return stato

    def _mosse_riempi4_da2(self, stato) -> list:
        """Mosse legali: riempi4_da2 - ogni_pila(zona)(fila2) -> ogni_pila(zona)(fila4) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila2) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila4))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('4',)) and (_a_carta is None):
                    mosse.append(('riempi4_da2', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi4_da2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila4[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi4_da2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila2[_m[1]][0][0] != '2'
                and _sostituto('2', {'2'}, ('fila2', _m[1]))]

    def _mosse_riempi4_da3(self, stato) -> list:
        """Mosse legali: riempi4_da3 - ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila4) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila3) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila4))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('4',)) and (_a_carta is None):
                    mosse.append(('riempi4_da3', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi4_da3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila4[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi4_da3(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila3[_m[1]][0][0] != '3'
                and _sostituto('3', {'3'}, ('fila3', _m[1]))]

    def _mosse_riserva_base2(self, stato) -> list:
        """Mosse legali: riserva_base2 - ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila2) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila2))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('riserva_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila2[_i_a].extend(_carte)
        return stato

    def _ammesse_riserva_base2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        return mosse

    def _mosse_fila2_base2(self, stato) -> list:
        """Mosse legali: fila2_base2 - ogni_pila(zona)(fila2) -> ogni_pila(zona)(fila2) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila2) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila2))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('fila2_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_fila2_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila2[_i_a].extend(_carte)
        return stato

    def _ammesse_fila2_base2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila2[_m[1]][0][0] != '2'
                and _sostituto('2', {'2'}, ('fila2', _m[1]))]

    def _mosse_fila3_base2(self, stato) -> list:
        """Mosse legali: fila3_base2 - ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila2) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila3) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila2))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('fila3_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_fila3_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila2[_i_a].extend(_carte)
        return stato

    def _ammesse_fila3_base2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila3[_m[1]][0][0] != '3'
                and _sostituto('3', {'3'}, ('fila3', _m[1]))]

    def _mosse_fila4_base2(self, stato) -> list:
        """Mosse legali: fila4_base2 - ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila2) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila4) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila2))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '2':
                    mosse.append(('fila4_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_fila4_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila2[_i_a].extend(_carte)
        return stato

    def _ammesse_fila4_base2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila4[_m[1]][0][0] != '4'
                and _sostituto('4', {'4'}, ('fila4', _m[1]))]

    def _mosse_riserva_base3(self, stato) -> list:
        """Mosse legali: riserva_base3 - ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila3) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila3))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('riserva_base3', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila3[_i_a].extend(_carte)
        return stato

    def _ammesse_riserva_base3(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        return mosse

    def _mosse_fila2_base3(self, stato) -> list:
        """Mosse legali: fila2_base3 - ogni_pila(zona)(fila2) -> ogni_pila(zona)(fila3) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila2) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila3))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('fila2_base3', _i_da, _k, _i_a))
        return mosse

    def _applica_fila2_base3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila3[_i_a].extend(_carte)
        return stato

    def _ammesse_fila2_base3(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila2[_m[1]][0][0] != '2'
                and _sostituto('2', {'2'}, ('fila2', _m[1]))]

    def _mosse_fila3_base3(self, stato) -> list:
        """Mosse legali: fila3_base3 - ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila3) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila3) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila3))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('fila3_base3', _i_da, _k, _i_a))
        return mosse

    def _applica_fila3_base3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila3[_i_a].extend(_carte)
        return stato

    def _ammesse_fila3_base3(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila3[_m[1]][0][0] != '3'
                and _sostituto('3', {'3'}, ('fila3', _m[1]))]

    def _mosse_fila4_base3(self, stato) -> list:
        """Mosse legali: fila4_base3 - ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila3) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila4) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila3))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '3':
                    mosse.append(('fila4_base3', _i_da, _k, _i_a))
        return mosse

    def _applica_fila4_base3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila3[_i_a].extend(_carte)
        return stato

    def _ammesse_fila4_base3(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila4[_m[1]][0][0] != '4'
                and _sostituto('4', {'4'}, ('fila4', _m[1]))]

    def _mosse_riserva_base4(self, stato) -> list:
        """Mosse legali: riserva_base4 - ogni_pila(zona)(riserva) -> ogni_pila(zona)(fila4) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila4))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('riserva_base4', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila4[_i_a].extend(_carte)
        return stato

    def _ammesse_riserva_base4(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        return mosse

    def _mosse_fila2_base4(self, stato) -> list:
        """Mosse legali: fila2_base4 - ogni_pila(zona)(fila2) -> ogni_pila(zona)(fila4) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila2) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila4))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('fila2_base4', _i_da, _k, _i_a))
        return mosse

    def _applica_fila2_base4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila4[_i_a].extend(_carte)
        return stato

    def _ammesse_fila2_base4(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila2[_m[1]][0][0] != '2'
                and _sostituto('2', {'2'}, ('fila2', _m[1]))]

    def _mosse_fila3_base4(self, stato) -> list:
        """Mosse legali: fila3_base4 - ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila4) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila3) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila4))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('fila3_base4', _i_da, _k, _i_a))
        return mosse

    def _applica_fila3_base4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila4[_i_a].extend(_carte)
        return stato

    def _ammesse_fila3_base4(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila3[_m[1]][0][0] != '3'
                and _sostituto('3', {'3'}, ('fila3', _m[1]))]

    def _mosse_fila4_base4(self, stato) -> list:
        """Mosse legali: fila4_base4 - ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila4) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila4) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila4))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 3 and _pila_a[0][0] == '4':
                    mosse.append(('fila4_base4', _i_da, _k, _i_a))
        return mosse

    def _applica_fila4_base4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fila4[_i_a].extend(_carte)
        return stato

    def _ammesse_fila4_base4(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if self.fila4[_m[1]][0][0] != '4'
                and _sostituto('4', {'4'}, ('fila4', _m[1]))]

    def _mosse_scambia_2_3(self, stato) -> list:
        """Mosse legali: scambia_2_3 - ogni_pila(zona)(fila3) -> ogni_pila(zona)(fila2) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila3) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila2))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _da_carta[0] in ('2',):
                    mosse.append(('scambia_2_3', _i_da, _k, _i_a))
        return mosse

    def _applica_scambia_2_3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.fila2[_i_a]
        _pila_a[0:0] = _carte  # sotto la pila
        _pila_da.append(_pila_a.pop())  # la carta che era in cima torna da dove veniva
        return stato

    def _ammesse_scambia_2_3(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        return [_m for _m in mosse
                if self.fila3[_m[1]][0][0] != '3'
                and (len(self.fila2[_m[3]]) == 1 and self.fila2[_m[3]][-1][0] == '3')]

    def _mosse_scambia_2_4(self, stato) -> list:
        """Mosse legali: scambia_2_4 - ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila2) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila4) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila2))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _da_carta[0] in ('2',):
                    mosse.append(('scambia_2_4', _i_da, _k, _i_a))
        return mosse

    def _applica_scambia_2_4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.fila2[_i_a]
        _pila_a[0:0] = _carte  # sotto la pila
        _pila_da.append(_pila_a.pop())  # la carta che era in cima torna da dove veniva
        return stato

    def _ammesse_scambia_2_4(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        return [_m for _m in mosse
                if self.fila4[_m[1]][0][0] != '4'
                and (len(self.fila2[_m[3]]) == 1 and self.fila2[_m[3]][-1][0] == '4')]

    def _mosse_scambia_3_4(self, stato) -> list:
        """Mosse legali: scambia_3_4 - ogni_pila(zona)(fila4) -> ogni_pila(zona)(fila3) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila4) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fila3))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _da_carta[0] in ('3',):
                    mosse.append(('scambia_3_4', _i_da, _k, _i_a))
        return mosse

    def _applica_scambia_3_4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.fila3[_i_a]
        _pila_a[0:0] = _carte  # sotto la pila
        _pila_da.append(_pila_a.pop())  # la carta che era in cima torna da dove veniva
        return stato

    def _ammesse_scambia_3_4(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        return [_m for _m in mosse
                if self.fila4[_m[1]][0][0] != '4'
                and (len(self.fila3[_m[3]]) == 1 and self.fila3[_m[3]][-1][0] == '4')]

    def _mosse_asso_fila2(self, stato) -> list:
        """Mosse legali: asso_fila2 - ogni_pila(zona)(fila2) -> fuori_gioco(assi) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila2) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.assi)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('1',):
                    mosse.append(('asso_fila2', _i_da, _k, _i_a))
        return mosse

    def _applica_asso_fila2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.assi.extend(_carte)
        return stato

    def _ammesse_asso_fila2(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if _sostituto('2', {'2'}, ('fila2', _m[1]))]

    def _mosse_asso_fila3(self, stato) -> list:
        """Mosse legali: asso_fila3 - ogni_pila(zona)(fila3) -> fuori_gioco(assi) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila3) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.assi)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('1',):
                    mosse.append(('asso_fila3', _i_da, _k, _i_a))
        return mosse

    def _applica_asso_fila3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila3[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.assi.extend(_carte)
        return stato

    def _ammesse_asso_fila3(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if _sostituto('3', {'3'}, ('fila3', _m[1]))]

    def _mosse_asso_fila4(self, stato) -> list:
        """Mosse legali: asso_fila4 - ogni_pila(zona)(fila4) -> fuori_gioco(assi) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fila4) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.assi)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('1',):
                    mosse.append(('asso_fila4', _i_da, _k, _i_a))
        return mosse

    def _applica_asso_fila4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fila4[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.assi.extend(_carte)
        return stato

    def _ammesse_asso_fila4(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (all(self.fila2) and all(self.fila3) and all(self.fila4)):
            return []
        def _sostituto(v, visti, tolta):  # c'è una carta di valore v per il posto vuoto?
            if any(p and p[-1][0] == v for p in self.riserva):
                return True
            for z, w in (('fila2', '2'), ('fila3', '3'), ('fila4', '4')):  # una fuori posto di un'altra riga, a sua volta sostituibile
                if w != v and w not in visti and any(
                        len(p) == 1 and p[0][0] == v and (z, i) != tolta
                        for i, p in enumerate(getattr(self, z))) \
                        and _sostituto(w, visti | {w}, tolta):
                    return True
            return False
        return [_m for _m in mosse
                if _sostituto('4', {'4'}, ('fila4', _m[1]))]

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di riserva."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.riserva)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.riserva[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._ammesse_asso_riserva(self._mosse_asso_riserva(stato))
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_riempi2_riserva(stato)
        mosse += self._ammesse_riempi2_da3(self._mosse_riempi2_da3(stato))
        mosse += self._ammesse_riempi2_da4(self._mosse_riempi2_da4(stato))
        mosse += self._mosse_riempi3_riserva(stato)
        mosse += self._ammesse_riempi3_da2(self._mosse_riempi3_da2(stato))
        mosse += self._ammesse_riempi3_da4(self._mosse_riempi3_da4(stato))
        mosse += self._mosse_riempi4_riserva(stato)
        mosse += self._ammesse_riempi4_da2(self._mosse_riempi4_da2(stato))
        mosse += self._ammesse_riempi4_da3(self._mosse_riempi4_da3(stato))
        mosse += self._ammesse_riserva_base2(self._mosse_riserva_base2(stato))
        mosse += self._ammesse_fila2_base2(self._mosse_fila2_base2(stato))
        mosse += self._ammesse_fila3_base2(self._mosse_fila3_base2(stato))
        mosse += self._ammesse_fila4_base2(self._mosse_fila4_base2(stato))
        mosse += self._ammesse_riserva_base3(self._mosse_riserva_base3(stato))
        mosse += self._ammesse_fila2_base3(self._mosse_fila2_base3(stato))
        mosse += self._ammesse_fila3_base3(self._mosse_fila3_base3(stato))
        mosse += self._ammesse_fila4_base3(self._mosse_fila4_base3(stato))
        mosse += self._ammesse_riserva_base4(self._mosse_riserva_base4(stato))
        mosse += self._ammesse_fila2_base4(self._mosse_fila2_base4(stato))
        mosse += self._ammesse_fila3_base4(self._mosse_fila3_base4(stato))
        mosse += self._ammesse_fila4_base4(self._mosse_fila4_base4(stato))
        mosse += self._ammesse_scambia_2_3(self._mosse_scambia_2_3(stato))
        mosse += self._ammesse_scambia_2_4(self._mosse_scambia_2_4(stato))
        mosse += self._ammesse_scambia_3_4(self._mosse_scambia_3_4(stato))
        mosse += self._ammesse_asso_fila2(self._mosse_asso_fila2(stato))
        mosse += self._ammesse_asso_fila3(self._mosse_asso_fila3(stato))
        mosse += self._ammesse_asso_fila4(self._mosse_asso_fila4(stato))
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'asso_riserva':
            stato = self._applica_asso_riserva(stato, mossa)
        elif tipo == 'riempi2_riserva':
            stato = self._applica_riempi2_riserva(stato, mossa)
        elif tipo == 'riempi2_da3':
            stato = self._applica_riempi2_da3(stato, mossa)
        elif tipo == 'riempi2_da4':
            stato = self._applica_riempi2_da4(stato, mossa)
        elif tipo == 'riempi3_riserva':
            stato = self._applica_riempi3_riserva(stato, mossa)
        elif tipo == 'riempi3_da2':
            stato = self._applica_riempi3_da2(stato, mossa)
        elif tipo == 'riempi3_da4':
            stato = self._applica_riempi3_da4(stato, mossa)
        elif tipo == 'riempi4_riserva':
            stato = self._applica_riempi4_riserva(stato, mossa)
        elif tipo == 'riempi4_da2':
            stato = self._applica_riempi4_da2(stato, mossa)
        elif tipo == 'riempi4_da3':
            stato = self._applica_riempi4_da3(stato, mossa)
        elif tipo == 'riserva_base2':
            stato = self._applica_riserva_base2(stato, mossa)
        elif tipo == 'fila2_base2':
            stato = self._applica_fila2_base2(stato, mossa)
        elif tipo == 'fila3_base2':
            stato = self._applica_fila3_base2(stato, mossa)
        elif tipo == 'fila4_base2':
            stato = self._applica_fila4_base2(stato, mossa)
        elif tipo == 'riserva_base3':
            stato = self._applica_riserva_base3(stato, mossa)
        elif tipo == 'fila2_base3':
            stato = self._applica_fila2_base3(stato, mossa)
        elif tipo == 'fila3_base3':
            stato = self._applica_fila3_base3(stato, mossa)
        elif tipo == 'fila4_base3':
            stato = self._applica_fila4_base3(stato, mossa)
        elif tipo == 'riserva_base4':
            stato = self._applica_riserva_base4(stato, mossa)
        elif tipo == 'fila2_base4':
            stato = self._applica_fila2_base4(stato, mossa)
        elif tipo == 'fila3_base4':
            stato = self._applica_fila3_base4(stato, mossa)
        elif tipo == 'fila4_base4':
            stato = self._applica_fila4_base4(stato, mossa)
        elif tipo == 'scambia_2_3':
            stato = self._applica_scambia_2_3(stato, mossa)
        elif tipo == 'scambia_2_4':
            stato = self._applica_scambia_2_4(stato, mossa)
        elif tipo == 'scambia_3_4':
            stato = self._applica_scambia_3_4(stato, mossa)
        elif tipo == 'asso_fila2':
            stato = self._applica_asso_fila2(stato, mossa)
        elif tipo == 'asso_fila3':
            stato = self._applica_asso_fila3(stato, mossa)
        elif tipo == 'asso_fila4':
            stato = self._applica_asso_fila4(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'assi': list(self.assi),
            'fila2': [list(_p) for _p in self.fila2],
            'fila3': [list(_p) for _p in self.fila3],
            'fila4': [list(_p) for _p in self.fila4],
            'riserva': [list(_p) for _p in self.riserva],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.assi = list(salvato['assi'])
        self.fila2 = [list(_p) for _p in salvato['fila2']]
        self.fila3 = [list(_p) for _p in salvato['fila3']]
        self.fila4 = [list(_p) for _p in salvato['fila4']]
        self.riserva = [list(_p) for _p in salvato['riserva']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.assi), tuple(map(tuple, self.fila2)), tuple(map(tuple, self.fila3)), tuple(map(tuple, self.fila4)), tuple(map(tuple, self.riserva)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.assi))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: fuori_base(fila2:2,fila3:3,fila4:4) - 8."""
        return max(0, len(self._mazzo_orig) - sum(len(_p) for _p in self.fila2 if _p and _p[0][0] == '2') - sum(len(_p) for _p in self.fila3 if _p and _p[0][0] == '3') - sum(len(_p) for _p in self.fila4 if _p and _p[0][0] == '4') - 8)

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
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.fila2):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) - self._rango(_sotto) == 3:
                    n += 1
        for p, c in ((p, 0) for p in self.fila3):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) - self._rango(_sotto) == 3:
                    n += 1
        for p, c in ((p, 0) for p in self.fila4):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) - self._rango(_sotto) == 3:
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
    valori = VALORI52
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=VirginiaReelWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Virginia_Reel_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.92)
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

    # ── assi (scarti) ──
    _assi_x0 = margin_x + int((12 - BB_X) * _sx)
    _assi_y0 = margin_y + int((90 - BB_Y) * _sy)
    _assi_w, _assi_h = int(40 * _sc), int(64 * _sc)
    _assi_dx, _assi_dy = max(_assi_w // 5, CARD_W + 4), 0
    _assi_nc, _assi_dr = 5, 0   # una sola fila
    assi_raw = data.get("assi", [])
    _assi_lst = assi_raw if isinstance(assi_raw, list) else []
    _assi_top = _assi_lst[-1] if _assi_lst else None
    nodi.append({
        "carta":      _assi_top,
        "x":          _assi_x0,
        "y":          _assi_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _assi_top is None,
        "depth":      len(_assi_lst),
        "carte":      len(_assi_lst),   # numero di carte (opzione del tavolo)
    })

    # ── fila2 (griglia) ──
    _fila2_x0 = margin_x + int((53 - BB_X) * _sx)
    _fila2_y0 = margin_y + int((12 - BB_Y) * _sy)
    _fila2_w, _fila2_h = int(254 * _sc), int(71 * _sc)
    _fila2_dx, _fila2_dy = max(_fila2_w // 8, CARD_W + 4), 0
    _fila2_nc, _fila2_dr = 8, 0   # una sola fila
    fila2_raw = data.get("fila2", [])
    _fila2_lst = fila2_raw if isinstance(fila2_raw, list) else []
    for _ci in range(8):
        _col = _fila2_lst[_ci] if _ci < len(_fila2_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _fila2_x0 + (_ci % _fila2_nc) * _fila2_dx,
            "y":          _fila2_y0 + (_ci // _fila2_nc) * _fila2_dr + _ci * _fila2_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── fila3 (griglia) ──
    _fila3_x0 = margin_x + int((53 - BB_X) * _sx)
    _fila3_y0 = margin_y + int((90 - BB_Y) * _sy)
    _fila3_w, _fila3_h = int(254 * _sc), int(71 * _sc)
    _fila3_dx, _fila3_dy = max(_fila3_w // 8, CARD_W + 4), 0
    _fila3_nc, _fila3_dr = 8, 0   # una sola fila
    fila3_raw = data.get("fila3", [])
    _fila3_lst = fila3_raw if isinstance(fila3_raw, list) else []
    for _ci in range(8):
        _col = _fila3_lst[_ci] if _ci < len(_fila3_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _fila3_x0 + (_ci % _fila3_nc) * _fila3_dx,
            "y":          _fila3_y0 + (_ci // _fila3_nc) * _fila3_dr + _ci * _fila3_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── fila4 (griglia) ──
    _fila4_x0 = margin_x + int((53 - BB_X) * _sx)
    _fila4_y0 = margin_y + int((168 - BB_Y) * _sy)
    _fila4_w, _fila4_h = int(254 * _sc), int(71 * _sc)
    _fila4_dx, _fila4_dy = max(_fila4_w // 8, CARD_W + 4), 0
    _fila4_nc, _fila4_dr = 8, 0   # una sola fila
    fila4_raw = data.get("fila4", [])
    _fila4_lst = fila4_raw if isinstance(fila4_raw, list) else []
    for _ci in range(8):
        _col = _fila4_lst[_ci] if _ci < len(_fila4_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _fila4_x0 + (_ci % _fila4_nc) * _fila4_dx,
            "y":          _fila4_y0 + (_ci // _fila4_nc) * _fila4_dr + _ci * _fila4_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── riserva (colonne) ──
    _riserva_x0 = margin_x + int((53 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((254 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(254 * _sc), int(113 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 8, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 8, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_cop = data.get("riserva_coperte", [0] * len(_riserva_lst))
    _riserva_sot = data.get("riserva_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _nc  = _riserva_cop[_ci] if _ci < len(_riserva_cop) else 0
        _ns  = _riserva_sot[_ci] if _ci < len(_riserva_sot) else 0
        _x   = _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Il 2, il 3 e il 4 iniziali possono essere di qualsiasi seme e si tolgono dal mazzo prima di distribuire: la pagina non lo precisa.", "La riserva è formata da 8 pile: la distribuzione mette una carta su ogni pila, anche sopra le carte rimaste, ed è giocabile solo la cima.", "Il tallone si distribuisce una volta sola, in 9 giri da 8 carte, senza ridistribuzioni: la pagina non ne prevede.", "«Il vuoto va riempito» è inteso come riempimento immediato: una carta può lasciare una riga solo se c'è subito una sostituta. Lo conferma il confronto con Royal Parade e l'esempio dell'Asso.", "Le carte già al loro posto in una riga, e quelle costruite sopra, non si spostano più.", "La partita è persa quando il tallone è finito e non ci sono più mosse: la pagina non definisce la sconfitta."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 3 file da 8 posti, una carta ciascuno (24 in tutto); la prima comincia con un 2, la seconda con un 3, la terza con un 4.\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: 8 pile di riserva da una carta; Assi scartati, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva e le carte delle file non ancora a posto.\n- Eliminazioni: gli Assi, uno alla volta; quelli della riserva subito.\n- Basi: i 24 posti delle file, per seme e di 3 in 3, solo su una carta di partenza nella sua fila: 2, 3 o 4; le carte non tornano indietro.\n- Spostamenti: due carte di partenza che stanno ciascuna nella fila dell'altra si possono scambiare.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: un posto vuoto di una fila si riempie, prima di ogni altra mossa, con la carta di partenza di quella fila, dalla riserva o dalle altre file; la riserva solo con la distribuzione.\n- Uso del tallone: quando non ci sono altre mosse, si dà una carta scoperta a ogni pila di riserva.\n- Giri del tallone: uno solo.\n- Regole particolari: una carta lascia una fila solo se c'è subito una carta adatta a sostituirla.\n\n4. Condizione di vittoria\n- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate, senza contare gli Assi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 3 file da 8 posti, una carta ciascuno (24 in tutto); la prima comincia con un 2, la seconda con un 3, la terza con un 4.\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: 8 pile di riserva da una carta; Assi scartati, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva e le carte delle file non ancora a posto.\n- Eliminazioni: gli Assi, uno alla volta; quelli della riserva subito.\n- Basi: i 24 posti delle file, per seme e di 3 in 3, solo su una carta di partenza nella sua fila: 2, 3 o 4; le carte non tornano indietro.\n- Spostamenti: due carte di partenza che stanno ciascuna nella fila dell'altra si possono scambiare.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: un posto vuoto di una fila si riempie, prima di ogni altra mossa, con la carta di partenza di quella fila, dalla riserva o dalle altre file; la riserva solo con la distribuzione.\n- Uso del tallone: quando non ci sono altre mosse, si dà una carta scoperta a ogni pila di riserva.\n- Giri del tallone: uno solo.\n- Regole particolari: una carta lascia una fila solo se c'è subito una carta adatta a sostituirla.\n\n4. Condizione di vittoria\n- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate, senza contare gli Assi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Virginia_Reel_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Virginia Reel", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Assi scartati", "nome": "assi", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 12, "y": 90}, {"h": 71, "label": "Riga dei 2", "nome": "fila2", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 254, "x": 53, "y": 12}, {"h": 71, "label": "Riga dei 3", "nome": "fila3", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 254, "x": 53, "y": 90}, {"h": 71, "label": "Riga dei 4", "nome": "fila4", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 254, "x": 53, "y": 168}, {"h": 113, "label": "Riserva", "nome": "riserva", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 254, "x": 53, "y": 254}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "2:", "schema": "scelte", "zona": "fila2"}, {"carte": 1, "coperte": "nessuna", "scelte": "3:", "schema": "scelte", "zona": "fila3"}, {"carte": 1, "coperte": "nessuna", "scelte": "4:", "schema": "scelte", "zona": "fila4"}, {"carte": 7, "coperte": "nessuna", "scelte": "0,1,1,1,1,1,1,1", "schema": "quante", "zona": "fila2"}, {"carte": 7, "coperte": "nessuna", "scelte": "0,1,1,1,1,1,1,1", "schema": "quante", "zona": "fila3"}, {"carte": 7, "coperte": "nessuna", "scelte": "0,1,1,1,1,1,1,1", "schema": "quante", "zona": "fila4"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 72, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: di 3 in 3: 2, 5, 8 e Fante; 3, 6, 9 e Donna; 4, 7, 10 e Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 3 file da 8 posti, una carta ciascuno (24 in tutto); la prima comincia con un 2, la seconda con un 3, la terza con un 4.\n- Carte coperte: nessuna.\n- Tallone: 72 carte coperte.\n- Altre zone: 8 pile di riserva da una carta; Assi scartati, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva e le carte delle file non ancora a posto.\n- Eliminazioni: gli Assi, uno alla volta; quelli della riserva subito.\n- Basi: i 24 posti delle file, per seme e di 3 in 3, solo su una carta di partenza nella sua fila: 2, 3 o 4; le carte non tornano indietro.\n- Spostamenti: due carte di partenza che stanno ciascuna nella fila dell'altra si possono scambiare.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: un posto vuoto di una fila si riempie, prima di ogni altra mossa, con la carta di partenza di quella fila, dalla riserva o dalle altre file; la riserva solo con la distribuzione.\n- Uso del tallone: quando non ci sono altre mosse, si dà una carta scoperta a ogni pila di riserva.\n- Giri del tallone: uno solo.\n- Regole particolari: una carta lascia una fila solo se c'è subito una carta adatta a sostituirla.\n\n4. Condizione di vittoria\n- Vittoria: i 24 posti hanno tutti la loro serie completa di 4 carte.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate, senza contare gli Assi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Virginia_Reel_wiz", "risultato": "fuori_base(fila2:2,fila3:3,fila4:4) - 8", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "assi", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "obbligatoria", "nome": "asso_riserva", "op": "", "param": "1 | buchi:fila2+fila3+fila4"}, {"a": "ogni_pila(zona)", "a_zona": "fila2", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riempi2_riserva", "op": "e", "param": "2"}, {"a": "ogni_pila(zona)", "a_zona": "fila2", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "fila3", "effetto": "nessuno", "nome": "riempi2_da3", "op": "e", "param": "2 | non_a_posto:3,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila2", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "fila4", "effetto": "nessuno", "nome": "riempi2_da4", "op": "e", "param": "2 | non_a_posto:4,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila3", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riempi3_riserva", "op": "e", "param": "3"}, {"a": "ogni_pila(zona)", "a_zona": "fila3", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "fila2", "effetto": "nessuno", "nome": "riempi3_da2", "op": "e", "param": "3 | non_a_posto:2,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila3", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "fila4", "effetto": "nessuno", "nome": "riempi3_da4", "op": "e", "param": "3 | non_a_posto:4,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila4", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riempi4_riserva", "op": "e", "param": "4"}, {"a": "ogni_pila(zona)", "a_zona": "fila4", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "fila2", "effetto": "nessuno", "nome": "riempi4_da2", "op": "e", "param": "4 | non_a_posto:2,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila4", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "fila3", "effetto": "nessuno", "nome": "riempi4_da3", "op": "e", "param": "4 | non_a_posto:3,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila2", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base2", "op": "", "param": "sale,stesso_seme,passo:3,base:2 | buchi:fila2+fila3+fila4"}, {"a": "ogni_pila(zona)", "a_zona": "fila2", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila2", "effetto": "nessuno", "nome": "fila2_base2", "op": "", "param": "sale,stesso_seme,passo:3,base:2 | buchi:fila2+fila3+fila4,non_a_posto:2,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila2", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila3", "effetto": "nessuno", "nome": "fila3_base2", "op": "", "param": "sale,stesso_seme,passo:3,base:2 | buchi:fila2+fila3+fila4,non_a_posto:3,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila2", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila4", "effetto": "nessuno", "nome": "fila4_base2", "op": "", "param": "sale,stesso_seme,passo:3,base:2 | buchi:fila2+fila3+fila4,non_a_posto:4,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila3", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base3", "op": "", "param": "sale,stesso_seme,passo:3,base:3 | buchi:fila2+fila3+fila4"}, {"a": "ogni_pila(zona)", "a_zona": "fila3", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila2", "effetto": "nessuno", "nome": "fila2_base3", "op": "", "param": "sale,stesso_seme,passo:3,base:3 | buchi:fila2+fila3+fila4,non_a_posto:2,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila3", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila3", "effetto": "nessuno", "nome": "fila3_base3", "op": "", "param": "sale,stesso_seme,passo:3,base:3 | buchi:fila2+fila3+fila4,non_a_posto:3,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila3", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila4", "effetto": "nessuno", "nome": "fila4_base3", "op": "", "param": "sale,stesso_seme,passo:3,base:3 | buchi:fila2+fila3+fila4,non_a_posto:4,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila4", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base4", "op": "", "param": "sale,stesso_seme,passo:3,base:4 | buchi:fila2+fila3+fila4"}, {"a": "ogni_pila(zona)", "a_zona": "fila4", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila2", "effetto": "nessuno", "nome": "fila2_base4", "op": "", "param": "sale,stesso_seme,passo:3,base:4 | buchi:fila2+fila3+fila4,non_a_posto:2,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila4", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila3", "effetto": "nessuno", "nome": "fila3_base4", "op": "", "param": "sale,stesso_seme,passo:3,base:4 | buchi:fila2+fila3+fila4,non_a_posto:3,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila4", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila4", "effetto": "nessuno", "nome": "fila4_base4", "op": "", "param": "sale,stesso_seme,passo:3,base:4 | buchi:fila2+fila3+fila4,non_a_posto:4,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "fila2", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila3", "effetto": "scambia_cima", "nome": "scambia_2_3", "op": "", "param": "2 | buchi:fila2+fila3+fila4,non_a_posto:3,scambio:3"}, {"a": "ogni_pila(zona)", "a_zona": "fila2", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila4", "effetto": "scambia_cima", "nome": "scambia_2_4", "op": "", "param": "2 | buchi:fila2+fila3+fila4,non_a_posto:4,scambio:4"}, {"a": "ogni_pila(zona)", "a_zona": "fila3", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila4", "effetto": "scambia_cima", "nome": "scambia_3_4", "op": "", "param": "3 | buchi:fila2+fila3+fila4,non_a_posto:4,scambio:4"}, {"a": "fuori_gioco", "a_zona": "assi", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila2", "effetto": "nessuno", "nome": "asso_fila2", "op": "", "param": "1 | buchi:fila2+fila3+fila4,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "fuori_gioco", "a_zona": "assi", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila3", "effetto": "nessuno", "nome": "asso_fila3", "op": "", "param": "1 | buchi:fila2+fila3+fila4,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "fuori_gioco", "a_zona": "assi", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fila4", "effetto": "nessuno", "nome": "asso_fila4", "op": "", "param": "1 | buchi:fila2+fila3+fila4,sostituibile:riserva=R+fila2=2+fila3=3+fila4=4"}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Assi scartati", "nome": "assi", "tipo": "scarti"}, {"etichetta": "Riga dei 2", "n": 8, "nome": "fila2", "tipo": "griglia"}, {"etichetta": "Riga dei 3", "n": 8, "nome": "fila3", "tipo": "griglia"}, {"etichetta": "Riga dei 4", "n": 8, "nome": "fila4", "tipo": "griglia"}, {"etichetta": "Riserva", "n": 8, "nome": "riserva", "tipo": "colonne"}]}
