from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Spina_di_Pesce_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti, da 0 a 2 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 6 pacchetti da una carta.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 98 carte coperte.\n"
        "- Altre zone: 8 basi, 8 posti per le Donne e 8 per i Re, vuoti; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pacchetto e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 8, dall'Asso al Fante dello stesso seme.\n"
        "- Spostamenti: sui pacchetti in discesa, dello stesso seme.\n"
        "- Gruppi di carte: sequenze in discesa dello stesso seme, intere o in parte.\n"
        "- Posti vuoti: in un pacchetto vuoto va la cima del pozzo o una sequenza di un altro pacchetto.\n"
        "- Uso del tallone: si gira una carta alla volta sul pozzo.\n"
        "- Giri del tallone: due: il pozzo si ribalta una volta, senza mescolarlo.\n"
        "- Regole particolari: una Donna o un Re va nel suo posto solo accanto a una base cominciata con l'Asso del suo seme.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi e nei posti di Donne e Re.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non ancora sistemate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: la carta del tallone passa sempre dal pozzo; il pozzo si ribalta una volta, ma con l'opzione si può fare anche due volte.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ribaltamenti", "tipo": "intero", "min": 0, "max": 2, "default": 1},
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
                "nome": "pacchetti",
                "tipo": "colonne",
                "etichetta": "Sei pile",
                "n": 6
            },
            {
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi (Assi)",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "donne",
                "tipo": "griglia",
                "etichetta": "Donne",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "re",
                "tipo": "griglia",
                "etichetta": "Re",
                "n": 8,
                "sistemate": True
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
    "id": "analizzatore/S_Spina_di_Pesce_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SpinaDiPesceWiz:
    """Logica di una singola partita a S_Spina_di_Pesce_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=1, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        self.pacchetti: list = [[] for _ in range(6)]  # 6 pile
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        self.donne: list = [[] for _ in range(8)]  # 8 pile
        self.re: list = [[] for _ in range(8)]  # 8 pile
        self.rimaste: int = 0  # contatore
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # pacchetti: per_pila (1)
        for _i in range(len(self.pacchetti)):
            self.pacchetti[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_spina_di_pesce_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "pacchetti": [list(c) for c in getattr(self, "pacchetti", [])],
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "donne": [list(c) for c in getattr(self, "donne", [])],
                        "re": [list(c) for c in getattr(self, "re", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA base_da_pile         ogni_pila(zona)(pacchetti) -> ogni_pila(zona)(basi)  SE costruzione o asso_su_vuota  PAR sale,stesso_seme,fino:J  EFF nessuno
    # MOSSA donne_da_pile        ogni_pila(zona)(pacchetti) -> ogni_pila(zona)(donne)  SE valori_elenco e zona_vuota  PAR Q  EFF nessuno
    # MOSSA re_da_pile           ogni_pila(zona)(pacchetti) -> ogni_pila(zona)(re)  SE valori_elenco e zona_vuota  PAR K  EFF nessuno
    # MOSSA base_da_pozzo        pozzo(pozzo) -> ogni_pila(zona)(basi)  SE costruzione o asso_su_vuota  PAR sale,stesso_seme,fino:J  EFF nessuno
    # MOSSA donne_da_pozzo       pozzo(pozzo) -> ogni_pila(zona)(donne)  SE valori_elenco e zona_vuota  PAR Q  EFF nessuno
    # MOSSA re_da_pozzo          pozzo(pozzo) -> ogni_pila(zona)(re)  SE valori_elenco e zona_vuota  PAR K  EFF nessuno
    # MOSSA sequenza_tra_pile    sequenza(zona)(pacchetti) -> ogni_pila(zona)(pacchetti)  SE scende_stesso_seme o zona_vuota  PAR tutte  EFF nessuno
    # MOSSA pozzo_su_pile        pozzo(pozzo) -> ogni_pila(zona)(pacchetti)  SE scende_stesso_seme o zona_vuota  EFF nessuno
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

    def _mosse_base_da_pile(self, stato) -> list:
        """Mosse legali: base_da_pile - ogni_pila(zona)(pacchetti) -> ogni_pila(zona)(basi) se costruzione o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pacchetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _a_carta[0] != 'J') or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('base_da_pile', _i_da, _k, _i_a))
        return mosse

    def _applica_base_da_pile(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pacchetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_donne_da_pile(self, stato) -> list:
        """Mosse legali: donne_da_pile - ogni_pila(zona)(pacchetti) -> ogni_pila(zona)(donne) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pacchetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.donne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('Q',)) and (_a_carta is None):
                    mosse.append(('donne_da_pile', _i_da, _k, _i_a))
        return mosse

    def _applica_donne_da_pile(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pacchetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.donne[_i_a].extend(_carte)
        return stato

    def _ammesse_donne_da_pile(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (bool(self.donne[_m[3]]) or bool(self.basi[_m[3]]) and self.basi[_m[3]][0][1] == self.pacchetti[_m[1]][-_m[2]][1])]

    def _mosse_re_da_pile(self, stato) -> list:
        """Mosse legali: re_da_pile - ogni_pila(zona)(pacchetti) -> ogni_pila(zona)(re) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pacchetti) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.re))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('K',)) and (_a_carta is None):
                    mosse.append(('re_da_pile', _i_da, _k, _i_a))
        return mosse

    def _applica_re_da_pile(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pacchetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.re[_i_a].extend(_carte)
        return stato

    def _ammesse_re_da_pile(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (bool(self.re[_m[3]]) or bool(self.basi[_m[3]]) and self.basi[_m[3]][0][1] == self.pacchetti[_m[1]][-_m[2]][1])]

    def _mosse_base_da_pozzo(self, stato) -> list:
        """Mosse legali: base_da_pozzo - pozzo(pozzo) -> ogni_pila(zona)(basi) se costruzione o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 1 and _a_carta[0] != 'J') or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('base_da_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_base_da_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_donne_da_pozzo(self, stato) -> list:
        """Mosse legali: donne_da_pozzo - pozzo(pozzo) -> ogni_pila(zona)(donne) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.donne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('Q',)) and (_a_carta is None):
                    mosse.append(('donne_da_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_donne_da_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.donne[_i_a].extend(_carte)
        return stato

    def _ammesse_donne_da_pozzo(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (bool(self.donne[_m[3]]) or bool(self.basi[_m[3]]) and self.basi[_m[3]][0][1] == self.pozzo[-_m[2]][1])]

    def _mosse_re_da_pozzo(self, stato) -> list:
        """Mosse legali: re_da_pozzo - pozzo(pozzo) -> ogni_pila(zona)(re) se valori_elenco e zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.re))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('K',)) and (_a_carta is None):
                    mosse.append(('re_da_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_re_da_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.re[_i_a].extend(_carte)
        return stato

    def _ammesse_re_da_pozzo(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (bool(self.re[_m[3]]) or bool(self.basi[_m[3]]) and self.basi[_m[3]][0][1] == self.pozzo[-_m[2]][1])]

    def _ordinata_sequenza_tra_pile(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j + 1]) == self._rango(_s[_j]) - 1) for _j in range(len(_s) - 1))

    def _mosse_sequenza_tra_pile(self, stato) -> list:
        """Mosse legali: sequenza_tra_pile - sequenza(zona)(pacchetti) -> ogni_pila(zona)(pacchetti) se scende_stesso_seme o zona_vuota"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.pacchetti)
                     for _j in range(0, len(_p))
                     if self._ordinata_sequenza_tra_pile(_p[_j:])]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pacchetti))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('sequenza_tra_pile', _i_da, _k, _i_a))
        return mosse

    def _applica_sequenza_tra_pile(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pacchetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pacchetti[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su_pile(self, stato) -> list:
        """Mosse legali: pozzo_su_pile - pozzo(pozzo) -> ogni_pila(zona)(pacchetti) se scende_stesso_seme o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pacchetti))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('pozzo_su_pile', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su_pile(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pacchetti[_i_a].extend(_carte)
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
        mosse += self._mosse_base_da_pile(stato)
        mosse += self._ammesse_donne_da_pile(self._mosse_donne_da_pile(stato))
        mosse += self._ammesse_re_da_pile(self._mosse_re_da_pile(stato))
        mosse += self._mosse_base_da_pozzo(stato)
        mosse += self._ammesse_donne_da_pozzo(self._mosse_donne_da_pozzo(stato))
        mosse += self._ammesse_re_da_pozzo(self._mosse_re_da_pozzo(stato))
        mosse += self._mosse_sequenza_tra_pile(stato)
        mosse += self._mosse_pozzo_su_pile(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'base_da_pile':
            stato = self._applica_base_da_pile(stato, mossa)
        elif tipo == 'donne_da_pile':
            stato = self._applica_donne_da_pile(stato, mossa)
        elif tipo == 're_da_pile':
            stato = self._applica_re_da_pile(stato, mossa)
        elif tipo == 'base_da_pozzo':
            stato = self._applica_base_da_pozzo(stato, mossa)
        elif tipo == 'donne_da_pozzo':
            stato = self._applica_donne_da_pozzo(stato, mossa)
        elif tipo == 're_da_pozzo':
            stato = self._applica_re_da_pozzo(stato, mossa)
        elif tipo == 'sequenza_tra_pile':
            stato = self._applica_sequenza_tra_pile(stato, mossa)
        elif tipo == 'pozzo_su_pile':
            stato = self._applica_pozzo_su_pile(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'pacchetti': [list(_p) for _p in self.pacchetti],
            'basi': [list(_p) for _p in self.basi],
            'donne': [list(_p) for _p in self.donne],
            're': [list(_p) for _p in self.re],
            'rimaste': self.rimaste,
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.pacchetti = [list(_p) for _p in salvato['pacchetti']]
        self.basi = [list(_p) for _p in salvato['basi']]
        self.donne = [list(_p) for _p in salvato['donne']]
        self.re = [list(_p) for _p in salvato['re']]
        self.rimaste = salvato['rimaste']
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.pacchetti)), tuple(map(tuple, self.basi)), tuple(map(tuple, self.donne)), tuple(map(tuple, self.re)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi) + sum(len(p) for p in self.donne) + sum(len(p) for p in self.re))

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
        for p, c in ((p, 0) for p in self.pacchetti):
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

    engine = GameEngine(game_class=SpinaDiPesceWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Spina_di_Pesce_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 238, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.61), max(_sc, 0.68)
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

    # ── pacchetti (colonne) ──
    _pacchetti_x0 = margin_x + int((12 - BB_X) * _sx)
    _pacchetti_y0 = margin_y + int((118 - BB_Y) * _sy)
    _pacchetti_w, _pacchetti_h = int(118 * _sc), int(249 * _sc)
    _pacchetti_dx, _pacchetti_dy = max(_pacchetti_w // 6, CARD_W + 4), 0
    _pacchetti_nc, _pacchetti_dr = 6, 0   # una sola fila
    pacchetti_raw = data.get("pacchetti", [])
    _pacchetti_lst = pacchetti_raw if isinstance(pacchetti_raw, list) else []
    _pacchetti_cop = data.get("pacchetti_coperte", [0] * len(_pacchetti_lst))
    _pacchetti_sot = data.get("pacchetti_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(6):
        _col = _pacchetti_lst[_ci] if _ci < len(_pacchetti_lst) else []
        _nc  = _pacchetti_cop[_ci] if _ci < len(_pacchetti_cop) else 0
        _ns  = _pacchetti_sot[_ci] if _ci < len(_pacchetti_sot) else 0
        _x   = _pacchetti_x0 + (_ci % _pacchetti_nc) * _pacchetti_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _pacchetti_y0 + (_ci // _pacchetti_nc) * _pacchetti_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _pacchetti_y0 + (_ci // _pacchetti_nc) * _pacchetti_dr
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
    _basi_x0 = margin_x + int((174 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(40 * _sc), int(356 * _sc)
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

    # ── donne (griglia) ──
    _donne_x0 = margin_x + int((139 - BB_X) * _sx)
    _donne_y0 = margin_y + int((12 - BB_Y) * _sy)
    _donne_w, _donne_h = int(40 * _sc), int(356 * _sc)
    _donne_dx, _donne_dy = max(_donne_w // 8, CARD_W + 4), 0
    _donne_nc, _donne_dr = 8, 0   # una sola fila
    donne_raw = data.get("donne", [])
    _donne_lst = donne_raw if isinstance(donne_raw, list) else []
    for _ci in range(8):
        _col = _donne_lst[_ci] if _ci < len(_donne_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _donne_x0 + (_ci % _donne_nc) * _donne_dx,
            "y":          _donne_y0 + (_ci // _donne_nc) * _donne_dr + _ci * _donne_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── re (griglia) ──
    _re_x0 = margin_x + int((210 - BB_X) * _sx)
    _re_y0 = margin_y + int((12 - BB_Y) * _sy)
    _re_w, _re_h = int(40 * _sc), int(356 * _sc)
    _re_dx, _re_dy = max(_re_w // 8, CARD_W + 4), 0
    _re_nc, _re_dr = 8, 0   # una sola fila
    re_raw = data.get("re", [])
    _re_lst = re_raw if isinstance(re_raw, list) else []
    for _ci in range(8):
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((86 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La carta del tallone passa sempre dal pozzo.", "Il pozzo si ribalta una volta, ma con l'opzione si può fare anche due volte."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti, da 0 a 2 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 6 pacchetti da una carta.\n- Carte coperte: nessuna.\n- Tallone: 98 carte coperte.\n- Altre zone: 8 basi, 8 posti per le Donne e 8 per i Re, vuoti; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pacchetto e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 8, dall'Asso al Fante dello stesso seme.\n- Spostamenti: sui pacchetti in discesa, dello stesso seme.\n- Gruppi di carte: sequenze in discesa dello stesso seme, intere o in parte.\n- Posti vuoti: in un pacchetto vuoto va la cima del pozzo o una sequenza di un altro pacchetto.\n- Uso del tallone: si gira una carta alla volta sul pozzo.\n- Giri del tallone: due: il pozzo si ribalta una volta, senza mescolarlo.\n- Regole particolari: una Donna o un Re va nel suo posto solo accanto a una base cominciata con l'Asso del suo seme.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi e nei posti di Donne e Re.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non ancora sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la carta del tallone passa sempre dal pozzo; il pozzo si ribalta una volta, ma con l'opzione si può fare anche due volte.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti, da 0 a 2 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 6 pacchetti da una carta.\n- Carte coperte: nessuna.\n- Tallone: 98 carte coperte.\n- Altre zone: 8 basi, 8 posti per le Donne e 8 per i Re, vuoti; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pacchetto e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 8, dall'Asso al Fante dello stesso seme.\n- Spostamenti: sui pacchetti in discesa, dello stesso seme.\n- Gruppi di carte: sequenze in discesa dello stesso seme, intere o in parte.\n- Posti vuoti: in un pacchetto vuoto va la cima del pozzo o una sequenza di un altro pacchetto.\n- Uso del tallone: si gira una carta alla volta sul pozzo.\n- Giri del tallone: due: il pozzo si ribalta una volta, senza mescolarlo.\n- Regole particolari: una Donna o un Re va nel suo posto solo accanto a una base cominciata con l'Asso del suo seme.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi e nei posti di Donne e Re.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non ancora sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la carta del tallone passa sempre dal pozzo; il pozzo si ribalta una volta, ma con l'opzione si può fare anche due volte.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Spina di Pesce", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il pozzo si ribalta una volta, ma con l'opzione si può fare anche due volte.", "modifiche": [["p", "n_round", {"default": 2}]], "frasi": [["Il pozzo si ribalta una volta, ma con l'opzione si può fare anche due volte.", "Risposta «No»: il pozzo si ribalta due volte."]]}], "note": ["La carta del tallone passa sempre dal pozzo."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 249, "label": "Sei pile", "nome": "pacchetti", "props": {"n": 3, "tipo_zona": "colonne"}, "tipo": "riga", "w": 118, "x": 12, "y": 118}, {"h": 356, "label": "Basi (Assi)", "nome": "basi", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "colonna", "w": 40, "x": 174, "y": 12}, {"h": 356, "label": "Donne", "nome": "donne", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "colonna", "w": 40, "x": 139, "y": 12}, {"h": 356, "label": "Re", "nome": "re", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "colonna", "w": 40, "x": 210, "y": 12}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 86, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "pacchetti"}, {"carte": 98, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Ribaltamenti, da 0 a 2 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 6 pacchetti da una carta.\n- Carte coperte: nessuna.\n- Tallone: 98 carte coperte.\n- Altre zone: 8 basi, 8 posti per le Donne e 8 per i Re, vuoti; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pacchetto e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 8, dall'Asso al Fante dello stesso seme.\n- Spostamenti: sui pacchetti in discesa, dello stesso seme.\n- Gruppi di carte: sequenze in discesa dello stesso seme, intere o in parte.\n- Posti vuoti: in un pacchetto vuoto va la cima del pozzo o una sequenza di un altro pacchetto.\n- Uso del tallone: si gira una carta alla volta sul pozzo.\n- Giri del tallone: due: il pozzo si ribalta una volta, senza mescolarlo.\n- Regole particolari: una Donna o un Re va nel suo posto solo accanto a una base cominciata con l'Asso del suo seme.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi e nei posti di Donne e Re.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non ancora sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la carta del tallone passa sempre dal pozzo; il pozzo si ribalta una volta, ma con l'opzione si può fare anche due volte.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Spina_di_Pesce_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "pacchetti", "effetto": "nessuno", "nome": "base_da_pile", "op": "o", "param": "sale,stesso_seme,fino:J"}, {"a": "ogni_pila(zona)", "a_zona": "donne", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "pacchetti", "effetto": "nessuno", "nome": "donne_da_pile", "op": "e", "param": "Q | legata:basi=seme"}, {"a": "ogni_pila(zona)", "a_zona": "re", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "pacchetti", "effetto": "nessuno", "nome": "re_da_pile", "op": "e", "param": "K | legata:basi=seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "asso_su_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "base_da_pozzo", "op": "o", "param": "sale,stesso_seme,fino:J"}, {"a": "ogni_pila(zona)", "a_zona": "donne", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "donne_da_pozzo", "op": "e", "param": "Q | legata:basi=seme"}, {"a": "ogni_pila(zona)", "a_zona": "re", "condizione": "valori_elenco", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "re_da_pozzo", "op": "e", "param": "K | legata:basi=seme"}, {"a": "ogni_pila(zona)", "a_zona": "pacchetti", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "sequenza(zona)", "da_zona": "pacchetti", "effetto": "nessuno", "nome": "sequenza_tra_pile", "op": "o", "param": "tutte"}, {"a": "ogni_pila(zona)", "a_zona": "pacchetti", "condizione": "scende_stesso_seme", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su_pile", "op": "o", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 1, "etichetta": "Ribaltamenti", "max": 2, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Sei pile", "n": 6, "nome": "pacchetti", "tipo": "colonne"}, {"etichetta": "Basi (Assi)", "n": 8, "nome": "basi", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Donne", "n": 8, "nome": "donne", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Re", "n": 8, "nome": "re", "sistemate": true, "tipo": "griglia"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
