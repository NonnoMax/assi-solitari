"use strict";
// Piano confronto motori BT: i motori scelti giocano gli stessi mazzi e alla fine c'è un report, scritto da
// tools/confronta_bt.py. Gira nel server (web/piani.py) o nella pagina (browser/ponte.js).

const sceltiConfronto = new Set();

function visibiliConfronto() {
  const parole = $("c-cerca").value.toLowerCase().split(/\s+/).filter(Boolean);
  return giochi.filter(g => g.confronto && parole.every(p => (g.nome + " " + g.file).toLowerCase().includes(p)));
}

function apriConfronto() {
  conMenu(() => {
    if (rigaConfronto.vivo?.in_corso) { attivita(tr("C'è già un piano di confronto in corso: aspetta che finisca o fermalo.")); return; }
    if (!$("c-motori").children.length) {
      $("c-motori").replaceChildren(...datiMenu.motori.map(m => el("li", {}, el("label", { title: m.breve },
        el("input", { type: "checkbox", value: m.id, checked: m.confronto, onchange: contiConfronto }), `${m.sigla} · ${m.nome}`))));
      $("c-sbircia").checked = opzioniScelte().sbircia_tallone ?? datiMenu.sbircia;
      $("c-scarti").checked = opzioniScelte().sbircia_scarti ?? datiMenu.sbircia_scarti;
    }
    if (giocoAperto() && giochi.find(g => g.file === scheda.file)?.confronto && !sceltiConfronto.size) sceltiConfronto.add(scheda.file);
    passoConfronto(false); mostraGiochiConfronto();
    $("confronto").showModal();
  });
}

function mostraGiochiConfronto() {
  $("c-giochi").replaceChildren(...visibiliConfronto().map(g => el("li", {}, el("label", {},
    el("input", { type: "checkbox", value: g.file, checked: sceltiConfronto.has(g.file),
      onchange: e => { if (e.target.checked) sceltiConfronto.add(g.file); else sceltiConfronto.delete(g.file); contiConfronto(); } }), g.file))));
  contiConfronto();
}

function scelteConfronto() {
  const n = id => $(id).valueAsNumber;
  return { giochi: giochi.map(g => g.file).filter(f => sceltiConfronto.has(f)), motori: [...$("c-motori").querySelectorAll(":checked")].map(c => c.value),
    partite: n("c-partite"), seme: n("c-seme"), da: n("c-da"), a: n("c-a"),
    sbircia: $("c-sbircia").checked, sbircia_scarti: $("c-scarti").checked, misura_memoria: $("c-memoria").checked };
}

function contiConfronto() {
  const s = scelteConfronto(), livelli = Math.abs(s.a - s.da) + 1;
  const prove = s.motori.reduce((t, id) => t + (datiMenu.motori.find(m => m.id === id).profondita ? livelli : 1), 0);
  const totale = s.giochi.length * s.partite * prove;
  $("c-totale").textContent = tr("{giochi}, {motori}: {partite} in tutto.", { giochi: quanti(s.giochi.length, "gioco", "giochi"),
    motori: quanti(s.motori.length, "motore", "motori"), partite: Number.isFinite(totale) ? quanti(totale, "partita", "partite") : "–" });
  $("c-avanti").disabled = !s.giochi.length || !s.motori.length;
}

function passoConfronto(conferma) {
  $("c-scelte").hidden = conferma; $("c-conferma").hidden = !conferma;
  $("c-errore").textContent = "";
}

$("c-scelte").onsubmit = e => {
  e.preventDefault();
  $("c-tempi").replaceChildren(avvisoTempi($("c-totale").textContent));        // piani.js
  passoConfronto(true); $("c-avvia").focus();
};
$("c-avvia").onclick = async () => {
  $("c-avvia").disabled = true;
  try {
    const p = await chiedi("/api/confronto/avvia", scelteConfronto());
    $("confronto").close();
    rigaConfronto.segui(p);
  } catch (e) { passoConfronto(false); $("c-errore").textContent = e.message; }
  $("c-avvia").disabled = false;
};
$("c-indietro").onclick = () => passoConfronto(false);
$("c-annulla").onclick = () => $("confronto").close();
$("c-cerca").oninput = mostraGiochiConfronto;
for (const id of ["c-partite", "c-da", "c-a"]) $(id).oninput = contiConfronto;
$("c-tutti").onclick = $("c-nessuno").onclick = e => {
  for (const g of visibiliConfronto()) if (e.target.id === "c-tutti") sceltiConfronto.add(g.file); else sceltiConfronto.delete(g.file);
  mostraGiochiConfronto();
};

const rigaConfronto = creaRiga("confronto", "/api/confronto", {
  pronto: p => p.report,
  finito: p => { if (p.report && !document.querySelector("dialog[open]")) apriReport(); },
});

// ── Il report ────────────────────────────────────────────────────────

// il Markdown che scrive report_piano: titoli, elenchi, tabelle, blocchi di testo e grassetto
function daMarkdown(testo) {
  const fuori = [], righe = testo.split("\n");
  const celle = r => r.replace(/^\||\|$/g, "").split("|").map(x => x.trim());
  for (let i = 0; i < righe.length; i++) {
    const r = righe[i], titolo = /^(#+) (.*)/.exec(r);
    if (titolo) fuori.push(el("h" + titolo[1].length, { textContent: titolo[2] }));
    else if (r.startsWith("```")) {
      const da = ++i;
      while (i < righe.length && !righe[i].startsWith("```")) i++;
      fuori.push(el("pre", { textContent: righe.slice(da, i).join("\n") }));
    } else if (r.startsWith("|")) {
      const da = i;
      while (righe[i + 1]?.startsWith("|")) i++;
      const [testa, , ...corpo] = righe.slice(da, i + 1).map(celle);
      fuori.push(el("table", {}, el("thead", {}, el("tr", {}, ...testa.map(t => el("th", { textContent: t })))),
        el("tbody", {}, ...corpo.map(c => el("tr", {}, ...c.map(t => el("td", { textContent: t })))))));
    } else if (r.startsWith("- ")) {
      if (fuori.at(-1)?.tagName !== "UL") fuori.push(el("ul"));
      fuori.at(-1).append(el("li", {}, ...grassetti(r.slice(2))));
    } else if (r.trim()) fuori.push(el("p", {}, ...grassetti(r)));
  }
  return fuori;
}

async function apriReport() {
  try {
    const r = await chiedi("/api/confronto/report", {});
    $("report-corpo").replaceChildren(...daMarkdown(r.testo));
    $("report-dove").textContent = r.dove ? tr("Salvato in {dove}, con accanto le partite in CSV: lo ritrovi anche nell'applicazione, in File → File salvati….", { dove: r.dove })
      : tr("Il report non resta nel browser: se ti serve, scaricalo.");
    $("report-md").onclick = () => scarica(r.file + ".md", r.testo);
    $("report-csv").disabled = !r.csv;
    $("report-csv").onclick = () => scarica(r.file + ".csv", r.csv);
    $("report").showModal(); $("report-corpo").scrollTop = 0;
  } catch (e) { attivita(e.message); alert(e.message); }
}
$("confronto-vedi").onclick = apriReport;
$("report-chiudi").onclick = () => $("report").close();
