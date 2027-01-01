from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Decade_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re valgono 10.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 3 carte in fila (3 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 49 carte coperte.\n"
        "- Altre zone: scarti, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della fila.\n"
        "- Eliminazioni: due o più carte vicine nella fila che insieme fanno 10, 20 o 30.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: la fila si stringe.\n"
        "- Uso del tallone: quando non si elimina più niente si aggiunge una carta in fondo alla fila.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono eliminate.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si pesca solo quando non ci sono eliminazioni; la prima e l'ultima carta della fila non sono vicine.\n"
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
                "nome": "fila",
                "tipo": "file_aperte",
                "etichetta": "Fila",
                "n": 1,
                "disposizione": "serpente"
            },
            {
                "nome": "scartate",
                "tipo": "scarti",
                "etichetta": "Scarti"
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
    "id": "analizzatore/S_Decade_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class DecadeWiz:
    """Logica di una singola partita a S_Decade_wiz."""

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
        self.fila: list = [[] for _ in range(1)]  # 1 pile
        self.scartate: list = []  # pila singola (carte uscite dal gioco)
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # fila: per_pila (3)
        for _i in range(len(self.fila)):
            self.fila[_i].extend(_carte[_pos:_pos + 3])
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
                    "type": "s_decade_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "fila": [list(c) for c in getattr(self, "fila", [])],
                        "scartate": list(getattr(self, "scartate", [])),
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA scarta_blocco        ogni_carta(zona)(fila) -> fuori_gioco(scartate)  SE blocco_somma  PAR 10,20,30  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> ogni_pila(zona)(fila)  SE nessuna_altra_mossa  EFF nessuno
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

    def _mosse_scarta_blocco(self, stato) -> list:
        """Mosse legali: scarta_blocco - carte vicine di fila con somma in (10, 20, 30)"""
        mosse = []
        for _i, _p in enumerate(self.fila):
            for _j in range(len(_p) - 1):
                _somma = min(self._rango(_p[_j]), 10)
                for _k in range(_j + 1, len(_p)):
                    _somma += min(self._rango(_p[_k]), 10)
                    if _somma in (10, 20, 30):
                        mosse.append(('scarta_blocco', (_i, _j), _k - _j + 1, None))
        return mosse

    def _applica_scarta_blocco(self, stato, mossa):
        _, (_i, _j), _k, _ = mossa
        self.scartate.extend(self.fila[_i][_j:_j + _k])
        del self.fila[_i][_j:_j + _k]
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di fila."""
        if self.tallone:
            return [('pesca', 'distribuisci', min(len(self.tallone), len(self.fila)), None)]
        return []

    def _applica_pesca(self, stato, mossa):
        for _i in range(mossa[2]):
            self.fila[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_scarta_blocco(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'scarta_blocco':
            stato = self._applica_scarta_blocco(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'fila': [list(_p) for _p in self.fila],
            'scartate': list(self.scartate),
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.fila = [list(_p) for _p in salvato['fila']]
        self.scartate = list(salvato['scartate'])
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.fila)), tuple(self.scartate), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scartate))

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
    engine = GameEngine(game_class=DecadeWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Decade_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.54), max(_sc, 0.81)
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

    # ── fila (file_aperte) ──
    _fila_x0 = margin_x + int((12 - BB_X) * _sx)
    _fila_y0 = margin_y + int((101 - BB_Y) * _sy)
    _fila_w, _fila_h = int(296 * _sc), int(267 * _sc)
    _fila_dx, _fila_dy = 0, max(_fila_h // 1, CARD_H // 2)
    _fila_nc, _fila_dr = 1, 0   # una sola fila
    fila_raw = data.get("fila", [])
    from core.geometria import serpente as _serpente, altezza_serpente as _alt_serpente
    _fila_lst = fila_raw if isinstance(fila_raw, list) else []
    _fila_larga = max(_fila_w, width - _fila_x0 - margin_x, CARD_W)
    _yf = _fila_y0
    for _fi in range(1):
        _fila = _fila_lst[_fi] if _fi < len(_fila_lst) else []
        if not _fila:
            nodi.append({"carta": None, "x": _fila_x0, "y": _yf, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        for _k, (_carta, (_x, _y)) in enumerate(zip(_fila, _serpente(len(_fila), _fila_x0, _yf,
                                                                     _fila_larga, CARD_W, CARD_H))):
            nodi.append({
                "carta":      _carta,
                "x":          int(_x),
                "y":          int(_y),
                "visibile":   True,
                "cliccabile": True,
                "vuoto":      False,
                "depth":      _k,
                "carte":      len(_fila) if _k == len(_fila) - 1 else 0,
            })
        _yf += int(_alt_serpente(max(1, len(_fila)), _fila_larga, CARD_W, CARD_H)) + 12

    # ── scartate (scarti) ──
    _scartate_x0 = margin_x + int((272 - BB_X) * _sx)
    _scartate_y0 = margin_y + int((12 - BB_Y) * _sy)
    _scartate_w, _scartate_h = int(40 * _sc), int(71 * _sc)
    _scartate_dx, _scartate_dy = max(_scartate_w // 5, CARD_W + 4), 0
    _scartate_nc, _scartate_dr = 5, 0   # una sola fila
    scartate_raw = data.get("scartate", [])
    _scartate_lst = scartate_raw if isinstance(scartate_raw, list) else []
    _scartate_top = _scartate_lst[-1] if _scartate_lst else None
    nodi.append({
        "carta":      _scartate_top,
        "x":          _scartate_x0,
        "y":          _scartate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _scartate_top is None,
        "depth":      len(_scartate_lst),
        "carte":      len(_scartate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((145 - BB_X) * _sx)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina pesca le prime 3 carte dal fondo del mazzo: con un mazzo mescolato equivale a distribuirle dalla cima.", "La pagina dice di ripetere gli scarti finché non ce ne sono più: lo scarto è considerato obbligatorio prima di pescare. Quando sono possibili più scarti, si assume che scelga il giocatore.", "Si segue la regola base, con almeno due carte consecutive e senza limite massimo; il limite di tre carte è indicato dalla pagina come variante.", "La fila non è circolare e non si usano le somme 5, 15, 25, 35 né le sette pile separate: sono varianti.", "La mossa di scarto nel JSON è solo un'approssimazione e non riproduce il gioco: prende due carte libere (ai capi della fila) con somma dei ranghi 10."], "avvisi": ["«blocco_somma» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re valgono 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 3 carte in fila (3 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 49 carte coperte.\n- Altre zone: scarti, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: due o più carte vicine nella fila che insieme fanno 10, 20 o 30.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: quando non si elimina più niente si aggiunge una carta in fondo alla fila.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si pesca solo quando non ci sono eliminazioni; la prima e l'ultima carta della fila non sono vicine.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re valgono 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 3 carte in fila (3 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 49 carte coperte.\n- Altre zone: scarti, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: due o più carte vicine nella fila che insieme fanno 10, 20 o 30.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: quando non si elimina più niente si aggiunge una carta in fondo alla fila.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si pesca solo quando non ci sono eliminazioni; la prima e l'ultima carta della fila non sono vicine.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Decade_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Decade (Ten-Twenty-Thirty)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La pagina dice di ripetere gli scarti finché non ce ne sono più: lo scarto è considerato obbligatorio prima di pescare. Quando sono possibili più scarti, si assume che scelga il giocatore.", "modifiche": [["m", "pesca", {"condizione": "sempre"}]], "frasi": [["La pagina dice di ripetere gli scarti finché non ce ne sono più: lo scarto è considerato obbligatorio prima di pescare. Quando sono possibili più scarti, si assume che scelga il giocatore.", "Risposta «No»: gli scarti sono facoltativi: si può pescare quando si vuole."]]}], "note": ["La fila non è circolare e non si usano le somme 5, 15, 25, 35 né le sette pile separate: sono varianti.", "La pagina pesca le prime 3 carte dal fondo del mazzo: con un mazzo mescolato equivale a distribuirle dalla cima."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 267, "label": "Fila", "nome": "fila", "props": {"disposizione": "serpente", "n": 1, "tipo_zona": "file_aperte"}, "tipo": "colonna", "w": 296, "x": 12, "y": 101}, {"h": 71, "label": "Scarti", "nome": "scartate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 272, "y": 12}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 145, "y": 12}], "distrib": [{"carte": 3, "coperte": "nessuna", "schema": "per_pila", "zona": "fila"}, {"carte": 49, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: Asso 1, le altre carte il loro numero; Fante, Donna e Re valgono 10.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 3 carte in fila (3 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 49 carte coperte.\n- Altre zone: scarti, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: due o più carte vicine nella fila che insieme fanno 10, 20 o 30.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: quando non si elimina più niente si aggiunge una carta in fondo alla fila.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si pesca solo quando non ci sono eliminazioni; la prima e l'ultima carta della fila non sono vicine.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Decade_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "scartate", "condizione": "blocco_somma", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "fila", "effetto": "nessuno", "nome": "scarta_blocco", "op": "", "param": "10,20,30"}, {"a": "ogni_pila(zona)", "a_zona": "fila", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"disposizione": "serpente", "etichetta": "Fila", "n": 1, "nome": "fila", "tipo": "file_aperte"}, {"etichetta": "Scarti", "nome": "scartate", "tipo": "scarti"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
