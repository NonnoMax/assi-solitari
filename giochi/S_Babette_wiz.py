from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Babette_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Ridistribuzioni (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 colonne da una carta (8 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 96 carte coperte.\n"
        "- Altre zone: 8 basi, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: quelle che non hanno una carta subito sotto: l'ultima di ogni colonna o una carta sopra un buco.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: sulle colonne non si costruisce.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: i buchi non si riempiono e restano anche dopo le distribuzioni.\n"
        "- Uso del tallone: si dà una nuova fila di 8 carte, sotto la precedente.\n"
        "- Giri del tallone: due: finito il tallone si raccolgono le colonne da sinistra a destra, si capovolgono e si ricomincia una volta sola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: portare una carta sulle basi non è obbligatorio; si può distribuire in qualsiasi momento.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 0, "max": 99, "default": 1},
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
                "nome": "basi_su",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti"
            },
            {
                "nome": "basi_giu",
                "tipo": "basi_seme",
                "etichetta": "Basi decrescenti"
            },
            {
                "nome": "colonne",
                "tipo": "griglia",
                "etichetta": "Colonne",
                "n": 104
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Babette_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class BabetteWiz:
    """Logica di una singola partita a S_Babette_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=1, mazzo_fisso=None):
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
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(104)]  # 104 pile
        self._giri_raccogli = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._righe = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # colonne: quante (1)
        for _p, _q in zip(self.colonne, (1, 1, 1, 1, 1, 1, 1, 1)):
            _p.extend(_carte[_pos:_pos + _q])
            _pos += _q
        # tallone: resto
        self.tallone.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_babette_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colonna_base_su      ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA colonna_base_giu     ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(colonne)  SE sempre  PAR colonne:8  EFF nuova_riga
    # MOSSA raccogli             tutta(zona)(colonne) -> cima(zona)(tallone)  SE sempre  PAR colonne:8,giri:1  EFF capovolgi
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

    def _mosse_colonna_base_su(self, stato) -> list:
        """Mosse legali: colonna_base_su - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_su) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('colonna_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _ammesse_colonna_base_su(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (_m[1] + 8 >= len(self.colonne) or not self.colonne[_m[1] + 8])]

    def _mosse_colonna_base_giu(self, stato) -> list:
        """Mosse legali: colonna_base_giu - ogni_pila(zona)(colonne) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('colonna_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _ammesse_colonna_base_giu(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (_m[1] + 8 >= len(self.colonne) or not self.colonne[_m[1] + 8])]

    def _mosse_distribuisci(self, stato) -> list:
        """Mosse legali: distribuisci - una nuova riga di 8 carte in colonne"""
        return [('distribuisci', None, min(len(self.tallone), 8), 0)] if self.tallone else []

    def _applica_distribuisci(self, stato, mossa):
        if not self._righe:  # la prima volta: le righe già date
            self._righe = max((_i // 8 + 1 for _i, _p in enumerate(self.colonne) if _p), default=0)
        for _k in range(mossa[2]):
            self.colonne[self._righe * 8 + _k].append(self.tallone.pop())
        self._righe += 1
        return stato

    def _mosse_raccogli(self, stato) -> list:
        """Mosse legali: raccogli - tutte le carte di colonne -> cima(zona)(tallone)"""
        _carte = [_c for _k in range(8) for _p in self.colonne[_k::8] for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if (True) and self._giri_raccogli < self.N_ROUND:
                mosse.append(('raccogli', None, len(_carte), _i_a))
        return mosse

    def _applica_raccogli(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _k in range(8):  # colonna per colonna
            for _p in self.colonne[_k::8]:
                _carte += _p
                _p.clear()
        self._righe = 0
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone.extend(_carte)
        self._giri_raccogli += 1
        return stato

    def _ammesse_raccogli(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if (bool(self.tallone)):
            return []
        return mosse

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_colonna_base_su(self._mosse_colonna_base_su(stato))
        mosse += self._ammesse_colonna_base_giu(self._mosse_colonna_base_giu(stato))
        mosse += self._mosse_distribuisci(stato)
        mosse += self._ammesse_raccogli(self._mosse_raccogli(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colonna_base_su':
            stato = self._applica_colonna_base_su(stato, mossa)
        elif tipo == 'colonna_base_giu':
            stato = self._applica_colonna_base_giu(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        elif tipo == 'raccogli':
            stato = self._applica_raccogli(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
            'colonne': [list(_p) for _p in self.colonne],
            '_giri_raccogli': self._giri_raccogli,
            '_righe': self._righe,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self._giri_raccogli = salvato['_giri_raccogli']
        self._righe = salvato['_righe']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(tuple(_p) for _p in self.basi_su.values()), tuple(tuple(_p) for _p in self.basi_giu.values()), tuple(map(tuple, self.colonne)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su.values()) + sum(len(p) for p in self.basi_giu.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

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
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=BabetteWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Babette_wiz: tallone a sinistra, 8 basi in fila (4 crescenti e 4 decrescenti)
    sopra 8 colonne a ventaglio. La griglia ha 104 posti (posto i = colonna i % 8, riga i // 8):
    le carte di una colonna si sovrappongono lasciando leggibile l'angolo; i buchi restano vuoti."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X    = 14
    PASSO_Y  = 22          # distanza tra due righe della stessa colonna (ventaglio)
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    x_col0   = margin_x + col_w            # le 8 colonne (e le 8 basi sopra) partono dopo il tallone
    y_basi   = margin_y
    y_col0   = margin_y + CARD_H + 24

    # ── tallone (pila_coperta) ──
    tallone_raw = data.get("tallone", [])
    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []
    nodi.append({
        "carta":      "##" if _tallone_lst else None,
        "x":          margin_x,
        "y":          y_basi,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      not _tallone_lst,
        "depth":      len(_tallone_lst),
        "carte":      len(_tallone_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi crescenti (colonne 0-3) e decrescenti (colonne 4-7), in fila sopra le colonne ──
    for _nome, _primo in (("basi_su", 0), ("basi_giu", 4)):
        _raw = data.get(_nome, {})
        for _i, _s in enumerate(["c", "q", "f", "p"]):
            _p = _raw.get(_s, []) if isinstance(_raw, dict) \
                else (_raw[_i] if _i < len(_raw) else [])
            _c = _p[-1] if _p else None
            nodi.append({
                "carta":      _c,
                "x":          x_col0 + (_primo + _i) * col_w,
                "y":          y_basi,
                "visibile":   True,
                "cliccabile": False,
                "vuoto":      _c is None,
                "depth":      len(_p),
                "carte":      len(_p),
            })

    # ── colonne (griglia 104 posti, 8 per riga; i posti vuoti sotto la prima riga non si disegnano) ──
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    for _ci in range(104):
        _col = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []
        _top = _col[-1] if _col else None
        _riga = _ci // 8
        nodi.append({
            "carta":      _top,
            "x":          x_col0 + (_ci % 8) * col_w,
            "y":          y_col0 + _riga * PASSO_Y,
            "visibile":   _top is not None or _riga == 0,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice che è ammessa una ridistribuzione, ma anche che la partita finisce quando il tallone si esaurisce «dopo la seconda ridistribuzione»: si è scelta una sola ridistribuzione, cioè due passaggi del mazzo.", "Una carta con un buco sotto resta disponibile anche dopo la distribuzione di nuove file.", "Portare una carta sulle basi è facoltativo: il giocatore sceglie se e quando farlo, e su quale base se può andare su entrambe.", "Le carte non si spostano dalle basi al tavolo né da una base all'altra (la pagina non lo prevede).", "Si può distribuire una nuova fila anche se restano mosse possibili, dato che il giocatore può scegliere di non farle.", "Nella raccolta per la ridistribuzione l'ordine esatto di sovrapposizione delle colonne non è chiaro: si intende raccoglierle da sinistra a destra e capovolgere il mazzo senza mescolarlo.", "La griglia ha 8 colonne e i posti vuoti restano; nella raccolta si prendono le colonne da sinistra a destra, dall'alto in basso.", "La griglia ha 8 colonne e i posti vuoti restano; nella raccolta si prendono le colonne da sinistra a destra, dall'alto in basso."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da una carta (8 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 96 carte coperte.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: quelle che non hanno una carta subito sotto: l'ultima di ogni colonna o una carta sopra un buco.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i buchi non si riempiono e restano anche dopo le distribuzioni.\n- Uso del tallone: si dà una nuova fila di 8 carte, sotto la precedente.\n- Giri del tallone: due: finito il tallone si raccolgono le colonne da sinistra a destra, si capovolgono e si ricomincia una volta sola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: portare una carta sulle basi non è obbligatorio; si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da una carta (8 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 96 carte coperte.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: quelle che non hanno una carta subito sotto: l'ultima di ogni colonna o una carta sopra un buco.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i buchi non si riempiono e restano anche dopo le distribuzioni.\n- Uso del tallone: si dà una nuova fila di 8 carte, sotto la precedente.\n- Giri del tallone: due: finito il tallone si raccolgono le colonne da sinistra a destra, si capovolgono e si ricomincia una volta sola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: portare una carta sulle basi non è obbligatorio; si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Babette_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Babette", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La pagina dice che è ammessa una ridistribuzione, ma anche che la partita finisce quando il tallone si esaurisce «dopo la seconda ridistribuzione»: si è scelta una sola ridistribuzione, cioè due passaggi del mazzo.", "modifiche": [["m", "raccogli", {"param": "colonne:8,giri:2 | vuote:tallone"}]], "frasi": [["La pagina dice che è ammessa una ridistribuzione, ma anche che la partita finisce quando il tallone si esaurisce «dopo la seconda ridistribuzione»: si è scelta una sola ridistribuzione, cioè due passaggi del mazzo.", "Risposta «No»: le ridistribuzioni sono due."]]}, {"assunzione": "Portare una carta sulle basi è facoltativo: il giocatore sceglie se e quando farlo, e su quale base se può andare su entrambe.", "modifiche": [["q", "colonna_base_su", "obbligatoria"], ["q", "colonna_base_giu", "obbligatoria"]], "frasi": [["Portare una carta sulle basi è facoltativo: il giocatore sceglie se e quando farlo, e su quale base se può andare su entrambe.", "Risposta «No»: portare una carta sulle basi è obbligatorio."]]}, {"assunzione": "Si può distribuire una nuova fila anche se restano mosse possibili, dato che il giocatore può scegliere di non farle.", "modifiche": [["q", "distribuisci", "ripiego"]], "frasi": [["Si può distribuire una nuova fila anche se restano mosse possibili, dato che il giocatore può scegliere di non farle.", "Risposta «No»: si distribuisce solo quando non restano mosse."]]}, {"assunzione": "Le carte non si spostano dalle basi al tavolo né da una base all'altra (la pagina non lo prevede).", "modifiche": [["cp", "distribuisci", "distribuisci_riporta_basi_giu", {"da": "base_del_seme(zona)", "da_zona": "basi_giu", "effetto": "nessuno", "param": ""}], ["cp", "distribuisci", "distribuisci_riporta_basi_su", {"da": "base_del_seme(zona)", "da_zona": "basi_su", "effetto": "nessuno", "param": ""}]], "frasi": [["Le carte non si spostano dalle basi al tavolo né da una base all'altra (la pagina non lo prevede).", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Basi crescenti", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 53, "y": 12}, {"h": 71, "label": "Basi decrescenti", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 183, "y": 12}, {"h": 260, "label": "Colonne", "nome": "colonne", "props": {"n": 104, "n_cols": 8, "n_rows": 13, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 248, "x": 53, "y": 95}], "distrib": [{"carte": 1, "coperte": "nessuna", "scelte": "1,1,1,1,1,1,1,1", "schema": "quante", "zona": "colonne"}, {"carte": 96, "coperte": "nessuna", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ridistribuzioni (1).\n\n2. Preparazione del tavolo\n- Tavolo: 8 colonne da una carta (8 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 96 carte coperte.\n- Altre zone: 8 basi, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: quelle che non hanno una carta subito sotto: l'ultima di ogni colonna o una carta sopra un buco.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: sulle colonne non si costruisce.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: i buchi non si riempiono e restano anche dopo le distribuzioni.\n- Uso del tallone: si dà una nuova fila di 8 carte, sotto la precedente.\n- Giri del tallone: due: finito il tallone si raccolgono le colonne da sinistra a destra, si capovolgono e si ricomincia una volta sola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: portare una carta sulle basi non è obbligatorio; si può distribuire in qualsiasi momento.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Babette_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_su", "op": "o", "param": "| sotto_libera:8"}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base_giu", "op": "o", "param": "| sotto_libera:8"}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nuova_riga", "nome": "distribuisci", "op": "", "param": "colonne:8"}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "sempre", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "colonne", "effetto": "capovolgi", "nome": "raccogli", "op": "", "param": "colonne:8,giri:1 | vuote:tallone"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 1, "etichetta": "Ridistribuzioni", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi crescenti", "nome": "basi_su", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti", "nome": "basi_giu", "tipo": "basi_seme"}, {"etichetta": "Colonne", "n": 104, "nome": "colonne", "tipo": "griglia"}]}
