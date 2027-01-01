from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SENZA = ('Q',)  # valori tolti dal mazzo

GIOCO_INFO = {
    "nome": "S_Quattro_Dame_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 48, un mazzo da 52 senza le 4 Donne.\n"
        "- Ordine dei valori: dal Re si passa all'Asso e si sale fino al Fante, senza la Donna.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo, da 0 a 5 (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 caselle con un Re e 4 caselle con un Fante, uno per seme.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 40 carte coperte.\n"
        "- Altre zone: pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima del pozzo e quella delle caselle dei Fanti.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 4, quelle dei Re: Re, Asso, 2, 3 e così via fino al Fante, dello stesso seme.\n"
        "- Spostamenti: sulle caselle dei Fanti vanno nell'ordine 9, 7, 5 e 3 dello stesso seme; da qui passano ai Re.\n"
        "- Gruppi di carte: dal 3 in su le carte vanno sui Re a due a due: il 4 si porta dietro il 3 che è in cima al suo Fante, il 6 il 5, l'8 il 7, il 10 il 9.\n"
        "- Posti vuoti: in una casella di Fante rimasta vuota va la cima del pozzo, qualunque sia.\n"
        "- Uso del tallone: si gira una carta alla volta sul pozzo.\n"
        "- Giri del tallone: tre: il pozzo si ribalta due volte, senza mescolarlo.\n"
        "- Regole particolari: il Fante va sul 10 da solo.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: sui 4 Re ci sono tutte le carte fino al Fante.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle caselle dei Re (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: le 4 Donne, che starebbero ferme al centro, sono tolte dal mazzo; la carta del tallone passa sempre dal pozzo.\n"
        "- Regole non applicate: le Donne messe sui Fanti alla fine, che non cambiano il risultato."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ribaltamenti del pozzo", "tipo": "intero", "min": 0, "max": 5, "default": 2},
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
                "nome": "re",
                "tipo": "griglia",
                "etichetta": "Caselle dei Re",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "fanti",
                "tipo": "griglia",
                "etichetta": "Caselle dei Fanti",
                "n": 4
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Quattro_Dame_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class QuattroDameWiz:
    """Logica di una singola partita a S_Quattro_Dame_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
        valori = [v for v in valori if v not in SENZA]  # mazzo ridotto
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
        self.re: list = [[] for _ in range(4)]  # 4 pile
        self.fanti: list = [[] for _ in range(4)]  # 4 pile
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # re: scelte (4)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('K', 'c', False), ('K', 'q', False), ('K', 'f', False), ('K', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.re[_i % len(self.re)].append(_c)
        # fanti: scelte (4)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('J', 'c', False), ('J', 'q', False), ('J', 'f', False), ('J', 'p', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.fanti[_i % len(self.fanti)].append(_c)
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
                    "type": "s_quattro_dame_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "re": [list(c) for c in getattr(self, "re", [])],
                        "fanti": [list(c) for c in getattr(self, "fanti", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA pozzo_su_re          cima(zona)(pozzo) -> ogni_pila(zona)(re)  SE costruzione  PAR sequenza:K.A.2,stesso_seme  EFF nessuno
    # MOSSA pozzo_su_fante       cima(zona)(pozzo) -> ogni_pila(zona)(fanti)  SE costruzione  PAR sequenza:J.9.7.5.3,stesso_seme  EFF nessuno
    # MOSSA coppia_su_re         cima(zona)(pozzo) -> ogni_pila(zona)(re)  SE costruzione  PAR sale,stesso_seme,passo:2  EFF nessuno
    # MOSSA fante_su_re          ogni_pila(zona)(fanti) -> ogni_pila(zona)(re)  SE costruzione  PAR sequenza:10.J,stesso_seme  EFF nessuno
    # MOSSA riserva_su_re        ogni_pila(zona)(fanti) -> ogni_pila(zona)(re)  SE costruzione  PAR sequenza:K.A.2,stesso_seme  EFF nessuno
    # MOSSA riserva_su_fante     ogni_pila(zona)(fanti) -> ogni_pila(zona)(fanti)  SE costruzione  PAR sequenza:J.9.7.5.3,stesso_seme  EFF nessuno
    # MOSSA riserva_coppia_su_re ogni_pila(zona)(fanti) -> ogni_pila(zona)(re)  SE costruzione  PAR sale,stesso_seme,passo:2  EFF nessuno
    # MOSSA pozzo_in_casella_libera cima(zona)(pozzo) -> ogni_pila(zona)(fanti)  SE zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone_n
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

    def _mosse_pozzo_su_re(self, stato) -> list:
        """Mosse legali: pozzo_su_re - cima(zona)(pozzo) -> ogni_pila(zona)(re) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.re))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and {'1': 'K', '2': '1'}.get(_da_carta[0]) == _a_carta[0]:
                    mosse.append(('pozzo_su_re', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.re[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su_fante(self, stato) -> list:
        """Mosse legali: pozzo_su_fante - cima(zona)(pozzo) -> ogni_pila(zona)(fanti) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fanti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and {'9': 'J', '7': '9', '5': '7', '3': '5'}.get(_da_carta[0]) == _a_carta[0]:
                    mosse.append(('pozzo_su_fante', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su_fante(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fanti[_i_a].extend(_carte)
        return stato

    def _mosse_coppia_su_re(self, stato) -> list:
        """Mosse legali: coppia_su_re - cima(zona)(pozzo) -> ogni_pila(zona)(re) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.re))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 2:
                    mosse.append(('coppia_su_re', _i_da, _k, _i_a))
        return mosse

    def _applica_coppia_su_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.re[_i_a].extend(_carte)
        return stato

    def _ammesse_coppia_su_re(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (bool(self.re[_m[3]]) and bool(self.fanti[_m[3]]) and self.fanti[_m[3]][-1][1] == self.pozzo[-_m[2]][1] and 2 * self._rango(self.fanti[_m[3]][-1]) == self._rango(self.re[_m[3]][-1]) + self._rango(self.pozzo[-_m[2]]))]

    def _mosse_fante_su_re(self, stato) -> list:
        """Mosse legali: fante_su_re - ogni_pila(zona)(fanti) -> ogni_pila(zona)(re) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fanti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.re))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and {'J': '10'}.get(_da_carta[0]) == _a_carta[0]:
                    mosse.append(('fante_su_re', _i_da, _k, _i_a))
        return mosse

    def _applica_fante_su_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fanti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.re[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_su_re(self, stato) -> list:
        """Mosse legali: riserva_su_re - ogni_pila(zona)(fanti) -> ogni_pila(zona)(re) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fanti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.re))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and {'1': 'K', '2': '1'}.get(_da_carta[0]) == _a_carta[0]:
                    mosse.append(('riserva_su_re', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_su_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fanti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.re[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_su_fante(self, stato) -> list:
        """Mosse legali: riserva_su_fante - ogni_pila(zona)(fanti) -> ogni_pila(zona)(fanti) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fanti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fanti))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and {'9': 'J', '7': '9', '5': '7', '3': '5'}.get(_da_carta[0]) == _a_carta[0]:
                    mosse.append(('riserva_su_fante', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_su_fante(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fanti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fanti[_i_a].extend(_carte)
        return stato

    def _ammesse_riserva_su_fante(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if len(self.fanti[_m[1]]) <= 1]

    def _mosse_riserva_coppia_su_re(self, stato) -> list:
        """Mosse legali: riserva_coppia_su_re - ogni_pila(zona)(fanti) -> ogni_pila(zona)(re) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.fanti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.re))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 2:
                    mosse.append(('riserva_coppia_su_re', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_coppia_su_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.fanti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.re[_i_a].extend(_carte)
        return stato

    def _ammesse_riserva_coppia_su_re(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (_m[1] != _m[3] and bool(self.re[_m[3]]) and bool(self.fanti[_m[3]]) and self.fanti[_m[3]][-1][1] == self.fanti[_m[1]][-_m[2]][1] and 2 * self._rango(self.fanti[_m[3]][-1]) == self._rango(self.re[_m[3]][-1]) + self._rango(self.fanti[_m[1]][-_m[2]]))]

    def _mosse_pozzo_in_casella_libera(self, stato) -> list:
        """Mosse legali: pozzo_in_casella_libera - cima(zona)(pozzo) -> ogni_pila(zona)(fanti) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.fanti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_in_casella_libera', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_in_casella_libera(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.fanti[_i_a].extend(_carte)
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

    def _casuale(self, mossa) -> bool:
        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):
        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        return (self.RIMESCOLA and mossa[0] in ('pesca',) and mossa[1] == 'ricicla')

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_pozzo_su_re(stato)
        mosse += self._mosse_pozzo_su_fante(stato)
        mosse += self._ammesse_coppia_su_re(self._mosse_coppia_su_re(stato))
        mosse += self._mosse_fante_su_re(stato)
        mosse += self._mosse_riserva_su_re(stato)
        mosse += self._ammesse_riserva_su_fante(self._mosse_riserva_su_fante(stato))
        mosse += self._ammesse_riserva_coppia_su_re(self._mosse_riserva_coppia_su_re(stato))
        mosse += self._mosse_pozzo_in_casella_libera(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'pozzo_su_re':
            stato = self._applica_pozzo_su_re(stato, mossa)
        elif tipo == 'pozzo_su_fante':
            stato = self._applica_pozzo_su_fante(stato, mossa)
        elif tipo == 'coppia_su_re':
            stato = self._applica_coppia_su_re(stato, mossa)
            _p = self.re[mossa[3]]  # la carta di mezzo va a posto con lei
            _p.insert(len(_p) - mossa[2], self.fanti[mossa[3]].pop())
        elif tipo == 'fante_su_re':
            stato = self._applica_fante_su_re(stato, mossa)
        elif tipo == 'riserva_su_re':
            stato = self._applica_riserva_su_re(stato, mossa)
        elif tipo == 'riserva_su_fante':
            stato = self._applica_riserva_su_fante(stato, mossa)
        elif tipo == 'riserva_coppia_su_re':
            stato = self._applica_riserva_coppia_su_re(stato, mossa)
            _p = self.re[mossa[3]]  # la carta di mezzo va a posto con lei
            _p.insert(len(_p) - mossa[2], self.fanti[mossa[3]].pop())
        elif tipo == 'pozzo_in_casella_libera':
            stato = self._applica_pozzo_in_casella_libera(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            're': [list(_p) for _p in self.re],
            'fanti': [list(_p) for _p in self.fanti],
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.re = [list(_p) for _p in salvato['re']]
        self.fanti = [list(_p) for _p in salvato['fanti']]
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.re)), tuple(map(tuple, self.fanti)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.re))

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
        for p, c in ((p, 0) for p in self.fanti):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and {'9': 'J', '7': '9', '5': '7', '3': '5'}.get(_su[0]) == _sotto[0]:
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
    valori = [v for v in valori if v not in SENZA]
    engine = GameEngine(game_class=QuattroDameWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Quattro_Dame_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 337
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.68)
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

    # ── re (griglia) ──
    _re_x0 = margin_x + int((12 - BB_X) * _sx)
    _re_y0 = margin_y + int((118 - BB_Y) * _sy)
    _re_w, _re_h = int(296 * _sc), int(106 * _sc)
    _re_dx, _re_dy = max(_re_w // 4, CARD_W + 4), 0
    _re_nc, _re_dr = 4, 0   # una sola fila
    re_raw = data.get("re", [])
    _re_lst = re_raw if isinstance(re_raw, list) else []
    for _ci in range(4):
        _col = _re_lst[_ci] if _ci < len(_re_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _re_x0 + (_ci % _re_nc) * _re_dx,
            "y":          _re_y0 + (_ci // _re_nc) * _re_dr + _ci * _re_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── fanti (griglia) ──
    _fanti_x0 = margin_x + int((12 - BB_X) * _sx)
    _fanti_y0 = margin_y + int((243 - BB_Y) * _sy)
    _fanti_w, _fanti_h = int(296 * _sc), int(106 * _sc)
    _fanti_dx, _fanti_dy = max(_fanti_w // 4, CARD_W + 4), 0
    _fanti_nc, _fanti_dr = 4, 0   # una sola fila
    fanti_raw = data.get("fanti", [])
    _fanti_lst = fanti_raw if isinstance(fanti_raw, list) else []
    for _ci in range(4):
        _col = _fanti_lst[_ci] if _ci < len(_fanti_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _fanti_x0 + (_ci % _fanti_nc) * _fanti_dx,
            "y":          _fanti_y0 + (_ci // _fanti_nc) * _fanti_dr + _ci * _fanti_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le 4 Donne, che starebbero ferme al centro, sono tolte dal mazzo.", "La carta del tallone passa sempre dal pozzo."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 48, un mazzo da 52 senza le 4 Donne.\n- Ordine dei valori: dal Re si passa all'Asso e si sale fino al Fante, senza la Donna.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo, da 0 a 5 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 4 caselle con un Re e 4 caselle con un Fante, uno per seme.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo e quella delle caselle dei Fanti.\n- Eliminazioni: non applicabile.\n- Basi: 4, quelle dei Re: Re, Asso, 2, 3 e così via fino al Fante, dello stesso seme.\n- Spostamenti: sulle caselle dei Fanti vanno nell'ordine 9, 7, 5 e 3 dello stesso seme; da qui passano ai Re.\n- Gruppi di carte: dal 3 in su le carte vanno sui Re a due a due: il 4 si porta dietro il 3 che è in cima al suo Fante, il 6 il 5, l'8 il 7, il 10 il 9.\n- Posti vuoti: in una casella di Fante rimasta vuota va la cima del pozzo, qualunque sia.\n- Uso del tallone: si gira una carta alla volta sul pozzo.\n- Giri del tallone: tre: il pozzo si ribalta due volte, senza mescolarlo.\n- Regole particolari: il Fante va sul 10 da solo.\n\n4. Condizione di vittoria\n- Vittoria: sui 4 Re ci sono tutte le carte fino al Fante.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle caselle dei Re (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le 4 Donne, che starebbero ferme al centro, sono tolte dal mazzo; la carta del tallone passa sempre dal pozzo.\n- Regole non applicate: le Donne messe sui Fanti alla fine, che non cambiano il risultato.", "descrizione": "1. Tipo mazzo\n- Carte: 48, un mazzo da 52 senza le 4 Donne.\n- Ordine dei valori: dal Re si passa all'Asso e si sale fino al Fante, senza la Donna.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo, da 0 a 5 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 4 caselle con un Re e 4 caselle con un Fante, uno per seme.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo e quella delle caselle dei Fanti.\n- Eliminazioni: non applicabile.\n- Basi: 4, quelle dei Re: Re, Asso, 2, 3 e così via fino al Fante, dello stesso seme.\n- Spostamenti: sulle caselle dei Fanti vanno nell'ordine 9, 7, 5 e 3 dello stesso seme; da qui passano ai Re.\n- Gruppi di carte: dal 3 in su le carte vanno sui Re a due a due: il 4 si porta dietro il 3 che è in cima al suo Fante, il 6 il 5, l'8 il 7, il 10 il 9.\n- Posti vuoti: in una casella di Fante rimasta vuota va la cima del pozzo, qualunque sia.\n- Uso del tallone: si gira una carta alla volta sul pozzo.\n- Giri del tallone: tre: il pozzo si ribalta due volte, senza mescolarlo.\n- Regole particolari: il Fante va sul 10 da solo.\n\n4. Condizione di vittoria\n- Vittoria: sui 4 Re ci sono tutte le carte fino al Fante.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle caselle dei Re (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le 4 Donne, che starebbero ferme al centro, sono tolte dal mazzo; la carta del tallone passa sempre dal pozzo.\n- Regole non applicate: le Donne messe sui Fanti alla fine, che non cambiano il risultato.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Quattro Dame", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["La carta del tallone passa sempre dal pozzo."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 106, "label": "Caselle dei Re", "nome": "re", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 118}, {"h": 106, "label": "Caselle dei Fanti", "nome": "fanti", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 243}], "distrib": [{"carte": 4, "coperte": "nessuna", "scelte": "K:c,K:q,K:f,K:p", "schema": "scelte", "zona": "re"}, {"carte": 4, "coperte": "nessuna", "scelte": "J:c,J:q,J:f,J:p", "schema": "scelte", "zona": "fanti"}, {"carte": 40, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 48, un mazzo da 52 senza le 4 Donne.\n- Ordine dei valori: dal Re si passa all'Asso e si sale fino al Fante, senza la Donna.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo, da 0 a 5 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 4 caselle con un Re e 4 caselle con un Fante, uno per seme.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo e quella delle caselle dei Fanti.\n- Eliminazioni: non applicabile.\n- Basi: 4, quelle dei Re: Re, Asso, 2, 3 e così via fino al Fante, dello stesso seme.\n- Spostamenti: sulle caselle dei Fanti vanno nell'ordine 9, 7, 5 e 3 dello stesso seme; da qui passano ai Re.\n- Gruppi di carte: dal 3 in su le carte vanno sui Re a due a due: il 4 si porta dietro il 3 che è in cima al suo Fante, il 6 il 5, l'8 il 7, il 10 il 9.\n- Posti vuoti: in una casella di Fante rimasta vuota va la cima del pozzo, qualunque sia.\n- Uso del tallone: si gira una carta alla volta sul pozzo.\n- Giri del tallone: tre: il pozzo si ribalta due volte, senza mescolarlo.\n- Regole particolari: il Fante va sul 10 da solo.\n\n4. Condizione di vittoria\n- Vittoria: sui 4 Re ci sono tutte le carte fino al Fante.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle caselle dei Re (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le 4 Donne, che starebbero ferme al centro, sono tolte dal mazzo; la carta del tallone passa sempre dal pozzo.\n- Regole non applicate: le Donne messe sui Fanti alla fine, che non cambiano il risultato.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Quattro_Dame_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "senza": "Q", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "re", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su_re", "op": "", "param": "sequenza:K.A.2,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "fanti", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su_fante", "op": "", "param": "sequenza:J.9.7.5.3,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "re", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "coppia_su_re", "op": "", "param": "sale,stesso_seme,passo:2 | ponte:fanti"}, {"a": "ogni_pila(zona)", "a_zona": "re", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fanti", "effetto": "nessuno", "nome": "fante_su_re", "op": "", "param": "sequenza:10.J,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "re", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fanti", "effetto": "nessuno", "nome": "riserva_su_re", "op": "", "param": "sequenza:K.A.2,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "fanti", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fanti", "effetto": "nessuno", "nome": "riserva_su_fante", "op": "", "param": "sequenza:J.9.7.5.3,stesso_seme | da_max:1"}, {"a": "ogni_pila(zona)", "a_zona": "re", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "fanti", "effetto": "nessuno", "nome": "riserva_coppia_su_re", "op": "", "param": "sale,stesso_seme,passo:2 | ponte:fanti"}, {"a": "ogni_pila(zona)", "a_zona": "fanti", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_in_casella_libera", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ribaltamenti del pozzo", "max": 5, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Caselle dei Re", "n": 4, "nome": "re", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Caselle dei Fanti", "n": 4, "nome": "fanti", "tipo": "griglia"}]}
