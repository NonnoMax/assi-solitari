from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Spiderette_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 7 colonne, da 1 a 7 carte (28 in tutto).\n"
        "- Carte coperte: tutte tranne l'ultima di ogni colonna.\n"
        "- Tallone: 24 carte coperte.\n"
        "- Altre zone: pila delle sequenze complete, vuota.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni colonna.\n"
        "- Eliminazioni: una sequenza completa per seme, dal Re all'Asso, esce dal gioco.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: sulle colonne in discesa, di qualsiasi seme.\n"
        "- Gruppi di carte: sequenze ordinate dello stesso seme, intere o in parte, da una colonna all'altra.\n"
        "- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni colonna, solo se nessuna è vuota.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 4 sequenze complete sono uscite.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: l'ultima distribuzione ha solo 3 carte, che vanno sulle prime 3 colonne.\n"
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
                "nome": "completate",
                "tipo": "scarti",
                "etichetta": "Serie completate"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Colonne",
                "n": 7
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
    "id": "analizzatore/S_Spiderette_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SpideretteWiz:
    """Logica di una singola partita a S_Spiderette_wiz."""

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
        self.completate: list = []  # pila singola (carte uscite dal gioco)
        self.colonne: list = [[] for _ in range(7)]  # 7 pile
        self.colonne_coperte: list = [0] * len(self.colonne)  # quante carte coperte in fondo a ogni pila
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # colonne: scala (1), coperte: tranne_ultima
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 1 + _i])
            _pos += 1 + _i
        self.colonne_coperte = [max(len(_p) - 1, 0) for _p in self.colonne]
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
                    "type": "s_spiderette_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "completate": list(getattr(self, "completate", [])),
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "colonne_coperte": list(self.colonne_coperte),
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA sequenza             sequenza(zona)(colonne) -> ogni_pila(zona)(colonne)  SE scende_seq_stesso_seme o zona_vuota  PAR tutte  EFF rimuovi_sequenza
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(colonne)  SE nessuna_pila_vuota  EFF rimuovi_sequenza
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

    def _rimuovi_sequenza(self, pila: list, coperte: int = 0) -> int:
        # Se la pila finisce con una sequenza completa scoperta (dal Re all'Asso,
        # stesso seme) la toglie: esce dal gioco. Restituisce le carte tolte.
        n = len(self.VALORI)
        if len(pila) - n < coperte or len(pila) < n:
            return 0
        coda = pila[-n:]
        if all(c[1] == coda[0][1] for c in coda) and \
                [self._rango(c) for c in coda] == list(range(n, 0, -1)):
            del pila[-n:]
            self.completate.extend(coda)
            return n
        return 0

    def _ordinata_sequenza(self, _s) -> bool:
        """True se ogni carta della sequenza segue la precedente."""
        return all((_s[_j] is not None and _s[_j + 1][1] == _s[_j][1] and self._rango(_s[_j + 1]) == self._rango(_s[_j]) - 1) for _j in range(len(_s) - 1))

    def _mosse_sequenza(self, stato) -> list:
        """Mosse legali: sequenza - sequenza(zona)(colonne) -> ogni_pila(zona)(colonne) se scende_seq_stesso_seme o zona_vuota"""
        mosse = []
        # Ogni sequenza ordinata in fondo a una pila, anche solo in parte
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.colonne)
                     for _j in range(self.colonne_coperte[_i], len(_p))
                     if self._ordinata_sequenza(_p[_j:])]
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
                if (_a_carta is not None and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None):
                    mosse.append(('sequenza', _i_da, _k, _i_a))
        return mosse

    def _applica_sequenza(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        if self._rimuovi_sequenza(self.colonne[_i_a], self.colonne_coperte[_i_a]):
            self.colonne_coperte[_i_a] = min(self.colonne_coperte[_i_a], max(len(self.colonne[_i_a]) - 1, 0))
        # Scopre la carta rimasta in cima, se era coperta
        self.colonne_coperte[_i_da] = min(self.colonne_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di colonne."""
        if self.tallone and all(self.colonne):
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.colonne)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.colonne[_i].append(self.tallone.pop())
            if self._rimuovi_sequenza(self.colonne[_i], self.colonne_coperte[_i]):
                self.colonne_coperte[_i] = min(self.colonne_coperte[_i], max(len(self.colonne[_i]) - 1, 0))
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_sequenza(stato)
        mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'sequenza':
            stato = self._applica_sequenza(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'completate': list(self.completate),
            'colonne': [list(_p) for _p in self.colonne],
            'rimaste': self.rimaste,
            'colonne_coperte': list(self.colonne_coperte),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.completate = list(salvato['completate'])
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.rimaste = salvato['rimaste']
        self.colonne_coperte = list(salvato['colonne_coperte'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.completate), tuple(map(tuple, self.colonne)), self.rimaste, tuple(self.colonne_coperte),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.completate))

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
        Conta soprattutto le carte sistemate, poi le carte coperte.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() - 10 * sum(self.colonne_coperte) + 2 * self._ordine()

    def _pile_vuote(self) -> int:
        """Pile vuote che impediscono di distribuire dal tallone."""
        return sum(not p for p in self.colonne)

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in zip(self.colonne, self.colonne_coperte):
            for i in range(max(c, 0) + 1, len(p)):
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
        riempiendo = False  # si stanno riempiendo le pile vuote per poter pescare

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
            # Per pescare non ci devono essere pile vuote: se no, si riempiono.
            vuote, riempie = self._pile_vuote(), None
            riempiendo = riempiendo if vuote else False
            salvato = self._salva()
            for mossa in mosse_totali:
                stato = self._applica_mossa(stato, mossa)
                chiave = self._chiave_posizione()
                if chiave not in viste:
                    if pesca is None and self._carte_tallone() != tallone:
                        pesca = mossa
                    if riempie is None and self._pile_vuote() < vuote:
                        riempie = mossa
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
            # Una volta cominciato, si riempiono tutte le pile vuote e poi si pesca:
            # altrimenti la mossa dopo svuoterebbe di nuovo la pila appena riempita.
            if riempiendo and pesca is not None:
                scelta, riempiendo = pesca, False
            elif fermo and pesca is not None:
                scelta = pesca
            elif (valore <= attuale or riempiendo or fermo) and riempie is not None and tallone:
                scelta, riempiendo = riempie, True
            else:
                riempiendo = False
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
    engine = GameEngine(game_class=SpideretteWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Spiderette_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 0.55), max(_sc, 0.75)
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

    # ── completate (scarti) ──
    _completate_x0 = margin_x + int((266 - BB_X) * _sx)
    _completate_y0 = margin_y + int((12 - BB_Y) * _sy)
    _completate_w, _completate_h = int(41 * _sc), int(71 * _sc)
    _completate_dx, _completate_dy = max(_completate_w // 5, CARD_W + 4), 0
    _completate_nc, _completate_dr = 5, 0   # una sola fila
    completate_raw = data.get("completate", [])
    _completate_lst = completate_raw if isinstance(completate_raw, list) else []
    _completate_top = _completate_lst[-1] if _completate_lst else None
    nodi.append({
        "carta":      _completate_top,
        "x":          _completate_x0,
        "y":          _completate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _completate_top is None,
        "depth":      len(_completate_lst),
        "carte":      len(_completate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((12 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((108 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(296 * _sc), int(259 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 7, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 7, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(7):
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((142 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = rimaste_raw if isinstance(rimaste_raw, int) else 0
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina descrive la Spiderette in una sola riga (un solo mazzo, disposizione del Klondike con 7 colonne da 1 a 7 carte): tutte le altre regole sono prese dallo Spider descritto nella stessa pagina.", "Solo l'ultima carta di ogni colonna è scoperta: la riga sulla Spiderette non lo dice; è la disposizione del Klondike e coincide con quella dello Spider.", "Le 24 carte non distribuite formano il tallone (ricavato: 52 - 28).", "Il tallone dà una carta per colonna: tre distribuzioni da 7 e un'ultima da 3 carte sulle prime 3 colonne da sinistra. La pagina non dice come si distribuisce l'ultima.", "Si distribuisce solo se nessuna delle 7 colonne è vuota, anche per l'ultima distribuzione da 3 carte: è la regola dello Spider nella pagina, applicata alla variante. La versione rilassata, che non lo richiede, non è usata.", "Sulle colonne si scende con qualsiasi seme, ma si spostano insieme solo carte dello stesso seme, anche una parte della sequenza, senza limite di numero.", "Una colonna vuota accetta qualsiasi carta o sequenza dello stesso seme (la pagina non lo dice; è la regola classica dello Spider).", "Una serie completa dal Re all'Asso dello stesso seme esce subito e in automatico dal tavolo. La pagina dice solo che lo scopo è togliere le carte dopo averle ordinate.", "Sconfitta: nessuna mossa possibile e tallone non distribuibile (la pagina non la definisce)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 7 colonne, da 1 a 7 carte (28 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni colonna.\n- Tallone: 24 carte coperte.\n- Altre zone: pila delle sequenze complete, vuota.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: una sequenza completa per seme, dal Re all'Asso, esce dal gioco.\n- Basi: non applicabile.\n- Spostamenti: sulle colonne in discesa, di qualsiasi seme.\n- Gruppi di carte: sequenze ordinate dello stesso seme, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si dà una carta scoperta a ogni colonna, solo se nessuna è vuota.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n\n4. Condizione di vittoria\n- Vittoria: le 4 sequenze complete sono uscite.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: l'ultima distribuzione ha solo 3 carte, che vanno sulle prime 3 colonne.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 7 colonne, da 1 a 7 carte (28 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni colonna.\n- Tallone: 24 carte coperte.\n- Altre zone: pila delle sequenze complete, vuota.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: una sequenza completa per seme, dal Re all'Asso, esce dal gioco.\n- Basi: non applicabile.\n- Spostamenti: sulle colonne in discesa, di qualsiasi seme.\n- Gruppi di carte: sequenze ordinate dello stesso seme, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si dà una carta scoperta a ogni colonna, solo se nessuna è vuota.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n\n4. Condizione di vittoria\n- Vittoria: le 4 sequenze complete sono uscite.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: l'ultima distribuzione ha solo 3 carte, che vanno sulle prime 3 colonne.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Spider_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Spiderette", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si distribuisce solo se nessuna delle 7 colonne è vuota, anche per l'ultima distribuzione da 3 carte: è la regola dello Spider nella pagina, applicata alla variante. La versione rilassata, che non lo richiede, non è usata.", "modifiche": [["m", "distribuisci", {"condizione": "sempre"}]], "frasi": [["Si distribuisce solo se nessuna delle 7 colonne è vuota, anche per l'ultima distribuzione da 3 carte: è la regola dello Spider nella pagina, applicata alla variante. La versione rilassata, che non lo richiede, non è usata.", "Risposta «No»: si può distribuire anche con colonne vuote."]]}, {"assunzione": "Sulle colonne si scende con qualsiasi seme, ma si spostano insieme solo carte dello stesso seme, anche una parte della sequenza, senza limite di numero.", "modifiche": [["m", "sequenza", {"param": ""}]], "frasi": [["Sulle colonne si scende con qualsiasi seme, ma si spostano insieme solo carte dello stesso seme, anche una parte della sequenza, senza limite di numero.", "Risposta «No»: una sequenza si sposta solo per intero."]]}, {"assunzione": "Solo l'ultima carta di ogni colonna è scoperta: la riga sulla Spiderette non lo dice; è la disposizione del Klondike e coincide con quella dello Spider.", "modifiche": [["d", "colonne", {"coperte": "nessuna"}]], "frasi": [["Solo l'ultima carta di ogni colonna è scoperta: la riga sulla Spiderette non lo dice; è la disposizione del Klondike e coincide con quella dello Spider.", "Risposta «No»: tutte le carte delle colonne sono scoperte."]]}], "note": ["La pagina descrive la Spiderette in una sola riga (un solo mazzo, disposizione del Klondike con 7 colonne da 1 a 7 carte): tutte le altre regole sono prese dallo Spider descritto nella stessa pagina.", "Le 24 carte non distribuite formano il tallone (ricavato: 52 - 28).", "Sconfitta: nessuna mossa possibile e tallone non distribuibile (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Serie completate", "nome": "completate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 41, "x": 266, "y": 12}, {"h": 259, "label": "Colonne", "nome": "colonne", "props": {"n": 7, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 108}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 142, "y": 12}], "distrib": [{"carte": 1, "coperte": "tranne_ultima", "schema": "scala", "zona": "colonne"}, {"carte": 24, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 7 colonne, da 1 a 7 carte (28 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni colonna.\n- Tallone: 24 carte coperte.\n- Altre zone: pila delle sequenze complete, vuota.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni colonna.\n- Eliminazioni: una sequenza completa per seme, dal Re all'Asso, esce dal gioco.\n- Basi: non applicabile.\n- Spostamenti: sulle colonne in discesa, di qualsiasi seme.\n- Gruppi di carte: sequenze ordinate dello stesso seme, intere o in parte, da una colonna all'altra.\n- Posti vuoti: in una colonna vuota va qualsiasi carta o sequenza.\n- Uso del tallone: si dà una carta scoperta a ogni colonna, solo se nessuna è vuota.\n- Giri del tallone: uno solo.\n- Regole particolari: la carta coperta che resta in fondo a una colonna si gira.\n\n4. Condizione di vittoria\n- Vittoria: le 4 sequenze complete sono uscite.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: l'ultima distribuzione ha solo 3 carte, che vanno sulle prime 3 colonne.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Spiderette_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "scende_seq_stesso_seme", "condizione2": "zona_vuota", "da": "sequenza(zona)", "da_zona": "colonne", "effetto": "rimuovi_sequenza", "nome": "sequenza", "op": "o", "param": "tutte"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "nessuna_pila_vuota", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "rimuovi_sequenza", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Serie completate", "nome": "completate", "tipo": "scarti"}, {"etichetta": "Colonne", "n": 7, "nome": "colonne", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
