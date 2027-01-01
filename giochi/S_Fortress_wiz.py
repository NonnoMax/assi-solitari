from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Fortress_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 10 righe, 5 a sinistra e 5 a destra: due da 6 carte e otto da 5 (52 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 4 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni riga.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: sulle righe su una carta dello stesso seme che vale uno in più o in meno.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una riga vuota va qualsiasi carta.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n"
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
                "nome": "basi",
                "tipo": "basi_seme",
                "etichetta": "Basi"
            },
            {
                "nome": "righe",
                "tipo": "righe",
                "etichetta": "Righe",
                "n": 10,
                "disposizione": "specchio"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Fortress_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class FortressWiz:
    """Logica di una singola partita a S_Fortress_wiz."""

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
        self.basi: dict = {s: [] for s in semi}  # basi per seme
        self.righe: list = [[] for _ in range(10)]  # 10 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # righe: a_giro (52)
        for _i in range(52):  # una carta per pila, a giro
            self.righe[_i % len(self.righe)].append(_carte[_pos + _i])
        _pos += 52
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_fortress_wiz",
                    "data": {
                        "basi": {s: list(v) for s, v in getattr(self, "basi", {}).items()},
                        "righe": [list(c) for c in getattr(self, "righe", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riga_base            ogni_pila(zona)(righe) -> base_del_seme(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA riga_riga            ogni_pila(zona)(righe) -> ogni_pila(zona)(righe)  SE adiacente_rango e stesso_seme  EFF nessuno
    # MOSSA riga_vuota           ogni_pila(zona)(righe) -> ogni_pila(zona)(righe)  SE zona_vuota  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se basi_complete(basi)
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

    def _mosse_riga_base(self, stato) -> list:
        """Mosse legali: riga_base - ogni_pila(zona)(righe) -> base_del_seme(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.righe) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('riga_base', _i_da, _k, _i_a))
        return mosse

    def _applica_riga_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.righe[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_riga_riga(self, stato) -> list:
        """Mosse legali: riga_riga - ogni_pila(zona)(righe) -> ogni_pila(zona)(righe) se adiacente_rango e stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.righe) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.righe))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and abs(self._rango(_da_carta) - self._rango(_a_carta)) == 1) and (_a_carta is not None and _da_carta[1] == _a_carta[1]):
                    mosse.append(('riga_riga', _i_da, _k, _i_a))
        return mosse

    def _applica_riga_riga(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.righe[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.righe[_i_a].extend(_carte)
        return stato

    def _mosse_riga_vuota(self, stato) -> list:
        """Mosse legali: riga_vuota - ogni_pila(zona)(righe) -> ogni_pila(zona)(righe) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.righe) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.righe))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riga_vuota', _i_da, _k, _i_a))
        return mosse

    def _applica_riga_vuota(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.righe[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.righe[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_riga_base(stato)
        mosse += self._mosse_riga_riga(stato)
        mosse += self._mosse_riga_vuota(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riga_base':
            stato = self._applica_riga_base(stato, mossa)
        elif tipo == 'riga_riga':
            stato = self._applica_riga_riga(stato, mossa)
        elif tipo == 'riga_vuota':
            stato = self._applica_riga_vuota(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi': {_s: list(_p) for _s, _p in self.basi.items()},
            'righe': [list(_p) for _p in self.righe],
        }

    def _ripristina(self, salvato: dict):
        self.basi = {_s: list(_p) for _s, _p in salvato['basi'].items()}
        self.righe = [list(_p) for _p in salvato['righe']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.basi.values()), tuple(map(tuple, self.righe)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (all(len(b) == len(self.VALORI) for b in self.basi.values())) and not (not mosse_totali) and mosse_totali:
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
            if all(len(b) == len(self.VALORI) for b in self.basi.values()):  # vittoria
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
    engine = GameEngine(game_class=FortressWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Fortress_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── basi (basi_seme) ──
    _basi_x0 = margin_x + int((145 - BB_X) * _sx)
    _basi_y0 = margin_y + int((47 - BB_Y) * _sy)
    _basi_w, _basi_h = int(40 * _sc), int(284 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0
    _basi_nc, _basi_dr = 4, 0   # una sola fila
    basi_raw = data.get("basi", {})
    _basi_nc, _basi_dr, _basi_dx = 1, CARD_H + 6, 0
    _semi_ord_basi = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi):
        _p = basi_raw.get(_s, []) if isinstance(basi_raw, dict) \
            else (basi_raw[_i] if _i < len(basi_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_x0 + (_i % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_i // _basi_nc) * _basi_dr + _i * _basi_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── righe (righe) ──
    _righe_x0 = margin_x + int((12 - BB_X) * _sx)
    _righe_y0 = margin_y + int((12 - BB_Y) * _sy)
    _righe_w, _righe_h = int(296 * _sc), int(356 * _sc)
    _righe_dx, _righe_dy = 0, max(_righe_h // 10, CARD_H // 2)
    _righe_nc, _righe_dr = 10, 0   # una sola fila
    righe_raw = data.get("righe", [])
    _righe_lst = righe_raw if isinstance(righe_raw, list) else []
    _righe_cop = data.get("righe_coperte", [0] * len(_righe_lst))
    _righe_mezzo = _righe_x0 + max(_righe_w // 2, 6 * 20 + CARD_W)
    for _ci, _fila in enumerate(_righe_lst):
        _verso = -1 if _ci % 2 == 0 else 1
        _x = _righe_mezzo + _verso * int(CARD_W * 0.7) - (CARD_W if _verso < 0 else 0)
        _y = _righe_y0 + (_ci // 2) * (CARD_H + 6)
        _nc = _righe_cop[_ci] if isinstance(_righe_cop, list) and _ci < len(_righe_cop) else 0
        if not _fila:
            nodi.append({"carta": None, "x": _x, "y": _y, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        for _k, _carta in enumerate(_fila):
            nodi.append({"carta": "##" if _k < _nc else _carta, "x": _x + _verso * _k * 20,
                         "y": _y, "visibile": True, "cliccabile": _k == len(_fila) - 1,
                         "vuoto": False, "depth": _k})

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le basi salgono dall'Asso al Re: l'introduzione della pagina dice «built up by suit up to kings», mentre il testo ripreso da Lady Cadogan dice «descend in sequence to kings»; si è scelta la prima versione, coerente con le basi che partono dagli Assi.", "Le carte si distribuiscono una per riga a giro, così le prime due righe (una a sinistra e una a destra) ne hanno 6 e le altre 5; la pagina non dice quali righe di ciascun lato abbiano la carta in più.", "Le carte sulle basi non tornano nelle righe (la pagina non lo prevede).", "Si muove sempre una sola carta alla volta, anche per riempire una riga vuota: la sequenza che Lady Cadogan dispone nella riga vuota si ottiene spostando le carte una dopo l'altra.", "Portare carte sulle basi non è obbligatorio; il testo di Lady Cadogan invita a giocare subito quelle disponibili, e qui è la mossa con la priorità più alta.", "Le 10 righe sono un'unica zona disegnata «a specchio»: 5 a sinistra aperte verso sinistra e 5 a destra aperte verso destra, con le basi in colonna al centro."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 righe, 5 a sinistra e 5 a destra: due da 6 carte e otto da 5 (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni riga.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle righe su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una riga vuota va qualsiasi carta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 righe, 5 a sinistra e 5 a destra: due da 6 carte e otto da 5 (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni riga.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle righe su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una riga vuota va qualsiasi carta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Fortress_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Fortress", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Le carte sulle basi non tornano nelle righe (la pagina non lo prevede).", "modifiche": [["cp", "riga_riga", "riporta_basi", {"da": "base_del_seme(zona)", "da_zona": "basi", "effetto": "nessuno"}]], "frasi": [["Le carte sulle basi non tornano nelle righe (la pagina non lo prevede).", "Risposta «No»: la cima di una base può tornare sul tavolo."]]}, {"assunzione": "Si muove sempre una sola carta alla volta, anche per riempire una riga vuota: la sequenza che Lady Cadogan dispone nella riga vuota si ottiene spostando le carte una dopo l'altra.", "modifiche": [["m", "riga_vuota", {"da": "sequenza(zona)"}]], "frasi": [["Si muove sempre una sola carta alla volta, anche per riempire una riga vuota: la sequenza che Lady Cadogan dispone nella riga vuota si ottiene spostando le carte una dopo l'altra.", "Risposta «No»: nella riga vuota si sposta un'intera sequenza."]]}, {"assunzione": "Portare carte sulle basi non è obbligatorio; il testo di Lady Cadogan invita a giocare subito quelle disponibili, e qui è la mossa con la priorità più alta.", "modifiche": [["q", "riga_base", "obbligatoria"]], "frasi": [["Portare carte sulle basi non è obbligatorio; il testo di Lady Cadogan invita a giocare subito quelle disponibili, e qui è la mossa con la priorità più alta.", "Risposta «No»: portare le carte sulle basi è obbligatorio."]]}], "note": ["Le carte si distribuiscono una per riga a giro, così le prime due righe (una a sinistra e una a destra) ne hanno 6 e le altre 5; la pagina non dice quali righe di ciascun lato abbiano la carta in più."]}, "builder_originale": null, "designer": [{"h": 284, "label": "Basi", "nome": "basi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "colonna", "w": 40, "x": 145, "y": 47}, {"h": 356, "label": "Righe", "nome": "righe", "props": {"disposizione": "specchio", "n": 10, "tipo_zona": "righe"}, "tipo": "colonna", "w": 296, "x": 12, "y": 12}], "distrib": [{"carte": 52, "coperte": "nessuna", "schema": "a_giro", "zona": "righe"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 10 righe, 5 a sinistra e 5 a destra: due da 6 carte e otto da 5 (52 in tutto).\n- Carte coperte: nessuna.\n- Tallone: non applicabile.\n- Altre zone: 4 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni riga.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: sulle righe su una carta dello stesso seme che vale uno in più o in meno.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una riga vuota va qualsiasi carta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta; Asso e Re non sono vicini.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Fortress_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "righe", "effetto": "nessuno", "nome": "riga_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "righe", "condizione": "adiacente_rango", "condizione2": "stesso_seme", "da": "ogni_pila(zona)", "da_zona": "righe", "effetto": "nessuno", "nome": "riga_riga", "op": "e", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "righe", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "righe", "effetto": "nessuno", "nome": "riga_vuota", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Basi", "nome": "basi", "tipo": "basi_seme"}, {"disposizione": "specchio", "etichetta": "Righe", "n": 10, "nome": "righe", "tipo": "righe"}]}
