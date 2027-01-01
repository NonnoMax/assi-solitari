from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Poker_Squares_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo; se ne posano 25.\n"
        "- Ordine dei valori: dall'Asso al Re; nelle scale l'Asso vale sia prima del 2 sia dopo il Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una griglia vuota di 5 righe e 5 colonne.\n"
        "- Carte coperte: non applicabile.\n"
        "- Tallone: 52 carte coperte.\n"
        "- Altre zone: il posto della carta da posare, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: solo la carta appena girata.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: nessuno: una carta posata resta dov'è.\n"
        "- Gruppi di carte: no, una carta alla volta.\n"
        "- Posti vuoti: la carta girata va in un posto vuoto qualsiasi della griglia.\n"
        "- Uso del tallone: si gira una carta quando la precedente è stata posata; con «Carte per pescata» maggiore di 1 se ne girano di più e si posano a partire dall'ultima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: righe e colonne sono 10 mani di poker: scala reale 100 punti, scala colore 75, poker 50, full 25, colore 20, scala 15, tris 10, doppia coppia 5, coppia 2.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: almeno 200 punti in tutto a griglia piena.\n"
        "- Sconfitta: meno di 200 punti a griglia piena.\n"
        "- Risultato: punti che mancano a 200 (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si usa il punteggio americano; nella scelta dei posti il programma non tiene conto dei punti.\n"
        "- Regole non applicate: il punteggio inglese, la versione con le carte spostabili fino alla fine e quella per due giocatori."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 1},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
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
                "etichetta": "Carta da posare"
            },
            {
                "nome": "griglia",
                "tipo": "griglia",
                "etichetta": "Griglia 5×5",
                "n": 25
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Poker_Squares_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class PokerSquaresWiz:
    """Logica di una singola partita a S_Poker_Squares_wiz."""

    SOGLIA = 200  # punti che servono per vincere

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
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

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.griglia: list = [[] for _ in range(25)]  # 25 pile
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
                    "type": "s_poker_squares_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "griglia": [list(c) for c in getattr(self, "griglia", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA posa                 pozzo(pozzo) -> ogni_pila(zona)(griglia)  SE zona_vuota  EFF nessuno
    # MOSSA gira                 tallone(tallone) -> pozzo(pozzo)  SE zona_vuota  PAR 1  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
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

    def _mosse_posa(self, stato) -> list:
        """Mosse legali: posa - pozzo(pozzo) -> ogni_pila(zona)(griglia) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.griglia))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('posa', _i_da, _k, _i_a))
        return mosse

    def _applica_posa(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.griglia[_i_a].extend(_carte)
        return stato

    def _mosse_gira(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone and not self.pozzo:
            return [('gira', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_gira(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pozzo.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pozzo[::-1]
            self.pozzo.clear()
            self._giri_gira += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_posa(stato)
        mosse += self._mosse_gira(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'posa':
            stato = self._applica_posa(stato, mossa)
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'griglia': [list(_p) for _p in self.griglia],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.griglia = [list(_p) for _p in salvato['griglia']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.griglia)),)

    def _linee(self, griglia) -> list:
        """Carte di ogni riga e di ogni colonna della griglia quadrata."""
        n = round(len(griglia) ** 0.5)
        posti = [range(r * n, r * n + n) for r in range(n)] + [range(c, n * n, n) for c in range(n)]
        return [[griglia[i][-1] for i in linea if griglia[i]] for linea in posti]

    def _punti_poker(self, griglia) -> int:
        """Punti americani delle mani di poker di righe e colonne (l'Asso chiude anche le scale)."""
        totale = 0
        for mano in self._linee(griglia):
            quante = sorted((sum(c[0] == v for c in mano) for v in {c[0] for c in mano}), reverse=True)
            ranghi = sorted(self._rango(c) for c in mano)
            colore = len(mano) == 5 and len({c[1] for c in mano}) == 1
            reale = ranghi == [1, 10, 11, 12, 13]
            scala = len(mano) == 5 and len(set(ranghi)) == 5 and (ranghi[4] - ranghi[0] == 4 or reale)
            if scala and colore:
                totale += 100 if reale else 75
            elif quante[:1] == [4]:
                totale += 50
            elif quante[:2] == [3, 2]:
                totale += 25
            elif colore:
                totale += 20
            elif scala:
                totale += 15
            elif quante[:1] == [3]:
                totale += 10
            elif quante[:2] == [2, 2]:
                totale += 5
            elif quante[:1] == [2]:
                totale += 2
        return totale

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return self._risultato()  # nessuna zona di carte sistemate: vale il risultato

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: punti_poker(griglia:200)."""
        return max(0, self.SOGLIA - self._punti_poker(self.griglia))

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (False) and not (not mosse_totali) and mosse_totali:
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
            if False:  # vittoria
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
    engine = GameEngine(game_class=PokerSquaresWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Poker_Squares_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 17, 19, 243, 341
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.2), max(_sc, 0.85)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((17 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((104 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(64 * _sc)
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

    # ── griglia (griglia) ──
    _griglia_x0 = margin_x + int((77 - BB_X) * _sx)
    _griglia_y0 = margin_y + int((19 - BB_Y) * _sy)
    _griglia_w, _griglia_h = int(183 * _sc), int(341 * _sc)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice che le carte si posano una alla volta: si intende che ogni carta viene girata e vista prima di scegliere la casella, senza conoscere le successive.", "La carta può andare in qualsiasi casella vuota, anche non adiacente a quelle già occupate: la pagina non pone vincoli.", "La pagina presenta i due sistemi di punteggio senza indicarne uno predefinito: nella descrizione sono riportati entrambi, con le soglie di 200 (americano) e 70 (inglese) suggerite da Morehead e Mott-Smith.", "Nel gioco generato, a griglia piena viene ancora girata una carta, la ventiseiesima, che non si può posare e non conta.", "La variante Poker Shuffle (carte spostabili fino alla fine) e la variante a due giocatori non sono considerate.", "Il risultato è il numero di punti che mancano alla soglia (0 = vittoria). Il look-ahead non sceglie i posti in base ai punti.", "Si usa il punteggio americano."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo; se ne posano 25.\n- Ordine dei valori: dall'Asso al Re; nelle scale l'Asso vale sia prima del 2 sia dopo il Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una griglia vuota di 5 righe e 5 colonne.\n- Carte coperte: non applicabile.\n- Tallone: 52 carte coperte.\n- Altre zone: il posto della carta da posare, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: solo la carta appena girata.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: nessuno: una carta posata resta dov'è.\n- Gruppi di carte: no, una carta alla volta.\n- Posti vuoti: la carta girata va in un posto vuoto qualsiasi della griglia.\n- Uso del tallone: si gira una carta quando la precedente è stata posata; con «Carte per pescata» maggiore di 1 se ne girano di più e si posano a partire dall'ultima.\n- Giri del tallone: uno solo.\n- Regole particolari: righe e colonne sono 10 mani di poker: scala reale 100 punti, scala colore 75, poker 50, full 25, colore 20, scala 15, tris 10, doppia coppia 5, coppia 2.\n\n4. Condizione di vittoria\n- Vittoria: almeno 200 punti in tutto a griglia piena.\n- Sconfitta: meno di 200 punti a griglia piena.\n- Risultato: punti che mancano a 200 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si usa il punteggio americano; nella scelta dei posti il programma non tiene conto dei punti.\n- Regole non applicate: il punteggio inglese, la versione con le carte spostabili fino alla fine e quella per due giocatori.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo; se ne posano 25.\n- Ordine dei valori: dall'Asso al Re; nelle scale l'Asso vale sia prima del 2 sia dopo il Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una griglia vuota di 5 righe e 5 colonne.\n- Carte coperte: non applicabile.\n- Tallone: 52 carte coperte.\n- Altre zone: il posto della carta da posare, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: solo la carta appena girata.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: nessuno: una carta posata resta dov'è.\n- Gruppi di carte: no, una carta alla volta.\n- Posti vuoti: la carta girata va in un posto vuoto qualsiasi della griglia.\n- Uso del tallone: si gira una carta quando la precedente è stata posata; con «Carte per pescata» maggiore di 1 se ne girano di più e si posano a partire dall'ultima.\n- Giri del tallone: uno solo.\n- Regole particolari: righe e colonne sono 10 mani di poker: scala reale 100 punti, scala colore 75, poker 50, full 25, colore 20, scala 15, tris 10, doppia coppia 5, coppia 2.\n\n4. Condizione di vittoria\n- Vittoria: almeno 200 punti in tutto a griglia piena.\n- Sconfitta: meno di 200 punti a griglia piena.\n- Risultato: punti che mancano a 200 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si usa il punteggio americano; nella scelta dei posti il programma non tiene conto dei punti.\n- Regole non applicate: il punteggio inglese, la versione con le carte spostabili fino alla fine e quella per due giocatori.", "fonte": "https://en.wikipedia.org/wiki/Poker_squares", "regole_non_esprimibili": [], "titolo": "Poker Squares (Poker Solitaire)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Il risultato è il numero di punti che mancano alla soglia (0 = vittoria). Il look-ahead non sceglie i posti in base ai punti.", "Nel gioco generato, a griglia piena viene ancora girata una carta, la ventiseiesima, che non si può posare e non conta."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 17, "y": 19}, {"h": 64, "label": "Carta da posare", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 17, "y": 104}, {"h": 341, "label": "Griglia 5×5", "nome": "griglia", "props": {"n": 25, "n_cols": 5, "n_rows": 5, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 183, "x": 77, "y": 19}], "distrib": [{"carte": 52, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo; se ne posano 25.\n- Ordine dei valori: dall'Asso al Re; nelle scale l'Asso vale sia prima del 2 sia dopo il Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: una griglia vuota di 5 righe e 5 colonne.\n- Carte coperte: non applicabile.\n- Tallone: 52 carte coperte.\n- Altre zone: il posto della carta da posare, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: solo la carta appena girata.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: nessuno: una carta posata resta dov'è.\n- Gruppi di carte: no, una carta alla volta.\n- Posti vuoti: la carta girata va in un posto vuoto qualsiasi della griglia.\n- Uso del tallone: si gira una carta quando la precedente è stata posata; con «Carte per pescata» maggiore di 1 se ne girano di più e si posano a partire dall'ultima.\n- Giri del tallone: uno solo.\n- Regole particolari: righe e colonne sono 10 mani di poker: scala reale 100 punti, scala colore 75, poker 50, full 25, colore 20, scala 15, tris 10, doppia coppia 5, coppia 2.\n\n4. Condizione di vittoria\n- Vittoria: almeno 200 punti in tutto a griglia piena.\n- Sconfitta: meno di 200 punti a griglia piena.\n- Risultato: punti che mancano a 200 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si usa il punteggio americano; nella scelta dei posti il programma non tiene conto dei punti.\n- Regole non applicate: il punteggio inglese, la versione con le carte spostabili fino alla fine e quella per due giocatori.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Poker_Squares_wiz", "risultato": "punti_poker(griglia:200)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "griglia", "condizione": "zona_vuota", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "posa", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "zona_vuota", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 1, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta da posare", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Griglia 5×5", "n": 25, "nome": "griglia", "tipo": "griglia"}]}
