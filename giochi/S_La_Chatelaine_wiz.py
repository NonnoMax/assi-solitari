from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c']  # semi delle carte del mazzo
N_MAZZI = 8  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_La_Chatelaine_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 mazzetti da 12 carte (48 in tutto).\n"
        "- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n"
        "- Tallone: 48 carte coperte, che prima di cominciare vanno nelle pile di riserva.\n"
        "- Altre zone: 8 basi con gli Assi; 13 pile di riserva, una per valore, vuote.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: l'ultima di ogni mazzetto e di ogni pila di riserva.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in un mazzetto vuoto va qualsiasi carta, da un altro mazzetto o dalla riserva.\n"
        "- Uso del tallone: prima di cominciare, ogni carta va nella pila di riserva del suo valore.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: sui mazzetti non vuoti non si mette niente.\n"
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
                "nome": "riserve",
                "tipo": "cornice",
                "etichetta": "Riserve (Asso - Re)",
                "n": 13,
                "lati": "sinistra:5,alto:3,destra:5",
                "disposizione": "arco"
            },
            {
                "nome": "colonne",
                "tipo": "colonne",
                "etichetta": "Mazzetti",
                "n": 4
            },
            {
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 8
            },
            {
                "nome": "tallone",
                "tipo": "pila_coperta",
                "etichetta": "Carte da dividere"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_La_Chatelaine_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class LaChatelaineWiz:
    """Logica di una singola partita a S_La_Chatelaine_wiz."""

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
        self.riserve: list = [[] for _ in range(13)]  # 13 pile
        self.colonne: list = [[] for _ in range(4)]  # 4 pile
        self.colonne_coperte: list = [0] * len(self.colonne)  # quante carte coperte in fondo a ogni pila
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        self.tallone: list = []  # pila singola
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi: assi (1)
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
        # colonne: per_pila (12), coperte: tranne_ultima
        for _i in range(len(self.colonne)):
            self.colonne[_i].extend(_carte[_pos:_pos + 12])
            _pos += 12
        self.colonne_coperte = [max(len(_p) - 1, 0) for _p in self.colonne]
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
                    "type": "s_la_chatelaine_wiz",
                    "data": {
                        "riserve": [list(c) for c in getattr(self, "riserve", [])],
                        "colonne": [list(c) for c in getattr(self, "colonne", [])],
                        "colonne_coperte": list(self.colonne_coperte),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "tallone": list(getattr(self, "tallone", [])),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA dividi_riserve       cima(zona)(tallone) -> posto_della_carta(zona)(riserve)  SE sempre  EFF obbligatoria
    # MOSSA colonna_base         ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riserva_base         ogni_pila(zona)(riserve) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA riserva_colonna      ogni_pila(zona)(riserve) -> ogni_pila(zona)(colonne)  SE zona_vuota  EFF nessuno
    # MOSSA colonna_colonna      ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne)  SE zona_vuota  EFF nessuno
    # ── Fine partita ───────────────────────────────────────────
    # VITTORIA     se basi_complete(basi)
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

    def _mosse_dividi_riserve(self, stato) -> list:
        """Mosse legali: dividi_riserve - cima(zona)(tallone) -> posto_della_carta(zona)(riserve) se sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _posto = self._posto_della_carta(_da_carta, len(self.riserve))
            _destinazioni = [(_posto, self.riserve[_posto])] if _posto is not None else []
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('dividi_riserve', _i_da, _k, _i_a))
        return mosse

    def _applica_dividi_riserve(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.riserve[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_base(self, stato) -> list:
        """Mosse legali: colonna_base - ogni_pila(zona)(colonne) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p and len(_p) > self.colonne_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('colonna_base', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.colonne_coperte[_i_da] = min(self.colonne_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_riserva_base(self, stato) -> list:
        """Mosse legali: riserva_base - ogni_pila(zona)(riserve) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserve) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('riserva_base', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserve[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_riserva_colonna(self, stato) -> list:
        """Mosse legali: riserva_colonna - ogni_pila(zona)(riserve) -> ogni_pila(zona)(colonne) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.riserve) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('riserva_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_riserva_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.riserve[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        return stato

    def _mosse_colonna_colonna(self, stato) -> list:
        """Mosse legali: colonna_colonna - ogni_pila(zona)(colonne) -> ogni_pila(zona)(colonne) se zona_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.colonne) if _p and len(_p) > self.colonne_coperte[_i]]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.colonne))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('colonna_colonna', _i_da, _k, _i_a))
        return mosse

    def _applica_colonna_colonna(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.colonne[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.colonne[_i_a].extend(_carte)
        # Scopre la carta rimasta in cima, se era coperta
        self.colonne_coperte[_i_da] = min(self.colonne_coperte[_i_da], max(len(_pila_da) - 1, 0))
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_dividi_riserve(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_colonna_base(stato)
        mosse += self._mosse_riserva_base(stato)
        mosse += self._mosse_riserva_colonna(stato)
        mosse += self._mosse_colonna_colonna(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'dividi_riserve':
            stato = self._applica_dividi_riserve(stato, mossa)
        elif tipo == 'colonna_base':
            stato = self._applica_colonna_base(stato, mossa)
        elif tipo == 'riserva_base':
            stato = self._applica_riserva_base(stato, mossa)
        elif tipo == 'riserva_colonna':
            stato = self._applica_riserva_colonna(stato, mossa)
        elif tipo == 'colonna_colonna':
            stato = self._applica_colonna_colonna(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'riserve': [list(_p) for _p in self.riserve],
            'colonne': [list(_p) for _p in self.colonne],
            'basi': [list(_p) for _p in self.basi],
            'tallone': list(self.tallone),
            'colonne_coperte': list(self.colonne_coperte),
        }

    def _ripristina(self, salvato: dict):
        self.riserve = [list(_p) for _p in salvato['riserve']]
        self.colonne = [list(_p) for _p in salvato['colonne']]
        self.basi = [list(_p) for _p in salvato['basi']]
        self.tallone = list(salvato['tallone'])
        self.colonne_coperte = list(salvato['colonne_coperte'])

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(map(tuple, self.riserve)), tuple(map(tuple, self.colonne)), tuple(map(tuple, self.basi)), tuple(self.tallone), tuple(self.colonne_coperte),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi) - self._assi_aggiunti)

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(colonne,riserve,tallone)."""
        return sum(len(_p) for _p in self.colonne) + sum(len(_p) for _p in self.riserve) + len(self.tallone)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() == 0) and not (not mosse_totali) and mosse_totali:
            return None
        return 'vittoria' if self._risultato() == 0 else 'sconfitta'

    def _punteggio(self) -> int:
        """Valutazione della posizione per il look-ahead: più alta è meglio.
        Conta soprattutto le carte sistemate, poi le carte coperte.
        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""
        return -100 * self._risultato() - 10 * sum(self.colonne_coperte)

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
            if self._carte_rimaste() == 0:  # vittoria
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
        m = list(itertools.product(valori, SEMI_USATI)) * N_MAZZI
        random.shuffle(m)
        return m

    engine = GameEngine(game_class=LaChatelaineWiz, semi=SEMI_USATI, valori=valori)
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
    """Builder layout per S_La_Chatelaine_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 296, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 0.0), max(_sc, 0.35)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── riserve (cornice) ──
    _riserve_x0 = margin_x + int((12 - BB_X) * _sx)
    _riserve_y0 = margin_y + int((12 - BB_Y) * _sy)
    _riserve_w, _riserve_h = int(296 * _sc), int(270 * _sc)
    _riserve_dx, _riserve_dy = max(_riserve_w // 13, CARD_W + 4), 0
    _riserve_nc, _riserve_dr = 13, 0   # una sola fila
    riserve_raw = data.get("riserve", [])
    from core.geometria import arco_in_rettangolo as _arco
    _riserve_lst = riserve_raw if isinstance(riserve_raw, list) else []
    _riserve_cop = data.get("riserve_coperte", [0] * len(_riserve_lst))
    for _ci, (_x, _y) in enumerate(_arco(13, _riserve_x0, _riserve_y0, _riserve_w, _riserve_h,
                                         CARD_W, CARD_H)):
        _pila = _riserve_lst[_ci] if _ci < len(_riserve_lst) else []
        _nc   = _riserve_cop[_ci] if _ci < len(_riserve_cop) else 0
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

    # ── colonne (colonne) ──
    _colonne_x0 = margin_x + int((86 - BB_X) * _sx)
    _colonne_y0 = margin_y + int((90 - BB_Y) * _sy)
    _colonne_w, _colonne_h = int(148 * _sc), int(178 * _sc)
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

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((41 - BB_X) * _sx)
    _basi_y0 = margin_y + int((296 - BB_Y) * _sy)
    _basi_w, _basi_h = int(236 * _sc), int(71 * _sc)
    _basi_dx, _basi_dy = max(_basi_w // 8, CARD_W + 4), 0
    _basi_nc, _basi_dr = 8, 0   # una sola fila
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    for _ci in range(8):
        _col = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _basi_x0 + (_ci % _basi_nc) * _basi_dx,
            "y":          _basi_y0 + (_ci // _basi_nc) * _basi_dr + _ci * _basi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((296 - BB_Y) * _sy)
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina descrive La Chatelaine solo per differenza da Archway: riserve per valore, mosse e riempimento dei mazzetti vuoti sono presi dalle regole di Archway.", "I 4 mazzetti hanno 12 carte ciascuno, come le colonne di Archway; la pagina dice solo «four face-up piles».", "Dei mazzetti si può vedere e giocare solo la carta in cima: le carte sotto sono rappresentate come coperte, perché la pagina dice che il gioco non è a informazione completa.", "Le basi si costruiscono senza badare al seme, come dice la pagina; per questo la simulazione usa 8 serie di cuori.", "Un mazzetto vuoto accoglie una carta qualsiasi, presa da una riserva o dalla cima di un altro mazzetto; la pagina dice solo «any card».", "Le carte sulle basi non si riprendono e non si possono aggiungere carte alle riserve durante il gioco."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 mazzetti da 12 carte (48 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n- Tallone: 48 carte coperte, che prima di cominciare vanno nelle pile di riserva.\n- Altre zone: 8 basi con gli Assi; 13 pile di riserva, una per valore, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto e di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un mazzetto vuoto va qualsiasi carta, da un altro mazzetto o dalla riserva.\n- Uso del tallone: prima di cominciare, ogni carta va nella pila di riserva del suo valore.\n- Giri del tallone: non applicabile.\n- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: sui mazzetti non vuoti non si mette niente.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 mazzetti da 12 carte (48 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n- Tallone: 48 carte coperte, che prima di cominciare vanno nelle pile di riserva.\n- Altre zone: 8 basi con gli Assi; 13 pile di riserva, una per valore, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto e di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un mazzetto vuoto va qualsiasi carta, da un altro mazzetto o dalla riserva.\n- Uso del tallone: prima di cominciare, ogni carta va nella pila di riserva del suo valore.\n- Giri del tallone: non applicabile.\n- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: sui mazzetti non vuoti non si mette niente.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Archway_%28card_game%29", "regole_non_esprimibili": [], "titolo": "La Chatelaine (Lady of the Manor)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Un mazzetto vuoto accoglie una carta qualsiasi, presa da una riserva o dalla cima di un altro mazzetto; la pagina dice solo «any card».", "modifiche": [["m", "riserva_colonna", {"condizione": "re_su_vuota"}], ["m", "colonna_colonna", {"condizione": "re_su_vuota"}]], "frasi": [["Un mazzetto vuoto accoglie una carta qualsiasi, presa da una riserva o dalla cima di un altro mazzetto; la pagina dice solo «any card».", "Risposta «No»: un mazzetto vuoto accetta solo un Re."]]}, {"assunzione": "Dei mazzetti si può vedere e giocare solo la carta in cima: le carte sotto sono rappresentate come coperte, perché la pagina dice che il gioco non è a informazione completa.", "modifiche": [["d", "colonne", {"coperte": "nessuna"}]], "frasi": [["Dei mazzetti si può vedere e giocare solo la carta in cima: le carte sotto sono rappresentate come coperte, perché la pagina dice che il gioco non è a informazione completa.", "Risposta «No»: tutte le carte dei mazzetti sono scoperte."]]}, {"assunzione": "Le carte sulle basi non si riprendono e non si possono aggiungere carte alle riserve durante il gioco.", "modifiche": [["cp", "colonna_colonna", "colonna_colonna_riporta_basi", {"da": "ogni_pila(zona)", "da_zona": "basi", "effetto": "nessuno", "param": ""}]], "frasi": [["Le carte sulle basi non si riprendono e non si possono aggiungere carte alle riserve durante il gioco.", "Risposta «No»: le carte delle basi possono tornare sul tavolo."]]}]}, "builder_originale": null, "designer": [{"h": 270, "label": "Riserve (Asso - Re)", "nome": "riserve", "props": {"disposizione": "arco", "lati": "sinistra:5,alto:3,destra:5", "n": 13, "tipo_zona": "cornice"}, "tipo": "cornice", "w": 296, "x": 12, "y": 12}, {"h": 178, "label": "Mazzetti", "nome": "colonne", "props": {"n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 148, "x": 86, "y": 90}, {"h": 71, "label": "Basi", "nome": "basi", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 236, "x": 41, "y": 296}, {"h": 71, "label": "Carte da dividere", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 296}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi"}, {"carte": 12, "coperte": "tranne_ultima", "schema": "per_pila", "zona": "colonne"}, {"carte": 48, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 mazzetti da 12 carte (48 in tutto).\n- Carte coperte: tutte tranne l'ultima di ogni mazzetto.\n- Tallone: 48 carte coperte, che prima di cominciare vanno nelle pile di riserva.\n- Altre zone: 8 basi con gli Assi; 13 pile di riserva, una per valore, vuote.\n\n3. Mosse ammesse\n- Carte giocabili: l'ultima di ogni mazzetto e di ogni pila di riserva.\n- Eliminazioni: non applicabile.\n- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in un mazzetto vuoto va qualsiasi carta, da un altro mazzetto o dalla riserva.\n- Uso del tallone: prima di cominciare, ogni carta va nella pila di riserva del suo valore.\n- Giri del tallone: non applicabile.\n- Regole particolari: la carta coperta che resta in cima a un mazzetto si gira.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: sui mazzetti non vuoti non si mette niente.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 8, "nome": "S_La_Chatelaine_wiz", "risultato": "carte_in(colonne,riserve,tallone)", "semi": "c", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "posto_della_carta(zona)", "a_zona": "riserve", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "dividi_riserve", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserve", "effetto": "nessuno", "nome": "riserva_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "riserve", "effetto": "nessuno", "nome": "riserva_colonna", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "colonne", "condizione": "zona_vuota", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "colonne", "effetto": "nessuno", "nome": "colonna_colonna", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"disposizione": "arco", "etichetta": "Riserve (Asso - Re)", "lati": "sinistra:5,alto:3,destra:5", "n": 13, "nome": "riserve", "tipo": "cornice"}, {"etichetta": "Mazzetti", "n": 4, "nome": "colonne", "tipo": "colonne"}, {"etichetta": "Basi", "n": 8, "nome": "basi", "tipo": "griglia"}, {"etichetta": "Carte da dividere", "nome": "tallone", "tipo": "pila_coperta"}]}
