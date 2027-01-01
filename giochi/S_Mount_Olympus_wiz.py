from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Mount_Olympus_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: di 2 in 2: Asso, 3, 5, 7, 9, Fante, Re e 2, 4, 6, 8, 10, Donna.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 9 pile da una carta (9 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 79 carte coperte.\n"
        "- Altre zone: 16 basi, con gli 8 Assi e gli 8 2.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme dall'Asso al Re e due per seme dal 2 alla Donna, di 2 in 2; le carte non tornano indietro.\n"
        "- Spostamenti: sulle pile in discesa per seme, di 2 in 2.\n"
        "- Gruppi di carte: solo la sequenza ordinata intera, da una pila all'altra.\n"
        "- Posti vuoti: ricevono carte solo dal tallone.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni pila, anche se è vuota.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si può distribuire in qualsiasi momento.\n"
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
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "basi_assi",
                "tipo": "griglia",
                "etichetta": "Basi degli Assi",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "basi_due",
                "tipo": "griglia",
                "etichetta": "Basi dei 2",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Pile del tavolo",
                "n": 9
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Mount_Olympus_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class MountOlympusWiz:
    """Logica di una singola partita a S_Mount_Olympus_wiz."""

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
        self.tallone: list = []  # pila singola
        self.basi_assi: list = [[] for _ in range(8)]  # 8 pile
        self.basi_due: list = [[] for _ in range(8)]  # 8 pile
        self.colonne: list = [[] for _ in range(9)]  # 9 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_assi: assi (1)
        self._assi_aggiunti = 0  # assi che il mazzo non ha (mazzo senza assi)
        for _i, _p in enumerate(self.basi_assi):  # un asso per pila, semi a giro
            _s = self.SEMI[_i % len(self.SEMI)]
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
            else:
                _asso = (self.VALORI[0], _s)  # mazzo senza assi: l'asso si aggiunge
                self._assi_aggiunti += 1
            _p.append(_asso)
        # basi_due: scelte (1)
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
            self.basi_due[_i % len(self.basi_due)].append(_c)
        # colonne: per_pila (1)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_mount_olympus_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi_assi": [list(c) for c in getattr(self, "basi_assi", [])],
                        "basi_due": [list(c) for c in getattr(self, "basi_due", [])],
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base_assi    ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_assi)  SE costruzione  PAR sale,stesso_seme,passo:2  EFF nessuno
    # MOSSA colonna_base_due     ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_due)  SE costruzione  PAR sale,stesso_seme,passo:2  EFF nessuno
    # MOSSA sequenza             sequenza(zona)(colonne) -> ogni_pila(zona)(colonne)  SE costruzione  PAR scende,stesso_seme,passo:2  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(colonne)  SE sempre  EFF nessuno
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

    def _mosse_colonna_base_assi(self, stato) -> list:
        """Mosse legali: colonna_base_assi - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_assi) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_assi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 2:
                    mosse.append(('colonna_base_assi', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_assi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_assi[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_base_due(self, stato) -> list:
        """Mosse legali: colonna_base_due - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi_due) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi_due))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) - self._rango(_a_carta) == 2:
                    mosse.append(('colonna_base_due', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_due(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_due[_i_a].extend(_carte)
        return stato

    def _ordinata_sequenza(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j]) - self._rango(_s[_j + 1]) == 2) for _j in range(len(_s) - 1))

    def _mosse_sequenza(self, stato) -> list:
        """Mosse legali: sequenza - sequenza(zona)(colonne) -> ogni_pila(zona)(colonne) se costruzione"""
        mosse = []
        # Strategia: si sposta la sequenza ordinata più lunga in fondo a ogni pila
        # (così si scopre una carta o si svuota la pila). Per provare anche le
        # sequenze più corte: for _j in range(0, len(_p)) if self._ordinata_sequenza(_p[_j:])
        _sorgenti = []
        for _i, _p in enumerate(self.colonne):
            _j = next((_j for _j in range(0, len(_p))
                       if self._ordinata_sequenza(_p[_j:])), None)
            if _j is not None:
                _sorgenti.append((_i, _p, len(_p) - _j))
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
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_a_carta) - self._rango(_da_carta) == 2:
                    mosse.append(('sequenza', _i_da, _k, _i_a))
        return mosse

    def _applica_sequenza(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di colonne."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.colonne)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.colonne[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_colonna_base_assi(stato)
        mosse += self._mosse_colonna_base_due(stato)
        mosse += self._mosse_sequenza(stato)
        mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base_assi':
            stato = self._applica_colonna_base_assi(stato, mossa)
        elif tipo == 'colonna_base_due':
            stato = self._applica_colonna_base_due(stato, mossa)
        elif tipo == 'sequenza':
            stato = self._applica_sequenza(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi_assi': [list(_p) for _p in self.basi_assi],
            'basi_due': [list(_p) for _p in self.basi_due],
            'colonne': [list(_p) for _p in self.colonne],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi_assi = [list(_p) for _p in salvato['basi_assi']]
        self.basi_due = [list(_p) for _p in salvato['basi_due']]
        self.colonne = [list(_p) for _p in salvato['colonne']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.basi_assi)), tuple(map(tuple, self.basi_due)), tuple(map(tuple, self.colonne)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_assi) + sum(len(p) for p in self.basi_due) - self._assi_aggiunti)

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,colonne)."""
        return len(self.tallone) + sum(len(_p) for _p in self.colonne)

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
        for p, c in ((p, 0) for p in self.colonne):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and _su[1] == _sotto[1] and self._rango(_sotto) - self._rango(_su) == 2:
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

    engine = GameEngine(game_class=MountOlympusWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Mount_Olympus_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((279 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)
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

    # ── basi_assi (griglia) ──
    _basi_assi_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_assi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_assi_w, _basi_assi_h = int(296 * _sc), int(64 * _sc)
    _basi_assi_dx, _basi_assi_dy = max(_basi_assi_w // 8, CARD_W + 4), 0
    _basi_assi_nc, _basi_assi_dr = 8, 0   # una sola fila
    basi_assi_raw = data.get("basi_assi", [])
    _basi_assi_lst = basi_assi_raw if isinstance(basi_assi_raw, list) else []
    for _ci in range(8):
        _col = _basi_assi_lst[_ci] if _ci < len(_basi_assi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_assi_x0 + (_ci % _basi_assi_nc) * _basi_assi_dx,
            "y":          _basi_assi_y0 + (_ci // _basi_assi_nc) * _basi_assi_dr + _ci * _basi_assi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi_due (griglia) ──
    _basi_due_x0 = margin_x + int((12 - BB_X) * _sx)
    _basi_due_y0 = margin_y + int((83 - BB_Y) * _sy)
    _basi_due_w, _basi_due_h = int(296 * _sc), int(64 * _sc)
    _basi_due_dx, _basi_due_dy = max(_basi_due_w // 8, CARD_W + 4), 0
    _basi_due_nc, _basi_due_dr = 8, 0   # una sola fila
    basi_due_raw = data.get("basi_due", [])
    _basi_due_lst = basi_due_raw if isinstance(basi_due_raw, list) else []
    for _ci in range(8):
        _col = _basi_due_lst[_ci] if _ci < len(_basi_due_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_due_x0 + (_ci % _basi_due_nc) * _basi_due_dx,
            "y":          _basi_due_y0 + (_ci // _basi_due_nc) * _basi_due_dr + _ci * _basi_due_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((47 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((161 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(260 * _sc), int(206 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 9, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 9, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(9):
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si seguono le regole oggi più comuni, con lo spostamento di sequenze intere o parziali. La pagina dice che le regole originali tedesche (circa 1875) non parlano di sequenze né di distribuzione in stile Spider; la sezione «Rules» cita le sequenze intere e la sezione «Variations» anche quelle parziali.", "Le pile vuote si riempiono solo con le carte distribuite dal tallone: la pagina dice «spaces are not filled» e poi parla di riempire i buchi con le carte nuove.", "Si può distribuire in qualsiasi momento, anche con pile vuote e con altre mosse possibili.", "L'ultima distribuzione ha solo 7 carte (79 = 8 × 9 + 7), date alle prime 7 pile.", "Le carte non tornano dalle basi al tavolo e il tallone non si ridistribuisce.", "Sconfitta: tallone finito e nessuna mossa possibile (la pagina non la definisce).", "La V rovesciata è solo una disposizione grafica: le 9 pile sono disegnate in fila, come la pagina consente."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: di 2 in 2: Asso, 3, 5, 7, 9, Fante, Re e 2, 4, 6, 8, 10, Donna.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 9 pile da una carta (9 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 79 carte coperte.\n- Altre zone: 16 basi, con gli 8 Assi e gli 8 2.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: due per seme dall'Asso al Re e due per seme dal 2 alla Donna, di 2 in 2; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa per seme, di 2 in 2.\n- Gruppi di carte: solo la sequenza ordinata intera, da una pila all'altra.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni pila, anche se è vuota.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: di 2 in 2: Asso, 3, 5, 7, 9, Fante, Re e 2, 4, 6, 8, 10, Donna.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 9 pile da una carta (9 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 79 carte coperte.\n- Altre zone: 16 basi, con gli 8 Assi e gli 8 2.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: due per seme dall'Asso al Re e due per seme dal 2 alla Donna, di 2 in 2; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa per seme, di 2 in 2.\n- Gruppi di carte: solo la sequenza ordinata intera, da una pila all'altra.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni pila, anche se è vuota.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Mount_Olympus_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Mount Olympus", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte non tornano dalle basi al tavolo e il tallone non si ridistribuisce.", "modifiche": [["cp", "sequenza", "riporta_basi_assi", {"da": "base_del_seme(zona)", "da_zona": "basi_assi", "effetto": "nessuno"}], ["cp", "riporta_basi_assi", "riporta_basi_due", {"da": "base_del_seme(zona)", "da_zona": "basi_due", "effetto": "nessuno"}]], "frasi": [["Le carte non tornano dalle basi al tavolo e il tallone non si ridistribuisce.", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Le pile vuote si riempiono solo con le carte distribuite dal tallone: la pagina dice «spaces are not filled» e poi parla di riempire i buchi con le carte nuove.", "modifiche": [["m", "sequenza", {"condizione2": "zona_vuota", "op": "o"}]], "frasi": [["Le pile vuote si riempiono solo con le carte distribuite dal tallone: la pagina dice «spaces are not filled» e poi parla di riempire i buchi con le carte nuove.", "Risposta «No»: le pile vuote accettano qualsiasi carta."]]}, {"assunzione": "Si può distribuire in qualsiasi momento, anche con pile vuote e con altre mosse possibili.", "modifiche": [["q", "distribuisci", "ripiego"]], "frasi": [["Si può distribuire in qualsiasi momento, anche con pile vuote e con altre mosse possibili.", "Risposta «No»: si distribuisce solo quando non ci sono altre mosse."]]}, {"assunzione": "La V rovesciata è solo una disposizione grafica: le 9 pile sono disegnate in fila, come la pagina consente.", "modifiche": [["z", "colonne", {"disposizione": "figura:0.0,1.8,0,basso;1.1,1.35,0,basso;2.2,0.9,0,basso;3.3,0.45,0,basso;4.4,0.0,0,basso;5.5,0.45,0,basso;6.6,0.9,0,basso;7.7,1.35,0,basso;8.8,1.8,0,basso"}], ["t", "colonne", {"x": 12, "y": 160, "w": 296, "h": 230}], ["t", "tallone", {"x": 12, "y": 400}]], "frasi": [["La V rovesciata è solo una disposizione grafica: le 9 pile sono disegnate in fila, come la pagina consente.", "Risposta «No»: le 9 pile sono disposte a V rovesciata."]]}], "note": ["Sconfitta: tallone finito e nessuna mossa possibile (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 279}, {"h": 64, "label": "Basi degli Assi", "nome": "basi_assi", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 12}, {"h": 64, "label": "Basi dei 2", "nome": "basi_due", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 296, "x": 12, "y": 83}, {"h": 206, "label": "Pile del tavolo", "nome": "colonne", "props": {"n": 9, "tipo_zona": "colonne"}, "tipo": "riga", "w": 260, "x": 47, "y": 161}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi_assi"}, {"carte": 1, "coperte": "nessuna", "scelte": "2", "schema": "scelte", "zona": "basi_due"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 79, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: di 2 in 2: Asso, 3, 5, 7, 9, Fante, Re e 2, 4, 6, 8, 10, Donna.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 9 pile da una carta (9 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 79 carte coperte.\n- Altre zone: 16 basi, con gli 8 Assi e gli 8 2.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: due per seme dall'Asso al Re e due per seme dal 2 alla Donna, di 2 in 2; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa per seme, di 2 in 2.\n- Gruppi di carte: solo la sequenza ordinata intera, da una pila all'altra.\n- Posti vuoti: ricevono carte solo dal tallone.\n- Uso del tallone: si dà una carta scoperta a ogni pila, anche se è vuota.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Mount_Olympus_wiz", "risultato": "carte_in(tallone,colonne)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi_assi", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_assi", "op": "", "param": "sale,stesso_seme,passo:2"}, {"a": "ogni_pila(zona)", "a_zona": "basi_due", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_due", "op": "", "param": "sale,stesso_seme,passo:2"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "costruzione", "condizione2": "sempre", "da": "sequenza(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "sequenza", "op": "", "param": "scende,stesso_seme,passo:2"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi degli Assi", "n": 8, "nome": "basi_assi", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Basi dei 2", "n": 8, "nome": "basi_due", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Pile del tavolo", "n": 9, "nome": "colonne", "tipo": "colonne"}]}
