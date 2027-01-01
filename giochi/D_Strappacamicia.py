"""
giochi/D_Strappacamicia.py

Gioco a 2 giocatori con mazzo da 40 o 52 carte (20/26 per giocatore).

Regole:
  Turno normale:
    Si gioca la prima carta della propria mano sul pozzo.
    Carta normale (4-7, J, Q, K): si passa la mano.

  Carta sfida (1=Asso, 2, 3):
    L'avversario deve giocare N carte di risposta.
    - Se risponde con una sfida: l'obbligo si ribalta.
    - Se esaurisce senza sfidare: cede il pozzo all'avversario.

  Si perde quando si rimane senza carte in mano.

Migrazione:
  - gioca() restituisce GameResult
  - _build_snapshot() in formato zones/tableau/type
  - gioca_n_partite_gui() usa GameEngine
  - Statistiche su due righe (G0 / G1)
  - callback_stat emessa due volte (una per giocatore)
"""

import itertools
import random
import time
from statistics import mean, stdev

from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import * #SEMI, VALORI52, VALORI40, carta_str


GIOCO_INFO = {
    "nome":    "D_Strappacamicia",
    "descrizione": (
        "1. Tipo mazzo\n"
        "- Carte: 40 o 52, un mazzo, secondo «Tipo mazzo».\n"
        "- Ordine dei valori: Asso, 2 e 3 sono carte di sfida; le altre sono tutte uguali.\n"
        "- Opzioni: Tipo mazzo: 40 o 52 carte (40).\n"
        "\n"
        "2. Preparazione del tavolo\n"
        "- Tavolo: pozzo comune, vuoto.\n"
        "- Carte coperte: quelle in mano ai due giocatori.\n"
        "- Tallone: non applicabile.\n"
        "- Altre zone: due mani uguali, una per giocatore, con metà mazzo ciascuna.\n"
        "\n"
        "3. Mosse ammesse\n"
        "- Carte giocabili: la prima della mano di chi è di turno.\n"
        "- Eliminazioni: non applicabile.\n"
        "- Basi: non applicabile.\n"
        "- Spostamenti: a turno si mette una carta sul pozzo; dopo una carta normale tocca all'altro.\n"
        "- Gruppi di carte: non applicabile.\n"
        "- Posti vuoti: non applicabile.\n"
        "- Uso del tallone: non applicabile.\n"
        "- Giri del tallone: non applicabile.\n"
        "- Regole particolari: a una carta di sfida l'avversario risponde con 1, 2 o 3 carte; se fra queste esce una sfida l'obbligo passa all'altro, altrimenti chi ha sfidato prende il pozzo e lo mette in fondo alla mano.\n"
        "\n"
        "4. Condizione di vittoria\n"
        "- Vittoria: l'avversario del primo giocatore resta senza carte.\n"
        "- Sconfitta: il primo giocatore resta senza carte.\n"
        "- Risultato: carte giocate, cioè la durata della partita, separate per vincitore.\n"
        "\n"
        "5. Assunzioni\n"
        "- Scelte fatte: comincia sempre lo stesso giocatore; non ci sono scelte, l'esito dipende solo dal mazzo.\n"
        "- Regole non applicate: non applicabile."
    ),
    "input": [
        {"chiave": "mazzo",     "etichetta": "Tipo mazzo",        "tipo": "scelta",
         "opzioni": ["40 carte", "52 carte"], "default": "40 carte"},
        {"chiave": "n_partite", "etichetta": "Numero di partite", "tipo": "intero",
         "min": 1, "max": DEFAULT_NMAX_PARTITE, "default": DEFAULT_N_PARTITE},
    ],
    "output": (
        OutputConfigBuilder()
        .target_valore(None)
        .istogramma("Durata (giocate)", "Frequenza")
        .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
        .tableau("G0 [N carte] | POZZO [N] | G1 [N carte] — carta attiva evidenziata")
        .build()
    ),
    "tableau_spec": {
        "layout": "strappacamicia",
        "zone": [
            {"nome": "carte_g0",       "tipo": "pila",      "etichetta": "G0"},
            {"nome": "pozzo",          "tipo": "pila",      "etichetta": "Pozzo"},
            {"nome": "carte_g1",       "tipo": "pila",      "etichetta": "G1"},
            {"nome": "giocatore",      "tipo": "contatore", "etichetta": "Turno"},
            {"nome": "conta_giocate",  "tipo": "contatore", "etichetta": "Giocate"},
        ]
    },
    "mossa": {"etichetta": "Mossa", "tipo": "testo"},
}

