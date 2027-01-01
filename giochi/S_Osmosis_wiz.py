from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Osmosis_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: conta solo il valore di partenza; poi le carte non seguono un ordine.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (3); Con rimescolamento (no); Max ribaltamenti (3).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 pile di riserva da 4 carte (16 in tutto).\n"
        "- Carte coperte: tutte tranne l'ultima di ogni pila di riserva.\n"
        "- Tallone: 35 carte coperte.\n"
        "- Altre zone: 4 basi in colonna, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila di riserva e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme, aperte dall'alto in basso con una carta del valore di partenza; sulla prima va qualsiasi carta del suo seme, sulle altre solo se quel valore c'è già nella base sopra; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non si riempiono.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: la carta coperta che resta in cima a una pila di riserva si gira.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 3},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_round", "etichetta": "Max ribaltamenti", "tipo": "intero", "min": 0, "max": 99, "default": 3},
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
                "etichetta": "Pozzo"
            },
            {
                "nome": "riserve",
                "tipo": "griglia",
                "etichetta": "Riserve",
                "n": 4
            },
            {
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 4,
                "sistemate": True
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
    "id": "analizzatore/S_Osmosis_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class OsmosisWiz:
    """Logica di una singola partita a S_Osmosis_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=3, carte_pescate=3, rimescola=False, mazzo_fisso=None):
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
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.riserve: list = [[] for _ in range(4)]  # 4 pile
        self.riserve_coperte: list = [0] * len(self.riserve)  # quante carte coperte in fondo a ogni pila
        self.basi: list = [[] for _ in range(4)]  # 4 pile
        self.rimaste: int = 0  # contatore
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # riserve: per_pila (4), coperte: tranne_ultima
        for _i in range(len(self.riserve)):
            self.riserve[_i].extend(_carte[_pos:_pos + 4])
            _pos += 4
        self.riserve_coperte = [max(len(_p) - 1, 0) for _p in self.riserve]
        # basi: a_giro (1)
        for _i in range(1):  # una carta per pila, a giro
            self.basi[_i % len(self.basi)].append(_carte[_pos + _i])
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
                    "type": "s_osmosis_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "riserve": [list(c) for c in getattr(self, "riserve", [])],
                        "riserve_coperte": list(self.riserve_coperte),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riserva_base         ogni_pila(zona)(riserve) -> ogni_pila(zona)(basi)  SE osmosi  EFF scopri_sotto
    # MOSSA pozzo_base           pozzo(pozzo) -> ogni_pila(zona)(basi)  SE osmosi  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 3  EFF ricicla_illimitato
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

    def _mosse_riserva_base(self, stato) -> list:
        """Mosse legali: riserva_base - ogni_pila(zona)(riserve) -> ogni_pila(zona)(basi) se osmosi"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserve) if _p and len(_p) > self.riserve_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if ((all(self.basi[:_i_a]) and _da_carta[0] == self.basi[0][0][0] and _da_carta[1] not in [_p[0][1] for _p in self.basi if _p]) if _a_carta is None else (_da_carta[1] == self.basi[_i_a][0][1] and (_i_a == 0 or _da_carta[0] in [_c[0] for _c in self.basi[_i_a - 1]]))):
                    mosse.append(('riserva_base', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserve[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.riserve_coperte[_i_da] = min(self.riserve_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_pozzo_base(self, stato) -> list:
        """Mosse legali: pozzo_base - pozzo(pozzo) -> ogni_pila(zona)(basi) se osmosi"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if ((all(self.basi[:_i_a]) and _da_carta[0] == self.basi[0][0][0] and _da_carta[1] not in [_p[0][1] for _p in self.basi if _p]) if _a_carta is None else (_da_carta[1] == self.basi[_i_a][0][1] and (_i_a == 0 or _da_carta[0] in [_c[0] for _c in self.basi[_i_a - 1]]))):
                    mosse.append(('pozzo_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        if self.pozzo and self._giri_pesca < self.N_ROUND:
            return [('pesca', 'ricicla', 0, None)]
        return []

    def _applica_pesca(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pozzo.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pozzo[::-1]
            self.pozzo.clear()
            if self.RIMESCOLA:  # «Con rimescolamento»
                self._rng.shuffle(self.tallone)  # il nuovo tallone si rimescola
            self._giri_pesca += 1
        return stato

    def _casuale(self, mossa) -> bool:
        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):
        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        return (self.RIMESCOLA and mossa[0] in ('pesca',) and mossa[1] == 'ricicla')

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_riserva_base(stato)
        mosse += self._mosse_pozzo_base(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riserva_base':
            stato = self._applica_riserva_base(stato, mossa)
        elif tipo == 'pozzo_base':
            stato = self._applica_pozzo_base(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'riserve': [list(_p) for _p in self.riserve],
            'basi': [list(_p) for _p in self.basi],
            'rimaste': self.rimaste,
            'riserve_coperte': list(self.riserve_coperte),
            '_giri_pesca': self._giri_pesca,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.riserve = [list(_p) for _p in salvato['riserve']]
        self.basi = [list(_p) for _p in salvato['basi']]
        self.rimaste = salvato['rimaste']
        self.riserve_coperte = list(salvato['riserve_coperte'])
        self._giri_pesca = salvato['_giri_pesca']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(map(tuple, self.riserve)), tuple(map(tuple, self.basi)), self.rimaste, tuple(self.riserve_coperte),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pozzo,riserve)."""
        return len(self.tallone) + len(self.pozzo) + sum(len(_p) for _p in self.riserve)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._risultato() == 0) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate, poi le carte coperte.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() - 10 * sum(self.riserve_coperte)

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
                if self._casuale(mossa):
                    continue  # mossa a caso: il look-ahead non la esplora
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
            if self._casuale(mossa):
                continue  # mossa a caso: il suo esito non si conosce prima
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
                    # l'esito di una mossa a caso non si conosce prima: vale
                    # la posizione di partenza (il look-ahead non la esplora)
                    if self._casuale(mossa):
                        v = attuale
                    else:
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
    engine = GameEngine(game_class=OsmosisWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Osmosis_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.64), max(_sc, 0.78)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)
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
    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((104 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(78 * _sc)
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

    # ── riserve (griglia) ──
    _riserve_x0 = margin_x + int((56 - BB_X) * _sx)
    _riserve_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserve_w, _riserve_h = int(41 * _sc), int(356 * _sc)
    _riserve_dx, _riserve_dy = max(_riserve_w // 4, CARD_W + 4), 0
    _riserve_nc, _riserve_dr = 4, 0   # una sola fila
    riserve_raw = data.get("riserve", [])
    _riserve_lst = riserve_raw if isinstance(riserve_raw, list) else []
    for _ci in range(4):
        _col = _riserve_lst[_ci] if _ci < len(_riserve_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riserve_x0 + (_ci % _riserve_nc) * _riserve_dx,
            "y":          _riserve_y0 + (_ci // _riserve_nc) * _riserve_dr + _ci * _riserve_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((112 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(195 * _sc), int(356 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0
    _basi_nc, _basi_dr = 4, 0   # una sola fila
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    for _ci in range(4):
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((12 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((207 - BB_Y) * _sy)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La condizione sulle basi è approssimata con «sale_dalla_base» (per seme, in ordine di valore dal valore di partenza, con l'Asso dopo il Re). Il gioco vero non richiede alcun ordine di valore, ma per le tre basi inferiori richiede il valore già presente nella base sopra: il gioco generato non è quindi Osmosis e le sue statistiche non valgono per Osmosis.", "«La base sopra» è intesa come quella immediatamente superiore, come nell'esempio della pagina (il 2 di quadri attende il 2 di picche).", "Le basi inferiori prendono posto nell'ordine in cui vengono avviate; il seme di ciascuna è quello della carta del valore di partenza che la apre.", "La pagina dice di scoprire le carte successive delle riserve dopo aver giocato tutte le carte possibili; qui la carta sotto si scopre appena resta in cima.", "La pagina dice che le carte delle riserve devono andare sulle basi se possibile. Resta al giocatore la scelta dell'ordine tra più carte giocabili, che può decidere quale seme avvia la base successiva: per questo il gioco è considerato con scelte (S_).", "Se nel tallone restano meno di 3 carte, si girano quelle rimaste.", "Il pozzo si ribalta senza mescolare; la pagina non dà un limite di giri, qui limitati dal parametro «Max ribaltamenti» (predefinito 3); la partita finisce anche quando non si raggiunge più nessuna posizione utile.", "Una riserva vuota non viene riempita.", "Le varianti «Peek» (riserve scoperte) e «Bridesmaids» non sono considerate."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo il valore di partenza; poi le carte non seguono un ordine.\n- Opzioni: Carte per pescata, da 1 a 5 (3); Con rimescolamento (no); Max ribaltamenti (3).\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di riserva da 4 carte (16 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni pila di riserva.\n- Tallone: 35 carte coperte.\n- Altre zone: 4 basi in colonna, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, aperte dall'alto in basso con una carta del valore di partenza; sulla prima va qualsiasi carta del suo seme, sulle altre solo se quel valore c'è già nella base sopra; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: la carta coperta che resta in cima a una pila di riserva si gira.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo il valore di partenza; poi le carte non seguono un ordine.\n- Opzioni: Carte per pescata, da 1 a 5 (3); Con rimescolamento (no); Max ribaltamenti (3).\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di riserva da 4 carte (16 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni pila di riserva.\n- Tallone: 35 carte coperte.\n- Altre zone: 4 basi in colonna, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, aperte dall'alto in basso con una carta del valore di partenza; sulla prima va qualsiasi carta del suo seme, sulle altre solo se quel valore c'è già nella base sopra; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: la carta coperta che resta in cima a una pila di riserva si gira.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Osmosis_%28solitaire%29", "regole_non_esprimibili": [], "titolo": "Osmosis (Treasure Trove)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il pozzo si ribalta senza mescolare; la pagina non dà un limite di giri, qui limitati dal parametro «Max ribaltamenti» (predefinito 3); la partita finisce anche quando non si raggiunge più nessuna posizione utile.", "modifiche": [["p", "n_round", {"default": 0}]], "frasi": [["Il pozzo si ribalta senza mescolare; la pagina non dà un limite di giri, qui limitati dal parametro «Max ribaltamenti» (predefinito 3); la partita finisce anche quando non si raggiunge più nessuna posizione utile.", "Risposta «No»: il pozzo non si ribalta: un solo passaggio."]]}]}, "builder_originale": {"codice": "def build_s_osmosis_wiz(zona, width, height):\n    \"\"\"Builder layout per S_Osmosis_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 356\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 1.64), max(_sc, 0.78)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((12 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((104 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(40 * _sc), int(78 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── riserve (griglia) ──\n    _riserve_x0 = margin_x + int((56 - BB_X) * _sx)\n    _riserve_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _riserve_w, _riserve_h = int(41 * _sc), int(356 * _sc)\n    _riserve_dx, _riserve_dy = max(_riserve_w // 4, CARD_W + 4), 0\n    _riserve_nc, _riserve_dr = 4, 0   # una sola fila\n    riserve_raw = data.get(\"riserve\", [])\n    _riserve_lst = riserve_raw if isinstance(riserve_raw, list) else []\n    for _ci in range(4):\n        _col = _riserve_lst[_ci] if _ci < len(_riserve_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _riserve_x0 + (_ci % _riserve_nc) * _riserve_dx,\n            \"y\":          _riserve_y0 + (_ci // _riserve_nc) * _riserve_dr + _ci * _riserve_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── basi (griglia) ──\n    _basi_x0 = margin_x + int((112 - BB_X) * _sx)\n    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)\n    _basi_w, _basi_h = int(195 * _sc), int(356 * _sc)\n    _basi_dx, _basi_dy = max(_basi_w // 4, CARD_W + 4), 0\n    _basi_nc, _basi_dr = 4, 0   # una sola fila\n    basi_raw = data.get(\"basi\", [])\n    _basi_lst = basi_raw if isinstance(basi_raw, list) else []\n    for _ci in range(4):\n        _col = _basi_lst[_ci] if _ci < len(_basi_lst) else []\n        _top = _col[-1] if _col else None\n        nodi.append({\n            \"carta\":      _top,\n            \"x\":          _basi_x0 + (_ci % _basi_nc) * _basi_dx,\n            \"y\":          _basi_y0 + (_ci // _basi_nc) * _basi_dr + _ci * _basi_dy,\n            \"visibile\":   True,\n            \"cliccabile\": _top is not None,\n            \"vuoto\":      _top is None,\n            \"depth\":      len(_col),\n            \"carte\":      len(_col),\n        })\n\n    # ── rimaste (contatore) ──\n    _rimaste_x0 = margin_x + int((12 - BB_X) * _sx)\n    _rimaste_y0 = margin_y + int((207 - BB_Y) * _sy)\n    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)\n    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0\n    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila\n    rimaste_raw = data.get(\"rimaste\", [])\n    _rimaste_v = rimaste_raw if isinstance(rimaste_raw, int) else 0\n    nodi.append({\n        \"tipo\":       \"contatore\",\n        \"label\":      \"Carte rimaste\",\n        \"valore\":     _rimaste_v,\n        \"x\":          _rimaste_x0,\n        \"y\":          _rimaste_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n    })\n\n    return nodi", "nome": "build_s_osmosis_wiz"}, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 78, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 104}, {"h": 356, "label": "Riserve", "nome": "riserve", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "colonna", "w": 41, "x": 56, "y": 12}, {"h": 356, "label": "Basi", "nome": "basi", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "colonna", "w": 195, "x": 112, "y": 12}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 12, "y": 207}], "distrib": [{"carte": 4, "coperte": "tranne_ultima", "schema": "per_pila", "zona": "riserve"}, {"carte": 1, "coperte": "nessuna", "schema": "a_giro", "zona": "basi"}, {"carte": 35, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: conta solo il valore di partenza; poi le carte non seguono un ordine.\n- Opzioni: Carte per pescata, da 1 a 5 (3); Con rimescolamento (no); Max ribaltamenti (3).\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di riserva da 4 carte (16 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni pila di riserva.\n- Tallone: 35 carte coperte.\n- Altre zone: 4 basi in colonna, la prima con una carta che dà il valore di partenza a tutte; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una per seme, aperte dall'alto in basso con una carta del valore di partenza; sulla prima va qualsiasi carta del suo seme, sulle altre solo se quel valore c'è già nella base sopra; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non si riempiono.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: la carta coperta che resta in cima a una pila di riserva si gira.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Osmosis_wiz", "risultato": "carte_in(tallone,pozzo,riserve)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "osmosi", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserve", "effetto": "scopri_sotto", "nome": "riserva_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "osmosi", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_base", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_illimitato", "nome": "pesca", "op": "", "param": "3"}], "params": [{"chiave": "n_round", "default": 3, "etichetta": "Max ribaltamenti", "max": 99, "min": 0, "tipo": "intero"}, {"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Riserve", "n": 4, "nome": "riserve", "tipo": "griglia"}, {"etichetta": "Basi", "n": 4, "nome": "basi", "sistemate": true, "tipo": "griglia"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
