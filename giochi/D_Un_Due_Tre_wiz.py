from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, VALORI40

import copy
import itertools
import random

GIOCO_INFO = {
    "nome": "D_Un_Due_Tre_wiz",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40, un mazzo.\n"
        "- Ordine dei valori: Asso 1, 2 e 3; le altre carte non contano.\n"
        "- Opzioni: Carte per pescata, da 1 a 5 (1).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: nessuna carta: si gioca solo con tallone e banco.\n"
        "- Carte coperte: nessuna.\n"
        "- Tallone: 40 carte coperte.\n"
        "- Altre zone: banco, vuoto.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la carta appena girata.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: non applicabile.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: si girano sul banco tante carte quante ne indica «Carte per pescata», contando a ogni carta «uno», «due», «tre» e poi da capo.\n"
        "- Giri del tallone: uno solo.\n"
        "- Regole particolari: non applicabile.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: tutto il mazzo è sul banco.\n"
        "- Sconfitta: una carta girata ha il valore detto in quel momento.\n"
        "- Risultato: carte rimaste nel tallone (0 = vittoria).\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: il giocatore non sceglie; l'Asso corrisponde a «uno».\n"
        "- Regole non applicate: l'uso per scegliere numeri da giocare, che non è una regola del solitario."
    ),
    "input": [
        {"chiave": "carte_pescate", "etichetta": "Carte per pescata", "tipo": "intero", "min": 1, "max": 5, "default": 1},
        {"chiave": "n_partite", "etichetta": "Partite", "tipo": "intero", "min": 1, "max": 999999, "default": 100},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(0, "Vittoria")
        .istogramma("Carte rimaste nel tallone", "Frequenza")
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
                "nome": "banco",
                "tipo": "pila",
                "etichetta": "Banco"
            },
            {
                "nome": "chiamato",
                "tipo": "contatore",
                "etichetta": "Carte messe in banco",
                "conta": "mosse(gira)"
            }
        ]
    },
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Un_Due_Tre_wiz",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