SCHEDA_GIOCO = {
    "id": "analizzatore/D_Strappacamicia",
    "autore": "NonnoMax",
    "versione": 1,
    "deriva_da": None,
}


# ---------------------------------------------------------------------------
# Classe di gioco
# ---------------------------------------------------------------------------

class Strappacamicia:

    def __init__(self, semi, valori, ok_mostra=False, mazzo_fisso=None,
                 callback_log=None):
        if mazzo_fisso:
            m = list(mazzo_fisso)
        else:
            m = list(itertools.product(valori, semi))
            random.shuffle(m)

        self.semi      = semi
        self.valori    = valori
        self.ok_mostra = ok_mostra
        self._log      = callback_log or (lambda t, tag="": None)

        self._mazzo_orig   = list(m)
        n_per_giocatore    = len(m) // 2
        self.carte         = [list(m[:n_per_giocatore]),
                               list(m[n_per_giocatore:])]
        self.pozzo         = []
        self.giocatore     = 0
        self.carta_giocata = None
        self.carta_valore  = None
        self.conta_giocate = 0

    # ------------------------------------------------------------------
    # Snapshot (formato standard zones/tableau/type)
    # ------------------------------------------------------------------

    def _build_snapshot(self, label: str = "") -> dict:
        return {
            "zones": {
                "tableau": {
                    "type": "d_strappacamicia",
                    "data": {
                        "carte_g0":      list(self.carte[0]),
                        "carte_g1":      list(self.carte[1]),
                        "pozzo":         list(self.pozzo),
                        "giocatore":     self.giocatore,
                        "conta_giocate": self.conta_giocate,
                        "carta_giocata": self.carta_giocata,
                    },
                },
                # "stock": {"data": []},
                # "waste": {"data": []},
            },
            "mossa": label,
        }

    # ------------------------------------------------------------------
    # Logica interna (invariata)
    # ------------------------------------------------------------------

    def _gioca_carta(self):
        if self.carte[self.giocatore]:
            self.carta_giocata = self.carte[self.giocatore].pop(0)
            self.carta_valore  = self.valori.index(self.carta_giocata[0]) + 1
            self.pozzo.append(self.carta_giocata)
            self.conta_giocate += 1
            if self.ok_mostra:
                c = carta_str(self.carta_giocata)
                pad = "" if self.giocatore == 0 else " " * 20
                self._log(f"  {pad}G{self.giocatore}: {c}\n", "tableau")
        else:
            self.carta_giocata = None
            self.carta_valore  = None

    def _prendi_pozzo(self):
        for carta in self.pozzo:
            self.carte[self.giocatore].append(carta)
        if self.ok_mostra:
            self._log(
                f"  --> G{self.giocatore} prende il pozzo ({len(self.pozzo)} carte)\n",
                "win",
            )
        self.pozzo = []

    def _passa_mano(self, prendi=False):
        self.giocatore = (self.giocatore + 1) % 2
        if prendi:
            self._prendi_pozzo()

    def _carte_da_giocare(self):
        n = self.carta_valore
        self._passa_mano(False)
        while n > 0:
            if self.carte[self.giocatore]:
                self._gioca_carta()
                n -= 1
                if self.carta_valore is not None and self.carta_valore <= 3:
                    n = self.carta_valore
                    self._passa_mano(False)
                    break
                elif n == 0:
                    self._passa_mano(True)
            else:
                n = 0
                break
        return n

    # ------------------------------------------------------------------
    # Loop principale
    # ------------------------------------------------------------------

    def gioca(self, giocatore_inizia=0, stop_check=None,
              callback_snapshot=None) -> GameResult:
        """
        Esegue una partita.

        :param giocatore_inizia: 0 o 1 — chi gioca per primo.
        :param stop_check:       callable → True se l'utente ha premuto STOP.
        :param callback_snapshot: callable per il rendering replay.
        :returns: GameResult(vinto=True, valore=0)  →  G0 vince
                  GameResult(vinto=False, valore=1) →  G1 vince
        """
        def emit(label=""):
            if callback_snapshot:
                callback_snapshot(self._build_snapshot(label))

        self.giocatore = giocatore_inizia
        if self.ok_mostra:
            self._log(f"  {'─'*30} inizia G{self.giocatore}\n", "head")

        emit("Inizio")

        n = 0
        ok_pozzo_vinto = False

        while self.carte[self.giocatore]:
            if stop_check and stop_check():
                break

            self._gioca_carta()
            c_str = carta_str(self.carta_giocata) if self.carta_giocata else "--"
            emit(f"G{self.giocatore}: {c_str}")

            if n > 0:
                n -= 1
                ok_pozzo_vinto = True

            if self.carta_valore is not None and self.carta_valore <= 3:
                n = self._carte_da_giocare()
            else:
                if n == 0:
                    self._passa_mano(ok_pozzo_vinto)
                    if ok_pozzo_vinto:
                        ok_pozzo_vinto = False

        if self.ok_mostra:
            self._log(f"  {'═'*56}\n", "sep")
            self._log(
                f"  PARTITA FINITA: G{self.giocatore} perde in "
                f"{self.conta_giocate} giocate\n",
                "warn",
            )

        perdente = self.giocatore
        emit(f"FINE: G{perdente} perde in {self.conta_giocate} giocate")

        # G0 vince  → perdente == 1  → GameResult(True,  0)
        # G1 vince  → perdente == 0  → GameResult(False, 1)
        vince_g0 = (perdente == 1)
        return GameResult(vinto=vince_g0, valore=0 if vince_g0 else 1)


