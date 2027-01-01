from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_TriPeaks_a_giro_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re, in giro: Asso e Re sono vicini.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: tre picchi affiancati, in file da 3, 6, 9 e 10 carte (28 in tutto).\n"
        "- Carte coperte: quelle dei picchi coperte da altre carte.\n"
        "- Tallone: 23 carte coperte.\n"
        "- Altre zone: pila degli scarti, con una carta.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: quelle dei picchi non coperte da altre carte.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: sugli scarti, su una carta che vale uno in più o in meno, di qualsiasi seme.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: quando non ci sono altre mosse, si gira una carta sugli scarti.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: una carta dei picchi si gira quando non è più coperta.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: i tre picchi sono vuoti.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte rimaste nei picchi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: il punteggio su più mani."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 6, "default": 2},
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
                "nome": "picchi",
                "tipo": "tripeaks",
                "etichetta": "Picchi"
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "scarti",
                "tipo": "scarti",
                "etichetta": "Scarti"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_TriPeaks_a_giro_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class TriPeaksAGiroWiz:
    """Logica di una singola partita a S_TriPeaks_a_giro_wiz."""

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
        self.picchi: list = []  # lista di liste [tripeaks]
        self.tallone: list = []  # pila singola
        self.scarti: list = []  # pila singola (carte uscite dal gioco)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # picchi: tripeaks (4)
        for _r in range(4 - 1):  # tre picchi: la fila _r ha 3 * (_r + 1) carte
            self.picchi.append(list(_carte[_pos:_pos + 3 * (_r + 1)]))
            _pos += 3 * (_r + 1)
        self.picchi.append(list(_carte[_pos:_pos + 3 * (4 - 1) + 1]))  # la base è condivisa
        _pos += 3 * (4 - 1) + 1
        # scarti: n_carte (1)
        self.scarti.extend(_carte[_pos:_pos + 1])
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
                    "type": "s_tripeaks_a_giro_wiz",
                    "data": {
                        "picchi": [list(riga) for riga in getattr(self, "picchi", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                        "scarti": list(getattr(self, "scarti", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA gioca_su_scarti      esposta(zona)(picchi) -> cima(zona)(scarti)  SE adiacente_rango_circolare  EFF nessuno
    # MOSSA pesca                cima(zona)(tallone) -> cima(zona)(scarti)  SE nessuna_altra_mossa  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se zona_vuota(picchi)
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

    @staticmethod
    def _libera_piramide(piramide, r, c) -> bool:
        # TriPeaks: la carta (r, c) è libera se i due posti della fila sotto che la coprono
        # sono vuoti; l'ultima fila (la base) è sempre libera.
        file = len(piramide)
        if r + 1 >= file:
            return True
        picco, k = divmod(c, r + 1)
        a = picco * (r + 2) + k if r + 2 < file else picco * (file - 1) + k
        return piramide[r + 1][a] is None and piramide[r + 1][a + 1] is None

    def _mosse_gioca_su_scarti(self, stato) -> list:
        """Mosse legali: gioca_su_scarti - esposta(zona)(picchi) -> cima(zona)(scarti)"""
        mosse = []
        _sorgenti = [(_r, _riga, _c) for _r, _riga in enumerate(self.picchi)
                     for _c in range(len(_riga))
                     if _riga[_c] is not None and self._libera_piramide(self.picchi, _r, _c)]
        for _i_da, _pila_da, _j in _sorgenti:
            _da_carta = _pila_da[_j]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1):
                    mosse.append(('gioca_su_scarti', (_i_da, _j), 1, _i_a))
        return mosse

    def _applica_gioca_su_scarti(self, stato, mossa):
        _, (_i_da, _j), _k, _i_a = mossa
        _pila_da = self.picchi[_i_da]
        _carte = [_pila_da[_j]]
        _pila_da[_j] = None  # il posto resta vuoto: si liberano le carte sopra
        self.scarti.extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Mosse legali: pesca - cima(zona)(tallone) -> cima(zona)(scarti) se nessuna_altra_mossa"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.scarti)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('pesca', _i_da, _k, _i_a))
        return mosse

    def _applica_pesca(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scarti.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_gioca_su_scarti(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'gioca_su_scarti':
            stato = self._applica_gioca_su_scarti(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'picchi': [list(_p) for _p in self.picchi],
            'tallone': list(self.tallone),
            'scarti': list(self.scarti),
        }

    def _ripristina(self, salvato: dict):
        self.picchi = [list(_p) for _p in salvato['picchi']]
        self.tallone = list(salvato['tallone'])
        self.scarti = list(salvato['scarti'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.picchi)), tuple(self.tallone), tuple(self.scarti),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scarti))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(picchi)."""
        return sum(_c is not None for _r in self.picchi for _c in _r)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (all(_c is None for _r in self.picchi for _c in _r)) and not (not mosse_totali) and mosse_totali:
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
            if all(_c is None for _r in self.picchi for _c in _r):  # vittoria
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
    engine = GameEngine(game_class=TriPeaksAGiroWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_TriPeaks_a_giro_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _y_auto = margin_y + int(BB_H * _sc) + 24   # zone non disegnate

    # ── picchi (tripeaks) ──
    _picchi_x0 = margin_x + int((12 - BB_X) * _sc)
    _picchi_y0 = margin_y + int((12 - BB_Y) * _sc)
    _picchi_w, _picchi_h = int(296 * _sc), int(231 * _sc)
    _picchi_dx, _picchi_dy = max(_picchi_w // 5, CARD_W + 4), 0
    _picchi_nc, _picchi_dr = 5, 0   # una sola fila
    picchi_raw = data.get("picchi", [])
    # -- picchi (tripeaks): tre picchi con la base condivisa (core/geometria.py) --
    from core.geometria import posti_tripeaks as _posti_tp, libera_tripeaks as _libera_tp
    _picchi_lst = picchi_raw if isinstance(picchi_raw, list) else []
    _picchi_nr = len(_picchi_lst)   # file
    _picchi_xp = _posti_tp(_picchi_nr) if _picchi_nr else {}
    _picchi_larga = 3 * (_picchi_nr - 1) + 1 if _picchi_nr else 1   # carte affiancate nella base
    _picchi_px = max(CARD_W // 2, min(col_w, (width - _picchi_x0 - margin_x - CARD_W) // max(1, _picchi_larga - 1)))
    _picchi_py = CARD_H // 2
    for _r, _riga in enumerate(_picchi_lst):
        for _c, _carta in enumerate(_riga):
            # coperta (girata) finché un'altra carta la copre
            _libera = _carta is not None and _libera_tp(_picchi_lst, _r, _c)
            nodi.append({
                "carta":    ("##" if not _libera else _carta) if _carta is not None else None,
                "x":        _picchi_x0 + int(_picchi_xp[(_r, _c)] * _picchi_px),
                "y":        _picchi_y0 + _r * _picchi_py,
                "visibile": _carta is not None,
                "vuoto":    _carta is None,
                "riga":     _r,
                "col":      _c,
                "depth":    0,
            })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((100 - BB_X) * _sc)
    _tallone_y0 = margin_y + int((279 - BB_Y) * _sc)
    _tallone_w, _tallone_h = int(40 * _sc), int(89 * _sc)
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
    _scarti_x0 = margin_x + int((145 - BB_X) * _sc)
    _scarti_y0 = margin_y + int((279 - BB_Y) * _sc)
    _scarti_w, _scarti_h = int(40 * _sc), int(89 * _sc)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Si pesca dal tallone solo quando nessuna carta del tavolo può andare sugli scarti (condizione «nessuna_altra_mossa»), come dice la regola; la scelta fra le carte giocabili la fa il look-ahead generico.", "Le carte del tallone sono 24 e la prima, girata per avviare gli scarti, diventa la prima carta degli scarti: restano 23 da pescare.", "Le carte coperte da altre sono mostrate girate e si scoprono quando si liberano; per le regole non cambia nulla, perché una carta coperta non si può giocare.", "Il punteggio a più mani non è descritto dalle regole fornite: il risultato di una mano sono le carte rimaste sul tavolo.", "Variante «a giro»: sull'Asso va anche il Re e sul Re anche l'Asso (condizione «adiacente_rango_circolare»)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re, in giro: Asso e Re sono vicini.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: tre picchi affiancati, in file da 3, 6, 9 e 10 carte (28 in tutto).\n- Carte coperte: quelle dei picchi coperte da altre carte.\n- Tallone: 23 carte coperte.\n- Altre zone: pila degli scarti, con una carta.\n\n3. Mosse ammesse\n- Carte giocabili: quelle dei picchi non coperte da altre carte.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: sugli scarti, su una carta che vale uno in più o in meno, di qualsiasi seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: quando non ci sono altre mosse, si gira una carta sugli scarti.\n- Giri del tallone: uno solo.\n- Regole particolari: una carta dei picchi si gira quando non è più coperta.\n\n4. Condizione di vittoria\n- Vittoria: i tre picchi sono vuoti.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nei picchi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: il punteggio su più mani.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re, in giro: Asso e Re sono vicini.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: tre picchi affiancati, in file da 3, 6, 9 e 10 carte (28 in tutto).\n- Carte coperte: quelle dei picchi coperte da altre carte.\n- Tallone: 23 carte coperte.\n- Altre zone: pila degli scarti, con una carta.\n\n3. Mosse ammesse\n- Carte giocabili: quelle dei picchi non coperte da altre carte.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: sugli scarti, su una carta che vale uno in più o in meno, di qualsiasi seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: quando non ci sono altre mosse, si gira una carta sugli scarti.\n- Giri del tallone: uno solo.\n- Regole particolari: una carta dei picchi si gira quando non è più coperta.\n\n4. Condizione di vittoria\n- Vittoria: i tre picchi sono vuoti.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nei picchi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: il punteggio su più mani.", "fonte": "regole del Solitario TriPeaks (testo fornito dall'utente)", "regole_non_esprimibili": ["Punteggio a più mani (1 punto per carta rimasta): il wizard analizza una mano alla volta."], "titolo": "TriPeaks a giro (versione wizard)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si pesca dal tallone solo quando nessuna carta del tavolo può andare sugli scarti (condizione «nessuna_altra_mossa»), come dice la regola; la scelta fra le carte giocabili la fa il look-ahead generico.", "modifiche": [["m", "pesca", {"condizione": "sempre"}]], "frasi": [["Si pesca dal tallone solo quando nessuna carta del tavolo può andare sugli scarti (condizione «nessuna_altra_mossa»), come dice la regola; la scelta fra le carte giocabili la fa il look-ahead generico.", "Risposta «No»: si può pescare in qualsiasi momento."]]}], "note": ["Il punteggio a più mani non è descritto dalle regole fornite: il risultato di una mano sono le carte rimaste sul tavolo.", "Le carte coperte da altre sono mostrate girate e si scoprono quando si liberano; per le regole non cambia nulla, perché una carta coperta non si può giocare.", "Le carte del tallone sono 24 e la prima, girata per avviare gli scarti, diventa la prima carta degli scarti: restano 23 da pescare."]}, "builder_originale": null, "designer": [{"h": 231, "label": "Picchi", "nome": "picchi", "props": {"n_picchi": 3, "n_righe": 4, "tipo_zona": "tripeaks"}, "tipo": "tripeaks", "w": 296, "x": 12, "y": 12}, {"h": 89, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 100, "y": 279}, {"h": 89, "label": "Scarti", "nome": "scarti", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 145, "y": 279}], "distrib": [{"carte": 4, "coperte": "nessuna", "schema": "tripeaks", "zona": "picchi"}, {"carte": 1, "coperte": "nessuna", "schema": "n_carte", "zona": "scarti"}, {"carte": 23, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "zona_vuota", "zona": "picchi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re, in giro: Asso e Re sono vicini.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: tre picchi affiancati, in file da 3, 6, 9 e 10 carte (28 in tutto).\n- Carte coperte: quelle dei picchi coperte da altre carte.\n- Tallone: 23 carte coperte.\n- Altre zone: pila degli scarti, con una carta.\n\n3. Mosse ammesse\n- Carte giocabili: quelle dei picchi non coperte da altre carte.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: sugli scarti, su una carta che vale uno in più o in meno, di qualsiasi seme.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: quando non ci sono altre mosse, si gira una carta sugli scarti.\n- Giri del tallone: uno solo.\n- Regole particolari: una carta dei picchi si gira quando non è più coperta.\n\n4. Condizione di vittoria\n- Vittoria: i tre picchi sono vuoti.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte rimaste nei picchi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: il punteggio su più mani.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "n_mazzi": 1, "nome": "S_TriPeaks_a_giro_wiz", "risultato": "carte_in(picchi)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "scarti", "condizione": "adiacente_rango_circolare", "condizione2": "sempre", "da": "esposta(zona)", "da_zona": "picchi", "effetto": "nessuno", "nome": "gioca_su_scarti", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "scarti", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 6, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Picchi", "nome": "picchi", "tipo": "tripeaks"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Scarti", "nome": "scarti", "tipo": "scarti"}]}
