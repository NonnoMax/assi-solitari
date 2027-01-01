from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Hit_or_Miss_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (99).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: nessuna carta: si gioca solo con tallone e pozzo.\n"
        "- Carte coperte: tutte.\n"
        "- Tallone: 52 carte coperte.\n"
        "- Altre zone: pozzo e carte eliminate, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta appena girata.\n"
        "- Eliminazioni: la carta girata, se ha il valore detto in quel momento contando Asso, 2, 3 e così via fino al Re, e poi da capo.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata», contando un valore a ogni pescata.\n"
        "- Giri del tallone: finito il tallone si capovolge il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: il conteggio continua da un giro all'altro senza ripartire dall'Asso.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono eliminate.\n"
        "- Sconfitta: due giri di seguito senza eliminare niente, o ribaltamenti finiti.\n"
        "- Risultato: carte non eliminate (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Max ribaltamenti", "tipo": "intero", "min": 0, "max": 99, "default": 99},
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
                "nome": "eliminate",
                "tipo": "scarti",
                "etichetta": "Carte colpite"
            },
            {
                "nome": "conteggio",
                "tipo": "contatore",
                "etichetta": "Detto a voce",
                "conta": "mosse(gira)"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Hit_or_Miss_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class HitOrMissWiz:
    """Logica di una singola partita a D_Hit_or_Miss_wiz."""

    def __init__(self, semi, valori, n_round=99, carte_pescate=1, rimescola=False, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata
        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.eliminate: list = []  # pila singola (carte uscite dal gioco)
        self.conteggio: int = 0  # contatore
        self._giri_gira = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._usi_colpita = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._giro_colpita = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._vuoti_gira = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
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
                    "type": "d_hit_or_miss_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "eliminate": list(getattr(self, "eliminate", [])),
                        "conteggio": getattr(self, "conteggio", 0),
                        "conteggio_detto": ({"1": "Asso"}.get(_v := self.VALORI[(self.conteggio - 1) % len(self.VALORI)], _v) if self.conteggio else ""),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA colpita              cima(zona)(pozzo) -> fuori_gioco(eliminate)  SE sempre  EFF obbligatoria
    # MOSSA gira                 tallone(tallone) -> pozzo(pozzo)  SE sempre  EFF ricicla_illimitato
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

    def _mosse_colpita(self, stato) -> list:
        """Mosse legali: colpita - cima(zona)(pozzo) -> fuori_gioco(eliminate) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.eliminate)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if True:
                    mosse.append(('colpita', _i_da, _k, _i_a))
        return mosse

    def _applica_colpita(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.eliminate.extend(_carte)
        return stato

    def _ammesse_colpita(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._usi_colpita < 1:
            return []
        return [_m for _m in mosse
                if self._rango(self.pozzo[-_m[2]]) == (self.conteggio - 1) % len(self.VALORI) + 1]

    def _mosse_gira(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('gira', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        if self.pozzo and self._giri_gira < self.N_ROUND:
            return [('gira', 'ricicla', 0, None)]
        return []

    def _applica_gira(self, stato, mossa):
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
            self._giri_gira += 1
        return stato

    def _ammesse_gira(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        return [_m for _m in mosse
                if (_m[1] != 'ricicla' or self._giro_colpita or self._vuoti_gira < 1)]

    def _casuale(self, mossa) -> bool:
        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):
        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""
        if not (isinstance(mossa, tuple) and mossa):
            return False
        return (self.RIMESCOLA and mossa[0] in ('gira',) and mossa[1] == 'ricicla')

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._ammesse_colpita(self._mosse_colpita(stato))
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._ammesse_gira(self._mosse_gira(stato))
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'colpita':
            stato = self._applica_colpita(stato, mossa)
            self._usi_colpita += 1
            self._giro_colpita = True
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
            if mossa[1] == 'ricicla':  # conta i giri di seguito senza colpi
                self._vuoti_gira = 0 if self._giro_colpita else self._vuoti_gira + 1
                self._giro_colpita = False
            self._usi_colpita = 0
            if mossa[1] != 'ricicla':  # il riciclo non è una carta girata
                self.conteggio += 1  # contatore mosse(gira)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'eliminate': list(self.eliminate),
            'conteggio': self.conteggio,
            '_giri_gira': self._giri_gira,
            '_usi_colpita': self._usi_colpita,
            '_giro_colpita': self._giro_colpita,
            '_vuoti_gira': self._vuoti_gira,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.eliminate = list(salvato['eliminate'])
        self.conteggio = salvato['conteggio']
        self._giri_gira = salvato['_giri_gira']
        self._usi_colpita = salvato['_usi_colpita']
        self._giro_colpita = salvato['_giro_colpita']
        self._vuoti_gira = salvato['_vuoti_gira']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(self.eliminate), self.conteggio,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.eliminate))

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
    engine = GameEngine(game_class=HitOrMissWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Hit_or_Miss_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 56, 29, 207, 213
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.87), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((56 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((136 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(41 * _sc), int(106 * _sc)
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
    _pozzo_x0 = margin_x + int((139 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((136 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(41 * _sc), int(106 * _sc)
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

    # ── eliminate (scarti) ──
    _eliminate_x0 = margin_x + int((222 - BB_X) * _sx)
    _eliminate_y0 = margin_y + int((136 - BB_Y) * _sy)
    _eliminate_w, _eliminate_h = int(41 * _sc), int(106 * _sc)
    _eliminate_dx, _eliminate_dy = max(_eliminate_w // 5, CARD_W + 4), 0
    _eliminate_nc, _eliminate_dr = 5, 0   # una sola fila
    eliminate_raw = data.get("eliminate", [])
    _eliminate_lst = eliminate_raw if isinstance(eliminate_raw, list) else []
    _eliminate_top = _eliminate_lst[-1] if _eliminate_lst else None
    nodi.append({
        "carta":      _eliminate_top,
        "x":          _eliminate_x0,
        "y":          _eliminate_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _eliminate_top is None,
        "depth":      len(_eliminate_lst),
        "carte":      len(_eliminate_lst),   # numero di carte (opzione del tavolo)
    })

    # ── conteggio (contatore) ──
    _conteggio_x0 = margin_x + int((139 - BB_X) * _sx)
    _conteggio_y0 = margin_y + int((29 - BB_Y) * _sy)
    _conteggio_w, _conteggio_h = int(41 * _sc), int(53 * _sc)
    _conteggio_dx, _conteggio_dy = max(_conteggio_w // 5, CARD_W + 4), 0
    _conteggio_nc, _conteggio_dr = 5, 0   # una sola fila
    conteggio_raw = data.get("conteggio", [])
    _conteggio_v = data.get("conteggio_detto") or (conteggio_raw if isinstance(conteggio_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Detto a voce",
        "valore":     _conteggio_v,
        "x":          _conteggio_x0,
        "y":          _conteggio_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Quando il tallone finisce, il pozzo si capovolge senza mescolare: la pagina dice solo che le carte si raccolgono e si ridistribuiscono. La pagina non pone limiti ai giri: il parametro «Max ribaltamenti» (predefinito 99) serve solo a non girare all'infinito; la partita finisce prima, con due giri di seguito senza colpi (servono al massimo 37 ribaltamenti). Con 3 ribaltamenti non si vince mai.", "Ogni giro comprende tutte le carte non ancora eliminate. La sconfitta arriva dopo due giri consecutivi senza colpi: la pagina dice anche che si continua finché in un giro ci sono carte colpite, ma qui vale la regola più specifica dei due giri.", "Il conteggio non riparte dall'Asso a ogni nuovo giro, come dice la pagina.", "La variante «The Harvest» con 32 carte, che conta dal 7 all'Asso, non è inclusa.", "La pagina dà 1 probabilità su 50 di vincere (Morehead e Mott-Smith, 1949); con queste regole la simulazione dà circa 2 su 1000, confermata da una simulazione indipendente delle sole regole."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (99).\n\n2. Preparazione del tavolo\n- Tavolo: nessuna carta: si gioca solo con tallone e pozzo.\n- Carte coperte: tutte.\n- Tallone: 52 carte coperte.\n- Altre zone: pozzo e carte eliminate, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta appena girata.\n- Eliminazioni: la carta girata, se ha il valore detto in quel momento contando Asso, 2, 3 e così via fino al Re, e poi da capo.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata», contando un valore a ogni pescata.\n- Giri del tallone: finito il tallone si capovolge il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: il conteggio continua da un giro all'altro senza ripartire dall'Asso.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: due giri di seguito senza eliminare niente, o ribaltamenti finiti.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (99).\n\n2. Preparazione del tavolo\n- Tavolo: nessuna carta: si gioca solo con tallone e pozzo.\n- Carte coperte: tutte.\n- Tallone: 52 carte coperte.\n- Altre zone: pozzo e carte eliminate, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta appena girata.\n- Eliminazioni: la carta girata, se ha il valore detto in quel momento contando Asso, 2, 3 e così via fino al Re, e poi da capo.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata», contando un valore a ogni pescata.\n- Giri del tallone: finito il tallone si capovolge il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: il conteggio continua da un giro all'altro senza ripartire dall'Asso.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: due giri di seguito senza eliminare niente, o ribaltamenti finiti.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Hit_or_Miss_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Hit or Miss", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Il conteggio non riparte dall'Asso a ogni nuovo giro, come dice la pagina.", "La pagina dà 1 probabilità su 50 di vincere (Morehead e Mott-Smith, 1949); con queste regole la simulazione dà circa 2 su 1000, confermata da una simulazione indipendente delle sole regole.", "La variante «The Harvest» con 32 carte, che conta dal 7 all'Asso, non è inclusa."]}, "builder_originale": {"codice": "def build_d_hit_or_miss_wiz(zona, width, height):\n    \"\"\"Builder layout per D_Hit_or_Miss_wiz (le zone sono nelle posizioni del Designer tavolo).\"\"\"\n    data = zona.get(\"data\", {})\n    nodi = []\n    CARD_W, CARD_H = 48, 64\n    GAP_X   = 14\n    margin_x = max(int(width * 0.04), 16)\n    margin_y = 30\n    col_w    = CARD_W + GAP_X\n    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo\n    BB_X, BB_Y, BB_W, BB_H = 56, 29, 207, 213\n    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,\n                       (height - 2 * margin_y - 0) / BB_H))\n    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)\n    _sx, _sy = max(_sc, 0.87), max(_sc, 0.0)\n    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate\n\n    # ── tallone (pila_coperta) ──\n    _tallone_x0 = margin_x + int((56 - BB_X) * _sx)\n    _tallone_y0 = margin_y + int((136 - BB_Y) * _sy)\n    _tallone_w, _tallone_h = int(41 * _sc), int(106 * _sc)\n    _tallone_dx, _tallone_dy = max(_tallone_w // 5, CARD_W + 4), 0\n    _tallone_nc, _tallone_dr = 5, 0   # una sola fila\n    tallone_raw = data.get(\"tallone\", [])\n    _tallone_lst = tallone_raw if isinstance(tallone_raw, list) else []\n    _tallone_top = _tallone_lst[-1] if _tallone_lst else None\n    nodi.append({\n        \"carta\":      \"##\" if _tallone_lst else None,\n        \"x\":          _tallone_x0,\n        \"y\":          _tallone_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _tallone_top is None,\n        \"depth\":      len(_tallone_lst),\n        \"carte\":      len(_tallone_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── pozzo (pila) ──\n    _pozzo_x0 = margin_x + int((139 - BB_X) * _sx)\n    _pozzo_y0 = margin_y + int((136 - BB_Y) * _sy)\n    _pozzo_w, _pozzo_h = int(41 * _sc), int(106 * _sc)\n    _pozzo_dx, _pozzo_dy = max(_pozzo_w // 5, CARD_W + 4), 0\n    _pozzo_nc, _pozzo_dr = 5, 0   # una sola fila\n    pozzo_raw = data.get(\"pozzo\", [])\n    _pozzo_lst = pozzo_raw if isinstance(pozzo_raw, list) else []\n    _pozzo_top = _pozzo_lst[-1] if _pozzo_lst else None\n    nodi.append({\n        \"carta\":      _pozzo_top,\n        \"x\":          _pozzo_x0,\n        \"y\":          _pozzo_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _pozzo_top is None,\n        \"depth\":      len(_pozzo_lst),\n        \"carte\":      len(_pozzo_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── eliminate (scarti) ──\n    _eliminate_x0 = margin_x + int((222 - BB_X) * _sx)\n    _eliminate_y0 = margin_y + int((136 - BB_Y) * _sy)\n    _eliminate_w, _eliminate_h = int(41 * _sc), int(106 * _sc)\n    _eliminate_dx, _eliminate_dy = max(_eliminate_w // 5, CARD_W + 4), 0\n    _eliminate_nc, _eliminate_dr = 5, 0   # una sola fila\n    eliminate_raw = data.get(\"eliminate\", [])\n    _eliminate_lst = eliminate_raw if isinstance(eliminate_raw, list) else []\n    _eliminate_top = _eliminate_lst[-1] if _eliminate_lst else None\n    nodi.append({\n        \"carta\":      _eliminate_top,\n        \"x\":          _eliminate_x0,\n        \"y\":          _eliminate_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n        \"vuoto\":      _eliminate_top is None,\n        \"depth\":      len(_eliminate_lst),\n        \"carte\":      len(_eliminate_lst),   # numero di carte (opzione del tavolo)\n    })\n\n    # ── conteggio (contatore) ──\n    _conteggio_x0 = margin_x + int((139 - BB_X) * _sx)\n    _conteggio_y0 = margin_y + int((29 - BB_Y) * _sy)\n    _conteggio_w, _conteggio_h = int(41 * _sc), int(53 * _sc)\n    _conteggio_dx, _conteggio_dy = max(_conteggio_w // 5, CARD_W + 4), 0\n    _conteggio_nc, _conteggio_dr = 5, 0   # una sola fila\n    conteggio_raw = data.get(\"conteggio\", [])\n    _conteggio_v = data.get(\"conteggio_detto\") or (conteggio_raw if isinstance(conteggio_raw, int) else 0)\n    nodi.append({\n        \"tipo\":       \"contatore\",\n        \"label\":      \"Detto a voce\",\n        \"valore\":     _conteggio_v,\n        \"x\":          _conteggio_x0,\n        \"y\":          _conteggio_y0,\n        \"visibile\":   True,\n        \"cliccabile\": False,\n    })\n\n    return nodi", "nome": "build_d_hit_or_miss_wiz"}, "designer": [{"h": 106, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 41, "x": 56, "y": 136}, {"h": 106, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 41, "x": 139, "y": 136}, {"h": 106, "label": "Carte colpite", "nome": "eliminate", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 41, "x": 222, "y": 136}, {"h": 53, "label": "Detto a voce", "nome": "conteggio", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 41, "x": 139, "y": 29}], "distrib": [{"carte": 52, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Con rimescolamento (no); Max ribaltamenti (99).\n\n2. Preparazione del tavolo\n- Tavolo: nessuna carta: si gioca solo con tallone e pozzo.\n- Carte coperte: tutte.\n- Tallone: 52 carte coperte.\n- Altre zone: pozzo e carte eliminate, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta appena girata.\n- Eliminazioni: la carta girata, se ha il valore detto in quel momento contando Asso, 2, 3 e così via fino al Re, e poi da capo.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata», contando un valore a ogni pescata.\n- Giri del tallone: finito il tallone si capovolge il pozzo, fino a «Max ribaltamenti» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: il conteggio continua da un giro all'altro senza ripartire dall'Asso.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono eliminate.\n- Sconfitta: due giri di seguito senza eliminare niente, o ribaltamenti finiti.\n- Risultato: carte non eliminate (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Hit_or_Miss_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "eliminate", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pozzo", "effetto": "obbligatoria", "nome": "colpita", "op": "", "param": "| contato:conteggio, volte:1"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_illimitato", "nome": "gira", "op": "", "param": "| azzera:colpita, a_vuoto:colpita"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 99, "etichetta": "Max ribaltamenti", "max": 99, "min": 0, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Carte colpite", "nome": "eliminate", "tipo": "scarti"}, {"conta": "mosse(gira)", "etichetta": "Detto a voce", "nome": "conteggio", "tipo": "contatore"}]}
