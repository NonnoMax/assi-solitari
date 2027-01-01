"""
ui/wizard_scaffold.py
=====================

Wizard per generare lo scaffold di un nuovo gioco compatibile
con l'Analizzatore Solitari (standard GameEngine).

Produce:
  - import corretti (GameEngine, GameResult, ...)
  - GIOCO_INFO completo con OutputConfigBuilder + tableau_spec + "mossa"
  - classe gioco con __init__, _build_snapshot(), gioca()
  - gioca_n_partite_gui() con GameEngine.run()
  - disegna_tavolo(), che disegna la scheda Partita

Aperto da: Strumenti -> Wizard Nuovo Gioco…
"""

import copy
import html
import json
import re
import textwrap
import sys
import os

from PyQt6.QtWidgets import (
    QGridLayout,
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QSplitter,
    QLineEdit, QCheckBox, QPushButton, QMessageBox,
    QApplication, QLabel, QGroupBox, QScrollArea, QFrame,
    QWidget, QComboBox, QToolButton, QTabWidget, QSpinBox, QTextBrowser, QListWidget,
    QPlainTextEdit, QMenuBar,
)
from PyQt6.QtGui import QFont, QFontMetrics, QColor, QSyntaxHighlighter, QTextCharFormat, QPainter
from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, QRegularExpression, pyqtSignal, QRect, QSize

from ui.palette import (
    BG, PANEL, PANEL2, ACCENT, ACCENT2, WARN, AMBER, TEXT, MUTED, BORDER, CODE_STR, trasparente, mescola,
    stile_pannello,
)

from ui import analisi_gioco, glossario_mosse
from ui.tableau_designer import TableauDesignerWidget, CanvasItem
from ui.gioca_partita import regola_a_pulsante
from ui.dialogo_pulsante import DialogoPulsante
from core import alternative, giochi_installati, percorsi
from core.azioni_pulsante import componi
from core.configurazione_wizard import (
    DISTRIB_PREDEFINITA, METRICHE, MOSSE_PREDEFINITE, TIPI_PARAMETRO, ZONE_PREDEFINITE, aiuto, passo,
    con_tavolo_predefinito, conteggi_possibili, elementi_predefiniti, ha_tavolo_predefinito,
    nome_libero, riga_parametro, riga_zona,
)
from core.elementi_designer import (TIPI_NON_ZONA, chiave_regola, elemento_da_zona, pile_del_widget,
                                    _zona_tipo as elemento_tipo_zona)
from core.generatore_gioco import GeneratoreGioco
from core.vocabolario_wizard import (
    BT_MODELLI, LAYOUT_TIPI, TIPI_DISPOSIZIONE, TIPI_MULTI, TIPI_SISTEMATE, TIPI_ZONA,
    _CONTEGGI_CONTATORE, _DISPOSIZIONI, _DISTRIB_COPERTE, _DISTRIB_SCHEMI, GENERI, _DSL_CONDIZIONI,
    _DSL_EFFETTI, _DSL_FINE_TIPI, _DSL_ZONE_TIPI, _LATI_CORNICE,
)
from core.lingua import testi, testi_html, tr, tr_html
from ui.editor_descrizione import EditorDescrizione
from ui.immagini_disposizioni import tooltip_html as tooltip_disposizione

# ---------------------------------------------------------------------------
# Syntax highlighter
# ---------------------------------------------------------------------------


