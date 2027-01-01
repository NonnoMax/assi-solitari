"""
core/testo_scopo.py
===================
Il testo di «Aiuto → Scopo…»: a cosa serve il programma. Lo mostrano l'applicazione
(``ui/finestra_info.py``) e la pagina web (``web/menu.py``), che ha menu diversi e meno strumenti.
"""
from core import info_app
from core.lingua import testi_html, tr, tr_html

_STUDIARE = testi_html("""
<h2>@NOME@</h2>
<h3>1. Studiare la probabilità di riuscita di un solitario</h3>
<p>Per un solitario scelto dalla lista, l'Analizzatore gioca migliaia di partite simulate,
ciascuna con un mazzo mescolato a caso, e mostra:</p>
<ul>
  <li>la <b>percentuale di vittorie</b>, cioè la stima della probabilità che il solitario
      riesca;</li>
  <li>la <b>distribuzione delle carte rimaste</b> nelle partite perse (media, deviazione
      standard, minimo, massimo e istogramma, nella scheda Frequenze);</li>
  <li>i <b>mazzi notevoli</b> (vinto, quasi vinto, perso male), da rivedere mossa per mossa
      nella scheda Partita.</li>
</ul>
<p>I giochi <b>D_</b> sono deterministici: il giocatore non ha scelte, e il risultato dipende
solo dal mazzo. I giochi <b>S_</b> sono strategici: a ogni passo il giocatore sceglie una
mossa. Il programma li gioca con una ricerca in avanti (look-ahead) a profondità crescente, da 1
a <i>Look-ahead Max</i>, così si vede quanto conta giocare bene rispetto alla fortuna del
mazzo.</p>

""")

_WIZARD = testi_html("""<h3>2. Codificare un nuovo solitario con il wizard</h3>
<p>Con <b>Strumenti → Wizard Nuovo Gioco…</b> si descrive un solitario senza programmare:</p>
<ul>
  <li>le zone del tavolo;</li>
  <li>la distribuzione iniziale, con le carte coperte;</li>
  <li>le regole delle mosse;</li>
  <li>le condizioni di vittoria e di sconfitta.</li>
</ul>
<p>Il wizard scrive il codice del gioco e del suo tavolo grafico. La scheda <i>Cosa resta da
fare</i> elenca le parti da completare a mano. <b>Salva e installa</b> aggiunge il gioco
all'Analizzatore. Un esempio completo è Klondike (<b>Esempi → Esempi…</b>), spiegato nella Guida del
wizard.</p>

""")

_WIZARD_WEB = testi_html("""<h3>2. Codificare un nuovo solitario con il wizard</h3>
<p>Con <b>Strumenti → Wizard</b> si descrive un solitario senza programmare:</p>
<ul>
  <li>le zone del tavolo, da disporre trascinandole nella scheda <i>Tavolo</i>;</li>
  <li>la distribuzione iniziale, con le carte coperte;</li>
  <li>le regole delle mosse, anche con i pulsanti sul tavolo;</li>
  <li>le condizioni di vittoria e di sconfitta.</li>
</ul>
<p>Il programma scrive da solo il codice del gioco. La scheda <i>Cosa resta da fare</i> elenca che cosa
manca. <b>Prova il gioco</b> lo apre come tutti gli altri, per simularlo o giocarlo a mano;
<b>Salva</b> lo mette tra i tuoi giochi, conservati in questo browser; <b>Scarica</b> ne fa un file che
si riapre qui (<b>File → Apri un gioco da file…</b>) o nell'applicazione. Per partire da un gioco che
c'è già: <b>Strumenti → Apri il gioco scelto nel wizard</b>.</p>

""")

_GIOCARE = testi_html("""<h3>3. Giocare a mano un solitario</h3>
<p>I solitari generati dal wizard, cioè quasi tutti quelli della lista, si possono giocare a mano:
si trascinano le carte, con suggerimenti, annulla e la spiegazione quando una mossa è vietata. Si
possono anche cambiare i parametri di gioco, per esempio il mazzo da 40 o 52 carte o il numero di
ribaltamenti, dove il gioco li prevede, e rigiocare un mazzo trovato dall'analisi.</p>
<p>Nei giochi <b>S_</b> si può anche far giocare il computer sul tavolo e scegliere il <b>motore</b>
e il <b>look-ahead</b>, anche a partita in corso. Con <i>Passo passo</i> ed <i>Esplorazione</i> si vede
come ogni motore valuta le mosse e perché vince o perde: una possibilità che difficilmente si trova
altrove.</p>
<p>Moltissimi altri solitari e varianti, che l'Analizzatore non conosce ancora, si possono trovare e giocare qui:</p>
<ul>
  <li><a href="https://pysolfc.sourceforge.io/" target="_blank">PySolFC</a>: programma libero da installare;</li>
  <li><a href="https://www.solitalian.it/" target="_blank">Solitalian</a>: sito italiano;</li>
  <li><a href="https://solitariconlecarteit.com/" target="_blank">Solitari con le carte</a>: sito italiano;</li>
  <li><a href="https://greenfelt.net/" target="_blank">Green Felt</a>: sito in inglese;</li>
  <li><a href="https://worldofsolitaire.com/" target="_blank">World of Solitaire</a>: sito in inglese.</li>
</ul>
<p><b>Scoprili e aggiungili come contributo:</b> descrivi il gioco nel wizard con parole tue, provalo, salva la sua analisi con <b>Esempi → Esporta analisi gioco…</b> e mandala con <b>Aiuto → Scrivi all'autore…</b>, allegando il file e indicando la fonte delle regole.</p>

""")

