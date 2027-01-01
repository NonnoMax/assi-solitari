"""
Testi dei tutorial per gioco (Markdown), assemblati da tools/genera_tutorial.py.

Ogni voce di GIOCHI ha sottotitolo, priorità, tempo stimato, eventuali "nota"
e "manuale" e la lista "passi" di tuple (titolo, perché, codice attuale,
correzione). I passi devono corrispondere uno a uno, nello stesso ordine e con
lo stesso titolo, alle correzioni di tools/correzioni.py: se si cambia il
catalogo va cambiato anche questo file.
"""

PULIZIA_MOSSA = (
    "Rimuovi la chiave `\"mossa\"` da `GIOCO_INFO`",
    "La mossa è un campo dello snapshot, non un parametro: nessuna parte del "
    "programma legge `GIOCO_INFO[\"mossa\"]`.",
    '    "mossa": {"etichetta": "Mossa", "tipo": "testo"}',
    "# Elimina l'intera riga (e la virgola che la precede, se resta in fondo al dict).",
)

PULIZIA_STOCK = (
    "Elimina le righe `stock`/`waste` commentate",
    "Sono residui della versione precedente: il formato standard non le prevede "
    "e i commenti fanno pensare che servano ancora.",
    '                # "stock": {"data": []},\n                # "waste": {"data": []},',
    "# Elimina le due righe commentate da _build_snapshot().",
)