# ---------------------------------------------------------------------------
# Interfaccia GUI
# ---------------------------------------------------------------------------

def gioca_n_partite_gui(
    params,
    callback_partita=None,
    callback_stat=None,
    callback_progresso=None,
    callback_distribuzione=None,
    callback_mazzo_vinto=None,
    callback_fine=None,
    stop_flag=None,
):
    valori       = VALORI40 if params.get("mazzo", "40 carte") == "40 carte" else VALORI52
    n            = int(params.get("n_partite", 10_000))
    _mazzo_fisso = params.get("_mazzo_fisso", None)
    _storia      = params.get("_storia", None)
    in_replay    = bool(_mazzo_fisso)

    # ── Replay da storia pre-registrata ────────────────────────────────
    if in_replay and _storia is not None:
        if callback_partita:
            for snap in _storia:
                if stop_flag and stop_flag():
                    break
                callback_partita(snap)
        if callback_fine:
            callback_fine()
        return

    # ── Generatore mazzo ───────────────────────────────────────────────
    def _genera_mazzo():
        m = list(itertools.product(valori, SEMI))
        random.shuffle(m)
        return m

    # ── Statistiche per giocatore ──────────────────────────────────────
    vinte_g0 = vinte_g1 = 0
    dur_g0   = []
    dur_g1   = []
    durate   = []

    notevoli = {
        "migliore": [float("inf"), None, None],  # [durata, mazzo, storia]
        "peggiore": [-1,           None, None],
    }

    t0 = time.perf_counter()

    mazzi = [list(_mazzo_fisso)] if _mazzo_fisso else [
        _genera_mazzo() for _ in range(n)
    ]

    for idx, mazzo in enumerate(mazzi):
        if stop_flag and stop_flag():
            break

        storia_corrente = []

        def _snap_collector(snap, _sc=storia_corrente):
            _sc.append(snap)

        gioco = Strappacamicia(
            semi=SEMI, valori=valori,
            mazzo_fisso=mazzo,
        )

        # In replay mostriamo live; altrimenti raccogliamo la storia
        snap_cb = callback_partita if in_replay else _snap_collector

        result = gioco.gioca(
            giocatore_inizia=0,
            stop_check=stop_flag,
            callback_snapshot=snap_cb,
        )

        durata = gioco.conta_giocate
        durate.append(durata)

        # result.vinto == True → G0 vince
        if result.vinto:
            vinte_g0 += 1
            dur_g0.append(durata)
        else:
            vinte_g1 += 1
            dur_g1.append(durata)

        # Aggiorna notevoli
        if not _mazzo_fisso:
            mo = list(gioco._mazzo_orig)
            if durata < notevoli["migliore"][0]:
                notevoli["migliore"] = [durata, mo, list(storia_corrente)]
            if durata > notevoli["peggiore"][0]:
                notevoli["peggiore"] = [durata, mo, list(storia_corrente)]

        if callback_progresso:
            callback_progresso(idx + 1, len(mazzi))

    elapsed = time.perf_counter() - t0
    n_eff   = len(durate)

    # ── Statistiche su DUE RIGHE (G0 / G1) ────────────────────────────
    if callback_stat and n_eff:
        _VMAX = 9_999

        # Riga G0
        callback_stat({
            "lookahead": "G0",
            "n":          n_eff,
            "tempo":      elapsed,
            "vinte":      vinte_g0,
            "pct_vinte":  100 * vinte_g0 / n_eff,
            "media":      mean(dur_g0)   if dur_g0 else 0,
            "std":        stdev(dur_g0)  if len(dur_g0) > 1 else 0,
            "vmin":       min(dur_g0)    if dur_g0 else _VMAX,
            "vmax":       max(dur_g0)    if dur_g0 else 0,
        })

        # Riga G1
        callback_stat({
            "lookahead": "G1",
            "n":          n_eff,
            "tempo":      elapsed,
            "vinte":      vinte_g1,
            "pct_vinte":  100 * vinte_g1 / n_eff,
            "media":      mean(dur_g1)   if dur_g1 else 0,
            "std":        stdev(dur_g1)  if len(dur_g1) > 1 else 0,
            "vmin":       min(dur_g1)    if dur_g1 else _VMAX,
            "vmax":       max(dur_g1)    if dur_g1 else 0,
        })

    # ── Istogramma durate (due serie, una per giocatore vincitore) ─────
    if callback_distribuzione and durate:
        if dur_g0:
            d = {}
            for v in dur_g0:
                d[v] = d.get(v, 0) + 1
            callback_distribuzione("G0 vince", d, "#5b9bd5")
        if dur_g1:
            d = {}
            for v in dur_g1:
                d[v] = d.get(v, 0) + 1
            callback_distribuzione("G1 vince", d, "#e8a838")

    # ── Notevoli (con storia allegata) ────────────────────────────────
    if not _mazzo_fisso and callback_mazzo_vinto:
        for tipo in ("migliore", "peggiore"):
            _, mazzo_n, storia_n = notevoli[tipo]
            if mazzo_n is not None:
                callback_mazzo_vinto((tipo, mazzo_n, None, storia_n))

    if callback_fine:
        callback_fine()


