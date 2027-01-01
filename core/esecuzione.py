"""
core/esecuzione.py
==================
Esecuzione di un'analisi (o del replay di un mazzo), senza interfaccia: la usano il
thread dell'applicazione (``core/runner.py``) e la versione web (``web/lavoro.py``).

Ogni notizia passa da ``emetti(nome, *argomenti)``:

    riga(testo, tag) · progresso(fatte, totale) · riga_stat(dati) ·
    distribuzione(etichetta, conteggi, colore) · mazzo_vinto(dati, etichetta) ·
    partita(snapshot) · punto_grafico(valore) · fine() · errore(testo)
"""
from core.lingua import tr


class Esecuzione:
    """Un'analisi di ``modulo`` con ``params``; ``fermo()`` dice se va interrotta."""

    def __init__(self, modulo, params: dict, emetti, fermo=lambda: False):
        self._modulo = modulo
        self._params = params
        self._emetti = emetti
        self._fermo = fermo
        # True quando si rigioca un mazzo specifico → uno snapshot ad ogni mossa
        self._in_replay = bool(params.get("_mazzo_fisso"))

    def esegui(self):
        try:
            # Seme dei mazzi: quello scelto nella finestra o uno a caso,
            # scritto nel Log per poter ripetere la stessa analisi.
            if not self._in_replay:
                from core.game_engine import GameEngine
                if self._params.get("_seme") in (None, "", 0):
                    self._params["_seme"] = GameEngine.seme_casuale()
                    origine = tr("scelto a caso")
                else:
                    origine = tr("impostato")
                self._emetti("riga", tr("Seme dei mazzi: {seme} ({origine}; rimettilo nel campo Seme per ripetere "
                                        "l'analisi)", seme=self._params["_seme"], origine=origine) + "\n", "muted")
                self._scrivi_motore()
                if any(isinstance(v, type) and hasattr(v, "_carte_tallone") and hasattr(v, "_valuta")
                       for v in vars(self._modulo).values()):
                    from core.motori_bt import sbircia_scarti, sbircia_tallone
                    self._emetti("riga", (tr("Tallone: la ricerca conosce l'ordine delle carte coperte (Opzioni → "
                                             "Sbircia il tallone acceso)") if sbircia_tallone() else
                                          tr("Tallone: coperto, la ricerca non guarda oltre le pescate (Opzioni → "
                                             "Sbircia il tallone spento)")) + "\n", "muted")
                    from core.motori_bt import pozzi_riciclabili
                    if any(isinstance(v, type) and hasattr(v, "_valuta") and pozzi_riciclabili(v)
                           for v in vars(self._modulo).values()):
                        self._emetti("riga", (
                            tr("Pozzo degli scarti: la ricerca ricorda le carte sotto quella in cima (Opzioni → "
                               "Sbircia gli scarti acceso)") if sbircia_scarti() else
                            tr("Pozzo degli scarti: la ricerca non ricorda le carte sotto quella in cima né, dopo un "
                               "riciclo, l'ordine del tallone (Opzioni → Sbircia gli scarti spento)")) + "\n", "muted")

            from core import semi
            nota = semi.nota_log(self._modulo, self._params.get("_mazzo_fisso"))
            if nota:
                self._emetti("riga", nota, "muted")

            fn = self._modulo.gioca_n_partite_gui
            import inspect
            sig = inspect.signature(fn)

            kwargs = dict(
                params=self._params,
                callback_partita=self._cb_partita,
                callback_stat=self._cb_stat,
                callback_progresso=self._cb_progresso,
                callback_distribuzione=self._cb_distribuzione,
                callback_mazzo_vinto=self._cb_mazzo_vinto,
                callback_fine=self._cb_fine,
                stop_flag=self._fermo,
            )

            # 👇 compatibilità con vecchi giochi
            if 'callback_riga' in sig.parameters:
                kwargs['callback_riga'] = self._cb_riga

            if 'callback_punto' in sig.parameters:
                kwargs['callback_punto'] = self._cb_punto

            # 👇 FILTRO FINALE (fondamentale)
            kwargs = {k: v for k, v in kwargs.items() if k in sig.parameters}

            # Anche i giochi che non usano GameEngine (es. D_Strappacamicia)
            # mescolano col modulo random: lo si inizializza col seme e si
            # ripristina lo stato alla fine.
            import random
            stato_random = random.getstate()
            if not self._in_replay:
                random.seed(int(self._params["_seme"]))
            try:
                fn(**kwargs)
            finally:
                random.setstate(stato_random)
        except Exception:
            import traceback
            self._emetti("errore", traceback.format_exc())

    def _scrivi_motore(self):
        """Scrive nel Log il motore di backtracking dell'analisi (giochi S_ del
        wizard): quello scelto nel campo «Motore» (``params["_motore"]``) o, senza,
        quello del gioco."""
        from core.motori_bt import MOTORI, giocabile_dai_motori, motore_della_classe
        info = getattr(self._modulo, "GIOCO_INFO", {})
        if not any(isinstance(p, dict) and p.get("chiave") == "lookahead_max"
                   for p in info.get("input", [])):
            return
        classi = [v for v in vars(self._modulo).values()
                  if isinstance(v, type) and v.__module__ == self._modulo.__name__
                  and giocabile_dai_motori(v)]
        if not classi:
            return
        del_gioco = motore_della_classe(classi[0])
        scelto = self._params.get("_motore") or del_gioco
        if scelto not in MOTORI:
            return
        m = MOTORI[scelto]
        nota = (tr("quello del gioco") if scelto == del_gioco else
                tr("scelto nel campo Motore; quello del gioco è {sigla}", sigla=MOTORI[del_gioco].sigla))
        profondita = ("" if getattr(m, "usa_profondita", True) else
                      "; " + tr("non usa la profondità: i livelli di look-ahead giocano allo stesso modo"))
        self._emetti("riga", tr("Motore di ricerca: {nome} ({sigla}; {nota})", nome=tr(m.nome), sigla=m.sigla,
                                nota=nota + profondita) + "\n", "muted")

    def _cb_riga(self, testo: str, tag: str = ""):
        self._emetti("riga", testo, tag)

    def _cb_stat(self, dati: dict):
        # Giochi senza GameEngine: il seme lo conosce solo il runner
        if isinstance(dati, dict) and not self._in_replay:
            dati.setdefault("seme", self._params.get("_seme"))
            if "memoria_mb" not in dati:
                from core.memoria import processo_mb
                misura = processo_mb()
                dati["memoria_mb"] = misura[1] if misura else None
        self._emetti("riga_stat", dati)

    def _cb_progresso(self, valore: int, massimo: int):
        self._emetti("progresso", valore, massimo)

    def _cb_punto(self, valore: float):
        # Se il valore è un dizionario, lo reindirizziamo alla gestione degli snapshot
        if isinstance(valore, dict):
            self._cb_partita(valore)
        else:
            self._emetti("punto_grafico", float(valore))

    def _cb_distribuzione(self, label: str, dist: dict, colore: str = ""):
        self._emetti("distribuzione", label, dist, colore)

    def _cb_mazzo_vinto(self, mazzo_data, label=""):
        # mazzo_data può essere (tipo, mazzo, lk) legacy
        # oppure (tipo, mazzo, lk, storia) — nuovo formato con storia pre-registrata.
        # Normalizziamo sempre a 4 elementi per il consumer (GUI).
        if isinstance(mazzo_data, (list, tuple)) and len(mazzo_data) == 3:
            mazzo_data = (*mazzo_data, None)   # aggiunge storia=None (legacy)
        self._emetti("mazzo_vinto", mazzo_data, label)

    def _cb_partita(self, snapshot: dict):
        # Normalizzazione: converte eventuali tuple (valore, seme) in stringhe
        if "nodi" in snapshot:
            for nodo in snapshot["nodi"]:
                carta = nodo.get("carta")
                if isinstance(carta, (list, tuple)):
                    # Converte la tupla ('7', '♦') in "7♦"
                    nodo["carta"] = "".join(map(str, carta))

        self._emetti("partita", snapshot)

    def _cb_fine(self):
        self._emetti("fine")
