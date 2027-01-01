"""
ui/esporta_grafico.py
=====================
Copia e salvataggio della scheda Frequenze: menu del tasto destro di
:class:`ui.output_panel.PannelloFrequenze`.

La pagina esportata è quella che si vede: solo le serie spuntate, le curve se sono
accese e il riquadro delle equazioni dove lo si è trascinato. In più ci sono il
titolo (gioco e parametri) e la legenda dei colori; non ci sono caselle e pulsanti.

Immagini in PNG (al doppio della misura dello schermo), SVG e PDF; i dati in CSV o
negli appunti, con le partite attese dalla curva accanto a quelle giocate.
"""
from __future__ import annotations

import csv
import io
import os
import re
from datetime import datetime

from PyQt6.QtCore import QMarginsF, QPointF, QRectF, QSize, QSizeF, Qt
from PyQt6.QtGui import (
    QColor, QFont, QFontMetricsF, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter,
    QTextDocument,
)
from PyQt6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox

from core import percorsi
from core.lingua import testi, tr, traduci
from ui.palette import BG, MUTED, TEXT

#: ingrandimento del PNG e degli appunti rispetto allo schermo
SCALA = 2
#: ingrandimento delle formule (immagini) nei formati vettoriali
SCALA_FORMULE = 4
_MARGINE = 14
_FORMATI = testi({"png": "Immagine PNG (*.png)", "svg": "Disegno SVG (*.svg)", "pdf": "Documento PDF (*.pdf)"})


class Pagina:
    """La pagina da esportare. Tutto quello che si deve preparare (formule comprese,
    che non si possono rendere durante un disegno) si prepara nel costruttore."""

    def __init__(self, pannello, intera: bool = True, scala: float = SCALA):
        self._grafico = g = pannello._grafico
        self._riquadro = g.riquadro_per_esportare(scala)
        self._font = QFont(g.font())
        self._serie = g.serie_visibili()
        self._larg, self._alt_grafico = float(g.width()), float(g.height())
        self._titolo = self._sotto = ""
        self._testo = None
        if intera:
            self._titolo, self._sotto = pannello.titolo, pannello.sottotitolo_completo()
            if pannello.testo_curve():
                self._testo = QTextDocument()
                self._testo.setDefaultFont(self._font)
                self._testo.setDocumentMargin(0)
                self._testo.setHtml(f"<div style='color:{TEXT}'>{pannello.testo_curve()}</div>")
                self._testo.setTextWidth(self._larg - 2 * _MARGINE)
        self._font_titolo = QFont(self._font)
        self._font_titolo.setBold(True)
        if self._font.pointSizeF() > 0:
            self._font_titolo.setPointSizeF(self._font.pointSizeF() * 1.35)
        else:
            self._font_titolo.setPixelSize(round(self._font.pixelSize() * 1.35))
        self._misura()

    def _misura(self):
        """Posizioni verticali delle parti della pagina."""
        fm, fmt = QFontMetricsF(self._font), QFontMetricsF(self._font_titolo)
        y = _MARGINE / 2
        self._righe = []           # (font, colore, linea di base, testo)
        for testo, font, metrica, colore in ((self._titolo, self._font_titolo, fmt, TEXT),
                                             (self._sotto, self._font, fm, MUTED)):
            for riga in _a_capo(testo, metrica, self._larg - 2 * _MARGINE):
                self._righe.append((font, colore, y + metrica.ascent(), riga))
                y += metrica.height() + 2
        # legenda: una voce per serie, su più righe se serve
        self._legenda = []         # (x, linea di base, serie)
        x = float(_MARGINE)
        for s in self._serie:
            passo = 18 + fm.horizontalAdvance(s["label"]) + 18
            if x > _MARGINE and x + passo > self._larg:
                x, y = float(_MARGINE), y + fm.height() + 2
            self._legenda.append((x, y + 3 + fm.ascent(), s))
            x += passo
        self._y_grafico = y + fm.height() + 6
        self.alt = self._y_grafico + self._alt_grafico
        if self._testo is not None:
            self._y_testo = self.alt + 6
            self.alt = self._y_testo + self._testo.size().height() + _MARGINE
        self.larg = self._larg

    def disegna(self, painter: QPainter):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # oltre il bordo: nel PDF la misura arrotondata lascerebbe un filo bianco
        painter.fillRect(QRectF(0, 0, self.larg + 4, self.alt + 4), QColor(BG))
        for font, colore, base, testo in self._righe:
            painter.setFont(font)
            painter.setPen(QColor(colore))
            painter.drawText(QPointF(_MARGINE, base), testo)
        painter.setFont(self._font)
        for x, base, s in self._legenda:
            painter.fillRect(QRectF(x, base - 10, 12, 11), QColor(s["colore"]))
            painter.setPen(QColor(TEXT))
            painter.drawText(QPointF(x + 18, base), s["label"])
        painter.save()
        painter.translate(0, self._y_grafico)
        self._grafico.disegna_per_esportare(painter, self._riquadro)
        painter.restore()
        if self._testo is not None:
            painter.save()
            painter.translate(_MARGINE, self._y_testo)
            self._testo.drawContents(painter)
            painter.restore()

    # ── formati ───────────────────────────────────────────────────────
    def _dipingi(self, dispositivo, scala: float = 1.0):
        painter = QPainter()
        if not painter.begin(dispositivo):
            raise OSError(tr("il file non si può scrivere"))
        try:
            painter.scale(scala, scala)
            self.disegna(painter)
        finally:
            painter.end()

    def immagine(self, scala: float = SCALA) -> QImage:
        img = QImage(round(self.larg * scala), round(self.alt * scala),
                     QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(BG))
        self._dipingi(img, scala)
        # la risoluzione si scrive dopo: durante il disegno cambierebbe i caratteri
        img.setDotsPerMeterX(round(img.dotsPerMeterX() * scala))
        img.setDotsPerMeterY(round(img.dotsPerMeterY() * scala))
        return img

    def salva(self, percorso: str):
        """Scrive il file nel formato della sua estensione; OSError se non riesce."""
        tipo = os.path.splitext(percorso)[1].lower()
        dpi = self._grafico.logicalDpiX()
        if tipo == ".svg":
            from PyQt6.QtSvg import QSvgGenerator
            svg = QSvgGenerator()
            svg.setFileName(percorso)
            svg.setResolution(dpi)
            svg.setSize(QSize(round(self.larg), round(self.alt)))
            svg.setViewBox(QRectF(0, 0, self.larg, self.alt))
            svg.setTitle(self._titolo or tr("Frequenze"))
            self._dipingi(svg)
        elif tipo == ".pdf":
            pdf = QPdfWriter(percorso)
            pdf.setResolution(dpi)
            pdf.setTitle(self._titolo or tr("Frequenze"))
            misura = QSizeF(self.larg * 72 / dpi, self.alt * 72 / dpi)
            # l'orientamento va detto: con quello verticale Qt scambia i lati della pagina larga
            pdf.setPageLayout(QPageLayout(
                QPageSize(misura, QPageSize.Unit.Point, "", QPageSize.SizeMatchPolicy.ExactMatch),
                QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0)))
            self._dipingi(pdf)
        elif not self.immagine().save(percorso, "PNG"):
            raise OSError(tr("il file non si può scrivere"))


