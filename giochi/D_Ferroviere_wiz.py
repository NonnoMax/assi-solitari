from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI40, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Ferroviere_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo.\n"
        "- Ordine dei valori: conta solo indovinare la carta esatta, valore e seme.\n"
        "- Opzioni: Tipo mazzo (52 carte).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: il mazzo coperto al centro, un posto a sinistra e uno a destra, vuoti.\n"
        "- Carte coperte: tutte.\n"
        "- Tallone: tutto il mazzo, al centro.\n"
        "- Altre zone: la carta pensata.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima del centro.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: si pensa una carta non ancora indovinata e si gira la cima del centro: se è quella va a sinistra, altrimenti a destra.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si gira una carta alla volta, ogni volta pensando una carta.\n"
        "- Giri del tallone: senza limite: finito il centro, le carte di destra si mescolano e tornano al centro.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono indovinate al primo giro.\n"
        "- Sconfitta: serve più di un giro.\n"
        "- Risultato: giri in più oltre il primo (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: la carta pensata è scelta a caso fra quelle non ancora indovinate.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "mazzo", "etichetta": "Tipo mazzo", "tipo": "scelta", "opzioni": ["40 carte", "52 carte"], "default": "52 carte"},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Giri in più", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "centro",
                "tipo": "pila_coperta",
                "etichetta": "Centro"
            },
            {
                "nome": "sinistro",
                "tipo": "scarti",
                "etichetta": "Sinistra (indovinate)"
            },
            {
                "nome": "destro",
                "tipo": "pila",
                "etichetta": "Destra"
            },
            {
                "nome": "pensata",
                "tipo": "carta_pensata",
                "etichetta": "Carta pensata"
            },
            {
                "nome": "giri",
                "tipo": "contatore",
                "etichetta": "Giri in più",
                "conta": "mosse(nuovo_giro)"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Ferroviere_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class FerroviereWiz:
    """Logica di una singola partita a D_Ferroviere_wiz."""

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
        self.centro: list = []  # pila singola
        self.sinistro: list = []  # pila singola (carte uscite dal gioco)
        self.destro: list = []  # pila singola
        self.pensata = None  # carta pensata (non è una carta del tavolo)
        self.giri: int = 0  # contatore
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # centro: resto, coperte: tutte
        self.centro.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)
        self._pensa()  # la prima carta pensata

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "d_ferroviere_wiz",
                    "data": {
                        "centro": list(getattr(self, "centro", [])),
                        "sinistro": list(getattr(self, "sinistro", [])),
                        "destro": list(getattr(self, "destro", [])),
                        "pensata": getattr(self, "pensata", None),
                        "giri": getattr(self, "giri", 0),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA indovinata           cima(zona)(centro) -> cima(zona)(sinistro)  SE uguale_pensata  EFF nessuno
    # MOSSA sbagliata            cima(zona)(centro) -> cima(zona)(destro)  SE sempre  EFF nessuno
    # MOSSA nuovo_giro           tutta(zona)(destro) -> cima(zona)(centro)  SE zona_vuota  EFF mescola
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

    def _pensa(self):
        # Pensa a caso una carta tra quelle del mazzo non ancora sistemate.
        fuori = set()
        fuori.update(self.sinistro)
        possibili = [c for c in self._mazzo_orig if c not in fuori]
        self.pensata = self._rng.choice(possibili) if possibili else None

    def _mosse_indovinata(self, stato) -> list:
        """Mosse legali: indovinata - cima(zona)(centro) -> cima(zona)(sinistro) se uguale_pensata"""
        mosse = []
        _sorgenti = [(None, self.centro, 1)] if self.centro else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.sinistro)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _da_carta == self.pensata:
                    mosse.append(('indovinata', _i_da, _k, _i_a))
        return mosse

    def _applica_indovinata(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.centro
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.sinistro.extend(_carte)
        return stato

    def _mosse_sbagliata(self, stato) -> list:
        """Mosse legali: sbagliata - cima(zona)(centro) -> cima(zona)(destro) se sempre"""
        mosse = []
        _sorgenti = [(None, self.centro, 1)] if self.centro else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.destro)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('sbagliata', _i_da, _k, _i_a))
        return mosse

    def _applica_sbagliata(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.centro
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.destro.extend(_carte)
        return stato

    def _mosse_nuovo_giro(self, stato) -> list:
        """Mosse legali: nuovo_giro - tutte le carte di destro -> cima(zona)(centro)"""
        _carte = list(self.destro)
        if not _carte:
            return []
        _pila_da = self.destro
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.centro)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if _a_carta is None:
                mosse.append(('nuovo_giro', None, len(_carte), _i_a))
        return mosse

    def _applica_nuovo_giro(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        _carte += self.destro
        self.destro.clear()
        self._rng.shuffle(_carte)
        self.centro.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_indovinata(stato)
        mosse += self._mosse_sbagliata(stato)
        mosse += self._mosse_nuovo_giro(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'indovinata':
            stato = self._applica_indovinata(stato, mossa)
        elif tipo == 'sbagliata':
            stato = self._applica_sbagliata(stato, mossa)
        elif tipo == 'nuovo_giro':
            stato = self._applica_nuovo_giro(stato, mossa)
            self.giri += 1  # contatore mosse(nuovo_giro)
        self._pensa()  # dopo ogni mossa si pensa una carta nuova
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'centro': list(self.centro),
            'sinistro': list(self.sinistro),
            'destro': list(self.destro),
            'pensata': self.pensata,
            'giri': self.giri,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.centro = list(salvato['centro'])
        self.sinistro = list(salvato['sinistro'])
        self.destro = list(salvato['destro'])
        self.pensata = salvato['pensata']
        self.giri = salvato['giri']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.centro), tuple(self.sinistro), tuple(self.destro), self.pensata, self.giri,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.sinistro))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: contatore(giri)."""
        return self.giri

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not ((not self.centro and not self.destro and not self.pensata)) and not (not mosse_totali) and mosse_totali:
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
            if (not self.centro and not self.destro and not self.pensata):  # vittoria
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
    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI))
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=FerroviereWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Ferroviere_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 217, 266
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    _y_auto = margin_y + int(BB_H * _sc) + 24   # zone non disegnate

    # ── centro (pila_coperta) ──
    _centro_x0 = margin_x + int((100 - BB_X) * _sc)
    _centro_y0 = margin_y + int((12 - BB_Y) * _sc)
    _centro_w, _centro_h = int(40 * _sc), int(106 * _sc)
    _centro_dx, _centro_dy = max(_centro_w // 5, CARD_W + 4), 0
    _centro_nc, _centro_dr = 5, 0   # una sola fila
    centro_raw = data.get("centro", [])
    _centro_lst = centro_raw if isinstance(centro_raw, list) else []
    _centro_top = _centro_lst[-1] if _centro_lst else None
    nodi.append({
        "carta":      "##" if _centro_lst else None,
        "x":          _centro_x0,
        "y":          _centro_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _centro_top is None,
        "depth":      len(_centro_lst),
        "carte":      len(_centro_lst),   # numero di carte (opzione del tavolo)
    })

    # ── sinistro (scarti) ──
    _sinistro_x0 = margin_x + int((12 - BB_X) * _sc)
    _sinistro_y0 = margin_y + int((12 - BB_Y) * _sc)
    _sinistro_w, _sinistro_h = int(40 * _sc), int(106 * _sc)
    _sinistro_dx, _sinistro_dy = max(_sinistro_w // 5, CARD_W + 4), 0
    _sinistro_nc, _sinistro_dr = 5, 0   # una sola fila
    sinistro_raw = data.get("sinistro", [])
    _sinistro_lst = sinistro_raw if isinstance(sinistro_raw, list) else []
    _sinistro_top = _sinistro_lst[-1] if _sinistro_lst else None
    nodi.append({
        "carta":      _sinistro_top,
        "x":          _sinistro_x0,
        "y":          _sinistro_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _sinistro_top is None,
        "depth":      len(_sinistro_lst),
        "carte":      len(_sinistro_lst),   # numero di carte (opzione del tavolo)
    })

    # ── destro (pila) ──
    _destro_x0 = margin_x + int((189 - BB_X) * _sc)
    _destro_y0 = margin_y + int((12 - BB_Y) * _sc)
    _destro_w, _destro_h = int(40 * _sc), int(106 * _sc)
    _destro_dx, _destro_dy = max(_destro_w // 5, CARD_W + 4), 0
    _destro_nc, _destro_dr = 5, 0   # una sola fila
    destro_raw = data.get("destro", [])
    _destro_lst = destro_raw if isinstance(destro_raw, list) else []
    _destro_top = _destro_lst[-1] if _destro_lst else None
    nodi.append({
        "carta":      _destro_top,
        "x":          _destro_x0,
        "y":          _destro_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _destro_top is None,
        "depth":      len(_destro_lst),
        "carte":      len(_destro_lst),   # numero di carte (opzione del tavolo)
    })

    # ── pensata (carta_pensata) ──
    _pensata_x0 = margin_x + int((100 - BB_X) * _sc)
    _pensata_y0 = margin_y + int((172 - BB_Y) * _sc)
    _pensata_w, _pensata_h = int(40 * _sc), int(106 * _sc)
    _pensata_dx, _pensata_dy = max(_pensata_w // 5, CARD_W + 4), 0
    _pensata_nc, _pensata_dr = 5, 0   # una sola fila
    pensata_raw = data.get("pensata", [])
    _pensata_carta = pensata_raw if isinstance(pensata_raw, (list, tuple)) else None
    nodi.append({
        "carta":    _pensata_carta,
        "x":        _pensata_x0,
        "y":        _pensata_y0,
        "visibile": True,
        "vuoto":    _pensata_carta is None,
        "depth":    0,
    })

    # ── giri (contatore) ──
    _giri_x0 = margin_x + int((189 - BB_X) * _sc)
    _giri_y0 = margin_y + int((172 - BB_Y) * _sc)
    _giri_w, _giri_h = int(40 * _sc), int(53 * _sc)
    _giri_dx, _giri_dy = max(_giri_w // 5, CARD_W + 4), 0
    _giri_nc, _giri_dr = 5, 0   # una sola fila
    giri_raw = data.get("giri", [])
    _giri_v = giri_raw if isinstance(giri_raw, int) else 0
    nodi.append({
        "tipo":       "contatore",
        "label":      "Giri in più",
        "valore":     _giri_v,
        "x":          _giri_x0,
        "y":          _giri_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La carta pensata è scelta a caso tra quelle non ancora indovinate (non a sinistra), con un generatore casuale che dipende dal mazzo: le partite non sono le stesse dell'originale carta per carta, ma lo sono in media.", "L'originale rimescola il centro anche all'inizio del primo giro; qui il mazzo è già mescolato e non cambia nulla in media."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: conta solo indovinare la carta esatta, valore e seme.\n- Opzioni: Tipo mazzo (52 carte).\n\n2. Preparazione del tavolo\n- Tavolo: il mazzo coperto al centro, un posto a sinistra e uno a destra, vuoti.\n- Carte coperte: tutte.\n- Tallone: tutto il mazzo, al centro.\n- Altre zone: la carta pensata.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del centro.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: si pensa una carta non ancora indovinata e si gira la cima del centro: se è quella va a sinistra, altrimenti a destra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si gira una carta alla volta, ogni volta pensando una carta.\n- Giri del tallone: senza limite: finito il centro, le carte di destra si mescolano e tornano al centro.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono indovinate al primo giro.\n- Sconfitta: serve più di un giro.\n- Risultato: giri in più oltre il primo (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la carta pensata è scelta a caso fra quelle non ancora indovinate.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: conta solo indovinare la carta esatta, valore e seme.\n- Opzioni: Tipo mazzo (52 carte).\n\n2. Preparazione del tavolo\n- Tavolo: il mazzo coperto al centro, un posto a sinistra e uno a destra, vuoti.\n- Carte coperte: tutte.\n- Tallone: tutto il mazzo, al centro.\n- Altre zone: la carta pensata.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del centro.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: si pensa una carta non ancora indovinata e si gira la cima del centro: se è quella va a sinistra, altrimenti a destra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si gira una carta alla volta, ogni volta pensando una carta.\n- Giri del tallone: senza limite: finito il centro, le carte di destra si mescolano e tornano al centro.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono indovinate al primo giro.\n- Sconfitta: serve più di un giro.\n- Risultato: giri in più oltre il primo (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la carta pensata è scelta a caso fra quelle non ancora indovinate.\n- Regole non applicate: non applicabile.", "fonte": "giochi/D_Ferroviere.py", "regole_non_esprimibili": [], "titolo": "Ferroviere (versione wizard)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["L'originale rimescola il centro anche all'inizio del primo giro; qui il mazzo è già mescolato e non cambia nulla in media.", "La carta pensata è scelta a caso tra quelle non ancora indovinate (non a sinistra), con un generatore casuale che dipende dal mazzo: le partite non sono le stesse dell'originale carta per carta, ma lo sono in media."]}, "builder_originale": null, "designer": [{"h": 106, "label": "Centro", "nome": "centro", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 100, "y": 12}, {"h": 106, "label": "Sinistra (indovinate)", "nome": "sinistro", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 12, "y": 12}, {"h": 106, "label": "Destra", "nome": "destro", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 189, "y": 12}, {"h": 106, "label": "Carta pensata", "nome": "pensata", "props": {"tipo_zona": "carta_pensata"}, "tipo": "pila", "w": 40, "x": 100, "y": 172}, {"h": 53, "label": "Giri in più", "nome": "giri", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 189, "y": 172}], "distrib": [{"carte": 52, "coperte": "tutte", "schema": "resto", "zona": "centro"}], "fine": [{"esito": "vittoria", "tipo": "tutte_zone_vuote", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Giri in più", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: conta solo indovinare la carta esatta, valore e seme.\n- Opzioni: Tipo mazzo (52 carte).\n\n2. Preparazione del tavolo\n- Tavolo: il mazzo coperto al centro, un posto a sinistra e uno a destra, vuoti.\n- Carte coperte: tutte.\n- Tallone: tutto il mazzo, al centro.\n- Altre zone: la carta pensata.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del centro.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: si pensa una carta non ancora indovinata e si gira la cima del centro: se è quella va a sinistra, altrimenti a destra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si gira una carta alla volta, ogni volta pensando una carta.\n- Giri del tallone: senza limite: finito il centro, le carte di destra si mescolano e tornano al centro.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono indovinate al primo giro.\n- Sconfitta: serve più di un giro.\n- Risultato: giri in più oltre il primo (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: la carta pensata è scelta a caso fra quelle non ancora indovinate.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": true, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "n_mazzi": 1, "nome": "D_Ferroviere_wiz", "risultato": "contatore(giri)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "sinistro", "condizione": "uguale_pensata", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "centro", "effetto": "nessuno", "nome": "indovinata", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "destro", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "centro", "effetto": "nessuno", "nome": "sbagliata", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "centro", "condizione": "zona_vuota", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "destro", "effetto": "mescola", "nome": "nuovo_giro", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Centro", "nome": "centro", "tipo": "pila_coperta"}, {"etichetta": "Sinistra (indovinate)", "nome": "sinistro", "tipo": "scarti"}, {"etichetta": "Destra", "nome": "destro", "tipo": "pila"}, {"etichetta": "Carta pensata", "nome": "pensata", "tipo": "carta_pensata"}, {"conta": "mosse(nuovo_giro)", "etichetta": "Giri in più", "nome": "giri", "tipo": "contatore"}]}
