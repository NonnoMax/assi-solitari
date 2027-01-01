from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Marco_Antonio_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: tre serie: 2, 3, 4 e Fante; 5, 6, 7 e Donna; 8, 9, 10 e Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: le 12 pile della M, con gli 8, i 5 e i 2 (12 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 40 carte coperte.\n"
        "- Altre zone: casella per gli Assi e le 9 caselle della A, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima di ogni casella della A.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: dalle caselle della A alle pile della M, per seme: 9, 10 e Re sugli 8; 6, 7 e Donna sui 5; 3, 4 e Fante sui 2; gli Assi nella loro casella.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una casella vuota della A va la carta girata.\n"
        "- Uso del tallone: si gira una carta alla volta e si mette in cima a una casella qualsiasi della A.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 12 serie sono complete e gli Assi sono nella loro casella.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non sistemate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: le caselle della A sono 9 e tengono quante carte si vuole; fra loro non si spostano carte.\n"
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
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "assi",
                "tipo": "pila",
                "etichetta": "Assi",
                "sistemate": True
            },
            {
                "nome": "otto",
                "tipo": "griglia",
                "etichetta": "Sugli 8: 9, 10, K",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "cinque",
                "tipo": "griglia",
                "etichetta": "Sui 5: 6, 7, Q",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "due",
                "tipo": "griglia",
                "etichetta": "Sui 2: 3, 4, J",
                "n": 4,
                "sistemate": True
            },
            {
                "nome": "lettera_a",
                "tipo": "griglia",
                "etichetta": "Lettera A",
                "n": 9
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Marco_Antonio_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class MarcoAntonioWiz:
    """Logica di una singola partita a S_Marco_Antonio_wiz."""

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
        self.tallone: list = []  # pila singola
        self.assi: list = []  # pila singola
        self.otto: list = [[] for _ in range(4)]  # 4 pile
        self.cinque: list = [[] for _ in range(4)]  # 4 pile
        self.due: list = [[] for _ in range(4)]  # 4 pile
        self.lettera_a: list = [[] for _ in range(9)]  # 9 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # otto: scelte (4)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('8', '', True)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.otto[_i % len(self.otto)].append(_c)
        # cinque: scelte (4)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('5', '', True)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.cinque[_i % len(self.cinque)].append(_c)
        # due: scelte (4)
        _scelte = []  # carte precise, tolte dal mazzo mescolato
        for _v, _s, _tutte in [('2', '', True)]:
            _j = _pos
            while _j < len(_carte):
                if _carte[_j][0] == _v and _s in ('', _carte[_j][1]):
                    _scelte.append(_carte.pop(_j))
                    if not _tutte:
                        break
                else:
                    _j += 1
        for _i, _c in enumerate(_scelte):  # una per pila
            self.due[_i % len(self.due)].append(_c)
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
                    "type": "s_marco_antonio_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "assi": list(getattr(self, "assi", [])),
                        "otto": [list(c) for c in getattr(self, "otto", [])],
                        "cinque": [list(c) for c in getattr(self, "cinque", [])],
                        "due": [list(c) for c in getattr(self, "due", [])],
                        "lettera_a": [list(c) for c in getattr(self, "lettera_a", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA asso                 ogni_pila(zona)(lettera_a) -> cima(zona)(assi)  SE valori_elenco e sempre  PAR 1  EFF nessuno
    # MOSSA su_otto              ogni_pila(zona)(lettera_a) -> ogni_pila(zona)(otto)  SE costruzione e sempre  PAR sale,stesso_seme,sequenza:8.9.10.K  EFF nessuno
    # MOSSA su_cinque            ogni_pila(zona)(lettera_a) -> ogni_pila(zona)(cinque)  SE costruzione e sempre  PAR sale,stesso_seme,sequenza:5.6.7.Q  EFF nessuno
    # MOSSA su_due               ogni_pila(zona)(lettera_a) -> ogni_pila(zona)(due)  SE costruzione e sempre  PAR sale,stesso_seme,sequenza:2.3.4.J  EFF nessuno
    # MOSSA pesca                cima(zona)(tallone) -> ogni_pila(zona)(lettera_a)  SE sempre e sempre  EFF nessuno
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

    def _mosse_asso(self, stato) -> list:
        """Mosse legali: asso - ogni_pila(zona)(lettera_a) -> cima(zona)(assi) se valori_elenco e sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.lettera_a) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.assi)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('1',)) and (True):
                    mosse.append(('asso', _i_da, _k, _i_a))
        return mosse

    def _applica_asso(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.lettera_a[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.assi.extend(_carte)
        return stato

    def _mosse_su_otto(self, stato) -> list:
        """Mosse legali: su_otto - ogni_pila(zona)(lettera_a) -> ogni_pila(zona)(otto) se costruzione e sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.lettera_a) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.otto))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and {'9': '8', '10': '9', 'K': '10'}.get(_da_carta[0]) == _a_carta[0]) and (True):
                    mosse.append(('su_otto', _i_da, _k, _i_a))
        return mosse

    def _applica_su_otto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.lettera_a[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.otto[_i_a].extend(_carte)
        return stato

    def _mosse_su_cinque(self, stato) -> list:
        """Mosse legali: su_cinque - ogni_pila(zona)(lettera_a) -> ogni_pila(zona)(cinque) se costruzione e sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.lettera_a) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.cinque))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and {'6': '5', '7': '6', 'Q': '7'}.get(_da_carta[0]) == _a_carta[0]) and (True):
                    mosse.append(('su_cinque', _i_da, _k, _i_a))
        return mosse

    def _applica_su_cinque(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.lettera_a[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.cinque[_i_a].extend(_carte)
        return stato

    def _mosse_su_due(self, stato) -> list:
        """Mosse legali: su_due - ogni_pila(zona)(lettera_a) -> ogni_pila(zona)(due) se costruzione e sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.lettera_a) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and {'3': '2', '4': '3', 'J': '4'}.get(_da_carta[0]) == _a_carta[0]) and (True):
                    mosse.append(('su_due', _i_da, _k, _i_a))
        return mosse

    def _applica_su_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.lettera_a[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.due[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Mosse legali: pesca - cima(zona)(tallone) -> ogni_pila(zona)(lettera_a) se sempre e sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.lettera_a))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (True) and (True):
                    mosse.append(('pesca', _i_da, _k, _i_a))
        return mosse

    def _applica_pesca(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.lettera_a[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_asso(stato)
        mosse += self._mosse_su_otto(stato)
        mosse += self._mosse_su_cinque(stato)
        mosse += self._mosse_su_due(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'asso':
            stato = self._applica_asso(stato, mossa)
        elif tipo == 'su_otto':
            stato = self._applica_su_otto(stato, mossa)
        elif tipo == 'su_cinque':
            stato = self._applica_su_cinque(stato, mossa)
        elif tipo == 'su_due':
            stato = self._applica_su_due(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'assi': list(self.assi),
            'otto': [list(_p) for _p in self.otto],
            'cinque': [list(_p) for _p in self.cinque],
            'due': [list(_p) for _p in self.due],
            'lettera_a': [list(_p) for _p in self.lettera_a],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.assi = list(salvato['assi'])
        self.otto = [list(_p) for _p in salvato['otto']]
        self.cinque = [list(_p) for _p in salvato['cinque']]
        self.due = [list(_p) for _p in salvato['due']]
        self.lettera_a = [list(_p) for _p in salvato['lettera_a']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.assi), tuple(map(tuple, self.otto)), tuple(map(tuple, self.cinque)), tuple(map(tuple, self.due)), tuple(map(tuple, self.lettera_a)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.assi) + sum(len(p) for p in self.otto) + sum(len(p) for p in self.cinque) + sum(len(p) for p in self.due))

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
    engine = GameEngine(game_class=MarcoAntonioWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Marco_Antonio_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 0.54), max(_sc, 0.92)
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

    # ── assi (pila) ──
    _assi_x0 = margin_x + int((145 - BB_X) * _sx)
    _assi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _assi_w, _assi_h = int(40 * _sc), int(64 * _sc)
    _assi_dx, _assi_dy = max(_assi_w // 5, CARD_W + 4), 0
    _assi_nc, _assi_dr = 5, 0   # una sola fila
    assi_raw = data.get("assi", [])
    _assi_lst = assi_raw if isinstance(assi_raw, list) else []
    _assi_top = _assi_lst[-1] if _assi_lst else None
    nodi.append({
        "carta":      _assi_top,
        "x":          _assi_x0,
        "y":          _assi_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _assi_top is None,
        "depth":      len(_assi_lst),
        "carte":      len(_assi_lst),   # numero di carte (opzione del tavolo)
    })

    # ── otto (griglia) ──
    _otto_x0 = margin_x + int((12 - BB_X) * _sx)
    _otto_y0 = margin_y + int((90 - BB_Y) * _sy)
    _otto_w, _otto_h = int(97 * _sc), int(106 * _sc)
    _otto_dx, _otto_dy = max(_otto_w // 4, CARD_W + 4), 0
    _otto_nc, _otto_dr = 4, 0   # una sola fila
    otto_raw = data.get("otto", [])
    _otto_lst = otto_raw if isinstance(otto_raw, list) else []
    for _ci in range(4):
        _col = _otto_lst[_ci] if _ci < len(_otto_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _otto_x0 + (_ci % _otto_nc) * _otto_dx,
            "y":          _otto_y0 + (_ci // _otto_nc) * _otto_dr + _ci * _otto_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── cinque (griglia) ──
    _cinque_x0 = margin_x + int((112 - BB_X) * _sx)
    _cinque_y0 = margin_y + int((90 - BB_Y) * _sy)
    _cinque_w, _cinque_h = int(97 * _sc), int(106 * _sc)
    _cinque_dx, _cinque_dy = max(_cinque_w // 4, CARD_W + 4), 0
    _cinque_nc, _cinque_dr = 4, 0   # una sola fila
    cinque_raw = data.get("cinque", [])
    _cinque_lst = cinque_raw if isinstance(cinque_raw, list) else []
    for _ci in range(4):
        _col = _cinque_lst[_ci] if _ci < len(_cinque_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _cinque_x0 + (_ci % _cinque_nc) * _cinque_dx,
            "y":          _cinque_y0 + (_ci // _cinque_nc) * _cinque_dr + _ci * _cinque_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── due (griglia) ──
    _due_x0 = margin_x + int((213 - BB_X) * _sx)
    _due_y0 = margin_y + int((90 - BB_Y) * _sy)
    _due_w, _due_h = int(94 * _sc), int(106 * _sc)
    _due_dx, _due_dy = max(_due_w // 4, CARD_W + 4), 0
    _due_nc, _due_dr = 4, 0   # una sola fila
    due_raw = data.get("due", [])
    _due_lst = due_raw if isinstance(due_raw, list) else []
    for _ci in range(4):
        _col = _due_lst[_ci] if _ci < len(_due_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _due_x0 + (_ci % _due_nc) * _due_dx,
            "y":          _due_y0 + (_ci // _due_nc) * _due_dr + _ci * _due_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── lettera_a (griglia) ──
    _lettera_a_x0 = margin_x + int((12 - BB_X) * _sx)
    _lettera_a_y0 = margin_y + int((218 - BB_Y) * _sy)
    _lettera_a_w, _lettera_a_h = int(296 * _sc), int(149 * _sc)
    _lettera_a_dx, _lettera_a_dy = max(_lettera_a_w // 9, CARD_W + 4), 0
    _lettera_a_nc, _lettera_a_dr = 9, 0   # una sola fila
    lettera_a_raw = data.get("lettera_a", [])
    _lettera_a_lst = lettera_a_raw if isinstance(lettera_a_raw, list) else []
    for _ci in range(9):
        _col = _lettera_a_lst[_ci] if _ci < len(_lettera_a_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _lettera_a_x0 + (_ci % _lettera_a_nc) * _lettera_a_dx,
            "y":          _lettera_a_y0 + (_ci // _lettera_a_nc) * _lettera_a_dr + _ci * _lettera_a_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La lettera A: il disegno della pagina è illeggibile (testo OCR corrotto). Si assumono 9 caselle, ognuna capace di una pila di carte scoperte; il numero reale e la forma sono ignoti.", "Le carte del tallone si posano una alla volta nelle caselle della A, a scelta del giocatore, e da una casella si prende solo la carta in cima. Gli spostamenti tra caselle della A non sono ammessi (la pagina non li menziona).", "Le sequenze sulla M salgono per seme saltando valori: 8-9-10-K, 5-6-7-Q, 2-3-4-J. Si assume che la sintassi «sequenza:8.9.10.K» includa la carta di partenza.", "Gli Assi vanno in un'unica casella senza distinzione di seme, in ordine qualsiasi; la pagina non dice se possano andarci direttamente dal tallone, quindi passano dalla A.", "Una sola smazzata: il tallone si usa una volta. Sconfitta: nessuna mossa possibile (la pagina non la definisce).", "Il risultato è il numero di carte non sistemate: le carte in M e le carte nella casella degli Assi contano come sistemate, quelle nel tallone e nella A no.", "La forma esatta della lettera A (numero e disposizione delle caselle) non è ricavabile dalla pagina: si assumono nove caselle in griglia."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: tre serie: 2, 3, 4 e Fante; 5, 6, 7 e Donna; 8, 9, 10 e Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: le 12 pile della M, con gli 8, i 5 e i 2 (12 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: casella per gli Assi e le 9 caselle della A, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: la cima di ogni casella della A.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: dalle caselle della A alle pile della M, per seme: 9, 10 e Re sugli 8; 6, 7 e Donna sui 5; 3, 4 e Fante sui 2; gli Assi nella loro casella.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una casella vuota della A va la carta girata.\n- Uso del tallone: si gira una carta alla volta e si mette in cima a una casella qualsiasi della A.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 12 serie sono complete e gli Assi sono nella loro casella.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le caselle della A sono 9 e tengono quante carte si vuole; fra loro non si spostano carte.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: tre serie: 2, 3, 4 e Fante; 5, 6, 7 e Donna; 8, 9, 10 e Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: le 12 pile della M, con gli 8, i 5 e i 2 (12 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: casella per gli Assi e le 9 caselle della A, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: la cima di ogni casella della A.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: dalle caselle della A alle pile della M, per seme: 9, 10 e Re sugli 8; 6, 7 e Donna sui 5; 3, 4 e Fante sui 2; gli Assi nella loro casella.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una casella vuota della A va la carta girata.\n- Uso del tallone: si gira una carta alla volta e si mette in cima a una casella qualsiasi della A.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 12 serie sono complete e gli Assi sono nella loro casella.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le caselle della A sono 9 e tengono quante carte si vuole; fra loro non si spostano carte.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Marco Antonio", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Il risultato è il numero di carte non sistemate: le carte in M e le carte nella casella degli Assi contano come sistemate, quelle nel tallone e nella A no."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Assi", "nome": "assi", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 145, "y": 12}, {"h": 106, "label": "Sugli 8: 9, 10, K", "nome": "otto", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 97, "x": 12, "y": 90}, {"h": 106, "label": "Sui 5: 6, 7, Q", "nome": "cinque", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 97, "x": 112, "y": 90}, {"h": 106, "label": "Sui 2: 3, 4, J", "nome": "due", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 94, "x": 213, "y": 90}, {"h": 149, "label": "Lettera A", "nome": "lettera_a", "props": {"n": 9, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 218}], "distrib": [{"carte": 4, "coperte": "nessuna", "scelte": "8", "schema": "scelte", "zona": "otto"}, {"carte": 4, "coperte": "nessuna", "scelte": "5", "schema": "scelte", "zona": "cinque"}, {"carte": 4, "coperte": "nessuna", "scelte": "2", "schema": "scelte", "zona": "due"}, {"carte": 40, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: tre serie: 2, 3, 4 e Fante; 5, 6, 7 e Donna; 8, 9, 10 e Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: le 12 pile della M, con gli 8, i 5 e i 2 (12 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: casella per gli Assi e le 9 caselle della A, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: la cima di ogni casella della A.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: dalle caselle della A alle pile della M, per seme: 9, 10 e Re sugli 8; 6, 7 e Donna sui 5; 3, 4 e Fante sui 2; gli Assi nella loro casella.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una casella vuota della A va la carta girata.\n- Uso del tallone: si gira una carta alla volta e si mette in cima a una casella qualsiasi della A.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 12 serie sono complete e gli Assi sono nella loro casella.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non sistemate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: le caselle della A sono 9 e tengono quante carte si vuole; fra loro non si spostano carte.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Marco_Antonio_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "assi", "condizione": "valori_elenco", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "lettera_a", "effetto": "nessuno", "nome": "asso", "op": "e", "param": "1"}, {"a": "ogni_pila(zona)", "a_zona": "otto", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "lettera_a", "effetto": "nessuno", "nome": "su_otto", "op": "e", "param": "sale,stesso_seme,sequenza:8.9.10.K"}, {"a": "ogni_pila(zona)", "a_zona": "cinque", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "lettera_a", "effetto": "nessuno", "nome": "su_cinque", "op": "e", "param": "sale,stesso_seme,sequenza:5.6.7.Q"}, {"a": "ogni_pila(zona)", "a_zona": "due", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "lettera_a", "effetto": "nessuno", "nome": "su_due", "op": "e", "param": "sale,stesso_seme,sequenza:2.3.4.J"}, {"a": "ogni_pila(zona)", "a_zona": "lettera_a", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "e", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Assi", "nome": "assi", "sistemate": true, "tipo": "pila"}, {"etichetta": "Sugli 8: 9, 10, K", "n": 4, "nome": "otto", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Sui 5: 6, 7, Q", "n": 4, "nome": "cinque", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Sui 2: 3, 4, J", "n": 4, "nome": "due", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Lettera A", "n": 9, "nome": "lettera_a", "tipo": "griglia"}]}