_GIOCARE_WEB = testi_html("""<h3>3. Giocare a mano un solitario</h3>
<p>I solitari generati dal wizard, cioè quasi tutti quelli della lista, si possono giocare a mano con
<b>Gioca a mano</b> e con i parametri di gioco scelti: le carte si trascinano, il doppio clic le manda
dove possono andare, le mosse vietate dalle regole tornano indietro con la spiegazione. Si può giocare
anche un mazzo trovato dall'analisi, dalla scheda Partita. <b>🎲 Solitario del giorno</b> sceglie un
gioco a caso.</p>
<p>Nell'applicazione si può anche far giocare il computer sul tavolo, scegliendo il motore e il
look-ahead, per vedere come ogni motore valuta le mosse: una possibilità che difficilmente si trova
altrove.</p>
<p>Moltissimi altri solitari e varianti, che l'Analizzatore non conosce ancora, si possono trovare e giocare qui:</p>
<ul>
  <li><a href="https://pysolfc.sourceforge.io/" target="_blank">PySolFC</a>: programma libero da installare;</li>
  <li><a href="https://www.solitalian.it/" target="_blank">Solitalian</a>: sito italiano;</li>
  <li><a href="https://solitariconlecarteit.com/" target="_blank">Solitari con le carte</a>: sito italiano;</li>
  <li><a href="https://greenfelt.net/" target="_blank">Green Felt</a>: sito in inglese;</li>
  <li><a href="https://worldofsolitaire.com/" target="_blank">World of Solitaire</a>: sito in inglese.</li>
</ul>
<p><b>Scoprili e aggiungili come contributo:</b> descrivi il gioco nel wizard con parole tue, provalo, salva la sua analisi con <b>Scarica</b> e mandala con <b>Aiuto → Scrivi all'autore…</b>, allegando il file e indicando la fonte delle regole.</p>

""")

