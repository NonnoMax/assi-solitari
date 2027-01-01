from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Queen_of_Italy_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 9 pile da una carta (9 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 84 carte coperte.\n"
        "- Altre zone: riserva di 11 carte; pozzo e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila, la cima della riserva e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 8, in salita a colori alterni fino a 13 carte, dal valore della prima carta portata su una base; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle pile in discesa a colori alterni.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: una pila vuota si riempie subito dal tallone o, se è finito, con la cima del pozzo.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: la prima base si apre con una carta delle pile, scelta dal giocatore; la riserva dà carte solo alle basi.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; la carta che apre la prima base si sceglie con le 9 pile già distribuite.\n"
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
                "nome": "riserva",
                "tipo": "pila",
                "etichetta": "Riserva"
            },
            {
                "nome": "tableau",
                "tipo": "colonne",
                "etichetta": "Tableau",
                "n": 9
            },
            {
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 8,
                "sistemate": True
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Queen_of_Italy_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class QueenOfItalyWiz:
    """Logica di una singola partita a S_Queen_of_Italy_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.riserva: list = []  # pila singola
        self.tableau: list = [[] for _ in range(9)]  # 9 pile
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # riserva: n_carte (11)
        self.riserva.extend(_carte[_pos:_pos + 11])
        _pos += 11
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
                    "type": "s_queen_of_italy_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "riserva": list(getattr(self, "riserva", [])),
                        "tableau": [list(c) for c in getattr(self, "tableau", [])],
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_da_tallone    cima(zona)(tallone) -> ogni_pila(zona)(tableau)  SE zona_vuota  EFF obbligatoria
    # MOSSA riempi_da_pozzo      pozzo(pozzo) -> ogni_pila(zona)(tableau)  SE zona_vuota  EFF obbligatoria
    # MOSSA prima_base           ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi)  SE valore_delle_basi  EFF nessuno
    # MOSSA tableau_base         ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale,colori_alterni,giro,massimo:13  EFF nessuno
    # MOSSA riserva_base         cima(zona)(riserva) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale,colori_alterni,giro,massimo:13  EFF nessuno
    # MOSSA riserva_apre         cima(zona)(riserva) -> ogni_pila(zona)(basi)  SE valore_basi_avviate  EFF nessuno
    # MOSSA pozzo_base           pozzo(pozzo) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale,colori_alterni,giro,massimo:13  EFF nessuno
    # MOSSA pozzo_apre           pozzo(pozzo) -> ogni_pila(zona)(basi)  SE valore_basi_avviate  EFF nessuno
    # MOSSA tableau_tableau      ogni_pila(zona)(tableau) -> ogni_pila(zona)(tableau)  SE costruzione  PAR scende,colori_alterni  EFF nessuno
    # MOSSA pozzo_tableau        pozzo(pozzo) -> ogni_pila(zona)(tableau)  SE costruzione  PAR scende,colori_alterni  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF nessuno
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

    def _mosse_riempi_da_tallone(self, stato) -> list:
        """Mosse legali: riempi_da_tallone - cima(zona)(tallone) -> ogni_pila(zona)(tableau) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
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
        self.tableau[_i_a].extend(_carte)
        return stato

    def _mosse_riempi_da_pozzo(self, stato) -> list:
        """Mosse legali: riempi_da_pozzo - pozzo(pozzo) -> ogni_pila(zona)(tableau) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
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
        self.tableau[_i_a].extend(_carte)
        return stato

    def _mosse_prima_base(self, stato) -> list:
        """Mosse legali: prima_base - ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi) se valore_delle_basi"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p):
                    mosse.append(('prima_base', _i_da, _k, _i_a))
        return mosse

    def _applica_prima_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_base(self, stato) -> list:
        """Mosse legali: tableau_base - ogni_pila(zona)(tableau) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) != (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('tableau_base', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base(self, stato) -> list:
        """Mosse legali: riserva_base - cima(zona)(riserva) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) != (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('riserva_base', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_apre(self, stato) -> list:
        """Mosse legali: riserva_apre - cima(zona)(riserva) -> ogni_pila(zona)(basi) se valore_basi_avviate"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p) and any(self.basi):
                    mosse.append(('riserva_apre', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_apre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) != (_a_carta[1] in ('c', 'q')) and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1 and len(_pila_a) < 13:
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_apre(self, stato) -> list:
        """Mosse legali: pozzo_apre - pozzo(pozzo) -> ogni_pila(zona)(basi) se valore_basi_avviate"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p) and any(self.basi):
                    mosse.append(('pozzo_apre', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_apre(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_tableau_tableau(self, stato) -> list:
        """Mosse legali: tableau_tableau - ogni_pila(zona)(tableau) -> ogni_pila(zona)(tableau) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tableau) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) != (_a_carta[1] in ('c', 'q')) and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('tableau_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_tableau_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tableau[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tableau[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_tableau(self, stato) -> list:
        """Mosse legali: pozzo_tableau - pozzo(pozzo) -> ogni_pila(zona)(tableau) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tableau))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (_da_carta[1] in ('c', 'q')) != (_a_carta[1] in ('c', 'q')) and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('pozzo_tableau', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_tableau(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tableau[_i_a].extend(_carte)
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
        _obbligate = self._mosse_riempi_da_tallone(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_riempi_da_pozzo(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_prima_base(stato)
        mosse += self._mosse_tableau_base(stato)
        mosse += self._mosse_riserva_base(stato)
        mosse += self._mosse_riserva_apre(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_pozzo_apre(stato)
        mosse += self._mosse_tableau_tableau(stato)
        mosse += self._mosse_pozzo_tableau(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_da_tallone':
            stato = self._applica_riempi_da_tallone(stato, mossa)
        elif tipo == 'riempi_da_pozzo':
            stato = self._applica_riempi_da_pozzo(stato, mossa)
        elif tipo == 'prima_base':
            stato = self._applica_prima_base(stato, mossa)
        elif tipo == 'tableau_base':
            stato = self._applica_tableau_base(stato, mossa)
        elif tipo == 'riserva_base':
            stato = self._applica_riserva_base(stato, mossa)
        elif tipo == 'riserva_apre':
            stato = self._applica_riserva_apre(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'pozzo_apre':
            stato = self._applica_pozzo_apre(stato, mossa)
        elif tipo == 'tableau_tableau':
            stato = self._applica_tableau_tableau(stato, mossa)
        elif tipo == 'pozzo_tableau':
            stato = self._applica_pozzo_tableau(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'riserva': list(self.riserva),
            'tableau': [list(_p) for _p in self.tableau],
            'basi': [list(_p) for _p in self.basi],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.riserva = list(salvato['riserva'])
        self.tableau = [list(_p) for _p in salvato['tableau']]
        self.basi = [list(_p) for _p in salvato['basi']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(self.riserva), tuple(map(tuple, self.tableau)), tuple(map(tuple, self.basi)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pozzo,riserva,tableau)."""
        return len(self.tallone) + len(self.pozzo) + len(self.riserva) + sum(len(_p) for _p in self.tableau)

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
        for p, c in ((p, 0) for p in self.tableau):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and (_su[1] in ('c', 'q')) != (_sotto[1] in ('c', 'q')) and self._rango(_sotto) - self._rango(_su) == 1:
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

    engine = GameEngine(game_class=QueenOfItalyWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Queen_of_Italy_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 337
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.64), max(_sc, 0.68)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((50 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(64 * _sc)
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

    # ── riserva (pila) ──
    _riserva_x0 = margin_x + int((12 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((118 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(40 * _sc), int(64 * _sc)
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

    # ── tableau (colonne) ──
    _tableau_x0 = margin_x + int((56 - BB_X) * _sx)
    _tableau_y0 = margin_y + int((118 - BB_Y) * _sy)
    _tableau_w, _tableau_h = int(251 * _sc), int(231 * _sc)
    _tableau_dx, _tableau_dy = max(_tableau_w // 9, CARD_W + 4), 0
    _tableau_nc, _tableau_dr = 9, 0   # una sola fila
    tableau_raw = data.get("tableau", [])
    _tableau_lst = tableau_raw if isinstance(tableau_raw, list) else []
    _tableau_cop = data.get("tableau_coperte", [0] * len(_tableau_lst))
    _tableau_sot = data.get("tableau_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(9):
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

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((94 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(213 * _sc), int(64 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 8, CARD_W + 4), 0
    _basi_nc, _basi_dr = 8, 0   # una sola fila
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si utilizzano 8 basi, una per ciascuna combinazione di seme e mazzo: la pagina non specifica esplicitamente il numero delle basi.", "Il tableau viene rappresentato con 9 pile, corrispondenti alle 4 carte iniziali e alle 5 aggiunte successivamente.", "La strategia è impostata su lookahead_regole perché il giocatore può scegliere tra diverse mosse sul tableau e diverse basi.", "La sconfitta è rappresentata con nessuna_mossa, come approssimazione della condizione descritta nella pagina.", "La carta che avvia la prima base si sceglie tra quelle scoperte del tableau, con tutte le 9 già distribuite."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 9 pile da una carta (9 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: riserva di 11 carte; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila, la cima della riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 8, in salita a colori alterni fino a 13 carte, dal valore della prima carta portata su una base; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa a colori alterni.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone o, se è finito, con la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: la prima base si apre con una carta delle pile, scelta dal giocatore; la riserva dà carte solo alle basi.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la carta che apre la prima base si sceglie con le 9 pile già distribuite.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 9 pile da una carta (9 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: riserva di 11 carte; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila, la cima della riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 8, in salita a colori alterni fino a 13 carte, dal valore della prima carta portata su una base; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa a colori alterni.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone o, se è finito, con la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: la prima base si apre con una carta delle pile, scelta dal giocatore; la riserva dà carte solo alle basi.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la carta che apre la prima base si sceglie con le 9 pile già distribuite.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Queen_of_Italy", "regole_non_esprimibili": [], "titolo": "Queen of Italy (Terrace)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Il tableau viene rappresentato con 9 pile, corrispondenti alle 4 carte iniziali e alle 5 aggiunte successivamente.", "La sconfitta è rappresentata con nessuna_mossa, come approssimazione della condizione descritta nella pagina.", "La strategia è impostata su lookahead_regole perché il giocatore può scegliere tra diverse mosse sul tableau e diverse basi.", "Si utilizzano 8 basi, una per ciascuna combinazione di seme e mazzo: la pagina non specifica esplicitamente il numero delle basi."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 50, "y": 12}, {"h": 64, "label": "Riserva", "nome": "riserva", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 118}, {"h": 231, "label": "Tableau", "nome": "tableau", "props": {"n": 9, "tipo_zona": "colonne"}, "tipo": "riga", "w": 251, "x": 56, "y": 118}, {"h": 64, "label": "Basi", "nome": "basi", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 213, "x": 94, "y": 12}], "distrib": [{"carte": 11, "coperte": "nessuna", "schema": "n_carte", "zona": "riserva"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tableau"}, {"carte": 84, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 9 pile da una carta (9 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: riserva di 11 carte; pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila, la cima della riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 8, in salita a colori alterni fino a 13 carte, dal valore della prima carta portata su una base; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa a colori alterni.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone o, se è finito, con la cima del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: la prima base si apre con una carta delle pile, scelta dal giocatore; la riserva dà carte solo alle basi.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; la carta che apre la prima base si sceglie con le 9 pile già distribuite.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Queen_of_Italy_wiz", "risultato": "carte_in(tallone,pozzo,riserva,tableau)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi_da_tallone", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "obbligatoria", "nome": "riempi_da_pozzo", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "valore_delle_basi", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "prima_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_base", "op": "", "param": "sale,colori_alterni,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base", "op": "", "param": "sale,colori_alterni,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "valore_basi_avviate", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_apre", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "", "param": "sale,colori_alterni,giro,massimo:13"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "valore_basi_avviate", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_apre", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tableau", "effetto": "nessuno", "nome": "tableau_tableau", "op": "", "param": "scende,colori_alterni"}, {"a": "ogni_pila(zona)", "a_zona": "tableau", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_tableau", "op": "", "param": "scende,colori_alterni"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Riserva", "nome": "riserva", "tipo": "pila"}, {"etichetta": "Tableau", "n": 9, "nome": "tableau", "tipo": "colonne"}, {"etichetta": "Basi", "n": 8, "nome": "basi", "sistemate": true, "tipo": "griglia"}]}
