from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Seahaven_Towers_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 10 colonne da 5 carte (50 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 4 celle libere, 2 con una carta; 4 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna e l'ultima di ogni cella.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulle colonne in discesa per seme.\n"
        "- Gruppi di carte: sequenze ordinate, al massimo tante carte quante sono le celle vuote più una.\n"
        "- Posti vuoti: in una colonna vuota va solo un Re, o una sequenza che comincia con un Re; in una cella vuota qualsiasi carta, dalle colonne.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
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
                "nome": "celle",
                "tipo": "griglia",
                "etichetta": "Celle libere",
                "n": 4
            },
            {
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 10
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Seahaven_Towers_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SeahavenTowersWiz:
    """Logica di una singola partita a S_Seahaven_Towers_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.celle: list = [[] for _ in range(4)]  # 4 pile
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(10)]  # 10 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # colonne: per_pila (5)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 5])
            _pos += 5
        # celle: a_giro (2)
        for _i in range(2):  # una carta per pila, a giro
            self.celle[_i % len(self.celle)].append(_carte[_pos + _i])
        _pos += 2
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_seahaven_towers_wiz",
                    "data": {
                        "celle": [list(c) for c in getattr(self, "celle", [])],
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base         ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA cella_base           ogni_pila(zona)(celle) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA sequenza_colonna     sequenza(zona)(colonne) -> ogni_pila(zona)(colonne)  SE scende_stesso_seme o re_su_vuota  PAR libere(celle)  EFF nessuno
    # MOSSA cella_colonna        ogni_pila(zona)(celle) -> ogni_pila(zona)(colonne)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA colonna_cella        ogni_pila(zona)(colonne) -> ogni_pila(zona)(celle)  SE zona_vuota  EFF nessuno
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

    def _mosse_colonna_base(self, stato) -> list:
        """Mosse legali: colonna_base - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('colonna_base', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_cella_base(self, stato) -> list:
        """Mosse legali: cella_base - ogni_pila(zona)(celle) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('cella_base', _i_da, _k, _i_a))
        return mosse

    def _applica_cella_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _ordinata_sequenza_colonna(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j + 1]) == self._rango(_s[_j]) - 1) for _j in range(len(_s) - 1))

    def _mosse_sequenza_colonna(self, stato) -> list:
        """Mosse legali: sequenza_colonna - sequenza(zona)(colonne) -> ogni_pila(zona)(colonne) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte, lunga al
        # massimo 1 + le pile vuote di: celle
        _massimo = 1 + sum(1 for _v in self.celle if not _v)
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.colonne)
                     for _j in range(max(0, len(_p) - _massimo), len(_p))
                     if self._ordinata_sequenza_colonna(_p[_j:])]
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
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('sequenza_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_sequenza_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_cella_colonna(self, stato) -> list:
        """Mosse legali: cella_colonna - ogni_pila(zona)(celle) -> ogni_pila(zona)(colonne) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.celle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('cella_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_cella_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.celle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_cella(self, stato) -> list:
        """Mosse legali: colonna_cella - ogni_pila(zona)(colonne) -> ogni_pila(zona)(celle) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.celle))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('colonna_cella', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_cella(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.celle[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_colonna_base(stato)
        mosse += self._mosse_cella_base(stato)
        mosse += self._mosse_sequenza_colonna(stato)
        mosse += self._mosse_cella_colonna(stato)
        mosse += self._mosse_colonna_cella(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base':
            stato = self._applica_colonna_base(stato, mossa)
        elif tipo == 'cella_base':
            stato = self._applica_cella_base(stato, mossa)
        elif tipo == 'sequenza_colonna':
            stato = self._applica_sequenza_colonna(stato, mossa)
        elif tipo == 'cella_colonna':
            stato = self._applica_cella_colonna(stato, mossa)
        elif tipo == 'colonna_cella':
            stato = self._applica_colonna_cella(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'celle': [list(_p) for _p in self.celle],
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'colonne': [list(_p) for _p in self.colonne],
        }

    def _ripristina(self, salvato: dict):
        self.celle = [list(_p) for _p in salvato['celle']]
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.celle)), tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.colonne)),)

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
        for p, c in ((p, 0) for p in self.colonne):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_su) == self._rango(_sotto) - 1:
                    n += 1
        return n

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
    engine = GameEngine(game_class=SeahavenTowersWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Seahaven_Towers_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.81)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── celle (griglia) ──
    _celle_x0 = margin_x + int((12 - BB_X) * _sx)
    _celle_y0 = margin_y + int((12 - BB_Y) * _sy)
    _celle_w, _celle_h = int(118 * _sc), int(71 * _sc)
    _celle_dx, _celle_dy = max(_celle_w // 4, CARD_W + 4), 0
    _celle_nc, _celle_dr = 4, 0   # una sola fila
    celle_raw = data.get("celle", [])
    _celle_lst = celle_raw if isinstance(celle_raw, list) else []
    for _ci in range(4):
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

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((189 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(118 * _sc), int(71 * _sc)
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

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((101 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(296 * _sc), int(267 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 10, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 10, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(10):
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Celle libere: 4, di cui 2 occupate all'inizio. La pagina parla di «the two FreeCells» per le 2 carte avanzate, ma dice che il gioco è molto simile a FreeCell (4 celle) e che di solito le carte vanno al centro: si intendono le due celle centrali di quattro, come nella versione classica.", "Le 2 carte iniziali vanno nelle prime due celle anziché nelle due centrali: la pagina ammette qualsiasi disposizione e la posizione non cambia il gioco.", "Colonne vuote: solo un Re o una sequenza che inizia con un Re. La pagina cita anche una semplificazione che ammette qualsiasi carta o sequenza, non adottata.", "Basi per seme dall'Asso al Re, con vittoria quando sono complete: la pagina non le descrive e rimanda a FreeCell.", "Sequenze spostate insieme: al massimo celle libere + 1 carte, come in FreeCell; le colonne vuote non aumentano il limite. La pagina non lo specifica.", "Una carta messa sulle basi non torna sul tavolo (la pagina non lo dice).", "Sconfitta quando non ci sono più mosse utili (la pagina non la definisce)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 colonne da 5 carte (50 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 celle libere, 2 con una carta; 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna e l'ultima di ogni cella.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa per seme.\n- Gruppi di carte: sequenze ordinate, al massimo tante carte quante sono le celle vuote più una.\n- Posti vuoti: in una colonna vuota va solo un Re, o una sequenza che comincia con un Re; in una cella vuota qualsiasi carta, dalle colonne.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 colonne da 5 carte (50 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 celle libere, 2 con una carta; 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna e l'ultima di ogni cella.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa per seme.\n- Gruppi di carte: sequenze ordinate, al massimo tante carte quante sono le celle vuote più una.\n- Posti vuoti: in una colonna vuota va solo un Re, o una sequenza che comincia con un Re; in una cella vuota qualsiasi carta, dalle colonne.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Seahaven_Towers", "regole_non_esprimibili": [], "titolo": "Seahaven Towers", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Colonne vuote: solo un Re o una sequenza che inizia con un Re. La pagina cita anche una semplificazione che ammette qualsiasi carta o sequenza, non adottata.", "modifiche": [["m", "sequenza_colonna", {"condizione2": "zona_vuota", "op": "o"}], ["m", "cella_colonna", {"condizione2": "zona_vuota", "op": "o"}]], "frasi": [["Colonne vuote: solo un Re o una sequenza che inizia con un Re. La pagina cita anche una semplificazione che ammette qualsiasi carta o sequenza, non adottata.", "Risposta «No»: una colonna vuota accetta qualsiasi carta o sequenza."]]}, {"assunzione": "Sequenze spostate insieme: al massimo celle libere + 1 carte, come in FreeCell; le colonne vuote non aumentano il limite. La pagina non lo specifica.", "modifiche": [["m", "sequenza_colonna", {"param": "libere(celle,colonne)"}]], "frasi": [["Sequenze spostate insieme: al massimo celle libere + 1 carte, come in FreeCell; le colonne vuote non aumentano il limite. La pagina non lo specifica.", "Risposta «No»: contano anche le colonne vuote per il numero di carte spostate."]]}, {"assunzione": "Una carta messa sulle basi non torna sul tavolo (la pagina non lo dice).", "modifiche": [["cp", "sequenza_colonna", "sequenza_colonna_riporta", {"da": "base_del_seme(zona)", "da_zona": "basi"}]], "frasi": [["Una carta messa sulle basi non torna sul tavolo (la pagina non lo dice).", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}], "note": ["Basi per seme dall'Asso al Re, con vittoria quando sono complete: la pagina non le descrive e rimanda a FreeCell.", "Le 2 carte iniziali vanno nelle prime due celle anziché nelle due centrali: la pagina ammette qualsiasi disposizione e la posizione non cambia il gioco.", "Sconfitta quando non ci sono più mosse utili (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Celle libere", "nome": "celle", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 118, "x": 12, "y": 12}, {"h": 71, "label": "Basi", "nome": "basi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 189, "y": 12}, {"h": 267, "label": "Colonne", "nome": "colonne", "props": {"n": 10, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 101}], "distrib": [{"carte": 5, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 2, "coperte": "nessuna", "schema": "a_giro", "zona": "celle"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 colonne da 5 carte (50 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 celle libere, 2 con una carta; 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna e l'ultima di ogni cella.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa per seme.\n- Gruppi di carte: sequenze ordinate, al massimo tante carte quante sono le celle vuote più una.\n- Posti vuoti: in una colonna vuota va solo un Re, o una sequenza che comincia con un Re; in una cella vuota qualsiasi carta, dalle colonne.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Seahaven_Towers_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "cella_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "sequenza(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "sequenza_colonna", "op": "o", "param": "libere(celle)"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "celle", "effetto": "nessuno", "nome": "cella_colonna", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "celle", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_cella", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Celle libere", "n": 4, "nome": "celle", "tipo": "griglia"}, {"etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"etichetta": "Colonne", "n": 10, "nome": "colonne", "tipo": "colonne"}]}
