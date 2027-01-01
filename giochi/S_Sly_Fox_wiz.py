from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Sly_Fox_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 20 pile di riserva da una carta (20 in tutto), in 4 file da 5.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 76 carte coperte.\n"
        "- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila di riserva.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: fra le pile di riserva non si spostano carte.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: prima della prima distribuzione si riempiono subito dal tallone; poi ricevono carte solo con la distribuzione.\n"
        "- Uso del tallone: si danno 20 carte, una alla volta, ognuna su una pila a scelta del giocatore.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: durante una distribuzione non si gioca sulle basi finché non sono state date tutte e 20 le carte.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: non applicabile.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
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
                "nome": "basi_asc",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti (dall'Asso)"
            },
            {
                "nome": "basi_disc",
                "tipo": "basi_seme",
                "etichetta": "Basi decrescenti (dal Re)"
            },
            {
                "nome": "riserva",
                "tipo": "griglia",
                "etichetta": "Riserva",
                "n": 20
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
    "id": "analizzatore/S_Sly_Fox_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SlyFoxWiz:
    """Logica di una singola partita a S_Sly_Fox_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.LOOKAHEAD = max(1, int(lookahead))
        self.STALLO = 300  # mosse senza migliorare il punteggio prima di arrendersi
        self.PESCA_DOPO = 3  # mosse senza migliorare prima di preferire il tallone
        self.GIRO_A_VUOTO = 30  # mosse senza record: si pesca anche se una mossa migliora la posizione

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.basi_asc: dict = {s: [] for s in semi}  # basi per seme
        self.basi_disc: dict = {s: [] for s in semi}  # basi per seme
        self.riserva: list = [[] for _ in range(20)]  # 20 pile
        self.rimaste: int = 0  # contatore
        self._usi_distribuisci_carta = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._turno_distribuisci_carta = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi_asc: assi (4)
        for _s in self.basi_asc:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_asc[_s].append(_asso)
        # basi_disc: re (4)
        for _s in self.basi_disc:  # il re di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[-1], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.basi_disc[_s].append(_asso)
        # riserva: per_pila (1)
        for _i in range(len(self.riserva)):
            self.riserva[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_sly_fox_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi_asc": {s: list(v) for s, v in getattr(self, "basi_asc", {}).items()},
                        "basi_disc": {s: list(v) for s, v in getattr(self, "basi_disc", {}).items()},
                        "riserva": [list(c) for c in getattr(self, "riserva", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riserva_base_crescente ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_asc)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riserva_base_decrescente ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_disc)  SE scende_stesso_seme  EFF nessuno
    # MOSSA riempi_vuoto         cima(zona)(tallone) -> ogni_pila(zona)(riserva)  SE zona_vuota  EFF obbligatoria
    # MOSSA distribuisci_carta   cima(zona)(tallone) -> ogni_pila(zona)(riserva)  SE a_turno  EFF nessuno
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

    def _mosse_riserva_base_crescente(self, stato) -> list:
        """Mosse legali: riserva_base_crescente - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_asc) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_asc[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_base_crescente', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_crescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_asc[_i_a].extend(_carte)
        return stato

    def _ammesse_riserva_base_crescente(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._turno_distribuisci_carta == 0 or not self.tallone):
            return []
        return mosse

    def _mosse_riserva_base_decrescente(self, stato) -> list:
        """Mosse legali: riserva_base_decrescente - ogni_pila(zona)(riserva) -> base_del_seme(zona)(basi_disc) se scende_stesso_seme"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserva) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_disc[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1:
                    mosse.append(('riserva_base_decrescente', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base_decrescente(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserva[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_disc[_i_a].extend(_carte)
        return stato

    def _ammesse_riserva_base_decrescente(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not (self._turno_distribuisci_carta == 0 or not self.tallone):
            return []
        return mosse

    def _mosse_riempi_vuoto(self, stato) -> list:
        """Mosse legali: riempi_vuoto - cima(zona)(tallone) -> ogni_pila(zona)(riserva) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riempi_vuoto', _i_da, _k, _i_a))
        return mosse

    def _applica_riempi_vuoto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _ammesse_riempi_vuoto(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._usi_distribuisci_carta == 0:
            return []
        return mosse

    def _mosse_distribuisci_carta(self, stato) -> list:
        """Mosse legali: distribuisci_carta - cima(zona)(tallone) -> ogni_pila(zona)(riserva) se a_turno"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.riserva))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if len(_pila_a) == min(map(len, self.riserva)) and all(len(_p) > len(_pila_a) for _p in self.riserva[:_i_a]):
                    mosse.append(('distribuisci_carta', _i_da, _k, _i_a))
        return mosse

    def _applica_distribuisci_carta(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserva[_i_a].extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._ammesse_riserva_base_crescente(self._mosse_riserva_base_crescente(stato))
        mosse += self._ammesse_riserva_base_decrescente(self._mosse_riserva_base_decrescente(stato))
        _obbligate = self._ammesse_riempi_vuoto(self._mosse_riempi_vuoto(stato))
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_distribuisci_carta(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riserva_base_crescente':
            stato = self._applica_riserva_base_crescente(stato, mossa)
        elif tipo == 'riserva_base_decrescente':
            stato = self._applica_riserva_base_decrescente(stato, mossa)
        elif tipo == 'riempi_vuoto':
            stato = self._applica_riempi_vuoto(stato, mossa)
        elif tipo == 'distribuisci_carta':
            stato = self._applica_distribuisci_carta(stato, mossa)
            self._usi_distribuisci_carta += 1
            self._turno_distribuisci_carta = (self._turno_distribuisci_carta + 1) % 20
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi_asc': {_s: list(_p) for _s, _p in self.basi_asc.items()},
            'basi_disc': {_s: list(_p) for _s, _p in self.basi_disc.items()},
            'riserva': [list(_p) for _p in self.riserva],
            'rimaste': self.rimaste,
            '_usi_distribuisci_carta': self._usi_distribuisci_carta,
            '_turno_distribuisci_carta': self._turno_distribuisci_carta,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi_asc = {_s: list(_p) for _s, _p in salvato['basi_asc'].items()}
        self.basi_disc = {_s: list(_p) for _s, _p in salvato['basi_disc'].items()}
        self.riserva = [list(_p) for _p in salvato['riserva']]
        self.rimaste = salvato['rimaste']
        self._usi_distribuisci_carta = salvato['_usi_distribuisci_carta']
        self._turno_distribuisci_carta = salvato['_turno_distribuisci_carta']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(tuple(_p) for _p in self.basi_asc.values()), tuple(tuple(_p) for _p in self.basi_disc.values()), tuple(map(tuple, self.riserva)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_asc.values()) + sum(len(p) for p in self.basi_disc.values()))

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
        return -100 * self._risultato()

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
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=SlyFoxWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Sly_Fox_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 286, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.75), max(_sc, 0.81)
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

    # ── basi_asc (basi_seme) ──
    _basi_asc_x0 = margin_x + int((50 - BB_X) * _sx)
    _basi_asc_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_asc_w, _basi_asc_h = int(118 * _sc), int(71 * _sc)
    _basi_asc_dx, _basi_asc_dy = max(_basi_asc_w // 4, CARD_W + 4), 0
    _basi_asc_nc, _basi_asc_dr = 4, 0   # una sola fila
    basi_asc_raw = data.get("basi_asc", {})
    _semi_ord_basi_asc = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_asc):
        _p = basi_asc_raw.get(_s, []) if isinstance(basi_asc_raw, dict) \
            else (basi_asc_raw[_i] if _i < len(basi_asc_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_asc_x0 + (_i % _basi_asc_nc) * _basi_asc_dx,
            "y":          _basi_asc_y0 + (_i // _basi_asc_nc) * _basi_asc_dr + _i * _basi_asc_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_disc (basi_seme) ──
    _basi_disc_x0 = margin_x + int((180 - BB_X) * _sx)
    _basi_disc_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_disc_w, _basi_disc_h = int(118 * _sc), int(71 * _sc)
    _basi_disc_dx, _basi_disc_dy = max(_basi_disc_w // 4, CARD_W + 4), 0
    _basi_disc_nc, _basi_disc_dr = 4, 0   # una sola fila
    basi_disc_raw = data.get("basi_disc", {})
    _semi_ord_basi_disc = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_disc):
        _p = basi_disc_raw.get(_s, []) if isinstance(basi_disc_raw, dict) \
            else (basi_disc_raw[_i] if _i < len(basi_disc_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_disc_x0 + (_i % _basi_disc_nc) * _basi_disc_dx,
            "y":          _basi_disc_y0 + (_i // _basi_disc_nc) * _basi_disc_dr + _i * _basi_disc_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── riserva (griglia) ──
    _riserva_x0 = margin_x + int((71 - BB_X) * _sx)
    _riserva_y0 = margin_y + int((101 - BB_Y) * _sy)
    _riserva_w, _riserva_h = int(177 * _sc), int(267 * _sc)
    _riserva_nc = 5   # pile per riga
    _riserva_dx, _riserva_dy = max(_riserva_w // _riserva_nc, CARD_W + 4), 0
    _riserva_dr = max(_riserva_h // 4, CARD_H + 4)   # passo tra le righe
    riserva_raw = data.get("riserva", [])
    _riserva_lst = riserva_raw if isinstance(riserva_raw, list) else []
    for _ci in range(20):
        _col = _riserva_lst[_ci] if _ci < len(_riserva_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _riserva_x0 + (_ci % _riserva_nc) * _riserva_dx,
            "y":          _riserva_y0 + (_ci // _riserva_nc) * _riserva_dr + _ci * _riserva_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((12 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((101 - BB_Y) * _sy)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina non dà le regole di Sly Fox: nella sezione «Variations» dice solo che è un gioco a due mazzi, con un tableau di 20 carte, della famiglia di Sir Tommy e affine a Colorado. Tutte le altre regole vengono dalla versione comunemente nota del gioco, non dalla fonte, e vanno verificate.", "Basi: un Asso e un Re per seme messi sul tavolo prima della distribuzione. La pagina descrive per Colorado Assi e Re cercati e portati sulle basi quando diventano disponibili; in alcune versioni anche Sly Fox può differire su questo punto.", "Riserva disposta in 4 file da 5: per Colorado la pagina suggerisce 2 file da 10 e lascia libera la disposizione.", "Le carte non passano da una base crescente a una decrescente dello stesso seme.", "Durante la distribuzione delle 20 carte ogni carta va sulla riserva, non direttamente sulle basi.", "Approssimazione nelle mosse: il tallone si distribuisce una carta alla volta su una pila a scelta e le basi si possono giocare anche tra una carta e l'altra. Il gioco generato è quindi più facile di Sly Fox e si avvicina a Colorado.", "Approssimazione nelle mosse: un posto vuoto si riempie sempre subito dal tallone, anche dopo la prima distribuzione, perché il formato non distingue le fasi della partita.", "Le carte distribuite vanno sulle pile della riserva a giro (sulla prima tra quelle con meno carte): la scelta libera del giocatore non è simulata, perché il motore non saprebbe valutarla."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile di riserva da una carta (20 in tutto), in 4 file da 5.\n- Carte coperte: nessuna.\n- Tallone: 76 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: fra le pile di riserva non si spostano carte.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: prima della prima distribuzione si riempiono subito dal tallone; poi ricevono carte solo con la distribuzione.\n- Uso del tallone: si danno 20 carte, una alla volta, ognuna su una pila a scelta del giocatore.\n- Giri del tallone: non applicabile.\n- Regole particolari: durante una distribuzione non si gioca sulle basi finché non sono state date tutte e 20 le carte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile di riserva da una carta (20 in tutto), in 4 file da 5.\n- Carte coperte: nessuna.\n- Tallone: 76 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: fra le pile di riserva non si spostano carte.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: prima della prima distribuzione si riempiono subito dal tallone; poi ricevono carte solo con la distribuzione.\n- Uso del tallone: si danno 20 carte, una alla volta, ognuna su una pila a scelta del giocatore.\n- Giri del tallone: non applicabile.\n- Regole particolari: durante una distribuzione non si gioca sulle basi finché non sono state date tutte e 20 le carte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Colorado_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Sly Fox", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Riserva disposta in 4 file da 5: per Colorado la pagina suggerisce 2 file da 10 e lascia libera la disposizione."], "alternative": [{"assunzione": "Basi: un Asso e un Re per seme messi sul tavolo prima della distribuzione. La pagina descrive per Colorado Assi e Re cercati e portati sulle basi quando diventano disponibili; in alcune versioni anche Sly Fox può differire su questo punto.", "modifiche": [["d", "basi_asc", {"carte": 0}], ["d", "basi_disc", {"carte": 0}], ["m", "riserva_base_crescente", {"condizione2": "asso_su_vuota", "op": "o"}], ["m", "riserva_base_decrescente", {"condizione2": "re_su_vuota", "op": "o"}]], "frasi": [["Basi: un Asso e un Re per seme messi sul tavolo prima della distribuzione. La pagina descrive per Colorado Assi e Re cercati e portati sulle basi quando diventano disponibili; in alcune versioni anche Sly Fox può differire su questo punto.", "Risposta «No»: le carte di partenza delle basi sono mescolate nel mazzo e ci vanno quando escono."]]}]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Basi crescenti (dall'Asso)", "nome": "basi_asc", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 50, "y": 12}, {"h": 71, "label": "Basi decrescenti (dal Re)", "nome": "basi_disc", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 118, "x": 180, "y": 12}, {"h": 267, "label": "Riserva", "nome": "riserva", "props": {"n": 20, "n_cols": 5, "n_rows": 4, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 177, "x": 71, "y": 101}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 12, "y": 101}], "distrib": [{"carte": 4, "coperte": "nessuna", "schema": "assi", "zona": "basi_asc"}, {"carte": 4, "coperte": "nessuna", "schema": "re", "zona": "basi_disc"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "riserva"}, {"carte": 76, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile di riserva da una carta (20 in tutto), in 4 file da 5.\n- Carte coperte: nessuna.\n- Tallone: 76 carte coperte.\n- Altre zone: 8 basi, 4 con i Re e 4 con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: fra le pile di riserva non si spostano carte.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: prima della prima distribuzione si riempiono subito dal tallone; poi ricevono carte solo con la distribuzione.\n- Uso del tallone: si danno 20 carte, una alla volta, ognuna su una pila a scelta del giocatore.\n- Giri del tallone: non applicabile.\n- Regole particolari: durante una distribuzione non si gioca sulle basi finché non sono state date tutte e 20 le carte.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: non applicabile.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Sly_Fox_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "basi_asc", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_crescente", "op": "", "param": "| fine_turno:distribuisci_carta"}, {"a": "base_del_seme(zona)", "a_zona": "basi_disc", "condizione": "scende_stesso_seme", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserva", "effetto": "nessuno", "nome": "riserva_base_decrescente", "op": "", "param": "| fine_turno:distribuisci_carta"}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi_vuoto", "op": "", "param": "| mai:distribuisci_carta"}, {"a": "ogni_pila(zona)", "a_zona": "riserva", "condizione": "a_turno", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci_carta", "op": "", "param": "| turno:20"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Basi crescenti (dall'Asso)", "nome": "basi_asc", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti (dal Re)", "nome": "basi_disc", "tipo": "basi_seme"}, {"etichetta": "Riserva", "n": 20, "nome": "riserva", "tipo": "griglia"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
