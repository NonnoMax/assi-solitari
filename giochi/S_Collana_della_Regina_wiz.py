from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Collana_della_Regina_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al 10; Fante, Donna e Re sono solo decorativi.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 3 caselle provvisorie, vuote.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 52 carte coperte.\n"
        "- Altre zone: 4 basi, pozzo e caselle per Fanti, Donne e Re, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta girata, la cima del pozzo e quelle delle caselle provvisorie.\n"
        "- Eliminazioni: Fanti, Donne e Re, che vanno nelle loro caselle e non servono più.\n"
        "- Basi: una per seme, dal 10 all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle caselle provvisorie in salita per seme.\n"
        "- Gruppi di carte: una carta sola, oppure tutta la sequenza ordinata, da una casella all'altra.\n"
        "- Posti vuoti: in una casella vuota va qualsiasi carta o sequenza.\n"
        "- Uso del tallone: si gira una carta alla volta, che va nel pozzo solo se non ha un altro posto.\n"
        "- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi o nelle caselle decorative.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte rimaste fuori dalle basi e dalle caselle decorative (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: prendere più carte insieme dal pozzo: si gioca solo la cima."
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
                "nome": "decorazioni",
                "tipo": "scarti",
                "etichetta": "J, Q, K (decorativi)"
            },
            {
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi dei 10 (croce)"
            },
            {
                "nome": "provvisorie",
                "tipo": "colonne",
                "etichetta": "Basi provvisorie (ciondolo)",
                "n": 3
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
    "id": "analizzatore/S_Collana_della_Regina_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class CollanaDellaReginaWiz:
    """Logica di una singola partita a S_Collana_della_Regina_wiz."""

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
        self.decorazioni: list = []  # pila singola (carte uscite dal gioco)
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.provvisorie: list = [[] for _ in range(3)]  # 3 pile
        self.rimaste: int = 0  # contatore
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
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
                    "type": "s_collana_della_regina_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "decorazioni": list(getattr(self, "decorazioni", [])),
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "provvisorie": [list(c) for c in getattr(self, "provvisorie", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA figure_decorative    cima(zona)(tallone) -> fuori_gioco(decorazioni)  SE valori_elenco  PAR J,Q,K  EFF nessuno
    # MOSSA dieci_da_tallone     cima(zona)(tallone) -> base_del_seme(zona)(basi)  SE valori_elenco  PAR 10  EFF nessuno
    # MOSSA base_da_tallone      cima(zona)(tallone) -> base_del_seme(zona)(basi)  SE scende_stesso_seme  EFF nessuno
    # MOSSA base_da_pozzo        pozzo(pozzo) -> base_del_seme(zona)(basi)  SE scende_stesso_seme  EFF nessuno
    # MOSSA base_da_provvisorie  ogni_pila(zona)(provvisorie) -> base_del_seme(zona)(basi)  SE scende_stesso_seme  EFF nessuno
    # MOSSA dieci_da_provvisorie ogni_pila(zona)(provvisorie) -> base_del_seme(zona)(basi)  SE valori_elenco  PAR 10  EFF nessuno
    # MOSSA provvisoria_da_tallone cima(zona)(tallone) -> ogni_pila(zona)(provvisorie)  SE stesso_seme_sale o zona_vuota  EFF nessuno
    # MOSSA provvisoria_da_pozzo pozzo(pozzo) -> ogni_pila(zona)(provvisorie)  SE stesso_seme_sale  EFF nessuno
    # MOSSA carta_tra_provvisorie ogni_pila(zona)(provvisorie) -> ogni_pila(zona)(provvisorie)  SE stesso_seme_sale  EFF nessuno
    # MOSSA sequenza_tra_provvisorie sequenza(zona)(provvisorie) -> ogni_pila(zona)(provvisorie)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE nessuna_altra_mossa  PAR 1  EFF ricicla_tallone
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

    def _mosse_figure_decorative(self, stato) -> list:
        """Mosse legali: figure_decorative - cima(zona)(tallone) -> fuori_gioco(decorazioni) se valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.decorazioni)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('J', 'Q', 'K'):
                    mosse.append(('figure_decorative', _i_da, _k, _i_a))
        return mosse

    def _applica_figure_decorative(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.decorazioni.extend(_carte)
        return stato

    def _mosse_dieci_da_tallone(self, stato) -> list:
        """Mosse legali: dieci_da_tallone - cima(zona)(tallone) -> base_del_seme(zona)(basi) se valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _da_carta[0] in ('10',):
                    mosse.append(('dieci_da_tallone', _i_da, _k, _i_a))
        return mosse

    def _applica_dieci_da_tallone(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_base_da_tallone(self, stato) -> list:
        """Mosse legali: base_da_tallone - cima(zona)(tallone) -> base_del_seme(zona)(basi) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('base_da_tallone', _i_da, _k, _i_a))
        return mosse

    def _applica_base_da_tallone(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_base_da_pozzo(self, stato) -> list:
        """Mosse legali: base_da_pozzo - pozzo(pozzo) -> base_del_seme(zona)(basi) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('base_da_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_base_da_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_base_da_provvisorie(self, stato) -> list:
        """Mosse legali: base_da_provvisorie - ogni_pila(zona)(provvisorie) -> base_del_seme(zona)(basi) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.provvisorie) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('base_da_provvisorie', _i_da, _k, _i_a))
        return mosse

    def _applica_base_da_provvisorie(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.provvisorie[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_dieci_da_provvisorie(self, stato) -> list:
        """Mosse legali: dieci_da_provvisorie - ogni_pila(zona)(provvisorie) -> base_del_seme(zona)(basi) se valori_elenco"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.provvisorie) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _da_carta[0] in ('10',):
                    mosse.append(('dieci_da_provvisorie', _i_da, _k, _i_a))
        return mosse

    def _applica_dieci_da_provvisorie(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.provvisorie[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_provvisoria_da_tallone(self, stato) -> list:
        """Mosse legali: provvisoria_da_tallone - cima(zona)(tallone) -> ogni_pila(zona)(provvisorie) se stesso_seme_sale o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.provvisorie))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None):
                    mosse.append(('provvisoria_da_tallone', _i_da, _k, _i_a))
        return mosse

    def _applica_provvisoria_da_tallone(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.provvisorie[_i_a].extend(_carte)
        return stato

    def _mosse_provvisoria_da_pozzo(self, stato) -> list:
        """Mosse legali: provvisoria_da_pozzo - pozzo(pozzo) -> ogni_pila(zona)(provvisorie) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.provvisorie))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('provvisoria_da_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_provvisoria_da_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.provvisorie[_i_a].extend(_carte)
        return stato

    def _mosse_carta_tra_provvisorie(self, stato) -> list:
        """Mosse legali: carta_tra_provvisorie - ogni_pila(zona)(provvisorie) -> ogni_pila(zona)(provvisorie) se stesso_seme_sale"""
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
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('carta_tra_provvisorie', _i_da, _k, _i_a))
        return mosse

    def _applica_carta_tra_provvisorie(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.provvisorie[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.provvisorie[_i_a].extend(_carte)
        return stato

    def _ordinata_sequenza_tra_provvisorie(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j + 1]) == self._rango(_s[_j]) + 1) for _j in range(len(_s) - 1))

    def _mosse_sequenza_tra_provvisorie(self, stato) -> list:
        """Mosse legali: sequenza_tra_provvisorie - sequenza(zona)(provvisorie) -> ogni_pila(zona)(provvisorie) se stesso_seme_sale"""
        mosse = []
        # Strategia: si sposta la sequenza ordinata più lunga in fondo a ogni pila
        # (così si scopre una carta o si svuota la pila). Per provare anche le
        # sequenze più corte: for _j in range(0, len(_p)) if self._ordinata_sequenza_tra_provvisorie(_p[_j:])
        _sorgenti = []
        for _i, _p in enumerate(self.provvisorie):
            _j = next((_j for _j in range(0, len(_p))
                       if self._ordinata_sequenza_tra_provvisorie(_p[_j:])), None)
            if _j is not None:
                _sorgenti.append((_i, _p, len(_p) - _j))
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
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('sequenza_tra_provvisorie', _i_da, _k, _i_a))
        return mosse

    def _applica_sequenza_tra_provvisorie(self, stato, mossa):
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
        mosse += self._mosse_figure_decorative(stato)
        mosse += self._mosse_dieci_da_tallone(stato)
        mosse += self._mosse_base_da_tallone(stato)
        mosse += self._mosse_base_da_pozzo(stato)
        mosse += self._mosse_base_da_provvisorie(stato)
        mosse += self._mosse_dieci_da_provvisorie(stato)
        mosse += self._mosse_provvisoria_da_tallone(stato)
        mosse += self._mosse_provvisoria_da_pozzo(stato)
        mosse += self._mosse_carta_tra_provvisorie(stato)
        mosse += self._mosse_sequenza_tra_provvisorie(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'figure_decorative':
            stato = self._applica_figure_decorative(stato, mossa)
        elif tipo == 'dieci_da_tallone':
            stato = self._applica_dieci_da_tallone(stato, mossa)
        elif tipo == 'base_da_tallone':
            stato = self._applica_base_da_tallone(stato, mossa)
        elif tipo == 'base_da_pozzo':
            stato = self._applica_base_da_pozzo(stato, mossa)
        elif tipo == 'base_da_provvisorie':
            stato = self._applica_base_da_provvisorie(stato, mossa)
        elif tipo == 'dieci_da_provvisorie':
            stato = self._applica_dieci_da_provvisorie(stato, mossa)
        elif tipo == 'provvisoria_da_tallone':
            stato = self._applica_provvisoria_da_tallone(stato, mossa)
        elif tipo == 'provvisoria_da_pozzo':
            stato = self._applica_provvisoria_da_pozzo(stato, mossa)
        elif tipo == 'carta_tra_provvisorie':
            stato = self._applica_carta_tra_provvisorie(stato, mossa)
        elif tipo == 'sequenza_tra_provvisorie':
            stato = self._applica_sequenza_tra_provvisorie(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'decorazioni': list(self.decorazioni),
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'provvisorie': [list(_p) for _p in self.provvisorie],
            'rimaste': self.rimaste,
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.decorazioni = list(salvato['decorazioni'])
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.provvisorie = [list(_p) for _p in salvato['provvisorie']]
        self.rimaste = salvato['rimaste']
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(self.decorazioni), tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.provvisorie)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi.values()) + len(self.decorazioni))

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
    engine = GameEngine(game_class=CollanaDellaReginaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Collana_della_Regina_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.41), max(_sc, 0.68)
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
    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((118 - BB_Y) * _sy)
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

    # ── decorazioni (scarti) ──
    _decorazioni_x0 = margin_x + int((248 - BB_X) * _sx)
    _decorazioni_y0 = margin_y + int((12 - BB_Y) * _sy)
    _decorazioni_w, _decorazioni_h = int(59 * _sc), int(71 * _sc)
    _decorazioni_dx, _decorazioni_dy = max(_decorazioni_w // 5, CARD_W + 4), 0
    _decorazioni_nc, _decorazioni_dr = 5, 0   # una sola fila
    decorazioni_raw = data.get("decorazioni", [])
    _decorazioni_lst = decorazioni_raw if isinstance(decorazioni_raw, list) else []
    _decorazioni_top = _decorazioni_lst[-1] if _decorazioni_lst else None
    nodi.append({
        "carta":      _decorazioni_top,
        "x":          _decorazioni_x0,
        "y":          _decorazioni_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _decorazioni_top is None,
        "depth":      len(_decorazioni_lst),
        "carte":      len(_decorazioni_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((86 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(148 * _sc), int(160 * _sc)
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

    # ── provvisorie (colonne) ──
    _provvisorie_x0 = margin_x + int((86 - BB_X) * _sx)
    _provvisorie_y0 = margin_y + int((207 - BB_Y) * _sy)
    _provvisorie_w, _provvisorie_h = int(148 * _sc), int(160 * _sc)
    _provvisorie_dx, _provvisorie_dy = max(_provvisorie_w // 3, CARD_W + 4), 0
    _provvisorie_nc, _provvisorie_dr = 3, 0   # una sola fila
    provvisorie_raw = data.get("provvisorie", [])
    _provvisorie_lst = provvisorie_raw if isinstance(provvisorie_raw, list) else []
    _provvisorie_cop = data.get("provvisorie_coperte", [0] * len(_provvisorie_lst))
    _provvisorie_sot = data.get("provvisorie_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(3):
        _col = _provvisorie_lst[_ci] if _ci < len(_provvisorie_lst) else []
        _nc  = _provvisorie_cop[_ci] if _ci < len(_provvisorie_cop) else 0
        _ns  = _provvisorie_sot[_ci] if _ci < len(_provvisorie_sot) else 0
        _x   = _provvisorie_x0 + (_ci % _provvisorie_nc) * _provvisorie_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _provvisorie_y0 + (_ci // _provvisorie_nc) * _provvisorie_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _provvisorie_y0 + (_ci // _provvisorie_nc) * _provvisorie_dr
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((248 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((118 - BB_Y) * _sy)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["J, Q e K hanno solo funzione decorativa: escono dal gioco appena girati dal tallone e vanno nella zona «decorazioni» (conta come carte sistemate), come se fossero tolti dal mazzo; la pagina stessa osserva che è di fatto un solitario da 40 carte.", "Le 4 basi sono una per seme e partono dal 10 di quel seme (i 4 bracci della croce); il 10 si posa appena esce, poi si scende per seme fino all'Asso. La pagina non dice nulla sulle basi dopo l'Asso: la base si considera finita lì.", "La pagina dice «tre caselle inferiori» senza specificare cosa vi si può posare: si assume che ogni carta del tallone vada in una casella vuota oppure su una pila con la stessa carta di seme uguale e un valore in meno (sequenza ascendente per seme).", "La pagina permette di riprendere dal pozzo anche più di una carta, quando serve: si assume che sia giocabile solo la carta in cima al pozzo, e solo sulle basi o su una pila provvisoria che la riceve in sequenza ascendente per seme, non in una casella vuota (altrimenti, con la priorità delle regole, le caselle si riempirebbero sempre dal pozzo prima di pescare).", "Si assume che sulle basi non servano altre regole di riconoscimento: un 10 può andare solo sulla base del suo seme (ce n'è uno solo per seme).", "Una sequenza si sposta tra le caselle provvisorie nella sua parte più lunga (intera) o come singola carta in cima; non è consentito spostare solo una parte intermedia, e le sequenze non vanno in una casella vuota (evita giri a vuoto).", "La carta del tallone va nel pozzo solo quando nessun'altra mossa è possibile (il pozzo riceve solo ciò che non ha altra destinazione).", "«Smazzate due»: il pozzo, finito il tallone, si ribalta senza mescolare una volta sola (ricicla_tallone).", "Sconfitta: nessuna mossa possibile (la pagina non la definisce).", "Posizioni delle zone sul tavolo scelte a piacere: la pagina rimanda a un disegno (fig. 16) non leggibile nel testo."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al 10; Fante, Donna e Re sono solo decorativi.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 3 caselle provvisorie, vuote.\n- Carte coperte: nessuna.\n- Tallone: 52 carte coperte.\n- Altre zone: 4 basi, pozzo e caselle per Fanti, Donne e Re, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata, la cima del pozzo e quelle delle caselle provvisorie.\n- Eliminazioni: Fanti, Donne e Re, che vanno nelle loro caselle e non servono più.\n- Basi: una per seme, dal 10 all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle caselle provvisorie in salita per seme.\n- Gruppi di carte: una carta sola, oppure tutta la sequenza ordinata, da una casella all'altra.\n- Posti vuoti: in una casella vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si gira una carta alla volta, che va nel pozzo solo se non ha un altro posto.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi o nelle caselle decorative.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste fuori dalle basi e dalle caselle decorative (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: prendere più carte insieme dal pozzo: si gioca solo la cima.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al 10; Fante, Donna e Re sono solo decorativi.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 3 caselle provvisorie, vuote.\n- Carte coperte: nessuna.\n- Tallone: 52 carte coperte.\n- Altre zone: 4 basi, pozzo e caselle per Fanti, Donne e Re, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata, la cima del pozzo e quelle delle caselle provvisorie.\n- Eliminazioni: Fanti, Donne e Re, che vanno nelle loro caselle e non servono più.\n- Basi: una per seme, dal 10 all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle caselle provvisorie in salita per seme.\n- Gruppi di carte: una carta sola, oppure tutta la sequenza ordinata, da una casella all'altra.\n- Posti vuoti: in una casella vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si gira una carta alla volta, che va nel pozzo solo se non ha un altro posto.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi o nelle caselle decorative.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste fuori dalle basi e dalle caselle decorative (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: prendere più carte insieme dal pozzo: si gioca solo la cima.", "fonte": "testo incollato a mano", "regole_non_esprimibili": ["Le caselle decorative per J, Q, K (collare, anello, centro della croce) sono rese come un'unica zona di scarti senza disposizione particolare.", "Lo spostamento di più carte insieme dal pozzo è reso solo con la carta in cima."], "titolo": "Collana della Regina", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Una sequenza si sposta tra le caselle provvisorie nella sua parte più lunga (intera) o come singola carta in cima; non è consentito spostare solo una parte intermedia, e le sequenze non vanno in una casella vuota (evita giri a vuoto).", "modifiche": [["m", "sequenza_tra_provvisorie", {"condizione2": "zona_vuota", "op": "o"}]], "frasi": [["Una sequenza si sposta tra le caselle provvisorie nella sua parte più lunga (intera) o come singola carta in cima; non è consentito spostare solo una parte intermedia, e le sequenze non vanno in una casella vuota (evita giri a vuoto).", "Risposta «No»: le sequenze possono andare in una casella vuota."]]}, {"assunzione": "La carta del tallone va nel pozzo solo quando nessun'altra mossa è possibile (il pozzo riceve solo ciò che non ha altra destinazione).", "modifiche": [["m", "pesca", {"condizione": "sempre"}]], "frasi": [["La carta del tallone va nel pozzo solo quando nessun'altra mossa è possibile (il pozzo riceve solo ciò che non ha altra destinazione).", "Risposta «No»: la carta del tallone si può mandare al pozzo quando si vuole."]]}, {"assunzione": "«Smazzate due»: il pozzo, finito il tallone, si ribalta senza mescolare una volta sola (ricicla_tallone).", "modifiche": [["m", "pesca", {"effetto": "nessuno"}]], "frasi": [["«Smazzate due»: il pozzo, finito il tallone, si ribalta senza mescolare una volta sola (ricicla_tallone).", "Risposta «No»: il pozzo non si ribalta."]]}], "note": ["J, Q e K hanno solo funzione decorativa: escono dal gioco appena girati dal tallone e vanno nella zona «decorazioni» (conta come carte sistemate), come se fossero tolti dal mazzo; la pagina stessa osserva che è di fatto un solitario da 40 carte.", "Posizioni delle zone sul tavolo scelte a piacere: la pagina rimanda a un disegno (fig. 16) non leggibile nel testo.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce).", "Si assume che sulle basi non servano altre regole di riconoscimento: un 10 può andare solo sulla base del suo seme (ce n'è uno solo per seme)."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 118}, {"h": 71, "label": "J, Q, K (decorativi)", "nome": "decorazioni", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 59, "x": 248, "y": 12}, {"h": 160, "label": "Basi dei 10 (croce)", "nome": "basi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 148, "x": 86, "y": 12}, {"h": 160, "label": "Basi provvisorie (ciondolo)", "nome": "provvisorie", "props": {"n": 3, "tipo_zona": "colonne"}, "tipo": "riga", "w": 148, "x": 86, "y": 207}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 248, "y": 118}], "distrib": [{"carte": 52, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al 10; Fante, Donna e Re sono solo decorativi.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: 3 caselle provvisorie, vuote.\n- Carte coperte: nessuna.\n- Tallone: 52 carte coperte.\n- Altre zone: 4 basi, pozzo e caselle per Fanti, Donne e Re, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata, la cima del pozzo e quelle delle caselle provvisorie.\n- Eliminazioni: Fanti, Donne e Re, che vanno nelle loro caselle e non servono più.\n- Basi: una per seme, dal 10 all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle caselle provvisorie in salita per seme.\n- Gruppi di carte: una carta sola, oppure tutta la sequenza ordinata, da una casella all'altra.\n- Posti vuoti: in una casella vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si gira una carta alla volta, che va nel pozzo solo se non ha un altro posto.\n- Giri del tallone: due: finito il tallone, il pozzo si riusa una volta sola; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi o nelle caselle decorative.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste fuori dalle basi e dalle caselle decorative (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: prendere più carte insieme dal pozzo: si gioca solo la cima.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Collana_della_Regina_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "decorazioni", "condizione": "valori_elenco", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "figure_decorative", "op": "", "param": "J,Q,K"}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "valori_elenco", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "dieci_da_tallone", "op": "", "param": "10"}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "base_da_tallone", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "base_da_pozzo", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "provvisorie", "effetto": "nessuno", "nome": "base_da_provvisorie", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "provvisorie", "effetto": "nessuno", "nome": "dieci_da_provvisorie", "op": "", "param": "10"}, {"a": "ogni_pila(zona)", "a_zona": "provvisorie", "condizione": "stesso_seme_sale", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "provvisoria_da_tallone", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "provvisorie", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "provvisoria_da_pozzo", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "provvisorie", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "provvisorie", "effetto": "nessuno", "nome": "carta_tra_provvisorie", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "provvisorie", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "sequenza(zona)", "da_zona": "provvisorie", "effetto": "nessuno", "nome": "sequenza_tra_provvisorie", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "J, Q, K (decorativi)", "nome": "decorazioni", "tipo": "scarti"}, {"etichetta": "Basi dei 10 (croce)", "nome": "basi", "tipo": "basi_seme"}, {"etichetta": "Basi provvisorie (ciondolo)", "n": 3, "nome": "provvisorie", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
