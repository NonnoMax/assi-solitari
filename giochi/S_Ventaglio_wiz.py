from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Ventaglio_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 basi provvisorie con una carta ciascuna.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 75 carte coperte.\n"
        "- Altre zone: riserva di 12 carte; arco di 12 carte; 8 basi, una con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima della riserva, la carta libera dell'arco, la cima delle basi provvisorie e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dal valore di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle basi provvisorie in salita o in discesa, di qualsiasi seme, dall'arco, dal pozzo o da un'altra base provvisoria.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una base provvisoria vuota va una carta dell'arco o del pozzo.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: dell'arco è libera una carta sola; tolta quella, si libera la vicina.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: la riserva dà carte solo alle basi; si muove una carta alla volta.\n"
        "- Regole non applicate: non applicabile."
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
                "etichetta": "Tallone",
                "disposizione": "figura:4.83,4.30,0"
            },
            {
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo",
                "disposizione": "figura:6.50,4.30,0"
            },
            {
                "nome": "riserva",
                "tipo": "pila",
                "etichetta": "Riserva",
                "disposizione": "figura:-6.30,4.30,0"
            },
            {
                "nome": "arco",
                "tipo": "pila",
                "etichetta": "Arco (seconda riserva)",
                "disposizione": "figura:-6.28,-3.08,-29;-5.22,-3.55,-23;-4.12,-4.00,-18;-2.98,-4.33,-13;-1.80,-4.55,-8;-0.60,-4.65,-3;0.60,-4.65,3;1.77,-4.55,8;2.95,-4.35,13;4.10,-4.03,18;5.20,-3.58,23;6.30,-3.08,29"
            },
            {
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 8,
                "disposizione": "figura:-5.20,-1.15,-29;-4.12,0.78,-29;-1.50,-2.35,-8;-1.15,-0.20,-8;1.50,-2.35,8;1.20,-0.17,8;5.25,-1.15,29;4.22,0.75,29",
                "sistemate": True
            },
            {
                "nome": "provvisorie",
                "tipo": "colonne",
                "etichetta": "Basi provvisorie",
                "n": 4,
                "disposizione": "figura:-1.85,4.30,0;-0.60,4.30,0;0.68,4.30,0;1.98,4.30,0"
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
    "id": "analizzatore/S_Ventaglio_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class VentaglioWiz:
    """Logica di una singola partita a S_Ventaglio_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.riserva: list = []  # pila singola
        self.arco: list = []  # pila singola
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        self.provvisorie: list = [[] for _ in range(4)]  # 4 pile
        self.rimaste: int = 0  # contatore
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # arco: n_carte (12)
        self.arco.extend(_carte[_pos:_pos + 12])
        _pos += 12
        # basi: a_giro (1)
        for _i in range(1):  # una carta per pila, a giro
            self.basi[_i % len(self.basi)].append(_carte[_pos + _i])
        _pos += 1
        # provvisorie: per_pila (1)
        for _i in range(len(self.provvisorie)):
            self.provvisorie[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # riserva: n_carte (12)
        self.riserva.extend(_carte[_pos:_pos + 12])
        _pos += 12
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
                    "type": "s_ventaglio_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "riserva": list(getattr(self, "riserva", [])),
                        "arco": list(getattr(self, "arco", [])),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "provvisorie": [list(c) for c in getattr(self, "provvisorie", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riserva_base         cima(zona)(riserva) -> ogni_pila(zona)(basi)  SE costruzione o valore_delle_basi  PAR sale,stesso_seme,giro  EFF nessuno
    # MOSSA arco_base            cima(zona)(arco) -> ogni_pila(zona)(basi)  SE costruzione o valore_delle_basi  PAR sale,stesso_seme,giro  EFF nessuno
    # MOSSA provvisoria_base     ogni_pila(zona)(provvisorie) -> ogni_pila(zona)(basi)  SE costruzione o valore_delle_basi  PAR sale,stesso_seme,giro  EFF nessuno
    # MOSSA pozzo_base           pozzo(pozzo) -> ogni_pila(zona)(basi)  SE costruzione o valore_delle_basi  PAR sale,stesso_seme,giro  EFF nessuno
    # MOSSA arco_provvisoria     cima(zona)(arco) -> ogni_pila(zona)(provvisorie)  SE costruzione o zona_vuota  PAR su_o_giu  EFF nessuno
    # MOSSA pozzo_provvisoria    pozzo(pozzo) -> ogni_pila(zona)(provvisorie)  SE costruzione o zona_vuota  PAR su_o_giu  EFF nessuno
    # MOSSA tra_provvisorie      ogni_pila(zona)(provvisorie) -> ogni_pila(zona)(provvisorie)  SE costruzione  PAR su_o_giu  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone_n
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

    def _mosse_riserva_base(self, stato) -> list:
        """Mosse legali: riserva_base - cima(zona)(riserva) -> ogni_pila(zona)(basi) se costruzione o valore_delle_basi"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p)):
                    mosse.append(('riserva_base', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_arco_base(self, stato) -> list:
        """Mosse legali: arco_base - cima(zona)(arco) -> ogni_pila(zona)(basi) se costruzione o valore_delle_basi"""
        mosse = []
        _sorgenti = [(None, self.arco, 1)] if self.arco else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p)):
                    mosse.append(('arco_base', _i_da, _k, _i_a))
        return mosse

    def _applica_arco_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.arco
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_provvisoria_base(self, stato) -> list:
        """Mosse legali: provvisoria_base - ogni_pila(zona)(provvisorie) -> ogni_pila(zona)(basi) se costruzione o valore_delle_basi"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.provvisorie) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p)):
                    mosse.append(('provvisoria_base', _i_da, _k, _i_a))
        return mosse

    def _applica_provvisoria_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.provvisorie[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> ogni_pila(zona)(basi) se costruzione o valore_delle_basi"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1) or (_a_carta is None and all(_p[0][0] == _da_carta[0] for _p in self.basi if _p)):
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_arco_provvisoria(self, stato) -> list:
        """Mosse legali: arco_provvisoria - cima(zona)(arco) -> ogni_pila(zona)(provvisorie) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.arco, 1)] if self.arco else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.provvisorie))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) or (_a_carta is None):
                    mosse.append(('arco_provvisoria', _i_da, _k, _i_a))
        return mosse

    def _applica_arco_provvisoria(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.arco
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.provvisorie[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_provvisoria(self, stato) -> list:
        """Mosse legali: pozzo_provvisoria - pozzo(pozzo) -> ogni_pila(zona)(provvisorie) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.provvisorie))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) or (_a_carta is None):
                    mosse.append(('pozzo_provvisoria', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_provvisoria(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.provvisorie[_i_a].extend(_carte)
        return stato

    def _mosse_tra_provvisorie(self, stato) -> list:
        """Mosse legali: tra_provvisorie - ogni_pila(zona)(provvisorie) -> ogni_pila(zona)(provvisorie) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.provvisorie) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.provvisorie))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1:
                    mosse.append(('tra_provvisorie', _i_da, _k, _i_a))
        return mosse

    def _applica_tra_provvisorie(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.provvisorie[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.provvisorie[_i_a].extend(_carte)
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
        mosse += self._mosse_riserva_base(stato)
        mosse += self._mosse_arco_base(stato)
        mosse += self._mosse_provvisoria_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_arco_provvisoria(stato)
        mosse += self._mosse_pozzo_provvisoria(stato)
        mosse += self._mosse_tra_provvisorie(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riserva_base':
            stato = self._applica_riserva_base(stato, mossa)
        elif tipo == 'arco_base':
            stato = self._applica_arco_base(stato, mossa)
        elif tipo == 'provvisoria_base':
            stato = self._applica_provvisoria_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'arco_provvisoria':
            stato = self._applica_arco_provvisoria(stato, mossa)
        elif tipo == 'pozzo_provvisoria':
            stato = self._applica_pozzo_provvisoria(stato, mossa)
        elif tipo == 'tra_provvisorie':
            stato = self._applica_tra_provvisorie(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'riserva': list(self.riserva),
            'arco': list(self.arco),
            'basi': [list(_p) for _p in self.basi],
            'provvisorie': [list(_p) for _p in self.provvisorie],
            'rimaste': self.rimaste,
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.riserva = list(salvato['riserva'])
        self.arco = list(salvato['arco'])
        self.basi = [list(_p) for _p in salvato['basi']]
        self.provvisorie = [list(_p) for _p in salvato['provvisorie']]
        self.rimaste = salvato['rimaste']
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(self.riserva), tuple(self.arco), tuple(map(tuple, self.basi)), tuple(map(tuple, self.provvisorie)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() == 0) and not (not mosse_totali) and mosse_totali:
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
        for p, c in ((p, 0) for p in self.provvisorie):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and abs(self._rango(_su) - self._rango(_sotto)) == 1:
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
            if self._carte_rimaste() == 0:  # vittoria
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

    engine = GameEngine(game_class=VentaglioWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Ventaglio_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(296 * _sc), int(356 * _sc)
    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0
    _tallone_nc, _tallone_dr = 5, 0   # una sola fila
    tallone_raw = data.get("tallone", [])
    _tallone_lst = [list(tallone_raw or [])]
    _tallone_cop = data.get("tallone_coperte", [0] * len(_tallone_lst))
    _fig_x0 = margin_x + int((160.0 - BB_X) * _sx) - int(0.0100 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-5.3419 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(4.83, 4.3, 0.0)]):
        _pila = _tallone_lst[_ci] if _ci < len(_tallone_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _tallone_cop[_ci] if isinstance(_tallone_cop, list) and _ci < len(_tallone_cop) else 0
        _nc   = len(_pila)
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(296 * _sc), int(356 * _sc)
    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0
    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila
    pozzo_raw = data.get("pozzo", [])
    _pozzo_lst = [list(pozzo_raw or [])]
    _pozzo_cop = data.get("pozzo_coperte", [0] * len(_pozzo_lst))
    _fig_x0 = margin_x + int((160.0 - BB_X) * _sx) - int(0.0100 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-5.3419 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(6.5, 4.3, 0.0)]):
        _pila = _pozzo_lst[_ci] if _ci < len(_pozzo_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _pozzo_cop[_ci] if isinstance(_pozzo_cop, list) and _ci < len(_pozzo_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── riserva (pila) ──
    _riserva_x0 = margin_x + int((12 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(296 * _sc), int(356 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 5, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 5, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = [list(riserva_raw or [])]
    _riserva_cop = data.get("riserva_coperte", [0] * len(_riserva_lst))
    _fig_x0 = margin_x + int((160.0 - BB_X) * _sx) - int(0.0100 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-5.3419 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(-6.3, 4.3, 0.0)]):
        _pila = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _riserva_cop[_ci] if isinstance(_riserva_cop, list) and _ci < len(_riserva_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── arco (pila) ──
    _arco_x0 = margin_x + int((12 - BB_X) * _sx)
    _arco_y0 = margin_y + int((12 - BB_Y) * _sy)
    _arco_w, _arco_h = int(296 * _sc), int(356 * _sc)
    _arco_dx, _arco_dy = max(_arco_w // 5, CARD_W + 4), 0
    _arco_nc, _arco_dr = 5, 0   # una sola fila
    arco_raw = data.get("arco", [])
    _arco_lst = [list(arco_raw or [])]
    _arco_cop = data.get("arco_coperte", [0] * len(_arco_lst))
    _fig_x0 = margin_x + int((160.0 - BB_X) * _sx) - int(0.0100 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-5.3419 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(-6.28, -3.08, -29.0), (-5.22, -3.55, -23.0), (-4.12, -4.0, -18.0), (-2.98, -4.33, -13.0), (-1.8, -4.55, -8.0), (-0.6, -4.65, -3.0), (0.6, -4.65, 3.0), (1.77, -4.55, 8.0), (2.95, -4.35, 13.0), (4.1, -4.03, 18.0), (5.2, -3.58, 23.0), (6.3, -3.08, 29.0)]):
        _p = _arco_lst[0] if _arco_lst else []
        _pila = [_p[-1 - _ci]] if _ci < len(_p) else []
        _nc   = 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(296 * _sc), int(356 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 8, CARD_W + 4), 0
    _basi_nc, _basi_dr = 8, 0   # una sola fila
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    _basi_cop = data.get("basi_coperte", [0] * len(_basi_lst))
    _fig_x0 = margin_x + int((160.0 - BB_X) * _sx) - int(0.0100 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-5.3419 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(-5.2, -1.15, -29.0), (-4.12, 0.78, -29.0), (-1.5, -2.35, -8.0), (-1.15, -0.2, -8.0), (1.5, -2.35, 8.0), (1.2, -0.17, 8.0), (5.25, -1.15, 29.0), (4.22, 0.75, 29.0)]):
        _pila = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _basi_cop[_ci] if isinstance(_basi_cop, list) and _ci < len(_basi_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── provvisorie (colonne) ──
    _provvisorie_x0 = margin_x + int((12 - BB_X) * _sx)
    _provvisorie_y0 = margin_y + int((12 - BB_Y) * _sy)
    _provvisorie_w, _provvisorie_h = int(296 * _sc), int(356 * _sc)
    _provvisorie_dx, _provvisorie_dy = max(_provvisorie_w // 4, CARD_W + 4), 0
    _provvisorie_nc, _provvisorie_dr = 4, 0   # una sola fila
    provvisorie_raw = data.get("provvisorie", [])
    _provvisorie_lst = provvisorie_raw if isinstance(provvisorie_raw, list) else []
    _provvisorie_cop = data.get("provvisorie_coperte", [0] * len(_provvisorie_lst))
    _fig_x0 = margin_x + int((160.0 - BB_X) * _sx) - int(0.0100 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-5.3419 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(-1.85, 4.3, 0.0), (-0.6, 4.3, 0.0), (0.68, 4.3, 0.0), (1.98, 4.3, 0.0)]):
        _pila = _provvisorie_lst[_ci] if _ci < len(_provvisorie_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _provvisorie_cop[_ci] if isinstance(_provvisorie_cop, list) and _ci < len(_provvisorie_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })
        _primo = nodi.pop()
        for _j, _c in enumerate(_pila or [None]):
            nodi.append(dict(_primo, carta="##" if _c is not None and _j < _nc else _c,
                             y=_primo["y"] + 16 * _j, carte=0))

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((145 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((225 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(40 * _sc)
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
    nodi[-1]["x"] = margin_x + int((160.0 - BB_X) * _sx) + int(0.2382 * CARD_W) - 45
    nodi[-1]["y"] = margin_y + int((12 - BB_Y) * _sy) + int(7.7287 * CARD_W) - 40

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le basi sono 8 (due per seme): la pagina parla di «sette caselle» per le basi rimanenti oltre alla prima e di sequenze per seme; con due mazzi le basi uguali alla prima sono otto, due per seme.", "Le basi si aprono con una carta dello stesso valore della prima base (qualsiasi seme), poi salgono per seme a cerchio chiuso (dopo il Re l'Asso).", "L'arco di 12 carte è reso come una pila con la sola cima libera: la pagina dice che è libera solo la prima carta a sinistra, sistemata la quale si libera la seconda.", "La pagina non dice se una base provvisoria vuota si riempie: si assume che accetti la carta libera dell'arco o la cima del pozzo.", "Sulle basi provvisorie si sposta una carta alla volta, in pura successione numerica ascendente o discendente, senza badare al seme e senza passare dal Re all'Asso: la pagina dice «pura successione numerica» e non parla di giro.", "Le carte della riserva vanno solo sulle basi (come dice la pagina); le basi provvisorie le sfruttano solo la carta libera dell'arco e il pozzo.", "La pagina non dice se le carte in cima alle basi provvisorie possano andare sulle basi: si assume di sì, perché per le provvisorie la pagina prevede che un'altra carta di base trovata lì vada in una casella.", "Le tre smazzate corrispondono a due ribaltamenti del pozzo senza rimescolare (parametro n_round, predefinito 2).", "Sconfitta: nessuna mossa possibile (la pagina non la definisce).", "Posizione di tallone, pozzo, riserve e basi sul tavolo scelta a piacere: la figura 82 della pagina non è leggibile nel testo incollato."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 4 basi provvisorie con una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 75 carte coperte.\n- Altre zone: riserva di 12 carte; arco di 12 carte; 8 basi, una con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della riserva, la carta libera dell'arco, la cima delle basi provvisorie e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dal valore di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle basi provvisorie in salita o in discesa, di qualsiasi seme, dall'arco, dal pozzo o da un'altra base provvisoria.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una base provvisoria vuota va una carta dell'arco o del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: dell'arco è libera una carta sola; tolta quella, si libera la vicina.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la riserva dà carte solo alle basi; si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 4 basi provvisorie con una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 75 carte coperte.\n- Altre zone: riserva di 12 carte; arco di 12 carte; 8 basi, una con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della riserva, la carta libera dell'arco, la cima delle basi provvisorie e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dal valore di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle basi provvisorie in salita o in discesa, di qualsiasi seme, dall'arco, dal pozzo o da un'altra base provvisoria.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una base provvisoria vuota va una carta dell'arco o del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: dell'arco è libera una carta sola; tolta quella, si libera la vicina.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la riserva dà carte solo alle basi; si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Il Ventaglio", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La pagina non dice se una base provvisoria vuota si riempie: si assume che accetti la carta libera dell'arco o la cima del pozzo.", "modifiche": [["m", "arco_provvisoria", {"condizione": "costruzione", "op": "", "condizione2": ""}], ["m", "pozzo_provvisoria", {"condizione": "costruzione", "op": "", "condizione2": ""}]], "frasi": [["La pagina non dice se una base provvisoria vuota si riempie: si assume che accetti la carta libera dell'arco o la cima del pozzo.", "Risposta «No»: una base provvisoria vuota non si riempie."]]}, {"assunzione": "La pagina non dice se le carte in cima alle basi provvisorie possano andare sulle basi: si assume di sì, perché per le provvisorie la pagina prevede che un'altra carta di base trovata lì vada in una casella.", "modifiche": [["-m", "provvisoria_base"]], "frasi": [["La pagina non dice se le carte in cima alle basi provvisorie possano andare sulle basi: si assume di sì, perché per le provvisorie la pagina prevede che un'altra carta di base trovata lì vada in una casella.", "Risposta «No»: le carte delle basi provvisorie non possono andare sulle basi."]]}, {"assunzione": "Le tre smazzate corrispondono a due ribaltamenti del pozzo senza rimescolare (parametro n_round, predefinito 2).", "modifiche": [["p", "n_round", {"default": 1}]], "frasi": [["Le tre smazzate corrispondono a due ribaltamenti del pozzo senza rimescolare (parametro n_round, predefinito 2).", "Risposta «No»: un solo ribaltamento (due passaggi in tutto)."]]}], "note": ["Sconfitta: nessuna mossa possibile (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 356, "label": "Tallone", "nome": "tallone", "props": {"disposizione": "figura:4.83,4.30,0", "tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 296, "x": 12, "y": 12}, {"h": 356, "label": "Pozzo", "nome": "pozzo", "props": {"disposizione": "figura:6.50,4.30,0", "tipo_zona": "pila"}, "tipo": "pila", "w": 296, "x": 12, "y": 12}, {"h": 356, "label": "Riserva", "nome": "riserva", "props": {"disposizione": "figura:-6.30,4.30,0", "tipo_zona": "pila"}, "tipo": "pila", "w": 296, "x": 12, "y": 12}, {"h": 356, "label": "Arco (seconda riserva)", "nome": "arco", "props": {"disposizione": "figura:-6.28,-3.08,-29;-5.22,-3.55,-23;-4.12,-4.00,-18;-2.98,-4.33,-13;-1.80,-4.55,-8;-0.60,-4.65,-3;0.60,-4.65,3;1.77,-4.55,8;2.95,-4.35,13;4.10,-4.03,18;5.20,-3.58,23;6.30,-3.08,29", "tipo_zona": "pila"}, "tipo": "pila", "w": 296, "x": 12, "y": 12}, {"h": 356, "label": "Basi", "nome": "basi", "props": {"disposizione": "figura:-5.20,-1.15,-29;-4.12,0.78,-29;-1.50,-2.35,-8;-1.15,-0.20,-8;1.50,-2.35,8;1.20,-0.17,8;5.25,-1.15,29;4.22,0.75,29", "n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 12}, {"h": 356, "label": "Basi provvisorie", "nome": "provvisorie", "props": {"disposizione": "figura:-1.85,4.30,0;-0.60,4.30,0;0.68,4.30,0;1.98,4.30,0", "n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 12}, {"h": 40, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 145, "y": 225}], "distrib": [{"carte": 12, "coperte": "nessuna", "schema": "n_carte", "zona": "arco"}, {"carte": 1, "coperte": "nessuna", "schema": "a_giro", "zona": "basi"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "provvisorie"}, {"carte": 12, "coperte": "nessuna", "schema": "n_carte", "zona": "riserva"}, {"carte": 75, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti del pozzo (2).\n\n2. Preparazione del tavolo\n- Tavolo: 4 basi provvisorie con una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 75 carte coperte.\n- Altre zone: riserva di 12 carte; arco di 12 carte; 8 basi, una con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della riserva, la carta libera dell'arco, la cima delle basi provvisorie e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dal valore di partenza in salita; dopo il Re viene l'Asso; le carte non tornano indietro.\n- Spostamenti: sulle basi provvisorie in salita o in discesa, di qualsiasi seme, dall'arco, dal pozzo o da un'altra base provvisoria.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una base provvisoria vuota va una carta dell'arco o del pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ribaltamenti del pozzo» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: dell'arco è libera una carta sola; tolta quella, si libera la vicina.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la riserva dà carte solo alle basi; si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Ventaglio_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "valore_delle_basi", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base", "op": "o", "param": "sale,stesso_seme,giro"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "valore_delle_basi", "da": "cima(zona)", "da_zona": "arco", "effetto": "nessuno", "nome": "arco_base", "op": "o", "param": "sale,stesso_seme,giro"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "valore_delle_basi", "da": "ogni_pila(zona)", "da_zona": "provvisorie", "effetto": "nessuno", "nome": "provvisoria_base", "op": "o", "param": "sale,stesso_seme,giro"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "valore_delle_basi", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "o", "param": "sale,stesso_seme,giro"}, {"a": "ogni_pila(zona)", "a_zona": "provvisorie", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "arco", "effetto": "nessuno", "nome": "arco_provvisoria", "op": "o", "param": "su_o_giu"}, {"a": "ogni_pila(zona)", "a_zona": "provvisorie", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_provvisoria", "op": "o", "param": "su_o_giu"}, {"a": "ogni_pila(zona)", "a_zona": "provvisorie", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "provvisorie", "effetto": "nessuno", "nome": "tra_provvisorie", "op": "", "param": "su_o_giu"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ribaltamenti del pozzo", "max": 5, "min": 0, "tipo": "intero"}], "zone": [{"disposizione": "figura:4.83,4.30,0", "etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"disposizione": "figura:6.50,4.30,0", "etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"disposizione": "figura:-6.30,4.30,0", "etichetta": "Riserva", "nome": "riserva", "tipo": "pila"}, {"disposizione": "figura:-6.28,-3.08,-29;-5.22,-3.55,-23;-4.12,-4.00,-18;-2.98,-4.33,-13;-1.80,-4.55,-8;-0.60,-4.65,-3;0.60,-4.65,3;1.77,-4.55,8;2.95,-4.35,13;4.10,-4.03,18;5.20,-3.58,23;6.30,-3.08,29", "etichetta": "Arco (seconda riserva)", "nome": "arco", "tipo": "pila"}, {"disposizione": "figura:-5.20,-1.15,-29;-4.12,0.78,-29;-1.50,-2.35,-8;-1.15,-0.20,-8;1.50,-2.35,8;1.20,-0.17,8;5.25,-1.15,29;4.22,0.75,29", "etichetta": "Basi", "n": 8, "nome": "basi", "sistemate": true, "tipo": "griglia"}, {"disposizione": "figura:-1.85,4.30,0;-0.60,4.30,0;0.68,4.30,0;1.98,4.30,0", "etichetta": "Basi provvisorie", "n": 4, "nome": "provvisorie", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
