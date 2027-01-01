from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Puss_in_the_Corner_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 52, un mazzo.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: non applicabile.\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 4 pile di scarto, vuote.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 48 carte coperte.\n"
        "- Altre zone: 4 basi con gli Assi; posto per la carta girata, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta girata e la cima di ogni pila di scarto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: 4, due rosse e due nere, in salita per colore dall'Asso al Re; le carte non tornano indietro.\n"
        "- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: in una pila di scarto vuota va la carta girata.\n"
        "- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n"
        "- Giri del tallone: due: finite le mosse, le pile di scarto si raccolgono senza mescolare e tornano tallone una volta sola; nel secondo giro si usano 4 pile nuove.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutte le carte sono sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: conta solo il colore, quindi il programma usa carte di cuori per il rosso e di picche per il nero.\n"
        "- Regole non applicate: scegliere in che ordine raccogliere le pile di scarto."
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
                "nome": "pescata",
                "tipo": "pila",
                "etichetta": "Carta girata"
            },
            {
                "nome": "basi",
                "tipo": "griglia",
                "etichetta": "Basi (per colore)",
                "n": 4
            },
            {
                "nome": "pozzi",
                "tipo": "griglia",
                "etichetta": "Scarti (1° giro)",
                "n": 4
            },
            {
                "nome": "tallone2",
                "tipo": "pila_coperta",
                "etichetta": "Tallone (2° giro)"
            },
            {
                "nome": "pescata2",
                "tipo": "pila",
                "etichetta": "Carta girata (2° giro)"
            },
            {
                "nome": "pozzi2",
                "tipo": "griglia",
                "etichetta": "Scarti (2° giro)",
                "n": 4
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Puss_in_the_Corner_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class PussInTheCornerWiz:
    """Logica di una singola partita a S_Puss_in_the_Corner_wiz."""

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
        self.basi: list = [[] for _ in range(4)]  # 4 pile
        self.pozzi: list = [[] for _ in range(4)]  # 4 pile
        self.tallone2: list = []  # pila singola
        self.pescata2: list = []  # pila singola
        self.pozzi2: list = [[] for _ in range(4)]  # 4 pile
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
                    "type": "s_puss_in_the_corner_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "pescata": list(getattr(self, "pescata", [])),
                        "basi": [list(c) for c in getattr(self, "basi", [])],
                        "pozzi": [list(c) for c in getattr(self, "pozzi", [])],
                        "tallone2": list(getattr(self, "tallone2", [])),
                        "pescata2": list(getattr(self, "pescata2", [])),
                        "pozzi2": [list(c) for c in getattr(self, "pozzi2", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA scarti_base          ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA girata_base          cima(zona)(pescata) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA scarti2_base         ogni_pila(zona)(pozzi2) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA girata2_base         cima(zona)(pescata2) -> ogni_pila(zona)(basi)  SE stesso_seme_sale  EFF nessuno
    # MOSSA scarta               cima(zona)(pescata) -> ogni_pila(zona)(pozzi)  SE sempre  EFF nessuno
    # MOSSA gira                 cima(zona)(tallone) -> cima(zona)(pescata)  SE zona_vuota  EFF nessuno
    # MOSSA ridai                tutta(zona)(pozzi) -> cima(zona)(tallone2)  SE nessuna_altra_mossa  EFF capovolgi
    # MOSSA scarta2              cima(zona)(pescata2) -> ogni_pila(zona)(pozzi2)  SE sempre  EFF nessuno
    # MOSSA gira2                cima(zona)(tallone2) -> cima(zona)(pescata2)  SE zona_vuota  EFF nessuno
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

    def _mosse_scarti_base(self, stato) -> list:
        """Mosse legali: scarti_base - ogni_pila(zona)(pozzi) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('scarti_base', _i_da, _k, _i_a))
        return mosse

    def _applica_scarti_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_girata_base(self, stato) -> list:
        """Mosse legali: girata_base - cima(zona)(pescata) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('girata_base', _i_da, _k, _i_a))
        return mosse

    def _applica_girata_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_scarti2_base(self, stato) -> list:
        """Mosse legali: scarti2_base - ogni_pila(zona)(pozzi2) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.pozzi2) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('scarti2_base', _i_da, _k, _i_a))
        return mosse

    def _applica_scarti2_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pozzi2[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_girata2_base(self, stato) -> list:
        """Mosse legali: girata2_base - cima(zona)(pescata2) -> ogni_pila(zona)(basi) se stesso_seme_sale"""
        mosse = []
        _sorgenti = [(None, self.pescata2, 1)] if self.pescata2 else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.basi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1:
                    mosse.append(('girata2_base', _i_da, _k, _i_a))
        return mosse

    def _applica_girata2_base(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata2
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi[_i_a].extend(_carte)
        return stato

    def _mosse_scarta(self, stato) -> list:
        """Mosse legali: scarta - cima(zona)(pescata) -> ogni_pila(zona)(pozzi) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pescata, 1)] if self.pescata else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pozzi))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('scarta', _i_da, _k, _i_a))
        return mosse

    def _applica_scarta(self, stato, mossa):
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

    def _mosse_ridai(self, stato) -> list:
        """Mosse legali: ridai - tutte le carte di pozzi -> cima(zona)(tallone2)"""
        _carte = [_c for _p in self.pozzi for _c in _p]
        if not _carte:
            return []
        _pila_da = _carte
        _da_carta = _carte[-1]
        mosse = []
        _destinazioni = [(None, self.tallone2)]
        for _i_a, _pila_a in _destinazioni:
            _a_carta = _pila_a[-1] if _pila_a else None
            if True:
                mosse.append(('ridai', None, len(_carte), _i_a))
        return mosse

    def _applica_ridai(self, stato, mossa):
        _, _, _k, _i_a = mossa
        _carte = []
        for _p in self.pozzi:
            _carte += _p
            _p.clear()
        _carte.reverse()  # si capovolgono: la prima posata torna in cima
        self.tallone2.extend(_carte)
        return stato

    def _mosse_scarta2(self, stato) -> list:
        """Mosse legali: scarta2 - cima(zona)(pescata2) -> ogni_pila(zona)(pozzi2) se sempre"""
        mosse = []
        _sorgenti = [(None, self.pescata2, 1)] if self.pescata2 else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.pozzi2))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('scarta2', _i_da, _k, _i_a))
        return mosse

    def _applica_scarta2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.pescata2
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pozzi2[_i_a].extend(_carte)
        return stato

    def _mosse_gira2(self, stato) -> list:
        """Mosse legali: gira2 - cima(zona)(tallone2) -> cima(zona)(pescata2) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone2, 1)] if self.tallone2 else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(None, self.pescata2)]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if _a_carta is None:
                    mosse.append(('gira2', _i_da, _k, _i_a))
        return mosse

    def _applica_gira2(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.tallone2
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.pescata2.extend(_carte)
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_scarti_base(stato)
        mosse += self._mosse_girata_base(stato)
        mosse += self._mosse_scarti2_base(stato)
        mosse += self._mosse_girata2_base(stato)
        mosse += self._mosse_scarta(stato)
        mosse += self._mosse_gira(stato)
        if not mosse:  # solo se le regole precedenti non hanno mosse
            mosse += self._mosse_ridai(stato)
        mosse += self._mosse_scarta2(stato)
        mosse += self._mosse_gira2(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'scarti_base':
            stato = self._applica_scarti_base(stato, mossa)
        elif tipo == 'girata_base':
            stato = self._applica_girata_base(stato, mossa)
        elif tipo == 'scarti2_base':
            stato = self._applica_scarti2_base(stato, mossa)
        elif tipo == 'girata2_base':
            stato = self._applica_girata2_base(stato, mossa)
        elif tipo == 'scarta':
            stato = self._applica_scarta(stato, mossa)
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
        elif tipo == 'ridai':
            stato = self._applica_ridai(stato, mossa)
        elif tipo == 'scarta2':
            stato = self._applica_scarta2(stato, mossa)
        elif tipo == 'gira2':
            stato = self._applica_gira2(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'pescata': list(self.pescata),
            'basi': [list(_p) for _p in self.basi],
            'pozzi': [list(_p) for _p in self.pozzi],
            'tallone2': list(self.tallone2),
            'pescata2': list(self.pescata2),
            'pozzi2': [list(_p) for _p in self.pozzi2],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.pescata = list(salvato['pescata'])
        self.basi = [list(_p) for _p in salvato['basi']]
        self.pozzi = [list(_p) for _p in salvato['pozzi']]
        self.tallone2 = list(salvato['tallone2'])
        self.pescata2 = list(salvato['pescata2'])
        self.pozzi2 = [list(_p) for _p in salvato['pozzi2']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.pescata), tuple(map(tuple, self.basi)), tuple(map(tuple, self.pozzi)), tuple(self.tallone2), tuple(self.pescata2), tuple(map(tuple, self.pozzi2)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi) - self._assi_aggiunti)

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone,pescata,pozzi,tallone2,pescata2,pozzi2)."""
        return len(self.tallone) + len(self.pescata) + sum(len(_p) for _p in self.pozzi) + len(self.tallone2) + len(self.pescata2) + sum(len(_p) for _p in self.pozzi2)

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
        return len(self.tallone) + len(self.tallone2)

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

    engine = GameEngine(game_class=PussInTheCornerWiz, semi=SEMI_USATI, valori=valori)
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
    """Builder layout per S_Puss_in_the_Corner_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 306, 337
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.14), max(_sc, 0.7)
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

    # ── pescata (pila) ──
    _pescata_x0 = margin_x + int((50 - BB_X) * _sx)
    _pescata_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pescata_w, _pescata_h = int(40 * _sc), int(71 * _sc)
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
    _basi_x0 = margin_x + int((130 - BB_X) * _sx)
    _basi_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_w, _basi_h = int(65 * _sc), int(160 * _sc)
    _basi_nc = 2   # pile per riga
    _basi_dx, _basi_dy = max(_basi_w // _basi_nc, CARD_W + 4), 0
    _basi_dr = max(_basi_h // 2, CARD_H + 4)   # passo tra le righe
    basi_raw = data.get("basi", [])
    _basi_lst = basi_raw if isinstance(basi_raw, list) else []
    for _ci in range(4):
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

    # ── pozzi (griglia) ──
    _pozzi_x0 = margin_x + int((12 - BB_X) * _sx)
    _pozzi_y0 = margin_y + int((207 - BB_Y) * _sy)
    _pozzi_w, _pozzi_h = int(139 * _sc), int(142 * _sc)
    _pozzi_dx, _pozzi_dy = max(_pozzi_w // 4, CARD_W + 4), 0
    _pozzi_nc, _pozzi_dr = 4, 0   # una sola fila
    pozzi_raw = data.get("pozzi", [])
    _pozzi_lst = pozzi_raw if isinstance(pozzi_raw, list) else []
    for _ci in range(4):
        _col = _pozzi_lst[_ci] if _ci < len(_pozzi_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _pozzi_x0 + (_ci % _pozzi_nc) * _pozzi_dx,
            "y":          _pozzi_y0 + (_ci // _pozzi_nc) * _pozzi_dr + _ci * _pozzi_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    # ── tallone2 (pila_coperta) ──
    _tallone2_x0 = margin_x + int((239 - BB_X) * _sx)
    _tallone2_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone2_w, _tallone2_h = int(40 * _sc), int(71 * _sc)
    _tallone2_dx, _tallone2_dy = max(_tallone2_w // 5, CARD_W + 4), 0
    _tallone2_nc, _tallone2_dr = 5, 0   # una sola fila
    tallone2_raw = data.get("tallone2", [])
    _tallone2_lst = tallone2_raw if isinstance(tallone2_raw, list) else []
    _tallone2_top = _tallone2_lst[-1] if _tallone2_lst else None
    nodi.append({
        "carta":      "##" if _tallone2_lst else None,
        "x":          _tallone2_x0,
        "y":          _tallone2_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _tallone2_top is None,
        "depth":      len(_tallone2_lst),
        "carte":      len(_tallone2_lst),   # numero di carte (opzione del tavolo)
    })

    # ── pescata2 (pila) ──
    _pescata2_x0 = margin_x + int((278 - BB_X) * _sx)
    _pescata2_y0 = margin_y + int((12 - BB_Y) * _sy)
    _pescata2_w, _pescata2_h = int(40 * _sc), int(71 * _sc)
    _pescata2_dx, _pescata2_dy = max(_pescata2_w // 5, CARD_W + 4), 0
    _pescata2_nc, _pescata2_dr = 5, 0   # una sola fila
    pescata2_raw = data.get("pescata2", [])
    _pescata2_lst = pescata2_raw if isinstance(pescata2_raw, list) else []
    _pescata2_top = _pescata2_lst[-1] if _pescata2_lst else None
    nodi.append({
        "carta":      _pescata2_top,
        "x":          _pescata2_x0,
        "y":          _pescata2_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _pescata2_top is None,
        "depth":      len(_pescata2_lst),
        "carte":      len(_pescata2_lst),   # numero di carte (opzione del tavolo)
    })

    # ── pozzi2 (griglia) ──
    _pozzi2_x0 = margin_x + int((168 - BB_X) * _sx)
    _pozzi2_y0 = margin_y + int((207 - BB_Y) * _sy)
    _pozzi2_w, _pozzi2_h = int(139 * _sc), int(142 * _sc)
    _pozzi2_dx, _pozzi2_dy = max(_pozzi2_w // 4, CARD_W + 4), 0
    _pozzi2_nc, _pozzi2_dr = 4, 0   # una sola fila
    pozzi2_raw = data.get("pozzi2", [])
    _pozzi2_lst = pozzi2_raw if isinstance(pozzi2_raw, list) else []
    for _ci in range(4):
        _col = _pozzi2_lst[_ci] if _ci < len(_pozzi2_lst) else []
        _top = _col[-1] if _col else None
        nodi.append({
            "carta":      _top,
            "x":          _pozzi2_x0 + (_ci % _pozzi2_nc) * _pozzi2_dx,
            "y":          _pozzi2_y0 + (_ci // _pozzi2_nc) * _pozzi2_dr + _ci * _pozzi2_dy,
            "visibile":   True,
            "cliccabile": _top is not None,
            "vuoto":      _top is None,
            "depth":      len(_col),
            "carte":      len(_col),
        })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Il colore è reso con il seme: cuori e quadri diventano due serie di cuori, fiori e picche due serie di picche. Le mosse possibili non cambiano.", "Le basi sono una zona a 4 pile e non basi per seme, perché ci sono due basi per ciascun colore.", "La carta girata sta in un posto a parte finché non va su una base o su una pila degli scarti. Prima di sistemarla non se ne gira un'altra.", "La carta girata può andare sugli scarti anche se potrebbe andare su una base: la pagina dice che le carte «possono» essere giocate sulle basi.", "La ridistribuzione è possibile solo quando il tallone è finito e non ci sono carte da portare sulle basi.", "La pagina permette di raccogliere le 4 pile in qualsiasi ordine. Qui l'ordine è fisso: si uniscono dalla prima alla quarta e si capovolgono, senza mescolare.", "L'unica ridistribuzione è resa con un secondo tallone e 4 nuove pile degli scarti, che al tavolo sarebbero le stesse 4 pile di prima.", "Il nuovo tallone si gioca con le stesse regole del primo, con le pile degli scarti inizialmente vuote.", "Le pile degli scarti sono disegnate sotto le basi e non in diagonale ai loro angoli: è solo una differenza grafica."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di scarto, vuote.\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: 4 basi con gli Assi; posto per la carta girata, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e la cima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 4, due rosse e due nere, in salita per colore dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila di scarto vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: due: finite le mosse, le pile di scarto si raccolgono senza mescolare e tornano tallone una volta sola; nel secondo giro si usano 4 pile nuove.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: conta solo il colore, quindi il programma usa carte di cuori per il rosso e di picche per il nero.\n- Regole non applicate: scegliere in che ordine raccogliere le pile di scarto.", "descrizione": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di scarto, vuote.\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: 4 basi con gli Assi; posto per la carta girata, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e la cima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 4, due rosse e due nere, in salita per colore dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila di scarto vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: due: finite le mosse, le pile di scarto si raccolgono senza mescolare e tornano tallone una volta sola; nel secondo giro si usano 4 pile nuove.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: conta solo il colore, quindi il programma usa carte di cuori per il rosso e di picche per il nero.\n- Regole non applicate: scegliere in che ordine raccogliere le pile di scarto.", "fonte": "https://en.wikipedia.org/wiki/Puss_in_the_Corner", "regole_non_esprimibili": ["La scelta dell'ordine in cui raccogliere le 4 pile degli scarti prima della ridistribuzione."], "titolo": "Puss in the Corner (Gatto nell'angolo)", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "La carta girata può andare sugli scarti anche se potrebbe andare su una base: la pagina dice che le carte «possono» essere giocate sulle basi.", "modifiche": [["q", "scarta", "ripiego"], ["q", "scarta2", "ripiego"]], "frasi": [["La carta girata può andare sugli scarti anche se potrebbe andare su una base: la pagina dice che le carte «possono» essere giocate sulle basi.", "Risposta «No»: una carta che può salire sulle basi non si scarta."]]}], "note": ["Il colore è reso con il seme: cuori e quadri diventano due serie di cuori, fiori e picche due serie di picche. Le mosse possibili non cambiano.", "Il nuovo tallone si gioca con le stesse regole del primo, con le pile degli scarti inizialmente vuote.", "L'unica ridistribuzione è resa con un secondo tallone e 4 nuove pile degli scarti, che al tavolo sarebbero le stesse 4 pile di prima.", "Le basi sono una zona a 4 pile e non basi per seme, perché ci sono due basi per ciascun colore.", "Le pile degli scarti sono disegnate sotto le basi e non in diagonale ai loro angoli: è solo una differenza grafica."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Carta girata", "nome": "pescata", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 50, "y": 12}, {"h": 160, "label": "Basi (per colore)", "nome": "basi", "props": {"n": 4, "n_cols": 2, "n_rows": 2, "tipo_zona": "griglia"}, "tipo": "griglia", "w": 65, "x": 130, "y": 12}, {"h": 142, "label": "Scarti (1° giro)", "nome": "pozzi", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 139, "x": 12, "y": 207}, {"h": 71, "label": "Tallone (2° giro)", "nome": "tallone2", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 239, "y": 12}, {"h": 71, "label": "Carta girata (2° giro)", "nome": "pescata2", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 278, "y": 12}, {"h": 142, "label": "Scarti (2° giro)", "nome": "pozzi2", "props": {"n": 4, "tipo_zona": "griglia"}, "tipo": "riga", "w": 139, "x": 168, "y": 207}, {"h": 28, "label": "Raccogli gli scarti", "nome": "pulsante_ridai", "props": {"azione": "ridai"}, "tipo": "pulsante", "w": 53, "x": 239, "y": 101}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "assi", "zona": "basi"}, {"carte": 48, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "basi_complete", "zona": "basi"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 52, un mazzo.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: non applicabile.\n\n2. Preparazione del tavolo\n- Tavolo: 4 pile di scarto, vuote.\n- Carte coperte: nessuna.\n- Tallone: 48 carte coperte.\n- Altre zone: 4 basi con gli Assi; posto per la carta girata, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e la cima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: 4, due rosse e due nere, in salita per colore dall'Asso al Re; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: in una pila di scarto vuota va la carta girata.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: due: finite le mosse, le pile di scarto si raccolgono senza mescolare e tornano tallone una volta sola; nel secondo giro si usano 4 pile nuove.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutte le carte sono sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: conta solo il colore, quindi il programma usa carte di cuori per il rosso e di picche per il nero.\n- Regole non applicate: scegliere in che ordine raccogliere le pile di scarto.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Puss_in_the_Corner_wiz", "risultato": "carte_in(tallone,pescata,pozzi,tallone2,pescata2,pozzi2)", "semi": "cp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pozzi", "effetto": "nessuno", "nome": "scarti_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "girata_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "ogni_pila(zona)", "da_zona": "pozzi2", "effetto": "nessuno", "nome": "scarti2_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "basi", "condizione": "stesso_seme_sale", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata2", "effetto": "nessuno", "nome": "girata2_base", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "pozzi", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata", "effetto": "nessuno", "nome": "scarta", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "pescata", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "tallone2", "condizione": "nessuna_altra_mossa", "condizione2": "sempre", "da": "tutta(zona)", "da_zona": "pozzi", "effetto": "capovolgi", "nome": "ridai", "op": "", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "pozzi2", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "pescata2", "effetto": "nessuno", "nome": "scarta2", "op": "", "param": ""}, {"a": "cima(zona)", "a_zona": "pescata2", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone2", "effetto": "nessuno", "nome": "gira2", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 3, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta girata", "nome": "pescata", "tipo": "pila"}, {"etichetta": "Basi (per colore)", "n": 4, "nome": "basi", "tipo": "griglia"}, {"etichetta": "Scarti (1° giro)", "n": 4, "nome": "pozzi", "tipo": "griglia"}, {"etichetta": "Tallone (2° giro)", "nome": "tallone2", "tipo": "pila_coperta"}, {"etichetta": "Carta girata (2° giro)", "nome": "pescata2", "tipo": "pila"}, {"etichetta": "Scarti (2° giro)", "n": 4, "nome": "pozzi2", "tipo": "griglia"}]}
