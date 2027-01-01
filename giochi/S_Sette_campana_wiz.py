from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "S_Sette_campana_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 caselle, vuote.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 48 carte coperte.\n"
        "- Altre zone: 4 basi, ognuna con un Asso.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la prima carta del tallone; dopo l'uscita di un 7 anche la cima di ogni casella.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 4, dall'Asso al Re, di qualsiasi seme.\n"
        "- Spostamenti: una carta del tallone va su una base o su una casella qualsiasi.\n"
        "- Gruppi di carte: dopo l'uscita di un 7, tutta una casella si può mettere sopra un'altra.\n"
        "- Posti vuoti: in una casella vuota va una carta del tallone.\n"
        "- Uso del tallone: una carta alla volta, sulle basi o su una casella a scelta.\n"
        "- Giri del tallone: tre: finito il tallone le caselle si raccolgono due volte, senza mescolare, nell'ordine che si vuole.\n"
        "- Regole particolari: finché non esce un 7 dal tallone le carte delle caselle non si muovono.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: uscito il primo 7, la libertà di muovere vale per tutto il resto della partita; delle caselle si muove la cima, verso le basi, o il pacchetto intero, verso un'altra casella.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 3},
        {"chiave": "n_round", "etichetta": "Ribaltamenti del tallone", "tipo": "intero", "min": 0, "max": 99, "default": 2},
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
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi (Assi)",
                "n": 4,
                "disposizione": "figura:-0.60,-0.80,0;0.60,-0.80,0;-0.60,0.80,0;0.60,0.80,0",
                "sistemate": True
            },
            {
                "nome": "caselle",
                "tipo": "colonne",
                "etichetta": "Caselle (N, E, S, O)",
                "n": 4,
                "disposizione": "figura:0.00,-2.90,0,destra;2.10,0.00,0,basso;0.00,2.90,0,destra;-2.10,0.00,0,basso"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Sette_campana_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class SetteCampanaWiz:
    """Logica di una singola partita a S_Sette_campana_wiz."""

    def __init__(self, semi, valori, lookahead=2, n_round=2, mazzo_fisso=None):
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
        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.basi: list = [[] for _ in range(4)]  # 4 pile
        self.caselle: list = [[] for _ in range(4)]  # 4 pile
        self._giri_nuova_smazzata = 0  # ribaltamenti del pozzo o ridistribuzioni
        self._uscita_7 = 0  # ribaltamenti del pozzo o ridistribuzioni
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # basi: assi (4)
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
        # tallone: resto, coperte: tutte
        self.tallone.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo
        _pos = len(_carte)
        self._uscita_7 = self._uscita_7 or sum(_c[0] == '7' for _c in self.tallone) < sum(_c[0] == '7' for _c in self._mazzo_orig)

    def _build_snapshot(self, label: str = "") -> dict:
        """Snapshot nel formato zones/tableau/type per il replay.
        Ogni valore e una copia indipendente (deep copy) per il replay corretto.
        """
        return {
            "zones": {
                "tableau": {
                    "type": "s_sette_campana_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "caselle": [list(c) for c in getattr(self, "caselle", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA tallone_base         cima(zona)(tallone) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale  EFF nessuno
    # MOSSA casella_base         ogni_pila(zona)(caselle) -> ogni_pila(zona)(basi)  SE costruzione  PAR sale  EFF nessuno
    # MOSSA pacchetto_tra_caselle carta_e_sopra(zona)(caselle) -> ogni_pila(zona)(caselle)  SE sempre  EFF nessuno
    # MOSSA tallone_casella      cima(zona)(tallone) -> ogni_pila(zona)(caselle)  SE sempre  EFF nessuno
    # MOSSA nuova_smazzata       tutta(zona)(caselle) -> cima(zona)(tallone)  SE tallone_vuoto e nessuna_altra_mossa  PAR giri:2,ordine_libero:1  EFF capovolgi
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

    def _mosse_tallone_base(self, stato) -> list:
        """Mosse legali: tallone_base - cima(zona)(tallone) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('tallone_base', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_casella_base(self, stato) -> list:
        """Mosse legali: casella_base - ogni_pila(zona)(caselle) -> ogni_pila(zona)(basi) se costruzione"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.caselle) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and self._rango(_da_carta) - self._rango(_a_carta) == 1:
                    mosse.append(('casella_base', _i_da, _k, _i_a))
        return mosse

    def _applica_casella_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.caselle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _ammesse_casella_base(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._uscita_7:
            return []
        return mosse

    def _mosse_pacchetto_tra_caselle(self, stato) -> list:
        """Mosse legali: pacchetto_tra_caselle - carta_e_sopra(zona)(caselle) -> ogni_pila(zona)(caselle) se sempre"""
        mosse = []
        # Ogni carta scoperta si muove con tutte quelle che la coprono
        _sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.caselle)
                     for _j in range(0, len(_p))]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.caselle))
            for _i_a, _pila_a in _destinazioni:
                if _i_a == _i_da:
                    continue
                # Spostare un'intera pila su una pila vuota non cambia nulla
                if not _pila_a and _k == len(_pila_da):
                    continue
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('pacchetto_tra_caselle', _i_da, _k, _i_a))
        return mosse

    def _applica_pacchetto_tra_caselle(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.caselle[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.caselle[_i_a].extend(_carte)
        return stato

    def _ammesse_pacchetto_tra_caselle(self, mosse) -> list:
        """Vincoli della regola: quando e dove si può usare."""
        if not self._uscita_7:
            return []
        return [_m for _m in mosse
                if _m[2] == len(self.caselle[_m[1]])]

    def _mosse_tallone_casella(self, stato) -> list:
        """Mosse legali: tallone_casella - cima(zona)(tallone) -> ogni_pila(zona)(caselle) se sempre"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.caselle))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('tallone_casella', _i_da, _k, _i_a))
        return mosse

    def _applica_tallone_casella(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.caselle[_i_a].extend(_carte)
        return stato

    def _mosse_nuova_smazzata(self, stato) -> list:
        """Mosse legali: nuova_smazzata - tutte le carte di caselle -> cima(zona)(tallone)"""
        _carte = [_c for _p in self.caselle for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if ((not self.tallone) and (True)) and self._giri_nuova_smazzata < self.N_ROUND:
                mosse.append(('nuova_smazzata', None, len(_carte), _i_a))
        _piene = [_i for _i in range(len(self.caselle)) if self.caselle[_i]]
        if len(_piene) <= 4:
            _ordini = list(itertools.permutations(_piene))
        else:  # troppi ordini per provarli tutti: si comincia da una pila qualsiasi, nei due versi
            _ordini = [tuple(_v[_k:] + _v[:_k]) for _v in (_piene, _piene[::-1]) for _k in range(len(_v))]
        mosse = [('nuova_smazzata', _o, _m[2], _m[3]) for _m in mosse for _o in _ordini]
        return mosse

    def _applica_nuova_smazzata(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        # mossa[1] = l'ordine scelto per raccogliere le pile
        for _p in ([self.caselle[_i] for _i in mossa[1]] if mossa[1] else self.caselle):
            _carte += _p
            _p.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone.extend(_carte)
        self._giri_nuova_smazzata += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_tallone_base(stato)
        mosse += self._ammesse_casella_base(self._mosse_casella_base(stato))
        mosse += self._ammesse_pacchetto_tra_caselle(self._mosse_pacchetto_tra_caselle(stato))
        mosse += self._mosse_tallone_casella(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_nuova_smazzata(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'tallone_base':
            stato = self._applica_tallone_base(stato, mossa)
        elif tipo == 'casella_base':
            stato = self._applica_casella_base(stato, mossa)
        elif tipo == 'pacchetto_tra_caselle':
            stato = self._applica_pacchetto_tra_caselle(stato, mossa)
        elif tipo == 'tallone_casella':
            stato = self._applica_tallone_casella(stato, mossa)
        elif tipo == 'nuova_smazzata':
            stato = self._applica_nuova_smazzata(stato, mossa)
        self._uscita_7 = self._uscita_7 or sum(_c[0] == '7' for _c in self.tallone) < sum(_c[0] == '7' for _c in self._mazzo_orig)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'basi': [list(_p) for _p in self.basi],
            'caselle': [list(_p) for _p in self.caselle],
            '_giri_nuova_smazzata': self._giri_nuova_smazzata,
            '_uscita_7': self._uscita_7,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.basi = [list(_p) for _p in salvato['basi']]
        self.caselle = [list(_p) for _p in salvato['caselle']]
        self._giri_nuova_smazzata = salvato['_giri_nuova_smazzata']
        self._uscita_7 = salvato['_uscita_7']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(map(tuple, self.basi)), tuple(map(tuple, self.caselle)), self._uscita_7,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi) - self._assi_aggiunti)

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_rimaste."""
        return self._carte_rimaste()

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
    engine = GameEngine(game_class=SetteCampanaWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Sette_campana_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 251, 356
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.64), max(_sc, 0.0)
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

    # ── basi (griglia) ──
    _basi_x0 = margin_x + int((56 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(207 * _sc), int(356 * _sc)
    _basi_nc = 2   # pile per riga
    _basi_dx, _basi_dy = max(_basi_w // _basi_nc, CARD_W + 4), 0
    _basi_dr = max(_basi_h // 2, CARD_H + 4)   # passo tra le righe
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    _basi_cop = data.get("basi_coperte", [0] * len(_basi_lst))
    _fig_x0 = margin_x + int((159.5 - BB_X) * _sx) - int(0.0000 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-3.5667 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(-0.6, -0.8, 0.0), (0.6, -0.8, 0.0), (-0.6, 0.8, 0.0), (0.6, 0.8, 0.0)]):
        _pila = _basi_lst[_ci] if _ci < len(_basi_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _basi_cop[_ci] if isinstance(_basi_cop, list) and _ci < len(_basi_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })

    # ── caselle (colonne) ──
    _caselle_x0 = margin_x + int((56 - BB_X) * _sx)
    _caselle_y0 = margin_y + int((12 - BB_Y) * _sy)
    _caselle_w, _caselle_h = int(207 * _sc), int(356 * _sc)
    _caselle_dx, _caselle_dy = max(_caselle_w // 4, CARD_W + 4), 0
    _caselle_nc, _caselle_dr = 4, 0   # una sola fila
    caselle_raw = data.get("caselle", [])
    _caselle_lst = caselle_raw if isinstance(caselle_raw, list) else []
    _caselle_cop = data.get("caselle_coperte", [0] * len(_caselle_lst))
    _fig_x0 = margin_x + int((159.5 - BB_X) * _sx) - int(0.0000 * CARD_W)
    _fig_y0 = margin_y + int((12 - BB_Y) * _sy) - int(-3.5667 * CARD_W)
    for _ci, (_x, _y, _a) in enumerate([(0.0, -2.9, 0.0), (2.1, 0.0, 0.0), (0.0, 2.9, 0.0), (-2.1, 0.0, 0.0)]):
        _pila = _caselle_lst[_ci] if _ci < len(_caselle_lst) else []
        _pila = _pila if isinstance(_pila, list) else [_pila]
        _nc   = _caselle_cop[_ci] if isinstance(_caselle_cop, list) and _ci < len(_caselle_cop) else 0
        _top  = _pila[-1] if _pila else None
        _cor  = _a % 180 == 90
        nodi.append({
            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,
            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,
            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,
            "coricata":   _cor,
            "angolo":     0 if _a % 90 == 0 else _a,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_pila),
            "carte":      len(_pila),
        })
        _dx, _dy, _spazio = [(1, 0, 99), (0, 1, 2.93), (1, 0, 99), (0, 1, 2.93)][_ci]
        if _dx or _dy:          # centrate sul posto, senza coprire altre pile
            _primo, _salti = nodi.pop(), max(1, len(_pila) - 1)
            _passo = min(16, _spazio * CARD_W / _salti)
            if _dx:
                _passo = max(4, min(_passo, 2 * (_primo["x"] - margin_x - CARD_W - 8) / _salti))
            _meta = _passo * (len(_pila) - 1) / 2 if _pila else 0
            for _j, _c in enumerate(_pila or [None]):
                nodi.append(dict(_primo, carta="##" if _c is not None and _j < _nc else _c,
                                 x=_primo["x"] + int(_dx * (_passo * _j - _meta)),
                                 y=_primo["y"] + int(_dy * (_passo * _j - _meta)), carte=0))

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Uscito il primo 7, la libertà di muovere vale per tutto il resto della partita.", "Delle caselle si muove la cima, verso le basi, o il pacchetto intero, verso un'altra casella."], "avvisi": ["«costruzione» (mosse.condizione) è previsto ma il wizard non ne scrive il codice: resta DA COMPLETARE."], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 4 caselle, vuote.\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: 4 basi, ognuna con un Asso.\n\n3. Mosse ammesse\n- Carte giocabili: la prima carta del tallone; dopo l'uscita di un 7 anche la cima di ogni casella.\n- Eliminazioni: non applicabile.\n- Basi: 4, dall'Asso al Re, di qualsiasi seme.\n- Spostamenti: una carta del tallone va su una base o su una casella qualsiasi.\n- Gruppi di carte: dopo l'uscita di un 7, tutta una casella si può mettere sopra un'altra.\n- Posti vuoti: in una casella vuota va una carta del tallone.\n- Uso del tallone: una carta alla volta, sulle basi o su una casella a scelta.\n- Giri del tallone: tre: finito il tallone le caselle si raccolgono due volte, senza mescolare, nell'ordine che si vuole.\n- Regole particolari: finché non esce un 7 dal tallone le carte delle caselle non si muovono.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: uscito il primo 7, la libertà di muovere vale per tutto il resto della partita; delle caselle si muove la cima, verso le basi, o il pacchetto intero, verso un'altra casella.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 4 caselle, vuote.\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: 4 basi, ognuna con un Asso.\n\n3. Mosse ammesse\n- Carte giocabili: la prima carta del tallone; dopo l'uscita di un 7 anche la cima di ogni casella.\n- Eliminazioni: non applicabile.\n- Basi: 4, dall'Asso al Re, di qualsiasi seme.\n- Spostamenti: una carta del tallone va su una base o su una casella qualsiasi.\n- Gruppi di carte: dopo l'uscita di un 7, tutta una casella si può mettere sopra un'altra.\n- Posti vuoti: in una casella vuota va una carta del tallone.\n- Uso del tallone: una carta alla volta, sulle basi o su una casella a scelta.\n- Giri del tallone: tre: finito il tallone le caselle si raccolgono due volte, senza mescolare, nell'ordine che si vuole.\n- Regole particolari: finché non esce un 7 dal tallone le carte delle caselle non si muovono.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: uscito il primo 7, la libertà di muovere vale per tutto il resto della partita; delle caselle si muove la cima, verso le basi, o il pacchetto intero, verso un'altra casella.\n- Regole non applicate: non applicabile.", "fonte": "testo incollato a mano", "regole_non_esprimibili": [], "titolo": "Sette-campana (Quattro Cantoni)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Delle caselle si muove la cima, verso le basi, o il pacchetto intero, verso un'altra casella."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 356, "label": "Basi (Assi)", "nome": "basi", "props": {"disposizione": "figura:-0.60,-0.80,0;0.60,-0.80,0;-0.60,0.80,0;0.60,0.80,0", "n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 207, "x": 56, "y": 12}, {"h": 356, "label": "Caselle (N, E, S, O)", "nome": "caselle", "props": {"disposizione": "figura:0.00,-2.90,0,destra;2.10,0.00,0,basso;0.00,2.90,0,destra;-2.10,0.00,0,basso", "n": 4, "tipo_zona": "colonne"}, "tipo": "riga", "w": 207, "x": 56, "y": 12}], "distrib": [{"carte": 4, "coperte": "nessuna", "schema": "assi", "zona": "basi"}, {"carte": 48, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Ribaltamenti del tallone, da 0 a 99 (2).\n\n2. Preparazione del tavolo\n- Tavolo: 4 caselle, vuote.\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: 4 basi, ognuna con un Asso.\n\n3. Mosse ammesse\n- Carte giocabili: la prima carta del tallone; dopo l'uscita di un 7 anche la cima di ogni casella.\n- Eliminazioni: non applicabile.\n- Basi: 4, dall'Asso al Re, di qualsiasi seme.\n- Spostamenti: una carta del tallone va su una base o su una casella qualsiasi.\n- Gruppi di carte: dopo l'uscita di un 7, tutta una casella si può mettere sopra un'altra.\n- Posti vuoti: in una casella vuota va una carta del tallone.\n- Uso del tallone: una carta alla volta, sulle basi o su una casella a scelta.\n- Giri del tallone: tre: finito il tallone le caselle si raccolgono due volte, senza mescolare, nell'ordine che si vuole.\n- Regole particolari: finché non esce un 7 dal tallone le carte delle caselle non si muovono.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: uscito il primo 7, la libertà di muovere vale per tutto il resto della partita; delle caselle si muove la cima, verso le basi, o il pacchetto intero, verso un'altra casella.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "S_Sette_campana_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_base", "op": "", "param": "sale"}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "costruzione", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "caselle", "effetto": "nessuno", "nome": "casella_base", "op": "", "param": "sale | dopo_carta:7"}, {"a": "ogni_pila(zona)", "a_zona": "caselle", "condizione": "sempre", "condizione2": "sempre", "da": "carta_e_sopra(zona)", "da_zona": "caselle", "effetto": "nessuno", "nome": "pacchetto_tra_caselle", "op": "", "param": "| dopo_carta:7,intera"}, {"a": "ogni_pila(zona)", "a_zona": "caselle", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "tallone_casella", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "tallone", "condizione": "tallone_vuoto", "condizione2": "nessuna_altra_mossa", "da": "tutta(zona)", "da_zona": "caselle", "effetto": "capovolgi", "nome": "nuova_smazzata", "op": "e", "param": "giri:2,ordine_libero:1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"disposizione": "figura:-0.60,-0.80,0;0.60,-0.80,0;-0.60,0.80,0;0.60,0.80,0", "etichetta": "Basi (Assi)", "n": 4, "nome": "basi", "sistemate": true, "tipo": "griglia"}, {"disposizione": "figura:0.00,-2.90,0,destra;2.10,0.00,0,basso;0.00,2.90,0,destra;-2.10,0.00,0,basso", "etichetta": "Caselle (N, E, S, O)", "n": 4, "nome": "caselle", "tipo": "colonne"}]}