_WIZARD_HELP_HTML = testi_html("""
<!DOCTYPE html>
<html>
<head>
<style>
  body      { font-family: 'Segoe UI', sans-serif; font-size: 13px;
              background: #1e1e2e; color: #cdd6f4; margin: 16px; }
  h1        { color: #cba6f7; font-size: 18px; border-bottom: 1px solid #45475a;
              padding-bottom: 6px; margin-top: 0; }
  h2        { color: #89b4fa; font-size: 14px; margin-top: 20px; margin-bottom: 4px; }
  h3        { color: #94e2d5; font-size: 12px; margin-top: 14px; margin-bottom: 2px; }
  p         { margin: 4px 0 8px 0; line-height: 1.5; }
  code      { background: #313244; color: #a6e3a1; padding: 1px 5px;
              border-radius: 3px; font-family: monospace; font-size: 12px; }
  pre       { background: #313244; color: #cdd6f4; padding: 10px 14px;
              border-radius: 6px; font-size: 11px; overflow-x: auto;
              border-left: 3px solid #89b4fa; }
  table     { border-collapse: collapse; width: 100%; margin: 8px 0; }
  th        { background: #313244; color: #89b4fa; padding: 5px 10px;
              text-align: left; font-size: 11px; }
  td        { padding: 4px 10px; border-bottom: 1px solid #313244;
              font-size: 12px; vertical-align: top; }
  td:first-child { color: #a6e3a1; font-family: monospace; white-space: nowrap; }
  .warn     { color: #f38ba8; }
  .tip      { background: #1e3a2f; border-left: 3px solid #a6e3a1;
              padding: 6px 10px; border-radius: 4px; margin: 8px 0; }
  .section  { border: 1px solid #313244; border-radius: 8px;
              padding: 12px 16px; margin-bottom: 16px; }
  a         { color: #89b4fa; }
  ul        { margin: 4px 0; padding-left: 20px; }
  li        { margin-bottom: 3px; }
</style>
</head>
<body>

<h1>Wizard — Nuovo Gioco</h1>
<p>Genera automaticamente lo scaffold completo di un solitario compatibile
con il motore <code>GameEngine</code>. A sinistra c'è una scheda per ogni passo della
costruzione del gioco, da percorrere in ordine con <b>Avanti</b>; il codice si aggiorna in
tempo reale nelle schede a destra.</p>

<!-- ═══════════════════════════════════════════════════ FLUSSO -->
<div class="section">
<h2>Flusso di lavoro: le schede</h2>
<ol>
  <li><b>Gioco</b> — leggi le regole e prova a giocare a mano; poi scrivi nome (D_ senza
      scelte, S_ con scelte), regole e mazzo</li>
  <li><b>Tavolo</b> — le zone in cui stanno le carte; a destra si apre il Designer tavolo</li>
  <li><b>Distribuzione</b> — come le carte del mazzo vanno nelle zone all'inizio</li>
  <li><b>Mosse</b> — una regola per riga: da dove a dove, a quale condizione, con quale effetto.
      L'ordine è la priorità</li>
  <li><b>Fine partita</b> — quando si vince e quando si perde</li>
  <li><b>Strategia</b> — modello di ricerca per i giochi S_, parametri modificabili
      nell'Analizzatore, statistiche da mostrare</li>
  <li><b>Installa</b> — a destra si apre <b>Cosa resta da fare</b>, con i limiti della
      configurazione e i punti <code># DA COMPLETARE</code> del codice (clic su una voce per
      andare alla riga). Poi <b>Controlla compatibilità</b> (F5) e <b>Salva e installa</b>
      (Ctrl+S): il gioco si salva in un file solo, con dentro il disegno del suo tavolo, e
      compare subito nella lista dei solitari. Del file di prima resta un backup.</li>
</ol>
<p>Infine completa a mano i punti rimasti e rivedi qualche partita nella scheda Partita.</p>
<div class="tip">
  <b>Guida attiva</b> (in alto a sinistra): la Guida si mette sul lato opposto a quello su cui
  lavori, già sulla sezione giusta: a destra mentre lavori sui passi 1-7, a sinistra mentre
  lavori a destra (Designer, Codice, Builder…). I pulsanti in alto a destra allargano un
  pannello al massimo o ripristinano la dimensione normale, senza trascinare il bordo.
  <b>Esempi → Guida del Wizard</b> (F1) apre questa Guida.
</div>
<div class="tip">
  <b>Righe dei passi 2-6</b> (zone, distribuzione, mosse, fine partita, parametri): accanto a ✕,
  ▲ ▼ spostano la riga e ⧉ ne aggiunge sotto una copia. Ctrl+Z annulla.
</div>
<div class="tip">
  <b>Simulazione tavolo</b> (F6, pulsante sempre presente in alto): distribuisce le carte come in
  «Gioca una partita…» con il tavolo, la distribuzione e le mosse scritti fin qui, senza
  installare il gioco. Dopo una modifica premilo di nuovo: la finestra si aggiorna con lo
  stesso mazzo. Il tavolo è quello disegnato dalle zone e dal Designer; il builder della
  rigiocata si vede solo dopo l'installazione.
</div>
<div class="tip">
  Per partire da un gioco completo usa <b>Esempi → Esempi…</b> (Ctrl+Maiusc+E): l'esempio
  Klondike è descritto passo per passo nella sezione <b>Esempio completo: Klondike</b> qui sotto.
</div>
</div>

<!-- ═══════════════════════════════════════════════════ MODIFICA -->
<div class="section">
<h2>Modificare un gioco esportato (es. Quadrato da Otto)</h2>
<p>Con <b>Esporta in Wizard…</b> (tasto destro su un gioco della lista) il wizard si riempie con
le regole di un gioco esistente; lo si può cambiare e installare con un altro nome. Il tavolo
però ha un trabocchetto: l'esportazione si porta dietro il <b>builder del gioco originale</b>
(la funzione che disegna il tavolo nella rigiocata), e finché lo usa il tuo nuovo tavolo e la
rigiocata restano quelli del gioco di partenza.</p>
<ol>
  <li>Apri il gioco nel wizard: tasto destro nella lista → <b>Esporta in Wizard…</b>.</li>
  <li>Scheda <b>2 Tavolo</b>: se c'è la spunta <b>Disegna il tavolo come il gioco esportato</b>,
      togline la spunta (si toglie da sola appena modifichi il Designer o il tipo/numero di pile
      di una zona).</li>
  <li>Sistema le zone: nella scheda Tavolo controlla il numero di pile (una griglia 3×3 ha 9);
      nel <b>Designer tavolo</b> trascina e ridimensiona i rettangoli di ogni zona (tallone,
      griglia, carta pescata, contatore) dove vuoi vederle; per la griglia imposta colonne e
      righe nelle proprietà.</li>
  <li>Scheda <b>3 Distribuzione</b>: il passo «resto» mostra quante carte restano (calcolate;
      per fissarne il numero usa lo schema <code>n_carte</code>).</li>
  <li>Scheda <b>7 Installa</b>: <b>Salva e installa</b> (Ctrl+S) genera il builder dal
      Designer e lo scrive nel file del gioco (<code>disegna_tavolo</code>): la rigiocata mostra
      subito il tavolo nuovo.</li>
</ol>
<div class="tip">
  La <b>partita a mano</b> disegna il tavolo dalle zone del gioco e non dal builder: se quella è
  giusta e la rigiocata no, il gioco usa ancora il builder del gioco di partenza (punto 2).
</div>
</div>

<!-- ═══════════════════════════════════════════════════ ANALISI -->
<div class="section">
<h2>Analisi del gioco (file JSON)</h2>
<p>Un gioco si può descrivere anche con un file <b>analisi del gioco</b>: un JSON con mazzo,
zone, distribuzione, mosse, fine partita e strategia, più le <i>assunzioni</i> (ciò che le
regole non dicono) e le <i>regole non esprimibili</i> (ciò che il wizard non sa dire).
Il formato è descritto in <code>docs/formato_analisi_gioco.md</code>, che basta da solo:
lo si può dare a Claude con il link alle regole di un solitario e chiedere l'analisi
(la sezione «Ricavare l'analisi da una pagina web» del documento dice come, e contiene la
richiesta da copiare).</p>
<ul>
  <li><b>Esempi → Esempi…</b> (Ctrl+Maiusc+E) apre la finestra degli esempi: l'elenco dei file
      in <code>analisi/</code> (Klondike, Spider a 1, 2 e 4 semi, FreeCell, Eight Off, Otto) con
      la descrizione di ciascuno e i pulsanti <i>Carica nel wizard</i>, <i>Importa…</i> (aggiunge
      un file agli esempi), <i>Esporta…</i> (salva l'esempio in un file da ricaricare),
      <i>Salva il wizard come esempio…</i> e <i>Togli dall'elenco…</i></li>
  <li><b>Esempi → Importa da esempio…</b> e <b>Importa da database…</b> (Ctrl+I) riempiono il
      wizard con l'analisi scelta: la finestra si apre già nella cartella giusta</li>
  <li>la scheda <b>Assunzioni</b> (a destra, prima della Guida) tiene le note dell'analisi
      caricata: fonte, assunzioni, regole da scrivere a mano. Ogni assunzione ha la casella
      <i>Accettata</i>: dopo aver giocato a mano una partita vera (click destro sul gioco
      installato → «Gioca una partita…») togli la spunta a quelle che il gioco vero smentisce e
      scrivi cosa succede davvero. Restano con il gioco: si salvano con «Salva e installa» e
      tornano nell'analisi esportata; il pulsante in fondo prepara la richiesta di correzione per
      Claude.</li>
  <li><b>Esempi → Esporta analisi gioco…</b> salva la configurazione corrente in questo formato</li>
  <li>verifica da terminale: <code>.venv/bin/python -m ui.analisi_gioco analisi/&lt;nome&gt;.json</code>;
      il documento si rigenera con <code>--doc</code></li>
</ul>
<p>Il menu contestuale di <b>Cosa resta da fare</b> (clic destro, o Ctrl+C) copia le voci
negli appunti, per esempio per chiedere aiuto su ciò che manca.</p>
</div>

<!-- ═══════════════════════════════════════════════════ METADATI -->
<div class="section">
<h2>Metadati</h2>
<table>
  <tr><th>Campo</th><th>Significato</th></tr>
  <tr><td>Nome</td><td>Nome della classe e del file. Prefisso D_ = deterministico (a ogni passo una sola mossa possibile), S_ = strategico (il giocatore sceglie tra più mosse: serve un modello con look-ahead).</td></tr>
  <tr><td>Descrizione</td><td>Le regole mostrate nell'Analizzatore, divise in cinque sezioni (Mazzo,
      Preparazione, Mosse, Vittoria, Assunzioni) e 21 voci uguali per tutti i giochi. Ogni voce dice
      che cosa scriverci e fa un esempio; se non riguarda il gioco si spunta <i>non applicabile</i>.
      <b>Avanti</b> passa alla sezione dopo; il numero sul pulsante della sezione dice quante voci
      mancano. Si può andare avanti anche con voci vuote: restano segnate in <i>Cosa resta da
      fare</i>, insieme ai parametri e al numero di carte che non corrispondono al gioco.<br>
      Un gioco con la descrizione vecchia, a testo libero, la conserva: <i>Compila il formato</i>
      apre le voci tenendo sotto il testo di prima.</td></tr>
  <tr><td>Modello BT</td><td>Algoritmo di backtracking da usare (vedi sezione BT sotto).</td></tr>
  <tr><td>Mazzo</td><td>40 carte (VALORI40), 52 carte (VALORI52), o entrambi (aggiunge parametro scelta).</td></tr>
  <tr><td>Mazzi / Semi</td><td>Quante copie del mazzo si mescolano e con quali semi (lettere tra
      <code>c q f p</code>). Spider a 1 seme: Semi <code>c</code>, Mazzi 8 = 104 carte di cuori.</td></tr>
  <tr><td>×2 senza assi</td><td>Due mazzi mescolati, tolti tutti gli Assi (96 carte): aggiunge
      <code>VALORI_NO_ASSI</code> e genera <code>itertools.product(...)*2</code>. Utile per S_Stella
      e giochi analoghi. Per due mazzi interi usa invece Mazzi = 2.</td></tr>
  <tr><td>Giocatori</td><td>1 = solitario (default). 2-4 = multi-giocatore: aggiunge <code>self.giocatore</code>,
      <code>self.n_giocatori</code>, <code>self.carte[i]</code> e il parametro <code>giocatore_inizia</code>
      a <code>gioca()</code>. Necessario per D_Strappacamicia e giochi simili.</td></tr>
</table>
</div>

<!-- ═══════════════════════════════════════════════════ PARAMETRI -->
<div class="section">
<h2>Parametri input</h2>
<p>Ogni parametro diventa un campo in <code>GIOCO_INFO["input"]</code> e
viene passato a <code>gioca_n_partite_gui(params, ...)</code>.</p>
<table>
  <tr><th>Tipo</th><th>Genera</th><th>Note</th></tr>
  <tr><td>intero</td><td><code>params.get("chiave", default)</code></td><td>Include min/max per la GUI</td></tr>
  <tr><td>booleano</td><td><code>bool(params.get("chiave", False))</code></td><td>Checkbox nella GUI</td></tr>
  <tr><td>scelta</td><td><code>params.get("chiave", "opzione1")</code></td><td>ComboBox con le opzioni elencate</td></tr>
</table>
<div class="tip">
  <b>Convenzione:</b> usa sempre <code>n_partite</code> e <code>lookahead_max</code>
  come nomi standard — il motore li riconosce automaticamente.
</div>
</div>

<!-- ═══════════════════════════════════════════════════ OUTPUT -->
<div class="section">
<h2>Output config</h2>
<table>
  <tr><th>Campo</th><th>Significato</th></tr>
  <tr><td>Target valore</td><td>Valore di <code>GameResult.valore</code> che identifica la vittoria
      (di solito 0 = carte rimaste). Scrivere <code>None</code> se il gioco non ha vittoria.</td></tr>
  <tr><td>Label vittoria</td><td>Etichetta mostrata nell'istogramma per il target (es. "Vittoria").</td></tr>
  <tr><td>Asse X / Y</td><td>Etichette degli assi dell'istogramma dei risultati.</td></tr>
  <tr><td>Metriche</td><td>Statistiche mostrate nel pannello riepilogo: vinte, pct_vinte,
      media, std, vmin, vmax.</td></tr>
</table>
</div>

<!-- ═══════════════════════════════════════════════════ TABLEAU SPEC -->
<div class="section">
<h2>Tableau Spec</h2>
<p>Descrive la struttura visiva del tavolo per il rendering del replay.
Ogni zona corrisponde a un attributo <code>self.*</code> della classe gioco.</p>
<table>
  <tr><th>Tipo zona</th><th>Struttura dati</th><th>Uso tipico</th></tr>
  <tr><td>pila</td><td><code>list[tuple]</code></td><td>Tallone, pozzo, riserva — mostra la cima</td></tr>
  <tr><td>pila_coperta</td><td><code>list[tuple]</code></td><td>Pila con dorso visibile</td></tr>
  <tr><td>colonne</td><td><code>list[list[tuple]]</code></td><td>Tableau con N colonne verticali (campo <b>Pile</b>), disegnate a ventaglio</td></tr>
  <tr><td>righe</td><td><code>list[list[tuple]]</code></td><td>Tableau con N righe orizzontali</td></tr>
  <tr><td>basi_seme</td><td><code>dict[str, list]</code></td><td>Fondamenta per seme (Canfield, Klondike)</td></tr>
  <tr><td>piramide</td><td><code>list[list]</code></td><td>Struttura triangolare (Piramide)</td></tr>
  <tr><td>tripeaks</td><td><code>list[list]</code></td><td>Tre picchi con base condivisa (TriPeaks): distribuzione <code>tripeaks</code> con N file (4 = 3, 6, 9, 10 carte), carte libere con <code>esposta(zona)</code>; le coperte da altre sono girate</td></tr>
  <tr><td>flauto_di_pan</td><td><code>list[list]</code></td><td>N pile di altezza crescente (Serpentone)</td></tr>
  <tr><td>cornice</td><td><code>list[list]</code></td><td>N pile lungo i lati di un rettangolo (campo <b>Lati</b>: per esempio <code>sinistra:3,alto:10,destra:3</code>, a «C» aperta in basso come nel Crescent, o tutti e quattro i lati); dentro la cornice si mettono altre zone (le basi); di ogni pila si vede solo la carta in cima, con il numero di carte</td></tr>
  <tr><td>griglia_righe</td><td><code>dict[seme, list]</code></td><td>Griglia con righe per seme, lunghezza variabile (Strigoli)</td></tr>
  <tr><td>slot_singolo</td><td><code>tuple|None</code></td><td>Singola carta isolata (carta in mano, carta pescata - Otto)</td></tr>
  <tr><td>contatore</td><td><code>int</code></td><td>Contatore numerico. Nella riga della zona si sceglie cosa mostra:
      <code>carte_rimaste</code>, <code>carte_uscite</code> (calcolati dal wizard), <code>punti(20:20)</code>
      (partenza e massimo, li cambiano le regole col vincolo <code>punti</code>) o <code>a_mano</code> (turni, round…)</td></tr>
  <tr><td>griglia</td><td><code>list[list[tuple]]</code></td><td>Pile o posti da una carta disposti a griglia (Otto: 8 posti su 2 righe)</td></tr>
  <tr><td>scarti</td><td><code>list[tuple]</code></td><td>Carte uscite dal gioco: contano come sistemate (Spider: serie completate)</td></tr>
</table>
<p>Le carte eliminate da <code>elimina_coppia</code> o <code>rimuovi_sequenza</code> vanno nella
prima zona <code>scarti</code>; se non c'è, in una lista nascosta <code>self._uscite</code>.
Le carte rimaste sono il mazzo meno basi, scarti e carte uscite.</p>
<p>Per le zone a più pile (colonne, righe, griglia, flauto) il campo <b>Pile</b> dice quante sono.</p>
<p>Layout disponibili per <b>tableau_spec</b>: <code>colonne</code>, <code>righe</code>, <code>griglia</code>, <code>circolare</code>, <code>strappacamicia</code>, <code>stella</code>.</p>
<div class="tip">
  <b>Dove si vedono le zone:</b> nel tab <b>Designer tavolo</b> trascina un widget con lo
  stesso nome di una zona e mettilo dove vuoi: il builder del tavolo usa quella posizione.
  Le zone senza widget nel Designer sono disposte in automatico, sotto quelle disegnate.
</div>
</div>

<!-- ═══════════════════════════════════════════════════ DISTRIBUZIONE -->
<div class="section">
<h2>Distribuzione iniziale</h2>
<p>I passi si eseguono dall'alto in basso e prendono le carte dal mazzo mescolato.</p>
<table>
  <tr><th>Schema</th><th>Significato</th></tr>
  <tr><td>resto</td><td>tutte le carte non ancora distribuite (di solito il tallone)</td></tr>
  <tr><td>n_carte</td><td>N carte in una pila singola</td></tr>
  <tr><td>per_pila</td><td>N carte in ciascuna pila di una zona a più pile</td></tr>
  <tr><td>scala</td><td>N carte nella prima pila, N+1 nella seconda, … (Klondike: N=1)</td></tr>
  <tr><td>assi</td><td>basi_seme: l'asso di ogni seme tolto dal mazzo e messo sulla sua base (Tappeto)</td></tr>
  <tr><td>a_giro</td><td>N carte in tutto, una per pila a giro (Spider: 54 su 10 colonne → 6,6,6,6,5,…)</td></tr>
</table>
<p><b>Come a mano:</b> il mazzo mescolato è in mano coperto e si distribuisce dalla carta di
sopra; le carte date una alla volta su una pila finiscono una sopra l'altra. <code>resto</code>
posa le carte rimaste così come sono: la prossima carta del mazzo è la cima del tallone e si
pesca sempre da sopra. Gli scarti si impilano scoperti e, se si riusano come tallone, si
capovolgono: la prima carta scartata torna in cima.</p>
<p><b>Coperte</b> (zone a più pile): <code>nessuna</code>, <code>tranne_ultima</code> (solo la
carta in cima scoperta), <code>tutte</code>, <code>alternate</code> (una scoperta e una coperta,
a partire dalla cima). Il codice tiene in <code>self.&lt;zona&gt;_coperte</code>
quante carte coperte ci sono in fondo a ogni pila e gira automaticamente la carta che
resta in cima quando si spostano quelle sopra. Con l'effetto <code>scambia_cima</code> (Edvige)
la carta posata va scoperta sotto le coperte: <code>self.&lt;zona&gt;_scoperte_sotto</code> conta
quante delle prime carte dal fondo sono scoperte.</p>
<div class="tip">
  <b>Klondike:</b> colonne <code>scala</code> 1 <code>tranne_ultima</code>, poi tallone <code>resto</code>.
</div>
</div>

<!-- ═══════════════════════════════════════════════════ DSL MOSSE -->
<div class="section">
<h2>Regole Mosse (DSL)</h2>
<p>Il DSL genera automaticamente i metodi <code>_mosse_X()</code>,
<code>_applica_X()</code>, <code>_mosse_da_stato()</code> e il loop <code>gioca()</code>.</p>

<h3>Struttura di una regola</h3>
<pre>Nome   Da (tipo)  Zona-da  ->  A (tipo)  Zona-a  SE condizione [o|e condizione 2]  PAR  EFF effetto</pre>
<p>L'ordine delle regole è l'ordine di priorità: a ogni passo il gioco esegue la prima
mossa legale che porta a una posizione mai vista. Così la partita non gira a vuoto:
un giro del tallone senza progressi riporta a una posizione già vista e la partita finisce.</p>
<p>Con <b>o</b>/<b>e</b> si combina una seconda condizione: per esempio
<code>colore_alterno_scende o re_su_vuota</code> (su una colonna vuota va solo un Re).</p>

<p>Che cosa si può mettere in ogni campo e il significato di tutte le voci delle tendine:
<a href="#g_glossario">Campi delle mosse e glossario</a>.</p>

<h3>Tipi sorgente/destinazione</h3>
<table>
  <tr><th>Tipo</th><th>Significato</th><th>Esempio</th></tr>
  <tr><td>cima(zona)</td><td>Carta in cima a una pila singola</td><td><code>self.pozzo[-1]</code></td></tr>
  <tr><td>ogni_pila(zona)</td><td>Cima di ciascuna pila di una zona a più pile; come destinazione, ciascuna pila</td><td>Klondike: colonna → base</td></tr>
  <tr><td>sequenza(zona)</td><td>Sequenza ordinata di carte scoperte in fondo a una pila (ordinata secondo la condizione della mossa)</td><td>Klondike: colonna → colonna</td></tr>
  <tr><td>carta_e_sopra(zona)</td><td>Una carta scoperta qualsiasi con tutte quelle che la coprono, anche non in ordine: la condizione vale per la più bassa</td><td>Yukon, Scorpion</td></tr>
  <tr><td>base_del_seme(zona)</td><td>Base (basi_seme) del seme della carta; come sorgente, la cima di ogni base</td><td>Klondike: scarto → base, base → colonna</td></tr>
  <tr><td>esposta(zona)</td><td>Carta libera in piramide/griglia</td><td>Carta non coperta nella piramide</td></tr>
  <tr><td>qualsiasi_libera</td><td>Qualsiasi carta libera nel tableau</td><td>Aces Up: carta in cima a ogni colonna</td></tr>
  <tr><td>pozzo</td><td>Cima del pozzo/scarti</td><td><code>self.scarti[-1]</code></td></tr>
  <tr><td>tallone</td><td>Pesca PAR carte (1 o 3) dal tallone al pozzo; ribalta il pozzo secondo l'effetto.
      Con destinazione <code>ogni_pila</code> distribuisce una carta scoperta su ogni pila (Spider)</td><td><code>self.pozzo.append(self.tallone.pop())</code></td></tr>
</table>
<table>
  <tr><th>Tipo</th><th>Significato</th><th>Esempio</th></tr>
  <tr><td>coppia(zona)</td><td>Due carte libere (in cima alle pile) che escono insieme</td><td>Otto: due carte che sommano 11</td></tr>
  <tr><td>terna(zona)</td><td>Tre carte libere che escono insieme</td><td>Otto: J+Q+K dello stesso seme</td></tr>
  <tr><td>gruppo(zona)</td><td>Due o più carte libere, prima i gruppi più numerosi</td><td>tutte le carte libere dello stesso valore</td></tr>
  <tr><td>fuori_gioco</td><td>Destinazione: le carte escono dal gioco (nella zona scarti, se c'è)</td><td>i Re si tolgono da soli</td></tr>
  <tr><td>sotto(zona)</td><td>Destinazione: le carte vanno sotto la pila, coperte, nell'ordine in cui sono</td><td>carte vinte sotto il tallone</td></tr>
</table>
<p>Per <b>coppia</b>, <b>terna</b> e <b>gruppo</b> «Zona da» può elencare più zone separate da
virgola (<code>tavolo,pescata</code>), la destinazione è <code>fuori_gioco</code> e la condizione
vale per <b>tutto il gruppo</b>: <code>stesso_valore</code>, <code>stesso_seme</code>,
<code>seme_o_valore</code>, <code>somma_target</code> (somma dei ranghi, nel PAR),
<code>somma_target_variabile</code>, <code>valori_elenco</code> (PAR <code>J,Q,K</code>: proprio quei
valori), <code>sempre</code>. Con sole condizioni di valore o seme il gruppo è formato da tutte
le carte libere uguali. Otto: <code>terna(zona)</code> tavolo,pescata → <code>fuori_gioco</code> se
<code>valori_elenco</code> (J,Q,K) <b>e</b> <code>stesso_seme</code>.</p>
<p>Con <code>sequenza(zona)</code> e PAR <code>tutte</code> si può spostare anche solo una parte
della sequenza (Spider); senza, si sposta la sequenza intera. Con PAR
<code>libere(celle)</code> si sposta anche solo una parte, ma al massimo 1 + le pile vuote
delle zone elencate (FreeCell: celle libere + 1; <code>libere(celle,colonne)</code> conta anche
le colonne vuote). Con <code>scende_seq_stesso_seme</code> la sequenza si posa su qualsiasi
seme ma si sposta solo se è tutta dello stesso seme (Spider 2 e 4 semi).</p>

<h3>Condizioni di legalita'</h3>
<table>
  <tr><th>Condizione</th><th>Regola generata</th><th>Gioco di esempio</th></tr>
  <tr><td>sempre</td><td>sempre legale</td><td>pesca dal tallone</td></tr>
  <tr><td>valore_delle_basi, seme_delle_basi, valore_basi_avviate</td><td>apre una base vuota col valore (o seme) delle basi già avviate; la prima carta lo sceglie</td><td>Chessboard, The Clock</td></tr>
  <tr><td>base_unica, base_in_sequenza, apre_a_colori, apre_colonna_basi, osmosi</td><td>aperture che dipendono dalle altre basi</td><td>Precedence, Colours, Moojub</td></tr>
  <tr><td>colore_diverso</td><td>colore diverso dalla carta di arrivo</td><td>The Clock</td></tr>
  <tr><td>prima_pila_vuota, solo_carta_di_partenza, vuota_sotto_base</td><td>quale pila vuota (o quasi) accetta la carta</td><td>Amazons, Salic Law, Penguin</td></tr>
  <tr><td>apre_o_continua</td><td>distribuzione giocata carta per carta: il valore del parametro apre una pila nuova</td><td><code>K</code> (Salic Law)</td></tr>
  <tr><td>tallone_vuoto, a_turno</td><td>solo a tallone finito; la prima pila con meno carte</td><td>Grand Duchess, Capricieuse</td></tr>
  <tr><td>… | vincoli</td><td>in fondo al parametro, dopo una barra: quando o dove la regola vale (<code>vuote:tallone</code>, <code>volte:2</code>, <code>max:3</code>, <code>a_sinistra</code>, …)</td><td><code>tutte | vuote:tallone</code> (Little Milligan)</td></tr>
  <tr><td>costruzione</td><td>regola descritta nel parametro: verso <code>scende</code>, <code>sale</code> o <code>su_o_giu</code>, poi <code>stesso_seme</code>, <code>stesso_colore</code>, <code>colori_alterni</code>, <code>seme_diverso</code>, <code>rotazione:cfqp</code>, <code>passo:3</code>, <code>giro</code>, <code>massimo:13</code>, <code>base:2</code>, <code>non_su:K</code></td><td><code>scende,stesso_colore</code> (Whitehead)</td></tr>
  <tr><td>adiacente_rango</td><td><code>|rango(da) - rango(a)| == 1</code></td><td>TriPeaks, Aces Up</td></tr>
  <tr><td>adiacente_rango_circolare</td><td>come <code>adiacente_rango</code>, ma l'Asso sta accanto al Re</td><td>Golf «a giro»</td></tr>
  <tr><td>stesso_seme</td><td><code>da.seme == a.seme</code></td><td>Aces Up: scarta inferiore</td></tr>
  <tr><td>stesso_valore</td><td><code>da.valore == a.valore</code></td><td>vari</td></tr>
  <tr><td>seme_o_valore</td><td><code>seme == OR valore ==</code></td><td>Coppie</td></tr>
  <tr><td>somma_target</td><td><code>rango(da) + rango(a) == PAR</code></td><td>Piramide (PAR=13 o 10)</td></tr>
  <tr><td>re_singolo</td><td><code>da.valore == 'K'</code></td><td>Piramide: scarta il Re singolo</td></tr>
  <tr><td>colore_alterno_scende</td><td>colori alterni, rango -1</td><td>Canfield, Klondike tableau</td></tr>
  <tr><td>stesso_seme_sale</td><td>stesso seme, rango +1</td><td>Canfield basi</td></tr>
  <tr><td>zona_vuota</td><td>la pila di destinazione è vuota</td><td>sposta in colonna vuota</td></tr>
  <tr><td>re_su_vuota</td><td>destinazione vuota e la carta è un Re</td><td>Klondike: colonna vuota</td></tr>
  <tr><td>asso_su_vuota</td><td>destinazione vuota e la carta è un Asso</td><td>Klondike: base vuota</td></tr>
  <tr><td>esposta_libera</td><td><code>self._e_esposta(carta)</code></td><td>piramide/griglia</td></tr>
  <tr><td>somma_target_variabile</td><td><code>rango(da)+rango(a) == len(VALORI)</code>: 13 o 10</td><td>Piramide (dipende dal mazzo)</td></tr>
  <tr><td>re_singolo_piramide</td><td><code>da.valore == 'K' and esposta</code></td><td>S_Piramide</td></tr>
  <tr><td>carta_sfida</td><td><code>da.valore in ('1','2','3')</code></td><td>D_Strappacamicia</td></tr>
  <tr><td>valore_match_posizione</td><td><code>da.valore == posizione_orologio</code></td><td>D_Orologio</td></tr>
  <tr><td>scende</td><td><code>rango(da) == rango(a) - 1</code>, qualsiasi seme</td><td>Spider a più semi</td></tr>
  <tr><td>scende_stesso_seme</td><td>stesso seme, rango -1</td><td>Spider: sequenze</td></tr>
  <tr><td>nessuna_pila_vuota</td><td>nessuna pila della destinazione è vuota</td><td>Spider: distribuzione dal tallone</td></tr>
  <tr><td>valori_elenco</td><td>valori del gruppo uguali a quelli del PAR (<code>J,Q,K</code>); una carta sola: valore tra quelli</td><td>Otto: tris di figure</td></tr>
</table>

<h3>Effetti collaterali</h3>
<table>
  <tr><th>Effetto</th><th>Azione generata</th></tr>
  <tr><td>nessuno</td><td>solo sposta la carta</td></tr>
  <tr><td>scarta_in_pozzo</td><td>carta va in <code>self.zona_a.append(carta)</code></td></tr>
  <tr><td>scopri_sotto</td><td>la carta rimasta in cima si gira (automatico per le zone con carte coperte)</td></tr>
  <tr><td>libera_sopra</td><td>chiama <code>_libera_sopra_piramide(idx)</code></td></tr>
  <tr><td>ricicla_tallone</td><td>quando il tallone finisce, ribalta il pozzo (una volta)</td></tr>
  <tr><td>segna_vuoto</td><td>la cella sorgente diventa <code>None</code> (griglia/piramide)</td></tr>
  <tr><td>ricicla_tallone_n</td><td>ribalta il pozzo al massimo N volte — usa il parametro <code>n_round</code> (aggiunto in automatico)</td></tr>
  <tr><td>ricicla_illimitato</td><td>per le pagine che non dicono un limite: come <code>ricicla_tallone_n</code>, con il parametro <code>n_round</code> («Max ribaltamenti», predefinito 3), così nessun gioco ribalta il pozzo all'infinito</td></tr>
  <tr><td colspan="2">Con tutti i <code>ricicla_*</code> (e con <code>capovolgi</code> da
      <code>tutta(</code>una pila<code>)</code> al tallone coperto) il gioco ha il parametro «Con rimescolamento»
      (<code>rimescola</code>): acceso, il pozzo ribaltato nel tallone si mescola. È spento,
      a meno che la regola abbia l'opzione <code>mescola</code> nel parametro; con
      «Con rimescolamento» il ribaltamento è una mossa a caso, che il look-ahead e i motori
      non esplorano.</td></tr>
  <tr><td>ridistribuisci</td><td>rimescola tableau+scarti in nuove colonne (re-deal Cavadenti)</td></tr>
  <tr><td>passa_turno</td><td>passa il controllo al giocatore successivo (multi-giocatore)</td></tr>
  <tr><td>prendi_pozzo</td><td>il giocatore corrente acquisisce tutte le carte del pozzo</td></tr>
  <tr><td>doppio_mazzo</td><td>genera il mazzo come <code>product(VALORI_NO_ASSI, SEMI)*2</code></td></tr>
  <tr><td>elimina_coppia</td><td>la carta mossa e quella su cui va escono dal gioco (Otto, Coppie)</td></tr>
  <tr><td>compatta</td><td>dal tallone a una griglia: le carte scorrono in alto a sinistra e i posti in fondo si riempiono (Aces Square)</td></tr>
  <tr><td>stesso_seme_senza_assi</td><td>condizione: coppia dello stesso seme che non contiene Assi (Aces Square)</td></tr>
  <tr><td>stessa_riga_o_colonna</td><td>condizione: le carte della coppia stanno nella stessa riga o colonna della griglia; parametro colonne:5</td></tr>
  <tr><td>porta_al_posto</td><td>con ogni_carta(zona) in file_aperte e parametro +N: la carta N posti più in là prende il posto di quella scelta, che esce dal gioco (Accordion)</td></tr>
  <tr><td>rimuovi_sequenza</td><td>se la pila di destinazione finisce con Re…Asso dello stesso seme, la sequenza esce dal gioco (Spider)</td></tr>
</table>

<h3>Condizioni di fine partita</h3>
<table>
  <tr><th>Tipo</th><th>Condizione generata</th></tr>
  <tr><td>zona_vuota</td><td><code>not self.zona</code></td></tr>
  <tr><td>tutte_zone_vuote</td><td>tutte le zone del tableau vuote</td></tr>
  <tr><td>n_carte_rimaste</td><td>restano al massimo N carte (<code>_carte_rimaste() &lt;= N</code>)</td></tr>
  <tr><td>basi_complete</td><td><code>all(len(b) == 13 for b in self.basi.values())</code></td></tr>
  <tr><td>nessuna_mossa</td><td><code>not mosse_totali</code></td></tr>
  <tr><td>risultato_zero</td><td>il risultato è 0, anche se restano mosse (con <code>fuori_serie(zone)</code>: Scorpion, Wasp)</td></tr>
  <tr><td>punti_a_zero</td><td>il contatore di punti indicato è a 0 (i punti vita di Scoundrel)</td></tr>
  <tr><td>tallone_esaurito</td><td>tallone vuoto e nessuna mossa disponibile</td></tr>
  <tr><td>avversario_senza_carte</td><td>l'avversario ha esaurito le carte (D_Strappacamicia)</td></tr>
  <tr><td>n_round_esauriti</td><td>raggiunto il numero massimo di re-deal (S_Cavadenti)</td></tr>
  <tr><td>max_passi</td><td>raggiunto il limite di passi senza progressi (S_Stella)</td></tr>
  <tr><td>orologio_bloccato</td><td>un riciclo non produce eliminazioni (D_Orologio)</td></tr>
</table>

<div class="tip">
  <b>Esempio TriPeaks:</b><br>
  Mossa 1: <code>tableau_su_pozzo</code> | da: <code>esposta(zona)</code> tableau | a: <code>cima(zona)</code> pozzo | se: <code>adiacente_rango</code> | eff: <code>libera_sopra</code><br>
  Mossa 2: <code>pesca_tallone</code> | da: <code>tallone</code> tallone | a: <code>pozzo</code> pozzo | se: <code>sempre</code> | eff: <code>nessuno</code><br>
  Fine 1: vittoria se <code>zona_vuota</code> (tableau)<br>
  Fine 2: sconfitta se <code>tallone_esaurito</code>
</div>
</div>

<!-- ═══════════════════════════════════════════════════ ESEMPIO KLONDIKE -->
<div class="section">
<h2>Esempio completo: Klondike</h2>
<p>Klondike si costruisce interamente con il wizard, senza scrivere codice. Il menu
l'esempio <b>Klondike</b> (Esempi → Esempi…) carica questa configurazione; qui sotto c'è il ragionamento,
seguendo il flusso di lavoro: dalle regole alla disposizione, alle mosse.</p>

<h3>1. Le regole</h3>
<ul>
  <li>Mazzo da 52 carte. Sette colonne: la prima con 1 carta, la settima con 7; in ogni
      colonna è scoperta solo l'ultima. Le altre 24 carte formano il tallone.</li>
  <li>Quattro basi, una per seme, dall'Asso al Re.</li>
  <li>Nelle colonne si scende di uno a colori alterni; si può spostare una sequenza ordinata.
      In una colonna vuota va solo un Re (o una sequenza che parte dal Re).</li>
  <li>Quando una carta coperta resta in cima a una colonna, si gira.</li>
  <li>Dal tallone si pesca una carta sullo scarto; finito il tallone, lo scarto torna tallone
      (giri illimitati). Si gioca la carta in cima allo scarto.</li>
  <li>Si vince quando tutte le carte sono nelle basi.</li>
</ul>

<h3>2. Schede Gioco e Tavolo</h3>
<p>Nome <code>S_Klondike_wiz</code>: è un gioco <b>strategico</b>, perché quasi a ogni passo il
giocatore sceglie tra più mosse legali (quale carta mandare alla base, su quale colonna spostare
una sequenza, quale Re mettere nella colonna vuota, se pescare). Per questo usa il modello
<i>Look-ahead sulle regole del wizard</i> e il parametro <code>lookahead_max</code> (4).
Il prefisso e il suffisso li mette il wizard: <code>S_</code> se il modello BT ha il
look-ahead, <code>D_</code> se non c'è scelta, e sempre <code>_wiz</code>; basta scrivere
<code>Klondike</code> (un prefisso sbagliato viene corretto).
Mazzo da 52 carte. Tableau Spec:</p>
<table>
  <tr><th>Nome</th><th>Tipo</th><th>Pile</th><th>Perché</th></tr>
  <tr><td>tallone</td><td>pila_coperta</td><td></td><td>si vede il dorso</td></tr>
  <tr><td>pozzo</td><td>pila</td><td></td><td>lo scarto: conta solo la cima</td></tr>
  <tr><td>basi</td><td>basi_seme</td><td></td><td>una pila per seme; danno anche le carte rimaste</td></tr>
  <tr><td>colonne</td><td>colonne</td><td>7</td><td>sette pile, disegnate a ventaglio</td></tr>
</table>

<h3>3. Distribuzione iniziale</h3>
<table>
  <tr><th>Zona</th><th>Schema</th><th>Carte</th><th>Coperte</th></tr>
  <tr><td>colonne</td><td>scala</td><td>1</td><td>tranne_ultima</td></tr>
  <tr><td>tallone</td><td>resto</td><td></td><td>nessuna</td></tr>
</table>
<p>Con <code>tranne_ultima</code> il codice tiene il conto delle carte coperte
(<code>self.colonne_coperte</code>) e gira da solo la carta che resta in cima.</p>

<h3>4. Regole delle mosse</h3>
<p>Le regole dicono quali mosse sono legali; quale fare lo decide il look-ahead. L'ordine delle
regole conta solo a parità di valutazione: prima verso le basi, poi tra le colonne, poi la
pesca; per ultima la mossa dalla base alla colonna.</p>
<table>
  <tr><th>Nome</th><th>Da</th><th>A</th><th>Se</th><th>Par / Effetto</th></tr>
  <tr><td>colonna_base</td><td>ogni_pila(colonne)</td><td>base_del_seme(basi)</td>
      <td>stesso_seme_sale <b>o</b> asso_su_vuota</td><td></td></tr>
  <tr><td>scarto_base</td><td>pozzo(pozzo)</td><td>base_del_seme(basi)</td>
      <td>stesso_seme_sale <b>o</b> asso_su_vuota</td><td></td></tr>
  <tr><td>sequenza</td><td>sequenza(colonne)</td><td>ogni_pila(colonne)</td>
      <td>colore_alterno_scende <b>o</b> re_su_vuota</td><td></td></tr>
  <tr><td>scarto_colonna</td><td>pozzo(pozzo)</td><td>ogni_pila(colonne)</td>
      <td>colore_alterno_scende <b>o</b> re_su_vuota</td><td></td></tr>
  <tr><td>pesca</td><td>tallone(tallone)</td><td>pozzo(pozzo)</td><td>sempre</td>
      <td>1 / ricicla_illimitato</td></tr>
  <tr><td>base_colonna</td><td>base_del_seme(basi)</td><td>ogni_pila(colonne)</td>
      <td>colore_alterno_scende</td><td></td></tr>
</table>
<p>La condizione della regola <code>sequenza</code> vale anche dentro la sequenza: le carte
spostate devono scendere a colori alterni. <code>re_su_vuota</code> limita le colonne vuote ai Re.</p>

<h3>5. Fine partita</h3>
<p>Vittoria: <code>basi_complete</code> sulla zona <code>basi</code>. Sconfitta:
<code>nessuna_mossa</code>. Non serve altro per lo stallo: il gioco non torna mai in una
posizione già vista, quindi un giro del tallone senza progressi chiude la partita.</p>

<h3>6. Strategia: il look-ahead</h3>
<p>Per ogni mossa legale il gioco esplora le mosse successive fino a <code>LOOKAHEAD</code>
livelli e sceglie quella che porta alla posizione migliore secondo <code>_punteggio()</code>:
più carte nelle basi, poi meno carte coperte, poi più carte già in ordine nelle colonne
(secondo la regola di costruzione, qui <code>colore_alterno_scende</code>). Se da 3 mosse nulla
migliora, pesca dal tallone invece di spostare carte a vuoto; dopo 300 mosse senza migliorare
la partita è persa. Misurato su 100 mazzi (pesca 1):</p>
<table>
  <tr><th>Look-ahead</th><th>Vittorie</th><th>Tempo a partita</th></tr>
  <tr><td>1 (solo la mossa successiva)</td><td>32%</td><td>~15 ms</td></tr>
  <tr><td>4</td><td>41%</td><td>~0,3 s</td></tr>
  <tr><td>5 (su 30 mazzi)</td><td>37%</td><td>~0,7 s</td></tr>
</table>
<p>Con <i>Carte per pescata</i> = 3 (altri 100 mazzi) si vince molto meno: 13% al livello 1,
18% al livello 3, ~0,1 s a partita.</p>
<p>Il motore gioca ogni livello da 1 a <code>lookahead_max</code>, quindi le statistiche
mostrano quanto conta guardare avanti. Una pescata dal tallone consuma un livello: per questo
i livelli 2 e 3 cambiano poco. Per migliorare ancora si può raffinare
<code>_punteggio()</code> a mano (colonne vuote, carte giocabili nello scarto).</p>

<h3>7. Verifica e installazione</h3>
<p>La scheda <b>Cosa resta da fare</b> non segnala nulla: il wizard ha scritto tutto. Con
<b>Salva e installa</b> il gioco va in <code>giochi/S_Klondike_wiz.py</code> e supera
<code>tools.verifica_struttura</code> e il validator. Si toglie dall'Analizzatore con
Strumenti → «Disinstalla gioco selezionato…».</p>

<div class="tip">
  <b>Varianti da provare:</b> il parametro <i>Carte per pescata</i> (<code>carte_pescate</code>,
  aggiunto in automatico; il Par della regola <code>pesca</code> ne è il valore predefinito) a
  <code>3</code> per la pesca a tre carte, direttamente dall'Analizzatore (vince molto meno); effetto <code>ricicla_tallone_n</code> per limitare i giri del
  tallone (il wizard aggiunge il parametro <code>n_round</code>). Con il modello
  <i>Nessun BT</i> e il nome <code>D_</code> il gioco prende sempre la prima mossa utile:
  vince circa il 30%, ed è utile per confrontare quanto rende il look-ahead.
</div>
</div>

<!-- ═══════════════════════════════════════════════════ MODELLI BT -->
<div class="section">
<h2>Modelli di Backtracking</h2>
<table>
  <tr><th>Modello</th><th>Quando usarlo</th><th>Complessita'</th></tr>
  <tr><td>Nessun BT (deterministico)</td><td>Il gioco non richiede scelte (es. Serpentone, Ferroviere)</td><td>O(n)</td></tr>
  <tr><td>Look-ahead sulle regole del wizard</td><td>Giochi S_ costruiti con il DSL: esplora le mosse fino a LOOKAHEAD livelli, senza codice da scrivere (Klondike)</td><td>Cresce con il livello</td></tr>
  <tr><td>BT DFS per-turno</td><td>Giochi a turni con mazzo (Aces Up, Piramide)</td><td>Media</td></tr>
  <tr><td>BT ricorsivo + alpha-beta</td><td>Giochi con stato grande e mosse multiple (Canfield)</td><td>Alta</td></tr>
  <tr><td>BT puro + cache persistente</td><td>Stato piccolo, molte ripetizioni (Coppie, Stella)</td><td>Media-alta</td></tr>
  <tr><td>BT senza cache + move ordering</td><td>Stato troppo grande per la cache</td><td>Alta</td></tr>
</table>
<p>Il parametro <b>Look-ahead Max</b> controlla la profondita' di ricerca:
valori bassi (1-2) sono veloci, valori alti (5-8) trovano soluzioni migliori ma sono piu' lenti.</p>
</div>

<!-- ═══════════════════════════════════════════════════ DESIGNER -->
<div class="section">
<h2>Designer Tavolo</h2>
<p>Il tab <b>Designer tavolo</b> permette di costruire il layout grafico del tavolo
in modo visivo. I widget disponibili sono:</p>
<table>
  <tr><th>Widget</th><th>Uso</th></tr>
  <tr><td>Pila</td><td>Singola pila di carte (tallone, pozzo, riserva)</td></tr>
  <tr><td>Tallone</td><td>Pila coperta (dorso visibile)</td></tr>
  <tr><td>Pozzo</td><td>Pila scarti con carta scoperta in cima</td></tr>
  <tr><td>Riga</td><td>N carte in fila orizzontale</td></tr>
  <tr><td>Colonna</td><td>N carte in pila verticale sovrapposta</td></tr>
  <tr><td>Griglia</td><td>Matrice N x M di carte</td></tr>
  <tr><td>Circolare</td><td>N carte disposte in cerchio</td></tr>
  <tr><td>Cornice</td><td>N pile lungo i lati di un rettangolo, con un lato aperto o tutti e quattro; si vede la cima di ogni pila (Crescent)</td></tr>
  <tr><td>Flauto di Pan</td><td>N pile di altezza crescente (Serpentone)</td></tr>
  <tr><td>Piramide</td><td>Struttura triangolare a N picchi (TriPeaks, Piramide)</td></tr>
  <tr><td>Contatore</td><td>Valore numerico (es. carte eliminate)</td></tr>
</table>
<p>Trascina i widget dalla palette al canvas. Con la griglia attiva si aggancia
alla griglia; senza griglia si posiziona liberamente (se rilasciato fuori dal canvas viene eliminato).
Il codice builder (tab <b>Builder</b>) viene rigenerato a ogni modifica, ed è quello che
«Salva e installa» mette nel file del gioco, come <code>disegna_tavolo</code>.</p>
<p><b>Come il Designer arriva al gioco:</b> un widget vale per la zona che ha il suo
<i>nome</i>. Il builder disegna la zona come vuole il suo tipo (le colonne a ventaglio, le basi
per seme in fila, …) dentro il rettangolo del widget: l'angolo in alto a sinistra è il punto di
partenza, la larghezza (l'altezza per le righe) divide le pile. Tutto il disegno è scalato per
riempire la scheda Partita. Le pile non si avvicinano oltre la larghezza di una carta. Un widget
senza riga nella scheda Tavolo aggiunge una zona nuova. «Esporta in Wizard» riempie il Designer
con le posizioni del tavolo del gioco.</p>
<p><b>Giochi esportati: il tavolo resta quello del gioco.</b> «Esporta in Wizard» porta nel
wizard anche il builder con cui il gioco disegna il tavolo, lo stesso della rigiocata di una
partita vinta o persa. Nella scheda 2 Tavolo è spuntata <i>Disegna il tavolo come il gioco
esportato</i>: il tab Builder mostra quel builder, e «Salva e installa» lo installa com'è, così
la disposizione delle carte (stella, orologio, colonne a scala, griglie…) resta identica. Il
Designer mostra sotto le zone, in trasparenza, il tavolo vero del gioco, come riferimento. Togli
la spunta per disegnare invece il tavolo dal Designer.</p>
<div class="tip">
  <b>Specchio Flauto di Pan:</b> nel pannello Proprieta' usa
  <i>Specchio D/S</i> per invertire l'ordine delle pile orizzontalmente,
  e <i>Specchio A/B</i> per invertire la direzione verticale.
</div>
</div>

<!-- ═══════════════════════════════════════════════════ ARCHITETTURA -->
<div class="section">
<h2>Architettura generata</h2>
<pre>
giochi/NomeGioco.py
  GIOCO_INFO          # metadati, input, output, tableau_spec
  class NomeGioco:
    __init__()        # inizializza stato, distribuisce carte
    _build_snapshot() # serializza stato per il replay
    _rango()          # helper: rango numerico carta
    _mosse_X()        # mosse legali per ogni regola DSL
    _applica_X()      # applica la mossa allo stato
    _mosse_da_stato() # aggrega tutte le mosse
    _applica_mossa()  # dispatcher
    _bt()             # backtracking (dal modello scelto)
    gioca()           # loop principale generato dal DSL
  gioca_n_partite_gui() # interfaccia standard per GameEngine
  disegna_tavolo()    # dallo snapshot al tavolo della scheda Partita (tab Builder)
</pre>

<h3>Cose da completare manualmente dopo la generazione</h3>
<p>Ciò che il wizard non sa scrivere è segnato nel codice con <code># DA COMPLETARE</code>.</p>
<ul>
  <li><code>__init__</code>: la distribuzione, se la sezione «Distribuzione iniziale» non la descrive</li>
  <li><code>_e_esposta()</code> e <code>_libera_sopra_piramide()</code>: copertura per piramide/griglia</li>
  <li>le sorgenti <code>esposta</code>, <code>qualsiasi_libera</code>, <code>estremo_riga</code>, <code>slot_singolo</code>, <code>mazzo_avversario</code></li>
  <li><code>_bt()</code>: euristica <code>_score()</code> adattata al gioco</li>
</ul>
</div>

<!-- ═══════════════════════════════════════════════════ TESTA -->
<div class="section">
<h2>Controlla compatibilita'</h2>
<p>Il pulsante <b>Controlla compatibilita'</b> esegue i seguenti controlli:</p>
<ul>
  <li>Sintassi Python valida (<code>compile()</code>)</li>
  <li><code>GIOCO_INFO</code> presente con tutti i campi obbligatori</li>
  <li><code>OutputConfig</code> con attributi <code>vittoria</code>, <code>asse_x</code>, <code>asse_y</code>, <code>metriche</code></li>
  <li>Classe gioco con <code>_build_snapshot()</code> e <code>gioca(callback_snapshot)</code></li>
  <li><code>gioca_n_partite_gui()</code> con tutti i parametri standard</li>
</ul>
<div class="tip class='warn'">
  Il test <b>non</b> esegue una partita completa — verifica solo la struttura.
  Per testare la logica del gioco usa il pulsante <b>Avvia</b> dalla finestra principale.
</div>
</div>

</body>
</html>
""")

