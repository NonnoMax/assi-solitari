from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Patriarchs_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 9 posti di riserva in quadrato 3×3, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 87 carte coperte.\n"
        "- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della riserva, la cima del pozzo e la cima delle basi.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n"
        "- Spostamenti: sulla riserva non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito con la cima del pozzo; se il pozzo è vuoto, si possono riempire dal tallone.\n"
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
        "- Scelte fatte: non applicabile.\n"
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
                "nome": "basi_asso",
                "tipo": "basi_seme",
                "etichetta": "Basi degli Assi"
            },
            {
                "nome": "riserva",
                "tipo": "griglia",
                "etichetta": "Riserva",
                "n": 9
            },
            {
                "nome": "basi_re",
                "tipo": "basi_seme",
                "etichetta": "Basi dei Re"
            },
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
                "nome": "rimaste",
                "tipo": "contatore",
                "etichetta": "Carte rimaste",
                "conta": "carte_rimaste"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Patriarchs_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class PatriarchsWiz:
    """Logica di una singola partita a S_Patriarchs_wiz."""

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
        self.basi_asso: dict = {s: [] for s in semi}  # basi per seme
        self.riserva: list = [[] for _ in range(9)]  # 9 pile
        self.basi_re: dict = {s: [] for s in semi}  # basi per seme
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.rimaste: int = 0  # contatore
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_asso: assi (1)
        for _s in self.basi_asso:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_asso[_s].append(_asso)
        # basi_re: re (1)
        for _s in self.basi_re:  # il re di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[-1], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_re[_s].append(_asso)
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
                    "type": "s_patriarchs_wiz",
                    "data": {
                        "basi_asso": {s: list(v) for s, v in getattr(self, "basi_asso", {}).items()},
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "basi_re": {s: list(v) for s, v in getattr(self, "basi_re", {}).items()},
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_da_pozzo      pozzo(pozzo) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF obbligatoria
    # MOSSA riserva_base_asso    ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_asso)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riserva_base_re      ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_re)  SE scende_stesso_seme  EFF nessuno
    # MOSSA pozzo_base_asso      pozzo(pozzo) -> base_del_seme(zona)(basi_asso)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pozzo_base_re        pozzo(pozzo) -> base_del_seme(zona)(basi_re)  SE scende_stesso_seme  EFF nessuno
    # MOSSA riempi_da_tallone    cima(zona)(tallone) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF nessuno
    # MOSSA inversione_verso_re  base_del_seme(zona)(basi_asso) -> base_del_seme(zona)(basi_re)  SE scende_stesso_seme e non_carta_di_partenza  EFF nessuno
    # MOSSA inversione_verso_asso base_del_seme(zona)(basi_re) -> base_del_seme(zona)(basi_asso)  SE stesso_seme_sale e non_carta_di_partenza  EFF nessuno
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

    def _mosse_riempi_da_pozzo(self, stato) -> list:
        """Mosse legali: riempi_da_pozzo - pozzo(pozzo) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_da_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_da_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_asso(self, stato) -> list:
        """Mosse legali: riserva_base_asso - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_asso) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_asso[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_base_asso', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_asso(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_asso[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_re(self, stato) -> list:
        """Mosse legali: riserva_base_re - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_re) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_re[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('riserva_base_re', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_asso(self, stato) -> list:
        """Mosse legali: pozzo_base_asso - pozzo(pozzo) -> base_del_seme(zona)(basi_asso) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_asso[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('pozzo_base_asso', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_asso(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_asso[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base_re(self, stato) -> list:
        """Mosse legali: pozzo_base_re - pozzo(pozzo) -> base_del_seme(zona)(basi_re) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_re[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('pozzo_base_re', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_da_tallone(self, stato) -> list:
        """Mosse legali: riempi_da_tallone - cima(zona)(tallone) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_da_tallone', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_da_tallone(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_inversione_verso_re(self, stato) -> list:
        """Mosse legali: inversione_verso_re - base_del_seme(zona)(basi_asso) -> base_del_seme(zona)(basi_re) se scende_stesso_seme e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_asso.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_re[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) and (len(_pila_da) > 1):
                    mosse.append(('inversione_verso_re', _i_da, _k, _i_a))
        return mosse

    def _applica_inversione_verso_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_asso[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _mosse_inversione_verso_asso(self, stato) -> list:
        """Mosse legali: inversione_verso_asso - base_del_seme(zona)(basi_re) -> base_del_seme(zona)(basi_asso) se stesso_seme_sale e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_s, _p, 1) for _s, _p in self.basi_re.items() if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_asso[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) and (len(_pila_da) > 1):
                    mosse.append(('inversione_verso_asso', _i_da, _k, _i_a))
        return mosse

    def _applica_inversione_verso_asso(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_re[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_asso[_i_a].extend(_carte)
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
        _obbligate = self._mosse_riempi_da_pozzo(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_riserva_base_asso(stato)
        mosse += self._mosse_riserva_base_re(stato)
        mosse += self._mosse_pozzo_base_asso(stato)
        mosse += self._mosse_pozzo_base_re(stato)
        mosse += self._mosse_riempi_da_tallone(stato)
        mosse += self._mosse_inversione_verso_re(stato)
        mosse += self._mosse_inversione_verso_asso(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_da_pozzo':
            stato = self._applica_riempi_da_pozzo(stato, mossa)
        elif tipo == 'riserva_base_asso':
            stato = self._applica_riserva_base_asso(stato, mossa)
        elif tipo == 'riserva_base_re':
            stato = self._applica_riserva_base_re(stato, mossa)
        elif tipo == 'pozzo_base_asso':
            stato = self._applica_pozzo_base_asso(stato, mossa)
        elif tipo == 'pozzo_base_re':
            stato = self._applica_pozzo_base_re(stato, mossa)
        elif tipo == 'riempi_da_tallone':
            stato = self._applica_riempi_da_tallone(stato, mossa)
        elif tipo == 'inversione_verso_re':
            stato = self._applica_inversione_verso_re(stato, mossa)
        elif tipo == 'inversione_verso_asso':
            stato = self._applica_inversione_verso_asso(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_asso': {_s: list(_p) for _s, _p in self.basi_asso.items()},
            'riserva': [list(_p) for _p in self.riserva],
            'basi_re': {_s: list(_p) for _s, _p in self.basi_re.items()},
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'rimaste': self.rimaste,
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.basi_asso = {_s: list(_p) for _s, _p in salvato['basi_asso'].items()}
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.basi_re = {_s: list(_p) for _s, _p in salvato['basi_re'].items()}
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.rimaste = salvato['rimaste']
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_asso.values()), tuple(map(tuple, self.riserva)), tuple(tuple(_p) for _p in self.basi_re.values()), tuple(self.tallone), tuple(self.pozzo), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_asso.values()) + sum(len(p) for p in self.basi_re.values()))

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

    engine = GameEngine(game_class=PatriarchsWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Patriarchs_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 1.45), max(_sc, 0.58)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_asso (basi_seme) ──
    _basi_asso_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_asso_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_asso_w, _basi_asso_h = int(40 * _sc), int(356 * _sc)
    _basi_asso_dx, _basi_asso_dy = max(_basi_asso_w // 4, CARD_W + 4), 0
    _basi_asso_nc, _basi_asso_dr = 4, 0   # una sola fila
    basi_asso_raw = data.get("basi_asso", {})
    _semi_ord_basi_asso = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_asso):
        _p = basi_asso_raw.get(_s, []) if isinstance(basi_asso_raw, dict) \
            else (basi_asso_raw[_i] if _i < len(basi_asso_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_asso_x0 + (_i % _basi_asso_nc) * _basi_asso_dx,
            "y":          _basi_asso_y0 + (_i // _basi_asso_nc) * _basi_asso_dr + _i * _basi_asso_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── riserva (griglia) ──
    _riserva_x0 = margin_x + int((62 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((47 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(106 * _sc), int(284 * _sc)
    _riserva_nc = 3   # pile per riga
    _riserva_dx, _riserva_dy = max(_riserva_w // _riserva_nc, CARD_W + 4), 0
    _riserva_dr = max(_riserva_h // 3, CARD_H + 4)   # passo tra le righe
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    for _ci in range(9):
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

    # ── basi_re (basi_seme) ──
    _basi_re_x0 = margin_x + int((183 - BB_X) * _sx)
    _basi_re_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_re_w, _basi_re_h = int(40 * _sc), int(356 * _sc)
    _basi_re_dx, _basi_re_dy = max(_basi_re_w // 4, CARD_W + 4), 0
    _basi_re_nc, _basi_re_dr = 4, 0   # una sola fila
    basi_re_raw = data.get("basi_re", {})
    _semi_ord_basi_re = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_re):
        _p = basi_re_raw.get(_s, []) if isinstance(basi_re_raw, dict) \
            else (basi_re_raw[_i] if _i < len(basi_re_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_re_x0 + (_i % _basi_re_nc) * _basi_re_dx,
            "y":          _basi_re_y0 + (_i // _basi_re_nc) * _basi_re_dr + _i * _basi_re_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((236 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((47 - BB_Y) * _sy)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((272 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((47 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(78 * _sc)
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((248 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((172 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(41 * _sc), int(42 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = data.get("rimaste_detto") or (rimaste_raw if isinstance(rimaste_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Carte rimaste",
        "valore":     _rimaste_v,
        "x":          _rimaste_x0,
        "y":          _rimaste_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice che si tolgono «un re e un asso» dal mazzo, ma parla di colonne di Assi e di Re e di basi per seme: si mettono in tavola un Asso e un Re per ognuno dei 4 semi.", "Il riempimento di un posto vuoto della riserva è immediato e obbligatorio. Si usa la cima del pozzo e, solo se il pozzo è vuoto, la cima del tallone.", "La pagina dice di girare il tallone quando la riserva è bloccata: il giocatore può pescare anche se ha altre mosse, e le pescate hanno la priorità più bassa.", "Le carte non possono tornare dalle basi alla riserva o al pozzo. Passano solo tra le due basi dello stesso seme.", "Sconfitta quando non ci sono più mosse possibili e la ridistribuzione è già stata usata (la pagina non la definisce).", "La disposizione di tallone e pozzo sul tavolo non è indicata: stanno a destra delle basi dei Re."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti di riserva in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 87 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva, la cima del pozzo e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n- Spostamenti: sulla riserva non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito con la cima del pozzo; se il pozzo è vuoto, si possono riempire dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti di riserva in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 87 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva, la cima del pozzo e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n- Spostamenti: sulla riserva non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito con la cima del pozzo; se il pozzo è vuoto, si possono riempire dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Patriarchs_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Patriarchs", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il riempimento di un posto vuoto della riserva è immediato e obbligatorio. Si usa la cima del pozzo e, solo se il pozzo è vuoto, la cima del tallone.", "modifiche": [["m", "riempi_da_pozzo", {"effetto": "nessuno"}]], "frasi": [["Il riempimento di un posto vuoto della riserva è immediato e obbligatorio. Si usa la cima del pozzo e, solo se il pozzo è vuoto, la cima del tallone.", "Risposta «No»: riempire un posto vuoto è facoltativo."]]}, {"assunzione": "La pagina dice di girare il tallone quando la riserva è bloccata: il giocatore può pescare anche se ha altre mosse, e le pescate hanno la priorità più bassa.", "modifiche": [["q", "pesca", "ripiego"]], "frasi": [["La pagina dice di girare il tallone quando la riserva è bloccata: il giocatore può pescare anche se ha altre mosse, e le pescate hanno la priorità più bassa.", "Risposta «No»: si pesca solo quando non ci sono altre mosse."]]}], "note": ["La disposizione di tallone e pozzo sul tavolo non è indicata: stanno a destra delle basi dei Re.", "Sconfitta quando non ci sono più mosse possibili e la ridistribuzione è già stata usata (la pagina non la definisce)."]}, "builder_originale": {"codice": "def build_s_patriarchs_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Patriarchs_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 356\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.45), max(_sc, 0.58)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── basi_asso (basi_seme) ──\n    _basi_asso_x0 = margin_x + int((12 - BB_X) * _sx)\n    _basi_asso_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_asso_w, _basi_asso_h = int(40 * _sc), int(356 * _sc)\n    _basi_asso_dx, _basi_asso_dy = max(_basi_asso_w // 4, CARD_W + 4), 0\n    _basi_asso_nc, _basi_asso_dr = 4, 0   # una sola fila\n    basi_asso_raw = data.get(\"basi_asso\", {})\n    _semi_ord_basi_asso = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_asso):\n        _p = basi_asso_raw.get(_s, []) if isinstance(basi_asso_raw, dict) \\\n            else (basi_asso_raw[_i] if _i < len(basi_asso_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_asso_x0 + (_i % _basi_asso_nc) * _basi_asso_dx,\n            \"y\":          _basi_asso_y0 + (_i // _basi_asso_nc) * _basi_asso_dr + _i * _basi_asso_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── riserva (griglia) ──\n    _riserva_x0 = margin_x + int((62 - BB_X) * _sx)\n    _riserva_y0 = margin_y + int((47 - BB_Y) * _sy)\n    _riserva_w, _riserva_h = int(106 * _sc), int(284 * _sc)\n    _riserva_nc = 3   # pile per riga\n    _riserva_dx, _riserva_dy = max(_riserva_w // _riserva_nc, CARD_W + 4), 0\n    _riserva_dr = max(_riserva_h // 3, CARD_H + 4)   # passo tra le righe\n    riserva_raw = data.get(\"riserva\", [])\n    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []\n    for _ci in range(9):\n        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx,\n            \"y\":          _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr + _ci * _riserva_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── basi_re (basi_seme) ──\n    _basi_re_x0 = margin_x + int((183 - BB_X) * _sx)\n    _basi_re_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_re_w, _basi_re_h = int(40 * _sc), int(356 * _sc)\n    _basi_re_dx, _basi_re_dy = max(_basi_re_w // 4, CARD_W + 4), 0\n    _basi_re_nc, _basi_re_dr = 4, 0   # una sola fila\n    basi_re_raw = data.get(\"basi_re\", {})\n    _semi_ord_basi_re = [\"c\", \"q\", \"f\", \"p\"]\n    for _i, _s in enumerate(_semi_ord_basi_re):\n        _p = basi_re_raw.get(_s, []) if isinstance(basi_re_raw, dict) \\\n            else (basi_re_raw[_i] if _i < len(basi_re_raw) else [])\n        _c = _p[-1] if _p else None\n        nodi.append({\n            \"carta\":      _c,\n            \"x\":          _basi_re_x0 + (_i % _basi_re_nc) * _basi_re_dx,\n            \"y\":          _basi_re_y0 + (_i // _basi_re_nc) * _basi_re_dr + _i * _basi_re_dy,\n            \"visibile\":   True,\n            \"cliccabile\": False,\n            \"vuoto\":      _c is None,\n            \"depth\":      len(_p),\n            \"carte\":      len(_p),\n        })\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((236 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((47 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((272 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((47 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(78 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── rimaste (contatore) ──\n    _rimaste_x0 = margin_x + int((248 - BB_X) * _sx)\n    _rimaste_y0 = margin_y + int((172 - BB_Y) * _sy)\n    _rimaste_w, _rimaste_h = int(41 * _sc), int(42 * _sc)\n    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0\n    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila\n    rimaste_raw = data.get(\"rimaste\", [])\n    _rimaste_v = rimaste_raw if isinstance(rimaste_raw, int) else 0\n    nodi.append({\n        \"tipo\":       \"contatore\",\n        \"label\":      \"Carte rimaste\",\n        \"valore\":     _rimaste_v,\n        \"x\":          _rimaste_x0,\n        \"y\":          _rimaste_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n    })\n\n    return nodi", "nome": "build_s_patriarchs_wiz"}, "designer": [{"h": 356, "label": "Basi degli Assi", "nome": "basi_asso", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 12, "y": 12}, {"h": 284, "label": "Riserva", "nome": "riserva", "props": {"n": 9, "n_cols": 3, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 106, "x": 62, "y": 47}, {"h": 356, "label": "Basi dei Re", "nome": "basi_re", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 183, "y": 12}, {"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 236, "y": 47}, {"h": 78, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 272, "y": 47}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 41, "x": 248, "y": 172}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_asso"}, {"carte": 1, "coperte": "nessuna", "schema": "re", "zona": "basi_re"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 87, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti di riserva in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 87 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della riserva, la cima del pozzo e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; la cima può passare sull'altra base dello stesso seme, tranne la carta di partenza.\n- Spostamenti: sulla riserva non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito con la cima del pozzo; se il pozzo è vuoto, si possono riempire dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Patriarchs_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "obbligatoria", "nome": "riempi_da_pozzo", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_asso", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_asso", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_re", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_asso", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_asso", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_re", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "riempi_da_tallone", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_asso", "effetto": "nessuno", "nome": "inversione_verso_re", "op": "e", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_asso", "condizione": "stesso_seme_sale", "condizione2": "non_carta_di_partenza", "da": "base_del_seme(zona)", "da_zona": "basi_re", "effetto": "nessuno", "nome": "inversione_verso_asso", "op": "e", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi degli Assi", "nome": "basi_asso", "tipo": "basi_seme"}, {"etichetta": "Riserva", "n": 9, "nome": "riserva", "tipo": "griglia"}, {"etichetta": "Basi dei Re", "nome": "basi_re", "tipo": "basi_seme"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
