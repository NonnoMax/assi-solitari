from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Accordion_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: conta solo che valori o semi siano uguali.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 52 carte in un'unica fila, ognuna è una pila.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima di ogni pila della fila.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: una pila va sopra quella subito a sinistra, o su quella tre posti a sinistra, se le due cime hanno lo stesso seme o valore.\n"
        "- Gruppi di carte: si muove sempre la pila intera.\n"
        "- Posti vuoti: la fila si stringe.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: resta una sola pila.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: pile rimaste oltre la prima (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: nessuna mossa è obbligatoria.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Pile rimaste oltre la prima", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "fila",
                "tipo": "file_aperte",
                "etichetta": "Fila",
                "n": 1,
                "disposizione": "serpente"
            },
            {
                "nome": "rimaste",
                "tipo": "contatore",
                "etichetta": "Carte in fila",
                "conta": "carte_rimaste"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Accordion_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class AccordionWiz:
    """Logica di una singola partita a S_Accordion_wiz."""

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
        self.fila: list = [[] for _ in range(1)]  # 1 pile
        self.rimaste: int = 0  # contatore
        self._uscite: list = []  # carte uscite dal gioco (eliminate)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # fila: in_fila (52)
        self.fila[0].extend(_carte[_pos:])  # in fila: la prima carta in fondo
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_accordion_wiz",
                    "data": {
                        "fila": [list(c) for c in getattr(self, "fila", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA sul_terzo            ogni_carta(zona)(fila) -> fuori_gioco()  SE seme_o_valore  PAR +3  EFF porta_al_posto
    # MOSSA sul_vicino           ogni_carta(zona)(fila) -> fuori_gioco()  SE seme_o_valore  PAR +1  EFF porta_al_posto
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se n_carte_rimaste(1)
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

    def _mosse_sul_terzo(self, stato) -> list:
        """Mosse legali: sul_terzo - ogni_carta(zona)(fila) -> fuori_gioco()"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.fila)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self._uscite)]
            for _i_a, _pila_a in _destinazioni:
                _jj = _j + (3)  # la carta da confrontare, nella stessa pila
                _a_carta = _pila_da[_jj] if 0 <= _jj < len(_pila_da) else None
                if _a_carta is not None and (_da_carta[1] == _a_carta[1] or _da_carta[0] == _a_carta[0]):
                    mosse.append(('sul_terzo', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_sul_terzo(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.fila[_i_da]
        _carte = [_pila_da.pop(_j)]
        self._uscite.extend(_carte)
        # La carta che era 3 posti più in là prende il posto di quella uscita
        _pila_da.insert(_j, _pila_da.pop(_j + 2))
        return stato

    def _mosse_sul_vicino(self, stato) -> list:
        """Mosse legali: sul_vicino - ogni_carta(zona)(fila) -> fuori_gioco()"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.fila)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self._uscite)]
            for _i_a, _pila_a in _destinazioni:
                _jj = _j + (1)  # la carta da confrontare, nella stessa pila
                _a_carta = _pila_da[_jj] if 0 <= _jj < len(_pila_da) else None
                if _a_carta is not None and (_da_carta[1] == _a_carta[1] or _da_carta[0] == _a_carta[0]):
                    mosse.append(('sul_vicino', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_sul_vicino(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.fila[_i_da]
        _carte = [_pila_da.pop(_j)]
        self._uscite.extend(_carte)
        # La carta che era 1 posti più in là prende il posto di quella uscita
        _pila_da.insert(_j, _pila_da.pop(_j + 0))
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_sul_terzo(stato)
        mosse += self._mosse_sul_vicino(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'sul_terzo':
            stato = self._applica_sul_terzo(stato, mossa)
        elif tipo == 'sul_vicino':
            stato = self._applica_sul_vicino(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'fila': [list(_p) for _p in self.fila],
            'rimaste': self.rimaste,
            '_uscite': list(self._uscite),
        }

    def _ripristina(self, salvato: dict):
        self.fila = [list(_p) for _p in salvato['fila']]
        self.rimaste = salvato['rimaste']
        self._uscite = list(salvato['_uscite'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.fila)), self.rimaste, tuple(self._uscite),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self._uscite))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste - 1."""
        return max(0, self._carte_rimaste() - 1)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() <= 1) and not (not mosse_totali) and mosse_totali:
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
            if self._carte_rimaste() <= 1:  # vittoria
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
    engine = GameEngine(game_class=AccordionWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Accordion_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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

    # ── fila (file_aperte) ──
    _fila_x0 = margin_x + int((12 - BB_X) * _sx)
    _fila_y0 = margin_y + int((65 - BB_Y) * _sy)
    _fila_w, _fila_h = int(296 * _sc), int(302 * _sc)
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
        "label":      "Carte in fila",
        "valore":     _rimaste_v,
        "x":          _rimaste_x0,
        "y":          _rimaste_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# >>> MOTORE-BT (scritto da «Confronta motori BT»: le simulazioni usano il motore
# BEF «Best-first (la posizione più promettente prima)» invece del look-ahead del gioco; per tornare al
# motore standard installa «Motore BT standard» o togli queste righe)
from core.motori_bt import usa_motore  # noqa: E402
usa_motore(AccordionWiz, 'best_first', regole_casuali=[])
# <<< MOTORE-BT


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si usa la versione moderna descritta nella sezione delle regole: tutte le carte sono distribuite subito e le mosse sono facoltative. La versione storica distribuisce una carta alla volta e, secondo alcuni autori, obbliga a muovere.", "La pagina cita come possibile criterio di vittoria anche il finire con cinque pile o meno (Sheinwold): si mantiene la regola principale, una sola pila.", "Di ogni pila conta solo la carta in cima: la carta coperta è trattata come uscita dal gioco e la carta mossa prende il suo posto nella fila.", "Nella partita a mano la mossa si indica sulla carta da coprire (quella più a sinistra)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 52 carte in un'unica fila, ognuna è una pila.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la cima di ogni pila della fila.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: una pila va sopra quella subito a sinistra, o su quella tre posti a sinistra, se le due cime hanno lo stesso seme o valore.\n- Gruppi di carte: si muove sempre la pila intera.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: resta una sola pila.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: pile rimaste oltre la prima (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: nessuna mossa è obbligatoria.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 52 carte in un'unica fila, ognuna è una pila.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la cima di ogni pila della fila.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: una pila va sopra quella subito a sinistra, o su quella tre posti a sinistra, se le due cime hanno lo stesso seme o valore.\n- Gruppi di carte: si muove sempre la pila intera.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: resta una sola pila.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: pile rimaste oltre la prima (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: nessuna mossa è obbligatoria.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Accordion_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Accordion (Fisarmonica)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Di ogni pila conta solo la carta in cima: la carta coperta è trattata come uscita dal gioco e la carta mossa prende il suo posto nella fila.", "Nella partita a mano la mossa si indica sulla carta da coprire (quella più a sinistra)."]}, "builder_originale": null, "designer": [{"h": 302, "label": "Fila", "nome": "fila", "props": {"disposizione": "serpente", "n": 1, "tipo_zona": "file_aperte"}, "tipo": "colonna", "w": 296, "x": 12, "y": 65}, {"h": 42, "label": "Carte in fila", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 142, "y": 12}], "distrib": [{"carte": 52, "coperte": "nessuna", "schema": "in_fila", "zona": "fila"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "1"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Pile rimaste oltre la prima", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 52 carte in un'unica fila, ognuna è una pila.\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la cima di ogni pila della fila.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: una pila va sopra quella subito a sinistra, o su quella tre posti a sinistra, se le due cime hanno lo stesso seme o valore.\n- Gruppi di carte: si muove sempre la pila intera.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: resta una sola pila.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: pile rimaste oltre la prima (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: nessuna mossa è obbligatoria.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "best_first", "n_mazzi": 1, "nome": "S_Accordion_wiz", "risultato": "carte_rimaste - 1", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "", "condizione": "seme_o_valore", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "fila", "effetto": "porta_al_posto", "nome": "sul_terzo", "op": "", "param": "+3"}, {"a": "fuori_gioco", "a_zona": "", "condizione": "seme_o_valore", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "fila", "effetto": "porta_al_posto", "nome": "sul_vicino", "op": "", "param": "+1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"disposizione": "serpente", "etichetta": "Fila", "n": 1, "nome": "fila", "tipo": "file_aperte"}, {"conta": "carte_rimaste", "etichetta": "Carte in fila", "nome": "rimaste", "tipo": "contatore"}]}
