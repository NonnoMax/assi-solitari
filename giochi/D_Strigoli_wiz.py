from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI40, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Strigoli_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso alla Donna, un posto per valore; i Re non hanno un posto.\n"
        "- Opzioni: Tipo mazzo (40 carte).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 righe, una per seme, con un posto per valore: 36 carte con il mazzo da 40, 48 con quello da 52.\n"
        "- Carte coperte: tutte.\n"
        "- Tallone: 4 carte coperte.\n"
        "- Altre zone: posto per la carta in mano e per i Re, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta in mano.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta in mano va scoperta al suo posto e si prende in mano quella che c'era.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si pesca una carta all'inizio e dopo ogni Re.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: un Re in mano si scarta in fondo alla riga del suo seme.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono al loro posto.\n"
        "- Sconfitta: esce il quarto Re, o finisce il tallone, prima che le righe siano a posto.\n"
        "- Risultato: posti con una carta sbagliata (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie; una carta già al suo posto alla distribuzione conta come sistemata.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "mazzo", "etichetta": "Tipo mazzo", "tipo": "scelta", "opzioni": ["40 carte", "52 carte"], "default": "40 carte"},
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
                "nome": "griglia",
                "tipo": "griglia",
                "etichetta": "Righe dei semi",
                "n": 36
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Tallone"
            },
            {
                "nome": "mano",
                "tipo": "pila",
                "etichetta": "In mano"
            },
            {
                "nome": "kappa",
                "tipo": "basi_seme",
                "etichetta": "Re"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Strigoli_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class StrigoliWiz:
    """Logica di una singola partita a D_Strigoli_wiz."""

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
        self.griglia: list = [[] for _ in range(len(self.SEMI) * (len(self.VALORI) - 1))]  # 36 pile con il mazzo predefinito
        self.griglia_coperte: list = [0] * len(self.griglia)  # quante carte coperte in fondo a ogni pila
        self.tallone: list = []  # pila singola
        self.mano: list = []  # pila singola
        self.kappa: dict = {s: [] for s in semi}  # basi per seme
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # griglia: per_pila (1), coperte: tutte
        for _i in range(len(self.griglia)):
            self.griglia[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        self.griglia_coperte = [max(len(_p), 0) for _p in self.griglia]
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
                    "type": "d_strigoli_wiz",
                    "data": {
                        "griglia": [list(c) for c in getattr(self, "griglia", [])],
                        "griglia_coperte": list(self.griglia_coperte),
                        "tallone": list(getattr(self, "tallone", [])),
                        "mano": list(getattr(self, "mano", [])),
                        "kappa": {s: list(v) for s, v in getattr(self, "kappa", {}).items()},
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA re                   cima(zona)(mano) -> base_del_seme(zona)(kappa)  SE valori_elenco  PAR K  EFF automatica
    # MOSSA posto                cima(zona)(mano) -> posto_della_carta(zona)(griglia)  SE sempre  EFF scambia_cima
    # MOSSA pesca                cima(zona)(tallone) -> cima(zona)(mano)  SE zona_vuota  EFF nessuno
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
        """Mosse legali: re - cima(zona)(mano) -> base_del_seme(zona)(kappa) se valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.kappa[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _da_carta[0] in ('K',):
                    mosse.append(('re', _i_da, _k, _i_a))
        return mosse

    def _applica_re(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.kappa[_i_a].extend(_carte)
        return stato

    def _mosse_posto(self, stato) -> list:
        """Mosse legali: posto - cima(zona)(mano) -> posto_della_carta(zona)(griglia) se sempre"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _posto = self._posto_della_carta(_da_carta, len(self.griglia))
            _destinazioni = [(_posto, self.griglia[_posto])] if _posto is not None else []
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('posto', _i_da, _k, _i_a))
        return mosse

    def _applica_posto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        _pila_a = self.griglia[_i_a]
        _pila_a[0:0] = _carte  # sotto la pila
        _pila_da.append(_pila_a.pop())  # la carta che era in cima torna da dove veniva
        if len(_pila_a) == len(_carte): self.griglia_coperte[_i_a] = 0
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Mosse legali: pesca - cima(zona)(tallone) -> cima(zona)(mano) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.mano)]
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
        self.mano.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_re(stato)
        mosse += self._mosse_posto(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 're':
            stato = self._applica_re(stato, mossa)
        elif tipo == 'posto':
            stato = self._applica_posto(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'griglia': [list(_p) for _p in self.griglia],
            'tallone': list(self.tallone),
            'mano': list(self.mano),
            'kappa': {_s: list(_p) for _s, _p in self.kappa.items()},
            'griglia_coperte': list(self.griglia_coperte),
        }

    def _ripristina(self, salvato: dict):
        self.griglia = [list(_p) for _p in salvato['griglia']]
        self.tallone = list(salvato['tallone'])
        self.mano = list(salvato['mano'])
        self.kappa = {_s: list(_p) for _s, _p in salvato['kappa'].items()}
        self.griglia_coperte = list(salvato['griglia_coperte'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.griglia)), tuple(self.tallone), tuple(self.mano), tuple(tuple(_p) for _p in self.kappa.values()), tuple(self.griglia_coperte),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.kappa.values()))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: fuori_posto(griglia)."""
        return sum(1 for _i, _p in enumerate(self.griglia) if any(self._posto_della_carta(_c, len(self.griglia)) != _i for _c in _p))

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
    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI))
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=StrigoliWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Strigoli_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 306, 348
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    _y_auto = margin_y + int(BB_H * _sc) + 24   # zone non disegnate

    # ── griglia (griglia) ──
    _griglia_x0 = margin_x + int((12 - BB_X) * _sc)
    _griglia_y0 = margin_y + int((12 - BB_Y) * _sc)
    _griglia_w, _griglia_h = int(266 * _sc), int(249 * _sc)
    _griglia_nc = max(1, len(data.get("griglia", [])) // 4)   # pile per riga
    _griglia_dx, _griglia_dy = max(_griglia_w // _griglia_nc, CARD_W + 4), 0
    _griglia_dr = max(_griglia_h // 4, CARD_H + 4)   # passo tra le righe
    griglia_raw = data.get("griglia", [])
    _griglia_lst = griglia_raw if isinstance(griglia_raw, list) else []
    for _ci in range(36):
        _col = _griglia_lst[_ci] if _ci < len(_griglia_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _griglia_x0 + (_ci % _griglia_nc) * _griglia_dx,
            "y":          _griglia_y0 + (_ci // _griglia_nc) * _griglia_dr + _ci * _griglia_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sc)
    _tallone_y0 = margin_y + int((289 - BB_Y) * _sc)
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
    _mano_x0 = margin_x + int((56 - BB_X) * _sc)
    _mano_y0 = margin_y + int((289 - BB_Y) * _sc)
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

    # ── kappa (basi_seme) ──
    _kappa_x0 = margin_x + int((278 - BB_X) * _sc)
    _kappa_y0 = margin_y + int((12 - BB_Y) * _sc)
    _kappa_w, _kappa_h = int(40 * _sc), int(249 * _sc)
    _kappa_dx, _kappa_dy = max(_kappa_w // 4, CARD_W + 4), 0
    _kappa_nc, _kappa_dr = 4, 0   # una sola fila
    kappa_raw = data.get("kappa", {})
    _semi_ord_kappa = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_kappa):
        _p = kappa_raw.get(_s, []) if isinstance(kappa_raw, dict) \
            else (kappa_raw[_i] if _i < len(kappa_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _kappa_x0 + (_i % _kappa_nc) * _kappa_dx,
            "y":          _kappa_y0 + (_i // _kappa_nc) * _kappa_dr + _i * _kappa_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Mazzo a scelta come nell'originale (predefinito 40 carte): la griglia ha una pila per posto, 4 righe da 9 con 40 carte e da 12 con 52.", "Le carte già al loro posto alla distribuzione contano come scoperte, come nell'originale: il risultato conta i posti con una carta fuori posto.", "I Re scartati si posano in fondo alla riga del loro seme (zona «kappa» di tipo basi_seme, una per seme): non cambia il risultato, serve solo a vederli sul tavolo.", "Mossa obbligata: un Re pescato va da solo al suo posto in fondo alla riga (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: dall'Asso alla Donna, un posto per valore; i Re non hanno un posto.\n- Opzioni: Tipo mazzo (40 carte).\n\n2. Preparazione del tavolo\n- Tavolo: 4 righe, una per seme, con un posto per valore: 36 carte con il mazzo da 40, 48 con quello da 52.\n- Carte coperte: tutte.\n- Tallone: 4 carte coperte.\n- Altre zone: posto per la carta in mano e per i Re, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta in mano.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta in mano va scoperta al suo posto e si prende in mano quella che c'era.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si pesca una carta all'inizio e dopo ogni Re.\n- Giri del tallone: non applicabile.\n- Regole particolari: un Re in mano si scarta in fondo alla riga del suo seme.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono al loro posto.\n- Sconfitta: esce il quarto Re, o finisce il tallone, prima che le righe siano a posto.\n- Risultato: posti con una carta sbagliata (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; una carta già al suo posto alla distribuzione conta come sistemata.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: dall'Asso alla Donna, un posto per valore; i Re non hanno un posto.\n- Opzioni: Tipo mazzo (40 carte).\n\n2. Preparazione del tavolo\n- Tavolo: 4 righe, una per seme, con un posto per valore: 36 carte con il mazzo da 40, 48 con quello da 52.\n- Carte coperte: tutte.\n- Tallone: 4 carte coperte.\n- Altre zone: posto per la carta in mano e per i Re, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta in mano.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta in mano va scoperta al suo posto e si prende in mano quella che c'era.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si pesca una carta all'inizio e dopo ogni Re.\n- Giri del tallone: non applicabile.\n- Regole particolari: un Re in mano si scarta in fondo alla riga del suo seme.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono al loro posto.\n- Sconfitta: esce il quarto Re, o finisce il tallone, prima che le righe siano a posto.\n- Risultato: posti con una carta sbagliata (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; una carta già al suo posto alla distribuzione conta come sistemata.\n- Regole non applicate: non applicabile.", "fonte": "giochi/D_Strigoli.py", "regole_non_esprimibili": [], "titolo": "Strigoli (versione wizard)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Mossa obbligata: un Re pescato va da solo al suo posto in fondo alla riga (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico.", "modifiche": [["m", "re", {"effetto": "nessuno"}]], "frasi": [["Mossa obbligata: un Re pescato va da solo al suo posto in fondo alla riga (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico.", "Risposta «No»: scartare il Re pescato è una mossa libera."]]}], "note": ["I Re scartati si posano in fondo alla riga del loro seme (zona «kappa» di tipo basi_seme, una per seme): non cambia il risultato, serve solo a vederli sul tavolo.", "Le carte già al loro posto alla distribuzione contano come scoperte, come nell'originale: il risultato conta i posti con una carta fuori posto.", "Mazzo a scelta come nell'originale (predefinito 40 carte): la griglia ha una pila per posto, 4 righe da 9 con 40 carte e da 12 con 52."]}, "builder_originale": null, "designer": [{"h": 249, "label": "Righe dei semi", "nome": "griglia", "props": {"n": 36, "n_cols": 9, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 266, "x": 12, "y": 12}, {"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 289}, {"h": 71, "label": "In mano", "nome": "mano", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 56, "y": 289}, {"h": 249, "label": "Re", "nome": "kappa", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 278, "y": 12}], "distrib": [{"carte": 1, "coperte": "tutte", "schema": "per_pila", "zona": "griglia"}, {"carte": 4, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte coperte", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 40 o 52, un mazzo.\n- Ordine dei valori: dall'Asso alla Donna, un posto per valore; i Re non hanno un posto.\n- Opzioni: Tipo mazzo (40 carte).\n\n2. Preparazione del tavolo\n- Tavolo: 4 righe, una per seme, con un posto per valore: 36 carte con il mazzo da 40, 48 con quello da 52.\n- Carte coperte: tutte.\n- Tallone: 4 carte coperte.\n- Altre zone: posto per la carta in mano e per i Re, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta in mano.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta in mano va scoperta al suo posto e si prende in mano quella che c'era.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si pesca una carta all'inizio e dopo ogni Re.\n- Giri del tallone: non applicabile.\n- Regole particolari: un Re in mano si scarta in fondo alla riga del suo seme.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono al loro posto.\n- Sconfitta: esce il quarto Re, o finisce il tallone, prima che le righe siano a posto.\n- Risultato: posti con una carta sbagliata (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; una carta già al suo posto alla distribuzione conta come sistemata.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": true, "m52": true, "mazzo_def": "40 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "n_mazzi": 1, "nome": "D_Strigoli_wiz", "risultato": "fuori_posto(griglia)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "kappa", "condizione": "valori_elenco", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "automatica", "nome": "re", "op": "", "param": "K"}, {"a": "posto_della_carta(zona)", "a_zona": "griglia", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "scambia_cima", "nome": "posto", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "mano", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Righe dei semi", "n": 36, "nome": "griglia", "tipo": "griglia"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "In mano", "nome": "mano", "tipo": "pila"}, {"etichetta": "Re", "nome": "kappa", "tipo": "basi_seme"}]}
