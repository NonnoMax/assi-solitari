from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Colours_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 6 pile di scarto, vuote.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 52 carte coperte.\n"
        "- Altre zone: posto per la carta girata e 4 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta girata e l'ultima di ogni pila di scarto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 4, che partono da un 2, un 3, un 4 e un 5, in salita per colore fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una pila vuota va la carta girata.\n"
        "- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: le basi del 2 e del 4 sono di un colore, quelle del 3 e del 5 dell'altro: decide la prima che si apre.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: conta solo il colore, quindi il programma usa carte di cuori per il rosso e di picche per il nero.\n"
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
                "nome": "pescata",
                "tipo": "pila",
                "etichetta": "Carta girata"
            },
            {
                "nome": "base2",
                "tipo": "scarti",
                "etichetta": "Base dal 2"
            },
            {
                "nome": "base3",
                "tipo": "scarti",
                "etichetta": "Base dal 3"
            },
            {
                "nome": "base4",
                "tipo": "scarti",
                "etichetta": "Base dal 4"
            },
            {
                "nome": "base5",
                "tipo": "scarti",
                "etichetta": "Base dal 5"
            },
            {
                "nome": "mazzetti",
                "tipo": "colonne",
                "etichetta": "Pile di scarto",
                "n": 6
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Colours_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class ColoursWiz:
    """Logica di una singola partita a S_Colours_wiz."""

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
        self.pescata: list = []  # pila singola
        self.base2: list = []  # pila singola (carte uscite dal gioco)
        self.base3: list = []  # pila singola (carte uscite dal gioco)
        self.base4: list = []  # pila singola (carte uscite dal gioco)
        self.base5: list = []  # pila singola (carte uscite dal gioco)
        self.mazzetti: list = [[] for _ in range(6)]  # 6 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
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
                    "type": "s_colours_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pescata": list(getattr(self, "pescata", [])),
                        "base2": list(getattr(self, "base2", [])),
                        "base3": list(getattr(self, "base3", [])),
                        "base4": list(getattr(self, "base4", [])),
                        "base5": list(getattr(self, "base5", [])),
                        "mazzetti": [list(c) for c in getattr(self, "mazzetti", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA pescata_avvia2       cima(zona)(pescata) -> cima(zona)(base2)  SE apre_a_colori  PAR base2:2,base3:3,base4:4,base5:5  EFF nessuno
    # MOSSA pescata_avvia3       cima(zona)(pescata) -> cima(zona)(base3)  SE apre_a_colori  PAR base2:2,base3:3,base4:4,base5:5  EFF nessuno
    # MOSSA pescata_avvia4       cima(zona)(pescata) -> cima(zona)(base4)  SE apre_a_colori  PAR base2:2,base3:3,base4:4,base5:5  EFF nessuno
    # MOSSA pescata_avvia5       cima(zona)(pescata) -> cima(zona)(base5)  SE apre_a_colori  PAR base2:2,base3:3,base4:4,base5:5  EFF nessuno
    # MOSSA pescata_sale2        cima(zona)(pescata) -> cima(zona)(base2)  SE costruzione  PAR sale,stesso_colore,giro,massimo:13  EFF nessuno
    # MOSSA pescata_sale3        cima(zona)(pescata) -> cima(zona)(base3)  SE costruzione  PAR sale,stesso_colore,giro,massimo:13  EFF nessuno
    # MOSSA pescata_sale4        cima(zona)(pescata) -> cima(zona)(base4)  SE costruzione  PAR sale,stesso_colore,giro,massimo:13  EFF nessuno
    # MOSSA pescata_sale5        cima(zona)(pescata) -> cima(zona)(base5)  SE costruzione  PAR sale,stesso_colore,giro,massimo:13  EFF nessuno
    # MOSSA scarto_avvia2        ogni_pila(zona)(mazzetti) -> cima(zona)(base2)  SE apre_a_colori  PAR base2:2,base3:3,base4:4,base5:5  EFF nessuno
    # MOSSA scarto_avvia3        ogni_pila(zona)(mazzetti) -> cima(zona)(base3)  SE apre_a_colori  PAR base2:2,base3:3,base4:4,base5:5  EFF nessuno
    # MOSSA scarto_avvia4        ogni_pila(zona)(mazzetti) -> cima(zona)(base4)  SE apre_a_colori  PAR base2:2,base3:3,base4:4,base5:5  EFF nessuno
    # MOSSA scarto_avvia5        ogni_pila(zona)(mazzetti) -> cima(zona)(base5)  SE apre_a_colori  PAR base2:2,base3:3,base4:4,base5:5  EFF nessuno
    # MOSSA scarto_sale2         ogni_pila(zona)(mazzetti) -> cima(zona)(base2)  SE costruzione  PAR sale,stesso_colore,giro,massimo:13  EFF nessuno
    # MOSSA scarto_sale3         ogni_pila(zona)(mazzetti) -> cima(zona)(base3)  SE costruzione  PAR sale,stesso_colore,giro,massimo:13  EFF nessuno
    # MOSSA scarto_sale4         ogni_pila(zona)(mazzetti) -> cima(zona)(base4)  SE costruzione  PAR sale,stesso_colore,giro,massimo:13  EFF nessuno
    # MOSSA scarto_sale5         ogni_pila(zona)(mazzetti) -> cima(zona)(base5)  SE costruzione  PAR sale,stesso_colore,giro,massimo:13  EFF nessuno
    # MOSSA metti_da_parte       cima(zona)(pescata) -> ogni_pila(zona)(mazzetti)  SE sempre  EFF nessuno
    # MOSSA gira                 cima(zona)(tallone) -> cima(zona)(pescata)  SE zona_vuota  EFF nessuno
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

    def _mosse_pescata_avvia2(self, stato) -> list:
        """Mosse legali: pescata_avvia2 - cima(zona)(pescata) -> cima(zona)(base2) se apre_a_colori"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base2)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == '2' and all(((_da_carta[1] in ('c', 'q')) == (_p[0][1] in ('c', 'q'))) == _u for _p, _u in ((self.base3, False), (self.base4, True), (self.base5, False),) if _p):
                    mosse.append(('pescata_avvia2', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_avvia2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base2.extend(_carte)
        return stato

    def _mosse_pescata_avvia3(self, stato) -> list:
        """Mosse legali: pescata_avvia3 - cima(zona)(pescata) -> cima(zona)(base3) se apre_a_colori"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base3)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == '3' and all(((_da_carta[1] in ('c', 'q')) == (_p[0][1] in ('c', 'q'))) == _u for _p, _u in ((self.base2, False), (self.base4, False), (self.base5, True),) if _p):
                    mosse.append(('pescata_avvia3', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_avvia3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base3.extend(_carte)
        return stato

    def _mosse_pescata_avvia4(self, stato) -> list:
        """Mosse legali: pescata_avvia4 - cima(zona)(pescata) -> cima(zona)(base4) se apre_a_colori"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base4)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == '4' and all(((_da_carta[1] in ('c', 'q')) == (_p[0][1] in ('c', 'q'))) == _u for _p, _u in ((self.base2, True), (self.base3, False), (self.base5, False),) if _p):
                    mosse.append(('pescata_avvia4', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_avvia4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base4.extend(_carte)
        return stato

    def _mosse_pescata_avvia5(self, stato) -> list:
        """Mosse legali: pescata_avvia5 - cima(zona)(pescata) -> cima(zona)(base5) se apre_a_colori"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base5)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == '5' and all(((_da_carta[1] in ('c', 'q')) == (_p[0][1] in ('c', 'q'))) == _u for _p, _u in ((self.base2, False), (self.base3, True), (self.base4, False),) if _p):
                    mosse.append(('pescata_avvia5', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_avvia5(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base5.extend(_carte)
        return stato

    def _mosse_pescata_sale2(self, stato) -> list:
        """Mosse legali: pescata_sale2 - cima(zona)(pescata) -> cima(zona)(base2) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base2)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('pescata_sale2', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_sale2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base2.extend(_carte)
        return stato

    def _mosse_pescata_sale3(self, stato) -> list:
        """Mosse legali: pescata_sale3 - cima(zona)(pescata) -> cima(zona)(base3) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base3)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('pescata_sale3', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_sale3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base3.extend(_carte)
        return stato

    def _mosse_pescata_sale4(self, stato) -> list:
        """Mosse legali: pescata_sale4 - cima(zona)(pescata) -> cima(zona)(base4) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base4)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('pescata_sale4', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_sale4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base4.extend(_carte)
        return stato

    def _mosse_pescata_sale5(self, stato) -> list:
        """Mosse legali: pescata_sale5 - cima(zona)(pescata) -> cima(zona)(base5) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base5)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('pescata_sale5', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_sale5(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base5.extend(_carte)
        return stato

    def _mosse_scarto_avvia2(self, stato) -> list:
        """Mosse legali: scarto_avvia2 - ogni_pila(zona)(mazzetti) -> cima(zona)(base2) se apre_a_colori"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base2)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == '2' and all(((_da_carta[1] in ('c', 'q')) == (_p[0][1] in ('c', 'q'))) == _u for _p, _u in ((self.base3, False), (self.base4, True), (self.base5, False),) if _p):
                    mosse.append(('scarto_avvia2', _i_da, _k, _i_a))
        return mosse

    def _applica_scarto_avvia2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base2.extend(_carte)
        return stato

    def _mosse_scarto_avvia3(self, stato) -> list:
        """Mosse legali: scarto_avvia3 - ogni_pila(zona)(mazzetti) -> cima(zona)(base3) se apre_a_colori"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base3)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == '3' and all(((_da_carta[1] in ('c', 'q')) == (_p[0][1] in ('c', 'q'))) == _u for _p, _u in ((self.base2, False), (self.base4, False), (self.base5, True),) if _p):
                    mosse.append(('scarto_avvia3', _i_da, _k, _i_a))
        return mosse

    def _applica_scarto_avvia3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base3.extend(_carte)
        return stato

    def _mosse_scarto_avvia4(self, stato) -> list:
        """Mosse legali: scarto_avvia4 - ogni_pila(zona)(mazzetti) -> cima(zona)(base4) se apre_a_colori"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base4)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == '4' and all(((_da_carta[1] in ('c', 'q')) == (_p[0][1] in ('c', 'q'))) == _u for _p, _u in ((self.base2, True), (self.base3, False), (self.base5, False),) if _p):
                    mosse.append(('scarto_avvia4', _i_da, _k, _i_a))
        return mosse

    def _applica_scarto_avvia4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base4.extend(_carte)
        return stato

    def _mosse_scarto_avvia5(self, stato) -> list:
        """Mosse legali: scarto_avvia5 - ogni_pila(zona)(mazzetti) -> cima(zona)(base5) se apre_a_colori"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base5)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == '5' and all(((_da_carta[1] in ('c', 'q')) == (_p[0][1] in ('c', 'q'))) == _u for _p, _u in ((self.base2, False), (self.base3, True), (self.base4, False),) if _p):
                    mosse.append(('scarto_avvia5', _i_da, _k, _i_a))
        return mosse

    def _applica_scarto_avvia5(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base5.extend(_carte)
        return stato

    def _mosse_scarto_sale2(self, stato) -> list:
        """Mosse legali: scarto_sale2 - ogni_pila(zona)(mazzetti) -> cima(zona)(base2) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base2)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('scarto_sale2', _i_da, _k, _i_a))
        return mosse

    def _applica_scarto_sale2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base2.extend(_carte)
        return stato

    def _mosse_scarto_sale3(self, stato) -> list:
        """Mosse legali: scarto_sale3 - ogni_pila(zona)(mazzetti) -> cima(zona)(base3) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base3)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('scarto_sale3', _i_da, _k, _i_a))
        return mosse

    def _applica_scarto_sale3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base3.extend(_carte)
        return stato

    def _mosse_scarto_sale4(self, stato) -> list:
        """Mosse legali: scarto_sale4 - ogni_pila(zona)(mazzetti) -> cima(zona)(base4) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base4)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('scarto_sale4', _i_da, _k, _i_a))
        return mosse

    def _applica_scarto_sale4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base4.extend(_carte)
        return stato

    def _mosse_scarto_sale5(self, stato) -> list:
        """Mosse legali: scarto_sale5 - ogni_pila(zona)(mazzetti) -> cima(zona)(base5) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base5)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) == (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('scarto_sale5', _i_da, _k, _i_a))
        return mosse

    def _applica_scarto_sale5(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base5.extend(_carte)
        return stato

    def _mosse_metti_da_parte(self, stato) -> list:
        """Mosse legali: metti_da_parte - cima(zona)(pescata) -> ogni_pila(zona)(mazzetti) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.mazzetti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('metti_da_parte', _i_da, _k, _i_a))
        return mosse

    def _applica_metti_da_parte(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mazzetti[_i_a].extend(_carte)
        return stato

    def _mosse_gira(self, stato) -> list:
        """Mosse legali: gira - cima(zona)(tallone) -> cima(zona)(pescata) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pescata)]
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
        self.pescata.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_pescata_avvia2(stato)
        mosse += self._mosse_pescata_avvia3(stato)
        mosse += self._mosse_pescata_avvia4(stato)
        mosse += self._mosse_pescata_avvia5(stato)
        mosse += self._mosse_pescata_sale2(stato)
        mosse += self._mosse_pescata_sale3(stato)
        mosse += self._mosse_pescata_sale4(stato)
        mosse += self._mosse_pescata_sale5(stato)
        mosse += self._mosse_scarto_avvia2(stato)
        mosse += self._mosse_scarto_avvia3(stato)
        mosse += self._mosse_scarto_avvia4(stato)
        mosse += self._mosse_scarto_avvia5(stato)
        mosse += self._mosse_scarto_sale2(stato)
        mosse += self._mosse_scarto_sale3(stato)
        mosse += self._mosse_scarto_sale4(stato)
        mosse += self._mosse_scarto_sale5(stato)
        mosse += self._mosse_metti_da_parte(stato)
        mosse += self._mosse_gira(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'pescata_avvia2':
            stato = self._applica_pescata_avvia2(stato, mossa)
        elif tipo == 'pescata_avvia3':
            stato = self._applica_pescata_avvia3(stato, mossa)
        elif tipo == 'pescata_avvia4':
            stato = self._applica_pescata_avvia4(stato, mossa)
        elif tipo == 'pescata_avvia5':
            stato = self._applica_pescata_avvia5(stato, mossa)
        elif tipo == 'pescata_sale2':
            stato = self._applica_pescata_sale2(stato, mossa)
        elif tipo == 'pescata_sale3':
            stato = self._applica_pescata_sale3(stato, mossa)
        elif tipo == 'pescata_sale4':
            stato = self._applica_pescata_sale4(stato, mossa)
        elif tipo == 'pescata_sale5':
            stato = self._applica_pescata_sale5(stato, mossa)
        elif tipo == 'scarto_avvia2':
            stato = self._applica_scarto_avvia2(stato, mossa)
        elif tipo == 'scarto_avvia3':
            stato = self._applica_scarto_avvia3(stato, mossa)
        elif tipo == 'scarto_avvia4':
            stato = self._applica_scarto_avvia4(stato, mossa)
        elif tipo == 'scarto_avvia5':
            stato = self._applica_scarto_avvia5(stato, mossa)
        elif tipo == 'scarto_sale2':
            stato = self._applica_scarto_sale2(stato, mossa)
        elif tipo == 'scarto_sale3':
            stato = self._applica_scarto_sale3(stato, mossa)
        elif tipo == 'scarto_sale4':
            stato = self._applica_scarto_sale4(stato, mossa)
        elif tipo == 'scarto_sale5':
            stato = self._applica_scarto_sale5(stato, mossa)
        elif tipo == 'metti_da_parte':
            stato = self._applica_metti_da_parte(stato, mossa)
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pescata': list(self.pescata),
            'base2': list(self.base2),
            'base3': list(self.base3),
            'base4': list(self.base4),
            'base5': list(self.base5),
            'mazzetti': [list(_p) for _p in self.mazzetti],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pescata = list(salvato['pescata'])
        self.base2 = list(salvato['base2'])
        self.base3 = list(salvato['base3'])
        self.base4 = list(salvato['base4'])
        self.base5 = list(salvato['base5'])
        self.mazzetti = [list(_p) for _p in salvato['mazzetti']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pescata), tuple(self.base2), tuple(self.base3), tuple(self.base4), tuple(self.base5), tuple(map(tuple, self.mazzetti)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.base2) + len(self.base3) + len(self.base4) + len(self.base5))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pescata,mazzetti)."""
        return len(self.tallone) + len(self.pescata) + sum(len(_p) for _p in self.mazzetti)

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

    engine = GameEngine(game_class=ColoursWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Colours_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 291, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.64), max(_sc, 0.69)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)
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

    # ── pescata (pila) ──
    _pescata_x0 = margin_x + int((65 - BB_X) * _sx)
    _pescata_y0 = margin_y + int((13 - BB_Y) * _sy)
    _pescata_w, _pescata_h = int(40 * _sc), int(80 * _sc)
    _pescata_dx, _pescata_dy = max(_pescata_w // 5, CARD_W + 4), 0
    _pescata_nc, _pescata_dr = 5, 0   # una sola fila
    pescata_raw = data.get("pescata", [])
    _pescata_lst = pescata_raw if isinstance(pescata_raw, list) else []
    _pescata_top = _pescata_lst[-1] if _pescata_lst else None
    nodi.append({
        "carta":      _pescata_top,
        "x":          _pescata_x0,
        "y":          _pescata_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pescata_top is None,
        "depth":      len(_pescata_lst),
        "carte":      len(_pescata_lst),   # numero di carte (opzione del tavolo)
    })

    # ── base2 (scarti) ──
    _base2_x0 = margin_x + int((130 - BB_X) * _sx)
    _base2_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base2_w, _base2_h = int(40 * _sc), int(78 * _sc)
    _base2_dx, _base2_dy = max(_base2_w // 5, CARD_W + 4), 0
    _base2_nc, _base2_dr = 5, 0   # una sola fila
    base2_raw = data.get("base2", [])
    _base2_lst = base2_raw if isinstance(base2_raw, list) else []
    _base2_top = _base2_lst[-1] if _base2_lst else None
    nodi.append({
        "carta":      _base2_top,
        "x":          _base2_x0,
        "y":          _base2_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _base2_top is None,
        "depth":      len(_base2_lst),
        "carte":      len(_base2_lst),   # numero di carte (opzione del tavolo)
    })

    # ── base3 (scarti) ──
    _base3_x0 = margin_x + int((174 - BB_X) * _sx)
    _base3_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base3_w, _base3_h = int(40 * _sc), int(78 * _sc)
    _base3_dx, _base3_dy = max(_base3_w // 5, CARD_W + 4), 0
    _base3_nc, _base3_dr = 5, 0   # una sola fila
    base3_raw = data.get("base3", [])
    _base3_lst = base3_raw if isinstance(base3_raw, list) else []
    _base3_top = _base3_lst[-1] if _base3_lst else None
    nodi.append({
        "carta":      _base3_top,
        "x":          _base3_x0,
        "y":          _base3_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _base3_top is None,
        "depth":      len(_base3_lst),
        "carte":      len(_base3_lst),   # numero di carte (opzione del tavolo)
    })

    # ── base4 (scarti) ──
    _base4_x0 = margin_x + int((219 - BB_X) * _sx)
    _base4_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base4_w, _base4_h = int(40 * _sc), int(78 * _sc)
    _base4_dx, _base4_dy = max(_base4_w // 5, CARD_W + 4), 0
    _base4_nc, _base4_dr = 5, 0   # una sola fila
    base4_raw = data.get("base4", [])
    _base4_lst = base4_raw if isinstance(base4_raw, list) else []
    _base4_top = _base4_lst[-1] if _base4_lst else None
    nodi.append({
        "carta":      _base4_top,
        "x":          _base4_x0,
        "y":          _base4_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _base4_top is None,
        "depth":      len(_base4_lst),
        "carte":      len(_base4_lst),   # numero di carte (opzione del tavolo)
    })

    # ── base5 (scarti) ──
    _base5_x0 = margin_x + int((263 - BB_X) * _sx)
    _base5_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base5_w, _base5_h = int(40 * _sc), int(78 * _sc)
    _base5_dx, _base5_dy = max(_base5_w // 5, CARD_W + 4), 0
    _base5_nc, _base5_dr = 5, 0   # una sola fila
    base5_raw = data.get("base5", [])
    _base5_lst = base5_raw if isinstance(base5_raw, list) else []
    _base5_top = _base5_lst[-1] if _base5_lst else None
    nodi.append({
        "carta":      _base5_top,
        "x":          _base5_x0,
        "y":          _base5_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _base5_top is None,
        "depth":      len(_base5_lst),
        "carte":      len(_base5_lst),   # numero di carte (opzione del tavolo)
    })

    # ── mazzetti (colonne) ──
    _mazzetti_x0 = margin_x + int((26 - BB_X) * _sx)
    _mazzetti_y0 = margin_y + int((118 - BB_Y) * _sy)
    _mazzetti_w, _mazzetti_h = int(266 * _sc), int(249 * _sc)
    _mazzetti_dx, _mazzetti_dy = max(_mazzetti_w // 6, CARD_W + 4), 0
    _mazzetti_nc, _mazzetti_dr = 6, 0   # una sola fila
    mazzetti_raw = data.get("mazzetti", [])
    _mazzetti_lst = mazzetti_raw if isinstance(mazzetti_raw, list) else []
    _mazzetti_cop = data.get("mazzetti_coperte", [0] * len(_mazzetti_lst))
    _mazzetti_sot = data.get("mazzetti_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(6):
        _col = _mazzetti_lst[_ci] if _ci < len(_mazzetti_lst) else []
        _nc  = _mazzetti_cop[_ci] if _ci < len(_mazzetti_cop) else 0
        _ns  = _mazzetti_sot[_ci] if _ci < len(_mazzetti_sot) else 0
        _x   = _mazzetti_x0 + (_ci % _mazzetti_nc) * _mazzetti_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _mazzetti_y0 + (_ci // _mazzetti_nc) * _mazzetti_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _mazzetti_y0 + (_ci // _mazzetti_nc) * _mazzetti_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice che le basi si costruiscono per colore salendo: si intende di un valore alla volta, con l'Asso dopo il Re, come richiedono le carte finali indicate (Asso, 2, 3, 4).", "Poiché conta solo il colore, il mazzo è simulato con due serie di cuori (rosse) e due di picche (nere).", "Il tallone si percorre una volta sola (la pagina dice di distribuire finché il tallone finisce, senza ridistribuzioni).", "Le carte si spostano solo dalla carta girata e dalle cime delle pile di scarto verso le basi, mai tra pile di scarto né dalle basi.", "La carta girata va sistemata prima di girare la successiva.", "La carta di base si può mettere sulla sua base in qualsiasi momento, anche prendendola da una pila di scarto."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 6 pile di scarto, vuote.\n- Carte coperte: nessuna.\n- Tallone: 52 carte coperte.\n- Altre zone: posto per la carta girata e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e l'ultima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 4, che partono da un 2, un 3, un 4 e un 5, in salita per colore fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: le basi del 2 e del 4 sono di un colore, quelle del 3 e del 5 dell'altro: decide la prima che si apre.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: conta solo il colore, quindi il programma usa carte di cuori per il rosso e di picche per il nero.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 6 pile di scarto, vuote.\n- Carte coperte: nessuna.\n- Tallone: 52 carte coperte.\n- Altre zone: posto per la carta girata e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e l'ultima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 4, che partono da un 2, un 3, un 4 e un 5, in salita per colore fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: le basi del 2 e del 4 sono di un colore, quelle del 3 e del 5 dell'altro: decide la prima che si apre.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: conta solo il colore, quindi il programma usa carte di cuori per il rosso e di picche per il nero.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Colours_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Colours", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La carta girata va sistemata prima di girare la successiva.", "modifiche": [["m", "gira", {"condizione": "sempre"}]], "frasi": [["La carta girata va sistemata prima di girare la successiva.", "Risposta «No»: si può girare la carta successiva senza aver sistemato la precedente."]]}], "note": ["La pagina dice che le basi si costruiscono per colore salendo: si intende di un valore alla volta, con l'Asso dopo il Re, come richiedono le carte finali indicate (Asso, 2, 3, 4).", "Poiché conta solo il colore, il mazzo è simulato con due serie di cuori (rosse) e due di picche (nere)."]}, "builder_originale": {"codice": "def build_s_colours_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Colours_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 291, 355\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.76), max(_sc, 0.68)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pescata (pila) ──\n    _pescata_x0 = margin_x + int((53 - BB_X) * _sx)\n    _pescata_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _pescata_w, _pescata_h = int(40 * _sc), int(78 * _sc)\n    _pescata_dx, _pescata_dy = max(_pescata_w // 5, CARD_W + 4), 0\n    _pescata_nc, _pescata_dr = 5, 0   # una sola fila\n    pescata_raw = data.get(\"pescata\", [])\n    _pescata_lst = pescata_raw if isinstance(pescata_raw, list) else []\n    _pescata_top = _pescata_lst[-1] if _pescata_lst else None\n    nodi.append({\n        \"carta\":      _pescata_top,\n        \"x\":          _pescata_x0,\n        \"y\":          _pescata_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pescata_top is None,\n        \"depth\":      len(_pescata_lst),\n        \"carte\":      len(_pescata_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── base2 (scarti) ──\n    _base2_x0 = margin_x + int((130 - BB_X) * _sx)\n    _base2_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _base2_w, _base2_h = int(40 * _sc), int(78 * _sc)\n    _base2_dx, _base2_dy = max(_base2_w // 5, CARD_W + 4), 0\n    _base2_nc, _base2_dr = 5, 0   # una sola fila\n    base2_raw = data.get(\"base2\", [])\n    _base2_lst = base2_raw if isinstance(base2_raw, list) else []\n    _base2_top = _base2_lst[-1] if _base2_lst else None\n    nodi.append({\n        \"carta\":      _base2_top,\n        \"x\":          _base2_x0,\n        \"y\":          _base2_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _base2_top is None,\n        \"depth\":      len(_base2_lst),\n        \"carte\":      len(_base2_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── base3 (scarti) ──\n    _base3_x0 = margin_x + int((174 - BB_X) * _sx)\n    _base3_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _base3_w, _base3_h = int(40 * _sc), int(78 * _sc)\n    _base3_dx, _base3_dy = max(_base3_w // 5, CARD_W + 4), 0\n    _base3_nc, _base3_dr = 5, 0   # una sola fila\n    base3_raw = data.get(\"base3\", [])\n    _base3_lst = base3_raw if isinstance(base3_raw, list) else []\n    _base3_top = _base3_lst[-1] if _base3_lst else None\n    nodi.append({\n        \"carta\":      _base3_top,\n        \"x\":          _base3_x0,\n        \"y\":          _base3_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _base3_top is None,\n        \"depth\":      len(_base3_lst),\n        \"carte\":      len(_base3_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── base4 (scarti) ──\n    _base4_x0 = margin_x + int((219 - BB_X) * _sx)\n    _base4_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _base4_w, _base4_h = int(40 * _sc), int(78 * _sc)\n    _base4_dx, _base4_dy = max(_base4_w // 5, CARD_W + 4), 0\n    _base4_nc, _base4_dr = 5, 0   # una sola fila\n    base4_raw = data.get(\"base4\", [])\n    _base4_lst = base4_raw if isinstance(base4_raw, list) else []\n    _base4_top = _base4_lst[-1] if _base4_lst else None\n    nodi.append({\n        \"carta\":      _base4_top,\n        \"x\":          _base4_x0,\n        \"y\":          _base4_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _base4_top is None,\n        \"depth\":      len(_base4_lst),\n        \"carte\":      len(_base4_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── base5 (scarti) ──\n    _base5_x0 = margin_x + int((263 - BB_X) * _sx)\n    _base5_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _base5_w, _base5_h = int(40 * _sc), int(78 * _sc)\n    _base5_dx, _base5_dy = max(_base5_w // 5, CARD_W + 4), 0\n    _base5_nc, _base5_dr = 5, 0   # una sola fila\n    base5_raw = data.get(\"base5\", [])\n    _base5_lst = base5_raw if isinstance(base5_raw, list) else []\n    _base5_top = _base5_lst[-1] if _base5_lst else None\n    nodi.append({\n        \"carta\":      _base5_top,\n        \"x\":          _base5_x0,\n        \"y\":          _base5_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _base5_top is None,\n        \"depth\":      len(_base5_lst),\n        \"carte\":      len(_base5_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── mazzetti (colonne) ──\n    _mazzetti_x0 = margin_x + int((26 - BB_X) * _sx)\n    _mazzetti_y0 = margin_y + int((118 - BB_Y) * _sy)\n    _mazzetti_w, _mazzetti_h = int(266 * _sc), int(249 * _sc)\n    _mazzetti_dx, _mazzetti_dy = max(_mazzetti_w // 6, CARD_W + 4), 0\n    _mazzetti_nc, _mazzetti_dr = 6, 0   # una sola fila\n    mazzetti_raw = data.get(\"mazzetti\", [])\n    _mazzetti_lst = mazzetti_raw if isinstance(mazzetti_raw, list) else []\n    _mazzetti_cop = data.get(\"mazzetti_coperte\", [0] * len(_mazzetti_lst))\n    _mazzetti_sot = data.get(\"mazzetti_scoperte_sotto\", [])   # scoperte posate sotto le coperte\n    for _ci in range(6):\n        _col = _mazzetti_lst[_ci] if _ci < len(_mazzetti_lst) else []\n        _nc  = _mazzetti_cop[_ci] if _ci < len(_mazzetti_cop) else 0\n        _ns  = _mazzetti_sot[_ci] if _ci < len(_mazzetti_sot) else 0\n        _x   = _mazzetti_x0 + (_ci % _mazzetti_nc) * _mazzetti_dx\n        if not _col:\n            nodi.append({\"carta\": None, \"x\": _x, \"y\": _mazzetti_y0 + (_ci // _mazzetti_nc) * _mazzetti_dr, \"visibile\": True,\n                         \"cliccabile\": False, \"vuoto\": True, \"depth\": 0})\n        _y = _mazzetti_y0 + (_ci // _mazzetti_nc) * _mazzetti_dr\n        for _k, _carta in enumerate(_col):\n            _coperta = _ns <= _k < _nc\n            nodi.append({\n                \"carta\":      \"##\" if _coperta else _carta,\n                \"x\":          _x,\n                \"y\":          _y,\n                \"visibile\":   True,\n                \"cliccabile\": True,\n                \"vuoto\":      False,\n                \"depth\":      _k,\n                \"carte\":      len(_col) if _k == len(_col) - 1 else 0,\n            })\n            _y += 8 if _coperta else 40   # il valore della carta resta leggibile\n\n    return nodi", "nome": "build_s_colours_wiz"}, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 80, "label": "Carta girata", "nome": "pescata", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 65, "y": 13}, {"h": 78, "label": "Base dal 2", "nome": "base2", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 130, "y": 12}, {"h": 78, "label": "Base dal 3", "nome": "base3", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 174, "y": 12}, {"h": 78, "label": "Base dal 4", "nome": "base4", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 219, "y": 12}, {"h": 78, "label": "Base dal 5", "nome": "base5", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 263, "y": 12}, {"h": 249, "label": "Pile di scarto", "nome": "mazzetti", "props": {"n": 6, "tipo_zona": "colonne"}, "tipo": "riga", "w": 266, "x": 26, "y": 118}], "distrib": [{"carte": 52, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 6 pile di scarto, vuote.\n- Carte coperte: nessuna.\n- Tallone: 52 carte coperte.\n- Altre zone: posto per la carta girata e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e l'ultima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 4, che partono da un 2, un 3, un 4 e un 5, in salita per colore fino a 13 carte; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: le basi del 2 e del 4 sono di un colore, quelle del 3 e del 5 dell'altro: decide la prima che si apre.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: conta solo il colore, quindi il programma usa carte di cuori per il rosso e di picche per il nero.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Colours_wiz", "risultato": "carte_in(tallone,pescata,mazzetti)", "semi": "cp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "base2", "condizione": "apre_a_colori", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_avvia2", "op": "", "param": "base2:2,base3:3,base4:4,base5:5"}, {"a": "cima(zona)", "a_zona": "base3", "condizione": "apre_a_colori", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_avvia3", "op": "", "param": "base2:2,base3:3,base4:4,base5:5"}, {"a": "cima(zona)", "a_zona": "base4", "condizione": "apre_a_colori", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_avvia4", "op": "", "param": "base2:2,base3:3,base4:4,base5:5"}, {"a": "cima(zona)", "a_zona": "base5", "condizione": "apre_a_colori", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_avvia5", "op": "", "param": "base2:2,base3:3,base4:4,base5:5"}, {"a": "cima(zona)", "a_zona": "base2", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_sale2", "op": "", "param": "sale,stesso_colore,giro,massimo:13"}, {"a": "cima(zona)", "a_zona": "base3", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_sale3", "op": "", "param": "sale,stesso_colore,giro,massimo:13"}, {"a": "cima(zona)", "a_zona": "base4", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_sale4", "op": "", "param": "sale,stesso_colore,giro,massimo:13"}, {"a": "cima(zona)", "a_zona": "base5", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_sale5", "op": "", "param": "sale,stesso_colore,giro,massimo:13"}, {"a": "cima(zona)", "a_zona": "base2", "condizione": "apre_a_colori", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "scarto_avvia2", "op": "", "param": "base2:2,base3:3,base4:4,base5:5"}, {"a": "cima(zona)", "a_zona": "base3", "condizione": "apre_a_colori", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "scarto_avvia3", "op": "", "param": "base2:2,base3:3,base4:4,base5:5"}, {"a": "cima(zona)", "a_zona": "base4", "condizione": "apre_a_colori", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "scarto_avvia4", "op": "", "param": "base2:2,base3:3,base4:4,base5:5"}, {"a": "cima(zona)", "a_zona": "base5", "condizione": "apre_a_colori", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "scarto_avvia5", "op": "", "param": "base2:2,base3:3,base4:4,base5:5"}, {"a": "cima(zona)", "a_zona": "base2", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "scarto_sale2", "op": "", "param": "sale,stesso_colore,giro,massimo:13"}, {"a": "cima(zona)", "a_zona": "base3", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "scarto_sale3", "op": "", "param": "sale,stesso_colore,giro,massimo:13"}, {"a": "cima(zona)", "a_zona": "base4", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "scarto_sale4", "op": "", "param": "sale,stesso_colore,giro,massimo:13"}, {"a": "cima(zona)", "a_zona": "base5", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "scarto_sale5", "op": "", "param": "sale,stesso_colore,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "mazzetti", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "metti_da_parte", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "pescata", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta girata", "nome": "pescata", "tipo": "pila"}, {"etichetta": "Base dal 2", "nome": "base2", "tipo": "scarti"}, {"etichetta": "Base dal 3", "nome": "base3", "tipo": "scarti"}, {"etichetta": "Base dal 4", "nome": "base4", "tipo": "scarti"}, {"etichetta": "Base dal 5", "nome": "base5", "tipo": "scarti"}, {"etichetta": "Pile di scarto", "n": 6, "nome": "mazzetti", "tipo": "colonne"}]}
