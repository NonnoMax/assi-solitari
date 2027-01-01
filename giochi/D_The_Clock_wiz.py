from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_The_Clock_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (ore 1) al Fante (ore 11) e alla Donna (ore 12); i Re stanno al centro.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 13 mazzetti da 4 carte (52 in tutto): 12 in cerchio come le ore e uno al centro.\n"
        "- Carte coperte: tutte.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta scoperta.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta scoperta va sotto il mazzetto del suo valore e si gira la cima di quel mazzetto.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: si comincia dal mazzetto al centro.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono scoperte quando esce il quarto Re.\n"
        "- Sconfitta: il quarto Re esce mentre ci sono ancora carte coperte.\n"
        "- Risultato: carte ancora coperte (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte coperte", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "orologio",
                "tipo": "circolare",
                "etichetta": "Orologio (Re al centro)",
                "n": 13,
                "disposizione": "orologio"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_The_Clock_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class TheClockWiz:
    """Logica di una singola partita a D_The_Clock_wiz."""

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
        self.orologio: list = [[] for _ in range(13)]  # 13 pile
        self.orologio_coperte: list = [0] * len(self.orologio)  # quante carte coperte in fondo a ogni pila
        self.orologio_scoperte_sotto: list = [0] * len(self.orologio)  # delle prime _coperte, quante sono scoperte (posate sotto)
        self._corrente = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # orologio: per_pila (4), coperte: tutte
        for _i in range(len(self.orologio)):
            self.orologio[_i].extend(_carte[_pos:_pos + 4])
            _pos += 4
        self.orologio_coperte = [max(len(_p), 0) for _p in self.orologio]
        # Le carte non distribuite restano fuori dal gioco.
        # Si scopre la carta in cima all'ultima pila: da lì si comincia
        self._corrente = len(self.orologio) - 1
        self.orologio_coperte[-1] -= 1

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "d_the_clock_wiz",
                    "data": {
                        "orologio": [list(c) for c in getattr(self, "orologio", [])],
                        "orologio_coperte": list(self.orologio_coperte),
                        "orologio_scoperte_sotto": list(self.orologio_scoperte_sotto),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA posto                ogni_pila(zona)(orologio) -> posto_della_carta(zona)(orologio)  SE sempre  EFF gira_sotto
    # ── Fine partita ───────────────────────────────────────────
    # SCONFITTA    se quarto_re(orologio)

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
        r = self._rango(carta) - 1
        if n_pile >= len(self.SEMI) * (len(self.VALORI) - 1):
            k = n_pile // len(self.SEMI)
            return self.SEMI.index(carta[1]) * k + r if r < k else None
        return r if r < n_pile else None

    def _mosse_posto(self, stato) -> list:
        """Mosse legali: posto - ogni_pila(zona)(orologio) -> posto_della_carta(zona)(orologio) se sempre"""
        mosse = []
        _sorgenti = [(self._corrente, self.orologio[self._corrente], 1)] if len(self.orologio[self._corrente]) > self.orologio_coperte[self._corrente] else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _posto = self._posto_della_carta(_da_carta, len(self.orologio))
            _destinazioni = [(_posto, self.orologio[_posto])] if _posto is not None else []
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('posto', _i_da, _k, _i_a))
        return mosse

    def _applica_posto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.orologio[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.orologio[_i_a]
        _pila_a[0:0] = _carte  # sotto la pila
        self.orologio_scoperte_sotto[_i_a] += 1
        self.orologio_coperte[_i_a] += 1
        if self.orologio_coperte[_i_a] - self.orologio_scoperte_sotto[_i_a] > 0:
            self.orologio_coperte[_i_a] -= 1  # si scopre la carta in cima
        self._corrente = _i_a  # da qui si prosegue
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_posto(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'posto':
            stato = self._applica_posto(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'orologio': [list(_p) for _p in self.orologio],
            'orologio_coperte': list(self.orologio_coperte),
            'orologio_scoperte_sotto': list(self.orologio_scoperte_sotto),
            '_corrente': self._corrente,
        }

    def _ripristina(self, salvato: dict):
        self.orologio = [list(_p) for _p in salvato['orologio']]
        self.orologio_coperte = list(salvato['orologio_coperte'])
        self.orologio_scoperte_sotto = list(salvato['orologio_scoperte_sotto'])
        self._corrente = salvato['_corrente']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.orologio)), tuple(self.orologio_coperte), tuple(self.orologio_scoperte_sotto),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return self._risultato()  # nessuna zona di carte sistemate: vale il risultato

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: coperte(orologio)."""
        return sum(_c - _s for _c, _s in zip(self.orologio_coperte, self.orologio_scoperte_sotto))

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (False) and not ((self.orologio[self._corrente][-1][0] == 'K' and self.orologio_scoperte_sotto[-1] == 3)) and mosse_totali:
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
            if False:  # vittoria
                break
            if (self.orologio[self._corrente][-1][0] == 'K' and self.orologio_scoperte_sotto[-1] == 3):  # sconfitta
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
    valori = VALORI52
    engine = GameEngine(game_class=TheClockWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_The_Clock_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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

    # ── orologio (circolare) ──
    _orologio_x0 = margin_x + int((12 - BB_X) * _sx)
    _orologio_y0 = margin_y + int((12 - BB_Y) * _sy)
    _orologio_w, _orologio_h = int(296 * _sc), int(356 * _sc)
    _orologio_dx, _orologio_dy = max(_orologio_w // 13, CARD_W + 4), 0
    _orologio_nc, _orologio_dr = 13, 0   # una sola fila
    orologio_raw = data.get("orologio", [])
    import math as _math
    from core.geometria import posto_in_cerchio as _posto_cerchio
    _orologio_lst  = orologio_raw if isinstance(orologio_raw, list) else []
    _cx_orologio   = _orologio_x0 + _orologio_w // 2
    _cy_orologio   = _orologio_y0 + _orologio_h // 2
    _raggio_orologio = max(min(_orologio_w, _orologio_h) // 2 - CARD_H // 2, CARD_H)
    for _ci in range(13):
        _cs, _sn = _posto_cerchio(_ci, 13, True)   # ore dell'orologio, l'ultima al centro
        _pila = _orologio_lst[_ci] if _ci < len(_orologio_lst) else None
        # pila (lista di carte, se ne vede la cima) o carta sola
        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila
        _nc = data.get("orologio_coperte", [])
        _ns = data.get("orologio_scoperte_sotto", [])
        if _carta is not None and _ci < len(_nc) and \
                (_ns[_ci] if _ci < len(_ns) else 0) <= len(_pila) - 1 < _nc[_ci]:
            _carta = "##"
        nodi.append({
            "carta":    _carta,
            "x":        int(_cx_orologio + _raggio_orologio * _cs) - 24,
            "y":        int(_cy_orologio + _raggio_orologio * _sn) - 32,
            "visibile": True,
            "vuoto":    _carta is None,
            "depth":    len(_pila) if isinstance(_pila, list) else 0,
            "carte":    len(_pila) if isinstance(_pila, list) else 0,
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La carta scoperta resta in cima al mazzetto da cui è uscita finché non la si sposta: così sul tavolo si vede sempre qual è la carta da giocare.", "Le 13 pile sono una zona sola: le prime 12 sono le ore (la prima è l'una) e l'ultima, i Re, sta al centro.", "La partita finisce appena il quarto Re viene scoperto: si vince se allora non resta nessuna carta coperta, altrimenti si perde.", "Non ci sono scelte: ogni carta scoperta va obbligatoriamente al suo posto, quindi il gioco è deterministico (D_)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (ore 1) al Fante (ore 11) e alla Donna (ore 12); i Re stanno al centro.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 13 mazzetti da 4 carte (52 in tutto): 12 in cerchio come le ore e uno al centro.\n- Carte coperte: tutte.\n- Tallone: non applicabile.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la carta scoperta.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta scoperta va sotto il mazzetto del suo valore e si gira la cima di quel mazzetto.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: si comincia dal mazzetto al centro.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scoperte quando esce il quarto Re.\n- Sconfitta: il quarto Re esce mentre ci sono ancora carte coperte.\n- Risultato: carte ancora coperte (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (ore 1) al Fante (ore 11) e alla Donna (ore 12); i Re stanno al centro.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 13 mazzetti da 4 carte (52 in tutto): 12 in cerchio come le ore e uno al centro.\n- Carte coperte: tutte.\n- Tallone: non applicabile.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la carta scoperta.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta scoperta va sotto il mazzetto del suo valore e si gira la cima di quel mazzetto.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: si comincia dal mazzetto al centro.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scoperte quando esce il quarto Re.\n- Sconfitta: il quarto Re esce mentre ci sono ancora carte coperte.\n- Risultato: carte ancora coperte (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/The_Clock_%28patience%29", "regole_non_esprimibili": [], "titolo": "The Clock (Orologio)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["La carta scoperta resta in cima al mazzetto da cui è uscita finché non la si sposta: così sul tavolo si vede sempre qual è la carta da giocare.", "Le 13 pile sono una zona sola: le prime 12 sono le ore (la prima è l'una) e l'ultima, i Re, sta al centro.", "Non ci sono scelte: ogni carta scoperta va obbligatoriamente al suo posto, quindi il gioco è deterministico (D_)."]}, "builder_originale": null, "designer": [{"h": 356, "label": "Orologio (Re al centro)", "nome": "orologio", "props": {"disposizione": "orologio", "n": 13, "tipo_zona": "circolare"}, "tipo": "circolare", "w": 296, "x": 12, "y": 12}], "distrib": [{"carte": 4, "coperte": "tutte", "schema": "per_pila", "zona": "orologio"}], "fine": [{"esito": "sconfitta", "tipo": "quarto_re", "zona": "orologio"}], "meta": {"asse_x": "Carte coperte", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (ore 1) al Fante (ore 11) e alla Donna (ore 12); i Re stanno al centro.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 13 mazzetti da 4 carte (52 in tutto): 12 in cerchio come le ore e uno al centro.\n- Carte coperte: tutte.\n- Tallone: non applicabile.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la carta scoperta.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta scoperta va sotto il mazzetto del suo valore e si gira la cima di quel mazzetto.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: si comincia dal mazzetto al centro.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scoperte quando esce il quarto Re.\n- Sconfitta: il quarto Re esce mentre ci sono ancora carte coperte.\n- Risultato: carte ancora coperte (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_The_Clock_wiz", "risultato": "coperte(orologio)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "posto_della_carta(zona)", "a_zona": "orologio", "condizione": "sempre", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "orologio", "effetto": "gira_sotto", "nome": "posto", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"disposizione": "orologio", "etichetta": "Orologio (Re al centro)", "n": 13, "nome": "orologio", "tipo": "circolare"}]}