def _a_capo(testo: str, metrica: QFontMetricsF, larghezza: float) -> list[str]:
    """Il testo spezzato agli spazi in righe non più larghe di `larghezza`."""
    righe: list[str] = []
    for parola in testo.split():
        if righe and metrica.horizontalAdvance(f"{righe[-1]} {parola}") <= larghezza:
            righe[-1] += f" {parola}"
        else:
            righe.append(parola)
    return righe


# ---------------------------------------------------------------------------
# Dati
# ---------------------------------------------------------------------------

def tabella_dati(grafico) -> list[list[str]]:
    """Intestazione e una riga per risultato: per ogni serie visibile partite, % e, se le
    curve sono accese, partite attese dalla curva (vuote per il valore escluso)."""
    serie = grafico.serie_visibili()
    curve = grafico.curve_accese()
    testa = [grafico._asse_x_label or tr("Risultato")]
    for s in serie:
        testa += [tr("{label}: partite", label=s['label']), f"{s['label']}: %"]
        for v, ad in grafico.adattamenti():
            if curve and ad is not None and v["colore"] == s["colore"] and v["dati"] is s["dati"]:
                testa.append(tr("{label}: attese ({nome})", label=v['label'], nome=tr(ad.nome)))
    righe = [testa]
    valori = {v for s in serie for v in s["dati"]}
    for v in range(min(valori), max(valori) + 1) if valori else ():
        riga = [str(v)]
        for s in serie:
            n = s["dati"].get(v, 0)
            riga += [str(n), f"{n / s['totale'] * 100:.2f}" if s["totale"] else ""]
            for ad in s["curve"] if curve else ():
                riga.append("" if v == ad.escluso else f"{ad.attese(v):.2f}")
        righe.append(riga)
    return righe


