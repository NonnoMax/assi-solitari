from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Gate_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 traverse da una carta (8 in tutto), in due file da 4, fra due montanti di riserva da 5 carte.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 34 carte coperte.\n"
        "- Altre zone: pozzo e 4 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni traversa e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulle traverse in discesa a colori alterni.\n"
        "- Gruppi di carte: una carta sola, oppure tutta la sequenza ordinata, da una traversa all'altra.\n"
        "- Posti vuoti: una traversa vuota si riempie subito con la cima di un montante, a scelta; finiti i montanti, con la cima del pozzo.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: le carte dei montanti servono solo a riempire le traverse vuote.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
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
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi"
            },
            {
                "nome": "montante_sx",
                "tipo": "colonne",
                "etichetta": "Montante sinistro",
                "n": 1
            },
            {
                "nome": "montante_dx",
                "tipo": "colonne",
                "etichetta": "Montante destro",
                "n": 1
            },
            {
                "nome": "traverse",
                "tipo": "colonne",
                "etichetta": "Traverse",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Gate_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class GateWiz:
    """Logica di una singola partita a S_Gate_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.montante_sx: list = [[] for _ in range(1)]  # 1 pile
        self.montante_dx: list = [[] for _ in range(1)]  # 1 pile
        self.traverse: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # montante_sx: per_pila (5)
        for _i in range(len(self.montante_sx)):
            self.montante_sx[_i].extend(_carte[_pos:_pos + 5])
            _pos += 5
        # montante_dx: per_pila (5)
        for _i in range(len(self.montante_dx)):
            self.montante_dx[_i].extend(_carte[_pos:_pos + 5])
            _pos += 5
        # traverse: per_pila (1)
        for _i in range(len(self.traverse)):
            self.traverse[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_gate_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "montante_sx": [list(c) for c in getattr(self, "montante_sx", [])],
                        "montante_dx": [list(c) for c in getattr(self, "montante_dx", [])],
                        "traverse": [list(c) for c in getattr(self, "traverse", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_da_sinistra   ogni_pila(zona)(montante_sx) -> ogni_pila(zona)(traverse)  SE zona_vuota  EFF obbligatoria
    # MOSSA riempi_da_destra     ogni_pila(zona)(montante_dx) -> ogni_pila(zona)(traverse)  SE zona_vuota  EFF obbligatoria
    # MOSSA traversa_base        ogni_pila(zona)(traverse) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pozzo_base           pozzo(pozzo) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA sequenza             sequenza(zona)(traverse) -> ogni_pila(zona)(traverse)  SE colore_alterno_scende  EFF nessuno
    # MOSSA carta_traversa       ogni_pila(zona)(traverse) -> ogni_pila(zona)(traverse)  SE colore_alterno_scende  EFF nessuno
    # MOSSA pozzo_traversa       pozzo(pozzo) -> ogni_pila(zona)(traverse)  SE colore_alterno_scende o zona_vuota  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF nessuno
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

    def _mosse_riempi_da_sinistra(self, stato) -> list:
        """Mosse legali: riempi_da_sinistra - ogni_pila(zona)(montante_sx) -> ogni_pila(zona)(traverse) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.montante_sx) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.traverse))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_da_sinistra', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_da_sinistra(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.montante_sx[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.traverse[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_da_destra(self, stato) -> list:
        """Mosse legali: riempi_da_destra - ogni_pila(zona)(montante_dx) -> ogni_pila(zona)(traverse) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.montante_dx) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.traverse))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_da_destra', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_da_destra(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.montante_dx[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.traverse[_i_a].extend(_carte)
        return stato

    def _mosse_traversa_base(self, stato) -> list:
        """Mosse legali: traversa_base - ogni_pila(zona)(traverse) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.traverse) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('traversa_base', _i_da, _k, _i_a))
        return mosse

    def _applica_traversa_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.traverse[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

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

    def _ordinata_sequenza(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and self._colore_alterno_e_scende(_s[_j + 1], _s[_j])) for _j in range(len(_s) - 1))

    def _mosse_sequenza(self, stato) -> list:
        """Mosse legali: sequenza - sequenza(zona)(traverse) -> ogni_pila(zona)(traverse) se colore_alterno_scende"""
        mosse = []
        # Strategia: si sposta la sequenza ordinata più lunga in fondo a ogni pila
        # (così si scopre una carta o si svuota la pila). Per provare anche le
        # sequenze più corte: for _j in range(0, len(_p)) if self._ordinata_sequenza(_p[_j:])
        _sorgenti = []
        for _i, _p in enumerate(self.traverse):
            _j = next((_j for _j in range(0, len(_p))
                       if self._ordinata_sequenza(_p[_j:])), None)
            if _j is not None:
                _sorgenti.append((_i, _p, len(_p) - _j))
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.traverse))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta):
                    mosse.append(('sequenza', _i_da, _k, _i_a))
        return mosse

    def _applica_sequenza(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.traverse[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.traverse[_i_a].extend(_carte)
        return stato

    def _mosse_carta_traversa(self, stato) -> list:
        """Mosse legali: carta_traversa - ogni_pila(zona)(traverse) -> ogni_pila(zona)(traverse) se colore_alterno_scende"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.traverse) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.traverse))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta):
                    mosse.append(('carta_traversa', _i_da, _k, _i_a))
        return mosse

    def _applica_carta_traversa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.traverse[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.traverse[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_traversa(self, stato) -> list:
        """Mosse legali: pozzo_traversa - pozzo(pozzo) -> ogni_pila(zona)(traverse) se colore_alterno_scende o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.traverse))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta)) or (_a_carta is None):
                    mosse.append(('pozzo_traversa', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_traversa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.traverse[_i_a].extend(_carte)
        return stato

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
        _obbligate = self._mosse_riempi_da_sinistra(stato)
        _obbligate += self._mosse_riempi_da_destra(stato)  # a scelta
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_traversa_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_sequenza(stato)
        mosse += self._mosse_carta_traversa(stato)
        mosse += self._mosse_pozzo_traversa(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_da_sinistra':
            stato = self._applica_riempi_da_sinistra(stato, mossa)
        elif tipo == 'riempi_da_destra':
            stato = self._applica_riempi_da_destra(stato, mossa)
        elif tipo == 'traversa_base':
            stato = self._applica_traversa_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'sequenza':
            stato = self._applica_sequenza(stato, mossa)
        elif tipo == 'carta_traversa':
            stato = self._applica_carta_traversa(stato, mossa)
        elif tipo == 'pozzo_traversa':
            stato = self._applica_pozzo_traversa(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'montante_sx': [list(_p) for _p in self.montante_sx],
            'montante_dx': [list(_p) for _p in self.montante_dx],
            'traverse': [list(_p) for _p in self.traverse],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.montante_sx = [list(_p) for _p in salvato['montante_sx']]
        self.montante_dx = [list(_p) for _p in salvato['montante_dx']]
        self.traverse = [list(_p) for _p in salvato['traverse']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.montante_sx)), tuple(map(tuple, self.montante_dx)), tuple(map(tuple, self.traverse)),)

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
        for p, c in ((p, 0) for p in self.traverse):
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
    engine = GameEngine(game_class=GateWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Gate_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 348
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.24), max(_sc, 0.89)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((77 - BB_X) * _sx)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((124 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((289 - BB_Y) * _sy)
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
    _basi_x0 = margin_x + int((77 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(165 * _sc), int(71 * _sc)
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

    # ── montante_sx (colonne) ──
    _montante_sx_x0 = margin_x + int((12 - BB_X) * _sx)
    _montante_sx_y0 = margin_y + int((47 - BB_Y) * _sy)
    _montante_sx_w, _montante_sx_h = int(41 * _sc), int(267 * _sc)
    _montante_sx_dx, _montante_sx_dy = max(_montante_sx_w // 1, CARD_W + 4), 0
    _montante_sx_nc, _montante_sx_dr = 1, 0   # una sola fila
    montante_sx_raw = data.get("montante_sx", [])
    _montante_sx_lst = montante_sx_raw if isinstance(montante_sx_raw, list) else []
    _montante_sx_cop = data.get("montante_sx_coperte", [0] * len(_montante_sx_lst))
    _montante_sx_sot = data.get("montante_sx_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(1):
        _col = _montante_sx_lst[_ci] if _ci < len(_montante_sx_lst) else []
        _nc  = _montante_sx_cop[_ci] if _ci < len(_montante_sx_cop) else 0
        _ns  = _montante_sx_sot[_ci] if _ci < len(_montante_sx_sot) else 0
        _x   = _montante_sx_x0 + (_ci % _montante_sx_nc) * _montante_sx_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _montante_sx_y0 + (_ci // _montante_sx_nc) * _montante_sx_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _montante_sx_y0 + (_ci // _montante_sx_nc) * _montante_sx_dr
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

    # ── montante_dx (colonne) ──
    _montante_dx_x0 = margin_x + int((266 - BB_X) * _sx)
    _montante_dx_y0 = margin_y + int((47 - BB_Y) * _sy)
    _montante_dx_w, _montante_dx_h = int(41 * _sc), int(267 * _sc)
    _montante_dx_dx, _montante_dx_dy = max(_montante_dx_w // 1, CARD_W + 4), 0
    _montante_dx_nc, _montante_dx_dr = 1, 0   # una sola fila
    montante_dx_raw = data.get("montante_dx", [])
    _montante_dx_lst = montante_dx_raw if isinstance(montante_dx_raw, list) else []
    _montante_dx_cop = data.get("montante_dx_coperte", [0] * len(_montante_dx_lst))
    _montante_dx_sot = data.get("montante_dx_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(1):
        _col = _montante_dx_lst[_ci] if _ci < len(_montante_dx_lst) else []
        _nc  = _montante_dx_cop[_ci] if _ci < len(_montante_dx_cop) else 0
        _ns  = _montante_dx_sot[_ci] if _ci < len(_montante_dx_sot) else 0
        _x   = _montante_dx_x0 + (_ci % _montante_dx_nc) * _montante_dx_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _montante_dx_y0 + (_ci // _montante_dx_nc) * _montante_dx_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _montante_dx_y0 + (_ci // _montante_dx_nc) * _montante_dx_dr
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

    # ── traverse (colonne) ──
    _traverse_x0 = margin_x + int((71 - BB_X) * _sx)
    _traverse_y0 = margin_y + int((93 - BB_Y) * _sy)
    _traverse_w, _traverse_h = int(177 * _sc), int(185 * _sc)
    _traverse_dx, _traverse_dy = max(_traverse_w // 8, CARD_W + 4), 0
    _traverse_nc, _traverse_dr = 8, 0   # una sola fila
    traverse_raw = data.get("traverse", [])
    _traverse_lst = traverse_raw if isinstance(traverse_raw, list) else []
    _traverse_cop = data.get("traverse_coperte", [0] * len(_traverse_lst))
    _traverse_sot = data.get("traverse_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _traverse_lst[_ci] if _ci < len(_traverse_lst) else []
        _nc  = _traverse_cop[_ci] if _ci < len(_traverse_cop) else 0
        _ns  = _traverse_sot[_ci] if _ci < len(_traverse_sot) else 0
        _x   = _traverse_x0 + (_ci % _traverse_nc) * _traverse_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _traverse_y0 + (_ci // _traverse_nc) * _traverse_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _traverse_y0 + (_ci // _traverse_nc) * _traverse_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["In ogni montante è libera solo l'ultima carta; la pagina non lo specifica.", "Le carte dei montanti servono solo a riempire gli spazi delle traverse: non vanno direttamente sulle basi né sopra altre carte. La pagina indica come disponibili solo le carte delle traverse e del pozzo.", "Finché i montanti hanno carte, uno spazio vuoto si riempie subito da lì, scegliendo il montante. La pagina dice anche che la carta del pozzo può riempire uno spazio: si è inteso che valga solo a montanti esauriti.", "A montanti esauriti il riempimento degli spazi è facoltativo.", "Il riempimento diretto dal tallone, a pozzo vuoto, si esegue in due mosse: si gira la carta nel pozzo e poi la si porta nello spazio.", "Si può spostare una singola carta o l'intera sequenza ordinata, non una sua parte intermedia: la pagina dice che le sequenze si muovono per intero.", "Le carte delle traverse non si spostano negli spazi vuoti, che si riempiono solo dai montanti, dal pozzo o dal tallone.", "Le carte già sulle basi non tornano sulle traverse.", "Nessuna ridistribuzione del tallone; le varianti con ridistribuzione o senza spostamento di sequenze non sono considerate."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 traverse da una carta (8 in tutto), in due file da 4, fra due montanti di riserva da 5 carte.\n- Carte coperte: nessuna.\n- Tallone: 34 carte coperte.\n- Altre zone: pozzo e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni traversa e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle traverse in discesa a colori alterni.\n- Gruppi di carte: una carta sola, oppure tutta la sequenza ordinata, da una traversa all'altra.\n- Posti vuoti: una traversa vuota si riempie subito con la cima di un montante, a scelta; finiti i montanti, con la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le carte dei montanti servono solo a riempire le traverse vuote.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 traverse da una carta (8 in tutto), in due file da 4, fra due montanti di riserva da 5 carte.\n- Carte coperte: nessuna.\n- Tallone: 34 carte coperte.\n- Altre zone: pozzo e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni traversa e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle traverse in discesa a colori alterni.\n- Gruppi di carte: una carta sola, oppure tutta la sequenza ordinata, da una traversa all'altra.\n- Posti vuoti: una traversa vuota si riempie subito con la cima di un montante, a scelta; finiti i montanti, con la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le carte dei montanti servono solo a riempire le traverse vuote.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Gate_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Gate", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte già sulle basi non tornano sulle traverse.", "modifiche": [["cp", "carta_traversa", "riporta_basi", {"da": "base_del_seme(zona)", "da_zona": "basi", "effetto": "nessuno"}]], "frasi": [["Le carte già sulle basi non tornano sulle traverse.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Le carte dei montanti servono solo a riempire gli spazi delle traverse: non vanno direttamente sulle basi né sopra altre carte. La pagina indica come disponibili solo le carte delle traverse e del pozzo.", "modifiche": [["cp", "traversa_base", "traversa_base_montante_sx", {"da_zona": "montante_sx"}], ["cp", "traversa_base", "traversa_base_montante_dx", {"da_zona": "montante_dx"}]], "frasi": [["Le carte dei montanti servono solo a riempire gli spazi delle traverse: non vanno direttamente sulle basi né sopra altre carte. La pagina indica come disponibili solo le carte delle traverse e del pozzo.", "Risposta «No»: le carte dei montanti possono andare anche sulle basi."]]}, {"assunzione": "Si può spostare una singola carta o l'intera sequenza ordinata, non una sua parte intermedia: la pagina dice che le sequenze si muovono per intero.", "modifiche": [["m", "sequenza", {"param": "tutte"}]], "frasi": [["Si può spostare una singola carta o l'intera sequenza ordinata, non una sua parte intermedia: la pagina dice che le sequenze si muovono per intero.", "Risposta «No»: si sposta anche una parte della sequenza."]]}, {"assunzione": "Le carte delle traverse non si spostano negli spazi vuoti, che si riempiono solo dai montanti, dal pozzo o dal tallone.", "modifiche": [["cp", "carta_traversa", "carta_traversa_vuota", {"condizione": "zona_vuota", "param": ""}]], "frasi": [["Le carte delle traverse non si spostano negli spazi vuoti, che si riempiono solo dai montanti, dal pozzo o dal tallone.", "Risposta «No»: le carte delle traverse possono andare negli spazi vuoti."]]}, {"assunzione": "Nessuna ridistribuzione del tallone; le varianti con ridistribuzione o senza spostamento di sequenze non sono considerate.", "modifiche": [["m", "pesca", {"effetto": "ricicla_tallone_n"}]], "frasi": [["Nessuna ridistribuzione del tallone; le varianti con ridistribuzione o senza spostamento di sequenze non sono considerate.", "Risposta «No»: il pozzo si ribalta due volte."]]}], "note": ["Il riempimento diretto dal tallone, a pozzo vuoto, si esegue in due mosse: si gira la carta nel pozzo e poi la si porta nello spazio."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 77, "y": 289}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 124, "y": 289}, {"h": 71, "label": "Basi", "nome": "basi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 165, "x": 77, "y": 12}, {"h": 267, "label": "Montante sinistro", "nome": "montante_sx", "props": {"n": 1, "tipo_zona": "colonne"}, "tipo": "riga", "w": 41, "x": 12, "y": 47}, {"h": 267, "label": "Montante destro", "nome": "montante_dx", "props": {"n": 1, "tipo_zona": "colonne"}, "tipo": "riga", "w": 41, "x": 266, "y": 47}, {"h": 185, "label": "Traverse", "nome": "traverse", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 177, "x": 71, "y": 93}], "distrib": [{"carte": 5, "coperte": "nessuna", "schema": "per_pila", "zona": "montante_sx"}, {"carte": 5, "coperte": "nessuna", "schema": "per_pila", "zona": "montante_dx"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "traverse"}, {"carte": 34, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 traverse da una carta (8 in tutto), in due file da 4, fra due montanti di riserva da 5 carte.\n- Carte coperte: nessuna.\n- Tallone: 34 carte coperte.\n- Altre zone: pozzo e 4 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni traversa e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle traverse in discesa a colori alterni.\n- Gruppi di carte: una carta sola, oppure tutta la sequenza ordinata, da una traversa all'altra.\n- Posti vuoti: una traversa vuota si riempie subito con la cima di un montante, a scelta; finiti i montanti, con la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le carte dei montanti servono solo a riempire le traverse vuote.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Gate_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "traverse", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "montante_sx", "effetto": "obbligatoria", "nome": "riempi_da_sinistra", "op": "", "param": "|in_alternativa"}, {"a": "ogni_pila(zona)", "a_zona": "traverse", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "montante_dx", "effetto": "obbligatoria", "nome": "riempi_da_destra", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "traverse", "effetto": "nessuno", "nome": "traversa_base", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "traverse", "condizione": "colore_alterno_scende", "condizione2": "sempre", "da": "sequenza(zona)", "da_zona": "traverse", "effetto": "nessuno", "nome": "sequenza", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "traverse", "condizione": "colore_alterno_scende", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "traverse", "effetto": "nessuno", "nome": "carta_traversa", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "traverse", "condizione": "colore_alterno_scende", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_traversa", "op": "o", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"etichetta": "Montante sinistro", "n": 1, "nome": "montante_sx", "tipo": "colonne"}, {"etichetta": "Montante destro", "n": 1, "nome": "montante_dx", "tipo": "colonne"}, {"etichetta": "Traverse", "n": 8, "nome": "traverse", "tipo": "colonne"}]}
