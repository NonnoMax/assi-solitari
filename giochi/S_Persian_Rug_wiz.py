from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Persian_Rug_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: un tappeto di 8 file da 8 carte (64 in tutto), alternate in verticale e in orizzontale, e 8 pile di riserva da 4 carte (32 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: quelle del tappeto con almeno un lato corto libero e l'ultima di ogni pila di riserva.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: dal tappeto alle pile di riserva, su una carta dello stesso seme che vale uno in più o in meno.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: Asso e Re non sono vicini; fra le pile di riserva non si spostano carte.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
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
                "nome": "basi_su",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti"
            },
            {
                "nome": "tappeto",
                "tipo": "griglia",
                "etichetta": "Trapunta",
                "n": 64,
                "disposizione": "trapunta"
            },
            {
                "nome": "basi_giu",
                "tipo": "basi_seme",
                "etichetta": "Basi decrescenti"
            },
            {
                "nome": "riserve",
                "tipo": "colonne",
                "etichetta": "Riserve",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Persian_Rug_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class PersianRugWiz:
    """Logica di una singola partita a S_Persian_Rug_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.tappeto: list = [[] for _ in range(64)]  # 64 pile
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
        self.riserve: list = [[] for _ in range(8)]  # 8 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_su: assi (1)
        for _s in self.basi_su:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_su[_s].append(_asso)
        # basi_giu: re (1)
        for _s in self.basi_giu:  # il re di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[-1], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_giu[_s].append(_asso)
        # tappeto: per_pila (1)
        for _i in range(len(self.tappeto)):
            self.tappeto[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # riserve: per_pila (4)
        for _i in range(len(self.riserve)):
            self.riserve[_i].extend(_carte[_pos:_pos + 4])
            _pos += 4
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_persian_rug_wiz",
                    "data": {
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "tappeto": [list(c) for c in getattr(self, "tappeto", [])],
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                        "riserve": [list(c) for c in getattr(self, "riserve", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA tappeto_base_su      ogni_pila(zona)(tappeto) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA tappeto_base_giu     ogni_pila(zona)(tappeto) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA riserva_base_su      ogni_pila(zona)(riserve) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riserva_base_giu     ogni_pila(zona)(riserve) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA tappeto_riserva      ogni_pila(zona)(tappeto) -> ogni_pila(zona)(riserve)  SE scende_stesso_seme o stesso_seme_sale  EFF nessuno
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

    def _mosse_tappeto_base_su(self, stato) -> list:
        """Mosse legali: tappeto_base_su - ogni_pila(zona)(tappeto) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tappeto) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('tappeto_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_tappeto_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tappeto[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _ammesse_tappeto_base_su(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _libera(_i):  # carte alternate verticali e orizzontali
            _r, _c = divmod(_i, 8)
            _g = self.tappeto
            if (_r + _c) % 2 == 0:
                return _r == 0 or _i + 8 >= len(_g) or not _g[_i - 8] or not _g[_i + 8]
            return _c == 0 or _c == 8 - 1 or not _g[_i - 1] or not _g[_i + 1]

        return [_m for _m in mosse
                if _libera(_m[1])]

    def _mosse_tappeto_base_giu(self, stato) -> list:
        """Mosse legali: tappeto_base_giu - ogni_pila(zona)(tappeto) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tappeto) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('tappeto_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_tappeto_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tappeto[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _ammesse_tappeto_base_giu(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _libera(_i):  # carte alternate verticali e orizzontali
            _r, _c = divmod(_i, 8)
            _g = self.tappeto
            if (_r + _c) % 2 == 0:
                return _r == 0 or _i + 8 >= len(_g) or not _g[_i - 8] or not _g[_i + 8]
            return _c == 0 or _c == 8 - 1 or not _g[_i - 1] or not _g[_i + 1]

        return [_m for _m in mosse
                if _libera(_m[1])]

    def _mosse_riserva_base_su(self, stato) -> list:
        """Mosse legali: riserva_base_su - ogni_pila(zona)(riserve) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserve) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserve[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_giu(self, stato) -> list:
        """Mosse legali: riserva_base_giu - ogni_pila(zona)(riserve) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserve) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('riserva_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserve[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_tappeto_riserva(self, stato) -> list:
        """Mosse legali: tappeto_riserva - ogni_pila(zona)(tappeto) -> ogni_pila(zona)(riserve) se scende_stesso_seme o stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.tappeto) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserve))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1):
                    mosse.append(('tappeto_riserva', _i_da, _k, _i_a))
        return mosse

    def _applica_tappeto_riserva(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tappeto[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserve[_i_a].extend(_carte)
        return stato

    def _ammesse_tappeto_riserva(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        def _libera(_i):  # carte alternate verticali e orizzontali
            _r, _c = divmod(_i, 8)
            _g = self.tappeto
            if (_r + _c) % 2 == 0:
                return _r == 0 or _i + 8 >= len(_g) or not _g[_i - 8] or not _g[_i + 8]
            return _c == 0 or _c == 8 - 1 or not _g[_i - 1] or not _g[_i + 1]

        return [_m for _m in mosse
                if _libera(_m[1])]

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_tappeto_base_su(self._mosse_tappeto_base_su(stato))
        mosse += self._ammesse_tappeto_base_giu(self._mosse_tappeto_base_giu(stato))
        mosse += self._mosse_riserva_base_su(stato)
        mosse += self._mosse_riserva_base_giu(stato)
        mosse += self._ammesse_tappeto_riserva(self._mosse_tappeto_riserva(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'tappeto_base_su':
            stato = self._applica_tappeto_base_su(stato, mossa)
        elif tipo == 'tappeto_base_giu':
            stato = self._applica_tappeto_base_giu(stato, mossa)
        elif tipo == 'riserva_base_su':
            stato = self._applica_riserva_base_su(stato, mossa)
        elif tipo == 'riserva_base_giu':
            stato = self._applica_riserva_base_giu(stato, mossa)
        elif tipo == 'tappeto_riserva':
            stato = self._applica_tappeto_riserva(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'tappeto': [list(_p) for _p in self.tappeto],
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
            'riserve': [list(_p) for _p in self.riserve],
        }

    def _ripristina(self, salvato: dict):
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.tappeto = [list(_p) for _p in salvato['tappeto']]
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}
        self.riserve = [list(_p) for _p in salvato['riserve']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_su.values()), tuple(map(tuple, self.tappeto)), tuple(tuple(_p) for _p in self.basi_giu.values()), tuple(map(tuple, self.riserve)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su.values()) + sum(len(p) for p in self.basi_giu.values()))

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
        return 0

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

    engine = GameEngine(game_class=PersianRugWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Persian_Rug_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 306, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.21), max(_sc, 1.8)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(40 * _sc), int(242 * _sc)
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // 4, CARD_W + 4), 0
    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila
    basi_su_raw = data.get("basi_su", {})
    _basi_su_nc, _basi_su_dr, _basi_su_dx = 1, CARD_H + 6, 0
    _semi_ord_basi_su = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_su):
        _p = basi_su_raw.get(_s, []) if isinstance(basi_su_raw, dict) \
            else (basi_su_raw[_i] if _i < len(basi_su_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_su_x0 + (_i % _basi_su_nc) * _basi_su_dx,
            "y":          _basi_su_y0 + (_i // _basi_su_nc) * _basi_su_dr + _i * _basi_su_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── tappeto (griglia) ──
    _tappeto_x0 = margin_x + int((53 - BB_X) * _sx)
    _tappeto_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tappeto_w, _tappeto_h = int(213 * _sc), int(256 * _sc)
    _tappeto_nc = 8   # pile per riga
    _tappeto_dx, _tappeto_dy = max(_tappeto_w // _tappeto_nc, CARD_W + 4), 0
    _tappeto_dr = max(_tappeto_h // 8, CARD_H + 4)   # passo tra le righe
    tappeto_raw = data.get("tappeto", [])
    _tappeto_lst = tappeto_raw if isinstance(tappeto_raw, list) else []
    _tappeto_passo = (CARD_W + CARD_H) // 2 + 3
    _tappeto_largo = 7 * _tappeto_passo + CARD_H
    _tappeto_sx = _tappeto_x0 + max(0, (_tappeto_w - _tappeto_largo) // 2)
    for _ci, _pila in enumerate(_tappeto_lst):
        _riga, _col = divmod(_ci, 8)
        _coricata = (_riga + _col) % 2 == 1
        _top = _pila[-1] if _pila else None
        nodi.append({
            "carta":      _top,
            "x":          _tappeto_sx + _col * _tappeto_passo + (0 if _coricata else (CARD_H - CARD_W) // 2),
            "y":          _tappeto_y0 + _riga * _tappeto_passo + ((CARD_H - CARD_W) // 2 if _coricata else 0),
            "coricata":   _coricata,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── basi_giu (basi_seme) ──
    _basi_giu_x0 = margin_x + int((278 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(40 * _sc), int(242 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 4, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", {})
    _basi_giu_nc, _basi_giu_dr, _basi_giu_dx = 1, CARD_H + 6, 0
    _semi_ord_basi_giu = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_giu):
        _p = basi_giu_raw.get(_s, []) if isinstance(basi_giu_raw, dict) \
            else (basi_giu_raw[_i] if _i < len(basi_giu_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_giu_x0 + (_i % _basi_giu_nc) * _basi_giu_dx,
            "y":          _basi_giu_y0 + (_i // _basi_giu_nc) * _basi_giu_dr + _i * _basi_giu_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── riserve (colonne) ──
    _riserve_x0 = margin_x + int((41 - BB_X) * _sx)
    _riserve_y0 = margin_y + int((279 - BB_Y) * _sy)
    _riserve_w, _riserve_h = int(236 * _sc), int(89 * _sc)
    _riserve_dx, _riserve_dy = max(_riserve_w // 8, CARD_W + 4), 0
    _riserve_nc, _riserve_dr = 8, 0   # una sola fila
    riserve_raw = data.get("riserve", [])
    _riserve_lst = riserve_raw if isinstance(riserve_raw, list) else []
    _riserve_cop = data.get("riserve_coperte", [0] * len(_riserve_lst))
    _riserve_sot = data.get("riserve_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
        _col = _riserve_lst[_ci] if _ci < len(_riserve_lst) else []
        _nc  = _riserve_cop[_ci] if _ci < len(_riserve_cop) else 0
        _ns  = _riserve_sot[_ci] if _ci < len(_riserve_sot) else 0
        _x   = _riserve_x0 + (_ci % _riserve_nc) * _riserve_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _riserve_y0 + (_ci // _riserve_nc) * _riserve_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _riserve_y0 + (_ci // _riserve_nc) * _riserve_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice solo che in Persian Rug le carte fuori dal tavolo vanno in riserve invece che in tallone e pozzo, senza dire quante né come. Si è deciso per 8 riserve scoperte da 4 carte, con la sola cima giocabile.", "Il gioco principale permette di costruire sul pozzo, su o giù per seme, con carte della trapunta. Senza pozzo, la stessa regola è applicata alle cime delle riserve.", "La costruzione sulle riserve non è circolare (il Re non va sull'Asso e viceversa): la pagina non lo dice.", "Le riserve vuote non si riempiono e non si spostano carte tra le riserve o tra le basi: la pagina non prevede queste mosse.", "Il ridistribuire il pozzo una volta non si applica, perché la variante non ha tallone né pozzo.", "Per lato corto «non a contatto con un'altra carta» si intende il posto adiacente vuoto in quella direzione oppure il bordo della trapunta."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: un tappeto di 8 file da 8 carte (64 in tutto), alternate in verticale e in orizzontale, e 8 pile di riserva da 4 carte (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: quelle del tappeto con almeno un lato corto libero e l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: dal tappeto alle pile di riserva, su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini; fra le pile di riserva non si spostano carte.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: un tappeto di 8 file da 8 carte (64 in tutto), alternate in verticale e in orizzontale, e 8 pile di riserva da 4 carte (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: quelle del tappeto con almeno un lato corto libero e l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: dal tappeto alle pile di riserva, su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini; fra le pile di riserva non si spostano carte.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Crazy_Quilt_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Persian Rug (variante di Crazy Quilt)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il gioco principale permette di costruire sul pozzo, su o giù per seme, con carte della trapunta. Senza pozzo, la stessa regola è applicata alle cime delle riserve.", "modifiche": [["-m", "tappeto_riserva"]], "frasi": [["Il gioco principale permette di costruire sul pozzo, su o giù per seme, con carte della trapunta. Senza pozzo, la stessa regola è applicata alle cime delle riserve.", "Risposta «No»: sulle riserve non si costruisce con le carte del tappeto."]]}, {"assunzione": "La costruzione sulle riserve non è circolare (il Re non va sull'Asso e viceversa): la pagina non lo dice.", "modifiche": [["m", "tappeto_riserva", {"condizione": "stesso_seme_adiacente_circolare", "op": "", "condizione2": ""}]], "frasi": [["La costruzione sulle riserve non è circolare (il Re non va sull'Asso e viceversa): la pagina non lo dice.", "Risposta «No»: sulle riserve il Re e l'Asso sono adiacenti."]]}], "note": ["Il ridistribuire il pozzo una volta non si applica, perché la variante non ha tallone né pozzo."]}, "builder_originale": null, "designer": [{"h": 242, "label": "Basi crescenti", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "colonna", "w": 40, "x": 12, "y": 12}, {"h": 256, "label": "Trapunta", "nome": "tappeto", "props": {"disposizione": "trapunta", "n": 64, "n_cols": 8, "n_rows": 8, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 213, "x": 53, "y": 12}, {"h": 242, "label": "Basi decrescenti", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "colonna", "w": 40, "x": 278, "y": 12}, {"h": 89, "label": "Riserve", "nome": "riserve", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 236, "x": 41, "y": 279}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_su"}, {"carte": 1, "coperte": "nessuna", "schema": "re", "zona": "basi_giu"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tappeto"}, {"carte": 4, "coperte": "nessuna", "schema": "per_pila", "zona": "riserve"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: un tappeto di 8 file da 8 carte (64 in tutto), alternate in verticale e in orizzontale, e 8 pile di riserva da 4 carte (32 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: quelle del tappeto con almeno un lato corto libero e l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: dal tappeto alle pile di riserva, su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: Asso e Re non sono vicini; fra le pile di riserva non si spostano carte.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Persian_Rug_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tappeto", "effetto": "nessuno", "nome": "tappeto_base_su", "op": "", "param": "| trapunta:8"}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "tappeto", "effetto": "nessuno", "nome": "tappeto_base_giu", "op": "", "param": "| trapunta:8"}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserve", "effetto": "nessuno", "nome": "riserva_base_su", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserve", "effetto": "nessuno", "nome": "riserva_base_giu", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "riserve", "condizione": "scende_stesso_seme", "condizione2": "stesso_seme_sale", "da": "ogni_pila(zona)", "da_zona": "tappeto", "effetto": "nessuno", "nome": "tappeto_riserva", "op": "o", "param": "| trapunta:8"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi crescenti", "nome": "basi_su", "tipo": "basi_seme"}, {"disposizione": "trapunta", "etichetta": "Trapunta", "n": 64, "nome": "tappeto", "tipo": "griglia"}, {"etichetta": "Basi decrescenti", "nome": "basi_giu", "tipo": "basi_seme"}, {"etichetta": "Riserve", "n": 8, "nome": "riserve", "tipo": "colonne"}]}
