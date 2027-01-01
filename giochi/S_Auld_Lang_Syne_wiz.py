from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c']  # semi delle carte del mazzo
N_MAZZI = 4  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Auld_Lang_Syne_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 pile di scarto da una carta (4 in tutto).\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 44 carte coperte.\n"
        "- Altre zone: 4 basi con gli Assi.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni pila.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n"
        "- Spostamenti: le carte non passano da una pila all'altra.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: si riempiono solo con la distribuzione successiva.\n"
        "- Uso del tallone: si dà una carta scoperta a ogni pila, anche se è vuota.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 52 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: si può distribuire anche quando ci sono carte da portare sulle basi; i semi non contano, quindi il programma usa solo carte di cuori.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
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
                "nome": "base1",
                "tipo": "basi_seme",
                "etichetta": "Base 1"
            },
            {
                "nome": "base2",
                "tipo": "basi_seme",
                "etichetta": "Base 2"
            },
            {
                "nome": "base3",
                "tipo": "basi_seme",
                "etichetta": "Base 3"
            },
            {
                "nome": "base4",
                "tipo": "basi_seme",
                "etichetta": "Base 4"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Pile di scarto",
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
    "id": "analizzatore/S_Auld_Lang_Syne_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class AuldLangSyneWiz:
    """Logica di una singola partita a S_Auld_Lang_Syne_wiz."""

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
        self.base1: dict = {s: [] for s in semi}  # basi per seme
        self.base2: dict = {s: [] for s in semi}  # basi per seme
        self.base3: dict = {s: [] for s in semi}  # basi per seme
        self.base4: dict = {s: [] for s in semi}  # basi per seme
        self.colonne: list = [[] for _ in range(4)]  # 4 pile
        self.rimaste: int = 0  # contatore
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # base1: assi (1)
        for _s in self.base1:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.base1[_s].append(_asso)
        # base2: assi (1)
        for _s in self.base2:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.base2[_s].append(_asso)
        # base3: assi (1)
        for _s in self.base3:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.base3[_s].append(_asso)
        # base4: assi (1)
        for _s in self.base4:  # l'asso di ogni seme va sulla sua base
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
                self.base4[_s].append(_asso)
        # colonne: per_pila (1)
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_auld_lang_syne_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "base1": {s: list(v) for s, v in getattr(self, "base1", {}).items()},
                        "base2": {s: list(v) for s, v in getattr(self, "base2", {}).items()},
                        "base3": {s: list(v) for s, v in getattr(self, "base3", {}).items()},
                        "base4": {s: list(v) for s, v in getattr(self, "base4", {}).items()},
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "rimaste": self._carte_rimaste(),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA su_base1             ogni_pila(zona)(colonne) -> base_del_seme(zona)(base1)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su_base2             ogni_pila(zona)(colonne) -> base_del_seme(zona)(base2)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su_base3             ogni_pila(zona)(colonne) -> base_del_seme(zona)(base3)  SE stesso_seme_sale  EFF nessuno
    # MOSSA su_base4             ogni_pila(zona)(colonne) -> base_del_seme(zona)(base4)  SE stesso_seme_sale  EFF nessuno
    # MOSSA distribuisci         tallone(tallone) -> ogni_pila(zona)(colonne)  SE sempre  EFF nessuno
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

    def _mosse_su_base1(self, stato) -> list:
        """Mosse legali: su_base1 - ogni_pila(zona)(colonne) -> base_del_seme(zona)(base1) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base1[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su_base1', _i_da, _k, _i_a))
        return mosse

    def _applica_su_base1(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base1[_i_a].extend(_carte)
        return stato

    def _mosse_su_base2(self, stato) -> list:
        """Mosse legali: su_base2 - ogni_pila(zona)(colonne) -> base_del_seme(zona)(base2) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base2[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su_base2', _i_da, _k, _i_a))
        return mosse

    def _applica_su_base2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base2[_i_a].extend(_carte)
        return stato

    def _mosse_su_base3(self, stato) -> list:
        """Mosse legali: su_base3 - ogni_pila(zona)(colonne) -> base_del_seme(zona)(base3) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base3[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su_base3', _i_da, _k, _i_a))
        return mosse

    def _applica_su_base3(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base3[_i_a].extend(_carte)
        return stato

    def _mosse_su_base4(self, stato) -> list:
        """Mosse legali: su_base4 - ogni_pila(zona)(colonne) -> base_del_seme(zona)(base4) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.base4[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('su_base4', _i_da, _k, _i_a))
        return mosse

    def _applica_su_base4(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.base4[_i_a].extend(_carte)
        return stato

    def _mosse_distribuisci(self, stato) -> list:
        """Distribuisce dal tallone una carta scoperta su ogni pila di colonne."""
        if self.tallone:
            return [('distribuisci', 'distribuisci', min(len(self.tallone), len(self.colonne)), None)]
        return []

    def _applica_distribuisci(self, stato, mossa):
        for _i in range(mossa[2]):
            self.colonne[_i].append(self.tallone.pop())
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_su_base1(stato)
        mosse += self._mosse_su_base2(stato)
        mosse += self._mosse_su_base3(stato)
        mosse += self._mosse_su_base4(stato)
        mosse += self._mosse_distribuisci(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'su_base1':
            stato = self._applica_su_base1(stato, mossa)
        elif tipo == 'su_base2':
            stato = self._applica_su_base2(stato, mossa)
        elif tipo == 'su_base3':
            stato = self._applica_su_base3(stato, mossa)
        elif tipo == 'su_base4':
            stato = self._applica_su_base4(stato, mossa)
        elif tipo == 'distribuisci':
            stato = self._applica_distribuisci(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'base1': {_s: list(_p) for _s, _p in self.base1.items()},
            'base2': {_s: list(_p) for _s, _p in self.base2.items()},
            'base3': {_s: list(_p) for _s, _p in self.base3.items()},
            'base4': {_s: list(_p) for _s, _p in self.base4.items()},
            'colonne': [list(_p) for _p in self.colonne],
            'rimaste': self.rimaste,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.base1 = {_s: list(_p) for _s, _p in salvato['base1'].items()}
        self.base2 = {_s: list(_p) for _s, _p in salvato['base2'].items()}
        self.base3 = {_s: list(_p) for _s, _p in salvato['base3'].items()}
        self.base4 = {_s: list(_p) for _s, _p in salvato['base4'].items()}
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.rimaste = salvato['rimaste']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(tuple(_p) for _p in self.base1.values()), tuple(tuple(_p) for _p in self.base2.values()), tuple(tuple(_p) for _p in self.base3.values()), tuple(tuple(_p) for _p in self.base4.values()), tuple(map(tuple, self.colonne)), self.rimaste,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.base1.values()) + sum(len(p) for p in self.base2.values()) + sum(len(p) for p in self.base3.values()) + sum(len(p) for p in self.base4.values()))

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

    engine = GameEngine(game_class=AuldLangSyneWiz, semi=SEMI_USATI, valori=valori)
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
    """Builder layout per S_Auld_Lang_Syne_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 256, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.64), max(_sc, 0.68)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(78 * _sc)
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

    # ── base1 (basi_seme) ──
    _base1_x0 = margin_x + int((94 - BB_X) * _sx)
    _base1_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base1_w, _base1_h = int(40 * _sc), int(78 * _sc)
    _base1_dx, _base1_dy = max(_base1_w // 4, CARD_W + 4), 0
    _base1_nc, _base1_dr = 4, 0   # una sola fila
    base1_raw = data.get("base1", {})
    _semi_ord_base1 = list(base1_raw) if isinstance(base1_raw, dict) and base1_raw else ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_base1):
        _p = base1_raw.get(_s, []) if isinstance(base1_raw, dict) \
            else (base1_raw[_i] if _i < len(base1_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _base1_x0 + (_i % _base1_nc) * _base1_dx,
            "y":          _base1_y0 + (_i // _base1_nc) * _base1_dr + _i * _base1_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── base2 (basi_seme) ──
    _base2_x0 = margin_x + int((139 - BB_X) * _sx)
    _base2_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base2_w, _base2_h = int(40 * _sc), int(78 * _sc)
    _base2_dx, _base2_dy = max(_base2_w // 4, CARD_W + 4), 0
    _base2_nc, _base2_dr = 4, 0   # una sola fila
    base2_raw = data.get("base2", {})
    _semi_ord_base2 = list(base2_raw) if isinstance(base2_raw, dict) and base2_raw else ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_base2):
        _p = base2_raw.get(_s, []) if isinstance(base2_raw, dict) \
            else (base2_raw[_i] if _i < len(base2_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _base2_x0 + (_i % _base2_nc) * _base2_dx,
            "y":          _base2_y0 + (_i // _base2_nc) * _base2_dr + _i * _base2_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── base3 (basi_seme) ──
    _base3_x0 = margin_x + int((183 - BB_X) * _sx)
    _base3_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base3_w, _base3_h = int(40 * _sc), int(78 * _sc)
    _base3_dx, _base3_dy = max(_base3_w // 4, CARD_W + 4), 0
    _base3_nc, _base3_dr = 4, 0   # una sola fila
    base3_raw = data.get("base3", {})
    _semi_ord_base3 = list(base3_raw) if isinstance(base3_raw, dict) and base3_raw else ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_base3):
        _p = base3_raw.get(_s, []) if isinstance(base3_raw, dict) \
            else (base3_raw[_i] if _i < len(base3_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _base3_x0 + (_i % _base3_nc) * _base3_dx,
            "y":          _base3_y0 + (_i // _base3_nc) * _base3_dr + _i * _base3_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── base4 (basi_seme) ──
    _base4_x0 = margin_x + int((228 - BB_X) * _sx)
    _base4_y0 = margin_y + int((12 - BB_Y) * _sy)
    _base4_w, _base4_h = int(40 * _sc), int(78 * _sc)
    _base4_dx, _base4_dy = max(_base4_w // 4, CARD_W + 4), 0
    _base4_nc, _base4_dr = 4, 0   # una sola fila
    base4_raw = data.get("base4", {})
    _semi_ord_base4 = list(base4_raw) if isinstance(base4_raw, dict) and base4_raw else ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_base4):
        _p = base4_raw.get(_s, []) if isinstance(base4_raw, dict) \
            else (base4_raw[_i] if _i < len(base4_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _base4_x0 + (_i % _base4_nc) * _base4_dx,
            "y":          _base4_y0 + (_i // _base4_nc) * _base4_dr + _i * _base4_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((94 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((118 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(168 * _sc), int(249 * _sc)
    _colonne_dx, _colonne_dy = max(_colonne_w // 4, CARD_W + 4), 0
    _colonne_nc, _colonne_dr = 4, 0   # una sola fila
    colonne_raw = data.get("colonne", [])
    _colonne_lst = colonne_raw if isinstance(colonne_raw, list) else []
    _colonne_cop = data.get("colonne_coperte", [0] * len(_colonne_lst))
    _colonne_sot = data.get("colonne_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(4):
        _col = _colonne_lst[_ci] if _ci < len(_colonne_lst) else []
        _nc  = _colonne_cop[_ci] if _ci < len(_colonne_cop) else 0
        _ns  = _colonne_sot[_ci] if _ci < len(_colonne_sot) else 0
        _x   = _colonne_x0 + (_ci % _colonne_nc) * _colonne_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _colonne_y0 + (_ci // _colonne_nc) * _colonne_dr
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

    # ── rimaste (contatore) ──
    _rimaste_x0 = margin_x + int((12 - BB_X) * _sx)
    _rimaste_y0 = margin_y + int((118 - BB_Y) * _sy)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["L'articolo nomina Auld Lang Syne solo come parente stretto di Sir Tommy, quasi impossibile da vincere, senza descriverne le regole: si usa la versione classica (4 Assi come basi, 4 pile di scarto, carte distribuite 4 alla volta, un solo passaggio del tallone).", "Le basi si costruiscono in ordine crescente fino al Re senza badare al seme, come in Sir Tommy.", "Per ignorare i semi il mazzo è simulato come 4 serie di cuori, e ogni base è una zona a sé.", "La prima distribuzione di 4 carte fa parte della preparazione del tavolo.", "Si può distribuire anche se ci sono ancora carte che potrebbero andare sulle basi: giocarle non è obbligatorio. Il giocatore sceglie quali giocare e in che ordine."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di scarto da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 44 carte coperte.\n- Altre zone: 4 basi con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: le carte non passano da una pila all'altra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono solo con la distribuzione successiva.\n- Uso del tallone: si dà una carta scoperta a ogni pila, anche se è vuota.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire anche quando ci sono carte da portare sulle basi; i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di scarto da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 44 carte coperte.\n- Altre zone: 4 basi con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: le carte non passano da una pila all'altra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono solo con la distribuzione successiva.\n- Uso del tallone: si dà una carta scoperta a ogni pila, anche se è vuota.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire anche quando ci sono carte da portare sulle basi; i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Sir_Tommy", "regole_non_esprimibili": [], "titolo": "Auld Lang Syne", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Si può distribuire anche se ci sono ancora carte che potrebbero andare sulle basi: giocarle non è obbligatorio. Il giocatore sceglie quali giocare e in che ordine.", "modifiche": [["q", "su_base1", "obbligatoria"], ["q", "su_base2", "obbligatoria"], ["q", "su_base3", "obbligatoria"], ["q", "su_base4", "obbligatoria"]], "frasi": [["Si può distribuire anche se ci sono ancora carte che potrebbero andare sulle basi: giocarle non è obbligatorio. Il giocatore sceglie quali giocare e in che ordine.", "Risposta «No»: le carte che possono andare sulle basi ci vanno obbligatoriamente."]]}], "note": ["La prima distribuzione di 4 carte fa parte della preparazione del tavolo.", "Per ignorare i semi il mazzo è simulato come 4 serie di cuori, e ogni base è una zona a sé."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 78, "label": "Base 1", "nome": "base1", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 94, "y": 12}, {"h": 78, "label": "Base 2", "nome": "base2", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 139, "y": 12}, {"h": 78, "label": "Base 3", "nome": "base3", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 183, "y": 12}, {"h": 78, "label": "Base 4", "nome": "base4", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 40, "x": 228, "y": 12}, {"h": 249, "label": "Pile di scarto", "nome": "colonne", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 168, "x": 94, "y": 118}, {"h": 42, "label": "Carte rimaste", "nome": "rimaste", "props": {"tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 12, "y": 118}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "base1"}, {"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "base2"}, {"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "base3"}, {"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "base4"}, {"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "colonne"}, {"carte": 44, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di scarto da una carta (4 in tutto).\n- Carte coperte: nessuna.\n- Tallone: 44 carte coperte.\n- Altre zone: 4 basi con gli Assi.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni pila.\n- Eliminazioni: non applicabile.\n- Basi: 4 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: le carte non passano da una pila all'altra.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: si riempiono solo con la distribuzione successiva.\n- Uso del tallone: si dà una carta scoperta a ogni pila, anche se è vuota.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 52 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: si può distribuire anche quando ci sono carte da portare sulle basi; i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 4, "nome": "S_Auld_Lang_Syne_wiz", "risultato": "carte_rimaste", "semi": "c", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "base_del_seme(zona)", "a_zona": "base1", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "su_base1", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base2", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "su_base2", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base3", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "su_base3", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "base4", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "su_base4", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "distribuisci", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Base 1", "nome": "base1", "tipo": "basi_seme"}, {"etichetta": "Base 2", "nome": "base2", "tipo": "basi_seme"}, {"etichetta": "Base 3", "nome": "base3", "tipo": "basi_seme"}, {"etichetta": "Base 4", "nome": "base4", "tipo": "basi_seme"}, {"etichetta": "Pile di scarto", "n": 4, "nome": "colonne", "tipo": "colonne"}, {"conta": "carte_rimaste", "etichetta": "Carte rimaste", "nome": "rimaste", "tipo": "contatore"}]}
