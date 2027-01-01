from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Pharaoh_s_Grave_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 basi a piramide: il Re di cuori in punta, poi due Re di picche, due Re di quadri e, in fondo, l'Asso di cuori fra due Re di fiori.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 96 carte coperte.\n"
        "- Altre zone: pozzo e 8 celle libere, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima del pozzo, le carte delle celle e la cima delle basi.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: l'Asso di cuori in salita fino al Re, i 7 Re in discesa fino all'Asso, per seme; la cima di una base può passare su un'altra dello stesso seme.\n"
        "- Spostamenti: la cima del pozzo va in una cella vuota; le celle danno carte solo alle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una cella vuota va qualsiasi carta, solo dal pozzo.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: le celle libere sono 8, numero scelto dal programma.\n"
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
                "nome": "basi_re",
                "tipo": "griglia",
                "etichetta": "Basi dal Re",
                "n": 7,
                "disposizione": "celle:1,0;0.5,1;1.5,1;0.5,2;1.5,2;0,3;2,3",
                "sistemate": True
            },
            {
                "nome": "base_cuore",
                "tipo": "pila",
                "etichetta": "Base dell'Asso di cuori",
                "disposizione": "celle:1,3",
                "sistemate": True
            },
            {
                "nome": "celle",
                "tipo": "griglia",
                "etichetta": "Celle libere",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Pharaoh_s_Grave_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class PharaohSGraveWiz:
    """Logica di una singola partita a S_Pharaoh_s_Grave_wiz."""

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
        self.basi_re: list = [[] for _ in range(7)]  # 7 pile
        self.base_cuore: list = []  # pila singola
        self.celle: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_re: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('K', 'c', False), ('K', 'p', False), ('K', 'p', False), ('K', 'q', False), ('K', 'q', False), ('K', 'f', False), ('K', 'f', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.basi_re[_i % len(self.basi_re)].append(_c)
        # base_cuore: scelte (1)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('1', 'c', False)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        self.base_cuore.extend(_scelte)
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
                    "type": "s_pharaoh_s_grave_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi_re": [list(c) for c in getattr(self, "basi_re", [])],
                        "base_cuore": list(getattr(self, "base_cuore", [])),
                        "celle": [list(c) for c in getattr(self, "celle", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA pozzo_base_re        pozzo(pozzo) -> ogni_pila(zona)(basi_re)  SE scende_stesso_seme  EFF nessuno
    # MOSSA pozzo_base_cuore     pozzo(pozzo) -> cima(zona)(base_cuore)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA cella_base_re        ogni_pila(zona)(celle) -> ogni_pila(zona)(basi_re)  SE scende_stesso_seme  EFF nessuno
    # MOSSA cella_base_cuore     ogni_pila(zona)(celle) -> cima(zona)(base_cuore)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA base_base            ogni_pila(zona)(basi_re) -> ogni_pila(zona)(basi_re)  SE scende_stesso_seme  EFF nessuno
    # MOSSA cuore_base_re        cima(zona)(base_cuore) -> ogni_pila(zona)(basi_re)  SE scende_stesso_seme e non_carta_di_partenza  EFF nessuno
    # MOSSA base_re_cuore        ogni_pila(zona)(basi_re) -> cima(zona)(base_cuore)  SE stesso_seme_sale e non_carta_di_partenza  EFF nessuno
    # MOSSA pozzo_cella          pozzo(pozzo) -> ogni_pila(zona)(celle)  SE zona_vuota  EFF nessuno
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

    def _mosse_pozzo_base_re(self, stato) -> list:
        """Mosse legali: pozzo_base_re - pozzo(pozzo) -> ogni_pila(zona)(basi_re) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_re))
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

    def _mosse_pozzo_base_cuore(self, stato) -> list:
        """Mosse legali: pozzo_base_cuore - pozzo(pozzo) -> cima(zona)(base_cuore) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base_cuore)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pozzo_base_cuore', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base_cuore(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base_cuore.extend(_carte)
        return stato

    def _mosse_cella_base_re(self, stato) -> list:
        """Mosse legali: cella_base_re - ogni_pila(zona)(celle) -> ogni_pila(zona)(basi_re) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_re))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('cella_base_re', _i_da, _k, _i_a))
        return mosse

    def _applica_cella_base_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _mosse_cella_base_cuore(self, stato) -> list:
        """Mosse legali: cella_base_cuore - ogni_pila(zona)(celle) -> cima(zona)(base_cuore) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base_cuore)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('cella_base_cuore', _i_da, _k, _i_a))
        return mosse

    def _applica_cella_base_cuore(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base_cuore.extend(_carte)
        return stato

    def _mosse_base_base(self, stato) -> list:
        """Mosse legali: base_base - ogni_pila(zona)(basi_re) -> ogni_pila(zona)(basi_re) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.basi_re) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_re))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('base_base', _i_da, _k, _i_a))
        return mosse

    def _applica_base_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_re[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _mosse_cuore_base_re(self, stato) -> list:
        """Mosse legali: cuore_base_re - cima(zona)(base_cuore) -> ogni_pila(zona)(basi_re) se scende_stesso_seme e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(None, self.base_cuore, 1)] if self.base_cuore else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_re))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) and (len(_pila_da) > 1):
                    mosse.append(('cuore_base_re', _i_da, _k, _i_a))
        return mosse

    def _applica_cuore_base_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.base_cuore
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_re[_i_a].extend(_carte)
        return stato

    def _mosse_base_re_cuore(self, stato) -> list:
        """Mosse legali: base_re_cuore - ogni_pila(zona)(basi_re) -> cima(zona)(base_cuore) se stesso_seme_sale e non_carta_di_partenza"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.basi_re) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.base_cuore)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) and (len(_pila_da) > 1):
                    mosse.append(('base_re_cuore', _i_da, _k, _i_a))
        return mosse

    def _applica_base_re_cuore(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.basi_re[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base_cuore.extend(_carte)
        return stato

    def _mosse_pozzo_cella(self, stato) -> list:
        """Mosse legali: pozzo_cella - pozzo(pozzo) -> ogni_pila(zona)(celle) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.celle))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pozzo_cella', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_cella(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.celle[_i_a].extend(_carte)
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
        mosse += self._mosse_pozzo_base_re(stato)
        mosse += self._mosse_pozzo_base_cuore(stato)
        mosse += self._mosse_cella_base_re(stato)
        mosse += self._mosse_cella_base_cuore(stato)
        mosse += self._mosse_base_base(stato)
        mosse += self._mosse_cuore_base_re(stato)
        mosse += self._mosse_base_re_cuore(stato)
        mosse += self._mosse_pozzo_cella(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'pozzo_base_re':
            stato = self._applica_pozzo_base_re(stato, mossa)
        elif tipo == 'pozzo_base_cuore':
            stato = self._applica_pozzo_base_cuore(stato, mossa)
        elif tipo == 'cella_base_re':
            stato = self._applica_cella_base_re(stato, mossa)
        elif tipo == 'cella_base_cuore':
            stato = self._applica_cella_base_cuore(stato, mossa)
        elif tipo == 'base_base':
            stato = self._applica_base_base(stato, mossa)
        elif tipo == 'cuore_base_re':
            stato = self._applica_cuore_base_re(stato, mossa)
        elif tipo == 'base_re_cuore':
            stato = self._applica_base_re_cuore(stato, mossa)
        elif tipo == 'pozzo_cella':
            stato = self._applica_pozzo_cella(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi_re': [list(_p) for _p in self.basi_re],
            'base_cuore': list(self.base_cuore),
            'celle': [list(_p) for _p in self.celle],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi_re = [list(_p) for _p in salvato['basi_re']]
        self.base_cuore = list(salvato['base_cuore'])
        self.celle = [list(_p) for _p in salvato['celle']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.basi_re)), tuple(self.base_cuore), tuple(map(tuple, self.celle)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_re) + len(self.base_cuore))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pozzo,celle)."""
        return len(self.tallone) + len(self.pozzo) + sum(len(_p) for _p in self.celle)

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
        for p, c in ((p, 0) for p in self.basi_re):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) == self._rango(_sotto) - 1:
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

    engine = GameEngine(game_class=PharaohSGraveWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Pharaoh_s_Grave_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.97), max(_sc, 0.92)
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

    # ── basi_re (griglia) ──
    _basi_re_x0 = margin_x + int((86 - BB_X) * _sx)
    _basi_re_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_re_w, _basi_re_h = int(148 * _sc), int(284 * _sc)
    _basi_re_dx, _basi_re_dy = max(_basi_re_w // 7, CARD_W + 4), 0
    _basi_re_nc, _basi_re_dr = 7, 0   # una sola fila
    basi_re_raw = data.get("basi_re", [])
    _basi_re_lst = basi_re_raw if isinstance(basi_re_raw, list) else []
    _basi_re_cop = data.get("basi_re_coperte", [0] * len(_basi_re_lst))
    for _ci, (_x, _y) in enumerate([(1.0, 0.0), (0.5, 1.0), (1.5, 1.0), (0.5, 2.0), (1.5, 2.0), (0.0, 3.0), (2.0, 3.0)]):
        _pila = _basi_re_lst[_ci] if _ci < len(_basi_re_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _basi_re_cop[_ci] if isinstance(_basi_re_cop, list) and _ci < len(_basi_re_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _basi_re_x0 + int(_x * (CARD_W + GAP_X)),
            "y":          _basi_re_y0 + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── base_cuore (pila) ──
    _base_cuore_x0 = margin_x + int((145 - BB_X) * _sx)
    _base_cuore_y0 = margin_y + int((225 - BB_Y) * _sy)
    _base_cuore_w, _base_cuore_h = int(40 * _sc), int(64 * _sc)
    _base_cuore_dx, _base_cuore_dy = max(_base_cuore_w // 5, CARD_W + 4), 0
    _base_cuore_nc, _base_cuore_dr = 5, 0   # una sola fila
    base_cuore_raw = data.get("base_cuore", [])
    _base_cuore_lst = [list(base_cuore_raw or [])]
    _base_cuore_cop = data.get("base_cuore_coperte", [0] * len(_base_cuore_lst))
    for _ci, (_x, _y) in enumerate([(1.0, 3.0)]):
        _pila = _base_cuore_lst[_ci] if _ci < len(_base_cuore_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _base_cuore_cop[_ci] if isinstance(_base_cuore_cop, list) and _ci < len(_base_cuore_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          margin_x + int((86 - BB_X) * _sx) + int(_x * (CARD_W + GAP_X)),
            "y":          margin_y + int((12 - BB_Y) * _sy) + int(_y * (CARD_H + 4)),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── celle (griglia) ──
    _celle_x0 = margin_x + int((12 - BB_X) * _sx)
    _celle_y0 = margin_y + int((303 - BB_Y) * _sy)
    _celle_w, _celle_h = int(296 * _sc), int(64 * _sc)
    _celle_dx, _celle_dy = max(_celle_w // 8, CARD_W + 4), 0
    _celle_nc, _celle_dr = 8, 0   # una sola fila
    celle_raw = data.get("celle", [])
    _celle_lst = celle_raw if isinstance(celle_raw, list) else []
    for _ci in range(8):
        _col = _celle_lst[_ci] if _ci < len(_celle_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _celle_x0 + (_ci % _celle_nc) * _celle_dx,
            "y":          _celle_y0 + (_ci // _celle_nc) * _celle_dr + _ci * _celle_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Il numero di celle libere non è indicato nella pagina (compare solo in un'immagine non disponibile): se ne usano 8, scelta arbitraria da verificare.", "Disposizione delle 8 basi a piramide: 1 (K♥), 2 (K♠), 2 (K♦) e 3 (K♣, A♥, K♣) carte per fila; la pagina indica le file ma non il numero esatto di posti.", "La base dell'A♥ sale dall'Asso al Re e le altre scendono dal Re all'Asso: lo si ricava dalle carte di partenza e dalla descrizione del gioco finito.", "La pagina dice che a inizio partita Re e A♥ vanno scambiati al posto giusto, e che si possono prendere Re dal tallone: qui i 7 Re sono già sulle basi all'inizio.", "L'ordine dei semi del mazzo (quadri, fiori, picche, cuori) serve a ottenere sulle 7 basi un solo K♥ e due Re per ciascuno degli altri semi.", "L'A♥ non viene distribuito: la sua base parte vuota e si riempie durante il gioco.", "Il tallone si scorre una sola volta: la pagina non parla di riutilizzare il pozzo."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 basi a piramide: il Re di cuori in punta, poi due Re di picche, due Re di quadri e, in fondo, l'Asso di cuori fra due Re di fiori.\n- Carte coperte: nessuna.\n- Tallone: 96 carte coperte.\n- Altre zone: pozzo e 8 celle libere, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo, le carte delle celle e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: l'Asso di cuori in salita fino al Re, i 7 Re in discesa fino all'Asso, per seme; la cima di una base può passare su un'altra dello stesso seme.\n- Spostamenti: la cima del pozzo va in una cella vuota; le celle danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una cella vuota va qualsiasi carta, solo dal pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le celle libere sono 8, numero scelto dal programma.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 basi a piramide: il Re di cuori in punta, poi due Re di picche, due Re di quadri e, in fondo, l'Asso di cuori fra due Re di fiori.\n- Carte coperte: nessuna.\n- Tallone: 96 carte coperte.\n- Altre zone: pozzo e 8 celle libere, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo, le carte delle celle e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: l'Asso di cuori in salita fino al Re, i 7 Re in discesa fino all'Asso, per seme; la cima di una base può passare su un'altra dello stesso seme.\n- Spostamenti: la cima del pozzo va in una cella vuota; le celle danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una cella vuota va qualsiasi carta, solo dal pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le celle libere sono 8, numero scelto dal programma.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Pharaoh%27s_Grave", "regole_non_esprimibili": [], "titolo": "Pharaoh's Grave (La tomba del faraone)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il tallone si scorre una sola volta: la pagina non parla di riutilizzare il pozzo.", "modifiche": [["m", "pesca", {"effetto": "ricicla_tallone"}]], "frasi": [["Il tallone si scorre una sola volta: la pagina non parla di riutilizzare il pozzo.", "Risposta «No»: il pozzo si ribalta una volta."]]}], "note": ["L'ordine dei semi del mazzo (quadri, fiori, picche, cuori) serve a ottenere sulle 7 basi un solo K♥ e due Re per ciascuno degli altri semi.", "La base dell'A♥ sale dall'Asso al Re e le altre scendono dal Re all'Asso: lo si ricava dalle carte di partenza e dalla descrizione del gioco finito."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 284, "label": "Basi dal Re", "nome": "basi_re", "props": {"disposizione": "celle:1,0;0.5,1;1.5,1;0.5,2;1.5,2;0,3;2,3", "n": 7, "tipo_zona": "griglia"}, "tipo": "riga", "w": 148, "x": 86, "y": 12}, {"h": 64, "label": "Base dell'Asso di cuori", "nome": "base_cuore", "props": {"disposizione": "celle:1,3", "tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 145, "y": 225}, {"h": 64, "label": "Celle libere", "nome": "celle", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 303}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "K:c,K:p,K:p,K:q,K:q,K:f,K:f", "schema": "scelte", "zona": "basi_re"}, {"carte": 1, "coperte": "nessuna", "scelte": "1:c", "schema": "scelte", "zona": "base_cuore"}, {"carte": 96, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 basi a piramide: il Re di cuori in punta, poi due Re di picche, due Re di quadri e, in fondo, l'Asso di cuori fra due Re di fiori.\n- Carte coperte: nessuna.\n- Tallone: 96 carte coperte.\n- Altre zone: pozzo e 8 celle libere, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo, le carte delle celle e la cima delle basi.\n- Eliminazioni: non applicabile.\n- Basi: l'Asso di cuori in salita fino al Re, i 7 Re in discesa fino all'Asso, per seme; la cima di una base può passare su un'altra dello stesso seme.\n- Spostamenti: la cima del pozzo va in una cella vuota; le celle danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una cella vuota va qualsiasi carta, solo dal pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le celle libere sono 8, numero scelto dal programma.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Pharaoh_s_Grave_wiz", "risultato": "carte_in(tallone,pozzo,celle)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_re", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "base_cuore", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base_cuore", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "cella_base_re", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "base_cuore", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "cella_base_cuore", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "basi_re", "effetto": "nessuno", "nome": "base_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_re", "condizione": "scende_stesso_seme", "condizione2": "non_carta_di_partenza", "da": "cima(zona)", "da_zona": "base_cuore", "effetto": "nessuno", "nome": "cuore_base_re", "op": "e", "param": ""}, {"a": "cima(zona)", "a_zona": "base_cuore", "condizione": "stesso_seme_sale", "condizione2": "non_carta_di_partenza", "da": "ogni_pila(zona)", "da_zona": "basi_re", "effetto": "nessuno", "nome": "base_re_cuore", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "celle", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_cella", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"disposizione": "celle:1,0;0.5,1;1.5,1;0.5,2;1.5,2;0,3;2,3", "etichetta": "Basi dal Re", "n": 7, "nome": "basi_re", "sistemate": true, "tipo": "griglia"}, {"disposizione": "celle:1,3", "etichetta": "Base dell'Asso di cuori", "nome": "base_cuore", "sistemate": true, "tipo": "pila"}, {"etichetta": "Celle libere", "n": 8, "nome": "celle", "tipo": "griglia"}]}
