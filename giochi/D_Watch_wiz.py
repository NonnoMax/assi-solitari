from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Watch_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (ore 1) al Fante (ore 11) e alla Donna (ore 12); i Re stanno al centro.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 mazzetti da 4 carte, in cerchio come le ore (48 in tutto).\n"
        "- Carte coperte: tutte.\n"
        "- Tallone: 4 carte coperte, al centro.\n"
        "- Altre zone: non applicabile.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta scoperta.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta scoperta va sotto il mazzetto del suo valore e si gira la cima di quel mazzetto.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si gira la cima del centro all'inizio e dopo ogni Re.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: il quarto Re si scambia, una volta sola, con una carta ancora coperta, e si continua con quella.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono scoperte e al loro posto.\n"
        "- Sconfitta: ricompare il quarto Re e ci sono ancora carte coperte.\n"
        "- Risultato: mazzetti delle ore non a posto (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie; il quarto Re si scambia con la cima del primo mazzetto, dalle ore 1, che ha ancora carte coperte.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Mazzetti non risolti", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "ore",
                "tipo": "circolare",
                "etichetta": "Ore",
                "n": 12,
                "disposizione": "ore"
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Centro"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Watch_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class WatchWiz:
    """Logica di una singola partita a D_Watch_wiz."""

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
        self.ore: list = [[] for _ in range(12)]  # 12 pile
        self.ore_coperte: list = [0] * len(self.ore)  # quante carte coperte in fondo a ogni pila
        self.ore_scoperte_sotto: list = [0] * len(self.ore)  # delle prime _coperte, quante sono scoperte (posate sotto)
        self.tallone: list = []  # pila singola
        self._scambiato = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._uscite: list = []  # carte uscite dal gioco (eliminate)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # ore: per_pila (4), coperte: tutte
        for _i in range(len(self.ore)):
            self.ore[_i].extend(_carte[_pos:_pos + 4])
            _pos += 4
        self.ore_coperte = [max(len(_p), 0) for _p in self.ore]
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
                    "type": "d_watch_wiz",
                    "data": {
                        "ore": [list(c) for c in getattr(self, "ore", [])],
                        "ore_coperte": list(self.ore_coperte),
                        "ore_scoperte_sotto": list(self.ore_scoperte_sotto),
                        "tallone": list(getattr(self, "tallone", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA re                   cima(zona)(tallone) -> fuori_gioco(ore)  SE valori_elenco  PAR K  EFF scambia_re
    # MOSSA al_posto             cima(zona)(tallone) -> posto_della_carta(zona)(ore)  SE sempre  EFF scambia_cima
    # ── Fine partita ───────────────────────────────────────────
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
        r = self._rango(carta) - 1
        if n_pile >= len(self.SEMI) * (len(self.VALORI) - 1):
            k = n_pile // len(self.SEMI)
            return self.SEMI.index(carta[1]) * k + r if r < k else None
        return r if r < n_pile else None

    def _mosse_re(self, stato) -> list:
        """Mosse legali: re - il K esce; la partita finisce quando ricompare quello nascosto"""
        if not self.tallone or self.tallone[-1][0] != 'K' or \
                self._scambiato and sum(c[0] == 'K' for c in self._uscite) == 3:
            return []
        return [('re', None, 1, 0)]

    def _applica_re(self, stato, mossa):
        if not self._scambiato and sum(c[0] == 'K' for c in self._uscite) == 3:
            i = next((i for i in range(len(self.ore))
                      if self.ore_coperte[i] > self.ore_scoperte_sotto[i]), None)
            if i is not None:  # la carta coperta più in alto del primo mazzetto che ne ha
                p, j = self.ore[i], self.ore_coperte[i] - 1
                p[j], self.tallone[-1] = self.tallone[-1], p[j]
                self._scambiato = 1
                return stato
            if len(self.tallone) > 1:  # o quella sotto, al centro
                self.tallone[-2], self.tallone[-1] = self.tallone[-1], self.tallone[-2]
                self._scambiato = 1
                return stato
        self._uscite.append(self.tallone.pop())
        return stato

    def _mosse_al_posto(self, stato) -> list:
        """Mosse legali: al_posto - cima(zona)(tallone) -> posto_della_carta(zona)(ore) se sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _posto = self._posto_della_carta(_da_carta, len(self.ore))
            _destinazioni = [(_posto, self.ore[_posto])] if _posto is not None else []
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('al_posto', _i_da, _k, _i_a))
        return mosse

    def _applica_al_posto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.ore[_i_a]
        _pila_a[0:0] = _carte  # sotto la pila
        _pila_da.append(_pila_a.pop())  # la carta che era in cima torna da dove veniva
        if len(_pila_a) == len(_carte): self.ore_coperte[_i_a] = 0
        self.ore_scoperte_sotto[_i_a] = min(self.ore_scoperte_sotto[_i_a] + len(_carte), self.ore_coperte[_i_a])  # scoperte, sotto le coperte
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_re(stato)
        mosse += self._mosse_al_posto(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 're':
            stato = self._applica_re(stato, mossa)
        elif tipo == 'al_posto':
            stato = self._applica_al_posto(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'ore': [list(_p) for _p in self.ore],
            'tallone': list(self.tallone),
            'ore_coperte': list(self.ore_coperte),
            'ore_scoperte_sotto': list(self.ore_scoperte_sotto),
            '_uscite': list(self._uscite),
            '_scambiato': self._scambiato,
        }

    def _ripristina(self, salvato: dict):
        self.ore = [list(_p) for _p in salvato['ore']]
        self.tallone = list(salvato['tallone'])
        self.ore_coperte = list(salvato['ore_coperte'])
        self.ore_scoperte_sotto = list(salvato['ore_scoperte_sotto'])
        self._uscite = list(salvato['_uscite'])
        self._scambiato = salvato['_scambiato']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.ore)), tuple(self.tallone), tuple(self.ore_coperte), tuple(self.ore_scoperte_sotto), tuple(self._uscite),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self._uscite))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: coperte_o_fuori_posto(ore)."""
        return sum(1 for _i, _p in enumerate(self.ore) if self.ore_coperte[_i] > self.ore_scoperte_sotto[_i] or any(self._posto_della_carta(_c, len(self.ore)) != _i for _c in _p)) + (len(self.tallone) > 1)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (False) and not (not mosse_totali) and mosse_totali:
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
    valori = VALORI52
    engine = GameEngine(game_class=WatchWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Watch_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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

    # ── ore (circolare) ──
    _ore_x0 = margin_x + int((12 - BB_X) * _sx)
    _ore_y0 = margin_y + int((12 - BB_Y) * _sy)
    _ore_w, _ore_h = int(296 * _sc), int(356 * _sc)
    _ore_dx, _ore_dy = max(_ore_w // 12, CARD_W + 4), 0
    _ore_nc, _ore_dr = 12, 0   # una sola fila
    ore_raw = data.get("ore", [])
    import math as _math
    from core.geometria import posto_in_cerchio as _posto_cerchio
    _ore_lst  = ore_raw if isinstance(ore_raw, list) else []
    _cx_ore   = _ore_x0 + _ore_w // 2
    _cy_ore   = _ore_y0 + _ore_h // 2
    _raggio_ore = max(min(_ore_w, _ore_h) // 2 - CARD_H // 2, CARD_H)
    for _ci in range(12):
        _cs, _sn = _posto_cerchio(_ci, 12, "ore")   # le ore: la prima è l'una
        _pila = _ore_lst[_ci] if _ci < len(_ore_lst) else None
        # pila (lista di carte, se ne vede la cima) o carta sola
        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila
        _nc = data.get("ore_coperte", [])
        _ns = data.get("ore_scoperte_sotto", [])
        if _carta is not None and _ci < len(_nc) and \
                (_ns[_ci] if _ci < len(_ns) else 0) <= len(_pila) - 1 < _nc[_ci]:
            _carta = "##"
        nodi.append({
            "carta":    _carta,
            "x":        int(_cx_ore + _raggio_ore * _cs) - 24,
            "y":        int(_cy_ore + _raggio_ore * _sn) - 32,
            "visibile": True,
            "vuoto":    _carta is None,
            "depth":    len(_pila) if isinstance(_pila, list) else 0,
            "carte":    len(_pila) if isinstance(_pila, list) else 0,
        })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((145 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((154 - BB_Y) * _sy)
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

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina non dice quale carta coperta scambiare con il quarto Re: si prende quella in cima al primo mazzetto, in senso orario da ore 1, che ha ancora carte coperte. La scelta è alla cieca e il gioco è trattato come deterministico (D_).", "Il Re messo al posto della carta scambiata resta coperto. La pagina dice solo di sostituirlo con una carta ancora coperta.", "Lo scambio avviene una sola volta: la partita termina quando quel Re ricompare.", "La pagina non ridefinisce la vittoria per la variante: si applica quella del Clock, cioè tutte le carte scoperte quando la partita termina.", "Se il quarto Re è l'ultima carta coperta, non serve alcuno scambio e la partita è vinta.", "La numerazione delle ore segue la pagina (J = 11, Q = 12, Re al centro). La pagina non cita il 2–10 uno per uno: ognuno va all'ora del suo valore.", "Il risultato conta i mazzetti delle ore con carte mai scoperte o fuori posto."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (ore 1) al Fante (ore 11) e alla Donna (ore 12); i Re stanno al centro.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti da 4 carte, in cerchio come le ore (48 in tutto).\n- Carte coperte: tutte.\n- Tallone: 4 carte coperte, al centro.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la carta scoperta.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta scoperta va sotto il mazzetto del suo valore e si gira la cima di quel mazzetto.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si gira la cima del centro all'inizio e dopo ogni Re.\n- Giri del tallone: non applicabile.\n- Regole particolari: il quarto Re si scambia, una volta sola, con una carta ancora coperta, e si continua con quella.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scoperte e al loro posto.\n- Sconfitta: ricompare il quarto Re e ci sono ancora carte coperte.\n- Risultato: mazzetti delle ore non a posto (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; il quarto Re si scambia con la cima del primo mazzetto, dalle ore 1, che ha ancora carte coperte.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (ore 1) al Fante (ore 11) e alla Donna (ore 12); i Re stanno al centro.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti da 4 carte, in cerchio come le ore (48 in tutto).\n- Carte coperte: tutte.\n- Tallone: 4 carte coperte, al centro.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la carta scoperta.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta scoperta va sotto il mazzetto del suo valore e si gira la cima di quel mazzetto.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si gira la cima del centro all'inizio e dopo ogni Re.\n- Giri del tallone: non applicabile.\n- Regole particolari: il quarto Re si scambia, una volta sola, con una carta ancora coperta, e si continua con quella.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scoperte e al loro posto.\n- Sconfitta: ricompare il quarto Re e ci sono ancora carte coperte.\n- Risultato: mazzetti delle ore non a posto (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; il quarto Re si scambia con la cima del primo mazzetto, dalle ore 1, che ha ancora carte coperte.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Clock_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Watch (variante del Clock)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Il risultato conta i mazzetti delle ore con carte mai scoperte o fuori posto.", "La numerazione delle ore segue la pagina (J = 11, Q = 12, Re al centro). La pagina non cita il 2–10 uno per uno: ognuno va all'ora del suo valore.", "La pagina non ridefinisce la vittoria per la variante: si applica quella del Clock, cioè tutte le carte scoperte quando la partita termina."]}, "builder_originale": null, "designer": [{"h": 356, "label": "Ore", "nome": "ore", "props": {"disposizione": "ore", "n": 12, "tipo_zona": "circolare"}, "tipo": "circolare", "w": 296, "x": 12, "y": 12}, {"h": 71, "label": "Centro", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 145, "y": 154}], "distrib": [{"carte": 4, "coperte": "tutte", "schema": "per_pila", "zona": "ore"}, {"carte": 4, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Mazzetti non risolti", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (ore 1) al Fante (ore 11) e alla Donna (ore 12); i Re stanno al centro.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti da 4 carte, in cerchio come le ore (48 in tutto).\n- Carte coperte: tutte.\n- Tallone: 4 carte coperte, al centro.\n- Altre zone: non applicabile.\n\n3. Mosse ammesse\n- Carte giocabili: la carta scoperta.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta scoperta va sotto il mazzetto del suo valore e si gira la cima di quel mazzetto.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si gira la cima del centro all'inizio e dopo ogni Re.\n- Giri del tallone: non applicabile.\n- Regole particolari: il quarto Re si scambia, una volta sola, con una carta ancora coperta, e si continua con quella.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scoperte e al loro posto.\n- Sconfitta: ricompare il quarto Re e ci sono ancora carte coperte.\n- Risultato: mazzetti delle ore non a posto (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; il quarto Re si scambia con la cima del primo mazzetto, dalle ore 1, che ha ancora carte coperte.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Watch_wiz", "risultato": "coperte_o_fuori_posto(ore)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "ore", "condizione": "valori_elenco", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "scambia_re", "nome": "re", "op": "", "param": "K"}, {"a": "posto_della_carta(zona)", "a_zona": "ore", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "scambia_cima", "nome": "al_posto", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"disposizione": "ore", "etichetta": "Ore", "n": 12, "nome": "ore", "tipo": "circolare"}, {"etichetta": "Centro", "nome": "tallone", "tipo": "pila_coperta"}]}
