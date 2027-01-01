from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI40

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Paolino_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40, un mazzo dall'Asso al 7 con Fante, Donna e Re.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 righe da 9 posti, uno per ogni carta dal 2 al Re; davanti a ogni riga c'è il suo Asso.\n"
        "- Carte coperte: tutte tranne gli Assi.\n"
        "- Tallone: la sola carta scoperta all'inizio, presa dal primo posto.\n"
        "- Altre zone: 4 Assi, uno per riga.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta scoperta.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta scoperta va al suo posto, nella riga del suo seme e nella colonna del suo valore; si scopre la carta che c'era.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: il primo posto è vuoto dall'inizio e si riempie con la carta che gli spetta.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: non ci sono scelte: ogni carta ha un posto solo.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono al loro posto.\n"
        "- Sconfitta: esce la carta che spetta al primo posto quando ce ne sono ancora di coperte.\n"
        "- Risultato: posti senza la loro carta (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: anche i Re hanno il loro posto, l'ultimo della riga, invece di essere scartati.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Posti fuori posto", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "assi",
                "tipo": "basi_seme",
                "etichetta": "Assi (colonna dei semi)"
            },
            {
                "nome": "mano",
                "tipo": "pila",
                "etichetta": "Carta in mano"
            },
            {
                "nome": "posti",
                "tipo": "griglia",
                "etichetta": "Posti (4 righe da 9)",
                "n": 36
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Paolino_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class PaolinoWiz:
    """Logica di una singola partita a D_Paolino_wiz."""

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
        self.assi: dict = {s: [] for s in semi}  # basi per seme
        self.mano: list = []  # pila singola
        self.posti: list = [[] for _ in range(36)]  # 36 pile
        self.posti_coperte: list = [0] * len(self.posti)  # quante carte coperte in fondo a ogni pila
        self.posti_scoperte_sotto: list = [0] * len(self.posti)  # delle prime _coperte, quante sono scoperte (posate sotto)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # assi: assi (4)
        for _s in self.assi:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.assi[_s].append(_asso)
        # mano: n_carte (1)
        self.mano.extend(_carte[_pos:_pos + 1])
        _pos += 1
        # posti: a_giro (35), coperte: tutte
        for _i in range(35):  # una carta per pila, a giro
            self.posti[_i % len(self.posti)].append(_carte[_pos + _i])
        _pos += 35
        self.posti_coperte = [max(len(_p), 0) for _p in self.posti]
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "d_paolino_wiz",
                    "data": {
                        "assi": {s: list(v) for s, v in getattr(self, "assi", {}).items()},
                        "mano": list(getattr(self, "mano", [])),
                        "posti": [list(c) for c in getattr(self, "posti", [])],
                        "posti_coperte": list(self.posti_coperte),
                        "posti_scoperte_sotto": list(self.posti_scoperte_sotto),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA metti_al_posto       cima(zona)(mano) -> posto_della_carta(zona)(posti)  SE sempre  EFF scambia_cima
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

    def _posto_della_carta(self, carta, n_pile):
        # Pila che spetta alla carta: con una pila per seme e valore i semi sono in
        # fila (pile 0..k-1 il primo seme…); altrimenti la pila i è del valore i+1.
        r = self._rango(carta) - self._rango(('2', ''))
        if r < 0:
            return None
        if n_pile >= len(self.SEMI) * (len(self.VALORI) - 1):
            k = n_pile // len(self.SEMI)
            return self.SEMI.index(carta[1]) * k + r if r < k else None
        return r if r < n_pile else None

    def _mosse_metti_al_posto(self, stato) -> list:
        """Mosse legali: metti_al_posto - cima(zona)(mano) -> posto_della_carta(zona)(posti) se sempre"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _posto = self._posto_della_carta(_da_carta, len(self.posti))
            _destinazioni = [(_posto, self.posti[_posto])] if _posto is not None else []
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('metti_al_posto', _i_da, _k, _i_a))
        return mosse

    def _applica_metti_al_posto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.posti[_i_a]
        _pila_a[0:0] = _carte  # sotto la pila
        _pila_da.append(_pila_a.pop())  # la carta che era in cima torna da dove veniva
        if len(_pila_a) == len(_carte): self.posti_coperte[_i_a] = 0
        self.posti_scoperte_sotto[_i_a] = min(self.posti_scoperte_sotto[_i_a] + len(_carte), self.posti_coperte[_i_a])  # scoperte, sotto le coperte
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_metti_al_posto(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'metti_al_posto':
            stato = self._applica_metti_al_posto(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'assi': {_s: list(_p) for _s, _p in self.assi.items()},
            'mano': list(self.mano),
            'posti': [list(_p) for _p in self.posti],
            'posti_coperte': list(self.posti_coperte),
            'posti_scoperte_sotto': list(self.posti_scoperte_sotto),
        }

    def _ripristina(self, salvato: dict):
        self.assi = {_s: list(_p) for _s, _p in salvato['assi'].items()}
        self.mano = list(salvato['mano'])
        self.posti = [list(_p) for _p in salvato['posti']]
        self.posti_coperte = list(salvato['posti_coperte'])
        self.posti_scoperte_sotto = list(salvato['posti_scoperte_sotto'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(tuple(_p) for _p in self.assi.values()), tuple(self.mano), tuple(map(tuple, self.posti)), tuple(self.posti_coperte), tuple(self.posti_scoperte_sotto),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.assi.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: fuori_posto(posti)."""
        return sum(1 for _i, _p in enumerate(self.posti) if any(self._posto_della_carta(_c, len(self.posti)) != _i for _c in _p))

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._risultato() == 0) and not (not mosse_totali) and mosse_totali:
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
            if self._risultato() == 0:  # vittoria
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
    valori = VALORI40
    engine = GameEngine(game_class=PaolinoWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Paolino_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 0.54), max(_sc, 0.81)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── assi (basi_seme) ──
    _assi_x0 = margin_x + int((12 - BB_X) * _sx)
    _assi_y0 = margin_y + int((47 - BB_Y) * _sy)
    _assi_w, _assi_h = int(40 * _sc), int(284 * _sc)
    _assi_dx, _assi_dy = max(_assi_w // 4, CARD_W + 4), 0
    _assi_nc, _assi_dr = 4, 0   # una sola fila
    assi_raw = data.get("assi", {})
    _assi_nc, _assi_dr, _assi_dx = 1, CARD_H + 6, 0
    _semi_ord_assi = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_assi):
        _p = assi_raw.get(_s, []) if isinstance(assi_raw, dict) \
            else (assi_raw[_i] if _i < len(assi_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _assi_x0 + (_i % _assi_nc) * _assi_dx,
            "y":          _assi_y0 + (_i // _assi_nc) * _assi_dr + _i * _assi_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── mano (pila) ──
    _mano_x0 = margin_x + int((145 - BB_X) * _sx)
    _mano_y0 = margin_y + int((12 - BB_Y) * _sy)
    _mano_w, _mano_h = int(40 * _sc), int(64 * _sc)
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

    # ── posti (griglia) ──
    _posti_x0 = margin_x + int((47 - BB_X) * _sx)
    _posti_y0 = margin_y + int((101 - BB_Y) * _sy)
    _posti_w, _posti_h = int(260 * _sc), int(267 * _sc)
    _posti_nc = 9   # pile per riga
    _posti_dx, _posti_dy = max(_posti_w // _posti_nc, CARD_W + 4), 0
    _posti_dr = max(_posti_h // 4, CARD_H + 4)   # passo tra le righe
    posti_raw = data.get("posti", [])
    _posti_lst = posti_raw if isinstance(posti_raw, list) else []
    for _ci in range(36):
        _col = _posti_lst[_ci] if _ci < len(_posti_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _posti_x0 + (_ci % _posti_nc) * _posti_dx,
            "y":          _posti_y0 + (_ci // _posti_nc) * _posti_dr + _ci * _posti_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Anche i Re hanno il loro posto, l'ultimo della riga, invece di essere scartati."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 40, un mazzo dall'Asso al 7 con Fante, Donna e Re.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 righe da 9 posti, uno per ogni carta dal 2 al Re; davanti a ogni riga c'è il suo Asso.\n- Carte coperte: tutte tranne gli Assi.\n- Tallone: la sola carta scoperta all'inizio, presa dal primo posto.\n- Altre zone: 4 Assi, uno per riga.\n\n3. Mosse ammesse\n- Carte giocabili: la carta scoperta.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta scoperta va al suo posto, nella riga del suo seme e nella colonna del suo valore; si scopre la carta che c'era.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: il primo posto è vuoto dall'inizio e si riempie con la carta che gli spetta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non ci sono scelte: ogni carta ha un posto solo.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono al loro posto.\n- Sconfitta: esce la carta che spetta al primo posto quando ce ne sono ancora di coperte.\n- Risultato: posti senza la loro carta (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: anche i Re hanno il loro posto, l'ultimo della riga, invece di essere scartati.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 40, un mazzo dall'Asso al 7 con Fante, Donna e Re.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 righe da 9 posti, uno per ogni carta dal 2 al Re; davanti a ogni riga c'è il suo Asso.\n- Carte coperte: tutte tranne gli Assi.\n- Tallone: la sola carta scoperta all'inizio, presa dal primo posto.\n- Altre zone: 4 Assi, uno per riga.\n\n3. Mosse ammesse\n- Carte giocabili: la carta scoperta.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta scoperta va al suo posto, nella riga del suo seme e nella colonna del suo valore; si scopre la carta che c'era.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: il primo posto è vuoto dall'inizio e si riempie con la carta che gli spetta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non ci sono scelte: ogni carta ha un posto solo.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono al loro posto.\n- Sconfitta: esce la carta che spetta al primo posto quando ce ne sono ancora di coperte.\n- Risultato: posti senza la loro carta (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: anche i Re hanno il loro posto, l'ultimo della riga, invece di essere scartati.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Paolino", "verifiche": [{"accettata": true, "nota": ""}]}, "builder_originale": null, "designer": [{"h": 284, "label": "Assi (colonna dei semi)", "nome": "assi", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 12, "y": 47}, {"h": 64, "label": "Carta in mano", "nome": "mano", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 145, "y": 12}, {"h": 267, "label": "Posti (4 righe da 9)", "nome": "posti", "props": {"n": 36, "n_cols": 9, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 260, "x": 47, "y": 101}], "distrib": [{"carte": 4, "coperte": "nessuna", "schema": "assi", "zona": "assi"}, {"carte": 1, "coperte": "nessuna", "schema": "n_carte", "zona": "mano"}, {"carte": 35, "coperte": "tutte", "schema": "a_giro", "zona": "posti"}], "fine": [{"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Posti fuori posto", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 40, un mazzo dall'Asso al 7 con Fante, Donna e Re.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 righe da 9 posti, uno per ogni carta dal 2 al Re; davanti a ogni riga c'è il suo Asso.\n- Carte coperte: tutte tranne gli Assi.\n- Tallone: la sola carta scoperta all'inizio, presa dal primo posto.\n- Altre zone: 4 Assi, uno per riga.\n\n3. Mosse ammesse\n- Carte giocabili: la carta scoperta.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta scoperta va al suo posto, nella riga del suo seme e nella colonna del suo valore; si scopre la carta che c'era.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: il primo posto è vuoto dall'inizio e si riempie con la carta che gli spetta.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: non ci sono scelte: ogni carta ha un posto solo.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono al loro posto.\n- Sconfitta: esce la carta che spetta al primo posto quando ce ne sono ancora di coperte.\n- Risultato: posti senza la loro carta (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: anche i Re hanno il loro posto, l'ultimo della riga, invece di essere scartati.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": true, "m52": false, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Paolino_wiz", "risultato": "fuori_posto(posti)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "posto_della_carta(zona)", "a_zona": "posti", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "scambia_cima", "nome": "metti_al_posto", "op": "", "param": "| primo_posto:2"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Assi (colonna dei semi)", "nome": "assi", "tipo": "basi_seme"}, {"etichetta": "Carta in mano", "nome": "mano", "tipo": "pila"}, {"etichetta": "Posti (4 righe da 9)", "n": 36, "nome": "posti", "tipo": "griglia"}]}