_CONFRONTARE = testi_html("""<h3>4. Confrontare i motori di ricerca (BT) a parità di look-ahead</h3>
<p>Per un gioco <b>S_</b> creato dal wizard si possono confrontare più algoritmi di ricerca
sugli stessi mazzi:</p>
<ol>
  <li>scegli nella lista un gioco <b>S_*_wiz</b> (per esempio <i>S_Golf_wiz</i>);</li>
  <li>apri <b>Strumenti → Confronta motori BT…</b> (Ctrl+B);</li>
  <li>imposta i <b>motori</b> da confrontare (<i>gioco</i> è quello del gioco stesso, identico alla
      simulazione normale), le <b>profondità</b> del look-ahead (per esempio 1,2), il
      <b>numero di partite</b> e il <b>seme</b> dei mazzi;</li>
  <li>avvia: ogni motore, a ogni profondità, gioca gli <b>stessi mazzi</b>;</li>
  <li>leggi la tabella: vittorie, risultato medio, posizioni esaminate per mossa, tempo e quanti
      mazzi vanno meglio, uguale o peggio della prima riga (metti come prima riga il motore di
      riferimento);</li>
  <li>nella scheda «Mazzo per mazzo» il doppio clic apre quel mazzo in «Gioca una partita…» con
      quel motore.</li>
</ol>
<p>Da terminale: <code>.venv/bin/python -m tools.confronta_bt S_Golf_wiz --profondita 1,2
--partite 50</code>. Il motore si cambia anche al volo in «Gioca una partita…» (tendina
«Motore»).</p>

<h4>Quanti mazzi usare</h4>
<p>Per decidere quale motore installare servono <b>circa 200 mazzi</b>. I 20 proposti dalla
finestra bastano solo per una prima scrematura.</p>
<table border="1" cellspacing="0" cellpadding="4">
  <tr><th>Mazzi</th><th>A cosa servono</th><th>Differenza di vittorie che di solito si
      distingue dal caso</th></tr>
  <tr><td>20–30</td><td>scartare i motori chiaramente scarsi o troppo lenti</td>
      <td>solo enormi, circa 25–30 punti</td></tr>
  <tr><td>100–200</td><td>scegliere il motore</td><td>circa 10 punti</td></tr>
  <tr><td>500–1000</td><td>decidere tra due motori molto vicini</td><td>circa 4–6 punti</td></tr>
</table>
<p>Sono stime indicative: dipendono da quanto spesso i due motori danno esiti diversi sullo
stesso mazzo. Per non aspettare troppo conviene procedere in due passi:</p>
<ol>
  <li><b>30 mazzi</b> con tutti i motori che interessano;</li>
  <li><b>200 mazzi</b> solo con i 2 o 3 migliori più il motore standard (GIO), cambiando
      «Primo seme» (per esempio 1000), così la verifica avviene su mazzi nuovi.</li>
</ol>
<p>La frase sotto le tabelle dice se la differenza è <b>significativa</b> (si può installare il
motore) o se <b>può essere dovuta al caso</b> (aumentare i mazzi, o tenere il motore che c'è).
Nei giochi in cui si vince quasi mai o quasi sempre le vittorie dicono poco: guardare il
risultato medio e la colonna «Meglio / pari / peggio». Contare anche i secondi per partita:
un motore di poco migliore ma molto più lento può non valere la pena.</p>

<h4>Tempo e memoria</h4>
<p>Il <b>tempo</b> cresce in proporzione ai mazzi, la <b>memoria</b> no: resta quasi uguale,
perché alla fine di ogni partita il motore butta via quello che ha memorizzato. Si accumulano
solo i risultati, che occupano poco. La colonna «Memoria MB» è la media per partita.</p>
<table border="1" cellspacing="0" cellpadding="4">
  <tr><th>Se raddoppiano…</th><th>Tempo</th><th>Memoria</th></tr>
  <tr><td>i mazzi</td><td>circa il doppio</td><td>quasi uguale</td></tr>
  <tr><td>i motori</td><td>dipende da quali si aggiungono: alcuni sono molto più lenti</td>
      <td>conta il più pesante</td></tr>
  <tr><td>la profondità</td><td>spesso molto più del doppio</td><td>spesso molto di più</td></tr>
</table>
<p>Pesa soprattutto la <b>profondità</b>: ogni livello in più moltiplica le posizioni da
esplorare. Il tempo cresce in proporzione anche ai giochi di un piano di confronto. Per stimare
la durata si fa una prova con 20 mazzi e si moltiplica per 10 per averne 200 (è una stima
approssimativa: alcuni mazzi richiedono molto più di altri). «Misura il picco di memoria» rende
tutto 2–3 volte più lento.</p>

""")

_ALTRO = testi_html("""<h3>Altri strumenti</h3>
<ul>
  <li><b>Strumenti → Disinstalla / Ripristina:</b> toglie un gioco dal progetto e lo rimette,
      con un backup.</li>
  <li><b>Click destro su un gioco della lista:</b> «Gioca una partita…» per giocare a mano una
      partita vera (trascinando le carte; le mosse vietate dalle regole del gioco sono bloccate);
      «Esporta in Wizard…» apre il wizard con i parametri del gioco, per modificarlo o farne una
      variante; «Disinstalla…».</li>
  <li><b>Scheda Log → «Correggi struttura…»:</b> uniforma un gioco alla struttura comune.</li>
  <li><b>File → File salvati…:</b> tutti i file scritti dal programma (statistiche, mazzi,
      confronti, analisi, report, backup), con l'anteprima e il modo di riusarli: rigiocare un
      mazzo, aprire un'analisi nel wizard, ripristinare un backup.</li>
  <li><b>Opzioni → Percorsi…:</b> sceglie la cartella di ogni tipo di file.</li>
  <li><b>Opzioni → Tema e colori…:</b> sceglie il tema (Scuro, Chiaro, Grafite, Alto contrasto,
      Scuro originale) e cambia i singoli colori, con anteprima e controllo della leggibilità.</li>
</ul>
""")

_ALTRO_WEB = testi_html("""<h3>Strumenti</h3>
<p>Il <b>Database Partite</b> conserva partite e analisi. I <b>piani</b> analizzano molti giochi di fila o
confrontano i motori di ricerca sugli stessi mazzi. Il <b>Database Solitari</b> raccoglie le regole di
centinaia di giochi, da aprire nel wizard.</p>

<h3>Solo nell'applicazione</h3>
<ul>
  <li>l'analisi automatica delle regole di un solitario;</li>
  <li>i file salvati e i backup;</li>
  <li>il gioco automatico sul tavolo e gli effetti speciali;</li>
  <li>l'installazione di un gioco costruito con il wizard.</li>
</ul>
""")


def scopo(web: bool = False) -> str:
    """Il testo in HTML, per l'applicazione o per la pagina web."""
    return tr_html(_STUDIARE + _WIZARD_WEB + _GIOCARE_WEB + _ALTRO_WEB if web
                   else _STUDIARE + _WIZARD + _GIOCARE + _CONFRONTARE + _ALTRO).replace("@NOME@", tr(info_app.NOME))
