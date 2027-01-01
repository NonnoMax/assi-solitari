from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI52

import copy
import itertools
import random
SEMI_USATI = ['c', 'q', 'f', 'p']  # semi delle carte del mazzo
N_MAZZI = 2  # copie del mazzo mescolate insieme

GIOCO_INFO = {
    "nome": "S_Colorado_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 104, due mazzi da 52.\n"
        "- Ordine dei valori: dall'Asso (basso) al Re.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: 20 pile di scarto da una carta (20 in tutto), in due file da 10.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 84 carte coperte.\n"
        "- Altre zone: posto per la carta girata e 8 basi, vuoti.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta girata e l'ultima di ogni pila di scarto.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n"
        "- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: una pila vuota si riempie subito dal tallone, finché ce n'è.\n"
        "- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: le 104 carte sono tutte sulle basi.\n"
        "- Sconfitta: nessuna mossa porta più a una situazione nuova.\n"
        "- Risultato: carte non arrivate sulle basi (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: portare una carta sulle basi non è obbligatorio.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max", "tipo": "intero", "min": 1, "max": 8, "default": 2},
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
                "nome": "mano",
                "tipo": "pila",
                "etichetta": "Carta girata"
            },
            {
                "nome": "basi_su",
                "tipo": "basi_seme",
                "etichetta": "Basi crescenti (da Asso)"
            },
            {
                "nome": "basi_giu",
                "tipo": "basi_seme",
                "etichetta": "Basi decrescenti (da Re)"
            },
            {
                "nome": "scarti_tavolo",
                "tipo": "colonne",
                "etichetta": "Pile di scarto",
                "n": 20
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/S_Colorado_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class ColoradoWiz:
    """Logica di una singola partita a S_Colorado_wiz."""

    def __init__(self, semi, valori, lookahead=2, carte_pescate=1, mazzo_fisso=None):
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
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.mano: list = []  # pila singola
        self.basi_su: dict = {s: [] for s in semi}  # basi per seme
        self.basi_giu: dict = {s: [] for s in semi}  # basi per seme
        self.scarti_tavolo: list = [[] for _ in range(20)]  # 20 pile
        # ── Distribuzione iniziale ──
        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.
        # Le carte date una alla volta su una pila finiscono una sopra l'altra.
        _carte = list(m)
        _pos = 0
        # scarti_tavolo: per_pila (1)
        for _i in range(len(self.scarti_tavolo)):
            self.scarti_tavolo[_i].extend(_carte[_pos:_pos + 1])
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
                    "type": "s_colorado_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "mano": list(getattr(self, "mano", [])),
                        "basi_su": {s: list(v) for s, v in getattr(self, "basi_su", {}).items()},
                        "basi_giu": {s: list(v) for s, v in getattr(self, "basi_giu", {}).items()},
                        "scarti_tavolo": [list(c) for c in getattr(self, "scarti_tavolo", [])],
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA riempi_vuoto         cima(zona)(tallone) -> ogni_pila(zona)(scarti_tavolo)  SE zona_vuota  EFF obbligatoria
    # MOSSA pila_base_su         ogni_pila(zona)(scarti_tavolo) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA pila_base_giu        ogni_pila(zona)(scarti_tavolo) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA girata_base_su       cima(zona)(mano) -> base_del_seme(zona)(basi_su)  SE stesso_seme_sale o asso_su_vuota  EFF nessuno
    # MOSSA girata_base_giu      cima(zona)(mano) -> base_del_seme(zona)(basi_giu)  SE scende_stesso_seme o re_su_vuota  EFF nessuno
    # MOSSA colloca              cima(zona)(mano) -> ogni_pila(zona)(scarti_tavolo)  SE sempre  EFF nessuno
    # MOSSA gira                 tallone(tallone) -> pozzo(mano)  SE zona_vuota  PAR 1  EFF nessuno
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

    def _mosse_riempi_vuoto(self, stato) -> list:
        """Mosse legali: riempi_vuoto - cima(zona)(tallone) -> ogni_pila(zona)(scarti_tavolo) se zona_vuota"""
        mosse = []
        _sorgenti = [(None, self.tallone, 1)] if self.tallone else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.scarti_tavolo))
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
        self.scarti_tavolo[_i_a].extend(_carte)
        return stato

    def _mosse_pila_base_su(self, stato) -> list:
        """Mosse legali: pila_base_su - ogni_pila(zona)(scarti_tavolo) -> base_del_seme(zona)(basi_su) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.scarti_tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('pila_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_pila_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.scarti_tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_pila_base_giu(self, stato) -> list:
        """Mosse legali: pila_base_giu - ogni_pila(zona)(scarti_tavolo) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.scarti_tavolo) if _p]
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('pila_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_pila_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.scarti_tavolo[_i_da]
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_girata_base_su(self, stato) -> list:
        """Mosse legali: girata_base_su - cima(zona)(mano) -> base_del_seme(zona)(basi_su) se stesso_seme_sale o asso_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_su[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) + 1) or (_a_carta is None and _da_carta[0] == self.VALORI[0]):
                    mosse.append(('girata_base_su', _i_da, _k, _i_a))
        return mosse

    def _applica_girata_base_su(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_su[_i_a].extend(_carte)
        return stato

    def _mosse_girata_base_giu(self, stato) -> list:
        """Mosse legali: girata_base_giu - cima(zona)(mano) -> base_del_seme(zona)(basi_giu) se scende_stesso_seme o re_su_vuota"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = [(_da_carta[1], self.basi_giu[_da_carta[1]])]
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if (_a_carta is not None and _da_carta[1] == _a_carta[1] and self._rango(_da_carta) == self._rango(_a_carta) - 1) or (_a_carta is None and _da_carta[0] == self.VALORI[-1]):
                    mosse.append(('girata_base_giu', _i_da, _k, _i_a))
        return mosse

    def _applica_girata_base_giu(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.basi_giu[_i_a].extend(_carte)
        return stato

    def _mosse_colloca(self, stato) -> list:
        """Mosse legali: colloca - cima(zona)(mano) -> ogni_pila(zona)(scarti_tavolo) se sempre"""
        mosse = []
        _sorgenti = [(None, self.mano, 1)] if self.mano else []
        for _i_da, _pila_da, _k in _sorgenti:
            _da_carta = _pila_da[-_k]
            _destinazioni = list(enumerate(self.scarti_tavolo))
            for _i_a, _pila_a in _destinazioni:
                _a_carta = _pila_a[-1] if _pila_a else None
                if True:
                    mosse.append(('colloca', _i_da, _k, _i_a))
        return mosse

    def _applica_colloca(self, stato, mossa):
        _, _i_da, _k, _i_a = mossa
        _pila_da = self.mano
        _carte = _pila_da[-_k:]
        del _pila_da[-_k:]
        self.scarti_tavolo[_i_a].extend(_carte)
        return stato

    def _mosse_gira(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a mano; ribalta mano quando tallone è vuoto."""
        if self.tallone and not self.mano:
            return [('gira', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_gira(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.mano.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.mano[::-1]
            self.mano.clear()
            self._giri_gira += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        _obbligate = self._mosse_riempi_vuoto(stato)
        if _obbligate:  # mossa obbligatoria: se si può, è l'unica
            return _obbligate
        mosse += self._mosse_pila_base_su(stato)
        mosse += self._mosse_pila_base_giu(stato)
        mosse += self._mosse_girata_base_su(stato)
        mosse += self._mosse_girata_base_giu(stato)
        mosse += self._mosse_colloca(stato)
        mosse += self._mosse_gira(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'riempi_vuoto':
            stato = self._applica_riempi_vuoto(stato, mossa)
        elif tipo == 'pila_base_su':
            stato = self._applica_pila_base_su(stato, mossa)
        elif tipo == 'pila_base_giu':
            stato = self._applica_pila_base_giu(stato, mossa)
        elif tipo == 'girata_base_su':
            stato = self._applica_girata_base_su(stato, mossa)
        elif tipo == 'girata_base_giu':
            stato = self._applica_girata_base_giu(stato, mossa)
        elif tipo == 'colloca':
            stato = self._applica_colloca(stato, mossa)
        elif tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'mano': list(self.mano),
            'basi_su': {_s: list(_p) for _s, _p in self.basi_su.items()},
            'basi_giu': {_s: list(_p) for _s, _p in self.basi_giu.items()},
            'scarti_tavolo': [list(_p) for _p in self.scarti_tavolo],
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.mano = list(salvato['mano'])
        self.basi_su = {_s: list(_p) for _s, _p in salvato['basi_su'].items()}
        self.basi_giu = {_s: list(_p) for _s, _p in salvato['basi_giu'].items()}
        self.scarti_tavolo = [list(_p) for _p in salvato['scarti_tavolo']]

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.mano), tuple(tuple(_p) for _p in self.basi_su.values()), tuple(tuple(_p) for _p in self.basi_giu.values()), tuple(map(tuple, self.scarti_tavolo)),)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return len(self._mazzo_orig) - (sum(len(p) for p in self.basi_su.values()) + sum(len(p) for p in self.basi_giu.values()))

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

    engine = GameEngine(game_class=ColoradoWiz, semi=SEMI, valori=valori)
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
    """Builder layout per S_Colorado_wiz (le zone sono nelle posizioni del Designer tavolo)."""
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
    _sx, _sy = max(_sc, 1.84), max(_sc, 0.89)
    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate

    # ── tallone (pila_coperta) ──
    _tallone_x0 = margin_x + int((12 - BB_X) * _sx)
    _tallone_y0 = margin_y + int((12 - BB_Y) * _sy)
    _tallone_w, _tallone_h = int(40 * _sc), int(64 * _sc)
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

    # ── mano (pila) ──
    _mano_x0 = margin_x + int((38 - BB_X) * _sx)
    _mano_y0 = margin_y + int((12 - BB_Y) * _sy)
    _mano_w, _mano_h = int(40 * _sc), int(64 * _sc)
    _mano_dx, _mano_dy = max(_mano_w // 5, CARD_W + 4), 0
    _mano_nc, _mano_dr = 5, 0   # una sola fila
    mano_raw = data.get("mano", [])
    _mano_lst = mano_raw if isinstance(mano_raw, list) else []
    _mano_top = _mano_lst[-1] if _mano_lst else None
    nodi.append({
        "carta":      _mano_top,
        "x":          _mano_x0,
        "y":          _mano_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _mano_top is None,
        "depth":      len(_mano_lst),
        "carte":      len(_mano_lst),   # numero di carte (opzione del tavolo)
    })

    # ── basi_su (basi_seme) ──
    _basi_su_x0 = margin_x + int((71 - BB_X) * _sx)
    _basi_su_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_su_w, _basi_su_h = int(112 * _sc), int(64 * _sc)
    _basi_su_dx, _basi_su_dy = max(_basi_su_w // 4, CARD_W + 4), 0
    _basi_su_nc, _basi_su_dr = 4, 0   # una sola fila
    basi_su_raw = data.get("basi_su", {})
    _semi_ord_basi_su = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_su):
        _p = basi_su_raw.get(_s, []) if isinstance(basi_su_raw, dict) \
            else (basi_su_raw[_i] if _i < len(basi_su_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_su_x0 + (_i % _basi_su_nc) * _basi_su_dx,
            "y":          _basi_su_y0 + (_i // _basi_su_nc) * _basi_su_dr + _i * _basi_su_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── basi_giu (basi_seme) ──
    _basi_giu_x0 = margin_x + int((195 - BB_X) * _sx)
    _basi_giu_y0 = margin_y + int((12 - BB_Y) * _sy)
    _basi_giu_w, _basi_giu_h = int(112 * _sc), int(64 * _sc)
    _basi_giu_dx, _basi_giu_dy = max(_basi_giu_w // 4, CARD_W + 4), 0
    _basi_giu_nc, _basi_giu_dr = 4, 0   # una sola fila
    basi_giu_raw = data.get("basi_giu", {})
    _semi_ord_basi_giu = ["c", "q", "f", "p"]
    for _i, _s in enumerate(_semi_ord_basi_giu):
        _p = basi_giu_raw.get(_s, []) if isinstance(basi_giu_raw, dict) \
            else (basi_giu_raw[_i] if _i < len(basi_giu_raw) else [])
        _c = _p[-1] if _p else None
        nodi.append({
            "carta":      _c,
            "x":          _basi_giu_x0 + (_i % _basi_giu_nc) * _basi_giu_dx,
            "y":          _basi_giu_y0 + (_i // _basi_giu_nc) * _basi_giu_dr + _i * _basi_giu_dy,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      _c is None,
            "depth":      len(_p),
            "carte":      len(_p),
        })

    # ── scarti_tavolo (colonne) ──
    _scarti_tavolo_x0 = margin_x + int((12 - BB_X) * _sx)
    _scarti_tavolo_y0 = margin_y + int((93 - BB_Y) * _sy)
    _scarti_tavolo_w, _scarti_tavolo_h = int(296 * _sc), int(274 * _sc)
    _scarti_tavolo_dx, _scarti_tavolo_dy = max(_scarti_tavolo_w // 20, CARD_W + 4), 0
    _scarti_tavolo_nc, _scarti_tavolo_dr = 20, 0   # una sola fila
    scarti_tavolo_raw = data.get("scarti_tavolo", [])
    _scarti_tavolo_lst = scarti_tavolo_raw if isinstance(scarti_tavolo_raw, list) else []
    _scarti_tavolo_cop = data.get("scarti_tavolo_coperte", [0] * len(_scarti_tavolo_lst))
    _scarti_tavolo_sot = data.get("scarti_tavolo_scoperte_sotto", [])   # scoperte posate sotto le coperte
    for _ci in range(20):
        _col = _scarti_tavolo_lst[_ci] if _ci < len(_scarti_tavolo_lst) else []
        _nc  = _scarti_tavolo_cop[_ci] if _ci < len(_scarti_tavolo_cop) else 0
        _ns  = _scarti_tavolo_sot[_ci] if _ci < len(_scarti_tavolo_sot) else 0
        _x   = _scarti_tavolo_x0 + (_ci % _scarti_tavolo_nc) * _scarti_tavolo_dx
        if not _col:
            nodi.append({"carta": None, "x": _x, "y": _scarti_tavolo_y0 + (_ci // _scarti_tavolo_nc) * _scarti_tavolo_dr, "visibile": True,
                         "cliccabile": False, "vuoto": True, "depth": 0})
        _y = _scarti_tavolo_y0 + (_ci // _scarti_tavolo_nc) * _scarti_tavolo_dr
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
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["La pagina dice che una pila vuota si riempie con una carta «from the wastepile», ma subito dopo che, finito il tallone, i vuoti non si riempiono più: si intende che il riempimento avviene dal tallone.", "Il riempimento di una pila vuota è immediato e obbligatorio, con la carta in cima al tallone.", "La carta girata va collocata (su una base o su una pila) prima di girarne un'altra.", "Finito il tallone, l'ultima carta girata può andare anche in un posto rimasto vuoto: la pagina dice che i vuoti non si riempiono più, ma il formato non permette di limitare la collocazione alle sole pile non vuote.", "Portare una carta sulle basi non è obbligatorio: il giocatore può scegliere, anche quando una carta può andare sia su una base crescente sia su una decrescente.", "Le carte non si spostano dalle basi né da una base all'altra, e non si spostano tra le pile di scarto (la pagina non lo consente).", "Il tallone si usa una volta sola.", "Le 20 pile sono disposte su due file da 10, come suggerisce la pagina, e le carte di ogni pila sono tutte visibili."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile di scarto da una carta (20 in tutto), in due file da 10.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: posto per la carta girata e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e l'ultima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone, finché ce n'è.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: portare una carta sulle basi non è obbligatorio.\n- Regole non applicate: non applicabile.", "descrizione": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile di scarto da una carta (20 in tutto), in due file da 10.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: posto per la carta girata e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e l'ultima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone, finché ce n'è.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: portare una carta sulle basi non è obbligatorio.\n- Regole non applicate: non applicabile.", "fonte": "https://en.wikipedia.org/wiki/Colorado_%28card_game%29", "regole_non_esprimibili": [], "titolo": "Colorado", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "alternative": [{"assunzione": "Il riempimento di una pila vuota è immediato e obbligatorio, con la carta in cima al tallone.", "modifiche": [["m", "riempi_vuoto", {"effetto": "nessuno"}]], "frasi": [["Il riempimento di una pila vuota è immediato e obbligatorio, con la carta in cima al tallone.", "Risposta «No»: riempire una pila vuota è facoltativo."]]}, {"assunzione": "Portare una carta sulle basi non è obbligatorio: il giocatore può scegliere, anche quando una carta può andare sia su una base crescente sia su una decrescente.", "modifiche": [["q", "pila_base_su", "obbligatoria"], ["q", "pila_base_giu", "obbligatoria"], ["q", "girata_base_su", "obbligatoria"], ["q", "girata_base_giu", "obbligatoria"]], "frasi": [["Portare una carta sulle basi non è obbligatorio: il giocatore può scegliere, anche quando una carta può andare sia su una base crescente sia su una decrescente.", "Risposta «No»: portare una carta sulle basi è obbligatorio."]]}, {"assunzione": "Le carte non si spostano dalle basi né da una base all'altra, e non si spostano tra le pile di scarto (la pagina non lo consente).", "modifiche": [["cp", "pila_base_su", "pila_base_su_tra_pile", {"a": "ogni_pila(zona)", "a_zona": "scarti_tavolo", "condizione": "adiacente_rango"}]], "frasi": [["Le carte non si spostano dalle basi né da una base all'altra, e non si spostano tra le pile di scarto (la pagina non lo consente).", "Risposta «No»: le carte si spostano tra le pile di scarto in discesa o salita."]]}], "note": ["La carta girata va collocata (su una base o su una pila) prima di girarne un'altra.", "Le 20 pile sono disposte su due file da 10, come suggerisce la pagina, e le carte di ogni pila sono tutte visibili."]}, "builder_originale": null, "designer": [{"h": 64, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 64, "label": "Carta girata", "nome": "mano", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 38, "y": 12}, {"h": 64, "label": "Basi crescenti (da Asso)", "nome": "basi_su", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 112, "x": 71, "y": 12}, {"h": 64, "label": "Basi decrescenti (da Re)", "nome": "basi_giu", "props": {"n": 4, "tipo_zona": "basi_seme"}, "tipo": "riga", "w": 112, "x": 195, "y": 12}, {"h": 274, "label": "Pile di scarto", "nome": "scarti_tavolo", "props": {"n": 10, "tipo_zona": "colonne"}, "tipo": "riga", "w": 296, "x": 12, "y": 93}], "distrib": [{"carte": 1, "coperte": "nessuna", "schema": "per_pila", "zona": "scarti_tavolo"}, {"carte": 84, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "vittoria", "tipo": "n_carte_rimaste", "zona": "0"}, {"esito": "sconfitta", "tipo": "nessuna_mossa", "zona": ""}], "meta": {"asse_x": "Carte rimaste", "asse_y": "Frequenza", "bt": 1, "desc": "1. Tipo mazzo\n- Carte: 104, due mazzi da 52.\n- Ordine dei valori: dall'Asso (basso) al Re.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: 20 pile di scarto da una carta (20 in tutto), in due file da 10.\n- Carte coperte: nessuna.\n- Tallone: 84 carte coperte.\n- Altre zone: posto per la carta girata e 8 basi, vuoti.\n\n3. Mosse ammesse\n- Carte giocabili: la carta girata e l'ultima di ogni pila di scarto.\n- Eliminazioni: non applicabile.\n- Basi: una per seme dall'Asso al Re e una per seme dal Re all'Asso; le carte non tornano indietro.\n- Spostamenti: la carta girata va in cima a una pila di scarto qualsiasi; le pile di scarto danno carte solo alle basi.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: una pila vuota si riempie subito dal tallone, finché ce n'è.\n- Uso del tallone: si gira una carta alla volta, che va sistemata prima di girare la successiva.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: le 104 carte sono tutte sulle basi.\n- Sconfitta: nessuna mossa porta più a una situazione nuova.\n- Risultato: carte non arrivate sulle basi (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: portare una carta sulle basi non è obbligatorio.\n- Regole non applicate: non applicabile.", "doppio": false, "gioc": 1, "layout": 0, "m40": false, "m52": true, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 2, "nome": "S_Colorado_wiz", "risultato": "carte_rimaste", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "ogni_pila(zona)", "a_zona": "scarti_tavolo", "condizione": "zona_vuota", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "tallone", "effetto": "obbligatoria", "nome": "riempi_vuoto", "op": "", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "ogni_pila(zona)", "da_zona": "scarti_tavolo", "effetto": "nessuno", "nome": "pila_base_su", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "ogni_pila(zona)", "da_zona": "scarti_tavolo", "effetto": "nessuno", "nome": "pila_base_giu", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_su", "condizione": "stesso_seme_sale", "condizione2": "asso_su_vuota", "da": "cima(zona)", "da_zona": "mano", "effetto": "nessuno", "nome": "girata_base_su", "op": "o", "param": ""}, {"a": "base_del_seme(zona)", "a_zona": "basi_giu", "condizione": "scende_stesso_seme", "condizione2": "re_su_vuota", "da": "cima(zona)", "da_zona": "mano", "effetto": "nessuno", "nome": "girata_base_giu", "op": "o", "param": ""}, {"a": "ogni_pila(zona)", "a_zona": "scarti_tavolo", "condizione": "sempre", "condizione2": "sempre", "da": "cima(zona)", "da_zona": "mano", "effetto": "nessuno", "nome": "colloca", "op": "", "param": ""}, {"a": "pozzo", "a_zona": "mano", "condizione": "zona_vuota", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "nessuno", "nome": "gira", "op": "", "param": "1"}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}, {"chiave": "lookahead_max", "default": 2, "etichetta": "Look-ahead Max", "max": 8, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Carta girata", "nome": "mano", "tipo": "pila"}, {"etichetta": "Basi crescenti (da Asso)", "nome": "basi_su", "tipo": "basi_seme"}, {"etichetta": "Basi decrescenti (da Re)", "nome": "basi_giu", "tipo": "basi_seme"}, {"etichetta": "Pile di scarto", "n": 20, "nome": "scarti_tavolo", "tipo": "colonne"}]}
