from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c']  # semi delle carte del mazzo
N_MAZZI = 8  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Fly_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 5 pozzi, vuoti.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 83 carte coperte.\n"
        "- Altre zone: riserva di 13 carte; 8 basi con gli Assi; posto per la carta girata, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima della riserva, la carta girata e la cima di ogni pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n"
        "- Spostamenti: la carta girata va in cima a un pozzo qualsiasi; i pozzi e la riserva danno carte solo alle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un pozzo vuoto va la carta girata.\n"
        "- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n"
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
                "nome": "mano",
                "tipo": "pila",
                "etichetta": "Carta girata"
            },
            {
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 8
            },
            {
                "nome": "riserva",
                "tipo": "pila",
                "etichetta": "Riserva (Mosca)"
            },
            {
                "nome": "pozzi",
                "tipo": "colonne",
                "etichetta": "Pozzi",
                "n": 5
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Fly_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class FlyWiz:
    """Logica di una singola partita a S_Fly_wiz."""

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
        self.mano: list = []  # pila singola
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        self.riserva: list = []  # pila singola
        self.pozzi: list = [[] for _ in range(5)]  # 5 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi: assi (1)
        self._assi_aggiunti = 0  # assi che il mazzo non ha (mazzo senza assi)
        for _i, _p in enumerate(self.basi):  # un asso per pila, semi a giro
            _s = self.SEMI[_i % len(self.SEMI)]
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
            else:
                _asso = (self.VALORI[0], _s)  # mazzo senza assi: l'asso si aggiunge
                self._assi_aggiunti += 1
            _p.append(_asso)
        # riserva: n_carte (13)
        self.riserva.extend(_carte[_pos:_pos + 13])
        _pos += 13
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
                    "type": "s_fly_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "mano": list(getattr(self, "mano", [])),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "riserva": list(getattr(self, "riserva", [])),
                        "pozzi": [list(c) for c in getattr(self, "pozzi", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riserva_base         cima(zona)(riserva) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pozzo_base           ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA mano_base            cima(zona)(mano) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA mano_pozzo           cima(zona)(mano) -> ogni_pila(zona)(pozzi)  SE sempre  EFF nessuno
    # MOSSA gira                 cima(zona)(tallone) -> cima(zona)(mano)  SE zona_vuota  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se tutte_zone_vuote()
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

    def _mosse_riserva_base(self, stato) -> list:
        """Mosse legali: riserva_base - cima(zona)(riserva) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.riserva, 1)] if self.riserva else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_base', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_mano_base(self, stato) -> list:
        """Mosse legali: mano_base - cima(zona)(mano) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('mano_base', _i_da, _k, _i_a))
        return mosse

    def _applica_mano_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_mano_pozzo(self, stato) -> list:
        """Mosse legali: mano_pozzo - cima(zona)(mano) -> ogni_pila(zona)(pozzi) se sempre"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pozzi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('mano_pozzo', _i_da, _k, _i_a))
        return mosse

    def _applica_mano_pozzo(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pozzi[_i_a].extend(_carte)
        return stato

    def _mosse_gira(self, stato) -> list:
        """Mosse legali: gira - cima(zona)(tallone) -> cima(zona)(mano) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.mano)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('gira', _i_da, _k, _i_a))
        return mosse

    def _applica_gira(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.mano.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_riserva_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_mano_base(stato)
        mosse += self._mosse_mano_pozzo(stato)
        mosse += self._mosse_gira(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riserva_base':
            stato = self._applica_riserva_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'mano_base':
            stato = self._applica_mano_base(stato, mossa)
        elif tipo == 'mano_pozzo':
            stato = self._applica_mano_pozzo(stato, mossa)
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'mano': list(self.mano),
            'basi': [list(_p) for _p in self.basi],
            'riserva': list(self.riserva),
            'pozzi': [list(_p) for _p in self.pozzi],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.mano = list(salvato['mano'])
        self.basi = [list(_p) for _p in salvato['basi']]
        self.riserva = list(salvato['riserva'])
        self.pozzi = [list(_p) for _p in salvato['pozzi']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.mano), tuple(map(tuple, self.basi)), tuple(self.riserva), tuple(map(tuple, self.pozzi)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi) - self._assi_aggiunti)

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,mano,riserva,pozzi)."""
        return len(self.tallone) + len(self.mano) + len(self.riserva) + sum(len(_p) for _p in self.pozzi)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not ((not self.tallone and not self.mano and not any(self.basi) and not self.riserva and not any(self.pozzi))) and not (not mosse_totali) and mosse_totali:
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
            if (not self.tallone and not self.mano and not any(self.basi) and not self.riserva and not any(self.pozzi)):  # vittoria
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

    engine = GameEngine(game_class=FlyWiz, semi=SEMI_USATI, valori=valori)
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
    """Builder layout per S_Fly_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.68)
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

    # ── mano (pila) ──
    _mano_x0 = margin_x + int((47 - BB_X) * _sx)
    _mano_y0 = margin_y + int((12 - BB_Y) * _sy)
    _mano_w, _mano_h = int(40 * _sc), int(71 * _sc)
    _mano_dx, _mano_dy = max(_mano_w // 5, CARD_W + 4), 0
    _mano_nc, _mano_dr = 5, 0   # una sola fila
    mano_raw = data.get("mano", [])
    _mano_lst = mano_raw if isinstance(mano_raw, list) else []
    _mano_top = _mano_lst[-1] if _mano_lst else None
    nodi.append({
        "carta":      _mano_top,
        "x":          _mano_x0,
        "y":          _mano_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _mano_top is None,
        "depth":      len(_mano_lst),
        "carte":      len(_mano_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((88 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(219 * _sc), int(78 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 8, CARD_W + 4), 0
    _basi_nc, _basi_dr = 8, 0   # una sola fila
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    for _ci in range(8):
        _col = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_x0 + (_ci % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_ci // _basi_nc) * _basi_dr + _ci * _basi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── riserva (pila) ──
    _riserva_x0 = margin_x + int((12 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((118 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(40 * _sc), int(71 * _sc)
    _riserva_dx, _riserva_dy = max(_riserva_w // 5, CARD_W + 4), 0
    _riserva_nc, _riserva_dr = 5, 0   # una sola fila
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    _riserva_top = _riserva_lst[-1] if _riserva_lst else None
    nodi.append({
        "carta":      _riserva_top,
        "x":          _riserva_x0,
        "y":          _riserva_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _riserva_top is None,
        "depth":      len(_riserva_lst),
        "carte":      len(_riserva_lst),   # numero di carte (opzione del tavolo)
    })

    # ── pozzi (colonne) ──
    _pozzi_x0 = margin_x + int((88 - BB_X) * _sx)
    _pozzi_y0 = margin_y + int((111 - BB_Y) * _sy)
    _pozzi_w, _pozzi_h = int(219 * _sc), int(256 * _sc)
    _pozzi_dx, _pozzi_dy = max(_pozzi_w // 5, CARD_W + 4), 0
    _pozzi_nc, _pozzi_dr = 5, 0   # una sola fila
    pozzi_raw = data.get("pozzi", [])
    _pozzi_lst = pozzi_raw if isinstance(pozzi_raw, list) else []
    _pozzi_cop = data.get("pozzi_coperte", [0] * len(_pozzi_lst))
    _pozzi_sot = data.get("pozzi_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(5):
        _col = _pozzi_lst[_ci] if _ci < len(_pozzi_lst) else []
        _nc  = _pozzi_cop[_ci] if _ci < len(_pozzi_cop) else 0
        _ns  = _pozzi_sot[_ci] if _ci < len(_pozzi_sot) else 0
        _x   = _pozzi_x0 + (_ci % _pozzi_nc) * _pozzi_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice solo che Fly si gioca come Frog, ma con gli Assi tolti e messi sulle basi prima di cominciare: tutte le altre regole sono quelle di Frog.", "Si tolgono tutti gli 8 Assi dei due mazzi, quindi le basi sono 8, la riserva ha 13 carte e il tallone 83.", "Le basi si costruiscono senza badare al seme (come in Frog): per rappresentarlo il mazzo è composto da 8 serie di soli cuori.", "La carta girata dal tallone va subito su una base o in un pozzo, prima di girarne un'altra; sta intanto nella pila «Carta girata». Nel frattempo si possono giocare sulle basi anche le carte della riserva e dei pozzi.", "Un pozzo vuoto accetta la carta girata, ma la riserva non alimenta i pozzi: le sue carte vanno solo sulle basi.", "La vittoria si ha quando tallone, carta girata, riserva e pozzi sono vuoti; le carte sulle basi non contano nel risultato."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pozzi, vuoti.\n- Carte coperte: nessuna.\n- Tallone: 83 carte coperte.\n- Altre zone: riserva di 13 carte; 8 basi con gli Assi; posto per la carta girata, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della riserva, la carta girata e la cima di ogni pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a un pozzo qualsiasi; i pozzi e la riserva danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un pozzo vuoto va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pozzi, vuoti.\n- Carte coperte: nessuna.\n- Tallone: 83 carte coperte.\n- Altre zone: riserva di 13 carte; 8 basi con gli Assi; posto per la carta girata, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della riserva, la carta girata e la cima di ogni pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a un pozzo qualsiasi; i pozzi e la riserva danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un pozzo vuoto va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Frog_%28patience%29", "regole_non_esprimibili": [], "titolo": "Fly (La mosca)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Un pozzo vuoto accetta la carta girata, ma la riserva non alimenta i pozzi: le sue carte vanno solo sulle basi.", "modifiche": [["cp", "mano_pozzo", "mano_pozzo_riserva_pozzo", {"da": "cima(zona)", "da_zona": "riserva", "condizione": "zona_vuota"}]], "frasi": [["Un pozzo vuoto accetta la carta girata, ma la riserva non alimenta i pozzi: le sue carte vanno solo sulle basi.", "Risposta «No»: anche la riserva può alimentare i pozzi vuoti."]]}], "note": ["La pagina dice solo che Fly si gioca come Frog, ma con gli Assi tolti e messi sulle basi prima di cominciare: tutte le altre regole sono quelle di Frog.", "La vittoria si ha quando tallone, carta girata, riserva e pozzi sono vuoti; le carte sulle basi non contano nel risultato.", "Le basi si costruiscono senza badare al seme (come in Frog): per rappresentarlo il mazzo è composto da 8 serie di soli cuori.", "Si tolgono tutti gli 8 Assi dei due mazzi, quindi le basi sono 8, la riserva ha 13 carte e il tallone 83."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Carta girata", "nome": "mano", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 78, "label": "Basi", "nome": "basi", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 219, "x": 88, "y": 12}, {"h": 71, "label": "Riserva (Mosca)", "nome": "riserva", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 118}, {"h": 256, "label": "Pozzi", "nome": "pozzi", "props": {"n": 5, "tipo_zona": "colonne"}, "tipo": "riga", "w": 219, "x": 88, "y": 111}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi"}, {"carte": 13, "coperte": "nessuna", "schema": "n_carte", "zona": "riserva"}, {"carte": 83, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "tutte_zone_vuote", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pozzi, vuoti.\n- Carte coperte: nessuna.\n- Tallone: 83 carte coperte.\n- Altre zone: riserva di 13 carte; 8 basi con gli Assi; posto per la carta girata, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della riserva, la carta girata e la cima di ogni pozzo.\n- Eliminazioni: non applicabile.\n- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a un pozzo qualsiasi; i pozzi e la riserva danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un pozzo vuoto va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 8, "nome": "S_Fly_wiz", "risultato": "carte_in(tallone,mano,riserva,pozzi)", "semi": "c", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "pozzo_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "nessuno", "nome": "mano_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "pozzi", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "nessuno", "nome": "mano_pozzo", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "mano", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta girata", "nome": "mano", "tipo": "pila"}, {"etichetta": "Basi", "n": 8, "nome": "basi", "tipo": "griglia"}, {"etichetta": "Riserva (Mosca)", "nome": "riserva", "tipo": "pila"}, {"etichetta": "Pozzi", "n": 5, "nome": "pozzi", "tipo": "colonne"}]}
