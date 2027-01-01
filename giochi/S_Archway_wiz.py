from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Archway_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 colonne da 12 carte (48 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: riserva di 13 pile, una per valore, con le altre 48 carte; 8 basi, 4 con gli Assi e 4 con i Re.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna e tutte le carte della riserva.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle colonne non si costruisce e nella riserva non si rimette niente.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una colonna vuota va qualsiasi carta, dalla riserva o dalle altre colonne.\n"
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
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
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
                "nome": "riserva",
                "tipo": "file_aperte",
                "etichetta": "Riserva (dall'Asso al Re)",
                "n": 13
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 4
            },
            {
                "nome": "basi_su",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti (A→K)"
            },
            {
                "nome": "basi_giu",
                "tipo": "basi_seme",
                "etichetta": "Basi decrescenti (K→A)"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Archway_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class ArchwayWiz:
    """Logica di una singola partita a S_Archway_wiz."""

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
        self.riserva: list = [[] for _ in range(13)]  # 13 pile
        self.colonne: list = [[] for _ in range(4)]  # 4 pile
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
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
        # colonne: per_pila (12)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 12])
            _pos += 12
        # riserva: al_posto (1)
        for _c in _carte[_pos:]:  # ogni carta nella pila del suo valore
            _i = self._posto_della_carta(_c, len(self.riserva))
            if _i is not None:
                self.riserva[_i].append(_c)
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_archway_wiz",
                    "data": {
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base_su      ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA colonna_base_giu     ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA riserva_base_su      ogni_carta(zona)(riserva) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riserva_base_giu     ogni_carta(zona)(riserva) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme  EFF nessuno
    # MOSSA colonna_vuota        ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE zona_vuota  EFF nessuno
    # MOSSA riserva_colonna_vuota ogni_carta(zona)(riserva) -> ogni_pila(zona)(colonne)  SE zona_vuota  EFF nessuno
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

    def _posto_della_carta(self, carta, n_pile):
        # Pila che spetta alla carta: con una pila per seme e valore i semi sono in
        # fila (pile 0..k-1 il primo seme…); altrimenti la pila i è del valore i+1.
        r = self._rango(carta) - 1
        if n_pile >= len(self.SEMI) * (len(self.VALORI) - 1):
            k = n_pile // len(self.SEMI)
            return self.SEMI.index(carta[1]) * k + r if r < k else None
        return r if r < n_pile else None

    def _mosse_colonna_base_su(self, stato) -> list:
        """Mosse legali: colonna_base_su - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_su) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('colonna_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_base_giu(self, stato) -> list:
        """Mosse legali: colonna_base_giu - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('colonna_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_su(self, stato) -> list:
        """Mosse legali: riserva_base_su - ogni_carta(zona)(riserva) -> base_del_seme(zona)(basi_su)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.riserva)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_base_su', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_riserva_base_su(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = [_pila_da.pop(_j)]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_base_giu(self, stato) -> list:
        """Mosse legali: riserva_base_giu - ogni_carta(zona)(riserva) -> base_del_seme(zona)(basi_giu)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.riserva)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('riserva_base_giu', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_riserva_base_giu(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = [_pila_da.pop(_j)]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_vuota(self, stato) -> list:
        """Mosse legali: colonna_vuota - ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('colonna_vuota', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_vuota(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_colonna_vuota(self, stato) -> list:
        """Mosse legali: riserva_colonna_vuota - ogni_carta(zona)(riserva) -> ogni_pila(zona)(colonne)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.riserva)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riserva_colonna_vuota', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_riserva_colonna_vuota(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = [_pila_da.pop(_j)]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_colonna_base_su(stato)
        mosse += self._mosse_colonna_base_giu(stato)
        mosse += self._mosse_riserva_base_su(stato)
        mosse += self._mosse_riserva_base_giu(stato)
        mosse += self._mosse_colonna_vuota(stato)
        mosse += self._mosse_riserva_colonna_vuota(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base_su':
            stato = self._applica_colonna_base_su(stato, mossa)
        elif tipo == 'colonna_base_giu':
            stato = self._applica_colonna_base_giu(stato, mossa)
        elif tipo == 'riserva_base_su':
            stato = self._applica_riserva_base_su(stato, mossa)
        elif tipo == 'riserva_base_giu':
            stato = self._applica_riserva_base_giu(stato, mossa)
        elif tipo == 'colonna_vuota':
            stato = self._applica_colonna_vuota(stato, mossa)
        elif tipo == 'riserva_colonna_vuota':
            stato = self._applica_riserva_colonna_vuota(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'riserva': [list(_p) for _p in self.riserva],
            'colonne': [list(_p) for _p in self.colonne],
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
        }

    def _ripristina(self, salvato: dict):
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.riserva)), tuple(map(tuple, self.colonne)), tuple(tuple(_p) for _p in self.basi_su.values()), tuple(tuple(_p) for _p in self.basi_giu.values()),)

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

    engine = GameEngine(game_class=ArchwayWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Archway_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 346
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 2.15), max(_sc, 1.12)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── riserva (file_aperte) ──
    _riserva_x0 = margin_x + int((12 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(296 * _sc), int(105 * _sc)
    _riserva_dx, _riserva_dy = 0, max(_riserva_h // 13, CARD_H // 2)
    _riserva_nc, _riserva_dr = 13, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    for _fi in range(13):
        _fila = _riserva_lst[_fi] if _fi < len(_riserva_lst) else []
        _yf = _riserva_y0 + _fi * max(_riserva_dy, CARD_H + 8)
        _px = min(col_w, max(8, (max(_riserva_w, CARD_W) - CARD_W) // max(1, len(_fila) - 1)))
        if not _fila:
            nodi.append({"carta": None, "x": _riserva_x0, "y": _yf, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        for _k, _carta in enumerate(_fila):
            nodi.append({
                "carta":      _carta,
                "x":          _riserva_x0 + _k * _px,
                "y":          _yf,
                "visibile":   True,
                "cliccabile": True,
                "vuoto":      False,
                "depth":      _k,
                "carte":      len(_fila) if _k == len(_fila) - 1 else 0,
            })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((84 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((190 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(206 * _sc), int(168 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 4, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 4, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(4):
        _col = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []
        _nc  = _colonne_cop[_ci] if _ci < len(_colonne_cop) else 0
        _ns  = _colonne_sot[_ci] if _ci < len(_colonne_sot) else 0
        _x   = _colonne_x0 + (_ci % _colonne_nc) * _colonne_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr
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

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((84 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((126 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(100 * _sc), int(54 * _sc)
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // 4, CARD_W + 4), 0
    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila
    basi_su_raw = data.get("basi_su", {})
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

    # ── basi_giu (basi_seme) ──
    _basi_giu_x0 = margin_x + int((190 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((126 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(100 * _sc), int(54 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 4, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", {})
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le 48 carte della riserva vanno ciascuna nella pila del proprio valore (la pagina dice che ogni pila corrisponde a un valore): sono messe a posto subito, alla distribuzione, senza tallone.", "Tutte le carte della riserva sono visibili e disponibili, non solo quella in cima («Any reserve card can be moved»).", "Una colonna vuota accetta qualsiasi carta, dalla riserva o dalla cima di un'altra colonna (la pagina dice «any card»).", "Nessuna costruzione sulle colonne non vuote: la pagina non ne prevede.", "Non si spostano carte dalle colonne alla riserva: è la variante di «The Playing Card Kit», più facile, non adottata.", "Le carte sulle basi non si spostano più, né tra basi né verso le colonne (la pagina non lo prevede).", "La disposizione ad arco della riserva è resa con 13 file affiancate alle colonne, con le basi in basso a destra."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 colonne da 12 carte (48 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: riserva di 13 pile, una per valore, con le altre 48 carte; 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna e tutte le carte della riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne non si costruisce e nella riserva non si rimette niente.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una colonna vuota va qualsiasi carta, dalla riserva o dalle altre colonne.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 colonne da 12 carte (48 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: riserva di 13 pile, una per valore, con le altre 48 carte; 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna e tutte le carte della riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne non si costruisce e nella riserva non si rimette niente.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una colonna vuota va qualsiasi carta, dalla riserva o dalle altre colonne.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Archway_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Archway", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Una colonna vuota accetta qualsiasi carta, dalla riserva o dalla cima di un'altra colonna (la pagina dice «any card»).", "modifiche": [["m", "colonna_vuota", {"condizione": "re_su_vuota"}], ["m", "riserva_colonna_vuota", {"condizione": "re_su_vuota"}]], "frasi": [["Una colonna vuota accetta qualsiasi carta, dalla riserva o dalla cima di un'altra colonna (la pagina dice «any card»).", "Risposta «No»: in una colonna vuota va solo un Re."]]}, {"assunzione": "Non si spostano carte dalle colonne alla riserva: è la variante di «The Playing Card Kit», più facile, non adottata.", "modifiche": [["cp", "colonna_vuota", "colonna_vuota_in_riserva", {"a": "ogni_carta(zona)", "a_zona": "riserva", "condizione": "stesso_valore"}]], "frasi": [["Non si spostano carte dalle colonne alla riserva: è la variante di «The Playing Card Kit», più facile, non adottata.", "Risposta «No»: le carte delle colonne possono tornare nella riserva del loro valore."]]}, {"assunzione": "Tutte le carte della riserva sono visibili e disponibili, non solo quella in cima («Any reserve card can be moved»).", "modifiche": [["m", "riserva_base_su", {"da": "ogni_pila(zona)"}], ["m", "riserva_base_giu", {"da": "ogni_pila(zona)"}], ["m", "riserva_colonna_vuota", {"da": "ogni_pila(zona)"}]], "frasi": [["Tutte le carte della riserva sono visibili e disponibili, non solo quella in cima («Any reserve card can be moved»).", "Risposta «No»: di ogni pila della riserva è disponibile solo la carta in cima."]]}, {"assunzione": "Le carte sulle basi non si spostano più, né tra basi né verso le colonne (la pagina non lo prevede).", "modifiche": [["cp", "colonna_vuota", "colonna_vuota_riporta_basi_giu", {"da": "base_del_seme(zona)", "da_zona": "basi_giu", "effetto": "nessuno", "param": ""}], ["cp", "colonna_vuota", "colonna_vuota_riporta_basi_su", {"da": "base_del_seme(zona)", "da_zona": "basi_su", "effetto": "nessuno", "param": ""}]], "frasi": [["Le carte sulle basi non si spostano più, né tra basi né verso le colonne (la pagina non lo prevede).", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}], "note": ["Le 48 carte della riserva vanno ciascuna nella pila del proprio valore (la pagina dice che ogni pila corrisponde a un valore): sono messe a posto subito, alla distribuzione, senza tallone."]}, "builder_originale": null, "designer": [{"h": 105, "label": "Riserva (dall'Asso al Re)", "nome": "riserva", "props": {"n": 13, "tipo_zona": "file_aperte"}, "tipo": "riga", "w": 296, "x": 12, "y": 12}, {"h": 168, "label": "Colonne", "nome": "colonne", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 206, "x": 84, "y": 190}, {"h": 54, "label": "Basi crescenti (A→K)", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 100, "x": 84, "y": 126}, {"h": 54, "label": "Basi decrescenti (K→A)", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 100, "x": 190, "y": 126}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_su"}, {"carte": 1, "coperte": "nessuna", "schema": "re", "zona": "basi_giu"}, {"carte": 12, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 1, "coperte": "nessuna", "schema": "al_posto", "zona": "riserva"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 colonne da 12 carte (48 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: riserva di 13 pile, una per valore, con le altre 48 carte; 8 basi, 4 con gli Assi e 4 con i Re.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna e tutte le carte della riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne non si costruisce e nella riserva non si rimette niente.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una colonna vuota va qualsiasi carta, dalla riserva o dalle altre colonne.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Archway_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_su", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_giu", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_su", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_giu", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_vuota", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_colonna_vuota", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Riserva (dall'Asso al Re)", "n": 13, "nome": "riserva", "tipo": "file_aperte"}, {"etichetta": "Colonne", "n": 4, "nome": "colonne", "tipo": "colonne"}, {"etichetta": "Basi crescenti (A→K)", "nome": "basi_su", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti (K→A)", "nome": "basi_giu", "tipo": "basi_seme"}]}
