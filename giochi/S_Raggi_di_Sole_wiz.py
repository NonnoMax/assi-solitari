from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Raggi_di_Sole_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 raggi da 3 carte (36 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 68 carte coperte.\n"
        "- Altre zone: pozzo e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni raggio e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sui raggi per seme, in salita o in discesa.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un raggio vuoto va qualsiasi carta, solo dal pozzo o dal tallone.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta.\n"
        "- Regole non applicate: un giro in più del tallone quando nel pozzo restano 5 carte o meno."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Max ribaltamenti", "tipo": "intero", "min": 2, "max": 3, "default": 2},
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
                "nome": "basi_su",
                "tipo": "griglia",
                "etichetta": "Basi crescenti (dall'Asso)",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "basi_giu",
                "tipo": "griglia",
                "etichetta": "Basi decrescenti (dal Re)",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "raggi",
                "tipo": "colonne",
                "etichetta": "Raggi",
                "n": 12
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
    "id": "analizzatore/S_Raggi_di_Sole_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class RaggiDiSoleWiz:
    """Logica di una singola partita a S_Raggi_di_Sole_wiz."""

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
        self.basi_su: list = [[] for _ in range(4)]  # 4 pile
        self.basi_giu: list = [[] for _ in range(4)]  # 4 pile
        self.raggi: list = [[] for _ in range(12)]  # 12 pile
        self.rimaste: int = 0  # contatore
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # raggi: per_pila (3)
        for _i in range(len(self.raggi)):
            self.raggi[_i].extend(_carte[_pos:_pos + 3])
            _pos += 3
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
                    "type": "s_raggi_di_sole_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi_su": [list(c) for c in getattr(self, "basi_su", [])],
                        "basi_giu": [list(c) for c in getattr(self, "basi_giu", [])],
                        "raggi": [list(c) for c in getattr(self, "raggi", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA raggio_apre_su       ogni_pila(zona)(raggi) -> ogni_pila(zona)(basi_su)  SE asso_su_vuota e base_unica  EFF nessuno
    # MOSSA raggio_apre_giu      ogni_pila(zona)(raggi) -> ogni_pila(zona)(basi_giu)  SE re_su_vuota e base_unica  EFF nessuno
    # MOSSA raggio_su            ogni_pila(zona)(raggi) -> ogni_pila(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA raggio_giu           ogni_pila(zona)(raggi) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA pozzo_apre_su        cima(zona)(pozzo) -> ogni_pila(zona)(basi_su)  SE asso_su_vuota e base_unica  EFF nessuno
    # MOSSA pozzo_apre_giu       cima(zona)(pozzo) -> ogni_pila(zona)(basi_giu)  SE re_su_vuota e base_unica  EFF nessuno
    # MOSSA pozzo_su             cima(zona)(pozzo) -> ogni_pila(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pozzo_giu            cima(zona)(pozzo) -> ogni_pila(zona)(basi_giu)  SE costruzione  PAR scende,stesso_seme  EFF nessuno
    # MOSSA raggio_su_raggio     ogni_pila(zona)(raggi) -> ogni_pila(zona)(raggi)  SE costruzione  PAR su_o_giu,stesso_seme  EFF nessuno
    # MOSSA pozzo_su_raggio      cima(zona)(pozzo) -> ogni_pila(zona)(raggi)  SE costruzione o zona_vuota  PAR su_o_giu,stesso_seme  EFF nessuno
    # MOSSA tallone_su_vuoto     cima(zona)(tallone) -> ogni_pila(zona)(raggi)  SE zona_vuota  EFF nessuno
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

    def _mosse_raggio_apre_su(self, stato) -> list:
        """Mosse legali: raggio_apre_su - ogni_pila(zona)(raggi) -> ogni_pila(zona)(basi_su) se asso_su_vuota e base_unica"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.raggi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and _da_carta[0] == self.VALORI[0]) and (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_su if _p)):
                    mosse.append(('raggio_apre_su', _i_da, _k, _i_a))
        return mosse

    def _applica_raggio_apre_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.raggi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_raggio_apre_giu(self, stato) -> list:
        """Mosse legali: raggio_apre_giu - ogni_pila(zona)(raggi) -> ogni_pila(zona)(basi_giu) se re_su_vuota e base_unica"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.raggi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and _da_carta[0] == self.VALORI[-1]) and (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_giu if _p)):
                    mosse.append(('raggio_apre_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_raggio_apre_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.raggi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_raggio_su(self, stato) -> list:
        """Mosse legali: raggio_su - ogni_pila(zona)(raggi) -> ogni_pila(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.raggi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('raggio_su', _i_da, _k, _i_a))
        return mosse

    def _applica_raggio_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.raggi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_raggio_giu(self, stato) -> list:
        """Mosse legali: raggio_giu - ogni_pila(zona)(raggi) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.raggi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('raggio_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_raggio_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.raggi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_apre_su(self, stato) -> list:
        """Mosse legali: pozzo_apre_su - cima(zona)(pozzo) -> ogni_pila(zona)(basi_su) se asso_su_vuota e base_unica"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and _da_carta[0] == self.VALORI[0]) and (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_su if _p)):
                    mosse.append(('pozzo_apre_su', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_apre_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_apre_giu(self, stato) -> list:
        """Mosse legali: pozzo_apre_giu - cima(zona)(pozzo) -> ogni_pila(zona)(basi_giu) se re_su_vuota e base_unica"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None and _da_carta[0] == self.VALORI[-1]) and (_a_carta is None and all(_p[0] != _da_carta for _p in self.basi_giu if _p)):
                    mosse.append(('pozzo_apre_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_apre_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su(self, stato) -> list:
        """Mosse legali: pozzo_su - cima(zona)(pozzo) -> ogni_pila(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_su))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('pozzo_su', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_giu(self, stato) -> list:
        """Mosse legali: pozzo_giu - cima(zona)(pozzo) -> ogni_pila(zona)(basi_giu) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_giu))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 1:
                    mosse.append(('pozzo_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_raggio_su_raggio(self, stato) -> list:
        """Mosse legali: raggio_su_raggio - ogni_pila(zona)(raggi) -> ogni_pila(zona)(raggi) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.raggi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.raggi))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1:
                    mosse.append(('raggio_su_raggio', _i_da, _k, _i_a))
        return mosse

    def _applica_raggio_su_raggio(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.raggi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.raggi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_su_raggio(self, stato) -> list:
        """Mosse legali: pozzo_su_raggio - cima(zona)(pozzo) -> ogni_pila(zona)(raggi) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.raggi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) or (_a_carta is None):
                    mosse.append(('pozzo_su_raggio', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_su_raggio(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.raggi[_i_a].extend(_carte)
        return stato

    def _mosse_tallone_su_vuoto(self, stato) -> list:
        """Mosse legali: tallone_su_vuoto - cima(zona)(tallone) -> ogni_pila(zona)(raggi) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.raggi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('tallone_su_vuoto', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_su_vuoto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.raggi[_i_a].extend(_carte)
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
        mosse += self._mosse_raggio_apre_su(stato)
        mosse += self._mosse_raggio_apre_giu(stato)
        mosse += self._mosse_raggio_su(stato)
        mosse += self._mosse_raggio_giu(stato)
        mosse += self._mosse_pozzo_apre_su(stato)
        mosse += self._mosse_pozzo_apre_giu(stato)
        mosse += self._mosse_pozzo_su(stato)
        mosse += self._mosse_pozzo_giu(stato)
        mosse += self._mosse_raggio_su_raggio(stato)
        mosse += self._mosse_pozzo_su_raggio(stato)
        mosse += self._mosse_tallone_su_vuoto(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'raggio_apre_su':
            stato = self._applica_raggio_apre_su(stato, mossa)
        elif tipo == 'raggio_apre_giu':
            stato = self._applica_raggio_apre_giu(stato, mossa)
        elif tipo == 'raggio_su':
            stato = self._applica_raggio_su(stato, mossa)
        elif tipo == 'raggio_giu':
            stato = self._applica_raggio_giu(stato, mossa)
        elif tipo == 'pozzo_apre_su':
            stato = self._applica_pozzo_apre_su(stato, mossa)
        elif tipo == 'pozzo_apre_giu':
            stato = self._applica_pozzo_apre_giu(stato, mossa)
        elif tipo == 'pozzo_su':
            stato = self._applica_pozzo_su(stato, mossa)
        elif tipo == 'pozzo_giu':
            stato = self._applica_pozzo_giu(stato, mossa)
        elif tipo == 'raggio_su_raggio':
            stato = self._applica_raggio_su_raggio(stato, mossa)
        elif tipo == 'pozzo_su_raggio':
            stato = self._applica_pozzo_su_raggio(stato, mossa)
        elif tipo == 'tallone_su_vuoto':
            stato = self._applica_tallone_su_vuoto(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi_su': [list(_p) for _p in self.basi_su],
            'basi_giu': [list(_p) for _p in self.basi_giu],
            'raggi': [list(_p) for _p in self.raggi],
            'rimaste': self.rimaste,
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi_su = [list(_p) for _p in salvato['basi_su']]
        self.basi_giu = [list(_p) for _p in salvato['basi_giu']]
        self.raggi = [list(_p) for _p in salvato['raggi']]
        self.rimaste = salvato['rimaste']
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.basi_su)), tuple(map(tuple, self.basi_giu)), tuple(map(tuple, self.raggi)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su) + sum(len(p) for p in self.basi_giu))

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
        for p, c in ((p, 0) for p in self.raggi):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and abs(self._rango(_su) - self._rango(_sotto)) == 1:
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

    engine = GameEngine(game_class=RaggiDiSoleWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Raggi_di_Sole_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 212, 364
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.38), max(_sc, 0.78)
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
    _pozzo_x0 = margin_x + int((32 - BB_X) * _sx)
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

    # ── basi_su (griglia) ──
    _basi_su_x0 = margin_x + int((100 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(59 * _sc), int(71 * _sc)
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // 4, CARD_W + 4), 0
    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila
    basi_su_raw = data.get("basi_su", [])
    _basi_su_lst = basi_su_raw if isinstance(basi_su_raw, list) else []
    for _ci in range(4):
        _col = _basi_su_lst[_ci] if _ci < len(_basi_su_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_su_x0 + (_ci % _basi_su_nc) * _basi_su_dx,
            "y":          _basi_su_y0 + (_ci // _basi_su_nc) * _basi_su_dr + _ci * _basi_su_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi_giu (griglia) ──
    _basi_giu_x0 = margin_x + int((165 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(59 * _sc), int(71 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 4, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", [])
    _basi_giu_lst = basi_giu_raw if isinstance(basi_giu_raw, list) else []
    for _ci in range(4):
        _col = _basi_giu_lst[_ci] if _ci < len(_basi_giu_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_giu_x0 + (_ci % _basi_giu_nc) * _basi_giu_dx,
            "y":          _basi_giu_y0 + (_ci // _basi_giu_nc) * _basi_giu_dr + _ci * _basi_giu_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── raggi (colonne) ──
    _raggi_x0 = margin_x + int((16 - BB_X) * _sx)
    _raggi_y0 = margin_y + int((104 - BB_Y) * _sy)
    _raggi_w, _raggi_h = int(208 * _sc), int(272 * _sc)
    _raggi_dx, _raggi_dy = max(_raggi_w // 12, CARD_W + 4), 0
    _raggi_nc, _raggi_dr = 12, 0   # una sola fila
    raggi_raw = data.get("raggi", [])
    _raggi_lst = raggi_raw if isinstance(raggi_raw, list) else []
    _raggi_cop = data.get("raggi_coperte", [0] * len(_raggi_lst))
    _raggi_sot = data.get("raggi_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(12):
        _col = _raggi_lst[_ci] if _ci < len(_raggi_lst) else []
        _nc  = _raggi_cop[_ci] if _ci < len(_raggi_cop) else 0
        _ns  = _raggi_sot[_ci] if _ci < len(_raggi_sot) else 0
        _x   = _raggi_x0 + (_ci % _raggi_nc) * _raggi_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _raggi_y0 + (_ci // _raggi_nc) * _raggi_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _raggi_y0 + (_ci // _raggi_nc) * _raggi_dr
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
    _rimaste_x0 = margin_x + int((64 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((16 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(24 * _sc), int(24 * _sc)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le 8 basi sono due gruppi di 4: crescenti dall'Asso e decrescenti dal Re. Ogni gruppo ha un seme per base (base_unica); le due serie di 104 carte portano a 8 serie da 13.", "Raggi: 12 colonne da 3 carte, tutte scoperte; libera è la sola carta di coda, e togliendola si libera quella sotto. Il disegno a raggiera non è riprodotto.", "La pagina dice che si sposta una carta alla volta (le sequenze si spostano rovesciandole): le mosse tra raggi sono singole carte, per seme, in su o in giù.", "Le carte del tallone che si possono sistemare vanno direttamente al loro posto; la pagina non vieta di passare dal pozzo. Qui la pesca porta sempre la carta nel pozzo e da lì si gioca, il che è equivalente.", "Un raggio vuoto (un posto liberato nel cerchio interno) si riempie solo con una carta del tallone o del pozzo, mai con carte del tavolo: è la lettura più coerente di ciò che la pagina dice sui posti vuoti del cerchio interno.", "Il testo indica tre smazzate e poi parla di tre ripetizioni: si interpretano come 3 passate del tallone, cioè 2 ribaltamenti del pozzo (n_round = 2, regolabile fino a 3).", "Sconfitta: nessuna mossa possibile (la pagina non la definisce)."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 raggi da 3 carte (36 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 68 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni raggio e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sui raggi per seme, in salita o in discesa.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un raggio vuoto va qualsiasi carta, solo dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: un giro in più del tallone quando nel pozzo restano 5 carte o meno.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 raggi da 3 carte (36 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 68 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni raggio e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sui raggi per seme, in salita o in discesa.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un raggio vuoto va qualsiasi carta, solo dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: un giro in più del tallone quando nel pozzo restano 5 carte o meno.", "fonte": "testo incollato a mano", "regole_non_esprimibili": ["Quarto giro del tallone concesso solo se dopo la terza passata nel pozzo restano 5 carte o meno: il formato non sa condizionare il ribaltamento al numero di carte. Si approssima con n_round = 2 (3 passate), modificabile a 3."], "titolo": "Raggi di Sole", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La pagina dice che si sposta una carta alla volta (le sequenze si spostano rovesciandole): le mosse tra raggi sono singole carte, per seme, in su o in giù.", "modifiche": [["m", "raggio_su_raggio", {"da": "sequenza(zona)"}]], "frasi": [["La pagina dice che si sposta una carta alla volta (le sequenze si spostano rovesciandole): le mosse tra raggi sono singole carte, per seme, in su o in giù.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}, {"assunzione": "Un raggio vuoto (un posto liberato nel cerchio interno) si riempie solo con una carta del tallone o del pozzo, mai con carte del tavolo: è la lettura più coerente di ciò che la pagina dice sui posti vuoti del cerchio interno.", "modifiche": [["cp", "raggio_su_raggio", "raggio_su_raggio_vuoto", {"condizione": "zona_vuota", "param": ""}]], "frasi": [["Un raggio vuoto (un posto liberato nel cerchio interno) si riempie solo con una carta del tallone o del pozzo, mai con carte del tavolo: è la lettura più coerente di ciò che la pagina dice sui posti vuoti del cerchio interno.", "Risposta «No»: un raggio vuoto accetta anche carte degli altri raggi."]]}, {"assunzione": "Il testo indica tre smazzate e poi parla di tre ripetizioni: si interpretano come 3 passate del tallone, cioè 2 ribaltamenti del pozzo (n_round = 2, regolabile fino a 3).", "modifiche": [["p", "n_round", {"default": 1}]], "frasi": [["Il testo indica tre smazzate e poi parla di tre ripetizioni: si interpretano come 3 passate del tallone, cioè 2 ribaltamenti del pozzo (n_round = 2, regolabile fino a 3).", "Risposta «No»: un solo ribaltamento (due passaggi in tutto)."]]}], "note": ["Le 8 basi sono due gruppi di 4: crescenti dall'Asso e decrescenti dal Re. Ogni gruppo ha un seme per base (base_unica); le due serie di 104 carte portano a 8 serie da 13.", "Le carte del tallone che si possono sistemare vanno direttamente al loro posto; la pagina non vieta di passare dal pozzo. Qui la pesca porta sempre la carta nel pozzo e da lì si gioca, il che è equivalente.", "Raggi: 12 colonne da 3 carte, tutte scoperte; libera è la sola carta di coda, e togliendola si libera quella sotto. Il disegno a raggiera non è riprodotto.", "Sconfitta: nessuna mossa possibile (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 32, "y": 12}, {"h": 71, "label": "Basi crescenti (dall'Asso)", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 59, "x": 100, "y": 12}, {"h": 71, "label": "Basi decrescenti (dal Re)", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 59, "x": 165, "y": 12}, {"h": 272, "label": "Raggi", "nome": "raggi", "props": {"n": 12, "tipo_zona": "colonne"}, "tipo": "riga", "w": 208, "x": 16, "y": 104}, {"h": 24, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 24, "x": 64, "y": 16}], "distrib": [{"carte": 3, "coperte": "nessuna", "schema": "per_pila", "zona": "raggi"}, {"carte": 68, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (2).\n\n2. Preparazione del tavolo\n- Tavolo: 12 raggi da 3 carte (36 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 68 carte coperte.\n- Altre zone: pozzo e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni raggio e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sui raggi per seme, in salita o in discesa.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un raggio vuoto va qualsiasi carta, solo dal pozzo o dal tallone.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: un giro in più del tallone quando nel pozzo restano 5 carte o meno.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Raggi_di_Sole_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "asso_su_vuota", "condizione2": "base_unica", "da": "ogni_pila(zona)", "da_zona": "raggi", "effetto": "nessuno", "nome": "raggio_apre_su", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "re_su_vuota", "condizione2": "base_unica", "da": "ogni_pila(zona)", "da_zona": "raggi", "effetto": "nessuno", "nome": "raggio_apre_giu", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "raggi", "effetto": "nessuno", "nome": "raggio_su", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "raggi", "effetto": "nessuno", "nome": "raggio_giu", "op": "", "param": "scende,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "asso_su_vuota", "condizione2": "base_unica", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_apre_su", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "re_su_vuota", "condizione2": "base_unica", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_apre_giu", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi_giu", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_giu", "op": "", "param": "scende,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "raggi", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "raggi", "effetto": "nessuno", "nome": "raggio_su_raggio", "op": "", "param": "su_o_giu,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "raggi", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_su_raggio", "op": "o", "param": "su_o_giu,stesso_seme"}, {"a": "ogni_pila(zona)", "a_zona": "raggi", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_su_vuoto", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Max ribaltamenti", "max": 3, "min": 2, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Basi crescenti (dall'Asso)", "n": 4, "nome": "basi_su", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Basi decrescenti (dal Re)", "n": 4, "nome": "basi_giu", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Raggi", "n": 12, "nome": "raggi", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