def _testo_dati(righe: list[list[str]], separatore: str) -> str:
    buf = io.StringIO()
    csv.writer(buf, delimiter=separatore, lineterminator="\n").writerows(righe)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Comandi
# ---------------------------------------------------------------------------

def nome_file(pannello, estensione: str) -> str:
    gioco = re.sub(r"[^\w-]+", "_", pannello.titolo).strip("_")
    return "_".join(x for x in ("frequenze", gioco, f"{datetime.now():%Y%m%d_%H%M%S}") if x) \
        + f".{estensione}"


def con_estensione(percorso: str, filtro: str, ammesse) -> str:
    """Il percorso scelto; se manca un'estensione ammessa si aggiunge quella del filtro."""
    if os.path.splitext(percorso)[1].lower().lstrip(".") in ammesse:
        return percorso
    scelta = re.search(r"\*\.(\w+)", filtro or "")
    return f"{percorso}.{scelta.group(1) if scelta else next(iter(ammesse))}"


def _chiedi_file(pannello, titolo: str, filtri: dict) -> str:
    filtri = traduci(filtri)
    primo = next(iter(filtri))
    percorso, filtro = QFileDialog.getSaveFileName(
        pannello, titolo, percorsi.proposta("grafici", nome_file(pannello, primo)),
        ";;".join(filtri.values()))
    if not percorso:
        return ""
    completo = con_estensione(percorso, filtro, filtri)
    # la finestra ha chiesto conferma per il nome senza estensione, non per questo
    if completo != percorso and os.path.exists(completo) and QMessageBox.question(
            pannello, titolo, tr("{basename} esiste già. Lo sostituisco?", basename=os.path.basename(completo))
            ) != QMessageBox.StandardButton.Yes:
        return ""
    return completo


def _errore(pannello, titolo: str, e: Exception):
    QMessageBox.warning(pannello, titolo, tr("Non riesco a salvare: {errore}", errore=e))


def copia_immagine(pannello, intera: bool = True):
    QApplication.clipboard().setImage(Pagina(pannello, intera).immagine())


def salva_immagine(pannello, intera: bool = True):
    titolo = tr("Salva la pagina") if intera else tr("Salva il grafico")
    percorso = _chiedi_file(pannello, titolo, _FORMATI)
    if not percorso:
        return
    try:
        scala = SCALA if percorso.lower().endswith(".png") else SCALA_FORMULE
        Pagina(pannello, intera, scala).salva(percorso)
    except OSError as e:
        _errore(pannello, titolo, e)


def copia_dati(pannello):
    QApplication.clipboard().setText(_testo_dati(tabella_dati(pannello._grafico), "\t"))


def salva_dati(pannello):
    percorso = _chiedi_file(pannello, tr("Salva i dati"), {"csv": tr("Tabella CSV (*.csv)")})
    if not percorso:
        return
    try:
        with open(percorso, "w", encoding="utf-8", newline="") as f:
            f.write(_testo_dati(tabella_dati(pannello._grafico), ";"))
    except OSError as e:
        _errore(pannello, tr("Salva i dati"), e)


def menu_grafico(pannello) -> QMenu:
    """Il menu del tasto destro della scheda Frequenze."""
    menu = QMenu(pannello)
    menu.setToolTipsVisible(True)
    selezione = pannello.testo_selezionato()
    if selezione:
        menu.addAction(tr("Copia il testo selezionato"),
                       lambda: QApplication.clipboard().setText(selezione))
        menu.addSeparator()
    voci = (
        (tr("Copia la pagina"), lambda: copia_immagine(pannello),
         tr("Titolo, legenda, grafico e descrizione delle curve, come immagine")),
        (tr("Salva la pagina…"), lambda: salva_immagine(pannello), tr("PNG, SVG o PDF")),
        None,
        (tr("Copia solo il grafico"), lambda: copia_immagine(pannello, False),
         tr("Legenda, barre, curve e riquadro delle equazioni")),
        (tr("Salva solo il grafico…"), lambda: salva_immagine(pannello, False), tr("PNG, SVG o PDF")),
        None,
        (tr("Copia i dati"), lambda: copia_dati(pannello),
         tr("Le partite di ogni barra e quelle attese dalla curva, da incollare in un foglio di calcolo")),
        (tr("Salva i dati…"), lambda: salva_dati(pannello), tr("Gli stessi dati in un file CSV")),
    )
    pieno = bool(pannello._grafico.serie_visibili())
    for voce in voci:
        if voce is None:
            menu.addSeparator()
            continue
        azione = menu.addAction(voce[0], voce[1])
        azione.setToolTip(voce[2])
        azione.setEnabled(pieno)
    return menu
