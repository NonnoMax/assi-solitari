from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Quadrille_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re; sulle basi in discesa, dopo l'Asso viene il Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1); Ridistribuzioni (3); Con rimescolamento (no).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: nessuna carta: solo le basi, disposte attorno al posto delle Donne.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 52 carte coperte.\n"
        "- Altre zone: pozzo, donne prigioniere e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima del pozzo.\n"
        "- Eliminazioni: le Donne, che dal pozzo vanno al centro e restano fuori dal gioco.\n"
        "- Basi: una per seme dal 6 in salita fino al Fante; una per seme dal 5 in discesa, 4, 3, 2, Asso, Re; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ridistribuzioni» volte; con «Con rimescolamento» prima si mescola.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi e le Donne al centro.\n"
        "- Sconfitta: nessuna mossa possibile.\n"
        "- Risultato: carte rimaste nel tallone e nel pozzo (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: i 5 e i 6 non sono preparati prima: aprono le basi quando escono; il giocatore non sceglie, perché ogni carta ha un solo posto.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
        {"chiave": "n_round", "etichetta": "Ridistribuzioni", "tipo": "intero", "min": 1, "max": 999999, "default": 3},
        {"chiave": "rimescola", "etichetta": "Con rimescolamento", "tipo": "booleano", "default": False},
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
                "nome": "basi_cinque",
                "tipo": "basi_seme",
                "etichetta": "Basi dei Cinque (scendono fino al Re)"
            },
            {
                "nome": "regine",
                "tipo": "scarti",
                "etichetta": "Donne prigioniere"
            },
            {
                "nome": "basi_sei",
                "tipo": "basi_seme",
                "etichetta": "Basi dei Sei (salgono fino al Fante)"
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
    "id": "analizzatore/D_Quadrille_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class QuadrilleWiz:
    """Logica di una singola partita a D_Quadrille_wiz."""

    def __init__(self, semi, valori, n_round=3, carte_pescate=1, rimescola=False, mazzo_fisso=None):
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
        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)
        self._rng = random.Random(repr(self._mazzo_orig))

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.basi_cinque: dict = {s: [] for s in semi}  # basi per seme
        self.regine: list = []  # pila singola (carte uscite dal gioco)
        self.basi_sei: dict = {s: [] for s in semi}  # basi per seme
        self.rimaste: int = 0  # contatore
        self._giri_pesca = 0  # ribaltamenti del pozzo o ridistribuzioni
        # Solo la carta appena girata si può posare: una carta già scartata nel pozzo
        # resta ferma fino al giro successivo (con la cascata il gioco si vincerebbe
        # quasi sempre, mentre le fonti danno 2 su 5 / 1 su 2).
        self._appena_girata = False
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
                    "type": "d_quadrille_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "basi_cinque": {s: list(v) for s, v in getattr(self, "basi_cinque", {}).items()},
                        "regine": list(getattr(self, "regine", [])),
                        "basi_sei": {s: list(v) for s, v in getattr(self, "basi_sei", {}).items()},
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA regina_al_centro     pozzo(pozzo) -> fuori_gioco(regine)  SE valori_elenco  PAR Q  EFF nessuno
    # MOSSA apri_sei             pozzo(pozzo) -> base_del_seme(zona)(basi_sei)  SE zona_vuota e valori_elenco  PAR 6  EFF nessuno
    # MOSSA apri_cinque          pozzo(pozzo) -> base_del_seme(zona)(basi_cinque)  SE zona_vuota e valori_elenco  PAR 5  EFF nessuno
    # MOSSA sali_sei             pozzo(pozzo) -> base_del_seme(zona)(basi_sei)  SE stesso_seme_sale e valori_elenco  PAR 7,8,9,10,J  EFF nessuno
    # MOSSA scendi_cinque        pozzo(pozzo) -> base_del_seme(zona)(basi_cinque)  SE stesso_seme_adiacente_circolare e valori_elenco  PAR 4,3,2,1,K  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre  PAR 1  EFF ricicla_tallone_n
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

    def _mosse_regina_al_centro(self, stato) -> list:
        """Mosse legali: regina_al_centro - pozzo(pozzo) -> fuori_gioco(regine) se valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if (self.pozzo and self._appena_girata) else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.regine)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra
                if _da_carta[0] in ('Q',):
                    mosse.append(('regina_al_centro', _i_da, _k, _i_a))
        return mosse

    def _applica_regina_al_centro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        self._appena_girata = False
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.regine.extend(_carte)
        return stato

    def _mosse_apri_sei(self, stato) -> list:
        """Mosse legali: apri_sei - pozzo(pozzo) -> base_del_seme(zona)(basi_sei) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if (self.pozzo and self._appena_girata) else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_sei[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('6',)):
                    mosse.append(('apri_sei', _i_da, _k, _i_a))
        return mosse

    def _applica_apri_sei(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        self._appena_girata = False
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sei[_i_a].extend(_carte)
        return stato

    def _mosse_apri_cinque(self, stato) -> list:
        """Mosse legali: apri_cinque - pozzo(pozzo) -> base_del_seme(zona)(basi_cinque) se zona_vuota e valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if (self.pozzo and self._appena_girata) else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_cinque[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is None) and (_da_carta[0] in ('5',)):
                    mosse.append(('apri_cinque', _i_da, _k, _i_a))
        return mosse

    def _applica_apri_cinque(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        self._appena_girata = False
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_cinque[_i_a].extend(_carte)
        return stato

    def _mosse_sali_sei(self, stato) -> list:
        """Mosse legali: sali_sei - pozzo(pozzo) -> base_del_seme(zona)(basi_sei) se stesso_seme_sale e valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if (self.pozzo and self._appena_girata) else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_sei[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) and (_da_carta[0] in ('7', '8', '9', '10', 'J')):
                    mosse.append(('sali_sei', _i_da, _k, _i_a))
        return mosse

    def _applica_sali_sei(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        self._appena_girata = False
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_sei[_i_a].extend(_carte)
        return stato

    def _mosse_scendi_cinque(self, stato) -> list:
        """Mosse legali: scendi_cinque - pozzo(pozzo) -> base_del_seme(zona)(basi_cinque) se stesso_seme_adiacente_circolare e valori_elenco"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if (self.pozzo and self._appena_girata) else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_cinque[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) in (1, len(self.VALORI) - 1)) and (_da_carta[0] in ('4', '3', '2', '1', 'K')):
                    mosse.append(('scendi_cinque', _i_da, _k, _i_a))
        return mosse

    def _applica_scendi_cinque(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        self._appena_girata = False
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_cinque[_i_a].extend(_carte)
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
            self._appena_girata = True
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pozzo[::-1]
            self.pozzo.clear()
            if self.RIMESCOLA:  # «Con rimescolamento»
                self._rng.shuffle(self.tallone)  # il nuovo tallone si rimescola
            self._appena_girata = False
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
        mosse += self._mosse_regina_al_centro(stato)
        mosse += self._mosse_apri_sei(stato)
        mosse += self._mosse_apri_cinque(stato)
        mosse += self._mosse_sali_sei(stato)
        mosse += self._mosse_scendi_cinque(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'regina_al_centro':
            stato = self._applica_regina_al_centro(stato, mossa)
        elif tipo == 'apri_sei':
            stato = self._applica_apri_sei(stato, mossa)
        elif tipo == 'apri_cinque':
            stato = self._applica_apri_cinque(stato, mossa)
        elif tipo == 'sali_sei':
            stato = self._applica_sali_sei(stato, mossa)
        elif tipo == 'scendi_cinque':
            stato = self._applica_scendi_cinque(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'basi_cinque': {_s: list(_p) for _s, _p in self.basi_cinque.items()},
            'regine': list(self.regine),
            'basi_sei': {_s: list(_p) for _s, _p in self.basi_sei.items()},
            'rimaste': self.rimaste,
            '_giri_pesca': self._giri_pesca,
            '_appena_girata': self._appena_girata,
            '_rng': self._rng.getstate(),
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.basi_cinque = {_s: list(_p) for _s, _p in salvato['basi_cinque'].items()}
        self.regine = list(salvato['regine'])
        self.basi_sei = {_s: list(_p) for _s, _p in salvato['basi_sei'].items()}
        self.rimaste = salvato['rimaste']
        self._giri_pesca = salvato['_giri_pesca']
        self._appena_girata = salvato['_appena_girata']
        self._rng.setstate(salvato['_rng'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(tuple(_p) for _p in self.basi_cinque.values()), tuple(self.regine), tuple(tuple(_p) for _p in self.basi_sei.values()), self.rimaste, self._appena_girata,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_cinque.values()) + sum(len(p) for p in self.basi_sei.values()) + len(self.regine))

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
    engine = GameEngine(game_class=QuadrilleWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Quadrille_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 19, 265, 334
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.63)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((136 - BB_Y) * _sy)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((53 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((136 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(89 * _sc)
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

    # ── basi_cinque (basi_seme) ──
    _basi_cinque_x0 = margin_x + int((115 - BB_X) * _sx)
    _basi_cinque_y0 = margin_y + int((19 - BB_Y) * _sy)
    _basi_cinque_w, _basi_cinque_h = int(162 * _sc), int(99 * _sc)
    _basi_cinque_dx, _basi_cinque_dy = max(_basi_cinque_w // 4, CARD_W + 4), 0
    _basi_cinque_nc, _basi_cinque_dr = 4, 0   # una sola fila
    basi_cinque_raw = data.get("basi_cinque", {})
    _semi_ord_basi_cinque = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_cinque):
        _p = basi_cinque_raw.get(_s, []) if isinstance(basi_cinque_raw, dict) \
            else (basi_cinque_raw[_i] if _i < len(basi_cinque_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_cinque_x0 + (_i % _basi_cinque_nc) * _basi_cinque_dx,
            "y":          _basi_cinque_y0 + (_i // _basi_cinque_nc) * _basi_cinque_dr + _i * _basi_cinque_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── regine (scarti) ──
    _regine_x0 = margin_x + int((177 - BB_X) * _sx)
    _regine_y0 = margin_y + int((140 - BB_Y) * _sy)
    _regine_w, _regine_h = int(40 * _sc), int(89 * _sc)
    _regine_dx, _regine_dy = max(_regine_w // 5, CARD_W + 4), 0
    _regine_nc, _regine_dr = 5, 0   # una sola fila
    regine_raw = data.get("regine", [])
    _regine_lst = regine_raw if isinstance(regine_raw, list) else []
    _regine_top = _regine_lst[-1] if _regine_lst else None
    nodi.append({
        "carta":      _regine_top,
        "x":          _regine_x0,
        "y":          _regine_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _regine_top is None,
        "depth":      len(_regine_lst),
        "carte":      len(_regine_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi_sei (basi_seme) ──
    _basi_sei_x0 = margin_x + int((115 - BB_X) * _sx)
    _basi_sei_y0 = margin_y + int((254 - BB_Y) * _sy)
    _basi_sei_w, _basi_sei_h = int(162 * _sc), int(99 * _sc)
    _basi_sei_dx, _basi_sei_dy = max(_basi_sei_w // 4, CARD_W + 4), 0
    _basi_sei_nc, _basi_sei_dr = 4, 0   # una sola fila
    basi_sei_raw = data.get("basi_sei", {})
    _semi_ord_basi_sei = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_sei):
        _p = basi_sei_raw.get(_s, []) if isinstance(basi_sei_raw, dict) \
            else (basi_sei_raw[_i] if _i < len(basi_sei_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_sei_x0 + (_i % _basi_sei_nc) * _basi_sei_dx,
            "y":          _basi_sei_y0 + (_i // _basi_sei_nc) * _basi_sei_dr + _i * _basi_sei_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((12 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((19 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = rimaste_raw if isinstance(rimaste_raw, int) else 0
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina chiama «Quadrille» due giochi diversi. È analizzato Captive Queens (Hoffmann, Parlett). Royal Quadrille (la Française) ha basi che salgono di due in due (A, 3, 5… e 2, 4, 6…), che il formato non sa dire.", "Delle due preparazioni indicate dalla pagina si usa la seconda: Cinque e Sei sono mescolati nel mazzo e aprono le basi quando compaiono. La prima (Cinque e Sei già disposti a raggiera) migliora le probabilità di vittoria.", "Le Donne, che la pagina toglie dal mazzo o mescola con le altre carte a seconda della preparazione, restano nel tallone e vanno al centro appena pescate. Non cambia le mosse possibili.", "«Three re-deals» è inteso come 3 ribaltamenti del pozzo, quindi 4 passaggi in tutto, senza rimescolare.", "Si gira una carta alla volta (la pagina non dice quante).", "Le carte sulle basi non si spostano più (la pagina non prevede di riprenderle).", "Gioco deterministico: ogni carta ha una sola destinazione e va posata appena possibile.", "Sconfitta: tallone finito, ribaltamenti esauriti e carta in cima al pozzo non giocabile (la pagina non la definisce)."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; sulle basi in discesa, dopo l'Asso viene il Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Ridistribuzioni (3); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: nessuna carta: solo le basi, disposte attorno al posto delle Donne.\n- Carte coperte: nessuna.\n- Tallone: 52 carte coperte.\n- Altre zone: pozzo, donne prigioniere e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo.\n- Eliminazioni: le Donne, che dal pozzo vanno al centro e restano fuori dal gioco.\n- Basi: una per seme dal 6 in salita fino al Fante; una per seme dal 5 in discesa, 4, 3, 2, Asso, Re; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ridistribuzioni» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi e le Donne al centro.\n- Sconfitta: nessuna mossa possibile.\n- Risultato: carte rimaste nel tallone e nel pozzo (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i 5 e i 6 non sono preparati prima: aprono le basi quando escono; il giocatore non sceglie, perché ogni carta ha un solo posto.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; sulle basi in discesa, dopo l'Asso viene il Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Ridistribuzioni (3); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: nessuna carta: solo le basi, disposte attorno al posto delle Donne.\n- Carte coperte: nessuna.\n- Tallone: 52 carte coperte.\n- Altre zone: pozzo, donne prigioniere e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo.\n- Eliminazioni: le Donne, che dal pozzo vanno al centro e restano fuori dal gioco.\n- Basi: una per seme dal 6 in salita fino al Fante; una per seme dal 5 in discesa, 4, 3, 2, Asso, Re; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ridistribuzioni» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi e le Donne al centro.\n- Sconfitta: nessuna mossa possibile.\n- Risultato: carte rimaste nel tallone e nel pozzo (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i 5 e i 6 non sono preparati prima: aprono le basi quando escono; il giocatore non sceglie, perché ogni carta ha un solo posto.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Quadrille_%28patience%29", "regole_non_esprimibili": [], "titolo": "Quadrille (Captive Queens)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "«Three re-deals» è inteso come 3 ribaltamenti del pozzo, quindi 4 passaggi in tutto, senza rimescolare.", "modifiche": [["p", "n_round", {"default": 2}]], "frasi": [["«Three re-deals» è inteso come 3 ribaltamenti del pozzo, quindi 4 passaggi in tutto, senza rimescolare.", "Risposta «No»: i ribaltamenti del pozzo sono due."]]}, {"assunzione": "Le carte sulle basi non si spostano più (la pagina non prevede di riprenderle).", "modifiche": [["cp", "regina_al_centro", "regina_al_centro_riporta_basi_cinque", {"da": "base_del_seme(zona)", "da_zona": "basi_cinque", "effetto": "nessuno", "param": ""}], ["cp", "regina_al_centro", "regina_al_centro_riporta_basi_sei", {"da": "base_del_seme(zona)", "da_zona": "basi_sei", "effetto": "nessuno", "param": ""}]], "frasi": [["Le carte sulle basi non si spostano più (la pagina non prevede di riprenderle).", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}], "note": ["Gioco deterministico: ogni carta ha una sola destinazione e va posata appena possibile.", "La pagina chiama «Quadrille» due giochi diversi. È analizzato Captive Queens (Hoffmann, Parlett). Royal Quadrille (la Française) ha basi che salgono di due in due (A, 3, 5… e 2, 4, 6…), che il formato non sa dire.", "Le Donne, che la pagina toglie dal mazzo o mescola con le altre carte a seconda della preparazione, restano nel tallone e vanno al centro appena pescate. Non cambia le mosse possibili.", "Sconfitta: tallone finito, ribaltamenti esauriti e carta in cima al pozzo non giocabile (la pagina non la definisce).", "Si gira una carta alla volta (la pagina non dice quante)."]}, "builder_originale": null, "designer": [{"h": 89, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 136}, {"h": 89, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 53, "y": 136}, {"h": 99, "label": "Basi dei Cinque (scendono fino al Re)", "nome": "basi_cinque", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 162, "x": 115, "y": 19}, {"h": 89, "label": "Donne prigioniere", "nome": "regine", "props": {"tipo_zona": "scarti"}, "tipo": "pozzo", "w": 40, "x": 177, "y": 140}, {"h": 99, "label": "Basi dei Sei (salgono fino al Fante)", "nome": "basi_sei", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 162, "x": 115, "y": 254}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 12, "y": 19}], "distrib": [{"carte": 52, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; sulle basi in discesa, dopo l'Asso viene il Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1); Ridistribuzioni (3); Con rimescolamento (no).\n\n2. Preparazione del tavolo\n- Tavolo: nessuna carta: solo le basi, disposte attorno al posto delle Donne.\n- Carte coperte: nessuna.\n- Tallone: 52 carte coperte.\n- Altre zone: pozzo, donne prigioniere e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima del pozzo.\n- Eliminazioni: le Donne, che dal pozzo vanno al centro e restano fuori dal gioco.\n- Basi: una per seme dal 6 in salita fino al Fante; una per seme dal 5 in discesa, 4, 3, 2, Asso, Re; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: finito il tallone si riusa il pozzo, fino a «Ridistribuzioni» volte; con «Con rimescolamento» prima si mescola.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi e le Donne al centro.\n- Sconfitta: nessuna mossa possibile.\n- Risultato: carte rimaste nel tallone e nel pozzo (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i 5 e i 6 non sono preparati prima: aprono le basi quando escono; il giocatore non sceglie, perché ogni carta ha un solo posto.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Quadrille_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "fuori_gioco", "a_zona": "regine", "condizione": "valori_elenco", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "regina_al_centro", "op": "", "param": "Q"}, {"a": "base_del_seme(zona)", "a_zona": "basi_sei", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "apri_sei", "op": "e", "param": "6"}, {"a": "base_del_seme(zona)", "a_zona": "basi_cinque", "condizione": "zona_vuota", "condizione2": "valori_elenco", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "apri_cinque", "op": "e", "param": "5"}, {"a": "base_del_seme(zona)", "a_zona": "basi_sei", "condizione": "stesso_seme_sale", "condizione2": "valori_elenco", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "sali_sei", "op": "e", "param": "7,8,9,10,J"}, {"a": "base_del_seme(zona)", "a_zona": "basi_cinque", "condizione": "stesso_seme_adiacente_circolare", "condizione2": "valori_elenco", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "scendi_cinque", "op": "e", "param": "4,3,2,1,K"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "ricicla_tallone_n", "nome": "pesca", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "n_round", "default": 3, "etichetta": "Ridistribuzioni", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Basi dei Cinque (scendono fino al Re)", "nome": "basi_cinque", "tipo": "basi_seme"}, {"etichetta": "Donne prigioniere", "nome": "regine", "tipo": "scarti"}, {"etichetta": "Basi dei Sei (salgono fino al Fante)", "nome": "basi_sei", "tipo": "basi_seme"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
