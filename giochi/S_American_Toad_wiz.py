from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_American_Toad_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 colonne da una carta (8 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 75 carte coperte.\n"
        "- Altre zone: riserva di 20 carte; 8 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima della riserva, l'ultima di ogni colonna e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle colonne in discesa per seme, con il Re sull'Asso.\n"
        "- Gruppi di carte: fra le colonne, una carta sola oppure la colonna intera se è tutta in ordine.\n"
        "- Posti vuoti: in una colonna vuota va subito la cima della riserva; finita la riserva, la cima del pozzo.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: riempire una colonna vuota dal pozzo non è obbligatorio.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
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
                "nome": "riserva",
                "tipo": "pila",
                "etichetta": "Riserva"
            },
            {
                "nome": "basi_a",
                "tipo": "basi_seme",
                "etichetta": "Basi (prima serie)"
            },
            {
                "nome": "basi_b",
                "tipo": "basi_seme",
                "etichetta": "Basi (seconda serie)"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 8
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_American_Toad_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class AmericanToadWiz:
    """Logica di una singola partita a S_American_Toad_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.riserva: list = []  # pila singola
        self.basi_a: dict = {s: [] for s in semi}  # basi per seme
        self.basi_b: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(8)]  # 8 pile
        self.pozzo: list = []  # pila singola
        self.tallone: list = []  # pila singola
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        self._valore_base = 1  # valore da cui partono le basi (prima_carta)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # riserva: n_carte (20)
        self.riserva.extend(_carte[_pos:_pos + 20])
        _pos += 20
        # basi_a: prima_carta (1)
        _c = _carte[_pos]  # la prima carta va sulla base del suo seme
        _pos += 1
        self.basi_a[_c[1]].append(_c)
        self._valore_base = self._rango(_c)  # le basi partono da questo valore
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
                    "type": "s_american_toad_wiz",
                    "data": {
                        "riserva": list(getattr(self, "riserva", [])),
                        "basi_a": {s: list(v) for s, v in getattr(self, "basi_a", {}).items()},
                        "basi_b": {s: list(v) for s, v in getattr(self, "basi_b", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "tallone": list(getattr(self, "tallone", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_da_riserva    cima(zona)(riserva) -> ogni_pila(zona)(colonne)  SE zona_vuota  EFF obbligatoria
    # MOSSA riserva_base_a       cima(zona)(riserva) -> base_del_seme(zona)(basi_a)  SE sale_dalla_base  EFF nessuno
    # MOSSA riserva_base_b       cima(zona)(riserva) -> base_del_seme(zona)(basi_b)  SE sale_dalla_base  EFF nessuno
    # MOSSA colonna_base_a       ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_a)  SE sale_dalla_base  EFF nessuno
    # MOSSA colonna_base_b       ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_b)  SE sale_dalla_base  EFF nessuno
    # MOSSA pozzo_base_a         pozzo(pozzo) -> base_del_seme(zona)(basi_a)  SE sale_dalla_base  EFF nessuno
    # MOSSA pozzo_base_b         pozzo(pozzo) -> base_del_seme(zona)(basi_b)  SE sale_dalla_base  EFF nessuno
    # MOSSA colonna_intera       sequenza(zona)(colonne) -> ogni_pila(zona)(colonne)  SE costruzione  PAR scende,stesso_seme,giro  EFF nessuno
    # MOSSA carta_tra_colonne    ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE costruzione  PAR scende,stesso_seme,giro  EFF nessuno
    # MOSSA riserva_colonna      cima(zona)(riserva) -> ogni_pila(zona)(colonne)  SE costruzione  PAR scende,stesso_seme,giro  EFF nessuno
    # MOSSA pozzo_colonna        pozzo(pozzo) -> ogni_pila(zona)(colonne)  SE costruzione o zona_vuota  PAR scende,stesso_seme,giro  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone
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

    def _mosse_riempi_da_riserva(self, stato) -> list:
        """Mosse legali: riempi_da_riserva - cima(zona)(riserva) -> ogni_pila(zona)(colonne) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_da_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_da_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_a(self, stato) -> list:
        """Mosse legali: riserva_base_a - cima(zona)(riserva) -> base_del_seme(zona)(basi_a) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('riserva_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_b(self, stato) -> list:
        """Mosse legali: riserva_base_b - cima(zona)(riserva) -> base_del_seme(zona)(basi_b) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('riserva_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_base_a(self, stato) -> list:
        """Mosse legali: colonna_base_a - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_a) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('colonna_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_base_b(self, stato) -> list:
        """Mosse legali: colonna_base_b - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_b) se sale_dalla_base"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (self._rango(_da_carta) == self._valore_base if _a_carta is None else (_da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) % len(self.VALORI) + 1)):
                    mosse.append(('colonna_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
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

    def _ordinata_colonna_intera(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and (self._rango(_s[_j]) - self._rango(_s[_j + 1])) % len(self.VALORI) == 1) for _j in range(len(_s) - 1))

    def _mosse_colonna_intera(self, stato) -> list:
        """Mosse legali: colonna_intera - sequenza(zona)(colonne) -> ogni_pila(zona)(colonne) se costruzione"""
        mosse = []
        # Strategia: si sposta la sequenza ordinata più lunga in fondo a ogni pila
        # (così si scopre una carta o si svuota la pila). Per provare anche le
        # sequenze più corte: for _j in range(0, len(_p)) if self._ordinata_colonna_intera(_p[_j:])
        _sorgenti = []
        for _i, _p in enumerate(self.colonne):
            _j = next((_j for _j in range(0, len(_p))
                       if self._ordinata_colonna_intera(_p[_j:])), None)
            if _j is not None:
                _sorgenti.append((_i, _p, len(_p) - _j))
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
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1:
                    mosse.append(('colonna_intera', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_intera(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_carta_tra_colonne(self, stato) -> list:
        """Mosse legali: carta_tra_colonne - ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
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
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1:
                    mosse.append(('carta_tra_colonne', _i_da, _k, _i_a))
        return mosse

    def _applica_carta_tra_colonne(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_colonna(self, stato) -> list:
        """Mosse legali: riserva_colonna - cima(zona)(riserva) -> ogni_pila(zona)(colonne) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1:
                    mosse.append(('riserva_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_colonna(self, stato) -> list:
        """Mosse legali: pozzo_colonna - pozzo(pozzo) -> ogni_pila(zona)(colonne) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1) or (_a_carta is None):
                    mosse.append(('pozzo_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        if self.pozzo and self._giri_pesca < 1:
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
        _obbligate = self._mosse_riempi_da_riserva(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_riserva_base_a(stato)
        mosse += self._mosse_riserva_base_b(stato)
        mosse += self._mosse_colonna_base_a(stato)
        mosse += self._mosse_colonna_base_b(stato)
        mosse += self._mosse_pozzo_base_a(stato)
        mosse += self._mosse_pozzo_base_b(stato)
        mosse += self._mosse_colonna_intera(stato)
        mosse += self._mosse_carta_tra_colonne(stato)
        mosse += self._mosse_riserva_colonna(stato)
        mosse += self._mosse_pozzo_colonna(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_da_riserva':
            stato = self._applica_riempi_da_riserva(stato, mossa)
        elif tipo == 'riserva_base_a':
            stato = self._applica_riserva_base_a(stato, mossa)
        elif tipo == 'riserva_base_b':
            stato = self._applica_riserva_base_b(stato, mossa)
        elif tipo == 'colonna_base_a':
            stato = self._applica_colonna_base_a(stato, mossa)
        elif tipo == 'colonna_base_b':
            stato = self._applica_colonna_base_b(stato, mossa)
        elif tipo == 'pozzo_base_a':
            stato = self._applica_pozzo_base_a(stato, mossa)
        elif tipo == 'pozzo_base_b':
            stato = self._applica_pozzo_base_b(stato, mossa)
        elif tipo == 'colonna_intera':
            stato = self._applica_colonna_intera(stato, mossa)
        elif tipo == 'carta_tra_colonne':
            stato = self._applica_carta_tra_colonne(stato, mossa)
        elif tipo == 'riserva_colonna':
            stato = self._applica_riserva_colonna(stato, mossa)
        elif tipo == 'pozzo_colonna':
            stato = self._applica_pozzo_colonna(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'riserva': list(self.riserva),
            'basi_a': {_s: list(_p) for _s, _p in self.basi_a.items()},
            'basi_b': {_s: list(_p) for _s, _p in self.basi_b.items()},
            'colonne': [list(_p) for _p in self.colonne],
            'pozzo': list(self.pozzo),
            'tallone': list(self.tallone),
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.riserva = list(salvato['riserva'])
        self.basi_a = {_s: list(_p) for _s, _p in salvato['basi_a'].items()}
        self.basi_b = {_s: list(_p) for _s, _p in salvato['basi_b'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.pozzo = list(salvato['pozzo'])
        self.tallone = list(salvato['tallone'])
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.riserva), tuple(tuple(_p) for _p in self.basi_a.values()), tuple(tuple(_p) for _p in self.basi_b.values()), tuple(map(tuple, self.colonne)), tuple(self.pozzo), tuple(self.tallone),)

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
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.colonne):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and (self._rango(_sotto) - self._rango(_su)) % len(self.VALORI) == 1:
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

    engine = GameEngine(game_class=AmericanToadWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_American_Toad_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.75), max(_sc, 0.88)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── riserva (pila) ──
    _riserva_x0 = margin_x + int((12 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(40 * _sc), int(71 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 5, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 5, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_top = _riserva_lst[-1] if _riserva_lst else None
    nodi.append({
        "carta":      _riserva_top,
        "x":          _riserva_x0,
        "y":          _riserva_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _riserva_top is None,
        "depth":      len(_riserva_lst),
        "carte":      len(_riserva_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi_a (basi_seme) ──
    _basi_a_x0 = margin_x + int((59 - BB_X) * _sx)
    _basi_a_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_a_w, _basi_a_h = int(118 * _sc), int(71 * _sc)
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

    # ── basi_b (basi_seme) ──
    _basi_b_x0 = margin_x + int((189 - BB_X) * _sx)
    _basi_b_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_b_w, _basi_b_h = int(118 * _sc), int(71 * _sc)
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

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((101 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(251 * _sc), int(267 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 8, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 8, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []
        _nc  = _colonne_cop[_ci] if _ci < len(_colonne_cop) else 0
        _ns  = _colonne_sot[_ci] if _ci < len(_colonne_sot) else 0
        _x   = _colonne_x0 + (_ci % _colonne_nc) * _colonne_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((272 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((207 - BB_Y) * _sy)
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

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((272 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((289 - BB_Y) * _sy)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le 8 basi sono due per seme, rese come due zone di basi per seme; il valore di partenza dato dalla prima carta vale per entrambe e ogni base si ferma a 13 carte.", "Tutte le carte della riserva sono considerate visibili, ma si gioca solo quella in cima: la fonte non dice se sono coperte.", "«Due passaggi nel tallone» significa che il pozzo si ribalta una sola volta, senza mescolare.", "Per riempire una colonna vuota a riserva finita si usa la carta in cima al pozzo; il riempimento non è obbligatorio.", "Le carte non tornano dalle basi alle colonne: la fonte non lo prevede.", "Anche la cima della riserva e quella del pozzo vanno sulle colonne seguendo la costruzione per seme.", "Sconfitta quando non ci sono più mosse possibili (la fonte non la definisce)."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da una carta (8 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 75 carte coperte.\n- Altre zone: riserva di 20 carte; 8 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della riserva, l'ultima di ogni colonna e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa per seme, con il Re sull'Asso.\n- Gruppi di carte: fra le colonne, una carta sola oppure la colonna intera se è tutta in ordine.\n- Posti vuoti: in una colonna vuota va subito la cima della riserva; finita la riserva, la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire una colonna vuota dal pozzo non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da una carta (8 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 75 carte coperte.\n- Altre zone: riserva di 20 carte; 8 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della riserva, l'ultima di ogni colonna e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa per seme, con il Re sull'Asso.\n- Gruppi di carte: fra le colonne, una carta sola oppure la colonna intera se è tutta in ordine.\n- Posti vuoti: in una colonna vuota va subito la cima della riserva; finita la riserva, la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire una colonna vuota dal pozzo non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/American_Toad_%28card_game%29", "regole_non_esprimibili": [], "titolo": "American Toad", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte non tornano dalle basi alle colonne: la fonte non lo prevede.", "modifiche": [["cp", "carta_tra_colonne", "riporta_basi_a", {"da": "base_del_seme(zona)", "da_zona": "basi_a", "effetto": "nessuno"}], ["cp", "riporta_basi_a", "riporta_basi_b", {"da": "base_del_seme(zona)", "da_zona": "basi_b", "effetto": "nessuno"}]], "frasi": [["Le carte non tornano dalle basi alle colonne: la fonte non lo prevede.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "«Due passaggi nel tallone» significa che il pozzo si ribalta una sola volta, senza mescolare.", "modifiche": [["m", "pesca", {"effetto": "nessuno"}]], "frasi": [["«Due passaggi nel tallone» significa che il pozzo si ribalta una sola volta, senza mescolare.", "Risposta «No»: il pozzo non si ribalta."]]}], "note": ["Le 8 basi sono due per seme, rese come due zone di basi per seme; il valore di partenza dato dalla prima carta vale per entrambe e ogni base si ferma a 13 carte.", "Sconfitta quando non ci sono più mosse possibili (la fonte non la definisce).", "Tutte le carte della riserva sono considerate visibili, ma si gioca solo quella in cima: la fonte non dice se sono coperte."]}, "builder_originale": {"codice": "def build_s_american_toad_wiz(zona, width, height):\n    \"\"\"Builder layout per S_American_Toad_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 356\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.75), max(_sc, 0.88)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── riserva (pila) ──\n    _riserva_x0 = margin_x + int((12 - BB_X) * _sx)\n    _riserva_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _riserva_w, _riserva_h = int(40 * _sc), int(71 * _sc)\n    _riserva_dx, _riserva_dy = max(_riserva_w // 5, CARD_W + 4), 0\n    _riserva_nc, _riserva_dr = 5, 0   # una sola fila\n    riserva_raw = data.get(\"riserva\", [])\n    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []\n    _riserva_top = _riserva_lst[-1] if _riserva_lst else None\n    nodi.append({\n        \"carta\":      _riserva_top,\n        \"x\":          _riserva_x0,\n        \"y\":          _riserva_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _riserva_top is None,\n        \"depth\":      len(_riserva_lst),\n        \"carte\":      len(_riserva_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── basi_a (basi_seme) ──\n    _basi_a_x0 = margin_x + int((59 - BB_X) * _sx)\n    _basi_a_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_a_w, _basi_a_h = int(118 * _sc), int(71 * _sc)\n    _basi_a_dx, _basi_a_dy = max(_basi_a_w // 4, CARD_W + 4), 0\n    _basi_a_nc, _basi_a_dr = 4, 0   # una sola fila\n    basi_a_raw = data.get(\"basi_a\", {})\n    _semi_ord_basi_a = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_a):\n        _p = basi_a_raw.get(_s, []) if isinstance(basi_a_raw, dict) \\\n            else (basi_a_raw[_i] if _i < len(basi_a_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_a_x0 + (_i % _basi_a_nc) * _basi_a_dx,\n            \"y\":          _basi_a_y0 + (_i // _basi_a_nc) * _basi_a_dr + _i * _basi_a_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── basi_b (basi_seme) ──\n    _basi_b_x0 = margin_x + int((189 - BB_X) * _sx)\n    _basi_b_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_b_w, _basi_b_h = int(118 * _sc), int(71 * _sc)\n    _basi_b_dx, _basi_b_dy = max(_basi_b_w // 4, CARD_W + 4), 0\n    _basi_b_nc, _basi_b_dr = 4, 0   # una sola fila\n    basi_b_raw = data.get(\"basi_b\", {})\n    _semi_ord_basi_b = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_b):\n        _p = basi_b_raw.get(_s, []) if isinstance(basi_b_raw, dict) \\\n            else (basi_b_raw[_i] if _i < len(basi_b_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_b_x0 + (_i % _basi_b_nc) * _basi_b_dx,\n            \"y\":          _basi_b_y0 + (_i // _basi_b_nc) * _basi_b_dr + _i * _basi_b_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── colonne (colonne) ──\n    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)\n    _colonne_y0 = margin_y + int((101 - BB_Y) * _sy)\n    _colonne_w, _colonne_h = int(251 * _sc), int(267 * _sc)\n    _colonne_dx, _colonne_dy = max(_colonne_w // 8, CARD_W + 4), 0\n    _colonne_nc, _colonne_dr = 8, 0   # una sola fila\n    colonne_raw = data.get(\"colonne\", [])\n    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []\n    _colonne_cop = data.get(\"colonne_coperte\", [0] * len(_colonne_lst))\n    _colonne_sot = data.get(\"colonne_scoperte_sotto\", [])   # scoperte posate sotto le coperte\n    for _ci in range(8):\n        _col = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []\n        _nc  = _colonne_cop[_ci] if _ci < len(_colonne_cop) else 0\n        _ns  = _colonne_sot[_ci] if _ci < len(_colonne_sot) else 0\n        _x   = _colonne_x0 + (_ci % _colonne_nc) * _colonne_dx\n        if not _col:\n            nodi.append({\"carta\": None, \"x\": _x, \"y\": _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr, \"visibile\": True,\n                         \"cliccabile\": False, \"vuoto\": True, \"depth\": 0})\n        _y = _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr\n        for _k, _carta in enumerate(_col):\n            _coperta = _ns <= _k < _nc\n            nodi.append({\n                \"carta\":      \"##\" if _coperta else _carta,\n                \"x\":          _x,\n                \"y\":          _y,\n                \"visibile\":   True,\n                \"cliccabile\": True,\n                \"vuoto\":      False,\n                \"depth\":      _k,\n                \"carte\":      len(_col) if _k == len(_col) - 1 else 0,\n            })\n            _y += 8 if _coperta else 40   # il valore della carta resta leggibile\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((272 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((207 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((272 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((289 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(71 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    return nodi", "nome": "build_s_american_toad_wiz"}, "designer": [{"h": 71, "label": "Riserva", "nome": "riserva", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Basi (prima serie)", "nome": "basi_a", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 59, "y": 12}, {"h": 71, "label": "Basi (seconda serie)", "nome": "basi_b", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 189, "y": 12}, {"h": 267, "label": "Colonne", "nome": "colonne", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 251, "x": 12, "y": 101}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 272, "y": 207}, {"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 272, "y": 289}], "distrib": [{"carte": 20, "coperte": "nessuna", "schema": "n_carte", "zona": "riserva"}, {"carte": 1, "coperte": "nessuna", "schema": "prima_carta", "zona": "basi_a"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 75, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da una carta (8 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 75 carte coperte.\n- Altre zone: riserva di 20 carte; 8 basi, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della riserva, l'ultima di ogni colonna e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dalla carta di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa per seme, con il Re sull'Asso.\n- Gruppi di carte: fra le colonne, una carta sola oppure la colonna intera se è tutta in ordine.\n- Posti vuoti: in una colonna vuota va subito la cima della riserva; finita la riserva, la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: riempire una colonna vuota dal pozzo non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_American_Toad_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "riserva", "effetto": "obbligatoria", "nome": "riempi_da_riserva", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_b", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_b", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_a", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "sale_dalla_base", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_b", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "costruzione", "condizione2": "sempre", "da": "sequenza(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_intera", "op": "", "param": "scende,stesso_seme,giro"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "carta_tra_colonne", "op": "", "param": "scende,stesso_seme,giro"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_colonna", "op": "", "param": "scende,stesso_seme,giro"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_colonna", "op": "o", "param": "scende,stesso_seme,giro"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Riserva", "nome": "riserva", "tipo": "pila"}, {"etichetta": "Basi (prima serie)", "nome": "basi_a", "tipo": "basi_seme"}, {"etichetta": "Basi (seconda serie)", "nome": "basi_b", "tipo": "basi_seme"}, {"etichetta": "Colonne", "n": 8, "nome": "colonne", "tipo": "colonne"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}]}
