from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Famiglia_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al 10, di 2 in 2 sulle basi; Fanti, Donne e Re non si usano.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 3 caselle operative, vuote.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 44 carte coperte.\n"
        "- Altre zone: 8 basi, con i 9 e i 10; 12 caselle per le figure e pozzo, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni casella operativa, la cima del pozzo e la carta girata.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, in discesa di 2 in 2: 9, 7, 5, 3, Asso e 10, 8, 6, 4, 2; le carte non tornano indietro.\n"
        "- Spostamenti: sulle caselle operative in salita per seme; Fanti, Donne e Re vanno nelle loro caselle appena compaiono.\n"
        "- Gruppi di carte: solo la sequenza intera, da una casella operativa all'altra.\n"
        "- Posti vuoti: in una casella operativa vuota va qualsiasi carta, dal pozzo o dal tallone.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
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
                "tipo": "griglia",
                "etichetta": "Basi (9 e 10)",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "centro",
                "tipo": "griglia",
                "etichetta": "Figure (J, Q, K)",
                "n": 12,
                "sistemate": True
            },
            {
                "nome": "celle",
                "tipo": "colonne",
                "etichetta": "Carte operative",
                "n": 3
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Famiglia_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class FamigliaWiz:
    """Logica di una singola partita a S_Famiglia_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        self.centro: list = [[] for _ in range(12)]  # 12 pile
        self.celle: list = [[] for _ in range(3)]  # 3 pile
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi: scelte (8)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('9', '', True), ('10', '', True)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi[_i % len(self.basi)].append(_c)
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
                    "type": "s_famiglia_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "centro": [list(c) for c in getattr(self, "centro", [])],
                        "celle": [list(c) for c in getattr(self, "celle", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA figure_celle         ogni_pila(zona)(celle) -> ogni_pila(zona)(centro)  SE valori_elenco e zona_vuota  PAR J,Q,K  EFF nessuno
    # MOSSA figure_pozzo         pozzo(pozzo) -> ogni_pila(zona)(centro)  SE valori_elenco e zona_vuota  PAR J,Q,K  EFF nessuno
    # MOSSA figure_tallone       cima(zona)(tallone) -> ogni_pila(zona)(centro)  SE valori_elenco e zona_vuota  PAR J,Q,K  EFF nessuno
    # MOSSA cella_su_base        ogni_pila(zona)(celle) -> ogni_pila(zona)(basi)  SE costruzione e sempre  PAR scende,stesso_seme,passo:2  EFF nessuno
    # MOSSA pozzo_su_base        pozzo(pozzo) -> ogni_pila(zona)(basi)  SE costruzione e sempre  PAR scende,stesso_seme,passo:2  EFF nessuno
    # MOSSA tallone_su_base      cima(zona)(tallone) -> ogni_pila(zona)(basi)  SE costruzione e sempre  PAR scende,stesso_seme,passo:2  EFF nessuno
    # MOSSA sequenza_tra_celle   sequenza(zona)(celle) -> ogni_pila(zona)(celle)  SE costruzione e sempre  PAR sale,stesso_seme  EFF nessuno
    # MOSSA pozzo_su_cella       pozzo(pozzo) -> ogni_pila(zona)(celle)  SE costruzione o zona_vuota  PAR sale,stesso_seme  EFF nessuno
    # MOSSA tallone_su_cella     cima(zona)(tallone) -> ogni_pila(zona)(celle)  SE costruzione o zona_vuota  PAR sale,stesso_seme  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre e sempre  PAR 1  EFF ricicla_tallone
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

    def _mosse_figure_celle(self, stato) -> list:
        """Mosse legali: figure_celle - ogni_pila(zona)(celle) -> ogni_pila(zona)(centro) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.centro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('J', 'Q', 'K')) and (_a_carta is None):
                    mosse.append(('figure_celle', _i_da, _k, _i_a))
        return mosse

    def _applica_figure_celle(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.centro[_i_a].extend(_carte)
        return stato

    def _mosse_figure_pozzo(self, stato) -> list:
        """Mosse legali: figure_pozzo - pozzo(pozzo) -> ogni_pila(zona)(centro) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.centro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('J', 'Q', 'K')) and (_a_carta is None):
                    mosse.append(('figure_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_figure_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.centro[_i_a].extend(_carte)
        return stato

    def _mosse_figure_tallone(self, stato) -> list:
        """Mosse legali: figure_tallone - cima(zona)(tallone) -> ogni_pila(zona)(centro) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.centro))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('J', 'Q', 'K')) and (_a_carta is None):
                    mosse.append(('figure_tallone', _i_da, _k, _i_a))
        return mosse

    def _applica_figure_tallone(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.centro[_i_a].extend(_carte)
        return stato

    def _mosse_cella_su_base(self, stato) -> list:
        """Mosse legali: cella_su_base - ogni_pila(zona)(celle) -> ogni_pila(zona)(basi) se costruzione e sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 2) and (True):
                    mosse.append(('cella_su_base', _i_da, _k, _i_a))
        return mosse

    def _applica_cella_su_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su_base(self, stato) -> list:
        """Mosse legali: pozzo_su_base - pozzo(pozzo) -> ogni_pila(zona)(basi) se costruzione e sempre"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 2) and (True):
                    mosse.append(('pozzo_su_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_su_base(self, stato) -> list:
        """Mosse legali: tallone_su_base - cima(zona)(tallone) -> ogni_pila(zona)(basi) se costruzione e sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 2) and (True):
                    mosse.append(('tallone_su_base', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_su_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _ordinata_sequenza_tra_celle(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j + 1]) - self._rango(_s[_j]) == 1) for _j in range(len(_s) - 1))

    def _mosse_sequenza_tra_celle(self, stato) -> list:
        """Mosse legali: sequenza_tra_celle - sequenza(zona)(celle) -> ogni_pila(zona)(celle) se costruzione e sempre"""
        mosse = []
        # Strategia: si sposta la sequenza ordinata più lunga in fondo a ogni pila
        # (così si scopre una carta o si svuota la pila). Per provare anche le
        # sequenze più corte: for _j in range(0, len(_p)) if self._ordinata_sequenza_tra_celle(_p[_j:])
        _sorgenti = []
        for _i, _p in enumerate(self.celle):
            _j = next((_j for _j in range(0, len(_p))
                       if self._ordinata_sequenza_tra_celle(_p[_j:])), None)
            if _j is not None:
                _sorgenti.append((_i, _p, len(_p) - _j))
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.celle))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1) and (True):
                    mosse.append(('sequenza_tra_celle', _i_da, _k, _i_a))
        return mosse

    def _applica_sequenza_tra_celle(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.celle[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su_cella(self, stato) -> list:
        """Mosse legali: pozzo_su_cella - pozzo(pozzo) -> ogni_pila(zona)(celle) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.celle))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1) or (_a_carta is None):
                    mosse.append(('pozzo_su_cella', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su_cella(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.celle[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_su_cella(self, stato) -> list:
        """Mosse legali: tallone_su_cella - cima(zona)(tallone) -> ogni_pila(zona)(celle) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.celle))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1) or (_a_carta is None):
                    mosse.append(('tallone_su_cella', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_su_cella(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.celle[_i_a].extend(_carte)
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
        mosse += self._mosse_figure_celle(stato)
        mosse += self._mosse_figure_pozzo(stato)
        mosse += self._mosse_figure_tallone(stato)
        mosse += self._mosse_cella_su_base(stato)
        mosse += self._mosse_pozzo_su_base(stato)
        mosse += self._mosse_tallone_su_base(stato)
        mosse += self._mosse_sequenza_tra_celle(stato)
        mosse += self._mosse_pozzo_su_cella(stato)
        mosse += self._mosse_tallone_su_cella(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'figure_celle':
            stato = self._applica_figure_celle(stato, mossa)
        elif tipo == 'figure_pozzo':
            stato = self._applica_figure_pozzo(stato, mossa)
        elif tipo == 'figure_tallone':
            stato = self._applica_figure_tallone(stato, mossa)
        elif tipo == 'cella_su_base':
            stato = self._applica_cella_su_base(stato, mossa)
        elif tipo == 'pozzo_su_base':
            stato = self._applica_pozzo_su_base(stato, mossa)
        elif tipo == 'tallone_su_base':
            stato = self._applica_tallone_su_base(stato, mossa)
        elif tipo == 'sequenza_tra_celle':
            stato = self._applica_sequenza_tra_celle(stato, mossa)
        elif tipo == 'pozzo_su_cella':
            stato = self._applica_pozzo_su_cella(stato, mossa)
        elif tipo == 'tallone_su_cella':
            stato = self._applica_tallone_su_cella(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi': [list(_p) for _p in self.basi],
            'centro': [list(_p) for _p in self.centro],
            'celle': [list(_p) for _p in self.celle],
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi = [list(_p) for _p in salvato['basi']]
        self.centro = [list(_p) for _p in salvato['centro']]
        self.celle = [list(_p) for _p in salvato['celle']]
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.basi)), tuple(map(tuple, self.centro)), tuple(map(tuple, self.celle)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi) + sum(len(p) for p in self.centro))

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
        for p, c in ((p, 0) for p in self.celle):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) - self._rango(_sotto) == 1:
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
    engine = GameEngine(game_class=FamigliaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Famiglia_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.41), max(_sc, 0.95)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((272 - BB_X) * _sx)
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
    _pozzo_x0 = margin_x + int((272 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((88 - BB_Y) * _sy)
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

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(74 * _sc), int(302 * _sc)
    _basi_nc = 2   # pile per riga
    _basi_dx, _basi_dy = max(_basi_w // _basi_nc, CARD_W + 4), 0
    _basi_dr = max(_basi_h // 4, CARD_H + 4)   # passo tra le righe
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    for _ci in range(8):
        _col = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_x0 + (_ci % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_ci // _basi_nc) * _basi_dr + _ci * _basi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── centro (griglia) ──
    _centro_x0 = margin_x + int((100 - BB_X) * _sx)
    _centro_y0 = margin_y + int((12 - BB_Y) * _sy)
    _centro_w, _centro_h = int(148 * _sc), int(213 * _sc)
    _centro_nc = 4   # pile per riga
    _centro_dx, _centro_dy = max(_centro_w // _centro_nc, CARD_W + 4), 0
    _centro_dr = max(_centro_h // 3, CARD_H + 4)   # passo tra le righe
    centro_raw = data.get("centro", [])
    _centro_lst = centro_raw if isinstance(centro_raw, list) else []
    for _ci in range(12):
        _col = _centro_lst[_ci] if _ci < len(_centro_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _centro_x0 + (_ci % _centro_nc) * _centro_dx,
            "y":          _centro_y0 + (_ci // _centro_nc) * _centro_dr + _ci * _centro_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── celle (colonne) ──
    _celle_x0 = margin_x + int((100 - BB_X) * _sx)
    _celle_y0 = margin_y + int((243 - BB_Y) * _sy)
    _celle_w, _celle_h = int(148 * _sc), int(124 * _sc)
    _celle_dx, _celle_dy = max(_celle_w // 3, CARD_W + 4), 0
    _celle_nc, _celle_dr = 3, 0   # una sola fila
    celle_raw = data.get("celle", [])
    _celle_lst = celle_raw if isinstance(celle_raw, list) else []
    _celle_cop = data.get("celle_coperte", [0] * len(_celle_lst))
    _celle_sot = data.get("celle_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(3):
        _col = _celle_lst[_ci] if _ci < len(_celle_lst) else []
        _nc  = _celle_cop[_ci] if _ci < len(_celle_cop) else 0
        _ns  = _celle_sot[_ci] if _ci < len(_celle_sot) else 0
        _x   = _celle_x0 + (_ci % _celle_nc) * _celle_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _celle_y0 + (_ci // _celle_nc) * _celle_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _celle_y0 + (_ci // _celle_nc) * _celle_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["«Smazzate: due» è letto come due passaggi del tallone: il pozzo si capovolge una sola volta per formare il nuovo tallone, senza rimescolare.", "Le tre caselle operative sono modellate come tre pile: una carta del tallone o del pozzo può andare in una casella vuota oppure su una carta dello stesso seme di un valore più basso, formando sequenze ascendenti che si spostano intere. La pagina non dice se una casella possa ospitare più carte, ma lo richiede la regola sulle sequenze spostate «nella loro interezza».", "Le 12 caselle centrali accettano qualsiasi figura (J, Q, K) in qualsiasi casella vuota: la pagina le dispone per valore e seme, ma ha solo valore decorativo e non cambia le mosse.", "Le basi sono 8 pile in un'unica zona; il 9 o il 10 di ogni seme parte già posato e la costruzione impone solo lo stesso seme e il valore due punti più in basso, quindi la posizione dei semi sul tavolo non conta.", "Le figure vanno sulle caselle centrali con priorità massima, perché la pagina dice che ci vanno meccanicamente appena compaiono; poi vengono le mosse verso le basi, gli spostamenti tra le caselle operative e, per ultima, la pescata nel pozzo.", "Una carta del tallone va nel pozzo solo se non può essere giocata né accolta da una casella vuota; la pagina descrive questo ordine nel testo.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce)."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al 10, di 2 in 2 sulle basi; Fanti, Donne e Re non si usano.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 3 caselle operative, vuote.\n- Carte coperte: nessuna.\n- Tallone: 44 carte coperte.\n- Altre zone: 8 basi, con i 9 e i 10; 12 caselle per le figure e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni casella operativa, la cima del pozzo e la carta girata.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, in discesa di 2 in 2: 9, 7, 5, 3, Asso e 10, 8, 6, 4, 2; le carte non tornano indietro.\n- Spostamenti: sulle caselle operative in salita per seme; Fanti, Donne e Re vanno nelle loro caselle appena compaiono.\n- Gruppi di carte: solo la sequenza intera, da una casella operativa all'altra.\n- Posti vuoti: in una casella operativa vuota va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al 10, di 2 in 2 sulle basi; Fanti, Donne e Re non si usano.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 3 caselle operative, vuote.\n- Carte coperte: nessuna.\n- Tallone: 44 carte coperte.\n- Altre zone: 8 basi, con i 9 e i 10; 12 caselle per le figure e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni casella operativa, la cima del pozzo e la carta girata.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, in discesa di 2 in 2: 9, 7, 5, 3, Asso e 10, 8, 6, 4, 2; le carte non tornano indietro.\n- Spostamenti: sulle caselle operative in salita per seme; Fanti, Donne e Re vanno nelle loro caselle appena compaiono.\n- Gruppi di carte: solo la sequenza intera, da una casella operativa all'altra.\n- Posti vuoti: in una casella operativa vuota va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Famiglia", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "«Smazzate: due» è letto come due passaggi del tallone: il pozzo si capovolge una sola volta per formare il nuovo tallone, senza rimescolare.", "modifiche": [["m", "pesca", {"effetto": "nessuno"}]], "frasi": [["«Smazzate: due» è letto come due passaggi del tallone: il pozzo si capovolge una sola volta per formare il nuovo tallone, senza rimescolare.", "Risposta «No»: il pozzo non si ribalta."]]}], "note": ["Le basi sono 8 pile in un'unica zona; il 9 o il 10 di ogni seme parte già posato e la costruzione impone solo lo stesso seme e il valore due punti più in basso, quindi la posizione dei semi sul tavolo non conta.", "Le figure vanno sulle caselle centrali con priorità massima, perché la pagina dice che ci vanno meccanicamente appena compaiono; poi vengono le mosse verso le basi, gli spostamenti tra le caselle operative e, per ultima, la pescata nel pozzo.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 272, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 272, "y": 88}, {"h": 302, "label": "Basi (9 e 10)", "nome": "basi", "props": {"n": 8, "n_cols": 2, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 74, "x": 12, "y": 12}, {"h": 213, "label": "Figure (J, Q, K)", "nome": "centro", "props": {"n": 12, "n_cols": 4, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 148, "x": 100, "y": 12}, {"h": 124, "label": "Carte operative", "nome": "celle", "props": {"n": 3, "tipo_zona": "colonne"}, "tipo": "riga", "w": 148, "x": 100, "y": 243}], "distrib": [{"carte": 8, "coperte": "nessuna", "scelte": "9,10", "schema": "scelte", "zona": "basi"}, {"carte": 44, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al 10, di 2 in 2 sulle basi; Fanti, Donne e Re non si usano.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 3 caselle operative, vuote.\n- Carte coperte: nessuna.\n- Tallone: 44 carte coperte.\n- Altre zone: 8 basi, con i 9 e i 10; 12 caselle per le figure e pozzo, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni casella operativa, la cima del pozzo e la carta girata.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, in discesa di 2 in 2: 9, 7, 5, 3, Asso e 10, 8, 6, 4, 2; le carte non tornano indietro.\n- Spostamenti: sulle caselle operative in salita per seme; Fanti, Donne e Re vanno nelle loro caselle appena compaiono.\n- Gruppi di carte: solo la sequenza intera, da una casella operativa all'altra.\n- Posti vuoti: in una casella operativa vuota va qualsiasi carta, dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Famiglia_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "centro", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "figure_celle", "op": "e", "param": "J,Q,K"}, {"a": "ogni_pila(zona)", "a_zona": "centro", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "figure_pozzo", "op": "e", "param": "J,Q,K"}, {"a": "ogni_pila(zona)", "a_zona": "centro", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "figure_tallone", "op": "e", "param": "J,Q,K"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "cella_su_base", "op": "e", "param": "scende,stesso_seme,passo:2"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su_base", "op": "e", "param": "scende,stesso_seme,passo:2"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_su_base", "op": "e", "param": "scende,stesso_seme,passo:2"}, {"a": "ogni_pila(zona)", "a_zona": "celle", "condizione": "costruzione", "condizione2": "sempre", "da": "sequenza(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "sequenza_tra_celle", "op": "e", "param": "sale,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "celle", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su_cella", "op": "o", "param": "sale,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "celle", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_su_cella", "op": "o", "param": "sale,stesso_seme"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone", "nome": "pesca", "op": "e", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Basi (9 e 10)", "n": 8, "nome": "basi", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Figure (J, Q, K)", "n": 12, "nome": "centro", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Carte operative", "n": 3, "nome": "celle", "tipo": "colonne"}]}
