from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Fourteens_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: conta solo che i valori siano uguali.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 25 posti in quadrato 5×5, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 27 carte coperte.\n"
        "- Altre zone: coppie eliminate, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle sul tavolo.\n"
        "- Eliminazioni: due carte dello stesso valore nella stessa riga o nella stessa colonna, anche non vicine.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si chiudono quando il giocatore compatta il quadrato.\n"
        "- Uso del tallone: quando si compatta, le carte scorrono verso l'inizio in ordine di lettura e il tallone riempie i posti rimasti in fondo.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono eliminate.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si può compattare anche quando restano coppie da eliminare.\n"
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
                "nome": "griglia",
                "tipo": "griglia",
                "etichetta": "Griglia",
                "n": 25
            },
            {
                "nome": "eliminate",
                "tipo": "scarti",
                "etichetta": "Coppie eliminate"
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
    "id": "analizzatore/S_Fourteens_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class FourteensWiz:
    """Logica di una singola partita a S_Fourteens_wiz."""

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
        self.griglia: list = [[] for _ in range(25)]  # 25 pile
        self.eliminate: list = []  # pila singola (carte uscite dal gioco)
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # griglia: per_pila (1)
        for _i in range(len(self.griglia)):
            self.griglia[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_fourteens_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "griglia": [list(c) for c in getattr(self, "griglia", [])],
                        "eliminate": list(getattr(self, "eliminate", [])),
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA coppia               coppia(zona)(griglia) -> fuori_gioco(eliminate)  SE stesso_valore e stessa_riga_o_colonna  PAR colonne:5  EFF nessuno
    # MOSSA compatta             tallone(tallone) -> ogni_pila(zona)(griglia)  SE sempre  EFF compatta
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

    def _mosse_coppia(self, stato) -> list:
        """Mosse legali: coppia - coppia(griglia) fuori dal gioco se stesso_valore e stessa_riga_o_colonna"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.griglia):
            if _p:
                _libere.append((('griglia', _i, -1), _p[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(_x[1][0], []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if (len({_c[0] for _c in _g}) == 1) and (len({_p[0] for _p, _ in _gr}) == 1 and (len({_p[1] // 5 for _p, _ in _gr}) == 1 or len({_p[1] % 5 for _p, _ in _gr}) == 1)):
                        mosse.append(('coppia', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.eliminate.append(_pila.pop(_pos))
        return stato

    def _mosse_compatta(self, stato) -> list:
        """Compatta griglia e riempie i posti in fondo con le carte di tallone."""
        _piene = [bool(_p) for _p in self.griglia]
        _buco = any(not _a and _b for _a, _b in zip(_piene, _piene[1:]))
        if _buco or (self.tallone and not all(_piene)):
            return [('compatta', 'compatta', min(len(self.tallone), _piene.count(False)), None)]
        return []

    def _applica_compatta(self, stato, mossa):
        _carte = [_c for _p in self.griglia for _c in _p]  # in ordine di lettura
        for _i, _p in enumerate(self.griglia):
            _p.clear()
            if _i < len(_carte):
                _p.append(_carte[_i])
            elif self.tallone:
                _p.append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_coppia(stato)
        mosse += self._mosse_compatta(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'coppia':
            stato = self._applica_coppia(stato, mossa)
        elif tipo == 'compatta':
            stato = self._applica_compatta(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'griglia': [list(_p) for _p in self.griglia],
            'eliminate': list(self.eliminate),
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.griglia = [list(_p) for _p in salvato['griglia']]
        self.eliminate = list(salvato['eliminate'])
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.griglia)), tuple(self.eliminate), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.eliminate))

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
    engine = GameEngine(game_class=FourteensWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Fourteens_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 17, 19, 286, 341
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.46), max(_sc, 0.88)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((17 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((19 - BB_Y) * _sy)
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

    # ── griglia (griglia) ──
    _griglia_x0 = margin_x + int((71 - BB_X) * _sx)
    _griglia_y0 = margin_y + int((19 - BB_Y) * _sy)
    _griglia_w, _griglia_h = int(177 * _sc), int(341 * _sc)
    _griglia_nc = 5   # pile per riga
    _griglia_dx, _griglia_dy = max(_griglia_w // _griglia_nc, CARD_W + 4), 0
    _griglia_dr = max(_griglia_h // 5, CARD_H + 4)   # passo tra le righe
    griglia_raw = data.get("griglia", [])
    _griglia_lst = griglia_raw if isinstance(griglia_raw, list) else []
    for _ci in range(25):
        _col = _griglia_lst[_ci] if _ci < len(_griglia_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _griglia_x0 + (_ci % _griglia_nc) * _griglia_dx,
            "y":          _griglia_y0 + (_ci // _griglia_nc) * _griglia_dr + _ci * _griglia_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── eliminate (scarti) ──
    _eliminate_x0 = margin_x + int((263 - BB_X) * _sx)
    _eliminate_y0 = margin_y + int((19 - BB_Y) * _sy)
    _eliminate_w, _eliminate_h = int(40 * _sc), int(64 * _sc)
    _eliminate_dx, _eliminate_dy = max(_eliminate_w // 5, CARD_W + 4), 0
    _eliminate_nc, _eliminate_dr = 5, 0   # una sola fila
    eliminate_raw = data.get("eliminate", [])
    _eliminate_lst = eliminate_raw if isinstance(eliminate_raw, list) else []
    _eliminate_top = _eliminate_lst[-1] if _eliminate_lst else None
    nodi.append({
        "carta":      _eliminate_top,
        "x":          _eliminate_x0,
        "y":          _eliminate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _eliminate_top is None,
        "depth":      len(_eliminate_lst),
        "carte":      len(_eliminate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((263 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((101 - BB_Y) * _sy)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le coppie sono di carte dello stesso valore, nonostante il nome «Fourteens»: la pagina dice che rispetto a Monte Carlo cambia solo la posizione (stessa riga o colonna invece che adiacenti), e che Aces Square abbina per seme «invece che per valore». La somma 14 è attribuita a un'altra variante, «Monte Carlo Fourteens».", "Nella stessa riga o colonna le due carte possono essere anche non vicine; le diagonali non valgono.", "Preparazione, compattamento e riempimento sono quelli di Monte Carlo (griglia 5×5, non la versione meno comune 5×4).", "Il compattamento segue l'ordine di lettura: le carte scorrono a sinistra e passano alla riga superiore quando c'è posto.", "Il compattamento si può fare anche quando restano coppie eliminabili («alcune o tutte»); il giocatore sceglie quando farlo.", "A tallone esaurito le carte rimaste continuano a compattarsi: la pagina non lo precisa, ma il processo si ripete finché si possono eliminare coppie.", "Sconfitta: restano carte e non è possibile alcuna mossa."], "avvisi": ["«stessa_riga_o_colonna» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 25 posti in quadrato 5×5, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 27 carte coperte.\n- Altre zone: coppie eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo.\n- Eliminazioni: due carte dello stesso valore nella stessa riga o nella stessa colonna, anche non vicine.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si chiudono quando il giocatore compatta il quadrato.\n- Uso del tallone: quando si compatta, le carte scorrono verso l'inizio in ordine di lettura e il tallone riempie i posti rimasti in fondo.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può compattare anche quando restano coppie da eliminare.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 25 posti in quadrato 5×5, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 27 carte coperte.\n- Altre zone: coppie eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo.\n- Eliminazioni: due carte dello stesso valore nella stessa riga o nella stessa colonna, anche non vicine.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si chiudono quando il giocatore compatta il quadrato.\n- Uso del tallone: quando si compatta, le carte scorrono verso l'inizio in ordine di lettura e il tallone riempie i posti rimasti in fondo.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può compattare anche quando restano coppie da eliminare.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Monte_Carlo_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Fourteens (variante di Monte Carlo)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il compattamento si può fare anche quando restano coppie eliminabili («alcune o tutte»); il giocatore sceglie quando farlo.", "modifiche": [["q", "compatta", "ripiego"]], "frasi": [["Il compattamento si può fare anche quando restano coppie eliminabili («alcune o tutte»); il giocatore sceglie quando farlo.", "Risposta «No»: si compatta solo quando non restano coppie."]]}], "note": ["Sconfitta: restano carte e non è possibile alcuna mossa."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 17, "y": 19}, {"h": 341, "label": "Griglia", "nome": "griglia", "props": {"n": 25, "n_cols": 5, "n_rows": 5, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 177, "x": 71, "y": 19}, {"h": 64, "label": "Coppie eliminate", "nome": "eliminate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 263, "y": 19}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 263, "y": 101}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "griglia"}, {"carte": 27, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 25 posti in quadrato 5×5, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 27 carte coperte.\n- Altre zone: coppie eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo.\n- Eliminazioni: due carte dello stesso valore nella stessa riga o nella stessa colonna, anche non vicine.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si chiudono quando il giocatore compatta il quadrato.\n- Uso del tallone: quando si compatta, le carte scorrono verso l'inizio in ordine di lettura e il tallone riempie i posti rimasti in fondo.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può compattare anche quando restano coppie da eliminare.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Fourteens_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "stesso_valore", "condizione2": "stessa_riga_o_colonna", "da": "coppia(zona)", "da_zona": "griglia", "effetto": "nessuno", "nome": "coppia", "op": "e", "param": "colonne:5"}, {"a": "ogni_pila(zona)", "a_zona": "griglia", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "compatta", "nome": "compatta", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Griglia", "n": 25, "nome": "griglia", "tipo": "griglia"}, {"etichetta": "Coppie eliminate", "nome": "eliminate", "tipo": "scarti"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