GIOCHI = {
    "D_Carcerato": {
        "sottotitolo": "Contatore del valore recitato, parametro di log inutilizzato ed esito finale",
        "priorita": "Media", "tempo": "20 min",
        "passi": [
            ("Usa un contatore standard per il valore recitato",
             "Lo snapshot emette `carta_n` come dizionario, mentre `tableau_spec` dichiara "
             "la zona `conteggio_n`. I contatori devono essere un valore semplice. "
             "Il builder grafico legge proprio il dizionario, quindi va aggiornato insieme.",
             '''"carta_n": {  # ← dict invece di lista
    "tipo": "contatore",
    "label": "Recitato",
    "valore": self.VALORI[self.conteggio_n],  # es. "7", "J", "K"
},''',
             '''# giochi/D_Carcerato.py, in _build_snapshot():
"conteggio_n": self.VALORI[self.conteggio_n],   # stringa, es. "7", "J", "K"

# giochi/D_Carcerato.py, in disegna_tavolo(): sostituisci tutto il blocco
# della zona "carta_n" (if/else) con un contatore standard:
nodi.append({
    "tipo": "contatore",
    "label": "Recitato",
    "valore": data.get("conteggio_n", ""),
    "x": start_x,
    "y": start_y,
    "visibile": True,
    "cliccabile": False,
    "size": (cw_px, ch_px),
})'''),
            ("Rimuovi `callback_log` da `gioca()`",
             "`GameEngine` passa sempre `callback_log=None`: le righe che lo usano non "
             "vengono mai eseguite.",
             '''def gioca(self, stop_check=None, callback_snapshot=None, callback_log=None):
    ...
    if callback_log:
        callback_log(f"Giro: {valore_detto:2s} | Carta: {carta_str(carta)}\\n", "")
    ...
        if callback_log:
            callback_log(f"COINCIDENZA su {valore_detto}! PERSO.\\n", "warn")''',
             '''def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:
    # Elimina i due blocchi "if callback_log: ..." e la riga :param callback_log:
    # dalla docstring.'''),
            ("Emetti lo snapshot finale con l'esito",
             "L'ultimo snapshot è oggi la mossa della coincidenza (es. `COINCIDENZA: 3♠ == 3`). "
             "Come negli altri giochi, l'ultimo snapshot deve riportare l'esito.",
             '''if self.carte_rimaste == 0:
    return GameResult(True, 0)
else:
    return GameResult(False, self.carte_rimaste)''',
             '''vinto = self.carte_rimaste == 0
if callback_snapshot:
    esito = "VITTORIA!" if vinto else f"Perso: {self.carte_rimaste} carte rimaste"
    callback_snapshot(self._build_snapshot(esito))
return GameResult(vinto, self.carte_rimaste)'''),
        ],
        "manuale": ["Nella tab Partita il contatore «Recitato» mostra il valore pronunciato."],
    },

    "D_Edvige": {
        "nuovo": True,
        "sottotitolo": "Pulizia di GIOCO_INFO e messaggio di esito standard",
        "priorita": "Bassa", "tempo": "10 min",
        "passi": [
            PULIZIA_MOSSA,
            ("Uniforma il messaggio di esito",
             "Il messaggio di sconfitta usa un formato diverso dagli altri giochi.",
             '''esito_str = "VITTORIA!" if vittoria else f"Sconfitta: {rimasti} coperte"''',
             '''esito_str = "VITTORIA!" if vittoria else f"Perso: {rimasti} mazzetti coperti"'''),
        ],
        "nota": "La funzione di modulo `rappresenta_edvige()` è ammessa dalla struttura comune: non va spostata.",
    },

    "D_Ferroviere": {
        "sottotitolo": "STOP segnalato come vittoria, contatore dei round e pulizia del log",
        "priorita": "Alta", "tempo": "30 min",
        "passi": [
            ("Non segnalare una vittoria quando la partita viene interrotta",
             "Se l'utente preme STOP durante il primo round, il ciclo interno si interrompe, "
             "`pozzo_destro` è vuoto e il ciclo esterno termina: `res = round_totali - 1` vale 0 "
             "e `gioca()` restituisce una vittoria. Le statistiche contano come vinte le partite "
             "interrotte.",
             '''while self.pozzo_centrale:
    if stop_check and stop_check():
        break
    ...
if not self.pozzo_destro:
    break
...
res =  self.round_totali - 1
if res == 0:
    return GameResult(True, 0)
else:
    return GameResult(False, res, "Round: ")''',
             '''interrotta = False
while True:
    ...
    while self.pozzo_centrale:
        if stop_check and stop_check():
            interrotta = True
            break
        ...
    if interrotta or not self.pozzo_destro:
        break
    ...

res = self.round_totali - 1
vinto = res == 0 and not interrotta
valore = 0 if vinto else max(1, res)
if callback_snapshot:
    esito = "VITTORIA!" if vinto else f"Perso: {valore} round in più"
    callback_snapshot(self._build_snapshot(esito))
return GameResult(vinto, valore)'''),
            ("Usa un intero per il contatore `round_totali`",
             "Lo snapshot emette `[(str(rt), \"\")]`, una lista con una finta carta, e il builder "
             "la disegna come carta «R15». I contatori devono essere un numero.",
             '''rt = getattr(self, "round_totali", 0)
round_totali = [(str(rt),"")]
...
"round_totali"  : round_totali,''',
             '''# giochi/D_Ferroviere.py, in _build_snapshot():
"round_totali": self.round_totali,

# giochi/D_Ferroviere.py, in disegna_tavolo(): sostituisci il blocco
# della zona "round_totali" con un contatore standard:
nodi.append({
    "tipo": "contatore",
    "label": "Round",
    "valore": data.get("round_totali", 0),
    "x": margin_x + 3 * cw,
    "y": margin_y + ch * 5,
    "visibile": True,
    "cliccabile": False,
})'''),
            ("Allinea `tableau_spec` ai dati dello snapshot",
             "`tableau_spec` dichiara la zona `mazzo_completo`, che lo snapshot non emette e il "
             "builder non disegna (il codice è commentato). Lo snapshot emette invece "
             "`carta_pensata`, letta dal builder ma non dichiarata.",
             '''{
    "nome": "mazzo_completo",
    "tipo": "pila",
    "etichetta": "Mazzo Completo"
}''',
             '''{
    "nome": "carta_pensata",
    "tipo": "pila",
    "etichetta": "Carta Pensata"
}
# In disegna_tavolo() elimina anche il blocco commentato "mazzo_completo".'''),
            ("Rimuovi `callback_riga` e il log da `gioca()`",
             "`GameEngine` non passa mai `callback_riga`: il blocco di log non viene mai eseguito.",
             '''def gioca(self,  stop_check=None, callback_riga=None, callback_snapshot=None):
    ...
    if self.ok_mostra and callback_riga:
        callback_riga(
            f"R: {self.round_totali} | Pensata: {cp:<3} | ...", "")''',
             '''def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:
    # Elimina il blocco "if self.ok_mostra and callback_riga: ..." e le
    # variabili usate solo lì (ncs, ncd, star). Aggiorna la docstring:
    # gioca() restituisce un GameResult, non il numero di round.'''),
            PULIZIA_MOSSA,
        ],
    },

    "D_Orologio": {
        "sottotitolo": "Blocco __main__ non funzionante e messaggio di esito",
        "priorita": "Bassa", "tempo": "10 min",
        "passi": [
            ("Rimuovi il blocco `if __name__ == \"__main__\"`",
             "Il blocco usa la vecchia interfaccia: `gioca()` restituisce un `GameResult`, quindi "
             "`res, ric = g.gioca(...)` fallisce. Contiene anche gli unici `print()` del file.",
             '''if __name__ == "__main__":
    def _print_log(testo, tag=""): print(testo, end="")
    g = Orologio(SEMI, VALORI52)
    res, ric = g.gioca(callback_log=_print_log)
    print(f"\\nFine: rimaste={res}, ricicli={ric}")''',
             '''# Elimina l'intero blocco. Per provare il gioco da riga di comando usa:
#   .venv/bin/python -m tools.verifica_struttura D_Orologio'''),
            ("Uniforma il messaggio di esito",
             "Il messaggio finale usa `VINTA` e `PERSA — rimaste N`.",
             '''esito = "VINTA" if rimaste == 0 else f"PERSA — rimaste {rimaste}"''',
             '''esito = "VITTORIA!" if rimaste == 0 else f"Perso: {rimaste} carte rimaste"'''),
            ("Elimina la chiave `\"mossa\"` commentata in `GIOCO_INFO`",
             "È codice morto, come la stessa chiave non commentata negli altri giochi.",
             '''    # "mossa": {"etichetta": "Mossa", "tipo": "testo"}''',
             "# Elimina la riga."),
        ],
        "nota": "Lo snapshot piatto (`tipo: \"orologio\"`) è un'eccezione documentata: lo disegna "
                "il renderer circolare `_TavoloOrologio`. Non convertirlo al formato `zones/tableau`.",
    },

    "D_Otto": {
        "sottotitolo": "gioca() restituisce None con STOP, messaggi di esito e pulizia",
        "priorita": "Alta", "tempo": "15 min",
        "passi": [
            ("Restituisci un `GameResult` anche quando la partita viene interrotta",
             "Con STOP il ciclo `while True` esce con `break` e la funzione termina senza `return`: "
             "`gioca()` restituisce `None`. `GameEngine` lo tratta come un risultato con valore "
             "`None`, che rompe media e istogramma.",
             '''while True:
    if stop_check and stop_check():
        break
    ...
# fine di gioca(): nessun return dopo il ciclo''',
             '''# In fondo a gioca(), dopo il ciclo while:
rimaste = self.n_carte_totali - self.carte_eliminate
emit(f"Perso: {rimaste} carte rimaste")
return GameResult(vinto=False, valore=rimaste)'''),
            ("Uniforma i messaggi di esito",
             "I messaggi finali sono `VINTA — tavolo svuotato` e `PERSA — ...`. La causa della "
             "sconfitta resta visibile come mossa, poi segue l'esito standard.",
             '''emit("VINTA — tavolo svuotato")
...
emit("PERSA — tallone esaurito")
...
emit(f"PERSA — {carta_str(self.carta_pescata)} non si combina")''',
             '''emit("VITTORIA!")
...
emit("Tallone esaurito")
emit(f"Perso: {self.n_carte_totali - self.carte_eliminate} carte rimaste")
...
emit(f"{carta_str(self.carta_pescata)} non si combina")
emit(f"Perso: {self.n_carte_totali - self.carte_eliminate} carte rimaste")'''),
            PULIZIA_STOCK,
            PULIZIA_MOSSA,
        ],
    },

    "D_Serpentone": {
        "sottotitolo": "Ultima pulizia: print() di debug, parametro di log e GIOCO_INFO",
        "priorita": "Bassa", "tempo": "10 min",
        "passi": [
            ("Rimuovi `_mostra()` e il `print()` di debug",
             "`_mostra()` stampa sul terminale e non viene più chiamato da nessuna parte.",
             '''def _mostra(self, msg=''):
    if self.ok_mostra:
        riga = ' '.join(carta_str(c) for c in self.mazzo)
        prefix = f"  {msg} " if msg else '  '
        print(f"{prefix}[{len(self.mazzo):2d}]  {riga}")''',
             "# Elimina l'intero metodo."),
            ("Rimuovi `callback_log` da `gioca()`",
             "`GameEngine` passa sempre `callback_log=None`.",
             '''def gioca(self, stop_check=None, callback_log=None, callback_snapshot=None):
    ...
    if callback_log:
        callback_log(f"Elimino {carta_str(c_prec)}", "info")''',
             '''def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:
    # Elimina il blocco "if callback_log: ..."'''),
            PULIZIA_MOSSA,
        ],
        "nota": "La chiave `evidenziati` nello snapshot è un suggerimento per il disegno, non una zona: "
                "è ammessa. Le carte di `mazzo` sono stringhe (`\"5♣\"`) invece di tuple: è "
                "una differenza nota, che si può uniformare solo aggiornando anche "
                "`disegna_tavolo()`.",
    },

    "D_Strigoli": {
        "sottotitolo": "Snapshot che cambiano dopo l'emissione: il replay mostra sempre lo stato finale",
        "priorita": "Alta", "tempo": "15 min",
        "passi": [
            ("Copia `strigoli` nello snapshot",
             "`strigoli` viene messo nello snapshot per riferimento. La verifica mostra che 27 "
             "snapshot su 29 cambiano dopo essere stati emessi: rivedendo il replay si vede "
             "sempre lo stato finale.",
             '''"strigoli": getattr(self, "strigoli", {}),''',
             '''# strigoli[seme] = [[carta, flag], ...] con flag 1 = coperta, 0 = scoperta
"strigoli": {
    seme: [list(slot) for slot in riga]
    for seme, riga in getattr(self, "strigoli", {}).items()
},'''),
            ("Uniforma il messaggio di esito",
             "Il messaggio di sconfitta usa un formato diverso dagli altri giochi.",
             '''esito_str = "VITTORIA!" if vittoria else f"Sconfitta: {coperte_rimaste} coperte"''',
             '''esito_str = "VITTORIA!" if vittoria else f"Perso: {coperte_rimaste} carte coperte"'''),
            PULIZIA_STOCK,
            PULIZIA_MOSSA,
        ],
    },

    "D_Tappeto": {
        "sottotitolo": "Pulizia: GIOCO_INFO, righe commentate, commento errato e messaggio di esito",
        "priorita": "Bassa", "tempo": "10 min",
        "passi": [
            PULIZIA_MOSSA,
            PULIZIA_STOCK,
            ("Correggi il commento di `conta_su_assi()`",
             "Il commento dice che si sottrae 1 per seme, ma il codice conta tutte le carte sulle "
             "basi, assi iniziali compresi (ed è corretto così).",
             '''def conta_su_assi(self):
    # Ogni base parte già con l'asso iniziale (non conquistato durante il gioco).
    # Sottraiamo 1 per seme per contare solo le carte salite durante la partita.
    return sum(len(v) for v in self.assi.values())''',
             '''def conta_su_assi(self):
    # Conta tutte le carte sulle basi, assi iniziali compresi.
    # La vittoria si ha quando questo valore è uguale a tot_carte.
    return sum(len(v) for v in self.assi.values())'''),
            ("Uniforma il messaggio di vittoria",
             "La sconfitta usa già il formato standard, la vittoria no.",
             '''esito = "VINTA!" if is_vittoria else f"Perso: {rimaste} carte rimaste"''',
             '''esito = "VITTORIA!" if is_vittoria else f"Perso: {rimaste} carte rimaste"'''),
        ],
    },

    "D_Tre_a_tre": {
        "sottotitolo": "mazzo_iniziale nello snapshot, nome della classe e doppio snapshot finale",
        "priorita": "Media", "tempo": "20 min",
        "passi": [
            ("Rimuovi `mazzo_iniziale` dallo snapshot",
             "Ogni snapshot contiene l'intero mazzo iniziale, ma nessun builder lo legge. "
             "`self.mazzo_iniziale` resta in `__init__`, dove serve a `gioca()`.",
             '''"mazzo_iniziale": list(getattr(self, "mazzo_iniziale", [])),''',
             '''# Elimina la riga da _build_snapshot() e la zona commentata "mazzo_iniziale"
# in tableau_spec.'''),
            ("Rinomina la classe `D_tre_a_tre` in `TreATre`",
             "Le classi sono in CamelCase senza prefisso, come `Serpentone` o `Tappeto`.",
             '''class D_tre_a_tre:
...
engine = GameEngine(game_class=D_tre_a_tre, ...)''',
             '''class TreATre:
...
engine = GameEngine(game_class=TreATre, ...)'''),
            ("Emetti un solo snapshot finale",
             "Dopo l'esito viene emesso un secondo snapshot con etichetta vuota, che diventa "
             "l'ultimo e cancella il messaggio di esito.",
             '''emit('VITTORIA' if rimaste == 0 else f'PERSA ({rimaste} carte)')

if callback_snapshot:
    callback_snapshot(self._build_snapshot(""))''',
             '''emit('VITTORIA!' if rimaste == 0 else f'Perso: {rimaste} carte rimaste')'''),
            PULIZIA_STOCK,
            PULIZIA_MOSSA,
        ],
    },

    "S_Aces_up": {
        "sottotitolo": "Valori del mazzo fissi, nome del gioco, snapshot finale, _mazzo_orig e pulizia",
        "priorita": "Bassa", "tempo": "20 min",
        "passi": [
            ("Passa a `GameEngine` i valori scelti dall'utente",
             "`GameEngine` viene creato con `VALORI52` prima di leggere il parametro `mazzo`, quindi "
             "con il mazzo da 40 carte la classe riceve valori diversi da quelli del mazzo. Oggi i "
             "risultati non cambiano, perché i valori da 40 hanno lo stesso ordine relativo di "
             "quelli da 52, ma il codice dipende da questa coincidenza.",
             '''engine = GameEngine(game_class=AcesUp, semi=SEMI, valori=VALORI52)

valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52''',
             '''valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52
...
engine = GameEngine(game_class=AcesUp, semi=SEMI, valori=valori)'''),
            ("Allinea `GIOCO_INFO[\"nome\"]` al nome del file",
             "Il nome è `S_Aces_Up`, il file `S_Aces_up.py`.",
             '''"nome": "S_Aces_Up",''',
             '''"nome": "S_Aces_up",'''),
            ("Emetti lo snapshot finale con l'esito",
             "`gioca()` termina senza snapshot di esito: l'ultimo è l'ultima mossa.",
             '''cr = sum(len(col) for col in self.tableau) - 4
vittoria = (cr == 0)
return GameResult(vittoria, cr)''',
             '''cr = sum(len(col) for col in self.tableau) - 4
vittoria = (cr == 0)
emit("VITTORIA!" if vittoria else f"Perso: {cr} carte rimaste")
return GameResult(vittoria, cr)'''),
            ("Emetti il contatore `mazzo` come numero",
             "La zona `mazzo` è un contatore, ma lo snapshot contiene l'intera lista delle carte. "
             "Il builder ne usa solo la lunghezza.",
             '''"mazzo": list(self.mazzo),''',
             '''"mazzo": len(self.mazzo),'''),
            ("Rimuovi `_mostra()` e i `print()` di debug",
             "`_mostra()` stampa sul terminale; con `ok_mostra=False` (il valore passato da "
             "`GameEngine`) non fa nulla.",
             '''def _mostra(self, op=''):
    if not self.ok_mostra:
        return
    ...
        print(...)
...
self._mostra()''',
             '''# Elimina il metodo _mostra() e la sua unica chiamata in fondo a
# _applica_tableau_ottimo(). Se ok_mostra non serve più, toglilo da __init__.'''),
            ("Salva il mazzo iniziale in `self._mazzo_orig`",
             "Il contratto prevede che `__init__` conservi una copia del mazzo iniziale in "
             "`self._mazzo_orig`; `AcesUp` non lo fa.",
             '''self.tallone = list(self.mazzo)''',
             '''self._mazzo_orig = list(self.mazzo)
self.tallone = list(self.mazzo)'''),
            PULIZIA_MOSSA,
        ],
        "nota": "Le funzioni di modulo del backtracking (`_dfs_turno`, `risolvi_turno`, ...) sono "
                "ammesse dalla struttura comune: il vecchio passo che le spostava nella classe non è "
                "più richiesto.",
    },

    "S_Canfield": {
        "sottotitolo": "Esito finale, parametro di log inutilizzato e documentazione di inizializza()",
        "priorita": "Media", "tempo": "20 min",
        "passi": [
            ("Emetti lo snapshot finale con l'esito",
             "`gioca()` esce con tre `return` diversi e nessuno emette l'esito: l'ultimo snapshot "
             "è la mossa, es. `('GIRA',)`.",
             '''if stop_check and stop_check():
    return GameResult(False, 52 - sum(len(b) for b in stato[0]))

if stato in visited_loop:
    return GameResult(False, 52 - sum(len(b) for b in stato[0]))
...
if carte_su_basi == 52:
    return GameResult(True, 0)''',
             '''def fine(stato):
    """Emette l'esito e restituisce il GameResult."""
    rimaste = 52 - sum(len(b) for b in stato[0])
    emit("VITTORIA!" if rimaste == 0 else f"Perso: {rimaste} carte rimaste")
    return GameResult(rimaste == 0, rimaste)

...
if stop_check and stop_check():
    return fine(stato)

if stato in visited_loop:
    return fine(stato)
...
if carte_su_basi == 52:
    return fine(stato)'''),
            ("Rimuovi `callback_log` da `gioca()`",
             "`GameEngine` passa sempre `callback_log=None` e il parametro non viene usato.",
             '''def gioca(self, stop_check=None, callback_snapshot=None, callback_log=None):''',
             '''def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:'''),
            ("Documenta che `__init__` non distribuisce le carte",
             "La distribuzione avviene in `inizializza()`, chiamata da `gioca()`. Il comportamento "
             "è corretto ma non è scritto da nessuna parte.",
             '''def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
    self.SEMI      = semi''',
             '''def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
    """
    Prepara i parametri ma NON distribuisce le carte: lo fa inizializza(),
    chiamata all'inizio di gioca(). GameEngine non chiama mai inizializza().
    """
    self.SEMI      = semi'''),
            PULIZIA_STOCK,
        ],
        "nota": "Non serve copiare `self.basi` nello snapshot: lo stato è immutabile e viene "
                "ricaricato a ogni emissione, e la verifica conferma che gli snapshot non cambiano.",
    },

    "S_Cavadenti": {
        "sottotitolo": "Firma non standard di gioca_n_partite_gui ed etichetta del parametro n_round",
        "priorita": "Media", "tempo": "15 min",
        "passi": [
            ("Usa la firma standard di `gioca_n_partite_gui`",
             "La funzione accetta anche `callback_riga` e `callback_punto`, che non fanno parte "
             "del contratto. `core/runner.py` li passa solo per compatibilità con i giochi vecchi.",
             '''def gioca_n_partite_gui(
        params,
        callback_partita=None,
        callback_riga=None,
        callback_stat=None,
        callback_progresso=None,
        callback_punto=None,
        callback_distribuzione=None,
        callback_mazzo_vinto=None,
        callback_fine=None,
        stop_flag=None,
) -> None:''',
             '''def gioca_n_partite_gui(
        params,
        callback_partita=None, callback_stat=None,
        callback_progresso=None, callback_distribuzione=None,
        callback_mazzo_vinto=None, callback_fine=None,
        stop_flag=None,
) -> None:
    # callback_riga e callback_punto non sono usati nel corpo: basta
    # toglierli dalla firma.'''),
            ("Dai un'etichetta comprensibile a `n_round`",
             "L'etichetta mostrata nella GUI è uguale alla chiave. La chiave `n_round` resta: "
             "indica i re-deal consentiti, che è un concetto diverso dal look-ahead.",
             '''"chiave": "n_round",
"etichetta": "n_round",''',
             '''"chiave": "n_round",
"etichetta": "Re-deal massimi",'''),
            ("Uniforma il messaggio di vittoria",
             "La sconfitta usa già il formato standard, la vittoria no.",
             '''esito = "VINTO!" if vittoria else f"Perso: {rimaste} carte rimaste"''',
             '''esito = "VITTORIA!" if vittoria else f"Perso: {rimaste} carte rimaste"'''),
            PULIZIA_STOCK,
        ],
    },

    "S_Coppie": {
        "sottotitolo": "Annotazione di ritorno di gioca() ed esito finale",
        "priorita": "Media", "tempo": "15 min",
        "passi": [
            ("Correggi l'annotazione di ritorno di `gioca()`",
             "`gioca()` è annotata `-> int` ma restituisce sempre un `GameResult`.",
             '''def gioca(self, stop_check=None, callback_snapshot=None) -> int:''',
             '''def gioca(self, stop_check=None, callback_snapshot=None) -> GameResult:'''),
            ("Emetti sempre lo snapshot finale con l'esito",
             "Il messaggio di fine viene emesso solo quando non ci sono più mosse e ha un formato "
             "diverso (`Fine: nessuna mossa possibile (rimaste N carte)`, `VINTO!`). Se la partita "
             "viene interrotta con STOP non viene emesso nulla.",
             '''mosse = self._get_mosse_possibili()
if not mosse:
    msg = (
        f"Fine: nessuna mossa possibile (rimaste {self.carte_rimaste} carte)"
        if self.carte_rimaste > 0 else "VINTO!"
    )
    emit(msg)
    break
...
if self.carte_rimaste == 0:
    return GameResult(True, 0)
else:
    return GameResult(False, self.carte_rimaste)''',
             '''mosse = self._get_mosse_possibili()
if not mosse:
    break
...
# dopo il ciclo while:
vinto = self.carte_rimaste == 0
emit("VITTORIA!" if vinto else f"Perso: {self.carte_rimaste} carte rimaste")
return GameResult(vinto, self.carte_rimaste)'''),
        ],
    },

    "S_Piramide": {
        "nuovo": True,
        "sottotitolo": "Esito finale, zona non usata in tableau_spec e mazzo_fisso obbligatorio",
        "priorita": "Media", "tempo": "20 min",
        "passi": [
            ("Emetti lo snapshot finale con l'esito",
             "`gioca()` termina senza snapshot di esito: l'ultimo è l'ultima mossa (es. "
             "`Pesca dal tallone`).",
             '''res = self.carte_restanti()
if res == 0:
    return GameResult(True, 0)
else:
    return GameResult(False, res)''',
             '''res = self.carte_restanti()
emit("VITTORIA!" if res == 0 else f"Perso: {res} carte rimaste")
return GameResult(res == 0, res)'''),
            ("Togli la zona `mazzo` da `tableau_spec`",
             "La zona è dichiarata ma lo snapshot non la emette e `disegna_tavolo()` non la "
             "legge.",
             '''{"nome": "mazzo",          "tipo": "pila",      "etichetta": "Mazzo"},''',
             "# Elimina la riga dalla lista \"zone\"."),
            ("Rendi `mazzo_fisso` facoltativo in `__init__`",
             "Con `mazzo_fisso=None` il costruttore fallisce (`list(None)`). `GameEngine` passa "
             "sempre un mazzo, ma il contratto prevede che il gioco ne crei uno se non lo riceve: "
             "serve per provarlo da solo.",
             '''def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
    self.mazzo     = list(mazzo_fisso)''',
             '''def __init__(self, semi, valori, lookahead=2, mazzo_fisso=None):
    if mazzo_fisso:
        self.mazzo = [tuple(c) for c in mazzo_fisso]
    else:
        self.mazzo = list(itertools.product(valori, semi))
        random.shuffle(self.mazzo)'''),
            PULIZIA_MOSSA,
        ],
    },

    "S_Stella": {
        "nuovo": True,
        "sottotitolo": "Messaggio di esito, zona non usata in tableau_spec e GIOCO_INFO",
        "priorita": "Bassa", "tempo": "10 min",
        "passi": [
            ("Uniforma il messaggio di esito",
             "Il messaggio finale usa un formato diverso dagli altri giochi.",
             '''emit("VINTO! 🎉" if res == 0 else f"Fine partita – rimaste: {res}")''',
             '''emit("VITTORIA!" if res == 0 else f"Perso: {res} carte rimaste")'''),
            ("Togli la zona `mazzo` da `tableau_spec`",
             "La zona è dichiarata ma lo snapshot non la emette e `disegna_tavolo()` non la legge.",
             '''{"nome": "mazzo",    "tipo": "pila", "etichetta": "Mazzo"}''',
             "# Elimina la riga dalla lista \"zone\" (e la virgola rimasta alla riga precedente)."),
            PULIZIA_MOSSA,
        ],
        "nota": "Il generatore `_genera_mazzo_stella()` (due mazzi senza assi) è ammesso: viene "
                "passato a `engine.run()` come `generator_fn`.",
    },
}
