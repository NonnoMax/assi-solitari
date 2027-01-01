from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
VALORI_NO_ASSI = [v for v in VALORI52 if v != '1']

GIOCO_INFO = {
    "nome": "S_Stella_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52: 8 Assi già sulle basi e 96 carte da distribuire.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 8 mazzetti da 12 carte (96 in tutto).\n"
        "- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: 8 basi con gli Assi; 8 posti della cornice e centro, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto, la cima di ogni posto della cornice e la cima del centro.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: l'ultima di un mazzetto va sulla cornice, su una carta più alta di qualsiasi seme, oppure, se è un Fante, una Donna o un Re, al centro, su una figura uguale o più alta.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un posto vuoto della cornice va qualsiasi carta di un mazzetto; al centro vuoto una figura; i mazzetti non si riempiono.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: cornice e centro danno carte solo alle basi.\n"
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
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 8,
                "disposizione": "stella:3"
            },
            {
                "nome": "mazzetti",
                "tipo": "colonne",
                "etichetta": "Mazzetti",
                "n": 8,
                "disposizione": "stella:1"
            },
            {
                "nome": "cornice",
                "tipo": "colonne",
                "etichetta": "Cornice",
                "n": 8,
                "disposizione": "stella:2"
            },
            {
                "nome": "centro",
                "tipo": "pila",
                "etichetta": "Centro",
                "disposizione": "stella:0"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Stella_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class StellaWiz:
    """Logica di una singola partita a S_Stella_wiz."""

    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(VALORI_NO_ASSI, semi)) * 2
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.LOOKAHEAD = max(1, int(lookahead))
        self.STALLO = 300  # mosse senza migliorare il punteggio prima di arrendersi
        self.PESCA_DOPO = 3  # mosse senza migliorare prima di preferire il tallone
        self.GIRO_A_VUOTO = 30  # mosse senza record: si pesca anche se una mossa migliora la posizione

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        self.mazzetti: list = [[] for _ in range(8)]  # 8 pile
        self.mazzetti_coperte: list = [0] * len(self.mazzetti)  # quante carte coperte in fondo a ogni pila
        self.cornice: list = [[] for _ in range(8)]  # 8 pile
        self.centro: list = []  # pila singola
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi: assi (8)
        self._assi_aggiunti = 0  # assi che il mazzo non ha (mazzo senza assi)
        for _i, _p in enumerate(self.basi):  # un asso per pila, semi a giro
            _s = self.SEMI[_i % len(self.SEMI)]
            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)
            if _asso is not None:
                _carte.remove(_asso)
            else:
                _asso = (self.VALORI[0], _s)  # mazzo senza assi: l'asso si aggiunge
                self._assi_aggiunti += 1
            _p.append(_asso)
        # mazzetti: per_pila (12), coperte: tranne_ultima
        for _i in range(len(self.mazzetti)):
            self.mazzetti[_i].extend(_carte[_pos:_pos + 12])
            _pos += 12
        self.mazzetti_coperte = [max(len(_p) - 1, 0) for _p in self.mazzetti]
        # Le carte non distribuite restano fuori dal gioco.

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_stella_wiz",
                    "data": {
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "mazzetti": [list(c) for c in getattr(self, "mazzetti", [])],
                        "mazzetti_coperte": list(self.mazzetti_coperte),
                        "cornice": [list(c) for c in getattr(self, "cornice", [])],
                        "centro": list(getattr(self, "centro", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA mazzetto_base        ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA cornice_base         ogni_pila(zona)(cornice) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA centro_base          cima(zona)(centro) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA mazzetto_cornice     ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(cornice)  SE minore o zona_vuota  EFF nessuno
    # MOSSA mazzetto_centro      ogni_pila(zona)(mazzetti) -> cima(zona)(centro)  SE valori_elenco e non_maggiore  PAR J,Q,K  EFF nessuno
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

    def _mosse_mazzetto_base(self, stato) -> list:
        """Mosse legali: mazzetto_base - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p and len(_p) > self.mazzetti_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('mazzetto_base', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.mazzetti_coperte[_i_da] = min(self.mazzetti_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_cornice_base(self, stato) -> list:
        """Mosse legali: cornice_base - ogni_pila(zona)(cornice) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.cornice) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('cornice_base', _i_da, _k, _i_a))
        return mosse

    def _applica_cornice_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.cornice[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_centro_base(self, stato) -> list:
        """Mosse legali: centro_base - cima(zona)(centro) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.centro, 1)] if self.centro else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('centro_base', _i_da, _k, _i_a))
        return mosse

    def _applica_centro_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.centro
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_mazzetto_cornice(self, stato) -> list:
        """Mosse legali: mazzetto_cornice - ogni_pila(zona)(mazzetti) -> ogni_pila(zona)(cornice) se minore o zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p and len(_p) > self.mazzetti_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.cornice))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and self._rango(_da_carta) < self._rango(_a_carta)) or (_a_carta is None):
                    mosse.append(('mazzetto_cornice', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_cornice(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.cornice[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.mazzetti_coperte[_i_da] = min(self.mazzetti_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_mazzetto_centro(self, stato) -> list:
        """Mosse legali: mazzetto_centro - ogni_pila(zona)(mazzetti) -> cima(zona)(centro) se valori_elenco e non_maggiore"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.mazzetti) if _p and len(_p) > self.mazzetti_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.centro)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_da_carta[0] in ('J', 'Q', 'K')) and (_a_carta is None or self._rango(_da_carta) <= self._rango(_a_carta)):
                    mosse.append(('mazzetto_centro', _i_da, _k, _i_a))
        return mosse

    def _applica_mazzetto_centro(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mazzetti[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.centro.extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.mazzetti_coperte[_i_da] = min(self.mazzetti_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_mazzetto_base(stato)
        mosse += self._mosse_cornice_base(stato)
        mosse += self._mosse_centro_base(stato)
        mosse += self._mosse_mazzetto_cornice(stato)
        mosse += self._mosse_mazzetto_centro(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'mazzetto_base':
            stato = self._applica_mazzetto_base(stato, mossa)
        elif tipo == 'cornice_base':
            stato = self._applica_cornice_base(stato, mossa)
        elif tipo == 'centro_base':
            stato = self._applica_centro_base(stato, mossa)
        elif tipo == 'mazzetto_cornice':
            stato = self._applica_mazzetto_cornice(stato, mossa)
        elif tipo == 'mazzetto_centro':
            stato = self._applica_mazzetto_centro(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'basi': [list(_p) for _p in self.basi],
            'mazzetti': [list(_p) for _p in self.mazzetti],
            'cornice': [list(_p) for _p in self.cornice],
            'centro': list(self.centro),
            'mazzetti_coperte': list(self.mazzetti_coperte),
        }

    def _ripristina(self, salvato: dict):
        self.basi = [list(_p) for _p in salvato['basi']]
        self.mazzetti = [list(_p) for _p in salvato['mazzetti']]
        self.cornice = [list(_p) for _p in salvato['cornice']]
        self.centro = list(salvato['centro'])
        self.mazzetti_coperte = list(salvato['mazzetti_coperte'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.basi)), tuple(map(tuple, self.mazzetti)), tuple(map(tuple, self.cornice)), tuple(self.centro), tuple(self.mazzetti_coperte),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi) - self._assi_aggiunti)

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(mazzetti,cornice,centro)."""
        return sum(len(_p) for _p in self.mazzetti) + sum(len(_p) for _p in self.cornice) + len(self.centro)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (False) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate, poi le carte coperte.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() - 10 * sum(self.mazzetti_coperte)

    def _carte_tallone(self) -> int:
        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""
        return 0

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
            if False:  # vittoria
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
    def _genera_mazzo():
        m = list(itertools.product(VALORI_NO_ASSI, SEMI)) * 2
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=StellaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Stella_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 274, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    _y_auto = margin_y + int(BB_H * _sc) + 24   # zone non disegnate

    # ── stella: anelli concentrici fino all'anello 3 (core/geometria.py) ──
    from core.geometria import stella_in_rettangolo as _stella, misura_stella as _misura_stella
    _stella_x0 = margin_x + int((12 - BB_X) * _sc)
    _stella_y0 = margin_y + int((12 - BB_Y) * _sc)
    _stella_w, _stella_h = int(274 * _sc), int(356 * _sc)
    # la stella non si schiaccia: almeno le carte affiancate con il loro spazio
    _stella_w, _stella_h = (max(_stella_w, int(_misura_stella(3, CARD_W, CARD_H)[0])),
                            max(_stella_h, int(_misura_stella(3, CARD_W, CARD_H)[1])))

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((12 - BB_X) * _sc)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sc)
    _basi_w, _basi_h = int(274 * _sc), int(356 * _sc)
    _basi_nc = 4   # pile per riga
    _basi_dx, _basi_dy = max(_basi_w // _basi_nc, CARD_W + 4), 0
    _basi_dr = max(_basi_h // 3, CARD_H + 4)   # passo tra le righe
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    _basi_cop = data.get("basi_coperte", [0] * len(_basi_lst))
    for _ci, (_x, _y) in enumerate(_stella(3, 8, 3,
                                           _stella_x0, _stella_y0, _stella_w, _stella_h,
                                           CARD_W, CARD_H)):
        _pila = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _nc   = _basi_cop[_ci] if isinstance(_basi_cop, list) and _ci < len(_basi_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          int(_x),
            "y":          int(_y),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila
        })

    # ── mazzetti (colonne) ──
    _mazzetti_x0 = margin_x + int((93 - BB_X) * _sc)
    _mazzetti_y0 = margin_y + int((118 - BB_Y) * _sc)
    _mazzetti_w, _mazzetti_h = int(110 * _sc), int(143 * _sc)
    _mazzetti_dx, _mazzetti_dy = max(_mazzetti_w // 8, CARD_W + 4), 0
    _mazzetti_nc, _mazzetti_dr = 8, 0   # una sola fila
    mazzetti_raw = data.get("mazzetti", [])
    _mazzetti_lst = mazzetti_raw if isinstance(mazzetti_raw, list) else []
    _mazzetti_cop = data.get("mazzetti_coperte", [0] * len(_mazzetti_lst))
    for _ci, (_x, _y) in enumerate(_stella(1, 8, 3,
                                           _stella_x0, _stella_y0, _stella_w, _stella_h,
                                           CARD_W, CARD_H)):
        _pila = _mazzetti_lst[_ci] if _ci < len(_mazzetti_lst) else []
        _nc   = _mazzetti_cop[_ci] if isinstance(_mazzetti_cop, list) and _ci < len(_mazzetti_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          int(_x),
            "y":          int(_y),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila
        })

    # ── cornice (colonne) ──
    _cornice_x0 = margin_x + int((53 - BB_X) * _sc)
    _cornice_y0 = margin_y + int((65 - BB_Y) * _sc)
    _cornice_w, _cornice_h = int(192 * _sc), int(248 * _sc)
    _cornice_dx, _cornice_dy = max(_cornice_w // 8, CARD_W + 4), 0
    _cornice_nc, _cornice_dr = 8, 0   # una sola fila
    cornice_raw = data.get("cornice", [])
    _cornice_lst = cornice_raw if isinstance(cornice_raw, list) else []
    _cornice_cop = data.get("cornice_coperte", [0] * len(_cornice_lst))
    for _ci, (_x, _y) in enumerate(_stella(2, 8, 3,
                                           _stella_x0, _stella_y0, _stella_w, _stella_h,
                                           CARD_W, CARD_H)):
        _pila = _cornice_lst[_ci] if _ci < len(_cornice_lst) else []
        _nc   = _cornice_cop[_ci] if isinstance(_cornice_cop, list) and _ci < len(_cornice_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          int(_x),
            "y":          int(_y),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila
        })

    # ── centro (pila) ──
    _centro_x0 = margin_x + int((134 - BB_X) * _sc)
    _centro_y0 = margin_y + int((168 - BB_Y) * _sc)
    _centro_w, _centro_h = int(40 * _sc), int(42 * _sc)
    _centro_dx, _centro_dy = max(_centro_w // 5, CARD_W + 4), 0
    _centro_nc, _centro_dr = 5, 0   # una sola fila
    centro_raw = data.get("centro", [])
    _centro_lst = [centro_raw if isinstance(centro_raw, list) else []]
    _centro_cop = data.get("centro_coperte", [0] * len(_centro_lst))
    for _ci, (_x, _y) in enumerate(_stella(0, 1, 3,
                                           _stella_x0, _stella_y0, _stella_w, _stella_h,
                                           CARD_W, CARD_H)):
        _pila = _centro_lst[_ci] if _ci < len(_centro_lst) else []
        _nc   = _centro_cop[_ci] if isinstance(_centro_cop, list) and _ci < len(_centro_cop) else 0
        _top  = _pila[-1] if _pila else None
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          int(_x),
            "y":          int(_y),
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le 8 basi sono una zona a 8 pile, ognuna con un Asso (due per seme): una base per seme non basterebbe con due mazzi.", "L'originale non mette sulla cornice una carta che può andare su una base; qui la mossa è permessa e il look-ahead preferisce comunque le basi.", "La scelta delle mosse la fa il look-ahead generico del wizard: le percentuali di vittoria possono differire dall'originale."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52: 8 Assi già sulle basi e 96 carte da distribuire.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 mazzetti da 12 carte (96 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n- Tallone: non applicabile.\n- Altre zone: 8 basi con gli Assi; 8 posti della cornice e centro, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto, la cima di ogni posto della cornice e la cima del centro.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: l'ultima di un mazzetto va sulla cornice, su una carta più alta di qualsiasi seme, oppure, se è un Fante, una Donna o un Re, al centro, su una figura uguale o più alta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto della cornice va qualsiasi carta di un mazzetto; al centro vuoto una figura; i mazzetti non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: cornice e centro danno carte solo alle basi.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52: 8 Assi già sulle basi e 96 carte da distribuire.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 mazzetti da 12 carte (96 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n- Tallone: non applicabile.\n- Altre zone: 8 basi con gli Assi; 8 posti della cornice e centro, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto, la cima di ogni posto della cornice e la cima del centro.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: l'ultima di un mazzetto va sulla cornice, su una carta più alta di qualsiasi seme, oppure, se è un Fante, una Donna o un Re, al centro, su una figura uguale o più alta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto della cornice va qualsiasi carta di un mazzetto; al centro vuoto una figura; i mazzetti non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: cornice e centro danno carte solo alle basi.\n- Regole non applicate: non applicabile.", "fonte": "giochi/S_Stella.py", "regole_non_esprimibili": [], "titolo": "Stella (versione wizard)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["La scelta delle mosse la fa il look-ahead generico del wizard: le percentuali di vittoria possono differire dall'originale.", "Le 8 basi sono una zona a 8 pile, ognuna con un Asso (due per seme): una base per seme non basterebbe con due mazzi."]}, "builder_originale": null, "designer": [{"h": 356, "label": "Basi", "nome": "basi", "props": {"disposizione": "stella:3", "n": 8, "n_cols": 4, "n_rows": 3, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 274, "x": 12, "y": 12}, {"h": 143, "label": "Mazzetti", "nome": "mazzetti", "props": {"disposizione": "stella:1", "n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 110, "x": 93, "y": 118}, {"h": 248, "label": "Cornice", "nome": "cornice", "props": {"disposizione": "stella:2", "n": 8, "tipo_zona": "colonne"}, "tipo": "riga", "w": 192, "x": 53, "y": 65}, {"h": 42, "label": "Centro", "nome": "centro", "props": {"disposizione": "stella:0", "tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 134, "y": 168}], "distrib": [{"carte": 8, "coperte": "nessuna", "schema": "assi", "zona": "basi"}, {"carte": 12, "coperte": "tranne_ultima", "schema": "per_pila", "zona": "mazzetti"}], "fine": [{"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52: 8 Assi già sulle basi e 96 carte da distribuire.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 8 mazzetti da 12 carte (96 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n- Tallone: non applicabile.\n- Altre zone: 8 basi con gli Assi; 8 posti della cornice e centro, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto, la cima di ogni posto della cornice e la cima del centro.\n- Eliminazioni: non applicabile.\n- Basi: due per seme, dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: l'ultima di un mazzetto va sulla cornice, su una carta più alta di qualsiasi seme, oppure, se è un Fante, una Donna o un Re, al centro, su una figura uguale o più alta.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un posto vuoto della cornice va qualsiasi carta di un mazzetto; al centro vuoto una figura; i mazzetti non si riempiono.\n- Uso del tallone: non applicabile.\n- Giri del tallone: non applicabile.\n- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: cornice e centro danno carte solo alle basi.\n- Regole non applicate: non applicabile.", "doppio": true, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "n_mazzi": 1, "nome": "S_Stella_wiz", "risultato": "carte_in(mazzetti,cornice,centro)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "mazzetto_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "cornice", "effetto": "nessuno", "nome": "cornice_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "centro", "effetto": "nessuno", "nome": "centro_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "cornice", "condizione": "minore", "condizione2": "zona_vuota", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "mazzetto_cornice", "op": "o", "param": ""}, {"a": "cima(zona)", "a_zona": "centro", "condizione": "valori_elenco", "condizione2": "non_maggiore", "da": "ogni_pila(zona)", "da_zona": "mazzetti", "effetto": "nessuno", "nome": "mazzetto_centro", "op": "e", "param": "J,Q,K"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"disposizione": "stella:3", "etichetta": "Basi", "n": 8, "nome": "basi", "tipo": "griglia"}, {"disposizione": "stella:1", "etichetta": "Mazzetti", "n": 8, "nome": "mazzetti", "tipo": "colonne"}, {"disposizione": "stella:2", "etichetta": "Cornice", "n": 8, "nome": "cornice", "tipo": "colonne"}, {"disposizione": "stella:0", "etichetta": "Centro", "nome": "centro", "tipo": "pila"}]}
