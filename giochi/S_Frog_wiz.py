from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c']  # semi delle carte del mazzo
N_MAZZI = 8  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Frog_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 5 pile di scarto, vuote.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 91 carte coperte, una in meno per ogni Asso uscito nel formare la rana.\n"
        "- Altre zone: riserva di 13 carte, la rana; posto per la carta girata e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la cima della rana, la carta girata e la cima di ogni pila di scarto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n"
        "- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto e la rana danno carte solo alle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una pila di scarto vuota va la carta girata.\n"
        "- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: un Asso in cima alla rana o appena girato va subito sulle basi.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n"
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
                "nome": "pescata",
                "tipo": "pila",
                "etichetta": "Carta girata"
            },
            {
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi",
                "n": 8,
                "sistemate": True
            },
            {
                "nome": "rana",
                "tipo": "pila",
                "etichetta": "Rana (riserva)"
            },
            {
                "nome": "pozzi",
                "tipo": "colonne",
                "etichetta": "Pile di scarto",
                "n": 5
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Frog_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class FrogWiz:
    """Logica di una singola partita a S_Frog_wiz."""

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
        self.pescata: list = []  # pila singola
        self.basi: list = [[] for _ in range(8)]  # 8 pile
        self.rana: list = []  # pila singola
        self.pozzi: list = [[] for _ in range(5)]  # 5 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # rana: n_carte (13)
        while len(self.rana) < 13 and _pos < len(_carte):
            _c = _carte[_pos]
            _pos += 1
            if _c[0] == '1':
                next(_p for _p in self.basi if not _p).append(_c)  # non entra nella pila
            else:
                self.rana.append(_c)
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
                    "type": "s_frog_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pescata": list(getattr(self, "pescata", [])),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "rana": list(getattr(self, "rana", [])),
                        "pozzi": [list(c) for c in getattr(self, "pozzi", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA asso_rana            cima(zona)(rana) -> ogni_pila(zona)(basi)  SE asso_su_vuota  EFF obbligatoria
    # MOSSA asso_pescata         cima(zona)(pescata) -> ogni_pila(zona)(basi)  SE asso_su_vuota  EFF obbligatoria
    # MOSSA rana_base            cima(zona)(rana) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA scarto_base          ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pescata_base         cima(zona)(pescata) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA pescata_scarto       cima(zona)(pescata) -> ogni_pila(zona)(pozzi)  SE sempre  EFF nessuno
    # MOSSA gira                 cima(zona)(tallone) -> cima(zona)(pescata)  SE zona_vuota  EFF nessuno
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

    def _mosse_asso_rana(self, stato) -> list:
        """Mosse legali: asso_rana - cima(zona)(rana) -> ogni_pila(zona)(basi) se asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.rana, 1)] if self.rana else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == self.VALORI[0]:
                    mosse.append(('asso_rana', _i_da, _k, _i_a))
        return mosse

    def _applica_asso_rana(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.rana
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_asso_pescata(self, stato) -> list:
        """Mosse legali: asso_pescata - cima(zona)(pescata) -> ogni_pila(zona)(basi) se asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None and _da_carta[0] == self.VALORI[0]:
                    mosse.append(('asso_pescata', _i_da, _k, _i_a))
        return mosse

    def _applica_asso_pescata(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_rana_base(self, stato) -> list:
        """Mosse legali: rana_base - cima(zona)(rana) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.rana, 1)] if self.rana else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('rana_base', _i_da, _k, _i_a))
        return mosse

    def _applica_rana_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.rana
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_scarto_base(self, stato) -> list:
        """Mosse legali: scarto_base - ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('scarto_base', _i_da, _k, _i_a))
        return mosse

    def _applica_scarto_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_base(self, stato) -> list:
        """Mosse legali: pescata_base - cima(zona)(pescata) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('pescata_base', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_pescata_scarto(self, stato) -> list:
        """Mosse legali: pescata_scarto - cima(zona)(pescata) -> ogni_pila(zona)(pozzi) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pozzi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('pescata_scarto', _i_da, _k, _i_a))
        return mosse

    def _applica_pescata_scarto(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pozzi[_i_a].extend(_carte)
        return stato

    def _mosse_gira(self, stato) -> list:
        """Mosse legali: gira - cima(zona)(tallone) -> cima(zona)(pescata) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pescata)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('gira', _i_da, _k, _i_a))
        return mosse

    def _applica_gira(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pescata.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_asso_rana(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        _obbligate = self._mosse_asso_pescata(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_rana_base(stato)
        mosse += self._mosse_scarto_base(stato)
        mosse += self._mosse_pescata_base(stato)
        mosse += self._mosse_pescata_scarto(stato)
        mosse += self._mosse_gira(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'asso_rana':
            stato = self._applica_asso_rana(stato, mossa)
        elif tipo == 'asso_pescata':
            stato = self._applica_asso_pescata(stato, mossa)
        elif tipo == 'rana_base':
            stato = self._applica_rana_base(stato, mossa)
        elif tipo == 'scarto_base':
            stato = self._applica_scarto_base(stato, mossa)
        elif tipo == 'pescata_base':
            stato = self._applica_pescata_base(stato, mossa)
        elif tipo == 'pescata_scarto':
            stato = self._applica_pescata_scarto(stato, mossa)
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pescata': list(self.pescata),
            'basi': [list(_p) for _p in self.basi],
            'rana': list(self.rana),
            'pozzi': [list(_p) for _p in self.pozzi],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pescata = list(salvato['pescata'])
        self.basi = [list(_p) for _p in salvato['basi']]
        self.rana = list(salvato['rana'])
        self.pozzi = [list(_p) for _p in salvato['pozzi']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pescata), tuple(map(tuple, self.basi)), tuple(self.rana), tuple(map(tuple, self.pozzi)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi))

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pescata,rana,pozzi)."""
        return len(self.tallone) + len(self.pescata) + len(self.rana) + sum(len(_p) for _p in self.pozzi)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._carte_rimaste() == 0) and not (not mosse_totali) and mosse_totali:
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

    engine = GameEngine(game_class=FrogWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Frog_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 295, 355
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.76), max(_sc, 0.64)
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

    # ── pescata (pila) ──
    _pescata_x0 = margin_x + int((47 - BB_X) * _sx)
    _pescata_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pescata_w, _pescata_h = int(40 * _sc), int(78 * _sc)
    _pescata_dx, _pescata_dy = max(_pescata_w // 5, CARD_W + 4), 0
    _pescata_nc, _pescata_dr = 5, 0   # una sola fila
    pescata_raw = data.get("pescata", [])
    _pescata_lst = pescata_raw if isinstance(pescata_raw, list) else []
    _pescata_top = _pescata_lst[-1] if _pescata_lst else None
    nodi.append({
        "carta":      _pescata_top,
        "x":          _pescata_x0,
        "y":          _pescata_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pescata_top is None,
        "depth":      len(_pescata_lst),
        "carte":      len(_pescata_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((88 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(219 * _sc), int(78 * _sc)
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

    # ── rana (pila) ──
    _rana_x0 = margin_x + int((12 - BB_X) * _sx)
    _rana_y0 = margin_y + int((125 - BB_Y) * _sy)
    _rana_w, _rana_h = int(40 * _sc), int(78 * _sc)
    _rana_dx, _rana_dy = max(_rana_w // 5, CARD_W + 4), 0
    _rana_nc, _rana_dr = 5, 0   # una sola fila
    rana_raw = data.get("rana", [])
    _rana_lst = rana_raw if isinstance(rana_raw, list) else []
    _rana_top = _rana_lst[-1] if _rana_lst else None
    nodi.append({
        "carta":      _rana_top,
        "x":          _rana_x0,
        "y":          _rana_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _rana_top is None,
        "depth":      len(_rana_lst),
        "carte":      len(_rana_lst),   # numero di carte (opzione del tavolo)
    })

    # ── pozzi (colonne) ──
    _pozzi_x0 = margin_x + int((88 - BB_X) * _sx)
    _pozzi_y0 = margin_y + int((125 - BB_Y) * _sy)
    _pozzi_w, _pozzi_h = int(183 * _sc), int(242 * _sc)
    _pozzi_dx, _pozzi_dy = max(_pozzi_w // 5, CARD_W + 4), 0
    _pozzi_nc, _pozzi_dr = 5, 0   # una sola fila
    pozzi_raw = data.get("pozzi", [])
    _pozzi_lst = pozzi_raw if isinstance(pozzi_raw, list) else []
    _pozzi_cop = data.get("pozzi_coperte", [0] * len(_pozzi_lst))
    _pozzi_sot = data.get("pozzi_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(5):
        _col = _pozzi_lst[_ci] if _ci < len(_pozzi_lst) else []
        _nc  = _pozzi_cop[_ci] if _ci < len(_pozzi_cop) else 0
        _ns  = _pozzi_sot[_ci] if _ci < len(_pozzi_sot) else 0
        _x   = _pozzi_x0 + (_ci % _pozzi_nc) * _pozzi_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Le basi sono 8, una per ogni Asso dei due mazzi.", "Poiché i semi non contano, il mazzo è simulato come 8 serie di cuori.", "La carta girata dal tallone si sistema (su una base o su una pila di scarto) prima di girarne un'altra.", "Giocare sulle basi le carte diverse dagli Assi è facoltativo.", "Sconfitta: tallone finito e nessuna carta giocabile sulle basi (la pagina non la definisce).", "Se formando la Rana non esce nessun Asso non se ne toglie uno dal tallone: la prima base si apre quando ne esce uno."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile di scarto, vuote.\n- Carte coperte: nessuna.\n- Tallone: 91 carte coperte, una in meno per ogni Asso uscito nel formare la rana.\n- Altre zone: riserva di 13 carte, la rana; posto per la carta girata e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della rana, la carta girata e la cima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto e la rana danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila di scarto vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: un Asso in cima alla rana o appena girato va subito sulle basi.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile di scarto, vuote.\n- Carte coperte: nessuna.\n- Tallone: 91 carte coperte, una in meno per ogni Asso uscito nel formare la rana.\n- Altre zone: riserva di 13 carte, la rana; posto per la carta girata e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della rana, la carta girata e la cima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto e la rana danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila di scarto vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: un Asso in cima alla rana o appena girato va subito sulle basi.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Frog_%28patience%29", "regole_non_esprimibili": [], "titolo": "Frog (Il Rospo)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Giocare sulle basi le carte diverse dagli Assi è facoltativo.", "modifiche": [["q", "rana_base", "obbligatoria"], ["q", "scarto_base", "obbligatoria"], ["q", "pescata_base", "obbligatoria"]], "frasi": [["Giocare sulle basi le carte diverse dagli Assi è facoltativo.", "Risposta «No»: giocare sulle basi è obbligatorio."]]}], "note": ["Le basi sono 8, una per ogni Asso dei due mazzi.", "Poiché i semi non contano, il mazzo è simulato come 8 serie di cuori.", "Sconfitta: tallone finito e nessuna carta giocabile sulle basi (la pagina non la definisce)."]}, "builder_originale": null, "designer": [{"h": 78, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 78, "label": "Carta girata", "nome": "pescata", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 47, "y": 12}, {"h": 78, "label": "Basi", "nome": "basi", "props": {"n": 8, "tipo_zona": "griglia"}, "tipo": "riga", "w": 219, "x": 88, "y": 12}, {"h": 78, "label": "Rana (riserva)", "nome": "rana", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 12, "y": 125}, {"h": 242, "label": "Pile di scarto", "nome": "pozzi", "props": {"n": 5, "tipo_zona": "colonne"}, "tipo": "riga", "w": 183, "x": 88, "y": 125}], "distrib": [{"carte": 13, "coperte": "nessuna", "scelte": "1>basi", "schema": "n_carte", "zona": "rana"}, {"carte": 91, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 5 pile di scarto, vuote.\n- Carte coperte: nessuna.\n- Tallone: 91 carte coperte, una in meno per ogni Asso uscito nel formare la rana.\n- Altre zone: riserva di 13 carte, la rana; posto per la carta girata e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la cima della rana, la carta girata e la cima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 8 dall'Asso al Re, di qualsiasi seme; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto e la rana danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila di scarto vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: non applicabile.\n- Regole particolari: un Asso in cima alla rana o appena girato va subito sulle basi.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: i semi non contano, quindi il programma usa solo carte di cuori.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 8, "nome": "S_Frog_wiz", "risultato": "carte_in(tallone,pescata,rana,pozzi)", "semi": "c", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "asso_su_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "rana", "effetto": "obbligatoria", "nome": "asso_rana", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "asso_su_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "obbligatoria", "nome": "asso_pescata", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "rana", "effetto": "nessuno", "nome": "rana_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "scarto_base", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "pozzi", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "pescata_scarto", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "pescata", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta girata", "nome": "pescata", "tipo": "pila"}, {"etichetta": "Basi", "n": 8, "nome": "basi", "sistemate": true, "tipo": "griglia"}, {"etichetta": "Rana (riserva)", "nome": "rana", "tipo": "pila"}, {"etichetta": "Pile di scarto", "n": 5, "nome": "pozzi", "tipo": "colonne"}]}