# ---------------------------------------------------------------------------
# Disegno del tavolo: dallo snapshot ai nodi della scheda Partita
# ---------------------------------------------------------------------------

def disegna_tavolo(zona, width, height):
    """
    Layout D_Strappacamicia.

    Schema visivo:
                        ┌─────────────────────────────────────────────────┐
                        │           STRAPPACAMICIA                        │
                        │  G0  G0  G0  G0  G0   POZZO   G1  G1  G1  G1  │
                        │ [░][░][░][░][░]  [★]  [░][░][░][░][░]          │
                        │                                                 │
                        │  N carte G0           N carte G1               │
                        │          ← turno attivo →                      │
                        │          Giocate: NNN                          │
                        └─────────────────────────────────────────────────┘

    Nodi prodotti:
      - Una carta coperta (dorso) per ogni carta di G0, disposte a ventaglio
        sfalsato a sinistra, con l'ultima (da giocare) leggermente sollevata.
      - La carta in cima al pozzo al centro, scoperta.
      - Una carta coperta per ogni carta di G1, disposte a ventaglio
        sfalsato a destra.
      - Contatori: turno attivo e numero giocate (tipo="contatore").
    """
    data = zona.get("data", {})

    carte_g0      = data.get("carte_g0",      [])
    carte_g1      = data.get("carte_g1",      [])
    pozzo         = data.get("pozzo",         [])
    giocatore     = data.get("giocatore",     0)
    conta_giocate = data.get("conta_giocate", 0)
    carta_giocata = data.get("carta_giocata", None)

    n0 = len(carte_g0)
    n1 = len(carte_g1)

    nodi = []

    # ── Parametri geometrici ───────────────────────────────────────────
    CARD_W   = 48
    CARD_H   = 64
    scale    = min(width / 700, height / 420, 1.0)
    cw       = int(CARD_W * scale)
    ch       = int(CARD_H * scale)

    # Zona centrale per il pozzo: ~18% della larghezza
    pozzo_cx = width // 2
    pozzo_y  = int(height * 0.22)

    # Offset di sfalsamento per le carte coperte (ventaglio compresso)
    FAN_STEP = max(6, int(12 * scale))   # px tra una carta e la successiva
    # Altezza base delle mani (stessa del pozzo)
    hand_y   = pozzo_y

    # ── G0: mano sinistra ─────────────────────────────────────────────
    # Le carte sono mostrate come dorsi sfalsati da sinistra verso il centro.
    # L'ultima carta (prossima da giocare) è la più a destra, visibile.
    if n0 > 0:
        # Larghezza totale del ventaglio G0 (max fino a metà canvas - margine pozzo)
        max_fan_w = pozzo_cx - cw - int(width * 0.06)
        fan_step  = min(FAN_STEP, max_fan_w // max(n0, 1))
        fan_total = fan_step * (n0 - 1) + cw
        fan_start = pozzo_cx - cw // 2 - int(width * 0.05) - fan_total

        for i in range(n0):
            is_last = (i == n0 - 1)
            x = fan_start + i * fan_step
            y = hand_y - (4 if is_last else 0)   # ultima carta leggermente sollevata
            nodi.append({
                "carta":      "##",   # dorso coperto
                "x":          x,
                "y":          y,
                "visibile":   True,
                "cliccabile": False,
                "vuoto":      False,
                "size":       (cw, ch),
                "depth":      0,
                "tag":        "g0_attivo" if (giocatore == 0 and is_last) else "g0",
            })
    else:
        # Mano vuota: slot placeholder
        x = pozzo_cx - cw - int(width * 0.12)
        nodi.append({
            "carta":      None,
            "x":          x,
            "y":          hand_y,
            "visibile":   True,
            "cliccabile": False,
            "vuoto":      True,
            "size":       (cw, ch),
            "depth":      0,
            "tag":        "g0_vuoto",
        })

    # ── POZZO: centro ─────────────────────────────────────────────────
    cima_pozzo = pozzo[-1] if pozzo else None
    nodi.append({
        "carta":      cima_pozzo,
        "x":          pozzo_cx - cw // 2,
        "y":          pozzo_y,
        "visibile":   True,
        "cliccabile": False,
        "vuoto":      cima_pozzo is None,
        "size":       (int(cw * 1.25), int(ch * 1.25)),   # pozzo leggermente più grande
        "depth":      len(pozzo),
        "tag":        "pozzo",
    })

    # ── G1: mano destra ───────────────────────────────────────────────
    # Le carte sono mostrate come dorsi sfalsati da destra verso il centro.
    # G1 gioca con pop(0): la prima carta della lista è quella da giocare,
    # quindi deve apparire come la più vicina al pozzo (a sinistra del ventaglio).
    # Si disegnano le carte da destra (fondo mazzo) verso sinistra (cima),
    # così la carta [0] risulta visivamente la più a sinistra = più vicina al pozzo.
    if n1 > 0:
        max_fan_w = width - (pozzo_cx + cw + int(width * 0.06))
        fan_step = min(FAN_STEP, max_fan_w // max(n1, 1))
        fan_start = pozzo_cx + cw // 2 + int(width * 0.05)

        # fan_start è il bordo sinistro del ventaglio G1 (carta da giocare).
        # Le carte successive si spostano a destra: carta[0] a sinistra, carta[n-1] a destra.
        # Disegniamo da destra verso sinistra (carta n-1 prima, carta 0 ultima)
        # così carta[0] viene sopra a tutte le altre (z-order corretto).
        for i in range(n1 - 1, -1, -1):
            is_active = (i == 0)  # carta[0] = prima da giocare = sinistra = sopra
            x = fan_start + i * fan_step
            y = hand_y - (4 if is_active else 0)
            nodi.append({
                "carta": "##",
                "x": x,
                "y": y,
                "visibile": True,
                "cliccabile": False,
                "vuoto": False,
                "size": (cw, ch),
                "depth": 0,
                "tag": "g1_attivo" if (giocatore == 1 and is_active) else "g1",
            })
    else:
        x = pozzo_cx + cw + int(width * 0.06)
        nodi.append({
            "carta": None,
            "x": x,
            "y": hand_y,
            "visibile": True,
            "cliccabile": False,
            "vuoto": True,
            "size": (cw, ch),
            "depth": 0,
            "tag": "g1_vuoto",
        })
    # ── Contatore: turno attivo ────────────────────────────────────────
    nodi.append({
        "tipo":       "contatore",
        "label":      f"Turno: G{giocatore}",
        "valore":     giocatore,
        "x":          pozzo_cx - cw,
        "y":          pozzo_y + int(ch * 1.25) + int(height * 0.05),
        "visibile":   True,
        "cliccabile": False,
        "size":       (cw * 2, int(ch * 0.5)),
    })

    # ── Contatore: numero giocate ──────────────────────────────────────
    nodi.append({
        "tipo":       "contatore",
        "label":      "Giocate",
        "valore":     conta_giocate,
        "x":          pozzo_cx - cw,
        "y":          pozzo_y + int(ch * 1.25) + int(height * 0.13),
        "visibile":   True,
        "cliccabile": False,
        "size":       (cw * 2, int(ch * 0.5)),
    })

    # ── Contatori: numero carte per giocatore ─────────────────────────
    nodi.append({
        "tipo":       "contatore",
        "label":      "Carte G0",
        "valore":     n0,
        "x":          pozzo_cx - 3 * cw,                             #int(width * 0.04),
        "y":          pozzo_y + int(ch * 1.25) + int(height * 0.05), #pozzo_y + int(ch * 1.35),
        "visibile":   True,
        "cliccabile": False,
        "size":       (int(cw * 1.8), int(ch * 0.5)),
    })

    nodi.append({
        "tipo":       "contatore",
        "label":      "Carte G1",
        "valore":     n1,
        "x":          pozzo_cx + 1 * cw,                              #width - int(width * 0.04) - int(cw * 1.8),
        "y":          pozzo_y + int(ch * 1.25) + int(height * 0.05),  #pozzo_y + int(ch * 1.35),
        "visibile":   True,
        "cliccabile": False,
        "size":       (int(cw * 1.8), int(ch * 0.5)),
    })

    return nodi
