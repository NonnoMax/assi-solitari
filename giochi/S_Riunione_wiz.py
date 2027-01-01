from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Riunione_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 pile in quadrato, una carta ciascuna.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 47 carte coperte.\n"
        "- Altre zone: una base al centro, con una carta; pozzo, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una sola, di qualsiasi seme, in salita, con l'Asso dopo il Re, per quattro giri; le carte non tornano indietro.\n"
        "- Spostamenti: sulle pile in discesa, di qualsiasi seme, con il Re sull'Asso.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una pila vuota va qualsiasi carta, solo dal pozzo.\n"
        "- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulla base.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulla base (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si muove una carta alla volta.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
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
                "nome": "pozzo",
                "tipo": "pila",
                "etichetta": "Pozzo"
            },
            {
                "nome": "centro",
                "tipo": "pila",
                "etichetta": "Base centrale",
                "sistemate": True
            },
            {
                "nome": "quadrato",
                "tipo": "griglia",
                "etichetta": "Quadrato",
                "n": 4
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
    "id": "analizzatore/S_Riunione_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class RiunioneWiz:
    """Logica di una singola partita a S_Riunione_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.LOOKAHEAD = max(1, int(lookahead))
        self.STALLO = 300  # mosse senza migliorare il punteggio prima di arrendersi
        self.PESCA_DOPO = 3  # mosse senza migliorare prima di preferire il tallone
        self.GIRO_A_VUOTO = 30  # mosse senza record: si pesca anche se una mossa migliora la posizione
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.pozzo: list = []  # pila singola
        self.centro: list = []  # pila singola
        self.quadrato: list = [[] for _ in range(4)]  # 4 pile
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # quadrato: per_pila (1)
        for _i in range(len(self.quadrato)):
            self.quadrato[_i].extend(_carte[_pos:_pos + 1])
            _pos += 1
        # centro: n_carte (1)
        self.centro.extend(_carte[_pos:_pos + 1])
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
                    "type": "s_riunione_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pozzo": list(getattr(self, "pozzo", [])),
                        "centro": list(getattr(self, "centro", [])),
                        "quadrato": [list(c) for c in getattr(self, "quadrato", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA quadrato_centro      ogni_pila(zona)(quadrato) -> cima(zona)(centro)  SE costruzione e sempre  PAR sale,giro  EFF nessuno
    # MOSSA pozzo_centro         pozzo(pozzo) -> cima(zona)(centro)  SE costruzione e sempre  PAR sale,giro  EFF nessuno
    # MOSSA quadrato_quadrato    ogni_pila(zona)(quadrato) -> ogni_pila(zona)(quadrato)  SE costruzione e sempre  PAR scende,giro  EFF nessuno
    # MOSSA pozzo_quadrato       pozzo(pozzo) -> ogni_pila(zona)(quadrato)  SE costruzione o zona_vuota  PAR scende,giro  EFF nessuno
    # MOSSA pesca                tallone(tallone) -> pozzo(pozzo)  SE sempre e sempre  PAR 1  EFF scarta_in_pozzo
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

    def _mosse_quadrato_centro(self, stato) -> list:
        """Mosse legali: quadrato_centro - ogni_pila(zona)(quadrato) -> cima(zona)(centro) se costruzione e sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.quadrato) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.centro)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1) and (True):
                    mosse.append(('quadrato_centro', _i_da, _k, _i_a))
        return mosse

    def _applica_quadrato_centro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.quadrato[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.centro.extend(_carte)
        return stato

    def _mosse_pozzo_centro(self, stato) -> list:
        """Mosse legali: pozzo_centro - pozzo(pozzo) -> cima(zona)(centro) se costruzione e sempre"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.centro)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (self._rango(_da_carta) - self._rango(_a_carta)) % len(self.VALORI) == 1) and (True):
                    mosse.append(('pozzo_centro', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_centro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.centro.extend(_carte)
        return stato

    def _mosse_quadrato_quadrato(self, stato) -> list:
        """Mosse legali: quadrato_quadrato - ogni_pila(zona)(quadrato) -> ogni_pila(zona)(quadrato) se costruzione e sempre"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.quadrato) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.quadrato))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1) and (True):
                    mosse.append(('quadrato_quadrato', _i_da, _k, _i_a))
        return mosse

    def _applica_quadrato_quadrato(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.quadrato[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.quadrato[_i_a].extend(_carte)
        return stato

    def _mosse_pozzo_quadrato(self, stato) -> list:
        """Mosse legali: pozzo_quadrato - pozzo(pozzo) -> ogni_pila(zona)(quadrato) se costruzione o zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.pozzo, 1)] if self.pozzo else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.quadrato))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and (self._rango(_a_carta) - self._rango(_da_carta)) % len(self.VALORI) == 1) or (_a_carta is None):
                    mosse.append(('pozzo_quadrato', _i_da, _k, _i_a))
        return mosse

    def _applica_pozzo_quadrato(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzo
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.quadrato[_i_a].extend(_carte)
        return stato

    def _mosse_pesca(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a pozzo; ribalta pozzo quando tallone è vuoto."""
        if self.tallone:
            return [('pesca', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_pesca(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.pozzo.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.pozzo[::-1]
            self.pozzo.clear()
            self._giri_pesca += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_quadrato_centro(stato)
        mosse += self._mosse_pozzo_centro(stato)
        mosse += self._mosse_quadrato_quadrato(stato)
        mosse += self._mosse_pozzo_quadrato(stato)
        mosse += self._mosse_pesca(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'quadrato_centro':
            stato = self._applica_quadrato_centro(stato, mossa)
        elif tipo == 'pozzo_centro':
            stato = self._applica_pozzo_centro(stato, mossa)
        elif tipo == 'quadrato_quadrato':
            stato = self._applica_quadrato_quadrato(stato, mossa)
        elif tipo == 'pozzo_quadrato':
            stato = self._applica_pozzo_quadrato(stato, mossa)
        elif tipo == 'pesca':
            stato = self._applica_pesca(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pozzo': list(self.pozzo),
            'centro': list(self.centro),
            'quadrato': [list(_p) for _p in self.quadrato],
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pozzo = list(salvato['pozzo'])
        self.centro = list(salvato['centro'])
        self.quadrato = [list(_p) for _p in salvato['quadrato']]
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pozzo), tuple(self.centro), tuple(map(tuple, self.quadrato)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (len(self.centro))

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

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() + 2 * self._ordine()

    def _ordine(self) -> int:
        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""
        n = 0
        for p, c in ((p, 0) for p in self.quadrato):
            for i in range(1, len(p)):
                _sotto, _su = p[i - 1], p[i]
                if _sotto is not None and (self._rango(_sotto) - self._rango(_su)) % len(self.VALORI) == 1:
                    n += 1
        return n

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return len(self.tallone)

    def _valuta(self, profondita: int, viste: set, memo: dict) -> int:
        """Miglior punteggio raggiungibile da qui in al più `profondita` mosse."""
        chiave = (self._chiave_posizione(), profondita)
        if chiave in memo:
            return memo[chiave]
        migliore = self._punteggio()
        if profondita > 0 and self._risultato() > 0:
            salvato = self._salva()
            for mossa in self._mosse_da_stato(None):
                self._applica_mossa(None, mossa)
                k = self._chiave_posizione()
                if k not in viste:
                    viste.add(k)
                    migliore = max(migliore, self._valuta(profondita - 1, viste, memo))
                    viste.discard(k)
                self._ripristina(salvato)
        memo[chiave] = migliore
        return migliore

    def _piu_vicina(self, mosse: list, valore: int, viste: set, memo: dict):
        """Tra mosse che valgono `valore`, quella che lo raggiunge in meno mosse
        (a parità la prima). Senza, un miglioramento che resta a portata qualunque
        cosa si faccia viene rimandato per sempre: vince sempre la prima mossa."""
        salvato = self._salva()
        scelta, distanza = mosse[0], None
        for mossa in mosse:
            self._applica_mossa(None, mossa)
            chiave = self._chiave_posizione()
            viste.add(chiave)
            d = next((d for d in range(self.LOOKAHEAD)
                      if self._valuta(d, viste, memo) >= valore), self.LOOKAHEAD)
            viste.discard(chiave)
            self._ripristina(salvato)
            if distanza is None or d < distanza:
                scelta, distanza = mossa, d
        return scelta

    def gioca(self, stop_check=None, callback_snapshot=None):
        """Esegue una partita ed emette uno snapshot per ogni mossa."""
        def emit(label=''):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        stato = None  # i metodi generati dal DSL lavorano direttamente su self.*
        emit('Inizio')
        viste = {self._chiave_posizione()}
        interrotta = False  # fermata con STOP
        memo = {}  # valutazioni del look-ahead, valide per tutta la partita
        record, stallo = self._punteggio(), 0  # miglior punteggio e mosse senza migliorarlo

        for _ in range(10_000):  # limite di sicurezza
            if stop_check and stop_check():
                interrotta = True
                break

            mosse_totali = self._mosse_da_stato(stato)
            if self._carte_rimaste() <= 0:  # vittoria
                break
            if not mosse_totali:  # sconfitta
                break

            # Scelta con look-ahead: per ogni mossa che porta a una posizione
            # mai vista, il miglior punteggio raggiungibile in LOOKAHEAD mosse.
            # A parità vince la prima nell'ordine delle regole. Se nessuna
            # mossa porta a una posizione nuova la partita è bloccata.
            # Da PESCA_DOPO mosse senza un nuovo record: se una mossa supera il
            # record ci si va per la strada più corta; se si è fermi si pesca dal
            # tallone (se si può) invece di spostare carte a vuoto.
            # Dopo STALLO mosse senza record la partita è bloccata.
            scelta, valore, pesca = None, None, None
            pari = []  # le mosse che valgono quanto la migliore
            attuale, tallone = self._punteggio(), self._carte_tallone()
            salvato = self._salva()
            for mossa in mosse_totali:
                stato = self._applica_mossa(stato, mossa)
                chiave = self._chiave_posizione()
                if chiave not in viste:
                    if pesca is None and self._carte_tallone() != tallone:
                        pesca = mossa
                    viste.add(chiave)
                    v = self._valuta(self.LOOKAHEAD - 1, viste, memo)
                    viste.discard(chiave)
                    if valore is None or v > valore:
                        scelta, valore, pari = mossa, v, []
                    if v == valore:
                        pari.append(mossa)
                self._ripristina(salvato)
            if scelta is None:
                break  # nessuna mossa utile: partita bloccata
            # fermo: nessuna mossa migliora la posizione o, dopo GIRO_A_VUOTO mosse,
            # nessuna supera il record (si gira tra posizioni che non portano avanti)
            fermo = stallo >= self.PESCA_DOPO and (valore <= attuale or
                                                   (stallo >= self.GIRO_A_VUOTO and valore <= record))
            if stallo >= self.PESCA_DOPO and valore > record and len(pari) > 1:
                scelta = self._piu_vicina(pari, valore, viste, memo)
            if fermo and pesca is not None:
                scelta = pesca
            stato = self._applica_mossa(stato, scelta)
            viste.add(self._chiave_posizione())
            if self._punteggio() > record:
                record, stallo = self._punteggio(), 0
            else:
                stallo += 1
                if stallo >= self.STALLO:
                    break  # si gira a vuoto: partita bloccata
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
    engine = GameEngine(game_class=RiunioneWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Riunione_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 300, 948
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.33), max(_sc, 0.0)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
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

    # ── pozzo (pila) ──
    _pozzo_x0 = margin_x + int((47 - BB_X) * _sx)
    _pozzo_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pozzo_w, _pozzo_h = int(40 * _sc), int(71 * _sc)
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

    # ── centro (pila) ──
    _centro_x0 = margin_x + int((152 - BB_X) * _sx)
    _centro_y0 = margin_y + int((368 - BB_Y) * _sy)
    _centro_w, _centro_h = int(40 * _sc), int(89 * _sc)
    _centro_dx, _centro_dy = max(_centro_w // 5, CARD_W + 4), 0
    _centro_nc, _centro_dr = 5, 0   # una sola fila
    centro_raw = data.get("centro", [])
    _centro_lst = centro_raw if isinstance(centro_raw, list) else []
    _centro_top = _centro_lst[-1] if _centro_lst else None
    nodi.append({
        "carta":      _centro_top,
        "x":          _centro_x0,
        "y":          _centro_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _centro_top is None,
        "depth":      len(_centro_lst),
        "carte":      len(_centro_lst),   # numero di carte (opzione del tavolo)
    })

    # ── quadrato (griglia) ──
    _quadrato_x0 = margin_x + int((96 - BB_X) * _sx)
    _quadrato_y0 = margin_y + int((104 - BB_Y) * _sy)
    _quadrato_w, _quadrato_h = int(216 * _sc), int(856 * _sc)
    _quadrato_nc = 2   # pile per riga
    _quadrato_dx, _quadrato_dy = max(_quadrato_w // _quadrato_nc, CARD_W + 4), 0
    _quadrato_dr = max(_quadrato_h // 2, CARD_H + 4)   # passo tra le righe
    quadrato_raw = data.get("quadrato", [])
    _quadrato_lst = quadrato_raw if isinstance(quadrato_raw, list) else []
    for _ci in range(4):
        _col = _quadrato_lst[_ci] if _ci < len(_quadrato_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _quadrato_x0 + (_ci % _quadrato_nc) * _quadrato_dx,
            "y":          _quadrato_y0 + (_ci // _quadrato_nc) * _quadrato_dr + _ci * _quadrato_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((263 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((12 - BB_Y) * _sy)
    _rimaste_w, _rimaste_h = int(40 * _sc), int(42 * _sc)
    _rimaste_dx, _rimaste_dy = max(_rimaste_w // 5, CARD_W + 4), 0
    _rimaste_nc, _rimaste_dr = 5, 0   # una sola fila
    rimaste_raw = data.get("rimaste", [])
    _rimaste_v = data.get("rimaste_detto") or (rimaste_raw if isinstance(rimaste_raw, int) else 0)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina non dice quale carta va al centro rispetto al quadrato: si distribuiscono prima le 4 carte del quadrato e poi quella centrale.", "Le quattro salite consecutive chieste dalla pagina sono intese come una sola pila centrale che sale per 4 giri da 13 carte, con il giro dopo il Re: si vince con tutte le 52 carte sul centro.", "Sulle pile del quadrato si sposta una carta alla volta (la cima); la pagina non parla di spostare sequenze intere.", "Un posto vuoto del quadrato si riempie solo dal pozzo o dal tallone, non con carte di un'altra pila del quadrato (la pagina parla solo di riempirlo con la carta pescata).", "La pagina non dice se il pozzo si ribalta a tallone finito: si assume un solo passaggio del tallone.", "Il pozzo è considerato giocabile dalla sua cima (la pagina prevede l'uso di entrambi, tallone e pozzo).", "La sconfitta non è definita dalla pagina: si perde quando non ci sono più mosse.", "Posizione di tallone, pozzo e quadrato sul tavolo scelte a piacere (la figura non è leggibile)."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile in quadrato, una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 47 carte coperte.\n- Altre zone: una base al centro, con una carta; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una sola, di qualsiasi seme, in salita, con l'Asso dopo il Re, per quattro giri; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa, di qualsiasi seme, con il Re sull'Asso.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, solo dal pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulla base.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulla base (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile in quadrato, una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 47 carte coperte.\n- Altre zone: una base al centro, con una carta; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una sola, di qualsiasi seme, in salita, con l'Asso dopo il Re, per quattro giri; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa, di qualsiasi seme, con il Re sull'Asso.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, solo dal pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulla base.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulla base (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Riunione", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Sulle pile del quadrato si sposta una carta alla volta (la cima); la pagina non parla di spostare sequenze intere.", "modifiche": [["m", "quadrato_quadrato", {"da": "sequenza(zona)"}]], "frasi": [["Sulle pile del quadrato si sposta una carta alla volta (la cima); la pagina non parla di spostare sequenze intere.", "Risposta «No»: si spostano anche intere sequenze ordinate."]]}, {"assunzione": "Un posto vuoto del quadrato si riempie solo dal pozzo o dal tallone, non con carte di un'altra pila del quadrato (la pagina parla solo di riempirlo con la carta pescata).", "modifiche": [["cp", "quadrato_quadrato", "quadrato_quadrato_vuoto", {"condizione": "zona_vuota", "param": ""}]], "frasi": [["Un posto vuoto del quadrato si riempie solo dal pozzo o dal tallone, non con carte di un'altra pila del quadrato (la pagina parla solo di riempirlo con la carta pescata).", "Risposta «No»: un posto vuoto del quadrato accetta anche carte di altre pile."]]}, {"assunzione": "La pagina non dice se il pozzo si ribalta a tallone finito: si assume un solo passaggio del tallone.", "modifiche": [["m", "pesca", {"effetto": "ricicla_tallone"}]], "frasi": [["La pagina non dice se il pozzo si ribalta a tallone finito: si assume un solo passaggio del tallone.", "Risposta «No»: il pozzo si ribalta una volta."]]}], "note": ["Il pozzo è considerato giocabile dalla sua cima (la pagina prevede l'uso di entrambi, tallone e pozzo).", "La sconfitta non è definita dalla pagina: si perde quando non ci sono più mosse.", "Posizione di tallone, pozzo e quadrato sul tavolo scelte a piacere (la figura non è leggibile)."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Pozzo", "nome": "pozzo", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 89, "label": "Base centrale", "nome": "centro", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 152, "y": 368}, {"h": 856, "label": "Quadrato", "nome": "quadrato", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 216, "x": 96, "y": 104}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"conta": "carte_rimaste", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 263, "y": 12}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "quadrato"}, {"carte": 1, "coperte": "nessuna", "schema": "n_carte", "zona": "centro"}, {"carte": 47, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso al Re; dopo il Re si riparte dall'Asso.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile in quadrato, una carta ciascuna.\n- Carte coperte: nessuna.\n- Tallone: 47 carte coperte.\n- Altre zone: una base al centro, con una carta; pozzo, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila e la cima del pozzo.\n- Eliminazioni: non applicabile.\n- Basi: una sola, di qualsiasi seme, in salita, con l'Asso dopo il Re, per quattro giri; le carte non tornano indietro.\n- Spostamenti: sulle pile in discesa, di qualsiasi seme, con il Re sull'Asso.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila vuota va qualsiasi carta, solo dal pozzo.\n- Uso del tallone: si girano sul pozzo tante carte quante ne indica «Carte per pescata»; si gioca solo la cima.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulla base.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulla base (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si muove una carta alla volta.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Riunione_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "cima(zona)", "a_zona": "centro", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "quadrato", "effetto": "nessuno", "nome": "quadrato_centro", "op": "e", "param": "sale,giro"}, {"a": "cima(zona)", "a_zona": "centro", "condizione": "costruzione", "condizione2": "sempre", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_centro", "op": "e", "param": "sale,giro"}, {"a": "ogni_pila(zona)", "a_zona": "quadrato", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "quadrato", "effetto": "nessuno", "nome": "quadrato_quadrato", "op": "e", "param": "scende,giro"}, {"a": "ogni_pila(zona)", "a_zona": "quadrato", "condizione": "costruzione", "condizione2": "zona_vuota", "da": "pozzo", "da_zona": "pozzo", "effetto": "nessuno", "nome": "pozzo_quadrato", "op": "o", "param": "scende,giro"}, {"a": "pozzo", "a_zona": "pozzo", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "scarta_in_pozzo", "nome": "pesca", "op": "e", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Pozzo", "nome": "pozzo", "tipo": "pila"}, {"etichetta": "Base centrale", "nome": "centro", "sistemate": true, "tipo": "pila"}, {"etichetta": "Quadrato", "n": 4, "nome": "quadrato", "tipo": "griglia"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
