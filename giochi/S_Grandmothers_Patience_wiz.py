from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Grandmothers_Patience_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 22 pile da una carta (22 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 81 carte coperte.\n"
        "- Altre zone: 8 basi, una con un Re; posto per la carta girata e 4 posti di riserva, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila, le carte di riserva e la carta girata.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: la carta girata va su una pila qualsiasi, fino a 2 carte per pila; pile e riserva danno carte solo alle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: una pila vuota si riempie subito dal tallone; in un posto di riserva vuoto va la carta girata.\n"
        "- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il valore da cui partono le basi è fisso: Re per quelle in discesa, Asso per quelle in salita.\n"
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
                "nome": "carta",
                "tipo": "pila",
                "etichetta": "Carta girata"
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
                "n": 22
            },
            {
                "nome": "riserva",
                "tipo": "griglia",
                "etichetta": "Carte da parte",
                "n": 4
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Grandmothers_Patience_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class GrandmothersPatienceWiz:
    """Logica di una singola partita a S_Grandmothers_Patience_wiz."""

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
        self.carta: list = []  # pila singola
        self.basi_su: list = [[] for _ in range(4)]  # 4 pile
        self.basi_giu: list = [[] for _ in range(4)]  # 4 pile
        self.tableau: list = [[] for _ in range(22)]  # 22 pile
        self.riserva: list = [[] for _ in range(4)]  # 4 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_giu: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('K', '', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi_giu[_i % len(self.basi_giu)].append(_c)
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
                    "type": "s_grandmothers_patience_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "carta": list(getattr(self, "carta", [])),
                        "basi_su": [list(c) for c in getattr(self, "basi_su", [])],
                        "basi_giu": [list(c) for c in getattr(self, "basi_giu", [])],
                        "tableau": [list(c) for c in getattr(self, "tableau", [])],
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA tableau_basi_su      ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_seme  EFF nessuno
    # MOSSA tableau_apre_basi_su ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_su)  SE base_unica e valori_elenco  PAR 1  EFF nessuno
    # MOSSA tableau_basi_giu     ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA tableau_apre_basi_giu ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_giu)  SE base_unica e valori_elenco  PAR K  EFF nessuno
    # MOSSA riserva_basi_su      ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_seme  EFF nessuno
    # MOSSA riserva_apre_basi_su ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_su)  SE base_unica e valori_elenco  PAR 1  EFF nessuno
    # MOSSA riserva_basi_giu     ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA riserva_apre_basi_giu ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_giu)  SE base_unica e valori_elenco  PAR K  EFF nessuno
    # MOSSA carta_basi_su        cima(zona)(carta) -> ogni_pila(zona)(basi_su)  SE costruzione  PAR sale,stesso_seme  EFF nessuno
    # MOSSA carta_apre_basi_su   cima(zona)(carta) -> ogni_pila(zona)(basi_su)  SE base_unica e valori_elenco  PAR 1  EFF nessuno
    # MOSSA carta_basi_giu       cima(zona)(carta) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA carta_apre_basi_giu  cima(zona)(carta) -> ogni_pila(zona)(basi_giu)  SE base_unica e valori_elenco  PAR K  EFF nessuno
    # MOSSA riempi_tableau       cima(zona)(tallone) -> ogni_pila(zona)(tableau)  SE zona_vuota  EFF obbligatoria
    # MOSSA carta_tableau        cima(zona)(carta) -> ogni_pila(zona)(tableau)  SE sempre  EFF nessuno
    # MOSSA carta_riserva        cima(zona)(carta) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF nessuno
    # MOSSA gira                 cima(zona)(tallone) -> cima(zona)(carta)  SE zona_vuota  EFF nessuno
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
        """Mosse legali: tableau_basi_su - ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_su) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('tableau_basi_su', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_basi_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_apre_basi_su(self, stato) -> list:
        """Mosse legali: tableau_apre_basi_su - ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_su) se base_unica e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_su if _p)) and (_da_carta[0] in ('1',)):
                    mosse.append(('tableau_apre_basi_su', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_apre_basi_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_basi_giu(self, stato) -> list:
        """Mosse legali: tableau_basi_giu - ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('tableau_basi_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_basi_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_apre_basi_giu(self, stato) -> list:
        """Mosse legali: tableau_apre_basi_giu - ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi_giu) se base_unica e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_giu if _p)) and (_da_carta[0] in ('K',)):
                    mosse.append(('tableau_apre_basi_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_apre_basi_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_basi_su(self, stato) -> list:
        """Mosse legali: riserva_basi_su - ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_su) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('riserva_basi_su', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_basi_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_apre_basi_su(self, stato) -> list:
        """Mosse legali: riserva_apre_basi_su - ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_su) se base_unica e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_su if _p)) and (_da_carta[0] in ('1',)):
                    mosse.append(('riserva_apre_basi_su', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_apre_basi_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_basi_giu(self, stato) -> list:
        """Mosse legali: riserva_basi_giu - ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('riserva_basi_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_basi_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_apre_basi_giu(self, stato) -> list:
        """Mosse legali: riserva_apre_basi_giu - ogni_pila(zona)(riserva) -> ogni_pila(zona)(basi_giu) se base_unica e valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_giu if _p)) and (_da_carta[0] in ('K',)):
                    mosse.append(('riserva_apre_basi_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_apre_basi_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_carta_basi_su(self, stato) -> list:
        """Mosse legali: carta_basi_su - cima(zona)(carta) -> ogni_pila(zona)(basi_su) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.carta, 1)] if self.carta else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('carta_basi_su', _i_da, _k, _i_a))
        return mosse

    def _applica_carta_basi_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.carta
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_carta_apre_basi_su(self, stato) -> list:
        """Mosse legali: carta_apre_basi_su - cima(zona)(carta) -> ogni_pila(zona)(basi_su) se base_unica e valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.carta, 1)] if self.carta else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_su if _p)) and (_da_carta[0] in ('1',)):
                    mosse.append(('carta_apre_basi_su', _i_da, _k, _i_a))
        return mosse

    def _applica_carta_apre_basi_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.carta
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_carta_basi_giu(self, stato) -> list:
        """Mosse legali: carta_basi_giu - cima(zona)(carta) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.carta, 1)] if self.carta else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('carta_basi_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_carta_basi_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.carta
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_carta_apre_basi_giu(self, stato) -> list:
        """Mosse legali: carta_apre_basi_giu - cima(zona)(carta) -> ogni_pila(zona)(basi_giu) se base_unica e valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.carta, 1)] if self.carta else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_giu if _p)) and (_da_carta[0] in ('K',)):
                    mosse.append(('carta_apre_basi_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_carta_apre_basi_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.carta
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_tableau(self, stato) -> list:
        """Mosse legali: riempi_tableau - cima(zona)(tallone) -> ogni_pila(zona)(tableau) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tableau[_i_a].extend(_carte)
        return stato

    def _mosse_carta_tableau(self, stato) -> list:
        """Mosse legali: carta_tableau - cima(zona)(carta) -> ogni_pila(zona)(tableau) se sempre"""
        mosse = []
        _sorgenti = [(None, self.carta, 1)] if self.carta else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('carta_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_carta_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.carta
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tableau[_i_a].extend(_carte)
        return stato

    def _ammesse_carta_tableau(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.tableau[_m[3]]) + _m[2] <= 2]

    def _mosse_carta_riserva(self, stato) -> list:
        """Mosse legali: carta_riserva - cima(zona)(carta) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.carta, 1)] if self.carta else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('carta_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_carta_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.carta
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_gira(self, stato) -> list:
        """Mosse legali: gira - cima(zona)(tallone) -> cima(zona)(carta) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.carta)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('gira', _i_da, _k, _i_a))
        return mosse

    def _applica_gira(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.carta.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_tableau_basi_su(stato)
        mosse += self._mosse_tableau_apre_basi_su(stato)
        mosse += self._mosse_tableau_basi_giu(stato)
        mosse += self._mosse_tableau_apre_basi_giu(stato)
        mosse += self._mosse_riserva_basi_su(stato)
        mosse += self._mosse_riserva_apre_basi_su(stato)
        mosse += self._mosse_riserva_basi_giu(stato)
        mosse += self._mosse_riserva_apre_basi_giu(stato)
        mosse += self._mosse_carta_basi_su(stato)
        mosse += self._mosse_carta_apre_basi_su(stato)
        mosse += self._mosse_carta_basi_giu(stato)
        mosse += self._mosse_carta_apre_basi_giu(stato)
        _obbligate = self._mosse_riempi_tableau(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_carta_tableau(self._mosse_carta_tableau(stato))
        mosse += self._mosse_carta_riserva(stato)
        mosse += self._mosse_gira(stato)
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
        elif tipo == 'riserva_basi_su':
            stato = self._applica_riserva_basi_su(stato, mossa)
        elif tipo == 'riserva_apre_basi_su':
            stato = self._applica_riserva_apre_basi_su(stato, mossa)
        elif tipo == 'riserva_basi_giu':
            stato = self._applica_riserva_basi_giu(stato, mossa)
        elif tipo == 'riserva_apre_basi_giu':
            stato = self._applica_riserva_apre_basi_giu(stato, mossa)
        elif tipo == 'carta_basi_su':
            stato = self._applica_carta_basi_su(stato, mossa)
        elif tipo == 'carta_apre_basi_su':
            stato = self._applica_carta_apre_basi_su(stato, mossa)
        elif tipo == 'carta_basi_giu':
            stato = self._applica_carta_basi_giu(stato, mossa)
        elif tipo == 'carta_apre_basi_giu':
            stato = self._applica_carta_apre_basi_giu(stato, mossa)
        elif tipo == 'riempi_tableau':
            stato = self._applica_riempi_tableau(stato, mossa)
        elif tipo == 'carta_tableau':
            stato = self._applica_carta_tableau(stato, mossa)
        elif tipo == 'carta_riserva':
            stato = self._applica_carta_riserva(stato, mossa)
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'carta': list(self.carta),
            'basi_su': [list(_p) for _p in self.basi_su],
            'basi_giu': [list(_p) for _p in self.basi_giu],
            'tableau': [list(_p) for _p in self.tableau],
            'riserva': [list(_p) for _p in self.riserva],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.carta = list(salvato['carta'])
        self.basi_su = [list(_p) for _p in salvato['basi_su']]
        self.basi_giu = [list(_p) for _p in salvato['basi_giu']]
        self.tableau = [list(_p) for _p in salvato['tableau']]
        self.riserva = [list(_p) for _p in salvato['riserva']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.carta), tuple(map(tuple, self.basi_su)), tuple(map(tuple, self.basi_giu)), tuple(map(tuple, self.tableau)), tuple(map(tuple, self.riserva)),)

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

    engine = GameEngine(game_class=GrandmothersPatienceWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Grandmothers_Patience_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 24, 16, 272, 336
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.29), max(_sc, 0.44)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((192 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((280 - BB_Y) * _sy)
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

    # ── carta (pila) ──
    _carta_x0 = margin_x + int((248 - BB_X) * _sx)
    _carta_y0 = margin_y + int((280 - BB_Y) * _sy)
    _carta_w, _carta_h = int(48 * _sc), int(72 * _sc)
    _carta_dx, _carta_dy = max(_carta_w // 5, CARD_W + 4), 0
    _carta_nc, _carta_dr = 5, 0   # una sola fila
    carta_raw = data.get("carta", [])
    _carta_lst = carta_raw if isinstance(carta_raw, list) else []
    _carta_top = _carta_lst[-1] if _carta_lst else None
    nodi.append({
        "carta":      _carta_top,
        "x":          _carta_x0,
        "y":          _carta_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _carta_top is None,
        "depth":      len(_carta_lst),
        "carte":      len(_carta_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi_su (griglia) ──
    _basi_su_x0 = margin_x + int((32 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((16 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(120 * _sc), int(80 * _sc)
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
    _basi_giu_x0 = margin_x + int((168 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((16 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(120 * _sc), int(80 * _sc)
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
    _tableau_x0 = margin_x + int((26 - BB_X) * _sx)
    _tableau_y0 = margin_y + int((118 - BB_Y) * _sy)
    _tableau_w, _tableau_h = int(266 * _sc), int(149 * _sc)
    _tableau_dx, _tableau_dy = max(_tableau_w // 22, CARD_W + 4), 0
    _tableau_nc, _tableau_dr = 22, 0   # una sola fila
    tableau_raw = data.get("tableau", [])
    _tableau_lst = tableau_raw if isinstance(tableau_raw, list) else []
    _tableau_cop = data.get("tableau_coperte", [0] * len(_tableau_lst))
    _tableau_sot = data.get("tableau_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(22):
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

    # ── riserva (griglia) ──
    _riserva_x0 = margin_x + int((24 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((280 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(118 * _sc), int(71 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 4, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 4, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    for _ci in range(4):
        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx,
            "y":          _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr + _ci * _riserva_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Il valore di partenza è sempre il Re per le basi in discesa e l'Asso per quelle in salita: costruzioni a giro e tableau senza vincoli rendono i valori equivalenti, quindi le probabilità non cambiano.", "La carta girata si mette subito su una base, su una colonna del tableau o tra le carte messe da parte."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 22 pile da una carta (22 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 81 carte coperte.\n- Altre zone: 8 basi, una con un Re; posto per la carta girata e 4 posti di riserva, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila, le carte di riserva e la carta girata.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va su una pila qualsiasi, fino a 2 carte per pila; pile e riserva danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone; in un posto di riserva vuoto va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il valore da cui partono le basi è fisso: Re per quelle in discesa, Asso per quelle in salita.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 22 pile da una carta (22 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 81 carte coperte.\n- Altre zone: 8 basi, una con un Re; posto per la carta girata e 4 posti di riserva, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila, le carte di riserva e la carta girata.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va su una pila qualsiasi, fino a 2 carte per pila; pile e riserva danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone; in un posto di riserva vuoto va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il valore da cui partono le basi è fisso: Re per quelle in discesa, Asso per quelle in salita.\n- Regole non applicate: non applicabile.", "fonte": "https://www.solitaireforever.com/sf2/games/grandmammas.html", "regole_non_esprimibili": [], "titolo": "Grandmother's Patience", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Il valore di partenza è sempre il Re per le basi in discesa e l'Asso per quelle in salita: costruzioni a giro e tableau senza vincoli rendono i valori equivalenti, quindi le probabilità non cambiano."]}, "builder_originale": {"codice": "def build_s_grandmothers_patience_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Grandmothers_Patience_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 26, 29, 266, 324\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - (CARD_H + 24) * 1) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 0.0), max(_sc, 0.81)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((26 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((29 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(71 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── carta (pila) ──\n    _carta_x0, _carta_y0 = margin_x + 1 * col_w, _y_auto\n    _carta_w, _carta_h = 5 * col_w, CARD_H\n    _carta_dx, _carta_dy = col_w, 0\n    _carta_nc, _carta_dr = 5, 0   # una sola fila\n    carta_raw = data.get(\"carta\", [])\n    _carta_lst = carta_raw if isinstance(carta_raw, list) else []\n    _carta_top = _carta_lst[-1] if _carta_lst else None\n    nodi.append({\n        \"carta\":      _carta_top,\n        \"x\":          _carta_x0,\n        \"y\":          _carta_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _carta_top is None,\n        \"depth\":      len(_carta_lst),\n        \"carte\":      len(_carta_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── basi_su (griglia) ──\n    _basi_su_x0, _basi_su_y0 = margin_x + 2 * col_w, _y_auto\n    _basi_su_w, _basi_su_h = 4 * col_w, CARD_H\n    _basi_su_dx, _basi_su_dy = col_w, 0\n    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila\n    basi_su_raw = data.get(\"basi_su\", [])\n    _basi_su_lst = basi_su_raw if isinstance(basi_su_raw, list) else []\n    for _ci in range(4):\n        _col = _basi_su_lst[_ci] if _ci < len(_basi_su_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _basi_su_x0 + (_ci % _basi_su_nc) * _basi_su_dx,\n            \"y\":          _basi_su_y0 + (_ci // _basi_su_nc) * _basi_su_dr + _ci * _basi_su_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── basi_giu (griglia) ──\n    _basi_giu_x0, _basi_giu_y0 = margin_x + 6 * col_w, _y_auto\n    _basi_giu_w, _basi_giu_h = 4 * col_w, CARD_H\n    _basi_giu_dx, _basi_giu_dy = col_w, 0\n    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila\n    basi_giu_raw = data.get(\"basi_giu\", [])\n    _basi_giu_lst = basi_giu_raw if isinstance(basi_giu_raw, list) else []\n    for _ci in range(4):\n        _col = _basi_giu_lst[_ci] if _ci < len(_basi_giu_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _basi_giu_x0 + (_ci % _basi_giu_nc) * _basi_giu_dx,\n            \"y\":          _basi_giu_y0 + (_ci // _basi_giu_nc) * _basi_giu_dr + _ci * _basi_giu_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── tableau (colonne) ──\n    _tableau_x0 = margin_x + int((26 - BB_X) * _sx)\n    _tableau_y0 = margin_y + int((118 - BB_Y) * _sy)\n    _tableau_w, _tableau_h = int(266 * _sc), int(149 * _sc)\n    _tableau_dx, _tableau_dy = max(_tableau_w // 22, CARD_W + 4), 0\n    _tableau_nc, _tableau_dr = 22, 0   # una sola fila\n    tableau_raw = data.get(\"tableau\", [])\n    _tableau_lst = tableau_raw if isinstance(tableau_raw, list) else []\n    _tableau_cop = data.get(\"tableau_coperte\", [0] * len(_tableau_lst))\n    _tableau_sot = data.get(\"tableau_scoperte_sotto\", [])   # scoperte posate sotto le coperte\n    for _ci in range(22):\n        _col = _tableau_lst[_ci] if _ci < len(_tableau_lst) else []\n        _nc  = _tableau_cop[_ci] if _ci < len(_tableau_cop) else 0\n        _ns  = _tableau_sot[_ci] if _ci < len(_tableau_sot) else 0\n        _x   = _tableau_x0 + (_ci % _tableau_nc) * _tableau_dx\n        if not _col:\n            nodi.append({\"carta\": None, \"x\": _x, \"y\": _tableau_y0 + (_ci // _tableau_nc) * _tableau_dr, \"visibile\": True,\n                         \"cliccabile\": False, \"vuoto\": True, \"depth\": 0})\n        _y = _tableau_y0 + (_ci // _tableau_nc) * _tableau_dr\n        for _k, _carta in enumerate(_col):\n            _coperta = _ns <= _k < _nc\n            nodi.append({\n                \"carta\":      \"##\" if _coperta else _carta,\n                \"x\":          _x,\n                \"y\":          _y,\n                \"visibile\":   True,\n                \"cliccabile\": True,\n                \"vuoto\":      False,\n                \"depth\":      _k,\n                \"carte\":      len(_col) if _k == len(_col) - 1 else 0,\n            })\n            _y += 8 if _coperta else 40   # il valore della carta resta leggibile\n\n    # ── riserva (griglia) ──\n    _riserva_x0 = margin_x + int((100 - BB_X) * _sx)\n    _riserva_y0 = margin_y + int((282 - BB_Y) * _sy)\n    _riserva_w, _riserva_h = int(118 * _sc), int(71 * _sc)\n    _riserva_dx, _riserva_dy = max(_riserva_w // 4, CARD_W + 4), 0\n    _riserva_nc, _riserva_dr = 4, 0   # una sola fila\n    riserva_raw = data.get(\"riserva\", [])\n    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []\n    for _ci in range(4):\n        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx,\n            \"y\":          _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr + _ci * _riserva_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    return nodi", "nome": "build_s_grandmothers_patience_wiz"}, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 192, "y": 280}, {"h": 149, "label": "Tableau", "nome": "tableau", "props": {"n": 11, "tipo_zona": "colonne"}, "tipo": "riga", "w": 266, "x": 26, "y": 118}, {"h": 71, "label": "Carte da parte", "nome": "riserva", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 118, "x": 24, "y": 280}, {"h": 72, "label": "Carta girata", "nome": "carta", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 48, "x": 248, "y": 280}, {"h": 80, "label": "Basi in salita", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 120, "x": 32, "y": 16}, {"h": 80, "label": "Basi in discesa", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 120, "x": 168, "y": 16}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "K:*", "schema": "scelte", "zona": "basi_giu"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tableau"}, {"carte": 81, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 22 pile da una carta (22 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 81 carte coperte.\n- Altre zone: 8 basi, una con un Re; posto per la carta girata e 4 posti di riserva, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila, le carte di riserva e la carta girata.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va su una pila qualsiasi, fino a 2 carte per pila; pile e riserva danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone; in un posto di riserva vuoto va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il valore da cui partono le basi è fisso: Re per quelle in discesa, Asso per quelle in salita.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Grandmothers_Patience_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_basi_su", "op": "", "param": "sale,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_apre_basi_su", "op": "e", "param": "1"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_basi_giu", "op": "", "param": "scende,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_apre_basi_giu", "op": "e", "param": "K"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_basi_su", "op": "", "param": "sale,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_apre_basi_su", "op": "e", "param": "1"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_basi_giu", "op": "", "param": "scende,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_apre_basi_giu", "op": "e", "param": "K"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "carta", "effetto": "nessuno", "nome": "carta_basi_su", "op": "", "param": "sale,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "cima(zona)", "da_zona": "carta", "effetto": "nessuno", "nome": "carta_apre_basi_su", "op": "e", "param": "1"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "carta", "effetto": "nessuno", "nome": "carta_basi_giu", "op": "", "param": "scende,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "base_unica", "condizione2": "valori_elenco", "da": "cima(zona)", "da_zona": "carta", "effetto": "nessuno", "nome": "carta_apre_basi_giu", "op": "e", "param": "K"}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi_tableau", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "carta", "effetto": "nessuno", "nome": "carta_tableau", "op": "", "param": "| max:2"}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "carta", "effetto": "nessuno", "nome": "carta_riserva", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "carta", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta girata", "nome": "carta", "tipo": "pila"}, {"etichetta": "Basi in salita", "n": 4, "nome": "basi_su", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Basi in discesa", "n": 4, "nome": "basi_giu", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Tableau", "n": 22, "nome": "tableau", "tipo": "colonne"}, {"etichetta": "Carte da parte", "n": 4, "nome": "riserva", "tipo": "griglia"}]}