# La Guida segue il tema (ui/palette.py): i colori fissi dell'HTML diventano
# quelli del tema attivo.
_FONDO_CODICE = mescola(BG, TEXT, 0.09)
for _vecchio, _nuovo in (("#1e1e2e", BG), ("#cdd6f4", TEXT), ("#cba6f7", ACCENT),
                         ("#45475a", BORDER), ("#89b4fa", ACCENT), ("#94e2d5", ACCENT2),
                         ("#313244", _FONDO_CODICE), ("#a6e3a1", ACCENT2), ("#f38ba8", WARN),
                         ("#1e3a2f", mescola(BG, ACCENT2, 0.14))):
    _WIZARD_HELP_HTML = _WIZARD_HELP_HTML.replace(_vecchio, _nuovo)


# Ancore delle sezioni della Guida: la «Guida attiva» scorre fino a quella giusta
_ANCORE_GUIDA = {
    "g_modifica": "Modificare un gioco esportato (es. Quadrato da Otto)",
    "g_flusso": "Flusso di lavoro: le schede",
    "g_analisi": "Analisi del gioco (file JSON)",
    "g_meta": "Metadati",
    "g_tableau": "Tableau Spec",
    "g_distrib": "Distribuzione iniziale",
    "g_mosse": "Regole Mosse (DSL)",
    "g_output": "Output config",
    "g_bt": "Modelli di Backtracking",
    "g_designer": "Designer Tavolo",
    "g_arch": "Architettura generata",
    "g_test": "Controlla compatibilita'",
}
for _a, _t in _ANCORE_GUIDA.items():
    _WIZARD_HELP_HTML = _WIZARD_HELP_HTML.replace(f"<h2>{_t}</h2>", f'<a name="{_a}"></a><h2>{_t}</h2>', 1)

# Sezione della Guida per ogni passo (scheda a sinistra) e per ogni scheda a destra
_GUIDA_PASSO = ("g_meta", "g_tableau", "g_distrib", "g_mosse", "g_mosse", "g_bt", "g_test")
# (schede in questo ordine: Codice, Builder, Designer tavolo, Cosa resta da fare, Assunzioni)
_GUIDA_DESTRA = ("g_arch", "g_arch", "g_designer", "g_test", "g_analisi")


def _guida_html() -> str:
    """La Guida con il glossario delle mosse, generato dalle liste del wizard."""
    segno = '<div class="section">\n<a name="g_output">'
    return tr_html(_WIZARD_HELP_HTML).replace(segno, glossario_mosse.sezione_guida() + segno, 1)


class _NumeriRiga(QWidget):
    """Colonna dei numeri di riga di un _EditorCodice."""

    def __init__(self, editor):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self):
        return QSize(self._editor.larghezza_numeri(), 0)

    def paintEvent(self, ev):
        self._editor.disegna_numeri(ev)


