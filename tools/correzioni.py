"""
tools/correzioni.py
===================

Catalogo delle correzioni automatiche: ogni voce corrisponde a un passo dei
tutorial in tutorials/ e descrive le sostituzioni di testo che lo applicano.

Una sostituzione è una coppia (testo attuale, testo nuovo) in un file del
progetto. Il testo attuale deve comparire esattamente una volta: se il codice
è stato modificato a mano e non corrisponde più, la correzione non viene
applicata (meglio non toccare nulla che applicarla nel punto sbagliato).

Usato da tools/correggi_giochi.py.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Sostituzione:
    """Sostituisce `vecchio` con `nuovo` nel file `percorso` (relativo alla root)."""
    percorso: str
    vecchio: str
    nuovo: str


@dataclass(frozen=True)
class Correzione:
    """Un passo di un tutorial, applicabile automaticamente."""
    titolo: str
    perche: str
    sostituzioni: tuple = field(default_factory=tuple)


# =============================================================================
# Correzioni ricorrenti
# =============================================================================

def _togli_mossa(gioco: str) -> Correzione:
    return Correzione(
        'Rimuovi la chiave "mossa" da GIOCO_INFO',
        "La mossa è un campo dello snapshot, non un parametro: nessuna parte del "
        "programma legge GIOCO_INFO[\"mossa\"].",
        (Sostituzione(f"giochi/{gioco}.py",
                      '    "mossa": {"etichetta": "Mossa", "tipo": "testo"}\n', ""),),
    )


def _togli_stock_waste(gioco: str, rientro: int = 16) -> Correzione:
    spazi = " " * rientro
    return Correzione(
        "Elimina le righe stock/waste commentate",
        "Sono residui della versione precedente: il formato standard non le prevede.",
        (Sostituzione(f"giochi/{gioco}.py",
                      f'{spazi}# "stock": {{"data": []}},\n{spazi}# "waste": {{"data": []}},\n', ""),),
    )


# =============================================================================
# Catalogo per gioco (stesso ordine dei passi nei tutorial)
# =============================================================================

CORREZIONI: dict[str, list[Correzione]] = {

    "D_Carcerato": [
        Correzione(
            "Usa un contatore standard per il valore recitato",
            "Lo snapshot emette carta_n come dizionario, mentre tableau_spec dichiara la "
            "zona conteggio_n. Si aggiornano insieme lo snapshot e il builder grafico.",
            (
                Sostituzione("giochi/D_Carcerato.py",
                    '                        "carta_n": {  # ← dict invece di lista\n'
                    '                            "tipo": "contatore",\n'
                    '                            "label": "Recitato",\n'
                    '                            "valore": self.VALORI[self.conteggio_n],  # es. "7", "J", "K"\n'
                    '                        },\n',
                    '                        "conteggio_n": self.VALORI[self.conteggio_n],  # es. "7", "J", "K"\n'),
                Sostituzione("giochi/D_Carcerato.py",
                    '    # ── zona "carta_n" (valore pronunciato) — contatore ──────────\n'
                    '    carta_n_raw = data.get("carta_n", {})\n'
                    '    if isinstance(carta_n_raw, dict) and carta_n_raw.get("tipo") == "contatore":\n'
                    '        nodi.append({\n'
                    '            "tipo": "contatore",\n'
                    '            "label": carta_n_raw.get("label", "Recitato"),\n'
                    '            "valore": carta_n_raw.get("valore", ""),\n'
                    '            "x": start_x,\n'
                    '            "y": start_y,\n'
                    '            "visibile": True,\n'
                    '            "cliccabile": False,\n'
                    '            "size": (cw_px, ch_px),\n'
                    '        })\n'
                    '    else:\n'
                    '        # fallback carta normale (retrocompatibilità)\n'
                    '        _pila_n = carta_n_raw if isinstance(carta_n_raw, list) else []\n'
                    '        _carta_n = _pila_n[-1] if _pila_n else None\n'
                    '        nodi.append({\n'
                    '            "carta": _carta_n,\n'
                    '            "x": start_x,\n'
                    '            "y": start_y,\n'
                    '            "visibile": True,\n'
                    '            "cliccabile": False,\n'
                    '            "vuota": _carta_n is None,\n'
                    '            "size": (cw_px, ch_px),\n'
                    '            "depth": len(_pila_n),\n'
                    '        })\n',
                    '    # ── zona "conteggio_n" (valore pronunciato) — contatore ──────────\n'
                    '    nodi.append({\n'
                    '        "tipo": "contatore",\n'
                    '        "label": "Recitato",\n'
                    '        "valore": data.get("conteggio_n", ""),\n'
                    '        "x": start_x,\n'
                    '        "y": start_y,\n'
                    '        "visibile": True,\n'
                    '        "cliccabile": False,\n'
                    '        "size": (cw_px, ch_px),\n'
                    '    })\n'),
            ),
        ),
        Correzione(
            "Rimuovi callback_log da gioca()",
            "GameEngine passa sempre callback_log=None: le righe che lo usano non vengono "
            "mai eseguite.",
            (
                Sostituzione("giochi/D_Carcerato.py",
                    "    def gioca(self, stop_check=None, callback_snapshot=None, callback_log=None):",
                    "    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:"),
                Sostituzione("giochi/D_Carcerato.py",
                    "        :param callback_log: callable(testo, tag) per il log testuale\n"
                    "            (solo se mostra_log=True — gestita da gioca_n_partite_gui).\n"
                    "        :return: Numero di carte rimaste nel mazzo (0 in caso di vittoria).\n",
                    "        :return: GameResult; valore = carte rimaste nel mazzo (0 in caso di vittoria).\n"),
                Sostituzione("giochi/D_Carcerato.py",
                    '            if callback_log:\n'
                    '                callback_log(f"Giro: {valore_detto:2s} | Carta: {carta_str(carta)}\\n", "")\n\n',
                    ""),
                Sostituzione("giochi/D_Carcerato.py",
                    '                if callback_log:\n'
                    '                    callback_log(f"COINCIDENZA su {valore_detto}! PERSO.\\n", "warn")\n',
                    ""),
            ),
        ),
        Correzione(
            "Emetti lo snapshot finale con l'esito",
            "L'ultimo snapshot è la mossa della coincidenza: come negli altri giochi deve "
            "riportare l'esito.",
            (Sostituzione("giochi/D_Carcerato.py",
                "        if self.carte_rimaste == 0:\n"
                "            return GameResult(True, 0)\n"
                "        else:\n"
                "            return GameResult(False, self.carte_rimaste)",
                "        vinto = self.carte_rimaste == 0\n"
                "        if callback_snapshot:\n"
                '            esito = "VITTORIA!" if vinto else f"Perso: {self.carte_rimaste} carte rimaste"\n'
                "            callback_snapshot(self._build_snapshot(esito))\n"
                "        return GameResult(vinto, self.carte_rimaste)"),),
        ),
    ],

    "D_Edvige": [
        _togli_mossa("D_Edvige"),
        Correzione(
            "Uniforma il messaggio di esito",
            "Il messaggio di sconfitta usa un formato diverso dagli altri giochi.",
            (Sostituzione("giochi/D_Edvige.py",
                'f"Sconfitta: {rimasti} coperte"',
                'f"Perso: {rimasti} mazzetti coperti"'),),
        ),
    ],

    "D_Ferroviere": [
        Correzione(
            "Non segnalare una vittoria quando la partita viene interrotta",
            "Con STOP durante il primo round gioca() restituisce una vittoria: le "
            "statistiche contano come vinte le partite interrotte.",
            (
                Sostituzione("giochi/D_Ferroviere.py",
                    "        while True:\n            self.round_totali += 1\n",
                    "        interrotta = False\n        while True:\n            self.round_totali += 1\n"),
                Sostituzione("giochi/D_Ferroviere.py",
                    "                if stop_check and stop_check():\n                    break\n",
                    "                if stop_check and stop_check():\n"
                    "                    interrotta = True\n                    break\n"),
                Sostituzione("giochi/D_Ferroviere.py",
                    "            if not self.pozzo_destro:\n                break\n",
                    "            if interrotta or not self.pozzo_destro:\n                break\n"),
                Sostituzione("giochi/D_Ferroviere.py",
                    "        res =  self.round_totali - 1\n"
                    "        if res == 0:\n"
                    "            return GameResult(True, 0)\n"
                    "        else:\n"
                    '            return GameResult(False, res, "Round: ")\n',
                    "        res = self.round_totali - 1\n"
                    "        vinto = res == 0 and not interrotta\n"
                    "        valore = 0 if vinto else max(1, res)\n"
                    "        if callback_snapshot:\n"
                    '            esito = "VITTORIA!" if vinto else f"Perso: {valore} round in più"\n'
                    "            callback_snapshot(self._build_snapshot(esito))\n"
                    "        return GameResult(vinto, valore)\n"),
            ),
        ),
        Correzione(
            "Usa un intero per il contatore round_totali",
            "Lo snapshot emette una lista con una finta carta e il builder la disegna come "
            "carta «R15». Si aggiornano insieme lo snapshot e il builder grafico.",
            (
                Sostituzione("giochi/D_Ferroviere.py",
                    '        rt = getattr(self, "round_totali", 0)\n'
                    '        round_totali = [(str(rt),"")]\n', ""),
                Sostituzione("giochi/D_Ferroviere.py",
                    '"round_totali"  : round_totali,',
                    '"round_totali"  : self.round_totali,'),
                Sostituzione("giochi/D_Ferroviere.py",
                    '    round_totali_raw = data.get("round_totali", [])\n'
                    '    _round = round_totali_raw if isinstance(round_totali_raw, list) else []\n'
                    "    _carta_round = _round[-1] if _round else None\n"
                    "    _carta_round = ('R'+_carta_round[0],'')\n"
                    "    nodi.append({\n"
                    '        "carta": _carta_round,\n'
                    '        "x": margin_x + 3 * cw,\n'
                    '        "y": margin_y + ch * 5,\n'
                    '        "visibile": True,\n'
                    '        "cliccabile": False,\n'
                    '        "vuota": _carta_round is None,\n'
                    '        "size": (cw_px, ch_px),\n'
                    '        "depth": len(_round),\n'
                    "    })\n",
                    "    nodi.append({\n"
                    '        "tipo": "contatore",\n'
                    '        "label": "Round",\n'
                    '        "valore": data.get("round_totali", 0),\n'
                    '        "x": margin_x + 3 * cw,\n'
                    '        "y": margin_y + ch * 5,\n'
                    '        "visibile": True,\n'
                    '        "cliccabile": False,\n'
                    "    })\n"),
            ),
        ),
        Correzione(
            "Allinea tableau_spec ai dati dello snapshot",
            "tableau_spec dichiara la zona mazzo_completo, che lo snapshot non emette; "
            "lo snapshot emette carta_pensata, che non è dichiarata.",
            (Sostituzione("giochi/D_Ferroviere.py",
                '                "nome": "mazzo_completo",\n'
                '                "tipo": "pila",\n'
                '                "etichetta": "Mazzo Completo"',
                '                "nome": "carta_pensata",\n'
                '                "tipo": "pila",\n'
                '                "etichetta": "Carta Pensata"'),),
        ),
        Correzione(
            "Rimuovi callback_riga e il log da gioca()",
            "GameEngine non passa mai callback_riga: il blocco di log non viene mai eseguito.",
            (
                Sostituzione("giochi/D_Ferroviere.py",
                    "    def gioca(self,  stop_check=None, callback_riga=None, callback_snapshot=None):",
                    "    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:"),
                Sostituzione("giochi/D_Ferroviere.py",
                    "        :return: Numero totale di round eseguiti.\n",
                    "        :return: GameResult; valore = round in più rispetto al primo (0 = vittoria).\n"),
                Sostituzione("giochi/D_Ferroviere.py",
                    "            ncs = 0\n            ncd = 0\n            star = ''\n", ""),
                Sostituzione("giochi/D_Ferroviere.py",
                    "                    ncs += 1\n                    star = '*'\n", ""),
                Sostituzione("giochi/D_Ferroviere.py",
                    "                    ncd += 1\n                    star = ''\n", ""),
                Sostituzione("giochi/D_Ferroviere.py",
                    "\n\n                if self.ok_mostra and callback_riga:\n"
                    "                    callback_riga(\n"
                    '                        f"R: {self.round_totali} | Pensata: {cp:<3} | Alzata: {ca:<3} | S: {ncs} | D: {ncd} {star}\\n", "")\n',
                    ""),
            ),
        ),
        _togli_mossa("D_Ferroviere"),
    ],

    "D_Orologio": [
        Correzione(
            'Rimuovi il blocco if __name__ == "__main__"',
            "Il blocco usa la vecchia interfaccia (gioca() restituisce un GameResult, non "
            "una coppia) e contiene gli unici print() del file.",
            (Sostituzione("giochi/D_Orologio.py",
                '\n\nif __name__ == "__main__":\n'
                '    def _print_log(testo, tag=""): print(testo, end="")\n'
                "    g = Orologio(SEMI, VALORI52)\n"
                "    res, ric = g.gioca(callback_log=_print_log)\n"
                '    print(f"\\nFine: rimaste={res}, ricicli={ric}")\n',
                "\n"),),
        ),
        Correzione(
            "Uniforma il messaggio di esito",
            "Il messaggio finale usa VINTA e PERSA — rimaste N.",
            (Sostituzione("giochi/D_Orologio.py",
                'esito = "VINTA" if rimaste == 0 else f"PERSA — rimaste {rimaste}"',
                'esito = "VITTORIA!" if rimaste == 0 else f"Perso: {rimaste} carte rimaste"'),),
        ),
        Correzione(
            'Elimina la chiave "mossa" commentata in GIOCO_INFO',
            "È codice morto.",
            (Sostituzione("giochi/D_Orologio.py",
                '    # "mossa": {"etichetta": "Mossa", "tipo": "testo"}\n', ""),),
        ),
    ],

    "D_Otto": [
        Correzione(
            "Restituisci un GameResult anche quando la partita viene interrotta",
            "Con STOP il ciclo esce con break e gioca() restituisce None, che rompe media e "
            "istogramma.",
            (Sostituzione("giochi/D_Otto.py",
                '            emit(f"Mossa: tavolo riempito ({len(self._carte_tavolo())} carte)")\n',
                '            emit(f"Mossa: tavolo riempito ({len(self._carte_tavolo())} carte)")\n'
                "\n"
                "        rimaste = self.n_carte_totali - self.carte_eliminate\n"
                '        emit(f"Perso: {rimaste} carte rimaste")\n'
                "        return GameResult(vinto=False, valore=rimaste)\n"),),
        ),
        Correzione(
            "Uniforma i messaggi di esito",
            "La causa della sconfitta resta visibile come mossa, poi segue l'esito standard.",
            (
                Sostituzione("giochi/D_Otto.py",
                    'emit("VINTA — tavolo svuotato")', 'emit("VITTORIA!")'),
                Sostituzione("giochi/D_Otto.py",
                    '                emit("PERSA — tallone esaurito")\n',
                    '                emit("Tallone esaurito")\n'
                    '                emit(f"Perso: {self.n_carte_totali - self.carte_eliminate} carte rimaste")\n'),
                Sostituzione("giochi/D_Otto.py",
                    '                emit(f"PERSA — {carta_str(self.carta_pescata)} non si combina")\n',
                    '                emit(f"{carta_str(self.carta_pescata)} non si combina")\n'
                    '                emit(f"Perso: {self.n_carte_totali - self.carte_eliminate} carte rimaste")\n'),
            ),
        ),
        _togli_stock_waste("D_Otto"),
        _togli_mossa("D_Otto"),
    ],

    "D_Serpentone": [
        Correzione(
            "Rimuovi _mostra() e il print() di debug",
            "_mostra() stampa sul terminale e non viene più chiamato da nessuna parte.",
            (Sostituzione("giochi/D_Serpentone.py",
                "    def _mostra(self, msg=''):\n"
                "        if self.ok_mostra:\n"
                "            riga = ' '.join(carta_str(c) for c in self.mazzo)\n"
                "            prefix = f\"  {msg} \" if msg else '  '\n"
                '            print(f"{prefix}[{len(self.mazzo):2d}]  {riga}")\n\n',
                ""),),
        ),
        Correzione(
            "Rimuovi callback_log da gioca()",
            "GameEngine passa sempre callback_log=None.",
            (
                Sostituzione("giochi/D_Serpentone.py",
                    "    def gioca(self, stop_check=None, callback_log=None, callback_snapshot=None):",
                    "    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:"),
                Sostituzione("giochi/D_Serpentone.py",
                    "                if callback_log:\n"
                    '                    callback_log(f"Elimino {carta_str(c_prec)}", "info")\n\n',
                    ""),
            ),
        ),
        _togli_mossa("D_Serpentone"),
    ],

    "D_Strigoli": [
        Correzione(
            "Copia strigoli nello snapshot",
            "strigoli viene messo nello snapshot per riferimento: rivedendo il replay si vede "
            "sempre lo stato finale.",
            (Sostituzione("giochi/D_Strigoli.py",
                '                        "strigoli": getattr(self, "strigoli", {}),\n',
                "                        # strigoli[seme] = [[carta, flag], ...]; flag 1 = coperta, 0 = scoperta\n"
                '                        "strigoli": {\n'
                "                            seme: [list(slot) for slot in riga]\n"
                '                            for seme, riga in getattr(self, "strigoli", {}).items()\n'
                "                        },\n"),),
        ),
        Correzione(
            "Uniforma il messaggio di esito",
            "Il messaggio di sconfitta usa un formato diverso dagli altri giochi.",
            (Sostituzione("giochi/D_Strigoli.py",
                'f"Sconfitta: {coperte_rimaste} coperte"',
                'f"Perso: {coperte_rimaste} carte coperte"'),),
        ),
        _togli_stock_waste("D_Strigoli"),
        _togli_mossa("D_Strigoli"),
    ],

    "D_Tappeto": [
        _togli_mossa("D_Tappeto"),
        _togli_stock_waste("D_Tappeto"),
        Correzione(
            "Correggi il commento di conta_su_assi()",
            "Il commento dice che si sottrae 1 per seme, ma il codice conta tutte le carte "
            "sulle basi (ed è corretto così).",
            (Sostituzione("giochi/D_Tappeto.py",
                "        # Ogni base parte già con l'asso iniziale (non conquistato durante il gioco).\n"
                "        # Sottraiamo 1 per seme per contare solo le carte salite durante la partita.\n",
                "        # Conta tutte le carte sulle basi, assi iniziali compresi.\n"
                "        # La vittoria si ha quando questo valore è uguale a tot_carte.\n"),),
        ),
        Correzione(
            "Uniforma il messaggio di vittoria",
            "La sconfitta usa già il formato standard, la vittoria no.",
            (Sostituzione("giochi/D_Tappeto.py",
                'esito = "VINTA!" if is_vittoria', 'esito = "VITTORIA!" if is_vittoria'),),
        ),
    ],

    "D_Tre_a_tre": [
        Correzione(
            "Rimuovi mazzo_iniziale dallo snapshot",
            "Ogni snapshot contiene l'intero mazzo iniziale, ma nessun builder lo legge.",
            (
                Sostituzione("giochi/D_Tre_a_tre.py",
                    '                        "mazzo_iniziale": list(getattr(self, "mazzo_iniziale", [])),\n', ""),
                Sostituzione("giochi/D_Tre_a_tre.py",
                    "            # {\n"
                    '            #     "nome": "mazzo_iniziale",\n'
                    '            #     "tipo": "pila",\n'
                    '            #     "etichetta": "Mazzo Iniziale"\n'
                    "            # },\n", ""),
            ),
        ),
        Correzione(
            "Rinomina la classe D_tre_a_tre in TreATre",
            "Le classi sono in CamelCase senza prefisso, come Serpentone o Tappeto.",
            (
                Sostituzione("giochi/D_Tre_a_tre.py", "class D_tre_a_tre:", "class TreATre:"),
                Sostituzione("giochi/D_Tre_a_tre.py",
                    "GameEngine(game_class=D_tre_a_tre,", "GameEngine(game_class=TreATre,"),
            ),
        ),
        Correzione(
            "Emetti un solo snapshot finale",
            "Dopo l'esito viene emesso un secondo snapshot con etichetta vuota, che cancella "
            "il messaggio di esito.",
            (Sostituzione("giochi/D_Tre_a_tre.py",
                "        emit('VITTORIA' if rimaste == 0 else f'PERSA ({rimaste} carte)')\n"
                "\n"
                "        if callback_snapshot:\n"
                '            callback_snapshot(self._build_snapshot(""))\n',
                "        emit('VITTORIA!' if rimaste == 0 else f'Perso: {rimaste} carte rimaste')\n"),),
        ),
        _togli_stock_waste("D_Tre_a_tre"),
        _togli_mossa("D_Tre_a_tre"),
    ],

    "S_Aces_up": [
        Correzione(
            "Passa a GameEngine i valori scelti dall'utente",
            "GameEngine viene creato con VALORI52 anche con il mazzo da 40 carte. Oggi i "
            "risultati non cambiano (i valori da 40 hanno lo stesso ordine relativo), ma il "
            "codice dipende da questa coincidenza.",
            (
                Sostituzione("giochi/S_Aces_up.py",
                    "    engine = GameEngine(game_class=AcesUp, semi=SEMI, valori=VALORI52)\n\n", ""),
                Sostituzione("giochi/S_Aces_up.py",
                    "        return m\n\n    engine.run(\n",
                    "        return m\n\n"
                    "    engine = GameEngine(game_class=AcesUp, semi=SEMI, valori=valori)\n"
                    "    engine.run(\n"),
            ),
        ),
        Correzione(
            'Allinea GIOCO_INFO["nome"] al nome del file',
            "Il nome è S_Aces_Up, il file S_Aces_up.py.",
            (Sostituzione("giochi/S_Aces_up.py", '"nome": "S_Aces_Up",', '"nome": "S_Aces_up",'),),
        ),
        Correzione(
            "Emetti lo snapshot finale con l'esito",
            "gioca() termina senza snapshot di esito: l'ultimo è l'ultima mossa.",
            (Sostituzione("giochi/S_Aces_up.py",
                "        vittoria = (cr == 0)\n        return GameResult(vittoria, cr)\n",
                "        vittoria = (cr == 0)\n"
                '        emit("VITTORIA!" if vittoria else f"Perso: {cr} carte rimaste")\n'
                "        return GameResult(vittoria, cr)\n"),),
        ),
        Correzione(
            "Emetti il contatore mazzo come numero",
            "La zona mazzo è un contatore, ma lo snapshot contiene l'intera lista delle carte; "
            "il builder ne usa solo la lunghezza.",
            (Sostituzione("giochi/S_Aces_up.py",
                '                        "mazzo": list(self.mazzo),\n',
                '                        "mazzo": len(self.mazzo),\n'),),
        ),
        Correzione(
            "Rimuovi _mostra() e i print() di debug",
            "_mostra() stampa sul terminale; con ok_mostra=False (il valore passato da "
            "GameEngine) non fa nulla.",
            (
                Sostituzione("giochi/S_Aces_up.py",
                    "    def _mostra(self, op=''):\n"
                    "        if not self.ok_mostra:\n"
                    "            return\n"
                    "        if op:\n"
                    "            print(BORDO40, op)\n"
                    "        for k, col in enumerate(self.tableau):\n"
                    "            etichette = [v + s for v, s in col]\n"
                    '            print(f"  {len(col)}\\t{etichette}")\n'
                    '        print(f"  S:\\t{[v+s for v,s in self.scarti]}")\n\n', ""),
                Sostituzione("giochi/S_Aces_up.py",
                    "        self.tableau = [list(col) for col in tableau_ottimo]\n        self._mostra()\n",
                    "        self.tableau = [list(col) for col in tableau_ottimo]\n"),
            ),
        ),
        Correzione(
            "Salva il mazzo iniziale in self._mazzo_orig",
            "Il contratto prevede che __init__ conservi una copia del mazzo iniziale in "
            "self._mazzo_orig; AcesUp non lo fa.",
            (Sostituzione("giochi/S_Aces_up.py",
                "        self.tallone = list(self.mazzo)\n",
                "        self._mazzo_orig = list(self.mazzo)\n"
                "        self.tallone = list(self.mazzo)\n"),),
        ),
        _togli_mossa("S_Aces_up"),
    ],

    "S_Canfield": [
        Correzione(
            "Emetti lo snapshot finale con l'esito",
            "gioca() esce con tre return diversi e nessuno emette l'esito.",
            (
                Sostituzione("giochi/S_Canfield.py",
                    '        emit("Inizio")\n\n        while True:\n',
                    "        def fine(stato):\n"
                    '            """Emette l\'esito e restituisce il GameResult."""\n'
                    "            rimaste = 52 - sum(len(b) for b in stato[0])\n"
                    '            emit("VITTORIA!" if rimaste == 0 else f"Perso: {rimaste} carte rimaste")\n'
                    "            return GameResult(rimaste == 0, rimaste)\n\n"
                    '        emit("Inizio")\n\n        while True:\n'),
                Sostituzione("giochi/S_Canfield.py",
                    "            if stop_check and stop_check():\n"
                    "                return GameResult(False, 52 - sum(len(b) for b in stato[0]))\n\n"
                    "            if stato in visited_loop:\n"
                    "                return GameResult(False, 52 - sum(len(b) for b in stato[0]))\n",
                    "            if stop_check and stop_check():\n"
                    "                return fine(stato)\n\n"
                    "            if stato in visited_loop:\n"
                    "                return fine(stato)\n"),
                Sostituzione("giochi/S_Canfield.py",
                    "            if carte_su_basi == 52:\n                return GameResult(True, 0)\n",
                    "            if carte_su_basi == 52:\n                return fine(stato)\n"),
            ),
        ),
        Correzione(
            "Rimuovi callback_log da gioca()",
            "GameEngine passa sempre callback_log=None e il parametro non viene usato.",
            (Sostituzione("giochi/S_Canfield.py",
                "    def gioca(self, stop_check=None, callback_snapshot=None, callback_log=None):",
                "    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:"),),
        ),
        Correzione(
            "Documenta che __init__ non distribuisce le carte",
            "La distribuzione avviene in inizializza(), chiamata da gioca(): il comportamento "
            "è corretto ma non è scritto da nessuna parte.",
            (Sostituzione("giochi/S_Canfield.py",
                "    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):\n"
                "        self.SEMI      = semi\n",
                "    def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):\n"
                '        """\n'
                "        Prepara i parametri ma NON distribuisce le carte: lo fa inizializza(),\n"
                "        chiamata all'inizio di gioca(). GameEngine non chiama mai inizializza().\n"
                '        """\n'
                "        self.SEMI      = semi\n"),),
        ),
        _togli_stock_waste("S_Canfield"),
    ],

    "S_Cavadenti": [
        Correzione(
            "Usa la firma standard di gioca_n_partite_gui",
            "La funzione accetta anche callback_riga e callback_punto, che non fanno parte del "
            "contratto e non sono usati nel corpo.",
            (Sostituzione("giochi/S_Cavadenti.py",
                "        callback_partita=None,\n"
                "        callback_riga=None,\n"
                "        callback_stat=None,\n"
                "        callback_progresso=None,\n"
                "        callback_punto=None,\n",
                "        callback_partita=None,\n"
                "        callback_stat=None,\n"
                "        callback_progresso=None,\n"),),
        ),
        Correzione(
            "Dai un'etichetta comprensibile a n_round",
            "L'etichetta mostrata nella GUI è uguale alla chiave.",
            (Sostituzione("giochi/S_Cavadenti.py",
                '            "etichetta": "n_round",', '            "etichetta": "Re-deal massimi",'),),
        ),
        Correzione(
            "Uniforma il messaggio di vittoria",
            "La sconfitta usa già il formato standard, la vittoria no.",
            (Sostituzione("giochi/S_Cavadenti.py",
                'esito = "VINTO!" if vittoria', 'esito = "VITTORIA!" if vittoria'),),
        ),
        _togli_stock_waste("S_Cavadenti", rientro=20),
    ],

    "S_Coppie": [
        Correzione(
            "Correggi l'annotazione di ritorno di gioca()",
            "gioca() è annotata -> int ma restituisce sempre un GameResult.",
            (Sostituzione("giochi/S_Coppie.py",
                "    def gioca(self, stop_check=None, callback_snapshot=None) -> int:",
                "    def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:"),),
        ),
        Correzione(
            "Emetti sempre lo snapshot finale con l'esito",
            "Il messaggio di fine ha un formato diverso e non viene emesso se la partita "
            "viene interrotta con STOP.",
            (
                Sostituzione("giochi/S_Coppie.py",
                    "            if not mosse:\n"
                    "                msg = (\n"
                    '                    f"Fine: nessuna mossa possibile (rimaste {self.carte_rimaste} carte)"\n'
                    '                    if self.carte_rimaste > 0 else "VINTO!"\n'
                    "                )\n"
                    "                emit(msg)\n"
                    "                break\n",
                    "            if not mosse:\n                break\n"),
                Sostituzione("giochi/S_Coppie.py",
                    "        if self.carte_rimaste == 0:\n"
                    "            return GameResult(True, 0)\n"
                    "        else:\n"
                    "            return GameResult(False, self.carte_rimaste)\n",
                    "        vinto = self.carte_rimaste == 0\n"
                    '        emit("VITTORIA!" if vinto else f"Perso: {self.carte_rimaste} carte rimaste")\n'
                    "        return GameResult(vinto, self.carte_rimaste)\n"),
            ),
        ),
    ],

    "S_Piramide": [
        Correzione(
            "Emetti lo snapshot finale con l'esito",
            "gioca() termina senza snapshot di esito: l'ultimo è l'ultima mossa.",
            (Sostituzione("giochi/S_Piramide.py",
                "        res = self.carte_restanti()\n"
                "        if res == 0:\n"
                "            return GameResult(True, 0)\n"
                "        else:\n"
                "            return GameResult(False, res)\n",
                "        res = self.carte_restanti()\n"
                '        emit("VITTORIA!" if res == 0 else f"Perso: {res} carte rimaste")\n'
                "        return GameResult(res == 0, res)\n"),),
        ),
        Correzione(
            "Togli la zona mazzo da tableau_spec",
            "La zona è dichiarata ma lo snapshot non la emette e il builder non la legge.",
            (Sostituzione("giochi/S_Piramide.py",
                '            {"nome": "mazzo",          "tipo": "pila",      "etichetta": "Mazzo"},\n', ""),),
        ),
        Correzione(
            "Rendi mazzo_fisso facoltativo in __init__",
            "Con mazzo_fisso=None il costruttore fallisce; il contratto prevede che il gioco "
            "crei un mazzo se non lo riceve.",
            (Sostituzione("giochi/S_Piramide.py",
                "        self.mazzo     = list(mazzo_fisso)\n",
                "        if mazzo_fisso:\n"
                "            self.mazzo = [tuple(c) for c in mazzo_fisso]\n"
                "        else:\n"
                "            self.mazzo = list(itertools.product(valori, semi))\n"
                "            random.shuffle(self.mazzo)\n"),),
        ),
        _togli_mossa("S_Piramide"),
    ],

    "S_Stella": [
        Correzione(
            "Uniforma il messaggio di esito",
            "Il messaggio finale usa un formato diverso dagli altri giochi.",
            (Sostituzione("giochi/S_Stella.py",
                'emit("VINTO! 🎉" if res == 0 else f"Fine partita – rimaste: {res}")',
                'emit("VITTORIA!" if res == 0 else f"Perso: {res} carte rimaste")'),),
        ),
        Correzione(
            "Togli la zona mazzo da tableau_spec",
            "La zona è dichiarata ma lo snapshot non la emette e il builder non la legge.",
            (Sostituzione("giochi/S_Stella.py",
                '            {"nome": "cornice",  "tipo": "pila", "etichetta": "Cornice"},\n'
                '            {"nome": "mazzo",    "tipo": "pila", "etichetta": "Mazzo"}\n',
                '            {"nome": "cornice",  "tipo": "pila", "etichetta": "Cornice"},\n'),),
        ),
        _togli_mossa("S_Stella"),
    ],
}
