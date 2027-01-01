from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Edvige_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso alla Donna, un mazzetto per valore; i Re non hanno un mazzetto.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 12 mazzetti da 4 carte (48 in tutto), uno per valore dall'Asso alla Donna.\n"
        "- Carte coperte: tutte.\n"
        "- Tallone: 4 carte coperte.\n"
        "- Altre zone: posto per la carta in mano e per i Re scartati, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta in mano.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: la carta in mano va scoperta sotto il mazzetto del suo valore e si prende in mano la cima di quel mazzetto.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si pesca una carta all'inizio e dopo ogni Re.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: un Re in mano si scarta.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: ogni mazzetto ha le quattro carte del suo valore.\n"
        "- Sconfitta: esce il quarto Re, o finisce il tallone, prima che i mazzetti siano a posto.\n"
        "- Risultato: mazzetti non a posto (0 = vittoria).\n"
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
        .istogramma("Mazzetti non risolti", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("Rendering grafico - vedi tableau_spec")
        .build()
    ),
    "tableau_spec":     {
        "layout": "colonne",
        "zone": [
            {
                "nome": "tableau",
                "tipo": "colonne",
                "etichetta": "Mazzetti",
                "n": 12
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
                "tipo": "scarti",
                "etichetta": "Re scartati"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Edvige_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class EdvigeWiz:
    """Logica di una singola partita a D_Edvige_wiz."""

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
        self.tableau: list = [[] for _ in range(12)]  # 12 pile
        self.tableau_coperte: list = [0] * len(self.tableau)  # quante carte coperte in fondo a ogni pila
        self.tableau_scoperte_sotto: list = [0] * len(self.tableau)  # delle prime _coperte, quante sono scoperte (posate sotto)
        self.tallone: list = []  # pila singola
        self.mano: list = []  # pila singola
        self.kappa: list = []  # pila singola (carte uscite dal gioco)
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # tableau: per_pila (4), coperte: tutte
        for _i in range(len(self.tableau)):
            self.tableau[_i].extend(_carte[_pos:_pos + 4])
            _pos += 4
        self.tableau_coperte = [max(len(_p), 0) for _p in self.tableau]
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
                    "type": "d_edvige_wiz",
                    "data": {
                        "tableau": [list(c) for c in getattr(self, "tableau", [])],
                        "tableau_coperte": list(self.tableau_coperte),
                        "tableau_scoperte_sotto": list(self.tableau_scoperte_sotto),
                        "tallone": list(getattr(self, "tallone", [])),
                        "mano": list(getattr(self, "mano", [])),
                        "kappa": list(getattr(self, "kappa", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA re                   cima(zona)(mano) -> cima(zona)(kappa)  SE valori_elenco  PAR K  EFF automatica
    # MOSSA posto                cima(zona)(mano) -> posto_della_carta(zona)(tableau)  SE sempre  EFF scambia_cima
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
        """Mosse legali: re - cima(zona)(mano) -> cima(zona)(kappa) se valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.kappa)]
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
        self.kappa.extend(_carte)
        return stato

    def _mosse_posto(self, stato) -> list:
        """Mosse legali: posto - cima(zona)(mano) -> posto_della_carta(zona)(tableau) se sempre"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _posto = self._posto_della_carta(_da_carta, len(self.tableau))
            _destinazioni = [(_posto, self.tableau[_posto])] if _posto is not None else []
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
        _pila_a = self.tableau[_i_a]
        _pila_a[0:0] = _carte  # sotto la pila
        _pila_da.append(_pila_a.pop())  # la carta che era in cima torna da dove veniva
        if len(_pila_a) == len(_carte): self.tableau_coperte[_i_a] = 0
        self.tableau_scoperte_sotto[_i_a] = min(self.tableau_scoperte_sotto[_i_a] + len(_carte), self.tableau_coperte[_i_a])  # scoperte, sotto le coperte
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
            'tableau': [list(_p) for _p in self.tableau],
            'tallone': list(self.tallone),
            'mano': list(self.mano),
            'kappa': list(self.kappa),
            'tableau_coperte': list(self.tableau_coperte),
            'tableau_scoperte_sotto': list(self.tableau_scoperte_sotto),
        }

    def _ripristina(self, salvato: dict):
        self.tableau = [list(_p) for _p in salvato['tableau']]
        self.tallone = list(salvato['tallone'])
        self.mano = list(salvato['mano'])
        self.kappa = list(salvato['kappa'])
        self.tableau_coperte = list(salvato['tableau_coperte'])
        self.tableau_scoperte_sotto = list(salvato['tableau_scoperte_sotto'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.tableau)), tuple(self.tallone), tuple(self.mano), tuple(self.kappa), tuple(self.tableau_coperte), tuple(self.tableau_scoperte_sotto),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.kappa))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: fuori_posto(tableau)."""
        return sum(1 for _i, _p in enumerate(self.tableau) if any(self._posto_della_carta(_c, len(self.tableau)) != _i for _c in _p))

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
    engine = GameEngine(game_class=EdvigeWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Edvige_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 248
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.22), max(_sc, 0.58)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tableau (colonne) ──
    _tableau_x0 = margin_x + int((12 - BB_X) * _sx)
    _tableau_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tableau_w, _tableau_h = int(296 * _sc), int(117 * _sc)
    _tableau_dx, _tableau_dy = max(_tableau_w // 12, CARD_W + 4), 0
    _tableau_nc, _tableau_dr = 12, 0   # una sola fila
    tableau_raw = data.get("tableau", [])
    _tableau_lst = tableau_raw if isinstance(tableau_raw, list) else []
    _tableau_cop = data.get("tableau_coperte", [0] * len(_tableau_lst))
    _tableau_sot = data.get("tableau_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(12):
        _col = _tableau_lst[_ci] if _ci < len(_tableau_lst) else []
        _nc  = _tableau_cop[_ci] if _ci < len(_tableau_cop) else 0
        _ns  = _tableau_sot[_ci] if _ci < len(_tableau_sot) else 0
        _x   = _tableau_x0 + (_ci % _tableau_nc) * _tableau_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _tableau_y0 + (_ci // _tableau_nc) * _tableau_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _tableau_y0 + (_ci // _tableau_nc) * _tableau_dr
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

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((136 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(124 * _sc)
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
    _mano_x0 = margin_x + int((71 - BB_X) * _sx)
    _mano_y0 = margin_y + int((136 - BB_Y) * _sy)
    _mano_w, _mano_h = int(40 * _sc), int(124 * _sc)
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

    # ── kappa (scarti) ──
    _kappa_x0 = margin_x + int((130 - BB_X) * _sx)
    _kappa_y0 = margin_y + int((136 - BB_Y) * _sy)
    _kappa_w, _kappa_h = int(40 * _sc), int(124 * _sc)
    _kappa_dx, _kappa_dy = max(_kappa_w // 5, CARD_W + 4), 0
    _kappa_nc, _kappa_dr = 5, 0   # una sola fila
    kappa_raw = data.get("kappa", [])
    _kappa_lst = kappa_raw if isinstance(kappa_raw, list) else []
    _kappa_top = _kappa_lst[-1] if _kappa_lst else None
    nodi.append({
        "carta":      _kappa_top,
        "x":          _kappa_x0,
        "y":          _kappa_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _kappa_top is None,
        "depth":      len(_kappa_lst),
        "carte":      len(_kappa_lst),   # numero di carte (opzione del tavolo)
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Il mazzetto i è quello del valore i+1 (Asso = primo mazzetto): posto_della_carta con 12 pile.", "I mazzetti partono coperti (l'originale li disegna tutti scoperti); la carta messa sotto un mazzetto è scoperta (tableau_scoperte_sotto), quelle sopra restano coperte finché non si prendono. Il segno delle carte non cambia il risultato, che conta i mazzetti con almeno una carta fuori posto.", "Mossa obbligata: un Re pescato va da solo tra gli scarti (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso alla Donna, un mazzetto per valore; i Re non hanno un mazzetto.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti da 4 carte (48 in tutto), uno per valore dall'Asso alla Donna.\n- Carte coperte: tutte.\n- Tallone: 4 carte coperte.\n- Altre zone: posto per la carta in mano e per i Re scartati, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta in mano.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta in mano va scoperta sotto il mazzetto del suo valore e si prende in mano la cima di quel mazzetto.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si pesca una carta all'inizio e dopo ogni Re.\n- Giri del tallone: non applicabile.\n- Regole particolari: un Re in mano si scarta.\n\n4. Condizione di vittoria\n- Vittoria: ogni mazzetto ha le quattro carte del suo valore.\n- Sconfitta: esce il quarto Re, o finisce il tallone, prima che i mazzetti siano a posto.\n- Risultato: mazzetti non a posto (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso alla Donna, un mazzetto per valore; i Re non hanno un mazzetto.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti da 4 carte (48 in tutto), uno per valore dall'Asso alla Donna.\n- Carte coperte: tutte.\n- Tallone: 4 carte coperte.\n- Altre zone: posto per la carta in mano e per i Re scartati, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta in mano.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta in mano va scoperta sotto il mazzetto del suo valore e si prende in mano la cima di quel mazzetto.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si pesca una carta all'inizio e dopo ogni Re.\n- Giri del tallone: non applicabile.\n- Regole particolari: un Re in mano si scarta.\n\n4. Condizione di vittoria\n- Vittoria: ogni mazzetto ha le quattro carte del suo valore.\n- Sconfitta: esce il quarto Re, o finisce il tallone, prima che i mazzetti siano a posto.\n- Risultato: mazzetti non a posto (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto.\n- Regole non applicate: non applicabile.", "fonte": "giochi/D_Edvige.py", "regole_non_esprimibili": [], "titolo": "Edvige (versione wizard)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Mossa obbligata: un Re pescato va da solo tra gli scarti (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico.", "modifiche": [["m", "re", {"effetto": "nessuno"}]], "frasi": [["Mossa obbligata: un Re pescato va da solo tra gli scarti (effetto «automatica»). Nella partita a mano le altre mosse si possono fare in qualsiasi ordine purché non cambino l'esito del gioco deterministico.", "Risposta «No»: scartare il Re pescato è una mossa libera."]]}], "note": ["I mazzetti partono coperti (l'originale li disegna tutti scoperti); la carta messa sotto un mazzetto è scoperta (tableau_scoperte_sotto), quelle sopra restano coperte finché non si prendono. Il segno delle carte non cambia il risultato, che conta i mazzetti con almeno una carta fuori posto.", "Il mazzetto i è quello del valore i+1 (Asso = primo mazzetto): posto_della_carta con 12 pile."]}, "builder_originale": null, "designer": [{"h": 117, "label": "Mazzetti", "nome": "tableau", "props": {"n": 12, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 12}, {"h": 124, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 136}, {"h": 124, "label": "In mano", "nome": "mano", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 71, "y": 136}, {"h": 124, "label": "Re scartati", "nome": "kappa", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 130, "y": 136}], "distrib": [{"carte": 4, "coperte": "tutte", "schema": "per_pila", "zona": "tableau"}, {"carte": 4, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Mazzetti non risolti", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso alla Donna, un mazzetto per valore; i Re non hanno un mazzetto.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 12 mazzetti da 4 carte (48 in tutto), uno per valore dall'Asso alla Donna.\n- Carte coperte: tutte.\n- Tallone: 4 carte coperte.\n- Altre zone: posto per la carta in mano e per i Re scartati, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta in mano.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: la carta in mano va scoperta sotto il mazzetto del suo valore e si prende in mano la cima di quel mazzetto.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si pesca una carta all'inizio e dopo ogni Re.\n- Giri del tallone: non applicabile.\n- Regole particolari: un Re in mano si scarta.\n\n4. Condizione di vittoria\n- Vittoria: ogni mazzetto ha le quattro carte del suo valore.\n- Sconfitta: esce il quarto Re, o finisce il tallone, prima che i mazzetti siano a posto.\n- Risultato: mazzetti non a posto (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie: ogni carta ha un solo posto.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Edvige_wiz", "risultato": "fuori_posto(tableau)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "kappa", "condizione": "valori_elenco", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "automatica", "nome": "re", "op": "", "param": "K"}, {"a": "posto_della_carta(zona)", "a_zona": "tableau", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "scambia_cima", "nome": "posto", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "mano", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "pesca", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Mazzetti", "n": 12, "nome": "tableau", "tipo": "colonne"}, {"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "In mano", "nome": "mano", "tipo": "pila"}, {"etichetta": "Re scartati", "nome": "kappa", "tipo": "scarti"}]}