class UnDueTreWiz:
    """Logica di una singola partita a D_Un_Due_Tre_wiz."""

    def __init__(self, semi, valori, carte_pescate=1, mazzo_fisso=None):
        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)
        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata

        # ── Stato del gioco (da tableau_spec) ────────────────────────
        self.tallone: list = []  # pila singola
        self.banco: list = []  # pila singola
        self.chiamato: int = 0  # contatore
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
                    "type": "d_un_due_tre_wiz",
                    "data": {
                        "tallone": list(getattr(self, "tallone", [])),
                        "banco": list(getattr(self, "banco", [])),
                        "chiamato": getattr(self, "chiamato", 0),
                        "chiamato_detto": ({"1": "Asso"}.get(_v := self.VALORI[(self.chiamato - 1) % 3], _v) if self.chiamato else ""),
                    },
                },
            },
            "mossa": label,
        }

    # DSL mosse (commento riepilogativo)
    # ── DSL MOSSE (generato dal wizard) ────────────────────────────
    # MOSSA gira                 tallone(tallone) -> pozzo(banco)  SE sempre  EFF scarta_in_pozzo
    # ── Fine partita ───────────────────────────────────────────
    # SCONFITTA    se coincidenza(banco:3)
    # VITTORIA     se risultato_zero()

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

    def _mosse_gira(self, stato) -> list:
        """Pesca CARTE_PESCATE carte da tallone a banco; ribalta banco quando tallone è vuoto."""
        if self.tallone:
            return [('gira', 'pesca', min(self.CARTE_PESCATE, len(self.tallone)), None)]
        return []

    def _applica_gira(self, stato, mossa):
        if mossa[1] == 'pesca':
            for _ in range(mossa[2]):
                self.banco.append(self.tallone.pop())
        else:
            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata
            # finisce in cima (il tallone qui è vuoto)
            self.tallone[0:0] = self.banco[::-1]
            self.banco.clear()
            self._giri_gira += 1
        return stato

    def _mosse_da_stato(self, stato) -> list:
        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.
        mosse = []
        mosse += self._mosse_gira(stato)
        return mosse

    def _applica_mossa(self, stato, mossa):
        # Esegue la mossa con il metodo della sua regola.
        tipo = mossa[0]
        if tipo == 'gira':
            stato = self._applica_gira(stato, mossa)
            self.chiamato += 1  # contatore mosse(gira)
        return stato

    def _salva(self) -> dict:
        """Copia della posizione, per provare una mossa e tornare indietro."""
        return {
            'tallone': list(self.tallone),
            'banco': list(self.banco),
            'chiamato': self.chiamato,
        }

    def _ripristina(self, salvato: dict):
        self.tallone = list(salvato['tallone'])
        self.banco = list(salvato['banco'])
        self.chiamato = salvato['chiamato']

    def _chiave_posizione(self) -> tuple:
        """Identifica la posizione (senza i contatori dei giri del tallone)."""
        return (tuple(self.tallone), tuple(self.banco), self.chiamato,)

    def _carte_rimaste(self) -> int:
        """Carte non ancora sistemate (0 = tutte sistemate)."""
        return self._risultato()  # nessuna zona di carte sistemate: vale il risultato

    def _risultato(self) -> int:
        """Risultato della partita, 0 = vittoria: carte_in(tallone)."""
        return len(self.tallone)

    def _esito(self, mosse_totali) -> str | None:
        """None se la partita continua; finita (una condizione di fine, o nessuna
        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».
        mosse_totali = le mosse legali, per «nessuna mossa»."""
        if not (self._risultato() == 0) and not ((bool(self.banco) and self.banco[-1][0] == self.VALORI[(self.chiamato - 1) % 3])) and mosse_totali:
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
            if self._risultato() == 0:  # vittoria
                break
            if (bool(self.banco) and self.banco[-1][0] == self.VALORI[(self.chiamato - 1) % 3]):  # sconfitta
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
    valori = VALORI40
    engine = GameEngine(game_class=UnDueTreWiz, semi=SEMI, valori=valori)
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
    """Builder layout per D_Un_Due_Tre_wiz (le zone sono nelle posizioni del Designer tavolo)."""
    data = zona.get("data", {})
    nodi = []
    CARD_W, CARD_H = 48, 64
    GAP_X   = 14
    margin_x = max(int(width * 0.04), 16)
    margin_y = 30
    col_w    = CARD_W + GAP_X
    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo
    BB_X, BB_Y, BB_W, BB_H = 12, 12, 173, 71
    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,
                       (height - 2 * margin_y - 0) / BB_H))
    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)
    _sx, _sy = max(_sc, 1.22), max(_sc, 0.0)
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

    # ── banco (pila) ──
    _banco_x0 = margin_x + int((71 - BB_X) * _sx)
    _banco_y0 = margin_y + int((12 - BB_Y) * _sy)
    _banco_w, _banco_h = int(40 * _sc), int(71 * _sc)
    _banco_dx, _banco_dy = max(_banco_w // 5, CARD_W + 4), 0
    _banco_nc, _banco_dr = 5, 0   # una sola fila
    banco_raw = data.get("banco", [])
    _banco_lst = banco_raw if isinstance(banco_raw, list) else []
    _banco_top = _banco_lst[-1] if _banco_lst else None
    nodi.append({
        "carta":      _banco_top,
        "x":          _banco_x0,
        "y":          _banco_y0,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      _banco_top is None,
        "depth":      len(_banco_lst),
        "carte":      len(_banco_lst),   # numero di carte (opzione del tavolo)
    })

    # ── chiamato (contatore) ──
    _chiamato_x0 = margin_x + int((145 - BB_X) * _sx)
    _chiamato_y0 = margin_y + int((12 - BB_Y) * _sy)
    _chiamato_w, _chiamato_h = int(40 * _sc), int(42 * _sc)
    _chiamato_dx, _chiamato_dy = max(_chiamato_w // 5, CARD_W + 4), 0
    _chiamato_nc, _chiamato_dr = 5, 0   # una sola fila
    chiamato_raw = data.get("chiamato", [])
    _chiamato_v = data.get("chiamato_detto") or (chiamato_raw if isinstance(chiamato_raw, int) else 0)
    nodi.append({
        "tipo":       "contatore",
        "label":      "Carte messe in banco",
        "valore":     _chiamato_v,
        "x":          _chiamato_x0,
        "y":          _chiamato_y0,
        "visibile":   True,
        "cliccabile": False,
    })

    return nodi


# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista
# dei giochi) la rilegge per intero. Non serve al gioco.
# WIZARD-CONFIG: {"analisi": {"assunzioni": ["Mazzo da 40 carte (Asso, 2…7, J, Q, K): è il mazzo indicato come base dalla pagina; le altre dimensioni citate (32, 52, 56, due da 52) sono solo per la variante divinatoria e non sono modellate.", "L'Asso corrisponde a «Uno» (la pagina lo dice nell'esempio del Totocalcio).", "La pagina non dice cosa succede se si arriva in fondo al mazzo senza coincidenze: si considera vittoria (come in Carcerato).", "Il risultato è il numero di carte rimaste nel tallone alla fine (0 = vittoria); la variante del lotto, che conta le carte messe in banco, non è modellata.", "Il gioco è presentato come variante di D_Carcerato, con il conteggio ridotto a 3 numeri invece dell'intera serie dei valori."], "avvisi": [], "desc_generata": "1. Tipo mazzo\n- Carte: 40, un mazzo.\n- Ordine dei valori: Asso 1, 2 e 3; le altre carte non contano.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: nessuna carta: si gioca solo con tallone e banco.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: banco, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la carta appena girata.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul banco tante carte quante ne indica «Carte per pescata», contando a ogni carta «uno», «due», «tre» e poi da capo.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutto il mazzo è sul banco.\n- Sconfitta: una carta girata ha il valore detto in quel momento.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; l'Asso corrisponde a «uno».\n- Regole non applicate: l'uso per scegliere numeri da giocare, che non è una regola del solitario.", "descrizione": "1. Tipo mazzo\n- Carte: 40, un mazzo.\n- Ordine dei valori: Asso 1, 2 e 3; le altre carte non contano.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: nessuna carta: si gioca solo con tallone e banco.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: banco, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la carta appena girata.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul banco tante carte quante ne indica «Carte per pescata», contando a ogni carta «uno», «due», «tre» e poi da capo.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutto il mazzo è sul banco.\n- Sconfitta: una carta girata ha il valore detto in quel momento.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; l'Asso corrisponde a «uno».\n- Regole non applicate: l'uso per scegliere numeri da giocare, che non è una regola del solitario.", "fonte": "testo incollato a mano", "regole_non_esprimibili": ["Uso divinatorio (lotto, Totocalcio): il numero di carte scartate si usa per giocare al lotto con più mazzi e la schedina si compila secondo le uscite di A, 2 e 3. Non è una regola del solitario."], "titolo": "Un Due Tre", "verifiche": [{"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}, {"accettata": true, "nota": ""}], "note": ["Il gioco è presentato come variante di D_Carcerato, con il conteggio ridotto a 3 numeri invece dell'intera serie dei valori.", "Il risultato è il numero di carte rimaste nel tallone alla fine (0 = vittoria); la variante del lotto, che conta le carte messe in banco, non è modellata.", "L'Asso corrisponde a «Uno» (la pagina lo dice nell'esempio del Totocalcio).", "Mazzo da 40 carte (Asso, 2…7, J, Q, K): è il mazzo indicato come base dalla pagina; le altre dimensioni citate (32, 52, 56, due da 52) sono solo per la variante divinatoria e non sono modellate."]}, "builder_originale": null, "designer": [{"h": 71, "label": "Tallone", "nome": "tallone", "props": {"tipo_zona": "pila_coperta"}, "tipo": "tallone", "w": 40, "x": 12, "y": 12}, {"h": 71, "label": "Banco", "nome": "banco", "props": {"tipo_zona": "pila"}, "tipo": "pila", "w": 40, "x": 71, "y": 12}, {"h": 42, "label": "Carte messe in banco", "nome": "chiamato", "props": {"conta": "mosse(gira)", "tipo_zona": "contatore"}, "tipo": "contatore", "w": 40, "x": 145, "y": 12}], "distrib": [{"carte": 40, "coperte": "tutte", "schema": "resto", "zona": "tallone"}], "fine": [{"esito": "sconfitta", "tipo": "coincidenza", "zona": "banco:3"}, {"esito": "vittoria", "tipo": "risultato_zero", "zona": ""}], "meta": {"asse_x": "Carte rimaste nel tallone", "asse_y": "Frequenza", "bt": 0, "desc": "1. Tipo mazzo\n- Carte: 40, un mazzo.\n- Ordine dei valori: Asso 1, 2 e 3; le altre carte non contano.\n- Opzioni: Carte per pescata, da 1 a 5 (1).\n\n2. Preparazione del tavolo\n- Tavolo: nessuna carta: si gioca solo con tallone e banco.\n- Carte coperte: nessuna.\n- Tallone: 40 carte coperte.\n- Altre zone: banco, vuoto.\n\n3. Mosse ammesse\n- Carte giocabili: la carta appena girata.\n- Eliminazioni: non applicabile.\n- Basi: non applicabile.\n- Spostamenti: non applicabile.\n- Gruppi di carte: non applicabile.\n- Posti vuoti: non applicabile.\n- Uso del tallone: si girano sul banco tante carte quante ne indica «Carte per pescata», contando a ogni carta «uno», «due», «tre» e poi da capo.\n- Giri del tallone: uno solo.\n- Regole particolari: non applicabile.\n\n4. Condizione di vittoria\n- Vittoria: tutto il mazzo è sul banco.\n- Sconfitta: una carta girata ha il valore detto in quel momento.\n- Risultato: carte rimaste nel tallone (0 = vittoria).\n\n5. Assunzioni\n- Scelte fatte: il giocatore non sceglie; l'Asso corrisponde a «uno».\n- Regole non applicate: l'uso per scegliere numeri da giocare, che non è una regola del solitario.", "doppio": false, "gioc": 1, "layout": 0, "m40": true, "m52": false, "mazzo_def": "52 carte", "metriche": {"media": true, "pct_vinte": true, "std": true, "vinte": true, "vmax": true, "vmin": true}, "motore": "gioco", "n_mazzi": 1, "nome": "D_Un_Due_Tre_wiz", "risultato": "carte_in(tallone)", "semi": "cqfp", "usa_builder_orig": false, "vit_lbl": "Vittoria", "vit_val": "0"}, "mosse": [{"a": "pozzo", "a_zona": "banco", "condizione": "sempre", "condizione2": "sempre", "da": "tallone", "da_zona": "tallone", "effetto": "scarta_in_pozzo", "nome": "gira", "op": "", "param": ""}], "params": [{"chiave": "n_partite", "default": 100, "etichetta": "Partite", "max": 999999, "min": 1, "tipo": "intero"}], "zone": [{"etichetta": "Tallone", "nome": "tallone", "tipo": "pila_coperta"}, {"etichetta": "Banco", "nome": "banco", "tipo": "pila"}, {"conta": "mosse(gira)", "etichetta": "Carte messe in banco", "nome": "chiamato", "tipo": "contatore"}]}
