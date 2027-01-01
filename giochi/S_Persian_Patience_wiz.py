from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SENZA = ('2', '3', '4', '5', '6')  # valori tolti dal mazzo
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Persian_Patience_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 64, due mazzi da 52 senza le carte dal 2 al 6.\n"
        "- Ordine dei valori: Asso, 7, 8, 9, 10, Fante, Donna, Re.\n"
        "- Opzioni: Ridistribuzioni (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 colonne da 8 carte (64 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulle colonne in discesa a colori alterni.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una colonna vuota va qualsiasi carta.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: quando non ci sono più mosse, o quelle rimaste girano solo in tondo, le carte delle colonne si mescolano e si ridistribuiscono a giro, fino a «Ridistribuzioni» volte.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 64 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 0, "max": 9, "default": 2},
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
                "nome": "basi_a",
                "tipo": "basi_seme",
                "etichetta": "Basi (prima serie)"
            },
            {
                "nome": "basi_b",
                "tipo": "basi_seme",
                "etichetta": "Basi (seconda serie)"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 8
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Persian_Patience_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class PersianPatienceWiz:
    """Logica di una singola partita a S_Persian_Patience_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, mazzo_fisso=None):
        valori = [v for v in valori if v not in SENZA]  # mazzo ridotto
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi_a: dict = {s: [] for s in semi}  # basi per seme
        self.basi_b: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(8)]  # 8 pile
        self._giri_ridistribuisci = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # colonne: per_pila (8)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 8])
            _pos += 8
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_persian_patience_wiz",
                    "data": {
                        "basi_a": {s: list(v) for s, v in getattr(self, "basi_a", {}).items()},
                        "basi_b": {s: list(v) for s, v in getattr(self, "basi_b", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base_a       ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_a)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA colonna_base_b       ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_b)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA colonna_colonna      ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE colore_alterno_scende o zona_vuota  EFF nessuno
    # MOSSA ridistribuisci       tutta(zona)(colonne) -> ogni_pila(zona)(colonne)  SE nessuna_altra_mossa  EFF ridistribuisci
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

    def _mosse_colonna_base_a(self, stato) -> list:
        """Mosse legali: colonna_base_a - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_a) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_a[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('colonna_base_a', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_a(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_a[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_base_b(self, stato) -> list:
        """Mosse legali: colonna_base_b - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_b) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_b[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('colonna_base_b', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_b(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_b[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_colonna(self, stato) -> list:
        """Mosse legali: colonna_colonna - ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne) se colore_alterno_scende o zona_vuota"""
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
                if (_a_carta is not None and self._colore_alterno_e_scende(_da_carta, _a_carta)) or (_a_carta is None):
                    mosse.append(('colonna_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_ridistribuisci(self, stato) -> list:
        """Mosse legali: ridistribuisci - tutte le carte di colonne -> ogni_pila(zona)(colonne)"""
        _carte = [_c for _p in self.colonne for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, None)]  # una sola mossa: tutte le pile
        for _i_a, _pila_a in _destinazioni:
            _a_carta = None
            if (True) and self._giri_ridistribuisci < self.N_ROUND:
                mosse.append(('ridistribuisci', None, len(_carte), _i_a))
        return mosse

    def _applica_ridistribuisci(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in self.colonne:
            _carte += _p
            _p.clear()
        self._rng.shuffle(_carte)
        for _p in self.colonne:
            _p.clear()
        for _i, _c in enumerate(_carte):  # una carta per pila, a giro
            self.colonne[_i % len(self.colonne)].append(_c)
        self._giri_ridistribuisci += 1
        return stato

    def _casuale(self, mossa) -> bool:
        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):
        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        return mossa[0] in ('ridistribuisci',)

    def _mosse_ordinarie(self, stato) -> list:
        mosse = []
        mosse += self._mosse_colonna_base_a(stato)
        mosse += self._mosse_colonna_base_b(stato)
        mosse += self._mosse_colonna_colonna(stato)
        return mosse

    def _solo_in_tondo(self, mosse, massimo: int = 200) -> bool:
        """True se si possono solo fare spostamenti che girano in tondo: da questa
        posizione e da quelle che ne seguono nessuna mossa migliora il risultato e ognuna
        si può rifare al contrario. Oltre `massimo` posizioni si risponde False."""
        inizio, risultato = self._salva(), self._risultato()
        viste, da_fare = {self._chiave_posizione()}, [inizio]
        try:
            while da_fare:
                posizione = da_fare.pop()
                self._ripristina(posizione)
                chiave = self._chiave_posizione()
                for _m in self._mosse_ordinarie(None):
                    self._applica_mossa(None, _m)
                    if self._risultato() < risultato:
                        return False  # si progredisce
                    nuova, dopo = self._chiave_posizione(), self._salva()
                    for _r in self._mosse_ordinarie(None):
                        self._applica_mossa(None, _r)
                        torna = self._chiave_posizione() == chiave
                        self._ripristina(dopo)
                        if torna:
                            break
                    else:
                        return False  # mossa senza ritorno: non è un giro a vuoto
                    if nuova not in viste:
                        if len(viste) >= massimo:
                            return False
                        viste.add(nuova)
                        da_fare.append(dopo)
                    self._ripristina(posizione)
            return True
        finally:
            self._ripristina(inizio)

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = self._mosse_ordinarie(stato)
        _dopo = self._mosse_ridistribuisci(stato)
        if _dopo and (not mosse or self._solo_in_tondo(mosse)):
            mosse += _dopo
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base_a':
            stato = self._applica_colonna_base_a(stato, mossa)
        elif tipo == 'colonna_base_b':
            stato = self._applica_colonna_base_b(stato, mossa)
        elif tipo == 'colonna_colonna':
            stato = self._applica_colonna_colonna(stato, mossa)
        elif tipo == 'ridistribuisci':
            stato = self._applica_ridistribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi_a': {_s: list(_p) for _s, _p in self.basi_a.items()},
            'basi_b': {_s: list(_p) for _s, _p in self.basi_b.items()},
            'colonne': [list(_p) for _p in self.colonne],
            '_giri_ridistribuisci': self._giri_ridistribuisci,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.basi_a = {_s: list(_p) for _s, _p in salvato['basi_a'].items()}
        self.basi_b = {_s: list(_p) for _s, _p in salvato['basi_b'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self._giri_ridistribuisci = salvato['_giri_ridistribuisci']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi_a.values()), tuple(tuple(_p) for _p in self.basi_b.values()), tuple(map(tuple, self.colonne)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_a.values()) + sum(len(p) for p in self.basi_b.values()))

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
        for p, c in ((p, 0) for p in self.colonne):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and self._colore_alterno_e_scende(_su, _sotto):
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
    valori = [v for v in valori if v not in SENZA]
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=PersianPatienceWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Persian_Patience_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 1.41), max(_sc, 0.81)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi_a (basi_seme) ──
    _basi_a_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_a_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_a_w, _basi_a_h = int(133 * _sc), int(71 * _sc)
    _basi_a_dx, _basi_a_dy = max(_basi_a_w // 4, CARD_W + 4), 0
    _basi_a_nc, _basi_a_dr = 4, 0   # una sola fila
    basi_a_raw = data.get("basi_a", {})
    _semi_ord_basi_a = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_a):
        _p = basi_a_raw.get(_s, []) if isinstance(basi_a_raw, dict) \
            else (basi_a_raw[_i] if _i < len(basi_a_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_a_x0 + (_i % _basi_a_nc) * _basi_a_dx,
            "y":          _basi_a_y0 + (_i // _basi_a_nc) * _basi_a_dr + _i * _basi_a_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_b (basi_seme) ──
    _basi_b_x0 = margin_x + int((174 - BB_X) * _sx)
    _basi_b_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_b_w, _basi_b_h = int(133 * _sc), int(71 * _sc)
    _basi_b_dx, _basi_b_dy = max(_basi_b_w // 4, CARD_W + 4), 0
    _basi_b_nc, _basi_b_dr = 4, 0   # una sola fila
    basi_b_raw = data.get("basi_b", {})
    _semi_ord_basi_b = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_b):
        _p = basi_b_raw.get(_s, []) if isinstance(basi_b_raw, dict) \
            else (basi_b_raw[_i] if _i < len(basi_b_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_b_x0 + (_i % _basi_b_nc) * _basi_b_dx,
            "y":          _basi_b_y0 + (_i // _basi_b_nc) * _basi_b_dr + _i * _basi_b_dy,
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
    _colonne_dx, _colonne_dy = max(_colonne_w // 8, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 8, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(8):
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Il mazzo da picchetto non è disponibile: come approssimazione si usano due mazzi da 40 carte (Asso–7, J, Q, K; 80 carte) in 8 colonne da 10 invece di 64 carte in 8 colonne da 8. Il gioco generato non è quindi Persian Patience e le sue statistiche non valgono per l'originale.", "Le carte sono distribuite tutte scoperte: la pagina non lo dice, ma il gioco è classificato tra quelli a carte scoperte.", "Le 8 basi sono due serie da 4, una base per seme in ciascuna: la pagina dice solo di costruire gli otto Assi per seme.", "Le carte già sulle basi non tornano sulle colonne: la pagina non lo prevede.", "Nella ridistribuzione le carte rimaste si danno una per colonna a giro: la pagina dice solo «in otto pile».", "La ridistribuzione avviene solo quando non ci sono altre mosse. Anche lo spostamento di una carta in una colonna vuota conta come mossa, mentre nel gioco vero il giocatore può decidere di fermarsi prima.", "La pagina dice che la partita finisce «molto dopo» la terza distribuzione: si intende quando non restano più mosse utili.", "Anche una distribuzione dopo la quale non si fa nessuna mossa conta fra le tre."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 64, due mazzi da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: Asso, 7, 8, 9, 10, Fante, Donna, Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da 8 carte (64 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa a colori alterni.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una colonna vuota va qualsiasi carta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: quando non ci sono più mosse, o quelle rimaste girano solo in tondo, le carte delle colonne si mescolano e si ridistribuiscono a giro, fino a «Ridistribuzioni» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 64 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 64, due mazzi da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: Asso, 7, 8, 9, 10, Fante, Donna, Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da 8 carte (64 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa a colori alterni.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una colonna vuota va qualsiasi carta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: quando non ci sono più mosse, o quelle rimaste girano solo in tondo, le carte delle colonne si mescolano e si ridistribuiscono a giro, fino a «Ridistribuzioni» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 64 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Persian_Patience", "regole_non_esprimibili": [], "titolo": "Persian Patience (Solitario persiano)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte già sulle basi non tornano sulle colonne: la pagina non lo prevede.", "modifiche": [["cp", "colonna_colonna", "riporta_basi_a", {"da": "base_del_seme(zona)", "da_zona": "basi_a", "effetto": "nessuno"}], ["cp", "riporta_basi_a", "riporta_basi_b", {"da": "base_del_seme(zona)", "da_zona": "basi_b", "effetto": "nessuno"}]], "frasi": [["Le carte già sulle basi non tornano sulle colonne: la pagina non lo prevede.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Le carte sono distribuite tutte scoperte: la pagina non lo dice, ma il gioco è classificato tra quelli a carte scoperte.", "modifiche": [["d", "colonne", {"coperte": "tranne_ultima"}]], "frasi": [["Le carte sono distribuite tutte scoperte: la pagina non lo dice, ma il gioco è classificato tra quelli a carte scoperte.", "Risposta «No»: solo l'ultima carta di ogni pila è scoperta."]]}]}, "builder_originale": null, "designer": [{"h": 71, "label": "Basi (prima serie)", "nome": "basi_a", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 133, "x": 12, "y": 12}, {"h": 71, "label": "Basi (seconda serie)", "nome": "basi_b", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 133, "x": 174, "y": 12}, {"h": 267, "label": "Colonne", "nome": "colonne", "props": {"n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 101}, {"h": 35, "label": "Ridistribuisci", "nome": "pulsante_ridistribuisci", "props": {"azione": "ridistribuisci"}, "tipo": "pulsante", "w": 23, "x": 148, "y": 26}], "distrib": [{"carte": 8, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 64, due mazzi da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: Asso, 7, 8, 9, 10, Fante, Donna, Re.\n- Opzioni: Ridistribuzioni (2).\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da 8 carte (64 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle colonne in discesa a colori alterni.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una colonna vuota va qualsiasi carta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: quando non ci sono più mosse, o quelle rimaste girano solo in tondo, le carte delle colonne si mescolano e si ridistribuiscono a giro, fino a «Ridistribuzioni» volte.\n\n4. Condizione di vittoria\n- Vittoria: le 64 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Persian_Patience_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "senza": "2,3,4,5,6", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_a", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_a", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_b", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_b", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "colore_alterno_scende", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_colonna", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "colonne", "effetto": "ridistribuisci", "nome": "ridistribuisci", "op": "", "param": "|in_tondo"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 2, "etichetta": "Ridistribuzioni", "max": 9, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Basi (prima serie)", "nome": "basi_a", "tipo": "basi_seme"}, {"etichetta": "Basi (seconda serie)", "nome": "basi_b", "tipo": "basi_seme"}, {"etichetta": "Colonne", "n": 8, "nome": "colonne", "tipo": "colonne"}]}
