from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI40, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Quadrato_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo.\n"
        "- Ordine dei valori: conta solo che i valori siano uguali.\n"
        "- Opzioni: Tipo mazzo (52 carte).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 9 posti in quadrato 3×3, una carta ciascuno.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 43 carte coperte con 52 carte, 31 con 40.\n"
        "- Altre zone: posto per la carta pescata, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: tutte quelle sul tavolo e la carta pescata.\n"
        "- Eliminazioni: due carte dello stesso valore.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono subito dal tallone, dopo ogni coppia.\n"
        "- Uso del tallone: se sul tavolo non ci sono coppie si pesca una carta, che deve fare coppia con una del tavolo.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tavolo e tallone sono vuoti.\n"
        "- Sconfitta: la carta pescata non fa coppia, oppure il tallone è finito e non ci sono coppie.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie: si elimina la prima coppia trovata.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "mazzo", "etichetta": "Tipo mazzo", "tipo": "scelta", "opzioni": ["40 carte", "52 carte"], "default": "52 carte"},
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
                "nome": "tavolo",
                "tipo": "griglia",
                "etichetta": "Tavolo",
                "n": 9
            },
            {
                "nome": "pescata",
                "tipo": "pila",
                "etichetta": "Carta pescata"
            },
            {
                "nome": "eliminate",
                "tipo": "contatore",
                "etichetta": "Eliminate",
                "conta": "carte_uscite"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Quadrato_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class QuadratoWiz:
    """Logica di una singola partita a D_Quadrato_wiz."""

    def __init__(self, semi, valori, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.tavolo: list = [[] for _ in range(9)]  # 9 pile
        self.pescata: list = []  # pila singola
        self.eliminate: int = 0  # contatore
        self._uscite: list = []  # carte uscite dal gioco (eliminate)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # tavolo: per_pila (1)
        for _i in range(len(self.tavolo)):
            self.tavolo[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "d_quadrato_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "tavolo": [list(c) for c in getattr(self, "tavolo", [])],
                        "pescata": list(getattr(self, "pescata", [])),
                        "eliminate": len(self._mazzo_orig) - self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi               cima(zona)(tallone) -> ogni_pila(zona)(tavolo)  SE zona_vuota  EFF automatica
    # MOSSA coppia_stesso_valore coppia(zona)(tavolo,pescata) -> fuori_gioco()  SE stesso_valore  EFF rimuovi_sequenza
    # MOSSA pesca                cima(zona)(tallone) -> cima(zona)(pescata)  SE zona_vuota  EFF nessuno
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

    def _rimuovi_sequenza(self, pila: list, coperte: int = 0) -> int:
        # Se la pila finisce con una sequenza completa scoperta (dal Re all'Asso,
        # stesso seme) la toglie: esce dal gioco. Restituisce le carte tolte.
        n = len(self.VALORI)
        if len(pila) - n < coperte or len(pila) < n:
            return 0
        coda = pila[-n:]
        if all(c[1] == coda[0][1] for c in coda) and \
                [self._rango(c) for c in coda] == list(range(n, 0, -1)):
            del pila[-n:]
            self._uscite.extend(coda)
            return n
        return 0

    def _mosse_riempi(self, stato) -> list:
        """Mosse legali: riempi - cima(zona)(tallone) -> ogni_pila(zona)(tavolo) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.tavolo))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.tavolo[_i_a].extend(_carte)
        return stato

    def _mosse_coppia_stesso_valore(self, stato) -> list:
        """Mosse legali: coppia_stesso_valore - coppia(tavolo, pescata) fuori dal gioco se stesso_valore"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.tavolo):
            if _p:
                _libere.append((('tavolo', _i, -1), _p[-1]))
        if self.pescata:
            _libere.append((('pescata', None, -1), self.pescata[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(_x[1][0], []).append(_x)
        mosse = []
        for _parte in _parti.values():
            for _n in (2,):
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if len({_c[0] for _c in _g}) == 1:
                        mosse.append(('coppia_stesso_valore', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_coppia_stesso_valore(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self._uscite.append(_pila.pop(_pos))
        # DA COMPLETARE: effetto «rimuovi_sequenza»
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Mosse legali: pesca - cima(zona)(tallone) -> cima(zona)(pescata) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pescata)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('pesca', _i_da, _k, _i_a))
        return mosse

    def _applica_pesca(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pescata.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_riempi(stato)
        mosse += self._mosse_coppia_stesso_valore(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi':
            stato = self._applica_riempi(stato, mossa)
        elif tipo == 'coppia_stesso_valore':
            stato = self._applica_coppia_stesso_valore(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'tavolo': [list(_p) for _p in self.tavolo],
            'pescata': list(self.pescata),
            'eliminate': self.eliminate,
            '_uscite': list(self._uscite),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.tavolo = [list(_p) for _p in salvato['tavolo']]
        self.pescata = list(salvato['pescata'])
        self.eliminate = salvato['eliminate']
        self._uscite = list(salvato['_uscite'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.tavolo)), tuple(self.pescata), self.eliminate, tuple(self._uscite),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self._uscite))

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

    def gioca(self, stop_check=None, callback_snapshot=None):
        """Esegue una partita ed emette uno snapshot per ogni mossa."""
        def emit(label=''):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        stato = None  # i metodi generati dal DSL lavorano direttamente su self.*
        emit('Inizio')
        viste = {self._chiave_posizione()}
        interrotta = False  # fermata con STOP

        for _ in range(10_000):  # limite di sicurezza
            if stop_check and stop_check():
                interrotta = True
                break

            mosse_totali = self._mosse_da_stato(stato)
            if self._carte_rimaste() <= 0:  # vittoria
                break
            if not mosse_totali:  # sconfitta
                break

            # Scelta: la prima mossa, in ordine di priorità, che porta a una
            # posizione mai vista. Così la partita non gira a vuoto: un giro del
            # tallone senza progressi riporta a una posizione già vista e finisce.
            scelta = None
            salvato = self._salva()
            for mossa in mosse_totali:
                stato = self._applica_mossa(stato, mossa)
                chiave = self._chiave_posizione()
                if chiave not in viste:
                    viste.add(chiave)
                    scelta = mossa
                    break
                self._ripristina(salvato)
            if scelta is None:
                break  # nessuna mossa utile: partita bloccata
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
    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI))
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=QuadratoWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Quadrato_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 316, 260
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    _y_auto = margin_y + int(BB_H * _sc) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sc)
    _tallone_y0 = margin_y + int((118 - BB_Y) * _sc)
    _tallone_w, _tallone_h = int(40 * _sc), int(106 * _sc)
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

    # ── tavolo (griglia) ──
    _tavolo_x0 = margin_x + int((72 - BB_X) * _sc)
    _tavolo_y0 = margin_y + int((80 - BB_Y) * _sc)
    _tavolo_w, _tavolo_h = int(192 * _sc), int(192 * _sc)
    _tavolo_nc = 3   # pile per riga
    _tavolo_dx, _tavolo_dy = max(_tavolo_w // _tavolo_nc, CARD_W + 4), 0
    _tavolo_dr = max(_tavolo_h // 3, CARD_H + 4)   # passo tra le righe
    tavolo_raw = data.get("tavolo", [])
    _tavolo_lst = tavolo_raw if isinstance(tavolo_raw, list) else []
    for _ci in range(9):
        _col = _tavolo_lst[_ci] if _ci < len(_tavolo_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _tavolo_x0 + (_ci % _tavolo_nc) * _tavolo_dx,
            "y":          _tavolo_y0 + (_ci // _tavolo_nc) * _tavolo_dr + _ci * _tavolo_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── pescata (pila) ──
    _pescata_x0 = margin_x + int((288 - BB_X) * _sc)
    _pescata_y0 = margin_y + int((120 - BB_Y) * _sc)
    _pescata_w, _pescata_h = int(40 * _sc), int(104 * _sc)
    _pescata_dx, _pescata_dy = max(_pescata_w // 5, CARD_W + 4), 0
    _pescata_nc, _pescata_dr = 5, 0   # una sola fila
    pescata_raw = data.get("pescata", [])
    _pescata_lst = pescata_raw if isinstance(pescata_raw, list) else []
    _pescata_top = _pescata_lst[-1] if _pescata_lst else None
    nodi.append({
        "carta":      _pescata_top,
        "x":          _pescata_x0,
        "y":          _pescata_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pescata_top is None,
        "depth":      len(_pescata_lst),
        "carte":      len(_pescata_lst),   # numero di carte (opzione del tavolo)
    })

    # ── eliminate (contatore) ──
    _eliminate_x0 = margin_x + int((12 - BB_X) * _sc)
    _eliminate_y0 = margin_y + int((12 - BB_Y) * _sc)
    _eliminate_w, _eliminate_h = int(40 * _sc), int(42 * _sc)
    _eliminate_dx, _eliminate_dy = max(_eliminate_w // 5, CARD_W + 4), 0
    _eliminate_nc, _eliminate_dr = 5, 0   # una sola fila
    eliminate_raw = data.get("eliminate", [])
    _eliminate_v = eliminate_raw if isinstance(eliminate_raw, int) else 0
    nodi.append({
        "tipo":       "contatore",
        "label":      "Eliminate",
        "valore":     _eliminate_v,
        "x":          _eliminate_x0,
        "y":          _eliminate_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Mazzo a scelta (predefinito 52 carte).", "Mossa obbligata: i posti vuoti della griglia si riempiono da soli dal tallone (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico.", "La carta pescata resta a parte (pila «pescata») e non copre una carta della griglia: se non forma una coppia la partita è bloccata."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: Tipo mazzo (52 carte).\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 43 carte coperte con 52 carte, 31 con 40.\n- Altre zone: posto per la carta pescata, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo e la carta pescata.\n- Eliminazioni: due carte dello stesso valore.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone, dopo ogni coppia.\n- Uso del tallone: se sul tavolo non ci sono coppie si pesca una carta, che deve fare coppia con una del tavolo.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tavolo e tallone sono vuoti.\n- Sconfitta: la carta pescata non fa coppia, oppure il tallone è finito e non ci sono coppie.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina la prima coppia trovata.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: Tipo mazzo (52 carte).\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 43 carte coperte con 52 carte, 31 con 40.\n- Altre zone: posto per la carta pescata, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo e la carta pescata.\n- Eliminazioni: due carte dello stesso valore.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone, dopo ogni coppia.\n- Uso del tallone: se sul tavolo non ci sono coppie si pesca una carta, che deve fare coppia con una del tavolo.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tavolo e tallone sono vuoti.\n- Sconfitta: la carta pescata non fa coppia, oppure il tallone è finito e non ci sono coppie.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina la prima coppia trovata.\n- Regole non applicate: non applicabile.", "fonte": "", "regole_non_esprimibili": [], "titolo": "Quadrato (versione del wizard)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Mossa obbligata: i posti vuoti della griglia si riempiono da soli dal tallone (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico.", "modifiche": [["m", "riempi", {"effetto": "nessuno"}]], "frasi": [["Mossa obbligata: i posti vuoti della griglia si riempiono da soli dal tallone (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico.", "Risposta «No»: riempire i posti vuoti è facoltativo."]]}], "note": ["Mazzo a scelta (predefinito 52 carte)."]}, "builder_originale": null, "designer": [{"h": 106, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 118}, {"h": 192, "label": "Tavolo", "nome": "tavolo", "props": {"n": 9, "n_cols": 3, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 192, "x": 72, "y": 80}, {"h": 104, "label": "Carta pescata", "nome": "pescata", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 288, "y": 120}, {"h": 42, "label": "Eliminate", "nome": "eliminate", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 12, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "tavolo"}, {"carte": 43, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: Tipo mazzo (52 carte).\n\n2. Preparazione del tavolo\n- Tavolo: 9 posti in quadrato 3×3, una carta ciascuno.\n- Carte coperte: nessuna.\n- Tallone: 43 carte coperte con 52 carte, 31 con 40.\n- Altre zone: posto per la carta pescata, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: tutte quelle sul tavolo e la carta pescata.\n- Eliminazioni: due carte dello stesso valore.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono subito dal tallone, dopo ogni coppia.\n- Uso del tallone: se sul tavolo non ci sono coppie si pesca una carta, che deve fare coppia con una del tavolo.\n- Giri del tallone: non applicabile.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tavolo e tallone sono vuoti.\n- Sconfitta: la carta pescata non fa coppia, oppure il tallone è finito e non ci sono coppie.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: si elimina la prima coppia trovata.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": true, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "n_mazzi": 1, "nome": "D_Quadrato_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "tavolo", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "automatica", "nome": "riempi", "op": "", "param": ""}, {"a": "fuori_gioco", "a_zona": "", "condizione": "stesso_valore", "condizione2": "sempre", "da": "coppia(zona)", "da_zona": "tavolo,pescata", "effetto": "rimuovi_sequenza", "nome": "coppia_stesso_valore", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "pescata", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Tavolo", "n": 9, "nome": "tavolo", "tipo": "griglia"}, {"etichetta": "Carta pescata", "nome": "pescata", "tipo": "pila"}, {"conta": "carte_uscite", "etichetta": "Eliminate", "nome": "eliminate", "tipo": "contatore"}]}
