from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SENZA = ('2', '3', '4', '5', '6')  # valori tolti dal mazzo

GIOCO_INFO = {
    "nome": "D_Danaidi_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n"
        "- Ordine dei valori: conta solo che i valori siano uguali.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 pile da una carta (4 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 28 carte coperte.\n"
        "- Altre zone: scarti, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila.\n"
        "- Eliminazioni: le 4 carte in cima alle pile, se hanno tutte lo stesso valore.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: una carta in cima va su quella dello stesso valore più a sinistra.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: ricevono una carta alla distribuzione successiva.\n"
        "- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni pila, anche a quelle vuote.\n"
        "- Giri del tallone: senza limite: finito il tallone si raccolgono le pile dalla quarta alla prima, si capovolge il mazzetto e si riparte senza mescolare.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono scartate.\n"
        "- Sconfitta: la partita torna a una situazione già vista.\n"
        "- Risultato: carte non scartate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie; si sposta solo la carta in cima, non tutta la pila.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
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
                "nome": "scarti",
                "tipo": "scarti",
                "etichetta": "Scarti"
            },
            {
                "nome": "pile",
                "tipo": "colonne",
                "etichetta": "Pile",
                "n": 4
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Danaidi_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class DanaidiWiz:
    """Logica di una singola partita a D_Danaidi_wiz."""

    def __init__(self, semi, valori, mazzo_fisso=None):
        valori = [v for v in valori if v not in SENZA]  # mazzo ridotto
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
        self.scarti: list = []  # pila singola (carte uscite dal gioco)
        self.pile: list = [[] for _ in range(4)]  # 4 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # pile: per_pila (1)
        for _i in range(len(self.pile)):
            self.pile[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "d_danaidi_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "scarti": list(getattr(self, "scarti", [])),
                        "pile": [list(c) for c in getattr(self, "pile", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA scarta_quattro       gruppo(zona)(pile) -> fuori_gioco(scarti)  SE stesso_valore  PAR carte:4  EFF nessuno
    # MOSSA sposta_su_uguale     ogni_pila(zona)(pile) -> ogni_pila(zona)(pile)  SE stesso_valore  PAR a_sinistra  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(pile)  SE nessuna_altra_mossa  EFF nessuno
    # MOSSA ribalta              tutta(zona)(pile) -> cima(zona)(tallone)  SE tallone_vuoto e nessuna_altra_mossa  PAR inverso  EFF capovolgi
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

    def _mosse_scarta_quattro(self, stato) -> list:
        """Mosse legali: scarta_quattro - gruppo(pile) fuori dal gioco se stesso_valore"""
        _libere = []  # (posto, carta) delle carte libere
        for _i, _p in enumerate(self.pile):
            if _p:
                _libere.append((('pile', _i, -1), _p[-1]))
        _parti = {}
        for _x in _libere:
            _parti.setdefault(_x[1][0], []).append(_x)
        mosse = []
        # Con sole condizioni di valore o seme il gruppo è formato da tutte
        # le carte libere uguali.
        for _parte in _parti.values():
            for _n in (len(_parte),) if len(_parte) >= 2 else ():
                for _gr in itertools.combinations(_parte, _n):
                    _g = [_c for _, _c in _gr]
                    if len({_c[0] for _c in _g}) == 1:
                        mosse.append(('scarta_quattro', tuple(_p for _p, _ in _gr), _n, None))
        return mosse

    def _applica_scarta_quattro(self, stato, mossa):
        # Le carte del gruppo escono dal gioco.
        for _z, _i, _pos in mossa[1]:
            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]
            self.scarti.append(_pila.pop(_pos))
        return stato

    def _mosse_sposta_su_uguale(self, stato) -> list:
        """Mosse legali: sposta_su_uguale - ogni_pila(zona)(pile) -> ogni_pila(zona)(pile) se stesso_valore"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pile) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pile))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[0] == _a_carta[0]:
                    mosse.append(('sposta_su_uguale', _i_da, _k, _i_a))
        return mosse

    def _applica_sposta_su_uguale(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pile[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pile[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di pile."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.pile)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.pile[_i].append(self.tallone.pop())
        return stato

    def _mosse_ribalta(self, stato) -> list:
        """Mosse legali: ribalta - tutte le carte di pile -> cima(zona)(tallone)"""
        _carte = [_c for _p in reversed(self.pile) for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if (not self.tallone) and (True):
                mosse.append(('ribalta', None, len(_carte), _i_a))
        return mosse

    def _applica_ribalta(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in reversed(self.pile):
            _carte += _p
            _p.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_scarta_quattro(stato)
        mosse += self._mosse_sposta_su_uguale(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_distribuisci(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_ribalta(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'scarta_quattro':
            stato = self._applica_scarta_quattro(stato, mossa)
        elif tipo == 'sposta_su_uguale':
            stato = self._applica_sposta_su_uguale(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        elif tipo == 'ribalta':
            stato = self._applica_ribalta(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'scarti': list(self.scarti),
            'pile': [list(_p) for _p in self.pile],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.scarti = list(salvato['scarti'])
        self.pile = [list(_p) for _p in salvato['pile']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.scarti), tuple(map(tuple, self.pile)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.scarti))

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
    valori = VALORI52
    valori = [v for v in valori if v not in SENZA]
    engine = GameEngine(game_class=DanaidiWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Danaidi_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.28), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(89 * _sc)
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

    # ── scarti (scarti) ──
    _scarti_x0 = margin_x + int((272 - BB_X) * _sx)
    _scarti_y0 = margin_y + int((12 - BB_Y) * _sy)
    _scarti_w, _scarti_h = int(40 * _sc), int(89 * _sc)
    _scarti_dx, _scarti_dy = max(_scarti_w // 5, CARD_W + 4), 0
    _scarti_nc, _scarti_dr = 5, 0   # una sola fila
    scarti_raw = data.get("scarti", [])
    _scarti_lst = scarti_raw if isinstance(scarti_raw, list) else []
    _scarti_top = _scarti_lst[-1] if _scarti_lst else None
    nodi.append({
        "carta":      _scarti_top,
        "x":          _scarti_x0,
        "y":          _scarti_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _scarti_top is None,
        "depth":      len(_scarti_lst),
        "carte":      len(_scarti_lst),   # numero di carte (opzione del tavolo)
    })

    # ── pile (colonne) ──
    _pile_x0 = margin_x + int((71 - BB_X) * _sx)
    _pile_y0 = margin_y + int((136 - BB_Y) * _sy)
    _pile_w, _pile_h = int(177 * _sc), int(231 * _sc)
    _pile_dx, _pile_dy = max(_pile_w // 4, CARD_W + 4), 0
    _pile_nc, _pile_dr = 4, 0   # una sola fila
    pile_raw = data.get("pile", [])
    _pile_lst = pile_raw if isinstance(pile_raw, list) else []
    _pile_cop = data.get("pile_coperte", [0] * len(_pile_lst))
    _pile_sot = data.get("pile_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(4):
        _col = _pile_lst[_ci] if _ci < len(_pile_lst) else []
        _nc  = _pile_cop[_ci] if _ci < len(_pile_cop) else 0
        _ns  = _pile_sot[_ci] if _ci < len(_pile_sot) else 0
        _x   = _pile_x0 + (_ci % _pile_nc) * _pile_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _pile_y0 + (_ci // _pile_nc) * _pile_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _pile_y0 + (_ci // _pile_nc) * _pile_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Lo spostamento sposta solo la carta in cima alla pila di destra, non l'intero pacchetto: la pagina dice solo che, delle due, la carta di sinistra riceve quella di destra. È la stessa scelta del gioco Perpetual Motion.", "Con più pile di uguale valore, la carta più a destra va sulla pila più a sinistra che mostra quel valore: la pagina non lo precisa.", "Il mazzo da 32 carte è il mazzo da 52 senza i valori 2-6 (`mazzo.senza`).", "Lo scarto vale solo per quattro carte uguali in cima alle quattro pile dopo una distribuzione: la pagina le vuole arrivate con la stessa ricarica.", "La distribuzione dal tallone avviene solo quando non ci sono altri spostamenti, perché la pagina fa distribuire dopo aver esaurito gli spostamenti.", "Il ricaricamento posa una carta su ogni pila, anche vuota, in ordine da sinistra a destra.", "Il ribaltamento: i pacchetti si raccolgono dalla quarta pila alla prima e il mazzetto si capovolge senza mescolare. Se il «quarto sul terzo» va letto in altro modo, la cima del nuovo tallone cambia.", "Le smazzate sono illimitate; la partita finisce con una sconfitta se si ripete una posizione già vista, perché la pagina non dice quando si perde.", "Gioco D_: nessuna scelta per il giocatore, strategia `nessuno`."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 28 carte coperte.\n- Altre zone: scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: le 4 carte in cima alle pile, se hanno tutte lo stesso valore.\n- Basi: non applicabile.\n- Spostamenti: una carta in cima va su quella dello stesso valore più a sinistra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono una carta alla distribuzione successiva.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni pila, anche a quelle vuote.\n- Giri del tallone: senza limite: finito il tallone si raccolgono le pile dalla quarta alla prima, si capovolge il mazzetto e si riparte senza mescolare.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scartate.\n- Sconfitta: la partita torna a una situazione già vista.\n- Risultato: carte non scartate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; si sposta solo la carta in cima, non tutta la pila.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 28 carte coperte.\n- Altre zone: scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: le 4 carte in cima alle pile, se hanno tutte lo stesso valore.\n- Basi: non applicabile.\n- Spostamenti: una carta in cima va su quella dello stesso valore più a sinistra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono una carta alla distribuzione successiva.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni pila, anche a quelle vuote.\n- Giri del tallone: senza limite: finito il tallone si raccolgono le pile dalla quarta alla prima, si capovolge il mazzetto e si riparte senza mescolare.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scartate.\n- Sconfitta: la partita torna a una situazione già vista.\n- Risultato: carte non scartate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; si sposta solo la carta in cima, non tutta la pila.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Danaidi", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La distribuzione dal tallone avviene solo quando non ci sono altri spostamenti, perché la pagina fa distribuire dopo aver esaurito gli spostamenti.", "modifiche": [["m", "distribuisci", {"condizione": "sempre"}]], "frasi": [["La distribuzione dal tallone avviene solo quando non ci sono altri spostamenti, perché la pagina fa distribuire dopo aver esaurito gli spostamenti.", "Risposta «No»: si può distribuire in qualsiasi momento."]]}], "note": ["Gioco D_: nessuna scelta per il giocatore, strategia `nessuno`.", "Il mazzo da 32 carte è il mazzo da 52 senza i valori 2-6 (`mazzo.senza`)."]}, "builder_originale": null, "designer": [{"h": 89, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 89, "label": "Scarti", "nome": "scarti", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 272, "y": 12}, {"h": 231, "label": "Pile", "nome": "pile", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 177, "x": 71, "y": 136}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "pile"}, {"carte": 28, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 32, un mazzo da 52 senza le carte dal 2 al 6.\n- Ordine dei valori: conta solo che i valori siano uguali.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 28 carte coperte.\n- Altre zone: scarti, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: le 4 carte in cima alle pile, se hanno tutte lo stesso valore.\n- Basi: non applicabile.\n- Spostamenti: una carta in cima va su quella dello stesso valore più a sinistra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: ricevono una carta alla distribuzione successiva.\n- Uso del tallone: quando non ci sono altre mosse si dà una carta a ogni pila, anche a quelle vuote.\n- Giri del tallone: senza limite: finito il tallone si raccolgono le pile dalla quarta alla prima, si capovolge il mazzetto e si riparte senza mescolare.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono scartate.\n- Sconfitta: la partita torna a una situazione già vista.\n- Risultato: carte non scartate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; si sposta solo la carta in cima, non tutta la pila.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Danaidi_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "senza": "2,3,4,5,6", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "scarti", "condizione": "stesso_valore", "condizione2": "sempre", "da": "gruppo(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "scarta_quattro", "op": "", "param": "carte:4"}, {"a": "ogni_pila(zona)", "a_zona": "pile", "condizione": "stesso_valore", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pile", "effetto": "nessuno", "nome": "sposta_su_uguale", "op": "", "param": "a_sinistra"}, {"a": "ogni_pila(zona)", "a_zona": "pile", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "tallone_vuoto", "condizione2": "nessuna_altra_mossa", "da": "tutta(zona)", "da_zona": "pile", "effetto": "capovolgi", "nome": "ribalta", "op": "e", "param": "inverso"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Scarti", "nome": "scarti", "tipo": "scarti"}, {"etichetta": "Pile", "n": 4, "nome": "pile", "tipo": "colonne"}]}
