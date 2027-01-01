from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SENZA = ('2', '3', '4', '5', '6')  # valori tolti dal mazzo

GIOCO_INFO = {
    "nome": "S_Biscione_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n"
        "- Ordine dei valori: conta solo che valori o semi siano uguali.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: una fila a serpentina, vuota all'inizio.\n"
        "- Carte coperte: tutto il mazzo.\n"
        "- Tallone: tutto il mazzo.\n"
        "- Altre zone: carte eliminate, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle della fila.\n"
        "- Eliminazioni: una carta che sta fra due vicine dello stesso seme o valore.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: la fila si stringe.\n"
        "- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: finito il tallone, nella fila restano 7 carte o meno.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte rimaste oltre le 7 (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: quando ci sono più eliminazioni possibili il giocatore sceglie; l'eliminazione viene prima di una nuova carta.\n"
        "- Regole non applicate: la variante in cui la carta di mezzo si sovrappone alla prima, formando pacchetti."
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
                "nome": "scarti",
                "tipo": "scarti",
                "etichetta": "Carte eliminate"
            },
            {
                "nome": "banco",
                "tipo": "file_aperte",
                "etichetta": "Banco (serpentina)",
                "n": 1,
                "disposizione": "serpente"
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
    "id": "analizzatore/S_Biscione_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BiscioneWiz:
    """Logica di una singola partita a S_Biscione_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
        valori = [v for v in valori if v not in SENZA]  # mazzo ridotto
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
        self.scarti: list = []  # pila singola (carte uscite dal gioco)
        self.banco: list = [[] for _ in range(1)]  # 1 pile
        self.rimaste: int = 0  # contatore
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
                    "type": "s_biscione_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "scarti": list(getattr(self, "scarti", [])),
                        "banco": [list(c) for c in getattr(self, "banco", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA elimina              ogni_carta(zona)(banco) -> fuori_gioco(scarti)  SE seme_o_valore  PAR +2m  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> ogni_pila(zona)(banco)  SE sempre  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se n_carte_rimaste(7)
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

    def _mosse_elimina(self, stato) -> list:
        """Mosse legali: elimina - ogni_carta(zona)(banco) -> fuori_gioco(scarti)"""
        mosse = []
        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.banco)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _jj = _j + (2)  # la carta da confrontare, nella stessa pila
                _a_carta = _pila_da[_jj] if 0 <= _jj < len(_pila_da) else None
                if _a_carta is not None and (_da_carta[1] == _a_carta[1] or _da_carta[0] == _a_carta[0]):
                    mosse.append(('elimina', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_elimina(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.banco[_i_da]
        _carte = [_pila_da.pop(_j + 1)]  # esce la carta di mezzo tra le due
        self.scarti.extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di banco."""
        if self.tallone:
            return [('pesca', 'distribuisci', min(len(self.tallone), len(self.banco)), None)]
        return []

    def _applica_pesca(self, stato, mossa):
        for _i in range(mossa[2]):
            self.banco[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_elimina(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'elimina':
            stato = self._applica_elimina(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'scarti': list(self.scarti),
            'banco': [list(_p) for _p in self.banco],
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.scarti = list(salvato['scarti'])
        self.banco = [list(_p) for _p in salvato['banco']]
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.scarti), tuple(map(tuple, self.banco)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scarti))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste - 7."""
        return max(0, self._carte_rimaste() - 7)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() <= 7) and not (not mosse_totali) and mosse_totali:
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
            if self._carte_rimaste() <= 7:  # vittoria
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
    valori = [v for v in valori if v not in SENZA]
    engine = GameEngine(game_class=BiscioneWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Biscione_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 297, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.54), max(_sc, 0.68)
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

    # ── scarti (scarti) ──
    _scarti_x0 = margin_x + int((269 - BB_X) * _sx)
    _scarti_y0 = margin_y + int((12 - BB_Y) * _sy)
    _scarti_w, _scarti_h = int(40 * _sc), int(71 * _sc)
    _scarti_dx, _scarti_dy = max(_scarti_w // 5, CARD_W + 4), 0
    _scarti_nc, _scarti_dr = 5, 0   # una sola fila
    scarti_raw = data.get("scarti", [])
    _scarti_lst = scarti_raw if isinstance(scarti_raw, list) else []
    _scarti_top = _scarti_lst[-1] if _scarti_lst else None
    nodi.append({
        "carta":      _scarti_top,
        "x":          _scarti_x0,
        "y":          _scarti_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _scarti_top is None,
        "depth":      len(_scarti_lst),
        "carte":      len(_scarti_lst),   # numero di carte (opzione del tavolo)
    })

    # ── banco (file_aperte) ──
    _banco_x0 = margin_x + int((12 - BB_X) * _sx)
    _banco_y0 = margin_y + int((118 - BB_Y) * _sy)
    _banco_w, _banco_h = int(296 * _sc), int(249 * _sc)
    _banco_dx, _banco_dy = 0, max(_banco_h // 1, CARD_H // 2)
    _banco_nc, _banco_dr = 1, 0   # una sola fila
    banco_raw = data.get("banco", [])
    from core.geometria import serpente as _serpente, altezza_serpente as _alt_serpente
    _banco_lst = banco_raw if isinstance(banco_raw, list) else []
    _banco_larga = max(_banco_w, width - _banco_x0 - margin_x, CARD_W)
    _yf = _banco_y0
    for _fi in range(1):
        _fila = _banco_lst[_fi] if _fi < len(_banco_lst) else []
        if not _fila:
            nodi.append({"carta": None, "x": _banco_x0, "y": _yf, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        for _k, (_carta, (_x, _y)) in enumerate(zip(_fila, _serpente(len(_fila), _banco_x0, _yf,
                                                                     _banco_larga, CARD_W, CARD_H))):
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
        _yf += int(_alt_serpente(max(1, len(_fila)), _banco_larga, CARD_W, CARD_H)) + 12

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((145 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = data.get("rimaste_detto") or (rimaste_raw if isinstance(rimaste_raw, int) else 0)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Mazzo base da 32 carte (picchetto), reso con 52 carte senza i valori da 2 a 6; la pagina dà anche le soglie per 40 e 52 carte.", "Le carte si pongono in una sola fila a serpentina (disposizione «serpente»), perché la pagina lascia libero il numero di carte per riga.", "Si usa la versione base (carta di mezzo negli scarti), non la variante con i pacchetti.", "La pagina non definisce la sconfitta: si assume che la partita finisca quando non ci sono più mosse.", "Vittoria: restano in banco 7 carte o meno (criterio della pagina).", "Elimina la carta di mezzo tra due vicine dello stesso seme o valore; l'eliminazione ha la precedenza sulla distribuzione di una nuova carta.", "Vittoria: restano in banco 7 carte o meno (criterio della pagina).", "Elimina la carta di mezzo tra due vicine dello stesso seme o valore; l'eliminazione ha la precedenza sulla distribuzione di una nuova carta."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una fila a serpentina, vuota all'inizio.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: carte eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: una carta che sta fra due vicine dello stesso seme o valore.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: finito il tallone, nella fila restano 7 carte o meno.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste oltre le 7 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: quando ci sono più eliminazioni possibili il giocatore sceglie; l'eliminazione viene prima di una nuova carta.\n- Regole non applicate: la variante in cui la carta di mezzo si sovrappone alla prima, formando pacchetti.", "descrizione": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una fila a serpentina, vuota all'inizio.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: carte eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: una carta che sta fra due vicine dello stesso seme o valore.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: finito il tallone, nella fila restano 7 carte o meno.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste oltre le 7 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: quando ci sono più eliminazioni possibili il giocatore sceglie; l'eliminazione viene prima di una nuova carta.\n- Regole non applicate: la variante in cui la carta di mezzo si sovrappone alla prima, formando pacchetti.", "fonte": "testo incollato a mano", "regole_non_esprimibili": ["Variante con i pacchetti: la carta di mezzo si sovrappone alla prima e il pacchetto conta come la sua carta in cima."], "titolo": "Biscione", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Elimina la carta di mezzo tra due vicine dello stesso seme o valore; l'eliminazione ha la precedenza sulla distribuzione di una nuova carta.", "La pagina non definisce la sconfitta: si assume che la partita finisca quando non ci sono più mosse.", "Le carte si pongono in una sola fila a serpentina (disposizione «serpente»), perché la pagina lascia libero il numero di carte per riga.", "Vittoria: restano in banco 7 carte o meno (criterio della pagina)."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Carte eliminate", "nome": "scarti", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 269, "y": 12}, {"h": 249, "label": "Banco (serpentina)", "nome": "banco", "props": {"disposizione": "serpente", "n": 1, "tipo_zona": "file_aperte"}, "tipo": "colonna", "w": 296, "x": 12, "y": 118}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 145, "y": 12}], "distrib": [{"carte": 32, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "7"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: conta solo che valori o semi siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: una fila a serpentina, vuota all'inizio.\n- Carte coperte: tutto il mazzo.\n- Tallone: tutto il mazzo.\n- Altre zone: carte eliminate, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle della fila.\n- Eliminazioni: una carta che sta fra due vicine dello stesso seme o valore.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: la fila si stringe.\n- Uso del tallone: si aggiunge una carta alla volta in fondo alla fila.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: finito il tallone, nella fila restano 7 carte o meno.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste oltre le 7 (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: quando ci sono più eliminazioni possibili il giocatore sceglie; l'eliminazione viene prima di una nuova carta.\n- Regole non applicate: la variante in cui la carta di mezzo si sovrappone alla prima, formando pacchetti.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Biscione_wiz", "risultato": "carte_rimaste - 7", "semi": "cqfp", "senza": "2,3,4,5,6", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "scarti", "condizione": "seme_o_valore", "condizione2": "sempre", "da": "ogni_carta(zona)", "da_zona": "banco", "effetto": "nessuno", "nome": "elimina", "op": "", "param": "+2m"}, {"a": "ogni_pila(zona)", "a_zona": "banco", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carte eliminate", "nome": "scarti", "tipo": "scarti"}, {"disposizione": "serpente", "etichetta": "Banco (serpentina)", "n": 1, "nome": "banco", "tipo": "file_aperte"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