class _EditorCodice(QPlainTextEdit):
    """Visualizzatore di codice in sola lettura con il numero di ogni riga a sinistra
    (serve a ritrovare le righe citate negli errori di sintassi e di esecuzione)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._numeri = _NumeriRiga(self)
        self.blockCountChanged.connect(self._aggiorna_margine)
        self.updateRequest.connect(self._aggiorna_numeri)
        self._aggiorna_margine()

    def setFont(self, font):
        super().setFont(font)
        self._aggiorna_margine()

    def larghezza_numeri(self) -> int:
        cifre = max(3, len(str(max(1, self.blockCount()))))
        return 10 + self.fontMetrics().horizontalAdvance("9") * cifre

    def _aggiorna_margine(self, *_):
        self.setViewportMargins(self.larghezza_numeri(), 0, 0, 0)

    def _aggiorna_numeri(self, rect, dy):
        if dy:
            self._numeri.scroll(0, dy)
        else:
            self._numeri.update(0, rect.y(), self._numeri.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._aggiorna_margine()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        r = self.contentsRect()
        self._numeri.setGeometry(QRect(r.left(), r.top(), self.larghezza_numeri(), r.height()))

    def disegna_numeri(self, ev):
        p = QPainter(self._numeri)
        p.fillRect(ev.rect(), QColor(PANEL))
        p.setPen(QColor(MUTED))
        p.setFont(self.font())
        blocco = self.firstVisibleBlock()
        n = blocco.blockNumber()
        alto = round(self.blockBoundingGeometry(blocco).translated(self.contentOffset()).top())
        fondo = alto + round(self.blockBoundingRect(blocco).height())
        h = self.fontMetrics().height()
        while blocco.isValid() and alto <= ev.rect().bottom():
            if blocco.isVisible() and fondo >= ev.rect().top():
                p.drawText(0, alto, self._numeri.width() - 5, h,
                           Qt.AlignmentFlag.AlignRight, str(n + 1))
            blocco = blocco.next()
            alto = fondo
            fondo = alto + round(self.blockBoundingRect(blocco).height())
            n += 1
        p.end()


class _PySyntaxHL(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        kw_fmt = QTextCharFormat()
        kw_fmt.setForeground(QColor(ACCENT))
        kw_fmt.setFontWeight(QFont.Weight.Bold)
        str_fmt = QTextCharFormat()
        str_fmt.setForeground(QColor(CODE_STR))
        cmt_fmt = QTextCharFormat()
        cmt_fmt.setForeground(QColor(MUTED))
        builtin_fmt = QTextCharFormat()
        builtin_fmt.setForeground(QColor(ACCENT2))

        keywords = [
            "from", "import", "def", "class", "return", "if", "else",
            "elif", "for", "while", "True", "False", "None", "not",
            "and", "or", "in", "is", "lambda", "pass", "self",
        ]
        builtins = ["str", "int", "float", "bool", "list", "dict",
                    "Optional", "Callable", "GameEngine", "GameResult"]

        self._rules = []
        for kw in keywords:
            self._rules.append((QRegularExpression(rf"\b{kw}\b"), kw_fmt))
        for b in builtins:
            self._rules.append((QRegularExpression(rf"\b{b}\b"), builtin_fmt))
        self._rules.append((QRegularExpression(r'""".*?"""'), str_fmt))
        self._rules.append((QRegularExpression(r'"[^"\\]*(?:\\.[^"\\]*)*"'), str_fmt))
        self._rules.append((QRegularExpression(r"'[^'\\]*(?:\\.[^'\\]*)*'"), str_fmt))
        self._rules.append((QRegularExpression(r"#[^\n]*"), cmt_fmt))

    def highlightBlock(self, text):
        for pattern, fmt in self._rules:
            it = pattern.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), fmt)


# ---------------------------------------------------------------------------
# Pulsanti comuni alle righe: sposta su, sposta giù, duplica
# ---------------------------------------------------------------------------

def _tasti_ordine(row, lay, nota_su: str = "", nota_giu: str = ""):
    """Aggiunge a una riga i pulsanti ▲ ▼ ⧉ (``btn_su``, ``btn_giu``, ``btn_copia``)."""
    def tasto(testo, suggerimento):
        b = QToolButton()
        b.setText(testo)
        b.setFixedSize(24, 24)
        b.setToolTip(suggerimento)
        b.setStyleSheet(f"color: {ACCENT}; border: none;")
        if lay is not None:     # altrimenti li dispone chi chiama
            lay.addWidget(b)
        return b
    row.btn_su = tasto("▲", tr("Sposta la riga più in alto") + nota_su)
    row.btn_giu = tasto("▼", tr("Sposta la riga più in basso") + nota_giu)
    row.btn_copia = tasto("⧉", tr("Duplica: aggiunge sotto una copia di questa riga"))


# ---------------------------------------------------------------------------
# Widget per un singolo parametro input
# ---------------------------------------------------------------------------

class _ParamRow(QWidget):
    TIPI = TIPI_PARAMETRO

    def __init__(self, chiave="n_partite", etichetta="Partite",
                 tipo="intero", default="1000", minimo=1, massimo=999999, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(6)

        self.chiave    = QLineEdit(chiave);    self.chiave.setFixedWidth(110)
        self.etichetta = QLineEdit(etichetta); self.etichetta.setFixedWidth(130)
        self.tipo = QComboBox()
        for t in self.TIPI:
            self.tipo.addItem(tr(t), t)
        self.tipo.setCurrentIndex(self.TIPI.index(tipo) if tipo in self.TIPI else 0)
        self.tipo.setFixedWidth(90)
        _spiega_voci(self.tipo, "param.tipo")
        self.default = QLineEdit(str(default)); self.default.setFixedWidth(80)
        # limiti dei parametri interi (es. look-ahead 1–8, giri 2–9)
        self.minimo = QLineEdit(str(minimo)); self.minimo.setFixedWidth(46)
        self.minimo.setPlaceholderText("min"); self.minimo.setToolTip(aiuto("params.min"))
        self.massimo = QLineEdit(str(massimo)); self.massimo.setFixedWidth(60)
        self.massimo.setPlaceholderText("max"); self.massimo.setToolTip(aiuto("params.max"))
        self.tipo.currentIndexChanged.connect(self._aggiorna_limiti)

        self.btn_rimuovi = QToolButton()
        self.btn_rimuovi.setText("✕")
        self.btn_rimuovi.setFixedSize(24, 24)
        self.btn_rimuovi.setStyleSheet(f"color: {WARN}; border: none;")

        lay.addWidget(self.btn_rimuovi)
        _tasti_ordine(self, lay)
        for w in [self.chiave, self.etichetta, self.tipo, self.default, self.minimo, self.massimo]:
            lay.addWidget(w)
        lay.addStretch()
        self._aggiorna_limiti()

    def _aggiorna_limiti(self):
        intero = self.tipo.currentData() == "intero"
        self.minimo.setVisible(intero)
        self.massimo.setVisible(intero)

    def as_dict(self) -> dict:
        return riga_parametro(self.chiave.text(), self.etichetta.text(), self.tipo.currentData(),
                              self.default.text(), self.minimo.text(), self.massimo.text())


# ---------------------------------------------------------------------------
# Widget per una singola zona del tableau_spec
# ---------------------------------------------------------------------------

class _SpinPile(QSpinBox):
    """Casella «Pile»: quando è disattivata (zona con una pila sola) mostra «--»."""

    def textFromValue(self, valore):
        return super().textFromValue(valore) if self.isEnabled() else "--"

    def changeEvent(self, evento):
        super().changeEvent(evento)
        if evento.type() == QEvent.Type.EnabledChange:
            # Ridisegna il testo senza che venga riletto come un nuovo valore
            campo = self.lineEdit()
            campo.blockSignals(True)
            campo.setText(self.textFromValue(self.value()))
            campo.blockSignals(False)


def _a_capo(testo: str, larghezza: int = 80) -> str:
    """Manda a capo un suggerimento: Qt non lo fa per il testo semplice e le spiegazioni
    lunghe uscirebbero dallo schermo."""
    return "\n".join(textwrap.fill(riga, larghezza, break_long_words=False, break_on_hyphens=False)
                     for riga in testo.split("\n"))


def _spiega_voci(cb: QComboBox, campo: str):
    """Suggerimento su ogni voce dell'elenco aperto e, sulla tendina chiusa, quello della
    voce scelta (sotto il testo che il campo aveva già)."""
    significati = glossario_mosse.significati(campo)
    base = cb.toolTip()
    scritto = cb.currentText()

    def voce(i):
        dato = cb.itemData(i)
        return dato if isinstance(dato, str) and dato else cb.itemText(i)

    for i in range(cb.count()):
        testo = significati.get(voce(i))
        if testo:
            cb.setItemData(i, _a_capo(f"{cb.itemText(i)}\n{testo}"), Qt.ItemDataRole.ToolTipRole)
    if cb.isEditable() and cb.currentText() != scritto:
        cb.setEditText(scritto)     # Qt rimette la voce corrente al posto del testo scritto a mano

    def scelta(_=0):
        i = cb.currentIndex()
        testo = significati.get(voce(i)) if i >= 0 else None
        parti = [base, f"{cb.itemText(i)}: {testo}" if testo else ""]
        cb.setToolTip(_a_capo("\n\n".join(p for p in parti if p)))
        if cb.isEditable():
            cb.lineEdit().setToolTip(cb.toolTip())

    cb.currentIndexChanged.connect(scelta)
    cb.setMaxVisibleItems(20)
    scelta()


class _TooltipZone(QObject):
    """Completa il tooltip di un campo che nomina zone con ciò che quelle zone sono nel gioco:
    tipo, pile, carte ricevute all'inizio e regole che ci passano. Si legge al momento del
    tooltip perché tavolo, distribuzione e mosse possono cambiare."""
    def __init__(self, campo, solo_zone_note=False):
        super().__init__(campo)
        self._campo = campo
        self._base = campo.toolTip()
        self._solo_note = solo_zone_note
        campo.installEventFilter(self)

    def eventFilter(self, oggetto, evento):
        if evento.type() == QEvent.Type.ToolTip and oggetto is self._campo:
            testo = self._base
            finestra = oggetto.window()
            try:
                zone = finestra._zone_per_nome()
                nomi = [n.strip() for n in oggetto.text().replace("|", ",").split(",") if n.strip()]
                if self._solo_note:
                    nomi = [n for n in nomi if n in zone]
                righe = [glossario_mosse.descrivi_zona(n, zone, finestra._get_mosse_dsl(),
                                                       finestra._get_distrib()) + "."
                         for n in nomi]
                if righe:
                    testo = "\n\n".join([self._base, tr("Nel tuo gioco:")] + righe)
            except Exception:
                pass
            oggetto.setToolTip(testo)
        return False


class _ZonaRow(QWidget):
    def _aggiorna_tooltip_disposizione(self, testo):
        suggerimento = tooltip_disposizione(testo)
        self.disp_cb.setToolTip(suggerimento)
        self.disp_cb.lineEdit().setToolTip(suggerimento)

    def __init__(self, nome="tallone", tipo="pila", etichetta="", n=7, conta="a_mano", lati="",
                 disposizione="", sistemate=False, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(6)

        self.nome = QLineEdit(nome); self.nome.setFixedWidth(120)
        self.nome.setPlaceholderText(tr("nome attr self.*"))
        self.nome.setToolTip(aiuto("zone.nome"))
        _TooltipZone(self.nome)

        self.tipo_cb = QComboBox()
        self.tipo_cb.addItems(TIPI_ZONA)
        if tipo in TIPI_ZONA:
            self.tipo_cb.setCurrentIndex(TIPI_ZONA.index(tipo))
        self.tipo_cb.setFixedWidth(140)
        _spiega_voci(self.tipo_cb, "zone.tipo")

        self.etichetta = QLineEdit(etichetta or nome.replace("_", " ").title())
        self.etichetta.setFixedWidth(140)
        self.etichetta.setPlaceholderText(tr("label GUI"))

        self.n = _SpinPile()
        self.n.setRange(1, 104)  # trapunte e griglie con più posti di un mazzo
        self.n.setValue(int(n or 7))
        self.n.setFixedWidth(60)
        self.n.setToolTip(aiuto("zone.n"))
        self.conta_cb = QComboBox()
        self.conta_cb.setEditable(True)   # mosse(<regola>) si scrive con il nome della regola
        self.conta_cb.addItems(_CONTEGGI_CONTATORE)
        if conta in _CONTEGGI_CONTATORE:
            self.conta_cb.setCurrentIndex(_CONTEGGI_CONTATORE.index(conta))
        else:
            self.conta_cb.setEditText(conta)
        self.conta_cb.setFixedWidth(130)
        self.conta_cb.setToolTip(aiuto("zone.conta"))
        _spiega_voci(self.conta_cb, "zone.conta")
        self.lati_cb = QComboBox()
        self.lati_cb.setEditable(True)    # i numeri di pile per lato si scrivono a mano
        self.lati_cb.addItems(_LATI_CORNICE)
        self.lati_cb.setEditText(lati or _LATI_CORNICE[0])
        self.lati_cb.setFixedWidth(230)
        self.lati_cb.setToolTip(aiuto("zone.lati"))
        _spiega_voci(self.lati_cb, "zone.lati")
        self.disp_cb = QComboBox()
        self.disp_cb.setEditable(True)    # l'anello della stella si scrive a mano (stella:4…)
        self.disp_cb.addItems(_DISPOSIZIONI)
        # i dati delle voci prima del testo: cambiarli dopo riporta il campo alla voce corrente
        for i, voce in enumerate(_DISPOSIZIONI):
            self.disp_cb.setItemData(i, tooltip_disposizione(voce), Qt.ItemDataRole.ToolTipRole)
        self.disp_cb.setEditText(disposizione or _DISPOSIZIONI[0])
        self.disp_cb.setFixedWidth(110)
        # tooltip: spiegazione e disegno della voce scelta, e di ogni voce della tendina
        self.disp_cb.editTextChanged.connect(self._aggiorna_tooltip_disposizione)
        self._aggiorna_tooltip_disposizione(self.disp_cb.currentText())
        self.sist_chk = QCheckBox(tr("sistemate"))
        self.sist_chk.setChecked(bool(sistemate))
        self.sist_chk.setToolTip(aiuto("zone.sistemate"))
        self.tipo_cb.currentIndexChanged.connect(self._aggiorna_n)

        self.btn_rimuovi = QToolButton()
        self.btn_rimuovi.setText("✕")
        self.btn_rimuovi.setFixedSize(24, 24)
        self.btn_rimuovi.setStyleSheet(f"color: {WARN}; border: none;")

        lay.addWidget(self.btn_rimuovi)
        _tasti_ordine(self, lay)
        for w in [self.nome, self.tipo_cb, self.etichetta, self.n, self.conta_cb, self.lati_cb,
                  self.disp_cb, self.sist_chk]:
            lay.addWidget(w)
        lay.addStretch()
        self._aggiorna_n()

    def _aggiorna_n(self):
        self.n.setEnabled(self.tipo_cb.currentText() in TIPI_MULTI)
        self.conta_cb.setVisible(self.tipo_cb.currentText() == "contatore")
        self.lati_cb.setVisible(self.tipo_cb.currentText() == "cornice")
        self.disp_cb.setVisible(self.tipo_cb.currentText() in TIPI_DISPOSIZIONE)
        self.sist_chk.setVisible(self.tipo_cb.currentText() in TIPI_SISTEMATE)

    def as_dict(self) -> dict:
        return riga_zona(self.nome.text(), self.tipo_cb.currentText(), self.etichetta.text(),
                         self.n.value(), self.conta_cb.currentText(), self.lati_cb.currentText(),
                         self.disp_cb.currentText(), self.sist_chk.isChecked())



# ---------------------------------------------------------------------------
# Widget per una singola regola-mossa nel DSL
# ---------------------------------------------------------------------------

def _colora_numero(etichetta, si: bool):
    etichetta.setStyleSheet(f"background: {'#2e7d32' if si else '#c62828'}; color: white; "
                            "font-weight: bold; border-radius: 4px; padding: 1px 5px;")


class _BarraMenu(QMenuBar):
    """Barra dei menu con, al centro, il file del gioco aperto nel wizard."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._testo, self._gioco = "", ""
        self._nome = QLabel(self)
        self._nome.setStyleSheet(f"color: {MUTED}; font-size: 11px; background: transparent;")
        self._nome.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def mostra_file(self, percorso: str | None):
        # in evidenza il nome del gioco, ricavato dal file; accanto il percorso
        nome = os.path.splitext(os.path.basename(percorso or ""))[0]
        self._gioco = re.sub(r"^[SD]_|_wiz$", "", nome).replace("_", " ") or tr("Nuovo gioco")
        self._testo = percorso or ""
        self._nome.setToolTip(percorso or "")
        self._disponi()

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._disponi()

    def _disponi(self):
        # centrato nella barra, ma mai sopra i menu: se è lungo si accorcia a metà
        menu = max((self.actionGeometry(a).right() for a in self.actions()), default=0) + 12
        libero = max(0, self.width() - menu - 8)
        grassetto = self._nome.font()
        grassetto.setPixelSize(14)
        grassetto.setBold(True)
        misura_nome = QFontMetrics(grassetto).horizontalAdvance(self._gioco) + 16
        metrica = self._nome.fontMetrics()
        percorso = metrica.elidedText(self._testo, Qt.TextElideMode.ElideMiddle,
                                      max(0, libero - misura_nome - 24))
        largo = min(libero, misura_nome + metrica.horizontalAdvance(percorso) + 24)
        self._nome.setText(
            f"<span style='font-size:14px; font-weight:bold; color:{AMBER};'>"
            f"{html.escape(self._gioco)}</span>&nbsp;&nbsp;&nbsp;{html.escape(percorso)}")
        sinistra = max(menu, (self.width() - largo) // 2)
        self._nome.setGeometry(min(sinistra, self.width() - largo), 0, largo, self.height())


class _MossaRow(QWidget):
    """
    Rappresenta una regola di mossa nel mini-DSL:
        [nome] [da: sorgente] -> [a: destinazione] [se: condizione] [effetto] [×]
    """
    changed = None  # verrà impostato dalla finestra padre

    def __init__(self, nome="mossa", da="cima(zona)", a="pozzo",
                 condizione="sempre", effetto="nessuno",
                 da_zona="", a_zona="", param="", op="", condizione2="sempre",
                 parent=None):
        super().__init__(parent)
        # Due linee: da dove a dove va la carta; a quale condizione e con quale effetto
        # A sinistra la fascia con i pulsanti della riga, sul bordo; a destra le due linee
        cornice = QHBoxLayout(self)
        cornice.setContentsMargins(0, 0, 0, 1)
        cornice.setSpacing(8)
        fascia = QWidget()
        fascia.setObjectName("fasciaMossa")
        fascia.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        fascia.setStyleSheet(f"QWidget#fasciaMossa {{ background: {PANEL}; "
                             f"border-right: 2px solid {BORDER}; }}")
        tasti = QGridLayout(fascia)
        tasti.setContentsMargins(2, 4, 4, 4)
        tasti.setSpacing(2)
        cornice.addWidget(fascia)
        esterno = QVBoxLayout()
        esterno.setContentsMargins(0, 4, 0, 6)
        esterno.setSpacing(3)
        cornice.addLayout(esterno)
        lay = QHBoxLayout(); lay.setSpacing(4)
        lay2 = QHBoxLayout(); lay2.setSpacing(4)
        esterno.addLayout(lay); esterno.addLayout(lay2)
        lay3 = QHBoxLayout(); lay3.setSpacing(10)
        esterno.addLayout(lay3)
        self.setObjectName("rigaMossa")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#rigaMossa {{ border-bottom: 1px solid {BORDER}; }}")

        # Nome mossa
        self.nome = QLineEdit(nome)
        self.nome.setFixedWidth(120)
        self.nome.setPlaceholderText(tr("nome_mossa"))
        self.nome.setToolTip(tr("Identificatore della mossa (usato nel codice)"))

        # Sorgente
        self.da_cb = QComboBox()
        self.da_cb.addItems(_DSL_ZONE_TIPI)
        if da in _DSL_ZONE_TIPI:
            self.da_cb.setCurrentIndex(_DSL_ZONE_TIPI.index(da))
        self.da_cb.setFixedWidth(185)
        self.da_cb.setToolTip(tr("Sorgente della mossa"))

        self.da_zona = QLineEdit(da_zona)
        self.da_zona.setFixedWidth(80)
        self.da_zona.setPlaceholderText(tr("zona"))
        self.da_zona.setToolTip(tr("Nome dell'attributo self.* sorgente"))

        arr = QLabel("->")
        arr.setStyleSheet(f"color: {MUTED}; font-size: 12px;")

        # Destinazione
        self.a_cb = QComboBox()
        self.a_cb.addItems(_DSL_ZONE_TIPI)
        if a in _DSL_ZONE_TIPI:
            self.a_cb.setCurrentIndex(_DSL_ZONE_TIPI.index(a))
        self.a_cb.setFixedWidth(185)
        self.a_cb.setToolTip(tr("Destinazione della mossa"))

        self.a_zona = QLineEdit(a_zona)
        self.a_zona.setFixedWidth(80)
        self.a_zona.setPlaceholderText(tr("zona"))
        self.a_zona.setToolTip(tr("Nome dell'attributo self.* destinazione"))

        # Condizione
        lbl_se = QLabel(tr("se"))
        lbl_se.setStyleSheet(f"color: {MUTED}; font-size: 10px;")
        self.cond_cb = QComboBox()
        self.cond_cb.addItems(_DSL_CONDIZIONI)
        if condizione in _DSL_CONDIZIONI:
            self.cond_cb.setCurrentIndex(_DSL_CONDIZIONI.index(condizione))
        self.cond_cb.setFixedWidth(220)
        self.cond_cb.setToolTip(tr("Condizione di legalità della mossa"))

        # Seconda condizione, combinata con «o» / «e» (es. colore_alterno_scende o re_su_vuota)
        self.op_cb = QComboBox()
        self.op_cb.addItems(["", "o", "e"])
        self.op_cb.setCurrentIndex(["", "o", "e"].index(op) if op in ("", "o", "e") else 0)
        self.op_cb.setFixedWidth(40)
        self.op_cb.setToolTip(tr("Combina con una seconda condizione: o = basta una, e = servono entrambe"))
        self.cond2_cb = QComboBox()
        self.cond2_cb.addItems(_DSL_CONDIZIONI)
        if condizione2 in _DSL_CONDIZIONI:
            self.cond2_cb.setCurrentIndex(_DSL_CONDIZIONI.index(condizione2))
        self.cond2_cb.setFixedWidth(220)
        self.cond2_cb.setToolTip(tr("Seconda condizione (usata solo se è scelto «o» o «e»)"))
        self.op_cb.currentIndexChanged.connect(
            lambda _=0: self.cond2_cb.setEnabled(bool(self.op_cb.currentText())))
        self.cond2_cb.setEnabled(bool(op))

        # Parametro opzionale (es. somma target per piramide)
        self.param = QLineEdit(param)
        self.param.setFixedWidth(50)
        self.param.setPlaceholderText("par")
        self.param.setToolTip(aiuto("mosse.param"))

        # Effetto
        lbl_eff = QLabel(tr("effetto"))
        lbl_eff.setStyleSheet(f"color: {MUTED}; font-size: 10px;")
        self.eff_cb = QComboBox()
        self.eff_cb.addItems(_DSL_EFFETTI)
        if effetto in _DSL_EFFETTI:
            self.eff_cb.setCurrentIndex(_DSL_EFFETTI.index(effetto))
        self.eff_cb.setFixedWidth(175)
        self.eff_cb.setToolTip(tr("Effetto collaterale dopo l'applicazione"))

        # Rimuovi
        self.btn_rimuovi = QToolButton()
        self.btn_rimuovi.setText("✕")
        self.btn_rimuovi.setFixedSize(24, 24)
        self.btn_rimuovi.setStyleSheet(f"color: {WARN}; border: none;")

        def piccola(testo):
            l = QLabel(testo)
            l.setStyleSheet(f"color: {MUTED}; font-size: 10px;")
            return l

        _tasti_ordine(self, None, tr(" (priorità maggiore)"), tr(" (priorità minore)"))
        tasti.addWidget(self.btn_su, 0, 0)
        tasti.addWidget(self.btn_rimuovi, 0, 1)
        tasti.addWidget(self.btn_giu, 1, 0)
        tasti.addWidget(self.btn_copia, 1, 1)
        for w in [self.nome, piccola(tr("da", contesto="provenienza")), self.da_cb, self.da_zona, arr,
                  self.a_cb, self.a_zona]:
            lay.addWidget(w)
        lay.addStretch()
        lay2.addSpacing(28)     # la riga «se» rientra rispetto al nome della mossa
        for w in [lbl_se, self.cond_cb, self.op_cb, self.cond2_cb,
                  piccola(tr("par")), self.param, lbl_eff, self.eff_cb]:
            lay2.addWidget(w)
        lay2.addStretch()

        # «Quando vale»: la stessa cosa dei campi sopra, detta senza gergo
        self.quando_cb = QComboBox()
        for valore, testo_voce in (("scelta", tr("a scelta")), ("obbligatoria", tr("obbligatoria")),
                                   ("ripiego", tr("solo se non c'è altro"))):
            self.quando_cb.addItem(testo_voce, valore)
        self.quando_cb.setFixedWidth(185)
        self.quando_cb.setToolTip(tr("Obbligatoria: finché si può fare, le altre mosse non valgono. "
                                     "Solo se non c'è altro: vale quando le regole sopra non hanno mosse."))
        self.chk_alternativa = QCheckBox(tr("lascia scegliere anche la regola seguente"))
        self.chk_tondo = QCheckBox(tr("anche se le altre mosse girano in tondo"))
        self.chk_distribuzione = QCheckBox(tr("solo finché c'è il tallone"))
        lay3.addSpacing(28)
        for w in [piccola(tr("quando vale")), self.quando_cb, self.chk_alternativa,
                  self.chk_tondo, self.chk_distribuzione]:
            lay3.addWidget(w)
        lay3.addStretch()
        self.quando_cb.activated.connect(self._scegli_quando)
        for chk, vincolo in ((self.chk_alternativa, "in_alternativa"), (self.chk_tondo, "in_tondo"),
                             (self.chk_distribuzione, "restano:tallone")):
            chk.clicked.connect(lambda acceso, v=vincolo: self._scrivi_regola(
                lambda regola: alternative.imposta_vincolo(regola, v, acceso)))
        for segnale in (self.cond_cb.currentIndexChanged, self.cond2_cb.currentIndexChanged,
                        self.op_cb.currentIndexChanged, self.eff_cb.currentIndexChanged,
                        self.param.textChanged):
            segnale.connect(lambda _=0: self._leggi_quando())
        self._leggi_quando()

        self._collega_tooltip()

    def _leggi_quando(self):
        """Allinea «quando vale» e le caselle a condizione, effetto e parametro."""
        regola = self.as_dict()
        self.quando_cb.setCurrentIndex(self.quando_cb.findData(alternative.quando(regola)))
        self.chk_alternativa.setChecked(alternative.ha_vincolo(regola, "in_alternativa"))
        self.chk_tondo.setChecked(alternative.ha_vincolo(regola, "in_tondo"))
        self.chk_tondo.setVisible(alternative.quando(regola) == "ripiego")
        self.chk_distribuzione.setChecked(alternative.ha_vincolo(regola, "restano:tallone"))

    def _scegli_quando(self, _indice=0):
        valore = self.quando_cb.currentData()
        try:
            self._scrivi_regola(lambda regola: alternative.imposta_quando(regola, valore))
        except ValueError as e:
            QMessageBox.information(self, tr("Quando vale"), tr(
                "La regola ha già due condizioni: toglierne una prima ({errore}).", errore=e))
            self._leggi_quando()

    def _scrivi_regola(self, cambia):
        """Applica `cambia` alla regola e riporta il risultato nei campi."""
        regola = self.as_dict()
        cambia(regola)
        for cb, valore in ((self.cond_cb, regola["condizione"]), (self.cond2_cb, regola["condizione2"]),
                           (self.op_cb, regola["op"]), (self.eff_cb, regola["effetto"])):
            cb.setCurrentText(valore)
        self.param.setText(regola["param"])
        self._leggi_quando()

    def _collega_tooltip(self):
        """Aggiunge ai tooltip il significato di ciò che è scelto o scritto nei campi."""
        self._tendine = {"da": self.da_cb, "a": self.a_cb, "condizione": self.cond_cb,
                         "op": self.op_cb, "condizione2": self.cond2_cb, "effetto": self.eff_cb}
        for campo, cb in self._tendine.items():
            # anche sulle voci dell'elenco aperto, per scegliere sapendo cosa fanno
            for k in range(cb.count()):
                cb.setItemData(k, _a_capo(glossario_mosse.significato(campo, cb.itemText(k))),
                               Qt.ItemDataRole.ToolTipRole)
            cb.currentIndexChanged.connect(lambda _=0: self._aggiorna_tooltip())
            cb.setMaxVisibleItems(20)
        self._tooltip_par = self.param.toolTip()
        # campo -> widget; il testo di base si ricostruisce in _aggiorna_tooltip
        self._campi_tooltip = {"nome": self.nome, "da_zona": self.da_zona, "a_zona": self.a_zona,
                               "param": self.param, **self._tendine}
        self._tooltip_base = {w: w.toolTip() for w in self._campi_tooltip.values()}
        for w in self._campi_tooltip.values():
            w.installEventFilter(self)
        self._aggiorna_tooltip()

    def _aggiorna_tooltip(self):
        for campo, cb in self._tendine.items():
            self._tooltip_base[cb] = glossario_mosse.tooltip(campo, cb.currentText())
        condizioni = [self.cond_cb.currentText()]
        if self.op_cb.currentText():
            condizioni.append(self.cond2_cb.currentText())
        self._tooltip_base[self.param] = glossario_mosse.tooltip_parametro(
            self._tooltip_par, self.da_cb.currentText(), condizioni, self.eff_cb.currentText())

    def _riga_nella_lista(self):
        """Posizione di questa regola nella scheda Mosse (None se la riga non è nella finestra)."""
        finestra = self.window()
        righe = getattr(finestra, "_mossa_rows", [])
        return finestra, (righe.index(self) if self in righe else None)

    def eventFilter(self, oggetto, evento):
        """Il tooltip si completa al momento della comparsa: tavolo, distribuzione e altre
        regole possono essere cambiati dopo che la riga è stata scritta."""
        if evento.type() == QEvent.Type.ToolTip and oggetto in self._tooltip_base:
            base = self._tooltip_base[oggetto]
            finestra, indice = self._riga_nella_lista()
            if indice is not None:
                campo = next(c for c, w in self._campi_tooltip.items() if w is oggetto)
                try:
                    extra = glossario_mosse.contesto(
                        campo, indice, finestra._get_mosse_dsl(), finestra._zone_per_nome(),
                        finestra._get_distrib(), finestra._get_fine_dsl())
                    base = f"{base}\n\n{extra}"
                except Exception:
                    pass    # il tooltip generale resta comunque
            oggetto.setToolTip(_a_capo(base))
        return super().eventFilter(oggetto, evento)

    def as_dict(self) -> dict:
        return {
            "nome":       self.nome.text().strip() or "mossa",
            "da":         self.da_cb.currentText(),
            "da_zona":    self.da_zona.text().strip(),
            "a":          self.a_cb.currentText(),
            "a_zona":     self.a_zona.text().strip(),
            "condizione": self.cond_cb.currentText(),
            "op":         self.op_cb.currentText(),
            "condizione2": self.cond2_cb.currentText(),
            "param":      self.param.text().strip(),
            "effetto":    self.eff_cb.currentText(),
        }


# ---------------------------------------------------------------------------
# Widget per un passo della distribuzione iniziale
# ---------------------------------------------------------------------------

class _DistribRow(QWidget):
    """
    Un passo della distribuzione: [zona] [schema] [carte] [coperte].
    I passi si eseguono nell'ordine in cui compaiono, prendendo le carte dal mazzo.
    """
    def __init__(self, zona="tallone", schema="resto", carte=1, coperte="nessuna", parent=None,
                 scelte=""):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(4)

        self.zona = QLineEdit(zona)
        self.zona.setFixedWidth(90)
        self.zona.setPlaceholderText(tr("zona"))
        self.zona.setToolTip(aiuto("distrib.zona"))
        _TooltipZone(self.zona)

        self.schema_cb = QComboBox()
        self.schema_cb.addItems(_DISTRIB_SCHEMI)
        if schema in _DISTRIB_SCHEMI:
            self.schema_cb.setCurrentIndex(_DISTRIB_SCHEMI.index(schema))
        self.schema_cb.setFixedWidth(110)
        self.schema_cb.setToolTip(
            aiuto("distrib.schema"))
        _spiega_voci(self.schema_cb, "distribuzione.schema")

        self.carte = QSpinBox()
        self.carte.setRange(1, 104)
        self.carte.setValue(int(carte or 1))
        self.carte.setFixedWidth(60)
        self.carte.setToolTip(aiuto("distrib.carte"))

        self.coperte_cb = QComboBox()
        self.coperte_cb.addItems(_DISTRIB_COPERTE)
        if coperte in _DISTRIB_COPERTE:
            self.coperte_cb.setCurrentIndex(_DISTRIB_COPERTE.index(coperte))
        self.coperte_cb.setFixedWidth(130)
        self.coperte_cb.setToolTip(aiuto("distrib.coperte"))
        _spiega_voci(self.coperte_cb, "distribuzione.coperte")

        self.scelte = QLineEdit(scelte)
        self.scelte.setFixedWidth(150)
        self.scelte.setPlaceholderText("scelte")
        self.scelte.setToolTip(aiuto("distrib.scelte"))

        self.btn_rimuovi = QToolButton()
        self.btn_rimuovi.setText("✕")
        self.btn_rimuovi.setFixedSize(24, 24)
        self.btn_rimuovi.setStyleSheet(f"color: {WARN}; border: none;")

        self.schema_cb.currentIndexChanged.connect(self._aggiorna_carte)
        self._aggiorna_carte()

        lay.addWidget(self.btn_rimuovi)
        _tasti_ordine(self, lay)
        for w in [self.zona, self.schema_cb, self.carte, self.coperte_cb, self.scelte]:
            lay.addWidget(w)
        lay.addStretch()

    def _aggiorna_carte(self):
        self.carte.setEnabled(self.schema_cb.currentText() != "resto")

    def imposta_resto(self, quante):
        """Per il passo «resto» mostra quante carte restano (calcolate dal wizard: il campo
        non si modifica; per fissare il numero usare «n_carte»). None se dipende dal mazzo."""
        if self.schema_cb.currentText() != "resto":
            return
        self.carte.blockSignals(True)
        if quante is not None:
            self.carte.setValue(max(self.carte.minimum(), min(self.carte.maximum(), int(quante))))
        self.carte.blockSignals(False)
        self.carte.setToolTip(
            tr("Calcolato: le carte non ancora distribuite sono {quante} (con il mazzo predefinito).", quante=quante) if quante is not None else
            tr("Calcolato: dipende dal mazzo scelto (40 o 52 carte). Per fissare il numero di "
               "carte usa lo schema «n_carte»."))

    def as_dict(self) -> dict:
        return {
            "zona":    self.zona.text().strip(),
            "schema":  self.schema_cb.currentText(),
            "carte":   self.carte.value(),
            "coperte": self.coperte_cb.currentText(),
            **({"scelte": self.scelte.text().strip()} if self.scelte.text().strip() else {}),
        }


# ---------------------------------------------------------------------------
# Widget per le condizioni di fine partita nel DSL
# ---------------------------------------------------------------------------

class _FineRow(QWidget):
    """
    Coppia (tipo_fine, zona/valore) per vittoria o sconfitta.
    """
    def __init__(self, esito="vittoria", tipo="zona_vuota", zona="", valore="0", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(4)

        self.esito_cb = QComboBox()
        for esito_ in ("vittoria", "sconfitta"):
            self.esito_cb.addItem(tr(esito_), esito_)
        self.esito_cb.setCurrentIndex(0 if esito == "vittoria" else 1)
        self.esito_cb.setFixedWidth(90)
        _spiega_voci(self.esito_cb, "esito")

        self.tipo_cb = QComboBox()
        self.tipo_cb.addItems(_DSL_FINE_TIPI)
        if tipo in _DSL_FINE_TIPI:
            self.tipo_cb.setCurrentIndex(_DSL_FINE_TIPI.index(tipo))
        self.tipo_cb.setFixedWidth(180)
        _spiega_voci(self.tipo_cb, "fine.tipo")

        self.zona = QLineEdit(zona)
        self.zona.setFixedWidth(110)
        self.zona.setPlaceholderText(tr("zona/valore"))
        self.zona.setToolTip(aiuto("fine.zona"))
        _TooltipZone(self.zona, solo_zone_note=True)

        self.btn_rimuovi = QToolButton()
        self.btn_rimuovi.setText("✕")
        self.btn_rimuovi.setFixedSize(24, 24)
        self.btn_rimuovi.setStyleSheet(f"color: {WARN}; border: none;")

        lay.addWidget(self.btn_rimuovi)
        _tasti_ordine(self, lay)
        for w in [self.esito_cb, self.tipo_cb, self.zona]:
            lay.addWidget(w)
        lay.addStretch()

    def as_dict(self) -> dict:
        return {
            "esito": self.esito_cb.currentData(),
            "tipo":  self.tipo_cb.currentText(),
            "zona":  self.zona.text().strip(),
        }


# ---------------------------------------------------------------------------
# Finestra principale del Wizard
# ---------------------------------------------------------------------------

class FinestraScaffoldGioco(QDialog, GeneratoreGioco):
    #: nome del gioco, dopo «Salva e installa» o l'annullamento di un'installazione
    gioco_installato = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Wizard - Nuovo Gioco"))
        self.resize(1460, 860)
        self.setMinimumSize(1100, 680)

        self._param_rows:  list[_ParamRow]  = []
        self._zona_rows:   list[_ZonaRow]   = []
        self._mossa_rows:  list[_MossaRow]  = []
        self._fine_rows:   list[_FineRow]   = []
        self._distrib_rows: list[_DistribRow] = []
        self._undo_stack:  list[dict]       = []   # stack snapshot per undo
        self.installato: str | None = None          # nome del gioco installato
        # Builder del gioco esportato («Esporta in Wizard»): {"nome", "codice"} o None
        self._builder_orig: dict | None = None
        #: nome del gioco aperto con «Esporta in Wizard»: un gioco nuovo salvato da qui ne deriva
        self._esportato: str | None = None
        self._init_mode = True
        self._build_ui()
        self._widget_predefiniti()
        self._init_mode = False
        self._aggiorna_anteprima()
        self._segna_salvato()

    # ------------------------------------------------------------------
    # Uscita dal wizard
    # ------------------------------------------------------------------

    def _segna_salvato(self):
        """Da qui in poi si contano le modifiche: wizard appena aperto, gioco caricato o
        installato, analisi importata o esportata."""
        self._salvato = self._snap()

    def _modificato(self) -> bool:
        return self._snap() != self._salvato

    def reject(self):
        """Uscita da «Abbandona wizard», dal tasto Esc o dalla chiusura della finestra:
        con modifiche non salvate chiede conferma."""
        if self._modificato() and QMessageBox.question(
                self, tr("Abbandona wizard"),
                tr("Ci sono modifiche non salvate: uscendo vanno perse.\n\nAbbandonare il wizard?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        super().reject()

    # ------------------------------------------------------------------
    # Tavolo predefinito (casella del passo 2)
    # ------------------------------------------------------------------

    def _widget_predefiniti(self):
        """Mette nel Designer i widget delle zone predefinite che hanno la riga e non
        ce l'hanno ancora."""
        righe = {r.as_dict()["nome"] for r in self._zona_rows}
        canvas = self._designer._canvas
        presenti = [i.to_dict() for i in canvas.items]
        nomi = {e["nome"] for e in presenti}
        nuovi = [e for e in elementi_predefiniti()
                 if e["nome"] in righe and e["nome"] not in nomi]
        if nuovi:
            canvas.carica_elementi(presenti + nuovi)

    def _designer_intatto(self) -> bool:
        """Il Designer è vuoto o ha solo i widget predefiniti, mai toccati."""
        predefiniti = elementi_predefiniti()
        return all(i.to_dict() in predefiniti for i in self._designer._canvas.items)

    def _on_tavolo_predefinito(self, acceso: bool):
        """Spuntata: aggiunge le zone predefinite che mancano, con i loro widget, mosse,
        distribuzione e vittoria. Tolta: elimina quelle rimaste come erano."""
        self._push_undo()
        self._restore_snap(con_tavolo_predefinito(self._snap(), acceso))
        self._togli_builder_orig()
        self._aggiorna_anteprima()

    def _zona_da_widget(self, item):
        """Widget trascinato nel Designer: la scheda Tavolo riceve la riga della sua zona."""
        if item.tipo in TIPI_NON_ZONA:
            self._mossa_da_pulsante(item)
            return
        prima = self._snap()                        # per «Annulla»: senza widget né riga
        prima["designer"] = [d for d in prima["designer"] if d["nome"] != item.nome]
        self._undo_stack.append(prima)
        item.nome = nome_libero(item.nome, {r.as_dict()["nome"] for r in self._zona_rows})
        zona = elemento_tipo_zona(item.tipo)
        if zona in TIPI_MULTI:
            item.props["n"] = pile_del_widget(item.props)
        item.props["tipo_zona"] = zona
        init_prima, self._init_mode = self._init_mode, True
        try:
            self._aggiungi_zona(item.nome, zona, item.label, item.props.get("n", 7),
                                conta=item.props.get("conta", "a_mano"),
                                lati=item.props.get("lati", "") if zona == "cornice" else "")
        finally:
            self._init_mode = init_prima
        self._zona_rows[-1].elemento = item
        self._togli_builder_orig()
        self._aggiorna_anteprima()

    def _conteggi_possibili(self) -> list:
        """Che cosa può contare un contatore: [(testo, valore del campo «conta»)]."""
        return conteggi_possibili([r.as_dict() for r in self._mossa_rows])

    def _riga_del_widget(self, nome: str):
        return next((r for r in self._zona_rows if r.as_dict()["nome"] == nome), None)

    def _riga_dal_widget(self, item, nome_prima: str):
        """Nome, etichetta o struttura cambiati nel Designer valgono per la riga della zona."""
        row = None if item.tipo in TIPI_NON_ZONA else self._riga_del_widget(nome_prima)
        if row is None:
            return
        row.elemento = item
        if item.nome != nome_prima:
            row.nome.setText(item.nome)
        if item.label != row.etichetta.text():
            row.etichetta.setText(item.label)
        d = row.as_dict()
        if d["tipo"] in TIPI_MULTI and pile_del_widget(item.props) != d.get("n"):
            row.n.setValue(pile_del_widget(item.props))
        if d["tipo"] == "cornice" and item.props.get("lati"):
            row.lati_cb.setEditText(item.props["lati"])
        if d["tipo"] == "contatore" and item.props.get("conta"):
            row.conta_cb.setEditText(item.props["conta"])
        self._aggiorna_anteprima()

    # ── pulsanti del Designer ↔ regole del passo 4 ──

    def _pulsanti(self, nome_regola: str | None = None) -> list:
        """I pulsanti del Designer; con un nome, solo quelli che fanno quella regola."""
        return [i for i in self._designer._canvas.items
                if i.tipo == "pulsante" and (nome_regola is None or chiave_regola(
                    i.props.get("azione", "")) == chiave_regola(nome_regola))]

    def _mossa_da_pulsante(self, item):
        """Pulsante trascinato: prende la regola da pulsante che non ne ha ancora uno,
        altrimenti si chiede che cosa deve fare."""
        for r in self._mossa_rows:
            d = r.as_dict()
            if regola_a_pulsante(d) and not self._pulsanti(d["nome"]):
                item.props["azione"] = d["nome"]
                return
        # a trascinamento concluso: il riquadro non si apre dentro l'evento di rilascio
        QTimer.singleShot(0, lambda: self._configura_pulsante(item))

    def _regola_del_pulsante(self, item):
        chiave = chiave_regola(item.props.get("azione", ""))
        return next((r for r in self._mossa_rows
                     if chiave_regola(r.as_dict()["nome"]) == chiave), None)

    def _configura_pulsante(self, item):
        """Riquadro «Configura il pulsante»: azione, zone e che cosa serve."""
        if item not in self._designer._canvas.items:
            return
        row = self._regola_del_pulsante(item)
        dialogo = DialogoPulsante(
            [(d["nome"], d["tipo"]) for d in (r.as_dict() for r in self._zona_rows)],
            row.as_dict() if row else None, self)
        if dialogo.exec():
            self._applica_pulsante(item, dialogo.scelta())

    def _applica_pulsante(self, item, scelta: dict):
        """Crea zone e regola che mancano all'azione scelta e la assegna al pulsante."""
        canvas = self._designer._canvas
        azione = scelta["azione"]
        self._undo_stack.append(self._snap())            # un solo passo di annulla
        nuovo = componi(azione, scelta["zone"], scelta["attesa"], scelta["param"], item.to_dict(),
                        [r.as_dict()["nome"] for r in self._zona_rows],
                        [r.as_dict() for r in self._mossa_rows], [i.to_dict() for i in canvas.items])
        init_prima, self._init_mode = self._init_mode, True
        try:
            for zona in nuovo["zone"]:
                self._aggiungi_zona(zona["nome"], zona["tipo"], zona["etichetta"], zona.get("n", 7))
                y = max((i.y + i.h for i in canvas.items), default=0) + 16
                # si aggiunge senza ricaricare: il pulsante in configurazione resta lo stesso
                canvas.items.append(CanvasItem.from_dict(elemento_da_zona(zona, 16, y)))
            if nuovo["posto"] is not None:               # la regola di prima si riscrive
                vecchia = self._mossa_rows.pop(nuovo["posto"])
                vecchia.setParent(None)
            self._aggiungi_mossa(**nuovo["regola"])
            if nuovo["posto"] is not None:
                self._metti_riga(self._mossa_rows[-1], self._mossa_rows, self._mosse_layout, nuovo["posto"])
        finally:
            self._init_mode = init_prima
        item.props["azione"] = nuovo["regola"]["nome"]
        item.label = azione.etichetta
        canvas._select(item)
        self._togli_builder_orig()
        self._aggiorna_anteprima()
        canvas.layout_changed.emit()

    def _pulsante_dalla_mossa(self, row):
        """Una regola che sul tavolo si fa con un pulsante ne riceve uno nel Designer."""
        if not hasattr(self, "_designer") or getattr(self, "_init_mode", True):
            return
        d = row.as_dict()
        if not regola_a_pulsante(d) or self._pulsanti(d["nome"]):
            return
        canvas = self._designer._canvas
        elementi = [i.to_dict() for i in canvas.items]
        numero = 1
        while any(e["nome"] == f"pulsante_{numero}" for e in elementi):
            numero += 1
        y = max((e["y"] + e["h"] for e in elementi), default=0) + 16
        canvas.carica_elementi(elementi + [{
            "tipo": "pulsante", "nome": f"pulsante_{numero}", "label": "Pulsante",
            "x": 16, "y": y, "w": 152, "h": 48, "props": {"azione": d["nome"]}}])

    def _rinomina_azione(self, row):
        """I pulsanti seguono il nome della loro regola."""
        prima, nuovo = row.nome_prima, row.nome.text().strip()
        row.nome_prima = nuovo
        if not hasattr(self, "_designer") or getattr(self, "_init_mode", True):
            return
        altre = {r.nome.text().strip() for r in self._mossa_rows if r is not row}
        if prima and prima not in altre:
            row.pulsanti = self._pulsanti(prima)
        # mentre si scrive il nome può passare per quello di un'altra regola (o per il
        # vuoto): restano legati solo i pulsanti che erano già di questa
        row.pulsanti = [i for i in row.pulsanti if i in self._designer._canvas.items]
        for item in row.pulsanti:
            item.props["azione"] = nuovo
        if row.pulsanti:
            self._rileggi_proprieta()

    def _togli_pulsanti_della_mossa(self, nome: str):
        """La regola eliminata porta con sé i suoi pulsanti."""
        if not hasattr(self, "_designer") or not nome:
            return
        if any(chiave_regola(r.as_dict()["nome"]) == chiave_regola(nome)
               for r in self._mossa_rows):
            return
        via = [i.nome for i in self._pulsanti(nome)]
        if via:
            canvas = self._designer._canvas
            canvas.carica_elementi([i.to_dict() for i in canvas.items if i.nome not in via])

    def _rileggi_proprieta(self):
        """Il pannello delle proprietà mostra di nuovo l'elemento selezionato."""
        self._designer._props.set_item(self._designer._canvas._selected)
        self._designer._canvas.update()

    def _togli_righe_dei_widget(self, elementi: list):
        """Widget eliminati dal Designer: via anche le righe delle loro zone e le regole
        che si fanno solo con un pulsante, se nessun altro le usa."""
        righe = [r for r in (self._riga_del_widget(i.nome) for i in elementi
                             if i.tipo not in TIPI_NON_ZONA) if r is not None]
        azioni = {chiave_regola(i.props.get("azione", ""))
                  for i in elementi if i.tipo == "pulsante"}
        regole = [r for r in self._mossa_rows
                  if chiave_regola(r.as_dict()["nome"]) in azioni
                  and regola_a_pulsante(r.as_dict())
                  and not self._pulsanti(r.as_dict()["nome"])]
        if not righe and not regole:
            return
        prima = self._snap()                        # per «Annulla»: con i widget
        prima["designer"] += [i.to_dict() for i in elementi]
        self._undo_stack.append(prima)
        for r in righe:
            r.setParent(None)
            self._zona_rows.remove(r)
        for r in regole:
            r.setParent(None)
            self._mossa_rows.remove(r)
        self._aggiorna_anteprima()

    def _togli_dal_designer(self, nome: str):
        """La riga di una zona eliminata porta con sé il suo widget, che altrimenti
        resterebbe una zona del gioco."""
        if not hasattr(self, "_designer"):
            return
        canvas = self._designer._canvas
        restano = [i.to_dict() for i in canvas.items
                   if i.nome != nome or i.tipo in TIPI_NON_ZONA]
        if len(restano) < len(canvas.items):
            canvas.carica_elementi(restano)

    def _rinomina_nel_designer(self, row):
        """Il widget segue il nome della riga della sua zona."""
        prima, row.nome_prima = row.nome_prima, row.as_dict()["nome"]
        if not hasattr(self, "_designer") or getattr(self, "_init_mode", True):
            return
        canvas = self._designer._canvas
        if row.elemento not in canvas.items:
            row.elemento = next((i for i in canvas.items
                                 if i.nome == prima and i.tipo not in TIPI_NON_ZONA), None)
        if row.elemento is not None:
            row.elemento.nome = row.nome_prima
            canvas.update()

    # ------------------------------------------------------------------
    # Costruzione UI
    # ------------------------------------------------------------------

    def _build_ui(self):
        root_vlay = QVBoxLayout(self)
        root_vlay.setContentsMargins(0, 0, 0, 0)
        root_vlay.setSpacing(0)

        # ── Menu bar Edit ─────────────────────────────────────────────
        menubar = self._barra_menu = _BarraMenu(self)
        menubar.setFixedHeight(24)
        menubar.setStyleSheet(
            f"QMenuBar {{ background: {PANEL2}; color: {TEXT}; font-size: 11px; }}"
            f"QMenuBar::item:selected {{ background: {trasparente(ACCENT, 0.20)}; }}"
            f"QMenu {{ background: {PANEL2}; color: {TEXT}; border: 1px solid {BORDER}; }}"
            f"QMenu::item:selected {{ background: {trasparente(ACCENT, 0.27)}; }}"
        )
        menu_edit = menubar.addMenu(tr("Modifica"))

        act_undo = menu_edit.addAction(tr("↩  Annulla ultima aggiunta"))
        act_undo.setShortcut("Ctrl+Z")
        act_undo.triggered.connect(self._undo)

        menu_edit.addSeparator()

        act_reset = menu_edit.addAction(tr("⟳  Ripristina valori iniziali…"))
        act_reset.triggered.connect(self._reset)

        menu_edit.addSeparator()

        act_test = menu_edit.addAction(tr("Controlla compatibilità"))
        act_test.setShortcut("F5")
        act_test.triggered.connect(self._testa_scaffold)

        act_copy = menu_edit.addAction(tr("⎘  Copia codice negli appunti"))
        act_copy.setShortcut("Ctrl+Shift+C")
        act_copy.triggered.connect(self._esporta_appunti)

        menu_edit.addSeparator()

        act_installa = menu_edit.addAction(tr("💾  Salva e installa…"))
        act_installa.setShortcut("Ctrl+S")
        act_installa.triggered.connect(self._salva_e_installa)

        act_disinstalla = menu_edit.addAction(tr("⎌  Annulla ultima installazione…"))
        act_disinstalla.triggered.connect(self._annulla_installazione)

        menu_esempi = menubar.addMenu(tr("Esempi"))
        # Gli esempi sono le analisi in analisi/: si scelgono, importano ed esportano
        # nella finestra Esempi (ui/finestra_esempi.py)
        act_esempi = menu_esempi.addAction(tr("Esempi…"))
        act_esempi.setShortcut("Ctrl+Shift+E")
        act_esempi.triggered.connect(self._apri_esempi)
        menu_esempi.addSeparator()
        act_importa_es = menu_esempi.addAction(tr("Importa da esempio…"))
        act_importa_es.triggered.connect(lambda: self._importa_analisi())
        act_importa = menu_esempi.addAction(tr("Importa da database…"))
        act_importa.setShortcut("Ctrl+I")
        act_importa.triggered.connect(self._importa_da_database)
        act_esporta = menu_esempi.addAction(tr("Esporta analisi gioco…"))
        act_esporta.triggered.connect(self._esporta_analisi)
        menu_esempi.addSeparator()
        act_guida = menu_esempi.addAction(tr("Guida del Wizard"))
        act_guida.setShortcut("F1")
        act_guida.triggered.connect(self._mostra_guida)

        menubar.mostra_file(None)
        root_vlay.addWidget(menubar)
        root_vlay.addLayout(self._build_barra_vista())

        root = QHBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)
        root_vlay.addLayout(root)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter = splitter
        root.addWidget(splitter)

        # Pannello sinistro: una scheda per ogni passo della costruzione del gioco
        left = QWidget(); left.setMinimumWidth(560)
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(12, 10, 8, 10)
        left_lay.setSpacing(6)
        self._tabs_passi = QTabWidget()
        self._tabs_passi.setDocumentMode(True)
        # L'ordine di costruzione conta: il modello BT prima dei parametri (riga lookahead_max)
        sez_gioco = self._build_section_meta()
        sez_bt = self._build_section_bt()
        sez_input = self._build_section_input()
        sez_output = self._build_section_output()
        for (titolo, spiegazione), in_piu, sezioni in [
            (passo("gioco"),
             tr(" «Avanti» passa alla sezione dopo e, finite le sezioni, al passo 2."),
             [(sez_gioco, 1)]),
            (passo("tavolo"),
             tr(" Il Designer tavolo, a destra, decide dove si vedono nella scheda Partita."),
             [(self._build_section_tableau_spec(), 1)]),
            (passo("distribuzione"), "", [(self._build_section_distribuzione(), 1)]),
            (passo("mosse"), "", [(self._build_section_mosse(), 1)]),
            (passo("fine"), "", [(self._build_section_fine(), 1)]),
            (passo("strategia"), "", [(sez_bt, 0), (sez_input, 1), (sez_output, 0)]),
            ((tr("7 Installa"),
              tr("Controlla «Cosa resta da fare» (a destra), prova il codice e installa il gioco "
                 "nell'Analizzatore.")), "", [(self._build_section_verifica(), 1)]),
        ]:
            self._tabs_passi.addTab(self._pagina_passo(spiegazione + in_piu, sezioni), titolo)
        # A sinistra la Guida compare sotto i passi quando si lavora a destra («Guida attiva»)
        self._help_sx = QTextBrowser()
        self._help_sx.setOpenExternalLinks(True)
        self._help_sx.setStyleSheet(
            f"background-color: {BG}; color: {TEXT};"
            f" border: 1px solid {BORDER}; border-radius: 6px;")
        self._help_sx.setHtml(_guida_html())
        self._help_sx.setVisible(False)
        self._split_sx = QSplitter(Qt.Orientation.Vertical)
        self._split_sx.addWidget(self._tabs_passi)
        self._split_sx.addWidget(self._help_sx)
        self._split_sx.setStretchFactor(0, 3)
        self._split_sx.setStretchFactor(1, 2)
        left_lay.addWidget(self._split_sx, 1)
        left_lay.addWidget(self._build_navigazione())
        splitter.addWidget(left)

        # Pannello destro: due tab anteprima
        right = QWidget(); right.setMinimumWidth(480)
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(8, 12, 12, 12)
        right_lay.setSpacing(6)

        self._tabs_anteprima = QTabWidget()

        mono = QFont("JetBrains Mono, Fira Mono, Consolas, monospace", 10)
        stile = (f"background-color: {BG}; color: {TEXT};"
                 f" border: 1px solid {BORDER}; border-radius: 6px;")

        self._anteprima = _EditorCodice()
        self._anteprima.setReadOnly(True)
        self._anteprima.setFont(mono)
        self._anteprima.setStyleSheet(stile)
        self._hl = _PySyntaxHL(self._anteprima.document())
        self._tabs_anteprima.addTab(self._anteprima, tr("Codice"))

        self._anteprima_builder = _EditorCodice()
        self._anteprima_builder.setReadOnly(True)
        self._anteprima_builder.setFont(mono)
        self._anteprima_builder.setStyleSheet(stile)
        self._hl2 = _PySyntaxHL(self._anteprima_builder.document())
        self._tabs_anteprima.addTab(self._anteprima_builder, tr("Builder"))

        # --- INIZIO INTEGRAZIONE DESIGNER TAVOLO ---
        self._designer = TableauDesignerWidget(parent=self)
        self._designer.codice_cambiato.connect(self._on_designer_changed)
        self._tavolo_vero = None            # ui.tavolo_vero.TavoloVero del gioco descritto
        self._designer._canvas.tavolo_vero = self._disegna_tavolo_vero
        self._designer._canvas.aggiunto.connect(self._zona_da_widget)
        self._designer._canvas.eliminati.connect(self._togli_righe_dei_widget)
        self._designer._props.modificato.connect(self._riga_dal_widget)
        self._designer._props.configura.connect(self._configura_pulsante)
        self._designer._props.regole = lambda: [r.as_dict()["nome"] for r in self._mossa_rows]
        self._designer._props.conteggi = self._conteggi_possibili
        self._designer._canvas.nomi_zone = lambda: {r.as_dict()["nome"] for r in self._zona_rows}
        self._designer.fullscreen_toggled.connect(self._on_designer_fullscreen)
        self._tabs_anteprima.addTab(self._designer, tr("Designer tavolo"))
        # --- FINE INTEGRAZIONE DESIGNER TAVOLO ---

        # Tab Help
        self._help_browser = QTextBrowser()
        self._help_browser.setOpenExternalLinks(True)
        self._help_browser.setStyleSheet(
            f"background-color: {BG}; color: {TEXT};"
            f" border: 1px solid {BORDER}; border-radius: 6px;"
        )
        self._help_browser.setHtml(_guida_html())
        # (la scheda Guida si aggiunge per ultima, dopo «Cosa resta da fare» e «Assunzioni»)

        # Scheda «Cosa resta da fare»: limiti della configurazione e punti DA COMPLETARE
        self._lista_resta = QListWidget()
        self._lista_resta.setWordWrap(True)
        self._lista_resta.setStyleSheet(
            f"QListWidget {{ background-color: {BG}; color: {TEXT};"
            f" border: 1px solid {BORDER}; border-radius: 6px; padding: 4px; }}"
            f"QListWidget::item {{ padding: 3px 2px; }}")
        self._lista_resta.itemClicked.connect(self._vai_alla_riga)
        # Menu contestuale come nelle altre schede: copia negli appunti
        self._lista_resta.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self._lista_resta.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._lista_resta.customContextMenuRequested.connect(self._menu_cosa_resta)
        from PyQt6.QtGui import QShortcut, QKeySequence
        _copia = QShortcut(QKeySequence.StandardKey.Copy, self._lista_resta)
        _copia.setContext(Qt.ShortcutContext.WidgetShortcut)
        _copia.activated.connect(lambda: QApplication.clipboard().setText(
            "\n".join(i.text() for i in self._lista_resta.selectedItems())))
        self._tabs_anteprima.addTab(self._lista_resta, tr("Cosa resta da fare"))

        # Scheda «Assunzioni»: le note dell'analisi importata (fonte, scelte fatte
        # dove le regole non erano chiare, regole da completare a mano)
        # con il controllo umano: una casella «Accettata» per ogni assunzione
        self._assunzioni = QScrollArea()
        self._assunzioni.setWidgetResizable(True)
        self._assunzioni.setObjectName("schedaAssunzioni")
        self._tabs_anteprima.addTab(self._assunzioni, tr("Assunzioni"))
        self._tabs_anteprima.addTab(self._help_browser, tr("Guida"))
        self._aggiorna_assunzioni()

        right_lay.addWidget(self._tabs_anteprima)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        self._tabs_passi.currentChanged.connect(self._on_passo_cambiato)
        self._tabs_anteprima.currentChanged.connect(self._on_tab_destra_cambiata)
        self._on_passo_cambiato(0)
        QApplication.instance().focusChanged.connect(self._on_focus_cambiato)

    def _menu_cosa_resta(self, pos):
        """Menu contestuale di «Cosa resta da fare»: copia le voci scelte o tutte."""
        from PyQt6.QtWidgets import QMenu
        from PyQt6.QtGui import QKeySequence
        lista = self._lista_resta
        scelte = lista.selectedItems() or ([lista.itemAt(pos)] if lista.itemAt(pos) else [])
        menu = QMenu(self)
        copia = menu.addAction(tr("Copia"))
        copia.setShortcut(QKeySequence.StandardKey.Copy)
        copia.setEnabled(bool(scelte))
        tutto = menu.addAction(tr("Copia tutto"))
        tutto.setEnabled(lista.count() > 0)
        menu.addSeparator()
        seleziona = menu.addAction(tr("Seleziona tutto"))
        seleziona.setShortcut(QKeySequence.StandardKey.SelectAll)
        azione = menu.exec(lista.viewport().mapToGlobal(pos))
        if azione is copia:
            QApplication.clipboard().setText("\n".join(i.text() for i in scelte))
        elif azione is tutto:
            QApplication.clipboard().setText(
                "\n".join(lista.item(k).text() for k in range(lista.count())))
        elif azione is seleziona:
            lista.selectAll()

    def _on_designer_fullscreen(self, espandi: bool):
        """Nasconde il pannello sinistro quando il designer è espanso a tutto schermo."""
        # Lo splitter ha index 0 = pannello sinistro, index 1 = pannello destro (tabs)
        self._splitter.widget(0).setVisible(not espandi and self._vista != "dx")

    def _on_designer_changed(self):
        """Aggiorna il tab del builder layout in base alle modifiche del designer visivo."""
        self._togli_builder_orig()
        try:
            self._anteprima_builder.setPlainText(self._genera_builder_layout())
        except Exception as e:
            self._anteprima_builder.setPlainText(f"# Errore builder:\n# {e}")

    def _togli_builder_orig(self):
        """Una modifica del tavolo fatta dall'utente (Designer, tipo o numero di pile di una
        zona) vale solo se il builder viene generato da lì: il builder del gioco esportato
        (es. Otto) la ignorerebbe e il tavolo e la rigiocata resterebbero quelli vecchi.
        Durante i caricamenti (_init_mode) non si tocca nulla."""
        chk = getattr(self, "_chk_builder_orig", None)
        if chk is None or getattr(self, "_init_mode", True) or not chk.isChecked():
            return
        chk.setChecked(False)
        chk.setToolTip(chk.toolTip() + tr("\n\nLa spunta è stata tolta perché hai modificato il tavolo."))

    def _zona_al_designer(self, row):
        """Etichetta e numero di pile cambiati nella riga di una zona valgono anche per il
        suo elemento del Designer (la cui anteprima e il cui builder li leggono da lì)."""
        if not hasattr(self, "_designer") or getattr(self, "_init_mode", True):
            return
        d = row.as_dict()
        for it in self._designer._canvas.items:
            if it.nome != d["nome"] or it.tipo in ("pulsante",):
                continue
            it.label = d.get("etichetta") or it.label
            if d["tipo"] == "contatore":
                it.props["conta"] = d.get("conta", "a_mano")
            if d["tipo"] in self._TIPI_MULTI:
                n = int(d.get("n", 7))
                it.props["n"] = n
                if it.tipo == "griglia":
                    nc = max(1, int(it.props.get("n_cols", 4)))
                    if nc * int(it.props.get("n_rows", 1)) != n:
                        it.props["n_rows"] = -(-n // nc)
            self._designer._canvas.update()

    def _section_box(self, titolo):
        box = QGroupBox(titolo)
        box.setStyleSheet(
            f"QGroupBox {{ color: {ACCENT}; font-size: 11px; font-weight: bold;"
            f" border: 1px solid {trasparente(ACCENT, 0.33)}; border-radius: 6px; margin-top: 10px;"
            f" padding-top: 4px; }}"
            f"QGroupBox::title {{ subcontrol-origin: margin; left: 10px;"
            f" padding: 0 4px; background: {BG}; }}"
        )
        lay = QVBoxLayout(box)
        lay.setSpacing(6)
        lay.setContentsMargins(10, 14, 10, 8)  # sinistra, top, destra, bottom
        return box, lay

    def _lbl(self, testo):
        """Label didascalia con colore distinto dal grigio."""
        l = QLabel(testo)
        l.setStyleSheet(f"color: {ACCENT2}; font-size: 11px;")
        return l

    def _field_style(self):
        """Stile comune per campi editabili (evidenziati)."""
        return (f"background-color: {PANEL2}; color: {TEXT};"
                f" border: 1px solid {trasparente(ACCENT, 0.27)}; border-radius: 4px; padding: 2px 4px;")

    def _add_btn(self, parent_box, callback):
        """Crea un pulsante + e lo posiziona in alto a destra nel titolo del QGroupBox."""
        btn = QToolButton(parent_box)
        btn.setText(" ＋ ")
        btn.setFixedSize(22, 22)
        btn.setStyleSheet(
            f"QToolButton {{ color: {ACCENT}; background: {PANEL2}; border: 1px solid {trasparente(ACCENT, 0.40)};"
            f" border-radius: 3px; font-size: 12px; font-weight: bold; padding: 0; }}"
            f"QToolButton:hover {{ background: {trasparente(ACCENT, 0.20)}; }}"
        )
        # clicked emette (checked: bool) — usiamo lambda per ignorarlo
        btn.clicked.connect(lambda _=False: callback())
        # Posizionamento: angolo in alto a destra del box — aggiornato al resize
        btn.setToolTip(tr("Aggiungi"))
        # Il bottone si posiziona via moveEvent del box
        parent_box.installEventFilter(self)
        self._plus_btns = getattr(self, "_plus_btns", [])
        self._plus_btns.append((btn, parent_box))
        return btn

    def _add_btn_label(self, parent_box, callback, label=""):
        """Variante di _add_btn con tooltip diverso."""
        btn = self._add_btn(parent_box, callback)
        btn.setToolTip(tr("Aggiungi {label}", label=label))
        return btn

    def eventFilter(self, obj, event):
        from PyQt6.QtCore import QEvent
        if event.type() == QEvent.Type.Resize:
            for btn, box in getattr(self, "_plus_btns", []):
                if box is obj:
                    btn.move(box.width() - 28, 0)
        return super().eventFilter(obj, event)

    def _build_section_meta(self):
        box, lay = self._section_box(tr("Il gioco"))
        form = QFormLayout(); form.setSpacing(6)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        fs = self._field_style()

        self._inp_nome = QLineEdit("D_NuovoGioco_wiz")
        self._inp_nome.setStyleSheet(fs)
        self._inp_nome.setToolTip(
            aiuto("meta.nome"))
        self._inp_nome.textChanged.connect(self._aggiorna_anteprima)
        self._inp_nome.textChanged.connect(self._aggiorna_nome_finale)
        self._inp_nome.editingFinished.connect(self._normalizza_nome)
        self._lbl_nome_finale = QLabel()
        self._lbl_nome_finale.setStyleSheet(f"color: {AMBER}; font-size: 11px;")
        riga_nome = QVBoxLayout(); riga_nome.setSpacing(2)
        riga_nome.addWidget(self._inp_nome)
        riga_nome.addWidget(self._lbl_nome_finale)
        self._lbl_nome_finale.setVisible(False)
        form.addRow(self._lbl(tr("Nome:")), riga_nome)

        self._build_section_mazzo(form)
        lay.addLayout(form)

        # le regole: non un testo libero, ma le voci del formato standard
        self._inp_desc = EditorDescrizione()
        self._inp_desc.textChanged.connect(self._aggiorna_anteprima)
        self._inp_desc.textChanged.connect(self._aggiorna_navigazione)
        lay.addWidget(self._lbl(tr("Descrizione del gioco:")))
        lay.addWidget(self._inp_desc, 1)
        return box

    def _build_section_bt(self):
        """Passo 6: modello di ricerca con cui un gioco S_ sceglie la mossa."""
        box, lay = self._section_box(tr("Strategia (modello BT)"))
        form = QFormLayout(); form.setSpacing(6)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bt_row = QHBoxLayout()
        self._cb_bt = QComboBox()
        self._cb_bt.setMinimumWidth(320)
        for m in BT_MODELLI:
            self._cb_bt.addItem(tr(m["label"]), userData=m["id"])
        _spiega_voci(self._cb_bt, "strategia.modello")
        self._cb_bt.currentIndexChanged.connect(self._on_bt_changed)
        bt_row.addWidget(self._cb_bt)
        self._btn_bt_info = QToolButton()
        self._btn_bt_info.setText("ℹ")
        self._btn_bt_info.setToolTip(tr("Mostra descrizione del modello BT selezionato"))
        self._btn_bt_info.clicked.connect(self._mostra_info_bt)
        bt_row.addWidget(self._btn_bt_info)
        bt_row.addStretch()
        form.addRow(self._lbl(tr("Modello BT:")), bt_row)
        # Motore di ricerca (core/motori_bt.py) per il look-ahead sulle regole: «Modello
        # del gioco» è il _valuta generato; gli altri si scrivono nel blocco MOTORE-BT
        from core.motori_bt import MOTORI
        motore_row = QHBoxLayout()
        self._cb_motore = QComboBox()
        self._cb_motore.setMinimumWidth(320)
        for m in MOTORI.values():
            self._cb_motore.addItem(f"{m.sigla}  {tr(m.nome)}", userData=m.id)
            self._cb_motore.setItemData(self._cb_motore.count() - 1, tr(m.breve),
                                        Qt.ItemDataRole.ToolTipRole)
        self._cb_motore.setToolTip(
            aiuto("meta.motore"))
        self._cb_motore.currentIndexChanged.connect(self._aggiorna_anteprima)
        motore_row.addWidget(self._cb_motore)
        motore_row.addStretch()
        self._lbl_motore = self._lbl(tr("Motore di ricerca:"))
        form.addRow(self._lbl_motore, motore_row)
        lay.addLayout(form)
        return box

    def _motore_corrente(self) -> str:
        """Id del motore di ricerca scelto («gioco» se il modello BT non è il look-ahead)."""
        if not hasattr(self, "_cb_motore") or self._bt_corrente()["id"] != "lookahead_regole":
            return "gioco"
        return self._cb_motore.currentData() or "gioco"

    def _imposta_motore(self, motore: str):
        if hasattr(self, "_cb_motore"):
            i = self._cb_motore.findData(motore or "gioco")
            self._cb_motore.setCurrentIndex(max(i, 0))

    def _build_section_mazzo(self, form):
        """Righe del mazzo e dei giocatori del passo 1."""
        mazzo_gioc_row = QHBoxLayout(); mazzo_gioc_row.setSpacing(10)
        self._chk_40 = QCheckBox(tr("40 carte"))
        self._chk_52 = QCheckBox(tr("52 carte")); self._chk_52.setChecked(True)
        self._chk_doppio = QCheckBox(tr("×2 senza assi"))
        self._chk_doppio.setToolTip(
            aiuto("meta.doppio"))
        for chk in [self._chk_40, self._chk_52, self._chk_doppio]:
            chk.stateChanged.connect(self._aggiorna_anteprima)
            chk.setStyleSheet(f"color: {TEXT}; font-size: 11px;")
            mazzo_gioc_row.addWidget(chk)
        # Con entrambi i mazzi il gioco chiede quale usare: questo è il predefinito
        self._cb_mazzo_def = QComboBox()
        for mazzo in ("52 carte", "40 carte"):
            self._cb_mazzo_def.addItem(tr(mazzo), mazzo)
        self._cb_mazzo_def.setToolTip(aiuto("meta.mazzo_def"))
        _spiega_voci(self._cb_mazzo_def, "mazzo_def")
        self._cb_mazzo_def.setStyleSheet(self._field_style())
        self._cb_mazzo_def.currentIndexChanged.connect(self._aggiorna_anteprima)
        mazzo_gioc_row.addWidget(self._cb_mazzo_def)

        def _mostra_def():
            self._cb_mazzo_def.setVisible(self._chk_40.isChecked() and self._chk_52.isChecked())
        self._chk_40.stateChanged.connect(_mostra_def)
        self._chk_52.stateChanged.connect(_mostra_def)
        _mostra_def()
        mazzo_gioc_row.addWidget(self._lbl(tr("Mazzi:")))
        self._sp_mazzi = QSpinBox()
        self._sp_mazzi.setRange(1, 8)
        self._sp_mazzi.setFixedWidth(48)
        self._sp_mazzi.setStyleSheet(self._field_style())
        self._sp_mazzi.setToolTip(aiuto("meta.n_mazzi"))
        self._sp_mazzi.valueChanged.connect(self._aggiorna_anteprima)
        mazzo_gioc_row.addWidget(self._sp_mazzi)
        mazzo_gioc_row.addWidget(self._lbl(tr("Semi:")))
        self._inp_semi = QLineEdit("cqfp")
        self._inp_semi.setFixedWidth(52)
        self._inp_semi.setStyleSheet(self._field_style())
        self._inp_semi.setToolTip(aiuto("meta.semi"))
        self._inp_semi.textChanged.connect(self._aggiorna_anteprima)
        mazzo_gioc_row.addWidget(self._inp_semi)
        mazzo_gioc_row.addWidget(self._lbl(tr("Senza:")))
        self._inp_senza = QLineEdit()
        self._inp_senza.setFixedWidth(170)
        self._inp_senza.setStyleSheet(self._field_style())
        self._inp_senza.setToolTip(aiuto("meta.senza"))
        self._inp_senza.textChanged.connect(self._aggiorna_anteprima)
        mazzo_gioc_row.addWidget(self._inp_senza)
        mazzo_gioc_row.addStretch()
        form.addRow(self._lbl(tr("Mazzo:")), mazzo_gioc_row)
        mazzo_gioc_row = QHBoxLayout(); mazzo_gioc_row.setSpacing(10)
        mazzo_gioc_row.addWidget(self._lbl(tr("Jolly:")))
        self._sp_jolly = QSpinBox()
        self._sp_jolly.setRange(0, 8)
        self._sp_jolly.setFixedWidth(48)
        self._sp_jolly.setStyleSheet(self._field_style())
        self._sp_jolly.setToolTip(aiuto("meta.jolly"))
        self._sp_jolly.valueChanged.connect(self._aggiorna_anteprima)
        mazzo_gioc_row.addWidget(self._sp_jolly)
        mazzo_gioc_row.addWidget(self._lbl(tr("Valori in punti:")))
        self._inp_forza = QLineEdit()
        self._inp_forza.setFixedWidth(70)
        self._inp_forza.setStyleSheet(self._field_style())
        self._inp_forza.setToolTip(aiuto("meta.forza"))
        self._inp_forza.textChanged.connect(self._aggiorna_anteprima)
        mazzo_gioc_row.addWidget(self._inp_forza)
        sep_mv = QLabel("|")
        sep_mv.setStyleSheet(f"color: {BORDER}; padding: 0 4px;")
        mazzo_gioc_row.addWidget(sep_mv)
        mazzo_gioc_row.addWidget(self._lbl(tr("Giocatori:")))
        self._sp_giocatori = QSpinBox()
        self._sp_giocatori.setRange(1, 4)
        self._sp_giocatori.setValue(1)
        self._sp_giocatori.setFixedWidth(48)
        self._sp_giocatori.setStyleSheet(self._field_style())
        self._sp_giocatori.setToolTip(aiuto("meta.gioc"))
        self._sp_giocatori.valueChanged.connect(self._aggiorna_anteprima)
        mazzo_gioc_row.addWidget(self._sp_giocatori)
        mazzo_gioc_row.addWidget(self._lbl(tr("Genere:")))
        self._cb_genere = QComboBox()
        for chiave, testo in {"": "Solitario", **GENERI}.items():
            self._cb_genere.addItem(tr(testo), chiave)
        self._cb_genere.setStyleSheet(self._field_style())
        self._cb_genere.setToolTip(aiuto("meta.genere"))
        self._cb_genere.currentIndexChanged.connect(self._aggiorna_anteprima)
        mazzo_gioc_row.addWidget(self._cb_genere)
        mazzo_gioc_row.addStretch()
        form.addRow("", mazzo_gioc_row)

    def _build_section_input(self):
        box, lay = self._section_box(tr("Parametri (modificabili nell'Analizzatore)"))
        # Pulsante + nell'angolo in alto a destra del titolo
        self._btn_add_param = self._add_btn(box, self._aggiungi_param)
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(110); scroll.setStyleSheet(stile_pannello("", PANEL2) + " QScrollArea { border: none; }")
        self._params_container = QWidget()
        self._params_layout = QVBoxLayout(self._params_container)
        self._params_layout.setContentsMargins(0, 0, 0, 0)
        self._params_layout.setSpacing(2)
        self._params_layout.addStretch()
        scroll.setWidget(self._params_container)
        lay.addWidget(scroll)
        self._aggiungi_param("n_partite",    "Partite",      "intero",   "1000")
        self._aggiungi_param("lookahead_max","Look-ahead Max","intero",   "2")
        self._lk_row = self._param_rows[-1]
        return box

    def _build_section_output(self):
        box, lay = self._section_box(tr("Risultati (OutputConfigBuilder)"))
        form = QFormLayout(); form.setSpacing(6)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        fs = self._field_style()
        tv_row = QHBoxLayout(); tv_row.setSpacing(6)
        self._inp_vittoria_val   = QLineEdit("0");        self._inp_vittoria_val.setFixedWidth(52)
        self._inp_vittoria_label = QLineEdit("Vittoria"); self._inp_vittoria_label.setFixedWidth(90)
        for w in [self._inp_vittoria_val, self._inp_vittoria_label]:
            w.setStyleSheet(fs)
        tv_row.addWidget(self._lbl(tr("label:")))
        tv_row.addWidget(self._inp_vittoria_val)
        tv_row.addWidget(self._inp_vittoria_label)
        tv_row.addStretch()
        form.addRow(self._lbl(tr("target_valore:")), tv_row)

        ist_row = QHBoxLayout(); ist_row.setSpacing(6)
        self._inp_asse_x = QLineEdit("Carte rimaste"); self._inp_asse_x.setFixedWidth(120)
        self._inp_asse_y = QLineEdit("Frequenza");     self._inp_asse_y.setFixedWidth(90)
        for w in [self._inp_asse_x, self._inp_asse_y]:
            w.setStyleSheet(fs)
        ist_row.addWidget(self._inp_asse_x)
        ist_row.addWidget(self._lbl("Y:"))
        ist_row.addWidget(self._inp_asse_y)
        ist_row.addStretch()
        form.addRow(self._lbl(tr("istogramma:")), ist_row)

        self._inp_risultato = QLineEdit("carte_rimaste")
        self._inp_risultato.setStyleSheet(fs)
        self._inp_risultato.setToolTip(
            aiuto("meta.risultato"))
        form.addRow(self._lbl(tr("risultato:")), self._inp_risultato)

        met_row = QHBoxLayout(); met_row.setSpacing(4)
        self._chk_metriche = {}
        for m in METRICHE:
            chk = QCheckBox(m); chk.setChecked(True)
            chk.stateChanged.connect(self._aggiorna_anteprima)
            chk.setStyleSheet(f"font-size: 10px; color: {TEXT};")
            met_row.addWidget(chk); self._chk_metriche[m] = chk
        met_row.addStretch()
        form.addRow(self._lbl(tr("metriche:")), met_row)

        lay.addLayout(form)
        for w in [self._inp_vittoria_val, self._inp_vittoria_label,
                  self._inp_asse_x, self._inp_asse_y, self._inp_risultato]:
            w.textChanged.connect(self._aggiorna_anteprima)
        return box

    def _build_section_tableau_spec(self):
        box, lay = self._section_box(tr("Zone del tavolo (tableau_spec)"))
        self._btn_add_zona = self._add_btn(box, self._aggiungi_zona)

        ltype_row = QHBoxLayout()
        ltype_row.addWidget(self._lbl(tr("Layout:")))
        self._cb_layout = QComboBox()
        self._cb_layout.addItems(LAYOUT_TIPI)
        self._cb_layout.setFixedWidth(110)
        self._cb_layout.setStyleSheet(self._field_style())
        _spiega_voci(self._cb_layout, "layout")
        self._cb_layout.currentIndexChanged.connect(self._aggiorna_anteprima)
        ltype_row.addWidget(self._cb_layout)
        ltype_row.addSpacing(16)
        self._chk_predefinito = QCheckBox(tr("Tavolo predefinito"))
        self._chk_predefinito.setToolTip(
            tr("Tallone, tableau, pozzo e basi per seme, con i loro widget nel Designer, le due "
               "mosse, la distribuzione e la vittoria. Togliendo la spunta si eliminano quelli "
               "rimasti come erano."))
        self._chk_predefinito.setStyleSheet(f"color: {TEXT};")
        self._chk_predefinito.setChecked(True)
        self._chk_predefinito.clicked.connect(self._on_tavolo_predefinito)
        ltype_row.addWidget(self._chk_predefinito)
        ltype_row.addStretch()
        lay.addLayout(ltype_row)

        # Gioco esportato: il tavolo si disegna con il suo builder, come nella rigiocata
        self._chk_builder_orig = QCheckBox(
            tr("Disegna il tavolo come il gioco esportato"))
        self._chk_builder_orig.setToolTip(
            tr("Il builder del tavolo è quello del gioco da cui è stato esportato il wizard: la "
               "disposizione delle carte resta identica. Finché è spuntata, il Designer tavolo "
               "serve solo da riferimento; togli la spunta per disegnare il tavolo dal Designer."))
        self._chk_builder_orig.setStyleSheet(f"color: {TEXT};")
        self._chk_builder_orig.setVisible(False)
        self._chk_builder_orig.toggled.connect(self._aggiorna_anteprima)
        lay.addWidget(self._chk_builder_orig)

        hdr = QHBoxLayout(); hdr.setSpacing(6)
        for lbl, w in [("", 4 * 24 + 3 * 6), (tr("Nome (self.*)"), 120), (tr("Tipo zona"), 140), (tr("Etichetta GUI"), 140),
                       (tr("Pile"), 60)]:
            l = QLabel(lbl); l.setFixedWidth(w)
            l.setStyleSheet(f"color: {ACCENT2}; font-size: 10px;")
            hdr.addWidget(l)
        hdr.addStretch(); lay.addLayout(hdr)

        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(120); scroll.setStyleSheet(stile_pannello("", PANEL2) + " QScrollArea { border: none; }")
        self._zone_container = QWidget()
        self._zone_layout = QVBoxLayout(self._zone_container)
        self._zone_layout.setContentsMargins(0, 0, 0, 0)
        self._zone_layout.setSpacing(2); self._zone_layout.addStretch()
        scroll.setWidget(self._zone_container); lay.addWidget(scroll)

        for zona in ZONE_PREDEFINITE:
            self._aggiungi_zona(*zona)
        return box

    def _build_section_distribuzione(self):
        """Sezione: distribuzione iniziale delle carte nelle zone."""
        box, lay = self._section_box(tr("Distribuzione iniziale"))
        hdr = QHBoxLayout(); hdr.setSpacing(4)
        for lbl, w in [("", 4 * 24 + 3 * 4), (tr("Zona"), 90), (tr("Schema"), 110), (tr("Carte"), 60), (tr("Coperte"), 130)]:
            l = QLabel(lbl); l.setFixedWidth(w)
            l.setStyleSheet(f"color: {ACCENT2}; font-size: 10px;")
            hdr.addWidget(l)
        hdr.addStretch(); lay.addLayout(hdr)

        scroll_d = QScrollArea(); scroll_d.setWidgetResizable(True)
        scroll_d.setMinimumHeight(80)
        scroll_d.setStyleSheet(stile_pannello("", PANEL2) + " QScrollArea { border: none; }")
        self._distrib_container = QWidget()
        self._distrib_layout = QVBoxLayout(self._distrib_container)
        self._distrib_layout.setContentsMargins(0, 0, 0, 0)
        self._distrib_layout.setSpacing(2); self._distrib_layout.addStretch()
        scroll_d.setWidget(self._distrib_container); lay.addWidget(scroll_d)

        self._btn_add_distrib = self._add_btn(box, self._aggiungi_distrib)
        for passo in DISTRIB_PREDEFINITA:
            self._aggiungi_distrib(*passo)
        return box

    def _aggiungi_distrib(self, zona="tallone", schema="resto", carte=1, coperte="nessuna",
                          scelte=""):
        self._push_undo()
        row = _DistribRow(zona, schema, carte, coperte, scelte=scelte)
        self._distrib_layout.insertWidget(self._distrib_layout.count() - 1, row)
        self._distrib_rows.append(row)
        def _rm():
            row.setParent(None)
            if row in self._distrib_rows: self._distrib_rows.remove(row)
            self._aggiorna_anteprima()
        row.btn_rimuovi.clicked.connect(_rm)
        self._collega_tasti(row, self._distrib_rows, self._distrib_layout, self._duplica_distrib)
        row.zona.textChanged.connect(self._aggiorna_anteprima)
        row.carte.valueChanged.connect(self._aggiorna_anteprima)
        row.schema_cb.currentIndexChanged.connect(self._aggiorna_anteprima)
        row.coperte_cb.currentIndexChanged.connect(self._aggiorna_anteprima)

    def _build_section_fine(self):
        """Sezione DSL: condizioni di fine partita (GroupBox separato)."""
        box, lay = self._section_box(tr("Condizioni di vittoria e sconfitta"))

        scroll_f = QScrollArea(); scroll_f.setWidgetResizable(True)
        scroll_f.setMinimumHeight(90)
        scroll_f.setStyleSheet(stile_pannello("", PANEL2) + " QScrollArea { border: none; }")
        self._fine_container = QWidget()
        self._fine_layout = QVBoxLayout(self._fine_container)
        self._fine_layout.setContentsMargins(0, 0, 0, 0)
        self._fine_layout.setSpacing(2); self._fine_layout.addStretch()
        scroll_f.setWidget(self._fine_container); lay.addWidget(scroll_f)

        self._btn_add_fine = self._add_btn(box, self._aggiungi_fine)

        self._aggiungi_fine("vittoria",   "basi_complete", "basi")
        self._aggiungi_fine("sconfitta",  "nessuna_mossa","")
        return box

    def _build_section_mosse(self):
        """Sezione DSL: regole delle mosse."""
        box, lay = self._section_box(tr("Regole delle mosse"))

        # ── Scroll area mosse ─────────────────────────────────────────
        scroll_m = QScrollArea(); scroll_m.setWidgetResizable(True)
        scroll_m.setMinimumHeight(110)
        scroll_m.setStyleSheet(stile_pannello("", PANEL2) + " QScrollArea { border: none; }")
        self._mosse_container = QWidget()
        self._mosse_layout = QVBoxLayout(self._mosse_container)
        self._mosse_layout.setContentsMargins(0, 0, 0, 0)
        self._mosse_layout.setSpacing(2); self._mosse_layout.addStretch()
        scroll_m.setWidget(self._mosse_container); lay.addWidget(scroll_m)

        self._btn_add_mossa = self._add_btn(box, self._aggiungi_mossa)

        # Default iniziali
        for mossa in MOSSE_PREDEFINITE:
            self._aggiungi_mossa(*mossa)
        return box

    def _aggiungi_mossa(self, nome="mossa", da="cima(zona)", da_zona="",
                        a="pozzo", a_zona="", condizione="sempre",
                        param="", effetto="nessuno", op="", condizione2="sempre"):
        self._push_undo()
        row = _MossaRow(nome, da, a, condizione, effetto, da_zona, a_zona, param,
                        op, condizione2)
        self._mosse_layout.insertWidget(self._mosse_layout.count() - 1, row)
        self._mossa_rows.append(row)
        row.nome_prima, row.pulsanti = row.nome.text().strip(), []
        row.nome.textChanged.connect(lambda _t, _r=row: self._rinomina_azione(_r))
        for cb in (row.da_cb, row.a_cb, row.eff_cb):
            cb.currentIndexChanged.connect(lambda _i, _r=row: self._pulsante_dalla_mossa(_r))
        def _rm():
            row.setParent(None)
            if row in self._mossa_rows: self._mossa_rows.remove(row)
            self._togli_pulsanti_della_mossa(row.as_dict()["nome"])
            self._aggiorna_anteprima()
        row.btn_rimuovi.clicked.connect(_rm)
        self._collega_tasti(row, self._mossa_rows, self._mosse_layout, self._duplica_mossa)
        for w in [row.nome, row.da_zona, row.a_zona, row.param]:
            w.textChanged.connect(self._aggiorna_anteprima)
        for cb in [row.da_cb, row.a_cb, row.cond_cb, row.eff_cb, row.op_cb, row.cond2_cb]:
            cb.currentIndexChanged.connect(self._aggiorna_anteprima)

    def _collega_tasti(self, row, righe: list, layout, duplica):
        """Collega i pulsanti ▲ ▼ ⧉ di una riga di un elenco dei passi 2-6."""
        row.btn_su.clicked.connect(lambda: self._sposta_riga(row, righe, layout, -1))
        row.btn_giu.clicked.connect(lambda: self._sposta_riga(row, righe, layout, +1))
        row.btn_copia.clicked.connect(lambda: duplica(row))

    def _metti_riga(self, row, righe: list, layout, posizione: int):
        """Porta una riga alla posizione data, nell'elenco e a video."""
        righe.remove(row)
        righe.insert(posizione, row)
        layout.removeWidget(row)
        layout.insertWidget(posizione, row)
        self._aggiorna_anteprima()

    def _sposta_riga(self, row, righe: list, layout, passo: int):
        """Sposta una riga in su (-1) o in giù (+1)."""
        nuova = righe.index(row) + passo
        if 0 <= nuova < len(righe):
            self._push_undo()
            self._metti_riga(row, righe, layout, nuova)

    @staticmethod
    def _etichetta_copia(etichetta: str, nome_nuovo: str) -> str:
        """L'etichetta della copia, con lo stesso numero del nome nuovo
        («Basi» → «Basi 2» per «basi_2»). Un'etichetta vuota resta vuota."""
        base = re.sub(r"\s+\d+$", "", etichetta.strip())
        return f"{base} {nome_nuovo.rsplit('_', 1)[-1]}" if base else ""

    # I metodi _aggiungi_* salvano da sé il punto per «Annulla»

    def _duplica_mossa(self, row):
        """Copia, subito sotto, una mossa con un nome non ancora usato. Se una zona della
        mossa ha la gemella con lo stesso numero della copia (``basi`` → ``basi_2`` per
        ``base_colonna_2``), la copia usa quella."""
        dati = row.as_dict()
        dati["nome"] = nome_libero(dati["nome"], {r.as_dict()["nome"] for r in self._mossa_rows})
        numero = dati["nome"].rsplit("_", 1)[-1]
        zone = {r.as_dict()["nome"] for r in self._zona_rows}
        for chiave in ("da_zona", "a_zona"):
            gemella = re.sub(r"_\d+$", "", dati[chiave]) + "_" + numero
            if gemella in zone:
                dati[chiave] = gemella
        self._aggiungi_mossa(**dati)
        self._metti_riga(self._mossa_rows[-1], self._mossa_rows, self._mosse_layout,
                         self._mossa_rows.index(row) + 1)
        self._pulsante_dalla_mossa(self._mossa_rows[self._mossa_rows.index(row) + 1])

    def _duplica_param(self, row):
        """Copia, subito sotto, un parametro con una chiave non ancora usata."""
        chiave = nome_libero(row.as_dict()["chiave"],
                                   {r.as_dict()["chiave"] for r in self._param_rows})
        self._aggiungi_param(chiave, self._etichetta_copia(row.etichetta.text(), chiave),
                             row.tipo.currentData(),
                             row.default.text(), row.minimo.text(), row.massimo.text())
        self._metti_riga(self._param_rows[-1], self._param_rows, self._params_layout,
                         self._param_rows.index(row) + 1)

    def _duplica_zona(self, row):
        """Copia, subito sotto, una zona con nome ed etichetta nuovi; se è disegnata nel Designer
        copia anche il suo elemento, accanto all'originale."""
        dati = row.as_dict()
        originale = dati["nome"]
        dati["nome"] = nome_libero(originale, {r.as_dict()["nome"] for r in self._zona_rows})
        dati["etichetta"] = self._etichetta_copia(dati["etichetta"], dati["nome"])
        self._aggiungi_zona(**dati)
        self._metti_riga(self._zona_rows[-1], self._zona_rows, self._zone_layout,
                         self._zona_rows.index(row) + 1)
        if not hasattr(self, "_designer"):
            return
        elementi = [i.to_dict() for i in self._designer._canvas.items]
        disegno = next((e for e in elementi
                        if e["nome"] == originale and e["tipo"] != "pulsante"), None)
        if disegno:
            copia = json.loads(json.dumps(disegno))
            copia["nome"] = dati["nome"]
            copia["label"] = self._etichetta_copia(copia.get("label", ""), dati["nome"])
            copia["x"] += copia["w"] + 16
            self._designer._canvas.carica_elementi(elementi + [copia])
            self._togli_builder_orig()
            self._aggiorna_anteprima()

    def _duplica_distrib(self, row):
        """Copia, subito sotto, un passo della distribuzione."""
        self._aggiungi_distrib(**row.as_dict())
        self._metti_riga(self._distrib_rows[-1], self._distrib_rows, self._distrib_layout,
                         self._distrib_rows.index(row) + 1)

    def _duplica_fine(self, row):
        """Copia, subito sotto, una condizione di fine partita."""
        self._aggiungi_fine(**row.as_dict())
        self._metti_riga(self._fine_rows[-1], self._fine_rows, self._fine_layout,
                         self._fine_rows.index(row) + 1)

    def _aggiungi_fine(self, esito="vittoria", tipo="zona_vuota", zona=""):
        self._push_undo()
        row = _FineRow(esito, tipo, zona)
        self._fine_layout.insertWidget(self._fine_layout.count() - 1, row)
        self._fine_rows.append(row)
        def _rm():
            row.setParent(None)
            if row in self._fine_rows: self._fine_rows.remove(row)
            self._aggiorna_anteprima()
        row.btn_rimuovi.clicked.connect(_rm)
        self._collega_tasti(row, self._fine_rows, self._fine_layout, self._duplica_fine)
        row.esito_cb.currentIndexChanged.connect(self._aggiorna_anteprima)
        row.tipo_cb.currentIndexChanged.connect(self._aggiorna_anteprima)
        row.zona.textChanged.connect(self._aggiorna_anteprima)

    # ------------------------------------------------------------------
    # Da dove legge il generatore (core/generatore_gioco.py): i campi della finestra
    # ------------------------------------------------------------------

    _LETTURE = {
        "nome":      lambda f: f._inp_nome.text(),
        "desc":      lambda f: f._inp_desc.toPlainText(),
        "bt":        lambda f: f._cb_bt.currentIndex(),
        "motore":    lambda f: f._motore_corrente(),
        "m40":       lambda f: f._chk_40.isChecked(),
        "m52":       lambda f: f._chk_52.isChecked(),
        "mazzo_def": lambda f: f._cb_mazzo_def.currentData(),
        "doppio":    lambda f: f._chk_doppio.isChecked(),
        "n_mazzi":   lambda f: f._sp_mazzi.value(),
        "semi":      lambda f: f._inp_semi.text(),
        "senza":     lambda f: f._inp_senza.text(),
        "jolly":     lambda f: f._sp_jolly.value(),
        "forza":     lambda f: f._inp_forza.text(),
        "genere":    lambda f: f._cb_genere.currentData(),
        "gioc":      lambda f: f._sp_giocatori.value(),
        "vit_val":   lambda f: f._inp_vittoria_val.text(),
        "vit_lbl":   lambda f: f._inp_vittoria_label.text(),
        "asse_x":    lambda f: f._inp_asse_x.text(),
        "asse_y":    lambda f: f._inp_asse_y.text(),
        "risultato": lambda f: f._inp_risultato.text(),
        "metriche":  lambda f: {k: chk.isChecked() for k, chk in f._chk_metriche.items()},
        "layout":    lambda f: f._cb_layout.currentIndex(),
        "usa_builder_orig": lambda f: f._chk_builder_orig.isChecked(),
    }

    def _meta(self, chiave: str):
        return self._LETTURE[chiave](self)

    def _righe(self, quali: str) -> list[dict]:
        righe = {"params": "_param_rows", "zone": "_zona_rows", "mosse": "_mossa_rows",
                 "fine": "_fine_rows", "distrib": "_distrib_rows"}[quali]
        return [r.as_dict() for r in getattr(self, righe)]

    def _elementi(self) -> list:
        return self._designer._canvas.items if hasattr(self, "_designer") else []

    def _push_undo(self):
        """Salva snapshot corrente prima di una modifica (no-op durante init)."""
        if getattr(self, "_init_mode", True):
            return
        self._undo_stack.append(self._snap())
        if len(self._undo_stack) > 50:
            self._undo_stack.pop(0)

    def _restore_snap(self, snap: dict):
        """Ripristina lo stato da uno snapshot."""
        init_prima, self._init_mode = getattr(self, "_init_mode", False), True  # niente undo intermedi
        try:
            self._ripristina_righe(snap)
        finally:
            self._init_mode = init_prima
        self._on_bt_changed()

    def _ripristina_righe(self, snap: dict):
        # Rimuovi righe correnti
        for rows in [self._param_rows, self._zona_rows, self._mossa_rows, self._fine_rows,
                     self._distrib_rows]:
            for r in rows[:]:
                r.setParent(None)
            rows.clear()
        # la riga del look-ahead è stata tolta: mostrarla ora aprirebbe una finestra a sé
        self._lk_row = None
        # Ripristina metadati
        m = snap["meta"]
        self._inp_nome.setText(m["nome"])
        self._inp_desc.setPlainText(m["desc"])
        self._cb_bt.setCurrentIndex(m["bt"])
        self._imposta_motore(m.get("motore", "gioco"))
        self._chk_40.setChecked(m["m40"]); self._chk_52.setChecked(m["m52"])
        self._cb_mazzo_def.setCurrentIndex(max(0, self._cb_mazzo_def.findData(m.get("mazzo_def") or "52 carte")))
        self._chk_doppio.setChecked(m.get("doppio", False))
        self._sp_mazzi.setValue(int(m.get("n_mazzi", 1) or 1))
        self._inp_semi.setText(m.get("semi", "cqfp") or "cqfp")
        self._inp_senza.setText(m.get("senza", ""))
        self._sp_jolly.setValue(int(m.get("jolly", 0) or 0))
        self._inp_forza.setText(m.get("forza", ""))
        self._cb_genere.setCurrentIndex(max(0, self._cb_genere.findData(m.get("genere") or "")))
        self._sp_giocatori.setValue(m.get("gioc", 1))
        self._inp_vittoria_val.setText(m["vit_val"])
        self._inp_vittoria_label.setText(m["vit_lbl"])
        self._inp_asse_x.setText(m["asse_x"]); self._inp_asse_y.setText(m["asse_y"])
        self._inp_risultato.setText(m.get("risultato") or "carte_rimaste")
        for k, chk in self._chk_metriche.items():
            chk.setChecked(m["metriche"].get(k, True))
        self._cb_layout.setCurrentIndex(m["layout"])
        self._builder_orig = snap.get("builder_originale")
        self._analisi = json.loads(json.dumps(snap.get("analisi")))   # copia indipendente dallo snapshot
        self._aggiorna_assunzioni()
        self._chk_builder_orig.setVisible(bool(self._builder_orig))
        self._chk_builder_orig.setChecked(bool(self._builder_orig) and m.get("usa_builder_orig", False))
        # Ripristina righe
        for d in snap["params"]:
            if d["chiave"] == "mostra_log":
                continue    # parametro tolto: non faceva nulla (configurazioni vecchie)
            self._aggiungi_param(d["chiave"], d["etichetta"], d["tipo"], d["default"],
                                 d.get("min", 1), d.get("max", 999999))
        for d in snap["zone"]:
            self._aggiungi_zona(d["nome"], d["tipo"], d["etichetta"], d.get("n", 7),
                                d.get("conta", "a_mano"), d.get("lati", ""),
                                d.get("disposizione", ""), d.get("sistemate", False))
        for d in snap["mosse"]:
            self._aggiungi_mossa(d["nome"], d["da"], d["da_zona"], d["a"],
                                 d["a_zona"], d["condizione"], d["param"], d["effetto"],
                                 d.get("op", ""), d.get("condizione2", "sempre"))
        for d in snap.get("distrib", []):
            self._aggiungi_distrib(d["zona"], d["schema"], d["carte"], d["coperte"],
                                   d.get("scelte", ""))
        for d in snap["fine"]:
            self._aggiungi_fine(d["esito"], d["tipo"], d["zona"])
        if "designer" in snap and hasattr(self, "_designer"):
            from ui.esporta_wizard import con_zone_mancanti, con_pulsanti_mancanti
            self._designer._canvas.carica_elementi(con_pulsanti_mancanti(
                snap.get("mosse", []), con_zone_mancanti(snap.get("zone", []), snap["designer"])))
        self._lk_row = next((r for r in self._param_rows
                             if r.as_dict()["chiave"] == "lookahead_max"), None)
        self._aggiorna_anteprima()

    def _undo(self):
        """Ripristina lo snapshot precedente (annulla l'ultima operazione)."""
        if not self._undo_stack:
            QMessageBox.information(self, tr("Annulla"), tr("Nessuna operazione da annullare."))
            return
        snap = self._undo_stack.pop()
        self._restore_snap(snap)

    def _reset(self):
        """Ripristina tutte le sezioni ai valori predefiniti."""
        risposta = QMessageBox.question(
            self, tr("Ripristina"),
            tr("Tutti i parametri, le zone e le regole mosse saranno resettati. Continuare?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if risposta != QMessageBox.StandardButton.Yes:
            return
        # Rimuovi tutte le righe
        for rows in [self._param_rows, self._zona_rows, self._mossa_rows, self._fine_rows,
                     self._distrib_rows]:
            for r in rows[:]:
                r.setParent(None)
            rows.clear()
        self._lk_row = None
        # Ripristina metadati
        self._inp_nome.setText("D_NuovoGioco_wiz")
        self._inp_desc.setPlainText("")
        self._builder_orig = None
        self._esportato = None
        self._barra_menu.mostra_file(None)
        self._analisi = None
        self._aggiorna_assunzioni()
        self._chk_builder_orig.setChecked(False)
        self._chk_builder_orig.setVisible(False)
        self._designer._canvas.imposta_sfondo(None)
        self._cb_bt.setCurrentIndex(0)
        self._imposta_motore("gioco")
        self._chk_40.setChecked(False); self._chk_52.setChecked(True)
        self._chk_doppio.setChecked(False)
        self._sp_mazzi.setValue(1)
        self._inp_semi.setText("cqfp")
        self._inp_senza.setText("")
        self._sp_jolly.setValue(0)
        self._sp_giocatori.setValue(1)
        self._inp_vittoria_val.setText("0")
        self._inp_vittoria_label.setText("Vittoria")
        self._inp_asse_x.setText("Carte rimaste"); self._inp_asse_y.setText("Frequenza")
        for chk in self._chk_metriche.values():
            chk.setChecked(True)
        # Ripristina righe default
        self._aggiungi_param("n_partite",    "Partite",      "intero",   "1000")
        self._aggiungi_param("lookahead_max","Look-ahead Max","intero",   "2")
        self._lk_row = self._param_rows[-1]
        for zona in ZONE_PREDEFINITE:
            self._aggiungi_zona(*zona)
        for mossa in MOSSE_PREDEFINITE:
            self._aggiungi_mossa(*mossa)
        self._aggiungi_fine("vittoria",  "basi_complete", "basi")
        self._aggiungi_fine("sconfitta", "nessuna_mossa","")
        for passo in DISTRIB_PREDEFINITA:
            self._aggiungi_distrib(*passo)
        self._designer._canvas.carica_elementi(elementi_predefiniti())
        self._aggiorna_anteprima()
    # ------------------------------------------------------------------
    # Passi del wizard
    # ------------------------------------------------------------------

    def _pagina_passo(self, spiegazione: str, sezioni: list) -> QWidget:
        """Pagina di un passo: spiegazione in alto, poi le sezioni (widget, allungamento)."""
        pagina = QWidget()
        lay = QVBoxLayout(pagina)
        lay.setContentsMargins(4, 10, 4, 4)
        lay.setSpacing(8)
        testo = QLabel(spiegazione)
        testo.setWordWrap(True)
        testo.setStyleSheet(f"color: {MUTED}; font-size: 12px; padding: 0 4px;")
        lay.addWidget(testo)
        for widget, allungamento in sezioni:
            lay.addWidget(widget, allungamento)
        if not any(a for _, a in sezioni):
            lay.addStretch()
        return pagina

    def _build_navigazione(self) -> QWidget:
        """Pulsanti Indietro / Avanti sotto le schede dei passi."""
        w = QWidget(); lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(8)
        self._btn_indietro = QPushButton(tr("◀  Indietro"))
        self._btn_indietro.setObjectName("secondary")
        self._btn_indietro.clicked.connect(lambda: self._vai_al_passo(-1))
        self._lbl_passo = QLabel()
        self._lbl_passo.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        self._btn_avanti = QPushButton(tr("Avanti  ▶"))
        self._btn_avanti.setObjectName("secondary")
        self._btn_avanti.clicked.connect(lambda: self._vai_al_passo(+1))
        lay.addWidget(self._btn_indietro); lay.addStretch()
        lay.addWidget(self._lbl_passo); lay.addStretch()
        lay.addWidget(self._btn_avanti)
        return w

    def _vai_al_passo(self, delta: int):
        if self._tabs_passi.currentIndex() == 0:
            # nel passo 1 si scorrono prima le sezioni della descrizione
            if self._inp_desc.avanza(delta):
                self._aggiorna_navigazione()
                return
            vuote = self._inp_desc.da_compilare() if delta > 0 else []
            if vuote:
                risposta = QMessageBox.question(
                    self, tr("Descrizione del gioco"),
                    tr("Voci ancora da compilare: {n_vuote}\n({elenco})\n\n"
                       "Le compili adesso? Con «No» vai al passo 2: restano segnate in «Cosa "
                       "resta da fare» e le puoi scrivere più tardi.", n_vuote=len(vuote), elenco=', '.join(map(tr, vuote))),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes)
                if risposta == QMessageBox.StandardButton.Yes:
                    self._inp_desc.vai_alla_vuota()
                    self._aggiorna_navigazione()
                    return
        i = self._tabs_passi.currentIndex() + delta
        if 0 <= i < self._tabs_passi.count():
            self._tabs_passi.setCurrentIndex(i)

    def _aggiorna_navigazione(self):
        """Pulsanti Indietro / Avanti: nel passo 1 dicono la sezione della descrizione."""
        if not hasattr(self, "_btn_avanti"):
            return                         # la finestra si sta ancora costruendo
        i, n = self._tabs_passi.currentIndex(), self._tabs_passi.count()
        dopo, prima = ((self._inp_desc.titolo_sezione(+1), self._inp_desc.titolo_sezione(-1))
                       if i == 0 else ("", ""))
        self._btn_indietro.setEnabled(i > 0 or bool(prima))
        self._btn_avanti.setEnabled(i < n - 1)
        prossimo = dopo or (self._tabs_passi.tabText(i + 1).split(" ", 1)[-1] if i < n - 1 else tr("Avanti"))
        self._btn_avanti.setText(f"{prossimo}  ▶")
        self._lbl_passo.setText(tr("Passo {i} di {n}", i=i + 1, n=n)
                                + (tr(", sezione {sezione} di 5", sezione=self._inp_desc.sezione() + 1) if dopo or prima else ""))

    def _on_passo_cambiato(self, i: int):
        """Aggiorna la navigazione e mostra a destra ciò che serve al passo."""
        n = self._tabs_passi.count()
        self._aggiorna_navigazione()
        self._lato_lavoro = "sx"
        if self._guida_attiva():
            self._aggiorna_guida()
            return
        destra = {1: self._designer, n - 1: self._lista_resta}.get(i, self._anteprima)
        self._imposta_destra(destra)

    # ------------------------------------------------------------------
    # Vista: dimensione dei due pannelli e «Guida attiva»
    # ------------------------------------------------------------------

    _lato_lavoro = "sx"       # dove lavora l'utente: "sx" (passi 1-7) o "dx" (Designer, Codice…)
    _vista = "normale"        # "normale", "sx" (sinistra al massimo) o "dx" (destra al massimo)

    def _build_barra_vista(self) -> QHBoxLayout:
        """Barra sopra i pannelli: Guida attiva e pulsanti per allargare/ripristinare."""
        barra = QHBoxLayout()
        barra.setContentsMargins(12, 2, 12, 2)
        barra.setSpacing(6)
        self._chk_guida = QCheckBox(tr("Guida attiva"))
        self._chk_guida.setToolTip(
            tr("Mostra la Guida sul lato opposto a quello su cui lavori, già sulla sezione giusta: "
               "a destra mentre lavori sui passi 1-7, a sinistra mentre lavori a destra "
               "(Designer, Codice, Builder…), dove occupa tutto il pannello (il tasto «Dividi» "
               "lo spezza a metà: passi in alto, Guida in basso)."))
        self._chk_guida.setStyleSheet(f"color: {TEXT};")
        self._chk_guida.toggled.connect(lambda _c: self._aggiorna_guida())
        barra.addWidget(self._chk_guida)
        # Lavorando a destra la Guida occupa tutto il pannello sinistro; questo tasto lo
        # divide a metà (passi in alto, Guida in basso) e lo riporta intero
        self._btn_dividi = QPushButton(tr("Dividi: passi + Guida"))
        self._btn_dividi.setObjectName("secondary")
        self._btn_dividi.setCheckable(True)
        self._btn_dividi.setToolTip(tr("Il pannello sinistro mostra i passi in alto e la Guida in "
                                       "basso; spento, tutto il pannello è la Guida."))
        self._btn_dividi.setVisible(False)
        self._btn_dividi.toggled.connect(lambda _c: self._aggiorna_guida())
        barra.addWidget(self._btn_dividi)
        # Sempre presente: distribuisce le carte sul tavolo che si sta disegnando
        self._btn_simula = QPushButton(tr("🃏 Simulazione tavolo  (F6)"))
        self._btn_simula.setObjectName("secondary")
        self._btn_simula.setShortcut("F6")
        self._btn_simula.setAutoDefault(False)
        self._btn_simula.setToolTip(
            tr("Distribuisce le carte come in «Gioca una partita…» con il tavolo, la distribuzione e "
               "le mosse scritti fin qui, senza installare il gioco. Premilo di nuovo dopo una "
               "modifica: la finestra si aggiorna e il mazzo resta lo stesso."))
        self._btn_simula.clicked.connect(self._simula_tavolo)
        barra.addWidget(self._btn_simula)
        self._btn_abbandona = QPushButton(tr("✖ Abbandona wizard"))
        self._btn_abbandona.setObjectName("secondary")
        self._btn_abbandona.setAutoDefault(False)
        self._btn_abbandona.setToolTip(
            tr("Chiude il wizard; se ci sono modifiche non salvate chiede conferma."))
        self._btn_abbandona.clicked.connect(self.reject)
        barra.addWidget(self._btn_abbandona)
        barra.addStretch()
        self._btn_vista = {}
        for chiave, testo, tip in (
                ("sx", tr("◀ Sinistra"), tr("Allarga il pannello dei passi a tutta la finestra")),
                ("normale", tr("⇔ Normale"), tr("Riporta i due pannelli alla dimensione iniziale")),
                ("dx", tr("Destra ▶"), tr("Allarga il pannello di destra a tutta la finestra"))):
            b = QPushButton(testo)
            b.setObjectName("secondary")
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, k=chiave: self._imposta_vista(k))
            barra.addWidget(b)
            self._btn_vista[chiave] = b
        return barra

    _simulazione = None       # finestra «Simulazione tavolo» aperta
    _n_simulazioni = 0

    def _modulo_di_prova(self):
        """Il gioco come lo descrive ora il wizard, caricato da un file temporaneo
        (la partita a mano rilegge da lì la riga # WIZARD-CONFIG): nulla viene installato."""
        import importlib.util
        import tempfile
        if getattr(self, "_cartella_prova", None) is None:
            self._cartella_prova = tempfile.TemporaryDirectory(prefix="wizard_prova_")
        self._n_simulazioni += 1
        nome = f"_simulazione_tavolo_{self._n_simulazioni}"
        percorso = os.path.join(self._cartella_prova.name, nome + ".py")
        with open(percorso, "w", encoding="utf-8") as f:
            f.write(self._genera_codice())
        spec = importlib.util.spec_from_file_location(nome, percorso)
        modulo = importlib.util.module_from_spec(spec)
        sys.modules[nome] = modulo
        spec.loader.exec_module(modulo)
        return modulo

    def _simula_tavolo(self):
        """«Simulazione tavolo»: apre la partita a mano sul tavolo che si sta disegnando.
        Se è già aperta la sostituisce, con lo stesso mazzo, posizione e dimensione."""
        from ui.gioca_partita import FinestraGioca, motivo_non_giocabile
        try:
            modulo = self._modulo_di_prova()
            motivo = motivo_non_giocabile(modulo)
            if motivo:
                QMessageBox.information(self, tr("Simulazione tavolo"), motivo)
                return
            finestra = FinestraGioca(modulo, self)
        except Exception as e:
            QMessageBox.warning(
                self, tr("Simulazione tavolo"),
                tr("Con la configurazione attuale le carte non si possono distribuire:\n\n"
                   "{name}: {errore}\n\n"
                   "Controlla «Cosa resta da fare», le zone e la distribuzione.", name=type(e).__name__, errore=e))
            return
        prima = self._simulazione
        if prima is not None:
            mazzo = getattr(prima, "_mazzo", None)
            # lo stesso mazzo, se le carte sono ancora quelle (non è cambiato il tipo di mazzo)
            if mazzo and sorted(mazzo) == sorted(getattr(finestra, "_mazzo", None) or []):
                finestra._mazzo = mazzo
                finestra.rigioca()
            if prima.isVisible():
                finestra.setGeometry(prima.geometry())
            prima.close()
            prima.deleteLater()
        finestra.setWindowTitle(tr("Simulazione tavolo — {nome}", nome=finestra.nome))
        self._simulazione = finestra
        finestra.show()
        finestra.raise_()

    def _imposta_vista(self, vista: str):
        """Allarga un pannello al massimo o ripristina le dimensioni, senza trascinare lo splitter."""
        self._vista = vista
        sx, dx = self._splitter.widget(0), self._splitter.widget(1)
        sx.setVisible(vista != "dx")
        dx.setVisible(vista != "sx")
        if vista == "normale":
            tot = max(self._splitter.width(), 1000)
            self._splitter.setSizes([tot * 3 // 5, tot * 2 // 5])
        for k, b in self._btn_vista.items():
            b.setEnabled(k != vista)

    def _guida_attiva(self) -> bool:
        chk = getattr(self, "_chk_guida", None)
        return chk is not None and chk.isChecked()

    def _imposta_destra(self, widget):
        """Cambia scheda a destra per conto del programma (non è lavoro dell'utente)."""
        self._guida_programmatica = True
        try:
            self._tabs_anteprima.setCurrentWidget(widget)
        finally:
            self._guida_programmatica = False

    def _on_tab_destra_cambiata(self, _i):
        """L'utente sceglie una scheda a destra: lavora a destra, la Guida passa a sinistra."""
        if getattr(self, "_guida_programmatica", False):
            return
        if self._tabs_anteprima.currentWidget() is self._help_browser:
            return
        self._lato_lavoro = "dx"
        self._aggiorna_guida()

    def _on_focus_cambiato(self, _vecchio, nuovo):
        """Capisce da dove si lavora guardando dove sta il cursore (la Guida non conta)."""
        if nuovo is None or not self._guida_attiva() or not self.isVisible():
            return
        if nuovo is self._help_sx or self._help_sx.isAncestorOf(nuovo) \
                or nuovo is self._help_browser or self._help_browser.isAncestorOf(nuovo):
            return
        sx, dx = self._splitter.widget(0), self._splitter.widget(1)
        lato = "sx" if sx.isAncestorOf(nuovo) else "dx" if dx.isAncestorOf(nuovo) else None
        if lato and lato != self._lato_lavoro:
            self._lato_lavoro = lato
            self._aggiorna_guida()

    def _aggiorna_guida(self):
        """Posiziona la Guida sul lato opposto al lavoro e la porta alla sezione giusta."""
        if not hasattr(self, "_help_sx"):
            return
        if not self._guida_attiva():
            self._help_sx.setVisible(False)
            self._tabs_passi.setVisible(True)
            self._btn_dividi.setVisible(False)
            return
        a_destra = self._lato_lavoro == "dx"
        self._btn_dividi.setVisible(a_destra)
        if self._lato_lavoro == "sx":
            self._help_sx.setVisible(False)
            self._tabs_passi.setVisible(True)
            ancora = _GUIDA_PASSO[min(self._tabs_passi.currentIndex(), len(_GUIDA_PASSO) - 1)]
            self._imposta_destra(self._help_browser)
            if self._vista == "sx":
                self._imposta_vista("normale")
            self._help_browser.scrollToAnchor(ancora)
        else:
            i = self._tabs_anteprima.currentIndex()
            ancora = _GUIDA_DESTRA[i] if 0 <= i < len(_GUIDA_DESTRA) else "g_flusso"
            if self._vista == "dx":
                self._imposta_vista("normale")
            divisa = self._btn_dividi.isChecked()
            self._tabs_passi.setVisible(divisa)       # intero: solo la Guida
            if not self._help_sx.isVisible():
                self._help_sx.setVisible(True)
            if divisa:
                self._split_sx.setSizes([3, 2])
            self._help_sx.scrollToAnchor(ancora)

    def _mostra_guida(self):
        """Esempi → Guida del Wizard: apre la scheda Guida a destra."""
        if self._vista == "sx":
            self._imposta_vista("normale")
        self._imposta_destra(self._help_browser)
        self._help_browser.scrollToAnchor(_GUIDA_PASSO[self._tabs_passi.currentIndex()])

    def _build_section_verifica(self) -> QWidget:
        """Passo 7: prova, copia e installazione del gioco."""
        box, lay = self._section_box(tr("Prova e installa"))
        lay.setSpacing(4)

        def azione(pulsante, testo, primario=False):
            pulsante.setObjectName("avvia" if primario else "secondary")
            pulsante.setFixedWidth(280)
            spieg = QLabel(testo); spieg.setWordWrap(True)
            spieg.setStyleSheet(f"color: {TEXT}; font-size: 11px; padding: 0 0 10px 4px;")
            lay.addWidget(pulsante); lay.addWidget(spieg)

        self._btn_test = QPushButton(tr("Controlla compatibilità"))
        self._btn_test.clicked.connect(self._testa_scaffold)
        azione(self._btn_test, tr("Esegue il codice generato con gli stessi controlli di "
                  "tools.verifica_struttura (F5)."), primario=True)

        self._btn_installa = QPushButton(tr("💾  Salva e installa"))
        self._btn_installa.setToolTip(tr("Scrive il file del gioco, con il disegno del tavolo, "
                                         "ne fa un backup e verifica il risultato"))
        self._btn_installa.clicked.connect(self._salva_e_installa)
        azione(self._btn_installa, tr("Scrive il gioco con il suo tavolo, lo aggiunge alla lista dell'Analizzatore e fa un "
                  "backup (Ctrl+S)."), primario=True)

        btn_annulla = QPushButton(tr("⎌  Annulla ultima installazione"))
        btn_annulla.clicked.connect(self._annulla_installazione)
        azione(btn_annulla, tr("Rimette i file com'erano prima dell'ultima installazione di "
                  "questo gioco, se nel frattempo non sono cambiati; altrimenti usa Disinstalla "
                  "nell'Analizzatore."))

        self._btn_export = QPushButton(tr("⎘  Copia"))
        self._btn_export.clicked.connect(self._esporta_appunti)
        azione(self._btn_export, tr("Copia il codice del gioco, per incollarlo altrove "
                  "(Ctrl+Shift+C)."))

        dopo = QLabel(tr("Dopo l'installazione: gioca qualche partita nell'Analizzatore e rivedi un "
                         "mazzo notevole nella scheda Partita."))
        dopo.setWordWrap(True)
        dopo.setStyleSheet(f"color: {MUTED}; font-size: 11px; padding-top: 8px;")
        lay.addWidget(dopo)
        lay.addStretch()
        return box

    # ------------------------------------------------------------------
    # Gestione righe
    # ------------------------------------------------------------------

    def _aggiungi_param(self, chiave="param", etichetta="Parametro",
                        tipo="intero", default="0", minimo=1, massimo=999999):
        self._push_undo()
        row = _ParamRow(chiave, etichetta, tipo, default, minimo, massimo)
        self._params_layout.insertWidget(self._params_layout.count() - 1, row)
        self._param_rows.append(row)
        def _rm():
            row.setParent(None)
            if row is getattr(self, "_lk_row", None):
                self._lk_row = None
            if row in self._param_rows: self._param_rows.remove(row)
            self._aggiorna_anteprima()
        row.btn_rimuovi.clicked.connect(_rm)
        self._collega_tasti(row, self._param_rows, self._params_layout, self._duplica_param)
        for w in [row.chiave, row.etichetta, row.default, row.minimo, row.massimo]:
            w.textChanged.connect(self._aggiorna_anteprima)
        row.tipo.currentIndexChanged.connect(self._aggiorna_anteprima)

    def _aggiungi_zona(self, nome="zona", tipo="pila", etichetta="", n=7, conta="a_mano", lati="",
                       disposizione="", sistemate=False):
        self._push_undo()
        row = _ZonaRow(nome, tipo, etichetta, n, conta, lati, disposizione, sistemate)
        self._zone_layout.insertWidget(self._zone_layout.count() - 1, row)
        self._zona_rows.append(row)
        row.nome_prima, row.elemento = row.as_dict()["nome"], None
        row.nome.textChanged.connect(lambda _t, _r=row: self._rinomina_nel_designer(_r))
        def _rm():
            row.setParent(None)
            if row in self._zona_rows: self._zona_rows.remove(row)
            self._togli_dal_designer(row.as_dict()["nome"])
            self._aggiorna_anteprima()
        row.btn_rimuovi.clicked.connect(_rm)
        self._collega_tasti(row, self._zona_rows, self._zone_layout, self._duplica_zona)
        row.nome.textChanged.connect(self._aggiorna_anteprima)
        row.etichetta.textChanged.connect(self._aggiorna_anteprima)
        row.tipo_cb.currentIndexChanged.connect(self._aggiorna_anteprima)
        row.n.valueChanged.connect(lambda _v, _r=row: self._zona_al_designer(_r))
        row.etichetta.textChanged.connect(lambda _t, _r=row: self._zona_al_designer(_r))
        row.n.valueChanged.connect(lambda _v: self._togli_builder_orig())
        row.tipo_cb.currentIndexChanged.connect(lambda _i: self._togli_builder_orig())
        row.n.valueChanged.connect(self._aggiorna_anteprima)
        row.conta_cb.currentIndexChanged.connect(self._aggiorna_anteprima)
        row.conta_cb.currentTextChanged.connect(lambda _t, _r=row: self._zona_al_designer(_r))
        row.lati_cb.currentTextChanged.connect(lambda _t, _r=row: self._lati_al_designer(_r))
        row.lati_cb.currentTextChanged.connect(self._aggiorna_anteprima)
        row.disp_cb.currentTextChanged.connect(lambda _t, _r=row: self._lati_al_designer(_r))
        row.disp_cb.currentTextChanged.connect(self._aggiorna_anteprima)

    def _lati_al_designer(self, row):
        """I lati di una cornice e la disposizione (stella, serpente) cambiati nella
        riga della zona valgono anche per il suo elemento del Designer (che la
        disegna così)."""
        if not hasattr(self, "_designer"):
            return
        d = row.as_dict()
        for it in self._designer._canvas.items:
            if it.nome == d["nome"] and d["tipo"] == "cornice":
                it.props["lati"] = d["lati"]
                self._designer._canvas.update()
            if it.nome == d["nome"] and (d.get("disposizione") or it.props.get("disposizione")):
                # anche la disposizione (stella, serpente) si vede nel Designer
                if d.get("disposizione"):
                    it.props["disposizione"] = d["disposizione"]
                else:
                    it.props.pop("disposizione", None)
                self._designer._canvas.update()

    def _on_bt_changed(self):
        modello = self._bt_corrente()
        # Mostra/nasconde lookahead_max in base al modello
        if getattr(self, '_lk_row', None) is not None:
            self._lk_row.setVisible(modello["lk"])
        if hasattr(self, "_cb_motore"):
            # il motore vale per il look-ahead sulle regole (gli altri modelli sono da completare)
            visibile = modello["id"] == "lookahead_regole"
            self._cb_motore.setVisible(visibile)
            self._lbl_motore.setVisible(visibile)
        self._normalizza_nome()
        self._aggiorna_anteprima()

    def _mostra_info_bt(self):
        m = self._bt_corrente()
        QMessageBox.information(
            self, tr("Modello BT: {label}", label=tr(m["label"])), tr(m["desc"])
        )

    def _aggiorna_nome_finale(self):
        """Sotto il campo Nome, il nome che avrà il gioco se è diverso da quello scritto."""
        if not hasattr(self, "_lbl_nome_finale"):
            return
        finale = self._get_nome()
        diverso = finale != self._inp_nome.text().strip()
        self._lbl_nome_finale.setText(tr("Il gioco si chiamerà {finale}", finale=finale) if diverso else "")
        self._lbl_nome_finale.setVisible(diverso)

    def _normalizza_nome(self):
        """Scrive nel campo Nome il nome definitivo (a fine modifica o cambiando il modello BT)."""
        if not hasattr(self, "_cb_bt"):
            return
        finale = self._get_nome()
        if self._inp_nome.text() != finale:
            self._inp_nome.setText(finale)
        self._aggiorna_nome_finale()

    def _aggiorna_resto_distrib(self):
        """Ai passi «resto» della Distribuzione mostra le carte che restano: mazzo meno
        quelle date dai passi che li precedono (prima non si ricalcolava mai: restava il
        numero del gioco esportato)."""
        for i, quante in self._carte_dei_resto():
            self._distrib_rows[i].imposta_resto(quante)

    # ------------------------------------------------------------------
    # Aggiornamento anteprima
    # ------------------------------------------------------------------

    def _disegna_tavolo_vero(self, elementi: list, rigenera: bool):
        """Il tavolo della partita a mano per il Designer; None se il gioco, per come è
        descritto ora, non si può distribuire o se nel Designer c'è un riquadro che
        non è una zona della scheda Tavolo (resta lo schema)."""
        # Un riquadro senza riga non ha carte: sotto comparirebbe il tavolo di altre
        # zone e lui verrebbe ingrandito con la scala di quelle
        righe = self._designer._canvas.nomi_zone()
        if all(d.get("tipo") in TIPI_NON_ZONA for d in elementi):
            return None             # solo pulsanti: non c'è un tavolo disegnato
        fuori = [d["nome"] for d in elementi
                 if d.get("tipo") not in TIPI_NON_ZONA and d["nome"] not in righe]
        if fuori:
            if rigenera and self._tavolo_vero is not None:
                self._tavolo_vero.finestra.deleteLater()
                self._tavolo_vero = None
            self._designer._canvas.avviso = (
                tr("Vista a schema: {elenco} non è tra le zone del passo 2 Tavolo. "
                   "Il tavolo vero compare quando ogni riquadro ha il nome di una zona.", elenco=', '.join(fuori)))
            return None
        from ui.gioca_partita import FinestraGioca, motivo_non_giocabile
        from ui.tavolo_vero import TavoloVero
        try:
            if rigenera or self._tavolo_vero is None:
                prima = self._tavolo_vero.finestra if self._tavolo_vero else None
                self._tavolo_vero = None
                modulo = self._modulo_di_prova()
                if motivo_non_giocabile(modulo):
                    return None
                finestra = FinestraGioca(modulo)
                # lo stesso mazzo da un ridisegno all'altro (o quello della simulazione aperta)
                for altra in (self._simulazione, prima):
                    mazzo = getattr(altra, "_mazzo", None)
                    if mazzo and sorted(mazzo) == sorted(getattr(finestra, "_mazzo", None) or []):
                        finestra._mazzo = mazzo
                        finestra.rigioca()
                        break
                if prima is not None:
                    prima.deleteLater()
                self._tavolo_vero = TavoloVero(finestra)
            sim = self._simulazione
            misura = sim.tavolo.size() if sim is not None and sim.isVisible() else None
            vero = self._tavolo_vero.disegna(elementi, misura)
            if vero is None:
                self._designer._canvas.avviso = (
                    tr("Vista a schema: il tavolo vero compare quando la distribuzione (passo 3) "
                       "dà carte a tutte le zone che senza carte non si vedono."))
            return vero
        except Exception as e:
            print(tr("Designer, tavolo vero non disponibile: {name}: {errore}", name=type(e).__name__, errore=e))
            return None

    def _aggiorna_anteprima(self):
        if getattr(self, "_chk_predefinito", None) is not None:
            self._chk_predefinito.setChecked(ha_tavolo_predefinito([r.as_dict() for r in self._zona_rows]))
        if getattr(self, "_designer", None) is not None:
            self._designer._canvas.scaduto()
        try:
            self._aggiorna_resto_distrib()
        except Exception:
            pass
        try:
            codice = self._genera_codice()
            self._anteprima.setPlainText(codice)
            self._aggiorna_cosa_resta(codice)
        except Exception as e:
            self._anteprima.setPlainText(f"# Errore:\n# {e}")
        try:
            self._anteprima_builder.setPlainText(self._genera_builder_layout())
        except Exception as e:
            self._anteprima_builder.setPlainText(f"# Errore builder:\n# {e}")

    # ------------------------------------------------------------------
    # Controlla compatibilità
    # ------------------------------------------------------------------

    def _testa_scaffold(self):
        codice = self._anteprima.toPlainText()
        errori, avvisi = [], []

        try:
            compile(codice, "<wizard>", "exec")
        except SyntaxError as e:
            # Naviga alla riga errata nell'anteprima
            self._tabs_anteprima.setCurrentIndex(0)
            cur = self._anteprima.textCursor()
            from PyQt6.QtGui import QTextCursor
            cur.movePosition(QTextCursor.MoveOperation.Start)
            if e.lineno and e.lineno > 1:
                cur.movePosition(QTextCursor.MoveOperation.Down,
                                 QTextCursor.MoveMode.MoveAnchor, e.lineno - 1)
            cur.select(QTextCursor.SelectionType.LineUnderCursor)
            self._anteprima.setTextCursor(cur)
            self._anteprima.ensureCursorVisible()
            QMessageBox.critical(self, tr("Errore di sintassi"),
                                 tr("Riga {lineno}: {msg}\n\nLa riga e' evidenziata nell'anteprima.",
                                    lineno=e.lineno, msg=e.msg))


            return

        ns = {}
        try:
            sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
            from core.output_config import OutputConfigBuilder
            from core.game_engine import GameEngine, GameResult
            from giochi.costanti import SEMI, VALORI52, VALORI40
            import itertools, random
            ns.update({
                "OutputConfigBuilder": OutputConfigBuilder,
                "GameEngine": GameEngine, "GameResult": GameResult,
                "SEMI": SEMI, "VALORI52": VALORI52, "VALORI40": VALORI40,
                "itertools": itertools, "random": random,
            })
            exec(codice, ns)
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            # Estrai numero riga dal traceback
            linea = ""
            for line in tb.splitlines():
                if "<wizard>" in line and "line" in line:
                    linea = line.strip()
                    try:
                        n = int(linea.split("line")[1].split(",")[0].strip())
                        cur = self._anteprima.textCursor()
                        from PyQt6.QtGui import QTextCursor
                        cur.movePosition(QTextCursor.MoveOperation.Start)
                        if n > 1:
                            cur.movePosition(QTextCursor.MoveOperation.Down,
                                             QTextCursor.MoveMode.MoveAnchor, n - 1)
                        cur.select(QTextCursor.SelectionType.LineUnderCursor)
                        self._anteprima.setTextCursor(cur)
                        self._anteprima.ensureCursorVisible()
                        self._tabs_anteprima.setCurrentIndex(0)
                    except (ValueError, IndexError):
                        pass
                    break
            msg = str(e)
            if linea:
                msg += f"\n\n{linea}"
            QMessageBox.critical(self, tr("Errore runtime"), msg)
            return

        # Requisiti minimi perché GameEngine possa far girare il gioco
        import types
        nome = self._get_nome()
        if not isinstance(ns.get("GIOCO_INFO"), dict):
            errori.append(tr("GIOCO_INFO non definito."))
        if not callable(ns.get("gioca_n_partite_gui")):
            errori.append(tr("gioca_n_partite_gui non definita."))
        if not callable(ns.get(self._get_nome_classe())):
            errori.append(tr("Classe '{classe}' non trovata.", classe=self._get_nome_classe()))
        if not nome.startswith(("D_", "S_")):
            errori.append(tr("Il nome deve iniziare con D_ (deterministico) o S_ (strategico): "
                             "è il nome del file in giochi/."))

        # Stessi controlli della GUI e di tools.verifica_struttura
        if not errori:
            from tools.verifica_struttura import controlli_dinamici, controlli_statici
            modulo = types.ModuleType(nome)
            modulo.__dict__.update(ns)
            try:
                problemi = (controlli_statici(nome, modulo, codice)
                            + controlli_dinamici(nome, modulo, codice))
            except Exception as e:
                problemi = [tr("verifica non riuscita: {errore!r}", errore=e)]
            avvisi += problemi
        if errori:
            msg = tr("❌ Test fallito:\n\n") + "\n".join(f"• {e}" for e in errori)
            QMessageBox.critical(self, tr("Test fallito"), msg)
        elif avvisi:
            msg = (tr("⚠ Il codice gira, ma non rispetta ancora la struttura comune "
                      "(tools.verifica_struttura):\n\n") + "\n".join(f"• {a}" for a in avvisi))
            QMessageBox.warning(self, tr("Test: avvisi"), msg)
        else:
            msg = tr("✓ Rispetta la struttura comune (stessi controlli di tools.verifica_struttura).")
            QMessageBox.information(self, tr("Test superato"), msg)

    def _aggiorna_cosa_resta(self, codice: str):
        if not hasattr(self, "_lista_resta"):
            return
        from PyQt6.QtWidgets import QListWidgetItem
        lista = self._lista_resta
        lista.clear()

        def titolo(testo):
            it = QListWidgetItem(testo)
            f = it.font(); f.setBold(True); it.setFont(f)
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            it.setForeground(QColor(ACCENT))
            lista.addItem(it)

        def voce(testo, riga=None, colore=None):
            it = QListWidgetItem(testo)
            if riga:
                it.setData(Qt.ItemDataRole.UserRole, riga)
                it.setToolTip(tr("Clic per andare alla riga nel codice"))
            if colore:
                it.setForeground(QColor(colore))
            lista.addItem(it)

        limiti = self._limiti_configurazione()
        desc = self._problemi_descrizione(codice)
        nel_codice = self._da_completare_nel_codice(codice)
        titolo(tr("Descrizione (passo 1)"))
        if desc:
            for d in desc:
                voce(f"✎  {d}", colore=WARN)
        else:
            voce(tr("✓  Tutte le voci sono compilate."), colore=ACCENT2)
        titolo(tr("Configurazione"))
        if limiti:
            for l in limiti:
                voce(f"⚠  {l}", colore=WARN)
        else:
            voce(tr("✓  Nessun problema nella configurazione."), colore=ACCENT2)
        titolo(tr("Da completare nel codice (clic per andare alla riga)"))
        if nel_codice:
            for riga, testo in nel_codice:
                voce(tr("✎  riga {riga}: {testo}", riga=riga, testo=testo), riga)
        else:
            voce(tr("✓  Il wizard ha scritto tutto il codice."), colore=ACCENT2)
        titolo(tr("Poi"))
        voce(tr("Controlla compatibilità (F5): gli stessi controlli di tools.verifica_struttura."))
        voce(tr("💾  Salva e installa (Ctrl+S): scrive il file del gioco, con backup in "
                "{mostra}/.", mostra=percorsi.mostra(percorsi.cartella('backup_giochi'))))
        voce(tr("🃏  Gioca qualche partita e rivedi un mazzo notevole nella scheda Partita."))

        n = len(limiti) + len(nel_codice) + len(desc)
        idx = self._tabs_anteprima.indexOf(self._lista_resta)
        self._tabs_anteprima.setTabText(idx, tr("Cosa resta da fare ({n})", n=n) if n else tr("Cosa resta da fare ✓"))

    def _aggiorna_assunzioni(self):
        """
        Riempie la scheda «Assunzioni» con le note dell'analisi importata: fonte,
        assunzioni con la casella «Accettata» (controllo umano, giocando a mano una
        partita vera), regole da completare a mano e avvisi.
        """
        if not hasattr(self, "_assunzioni"):
            return
        import html
        a = getattr(self, "_analisi", None) or {}
        assunzioni = a.get("assunzioni") or []
        verifiche = a.get("verifiche") or []
        # analisi importate prima delle caselle: tutte accettate
        while len(verifiche) < len(assunzioni):
            verifiche.append({"accettata": True, "nota": ""})
        if a:
            a["verifiche"] = verifiche

        pagina = QWidget()
        pagina.setObjectName("paginaAssunzioni")
        lay = QVBoxLayout(pagina)
        lay.setContentsMargins(10, 8, 10, 8)

        def testo(html_, colore=None, grande=False):
            l = QLabel(html_)
            l.setWordWrap(True)
            l.setTextFormat(Qt.TextFormat.RichText)
            l.setOpenExternalLinks(True)
            l.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            stile = f"color: {colore};" if colore else ""
            if grande:
                stile += " font-size: 15px; font-weight: bold;"
            l.setStyleSheet(stile)
            lay.addWidget(l)
            return l

        if not a:
            testo(tr("Nessuna assunzione: il gioco non viene da un'analisi importata "
                     "(<i>Esempi → Esempi…</i> o <i>Esempi → Importa da database…</i>)."))
        else:
            titolo = html.escape(a.get("titolo") or self._inp_nome.text())
            fonte = a.get("fonte", "")
            if fonte.startswith(("http://", "https://")):
                fonte = f"<a href='{html.escape(fonte)}'>{html.escape(fonte)}</a>"
            else:
                fonte = html.escape(fonte) or tr("<i>non indicata</i>")
            testo(tr("Analisi di {titolo}", titolo=titolo), ACCENT, grande=True)
            testo(tr("<b>Fonte:</b> {fonte}", fonte=fonte))
            if assunzioni:
                testo(f"<br><b>{tr('Assunzioni')} ({len(assunzioni)})</b>", ACCENT)
                testo(tr("Scelte fatte dall'analisi dove le regole non erano chiare o il formato non "
                         "sapeva dirle. Controllale giocando a mano una partita vera (anche nella "
                         "finestra «Gioca una partita…» del gioco installato)."), MUTED)
            for i, (testo_a, v) in enumerate(zip(assunzioni, verifiche), 1):
                riga = QFrame()
                riga.setObjectName("rigaAssunzione")
                rl = QVBoxLayout(riga)
                rl.setContentsMargins(0, 6, 0, 6)
                alto = QHBoxLayout()
                alternativa = alternative.di(a, testo_a)
                if testo_a in a.get("note", []):    # solo un'informazione: niente da accettare
                    segno = QLabel(tr("Nota"))
                    segno.setStyleSheet(f"color: {MUTED};")
                    alto.addWidget(segno, 0, Qt.AlignmentFlag.AlignTop)
                    lbl = QLabel(f"<b>{i}.</b> {html.escape(str(testo_a))}")
                    lbl.setWordWrap(True)
                    lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    alto.addWidget(lbl, 1)
                    rl.addLayout(alto)
                    lay.addWidget(riga)
                    continue
                if alternativa:     # «No» cambia da sé le mosse: non serve correggere a mano
                    chk = QCheckBox(tr("Sì"))
                    chk.setToolTip(tr("Togli la spunta per rispondere «No»: le mosse cambiano da sole"))
                else:
                    chk = QCheckBox(tr("Accettata"))
                    chk.setToolTip(tr("Togli la spunta se il gioco vero non segue questa assunzione"))
                chk.setChecked(v.get("accettata", True))
                numero = QLabel(str(i))     # verde se «Sì», rosso se «No»
                numero.setAlignment(Qt.AlignmentFlag.AlignCenter)
                numero.setMinimumWidth(28)
                _colora_numero(numero, chk.isChecked())
                chk.toggled.connect(lambda si, n=numero: _colora_numero(n, si))
                alto.addWidget(numero, 0, Qt.AlignmentFlag.AlignTop)
                alto.addWidget(chk, 0, Qt.AlignmentFlag.AlignTop)
                lbl = QLabel(str(testo_a))
                lbl.setTextFormat(Qt.TextFormat.PlainText)
                lbl.setWordWrap(True)
                lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                alto.addWidget(lbl, 1)
                rl.addLayout(alto)
                nota = QLineEdit(v.get("nota", ""))
                nota.setPlaceholderText(tr("Cosa succede nel gioco vero (servirà per correggere l'analisi)"))
                nota.setVisible(not alternativa and not chk.isChecked())
                rl.addWidget(nota)
                if alternativa:
                    nomi = {"z": tr("tavolo"), "t": tr("tavolo"), "d": tr("distribuzione"),
                            "+d": tr("distribuzione")}
                    regole = ", ".join(dict.fromkeys(
                        op[2] if op[0] == "cp" else nomi.get(op[0], op[1])
                        for op in alternativa.get("modifiche", [])))
                    effetto = QLabel(tr("«No» cambia: {regole}", regole=regole))
                    effetto.setWordWrap(True)
                    effetto.setStyleSheet(f"color: {ACCENT if v.get('applicata') else MUTED};")
                    rl.addWidget(effetto)
                lbl.setStyleSheet("" if chk.isChecked() else f"color: {WARN};")

                def cambia(stato, v=v, nota=nota, lbl=lbl):
                    v["accettata"] = bool(stato)
                    nota.setVisible(not v["accettata"])
                    lbl.setStyleSheet("" if v["accettata"] else f"color: {WARN};")
                    if not v["accettata"]:
                        nota.setFocus()
                    self._titolo_assunzioni()
                    self._aggiorna_anteprima()
                if alternativa:
                    chk.toggled.connect(lambda si, i=i - 1: QTimer.singleShot(
                        0, lambda: self._rispondi_assunzione(i, si)))
                    lbl.setStyleSheet("")
                else:
                    chk.toggled.connect(cambia)
                nota.editingFinished.connect(
                    lambda v=v, nota=nota: (v.__setitem__("nota", nota.text()),
                                            self._aggiorna_anteprima()))
                lay.addWidget(riga)
            if assunzioni:
                testo(tr("<b>Un'assunzione non corrisponde al gioco vero?</b> Togli la spunta. Dove la "
                         "casella dice «Sì», il gioco cambia da solo. Dove dice «Accettata», scrivi "
                         "cosa succede davvero e premi «Correggi l'analisi con l'IA…»: solo in questo "
                         "caso serve una IA (la chat scelta in Opzioni, o Ollama), che riscrive "
                         "l'analisi. Importare la risposta, caricarla nel wizard e controllare gli "
                         "altri giochi è automatico; «Salva e installa» resta un tuo passo."), MUTED)
                self._btn_correzione = QPushButton(tr("Correggi l'analisi con l'IA…"))
                self._btn_correzione.setToolTip(
                    tr("Prepara la richiesta (un solo file da trascinare nella chat), importa la "
                       "risposta e controlla in sfondo gli altri giochi"))
                self._btn_correzione.clicked.connect(self._richiesta_correzione)
                lay.addWidget(self._btn_correzione, 0, Qt.AlignmentFlag.AlignLeft)
            for chiave, titolo_s, colore, spieg in (
                    ("regole_non_esprimibili", tr("Da completare a mano"), AMBER,
                     tr("Regole che il wizard non sa codificare: il gioco generato non le applica "
                        "finché non le si scrive nel codice.")),
                    ("avvisi", tr("Avvisi dell'importazione"), WARN,
                     tr("Valori previsti dal formato di cui il wizard non scrive il codice."))):
                voci = a.get(chiave) or []
                if voci:
                    testo(f"<br><b>{titolo_s} ({len(voci)})</b>", colore)
                    testo(spieg, MUTED)
                    testo("<ol>" + "".join(f"<li>{html.escape(str(r))}</li>" for r in map(analisi_gioco.avviso_tradotto, voci)) + "</ol>")
            testo(tr("Queste note restano con il gioco: si salvano con «Salva e installa» e tornano "
                     "nell'analisi esportata, con le assunzioni non accettate.") if assunzioni or
                  a.get("regole_non_esprimibili") else
                  tr("L'analisi non ha assunzioni né regole da completare."), MUTED)
        lay.addStretch()
        self._assunzioni.setWidget(pagina)
        self._titolo_assunzioni()

    def _rispondi_assunzione(self, indice: int, si: bool):
        """«Sì» o «No» a un'assunzione che ha un'alternativa: cambia le mosse del wizard."""
        snap = copy.deepcopy(self._snap())
        try:
            intatto = alternative.rispondi(snap, indice, si)
        except (ValueError, KeyError) as e:
            QMessageBox.warning(self, tr("Assunzioni"), tr(
                "Le mosse non corrispondono più all'analisi ({errore}): correggile a mano.", errore=e))
            self._mostra_assunzioni()
            return
        if not intatto and QMessageBox.question(
                self, tr("Assunzioni"),
                tr("Le mosse sono state ritoccate a mano: cambiando risposta quei ritocchi si "
                   "perdono. Continuare?")) != QMessageBox.StandardButton.Yes:
            self._mostra_assunzioni()
            return
        self._push_undo()
        self._restore_snap(snap)

    def _titolo_assunzioni(self):
        """Titolo della scheda: quante note e quante assunzioni non accettate."""
        a = getattr(self, "_analisi", None) or {}
        n = sum(len(a.get(k) or []) for k in ("assunzioni", "regole_non_esprimibili", "avvisi"))
        respinte = sum(1 for v in a.get("verifiche") or [] if not v.get("accettata", True))
        if hasattr(self, "_btn_correzione"):
            try:
                self._btn_correzione.setEnabled(respinte > 0)
            except RuntimeError:   # pulsante di una pagina già sostituita
                pass
        idx = self._tabs_anteprima.indexOf(self._assunzioni)
        self._tabs_anteprima.setTabText(
            idx, (tr("Assunzioni ({n}, {respinte} ✗)", n=n, respinte=respinte) if respinte else tr("Assunzioni ({n})", n=n))
            if n else tr("Assunzioni"))

    def _richiesta_correzione(self):
        """Correzione dell'analisi: una IA la riscrive, il resto avviene da solo."""
        from ui import analisi_gioco as ag
        from ui.finestra_database import DialogoChat
        from ui.regressione_sfondo import RegressioneSfondo
        nome = self._get_nome()
        attuale = ag.config_a_analisi(self._snap())
        try:   # copia dell'analisi, utile da tenere; non serve per la correzione
            ag.scrivi(attuale, percorsi.proposta("analisi_esportate", f"{nome}.json"))
        except OSError:
            pass
        # Il riferimento si scrive adesso, prima di qualunque modifica al wizard
        RegressioneSfondo.unica().salva()
        dialogo = DialogoChat(
            tr("Correggi l'analisi — {nome}", nome=nome), ag.richiesta_correzione_completa(self._analisi, attuale),
            self._importa_correzione, self,
            nota=tr("L'IA serve solo per questo passo: riscrivere l'analisi. Dopo l'importazione il "
                    "wizard si aggiorna e il controllo degli altri giochi parte da solo."))
        dialogo.exec()

    def _importa_correzione(self, risposta: str, ia: str) -> str:
        """Importa la risposta dell'IA nel wizard e avvia il controllo degli altri giochi."""
        from ui import analisi_gioco as ag
        from tools import database_giochi as dbg
        from ui.regressione_sfondo import RegressioneSfondo
        analisi = dbg.estrai_json(risposta)
        analisi = ag.senza_nulli(analisi.get("analisi", analisi))
        analisi["formato"], analisi["versione"] = ag.FORMATO, ag.VERSIONE
        errori = ag.verifica(analisi)
        if errori:
            raise ValueError(tr("analisi non valida:\n- ") + "\n- ".join(errori[:15]))
        percorso = percorsi.proposta("analisi_esportate", f"{self._get_nome()}_corretta.json")
        ag.scrivi(analisi, percorso)
        config, _note = ag.analisi_a_config(analisi)
        self._carica_esempio(config, chiedi=False)
        self._barra_menu.mostra_file(os.path.abspath(percorso))
        regressione = RegressioneSfondo.unica()
        if regressione.ha_riferimento():
            regressione.confronto_finito.connect(self._mostra_regressione,
                                                 Qt.ConnectionType.SingleShotConnection)
            regressione.confronta()
            return (tr("analisi corretta caricata nel wizard (copia in {basename}). "
                       "Il controllo degli altri giochi gira in sfondo: l'esito arriva in una finestra.",
                       basename=os.path.basename(percorso)))
        return tr("analisi corretta caricata nel wizard.")

    def _mostra_regressione(self, ok: bool, rapporto: str):
        """Esito del controllo in sfondo degli altri giochi."""
        box = QMessageBox(self)
        box.setWindowTitle(tr("Controllo degli altri giochi"))
        box.setIcon(QMessageBox.Icon.Information if ok else QMessageBox.Icon.Warning)
        box.setText(tr("Gli altri giochi generano gli stessi risultati di prima.") if ok else
                    tr("Attenzione: dopo la correzione alcuni giochi danno risultati diversi. "
                       "Vedi i dettagli."))
        box.setDetailedText(rapporto)
        box.setWindowModality(Qt.WindowModality.NonModal)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.show()

    def _vai_alla_riga(self, item):
        riga = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not riga:
            return
        from PyQt6.QtGui import QTextCursor
        self._tabs_anteprima.setCurrentIndex(0)
        cur = self._anteprima.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.Start)
        cur.movePosition(QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.MoveAnchor, riga - 1)
        cur.select(QTextCursor.SelectionType.LineUnderCursor)
        self._anteprima.setTextCursor(cur)
        self._anteprima.ensureCursorVisible()

    # ------------------------------------------------------------------
    # Fase D: «Salva e installa»
    # ------------------------------------------------------------------

    def _salva_e_installa(self):
        from tools import installa_gioco as ig
        nome = self._get_nome()
        codice = self._genera_codice()
        try:
            compile(codice, f"{nome}.py", "exec")
        except SyntaxError as e:
            QMessageBox.critical(self, tr("Salva e installa"),
                                 tr("Il codice non compila (riga {lineno}: {msg}).\n"
                                    "Usa «Controlla compatibilità» per trovare l'errore.", lineno=e.lineno, msg=e.msg))
            return
        esiste = giochi_installati.esiste(nome)
        limiti = self._limiti_configurazione()
        da_fare = self._da_completare_nel_codice(codice)
        copia = giochi_installati.avviso_copia(nome)
        testo = (f"{copia}\n\n" if copia else "") + (
            tr("Installo {nome} al posto di quello che c'è già:", nome=nome) if esiste else
            tr("Installo {nome}:", nome=nome)) + "\n" + tr(
            "{file}\n\n"
            "Il file di prima, se c'è, va in {backup}/; l'installazione si può annullare dal menu "
            "Modifica, e il gioco si può disinstallare dall'Analizzatore (menu Strumenti).",
            file=percorsi.mostra(giochi_installati.percorso_utente(nome)),
            backup=percorsi.mostra(ig.cartella_backup()))
        if limiti or da_fare:
            testo += (tr("\n\nRestano {n_limiti} punti in «Cosa resta da fare»: "
                         "il gioco si installa comunque e li puoi completare dopo.",
                         n_limiti=len(limiti) + len(da_fare)))
        if QMessageBox.question(self, tr("Salva e installa"), testo) != QMessageBox.StandardButton.Yes:
            return
        try:
            origine = (giochi_installati.origine(self._esportato)
                       if self._esportato not in (None, nome)
                       and giochi_installati.esiste(self._esportato) else None)
            cartella = ig.installa(nome, codice, origine)
        except (ig.InstallazioneNonRiuscita, OSError) as e:
            QMessageBox.critical(self, tr("Installazione non riuscita"), tr("{errore}\n\nNessun file è stato modificato.",
                                                                        errore=e))
            return
        ok, rapporto = ig.verifica(nome)
        self.installato = nome
        self._barra_menu.mostra_file(giochi_installati.percorso(nome))
        self._segna_salvato()
        self.gioco_installato.emit(nome)
        box = QMessageBox(self)
        box.setWindowTitle(tr("Gioco installato"))
        box.setIcon(QMessageBox.Icon.Information if ok else QMessageBox.Icon.Warning)
        box.setText(tr("{nome} è installato", nome=nome) + (tr(" e supera le verifiche.") if ok else
                    tr(", ma le verifiche segnalano dei problemi (vedi dettagli)."))
                    + tr("\n\nÈ già nella lista dei solitari.\n\n"
                       "Backup: {mostra}", mostra=percorsi.mostra(cartella)))
        box.setDetailedText(rapporto)
        box.exec()

    def _annulla_installazione(self):
        from tools import installa_gioco as ig
        nome = self._get_nome()
        cartelle = ig.elenco_backup(nome, ig.INSTALLAZIONE)
        if not cartelle:
            QMessageBox.information(self, tr("Annulla installazione"),
                                    tr("Nessuna installazione di {nome} da annullare.\n\n"
                                       "Per togliere un gioco installato: Analizzatore, menu Strumenti → "
                                       "«Disinstalla gioco selezionato…».", nome=nome))
            return
        if QMessageBox.question(
                self, tr("Annulla installazione"),
                tr("Ripristino i file com'erano prima dell'installazione di {nome} "
                   "({basename})?", nome=nome, basename=os.path.basename(cartelle[0]))) != QMessageBox.StandardButton.Yes:
            return
        try:
            fatti = ig.annulla_installazione(cartelle[0])
        except ig.InstallazioneNonRiuscita as e:
            QMessageBox.warning(self, tr("Annulla installazione"), tr("Non eseguito: {errore}", errore=e))
            return
        self.gioco_installato.emit(nome)
        QMessageBox.information(self, tr("Installazione annullata"), "\n".join(fatti))

    # ------------------------------------------------------------------
    # Esempi
    # ------------------------------------------------------------------

    #: fasi di carica_da_gioco annunciate a ``avanzamento``
    FASI_ESPORTAZIONE = testi(("Leggo la configurazione del gioco", "Cerco il builder del tavolo",
                               "Ricavo zone e distribuzione", "Disegno il Designer tavolo",
                               "Riempio i passi del wizard", "Disegno il tavolo di riferimento"))

    def carica_da_gioco(self, modulo, avanzamento=None):
        """
        Riempie il wizard con i parametri di un gioco installato («Esporta in Wizard»).
        Restituisce (note, provenienza) da ui.esporta_wizard.configurazione_da_gioco.
        ``avanzamento(testo, fatte, totali)``, se dato, è chiamato prima di ogni fase
        (:attr:`FASI_ESPORTAZIONE`): serve alla barra della riga di stato.
        """
        fasi = iter(enumerate(self.FASI_ESPORTAZIONE))

        def fase():
            i, testo = next(fasi)
            if avanzamento:
                avanzamento(tr(testo), i, len(self.FASI_ESPORTAZIONE))

        from ui.esporta_wizard import configurazione_completa, immagine_tavolo
        config, note, provenienza, rettangoli = configurazione_completa(modulo, fase)
        fase()
        self._carica_esempio(config, chiedi=False)
        self._esportato = giochi_installati.nome_file(modulo)
        file_gioco = getattr(modulo, "__file__", None) or giochi_installati.percorso(self._esportato)
        self._barra_menu.mostra_file(os.path.abspath(file_gioco) if file_gioco else None)
        fase()
        # Sotto le zone del Designer, il tavolo vero del gioco
        sfondo = immagine_tavolo(modulo, config, rettangoli)
        if sfondo:
            self._designer._canvas.imposta_sfondo(*sfondo)
        self._segna_salvato()
        return note, provenienza

    def _apri_esempi(self):
        """Finestra Esempi: elenco delle analisi in analisi/, da caricare nel wizard."""
        from ui.finestra_esempi import FinestraEsempi
        from ui import analisi_gioco as ag
        finestra = FinestraEsempi(lambda: ag.config_a_analisi(self._snap()), self)
        finestra.carica.connect(self._importa_analisi)
        finestra.exec()

    def _importa_da_database(self):
        """Sceglie un'analisi fra quelle del database dei giochi."""
        from tools import database_giochi as dbg
        self._importa_analisi(cartella=dbg.cartella_analisi())

    def _importa_analisi(self, percorso: str | None = None, cartella: str | None = None):
        """Carica un'analisi del gioco (file JSON, formato docs/formato_analisi_gioco.md)."""
        from ui import analisi_gioco as ag
        if percorso is None:
            from ui.dialogo_importa import DialogoImporta
            dialogo = DialogoImporta(cartella or ag.CARTELLA_FORNITI, self)
            if not dialogo.exec():
                return
            percorso = dialogo.percorso
        try:
            config, note = ag.analisi_a_config(ag.leggi(percorso))
        except (OSError, ValueError, KeyError) as e:
            QMessageBox.warning(self, tr("Importa analisi gioco"),
                                tr("L'analisi {basename} non si può importare:\n\n{errore}",
                                   basename=os.path.basename(percorso), errore=e))
            return
        if self._carica_esempio(config):
            self._barra_menu.mostra_file(os.path.abspath(percorso))
            self._segna_salvato()
        # Le note non vanno in un box che sparisce: restano nella scheda «Assunzioni»
        if config.get("analisi") and self._tabs_anteprima.tabText(
                self._tabs_anteprima.indexOf(self._assunzioni)) != tr("Assunzioni"):  # ci sono note
            self._tabs_anteprima.setCurrentWidget(self._assunzioni)

    def _esporta_analisi(self):
        """Salva la configurazione del wizard come analisi del gioco (file JSON)."""
        from PyQt6.QtWidgets import QFileDialog
        from ui import analisi_gioco as ag
        percorso, _ = QFileDialog.getSaveFileName(
            self, tr("Esporta analisi gioco"),
            percorsi.proposta("analisi_esportate", f"{self._get_nome()}.json"),
            tr("Analisi gioco (*.json)"))
        if percorso:
            ag.scrivi(ag.config_a_analisi(self._snap()), percorso)
            self._segna_salvato()

    def _carica_esempio(self, esempio: dict, chiedi: bool = True) -> bool:
        """Carica nel wizard un esempio completo (stesso formato di _snap());
        falso se l'utente ha rinunciato."""
        if self._designer._canvas.items:
            if chiedi and not self._designer_intatto() and QMessageBox.question(
                    self, tr("Carica esempio"),
                    tr("Il Designer tavolo contiene delle zone. Le svuoto per usare quelle "
                       "dell'esempio?")
            ) != QMessageBox.StandardButton.Yes:
                return False
            self._designer._canvas.clear()
        self._designer._canvas.imposta_sfondo(None)
        self._esportato = None
        self._barra_menu.mostra_file(None)
        self._push_undo()
        snap = self._snap()
        snap["builder_originale"] = None        # un esempio non eredita il builder di prima
        snap["meta"]["usa_builder_orig"] = False
        snap["analisi"] = None                  # né le assunzioni dell'analisi di prima
        snap["meta"].update({"n_mazzi": 1, "semi": "cqfp", "senza": "", "jolly": 0, "forza": "", "genere": ""})   # mazzo standard, se l'esempio non dice
        snap.update({k: v for k, v in esempio.items() if k != "meta"})
        snap["meta"].update(esempio.get("meta", {}))
        self._restore_snap(snap)
        # Si parte dal passo finale: «Cosa resta da fare» dice cosa manca
        self._tabs_passi.setCurrentIndex(self._tabs_passi.count() - 1)
        return True

    def _esporta_appunti(self):
        testo = (self._anteprima_builder.toPlainText()
                 if self._tabs_anteprima.currentIndex() == 1
                 else self._anteprima.toPlainText())
        QApplication.clipboard().setText(testo)
        orig = self._btn_export.text()
        self._btn_export.setText(tr("✓  Copiato!"))
        QTimer.singleShot(2000, lambda: self._btn_export.setText(orig))