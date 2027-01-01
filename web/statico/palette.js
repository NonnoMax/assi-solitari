"use strict";
// La palette dei widget del Designer: un widget trascinato sul tavolo crea la riga della sua zona
// (passo 2); un pulsante apre «Configura il pulsante», che crea la regola (passo 4) e le zone che
// le mancano. Azioni, scelte proposte e regole nuove le calcola core/azioni_pulsante.py.

let presaP = null;            // il widget che si sta trascinando
let appenaPosato = false;     // il rilascio non vale anche come clic

const chiaveRegola = nome => String(nome ?? "").trim().replaceAll("-", "_");
const azioneDi = e => e.tipo === "pulsante" ? chiaveRegola(e.props?.azione) : "";

function preparaPalette() {
  $("d-palette").replaceChildren(...vocab.palette.map(p => {
    const b = el("button", { type: "button", title: p.che + "\n" + tr("Trascinalo sul tavolo, o fai clic per aggiungerlo dove c'è posto.") },
      el("span", { textContent: p.icona, ariaHidden: "true" }), " " + tr(p.nome));
    b.dataset.tipo = p.elemento.tipo;
    b.style.setProperty("--tinta", p.colore);
    return b;
  }));
}

// ── Un widget nuovo ──────────────────────────────────────────────────

function mettiWidget(tipo, punto = null) {
  if (!tavoloW) return;
  const { elemento, zona } = vocab.palette.find(p => p.elemento.tipo === tipo), { designer, origine, cima, sx, sy } = tavoloW;
  const e = copia(elemento), zone = lavoroW.config.zone;
  e.nome = nomeLibero(tipo, [...zone, ...designer].map(x => x.nome));
  if (punto) {
    e.x = aggancia(origine[0] + (punto.x - cima[0]) * sx - 30); e.y = aggancia(origine[1] + (punto.y - cima[1]) * sy - 20);
    libera(e);
  } else if (designer.length) {                    // accanto all'ultimo se c'è posto, o sotto tutti
    const u = designer.at(-1), x = u.x + u.w + 16;
    const libero = x + e.w <= 680 && !designer.some(d => d.x < x + e.w && x < d.x + d.w && d.y < u.y + e.h && u.y < d.y + d.h);
    [e.x, e.y] = libero ? [x, u.y] : [16, Math.max(...designer.map(d => d.y + d.h)) + 16];
  }
  scelti = [e.nome];
  cambiaDisegno(() => { designer.push(e); if (zona) zone.push({ ...copia(zona), nome: e.nome }); });
  aggiornaZoneNote();
  if (zona) attivita(tr("Zona «{nome}» aggiunta: le carte si danno nel passo 3, le mosse nel passo 4.", { nome: e.nome }));
  else configuraPulsante(e.nome);
}

$("d-palette").addEventListener("pointerdown", e => {
  const b = e.target.closest("[data-tipo]");
  if (!b || e.button !== 0 || !tavoloW) return;
  appenaPosato = false;
  presaP = { b, dito: e.pointerId, da: [e.clientX, e.clientY], ombra: null };
  b.setPointerCapture(e.pointerId);
});
const sulTavolo = e => {
  const r = $("d-feltro").getBoundingClientRect();
  return e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
};
$("d-palette").addEventListener("pointermove", e => {
  if (e.pointerId !== presaP?.dito) return;
  if (!presaP.ombra) {
    if (Math.abs(e.clientX - presaP.da[0]) + Math.abs(e.clientY - presaP.da[1]) < 6) return;
    presaP.ombra = presaP.b.cloneNode(true);
    presaP.ombra.className = "ombra-widget"; presaP.ombra.inert = true;
    document.body.append(presaP.ombra);
  }
  presaP.ombra.style.translate = `${e.clientX - 30}px ${e.clientY - 16}px`;
  $("d-feltro").classList.toggle("arrivo", sulTavolo(e));
});
function lasciaWidget() {
  presaP?.ombra?.remove(); presaP = null;
  $("d-feltro").classList.remove("arrivo");
}
$("d-palette").addEventListener("pointerup", e => {
  if (e.pointerId !== presaP?.dito) return;
  const { b, ombra } = presaP;
  lasciaWidget();
  if (!ombra) return;                              // un clic: lo tratta «click»
  appenaPosato = true;
  if (sulTavolo(e)) mettiWidget(b.dataset.tipo, puntoW(e));
});
$("d-palette").addEventListener("pointercancel", lasciaWidget);
$("d-palette").addEventListener("click", e => {
  const b = e.target.closest("[data-tipo]");
  if (b && !(appenaPosato && e.detail)) mettiWidget(b.dataset.tipo);
  appenaPosato = false;
});

// ── Eliminare: con il widget va via la sua riga, con il pulsante la sua regola ──

function togliElementi(nomi) {
  const via = tavoloW.designer.filter(e => nomi.includes(e.nome));
  if (!via.length) return;
  scelti = [];
  cambiaDisegno(() => {
    const c = lavoroW.config, zone = via.filter(e => e.tipo !== "pulsante").map(e => e.nome);
    tavoloW.designer = tavoloW.designer.filter(e => !via.includes(e));
    c.zone = c.zone.filter(z => !zone.includes(z.nome));
    const restano = tavoloW.designer.map(azioneDi), azioni = via.map(azioneDi).filter(a => a && !restano.includes(a));
    c.mosse = c.mosse.filter(m => !azioni.includes(chiaveRegola(m.nome)) || !rispostaW?.a_pulsante?.includes(chiaveRegola(m.nome)));
  });
  aggiornaZoneNote();
  attivita(tr("Tolto dal tavolo: {nomi}. Con «Annulla modifica» torna.", { nomi: via.map(e => e.label || e.nome).join(", ") }));
}

// i pulsanti seguono il nome della loro regola, e se ne vanno con lei
function regolaRinominata(dopo, prima) {
  const c = lavoroW.config;
  if (c.mosse.some(m => chiaveRegola(m.nome) === chiaveRegola(prima))) return;
  for (const e of c.designer) if (prima && azioneDi(e) === chiaveRegola(prima)) e.props.azione = dopo;
}
function regolaTolta(nome) {
  const c = lavoroW.config;
  if (!c.mosse.some(m => chiaveRegola(m.nome) === chiaveRegola(nome))) c.designer = c.designer.filter(e => !azioneDi(e) || azioneDi(e) !== chiaveRegola(nome));
}

// ── «Configura il pulsante» ──────────────────────────────────────────

let pulsanteW = null;         // { nome, azioni: {chiave: scelte proposte} }
const delTavolo = altro => ({ config: { ...lavoroW.config, designer: tavoloW.designer }, cambiate: lavoroW.cambiate, ...altro });

async function configuraPulsante(nome) {
  try {
    const d = await chiedi("/api/wizard/pulsante", delTavolo({ nome }));
    pulsanteW = { nome, azioni: d.azioni };
    $("p-azione").replaceChildren(...vocab.azioni.map(a => el("option", { value: a.chiave, textContent: a.etichetta })));
    $("p-azione").value = d.attuale ?? vocab.azioni[0].chiave;
    mostraAzione();
    $("pulsante").showModal();
  } catch (e) { attivita(e.message); alert(e.message); }
}

function mostraAzione() {
  const a = vocab.azioni.find(x => x.chiave === $("p-azione").value), s = pulsanteW.azioni[a.chiave];
  $("p-zone").replaceChildren(...a.ruoli.map(r => {
    const id = "p-ruolo-" + r.chiave, c = el("select", { id, onchange: riassumiAzione },
      ...(r.facoltativo ? [el("option", { value: "-", textContent: "(nessuna)" })] : []),
      ...s.ruoli[r.chiave].adatte.map(n => el("option", { value: n, textContent: n })),
      el("option", { value: "+", textContent: tr("➕ nuova zona ({tipo})", { tipo: r.tipo }) }));
    c.dataset.ruolo = r.chiave;
    const { scelta } = s.ruoli[r.chiave];
    c.value = scelta === null ? "+" : scelta || "-";
    return el("div", { className: "campo-w" }, el("label", { htmlFor: id, textContent: r.etichetta }), c);
  }));
  $("p-attesa").checked = s.attesa; $("p-attesa").parentNode.hidden = !a.con_attesa;
  $("p-param").value = s.param; $("p-param").parentNode.hidden = !a.aiuto_param;
  $("p-aiuto").textContent = a.aiuto_param;
  $("p-errore").textContent = "";
  riassumiAzione();
}

const zoneScelte = () => Object.fromEntries([...$("p-zone").querySelectorAll("select")].map(c => [c.dataset.ruolo, c.value === "+" ? null : c.value === "-" ? "" : c.value]));

// che cosa serve, che cosa si crea adesso e che cosa resta da fare
function riassumiAzione() {
  const a = vocab.azioni.find(x => x.chiave === $("p-azione").value), scelte = zoneScelte();
  const nomi = Object.values(scelte).filter(Boolean), doppie = new Set(nomi).size !== nomi.length;
  const forte = t => el("strong", { textContent: t });
  $("p-riquadro").replaceChildren(el("p", { textContent: a.spiegazione }), el("p", {}, forte(tr("Serve"))), el("ul", {},
    ...a.ruoli.filter(r => scelte[r.chiave] !== "").map(r => scelte[r.chiave]
      ? el("li", {}, r.etichetta + ": ", forte(scelte[r.chiave]), tr(", già nel passo 2"))
      : el("li", {}, r.etichetta + ": ", forte(tr("nuova zona")), tr(" di tipo {tipo}, creata nel passo 2", { tipo: r.tipo }))),
    el("li", { textContent: tr("la regola «{regola}» nel passo 4, creata insieme", { regola: a.regola }) })),
  el("p", {}, forte(tr("Resta da fare a mano"))), el("ul", {}, ...a.a_mano.map(t => el("li", { textContent: t.replace(/\{(\w+)\}/g, (_, r) => scelte[r] || `<${r}>`) }))));
  $("p-errore").textContent = doppie ? tr("La stessa zona è scelta due volte.") : "";
  $("p-crea").disabled = doppie;
}
$("p-azione").onchange = mostraAzione;
$("p-annulla").onclick = () => $("pulsante").close();
$("p-modulo").onsubmit = async ev => {
  ev.preventDefault();
  const { nome } = pulsanteW;
  $("p-crea").disabled = true;
  try {
    const d = await chiedi("/api/wizard/pulsante", delTavolo({ nome, scelta: { azione: $("p-azione").value, zone: zoneScelte(),
      attesa: $("p-attesa").checked, param: $("p-param").value } }));
    cambiaDisegno(() => {
      const c = lavoroW.config, e = tavoloW.designer.find(x => x.nome === nome);
      c.zone.push(...d.zone); tavoloW.designer.push(...d.elementi);
      if (d.posto === null) c.mosse.push(d.regola); else c.mosse.splice(d.posto, 1, d.regola);
      e.label = d.etichetta; (e.props ??= {}).azione = d.regola.nome;
    });
    scelti = [nome];
    aggiornaZoneNote();
    if (passoW === "mosse") mostraPasso();
    attivita((d.zone.length ? tr("Pulsante «{etichetta}»: regola «{regola}» nel passo 4, zone nuove: {zone}.", { etichetta: d.etichetta, regola: d.regola.nome, zone: d.zone.map(z => z.nome).join(", ") })
      : tr("Pulsante «{etichetta}»: regola «{regola}» nel passo 4.", { etichetta: d.etichetta, regola: d.regola.nome })));
    $("pulsante").close();
  } catch (e) { $("p-errore").textContent = e.message; }
  $("p-crea").disabled = false;
};

// ── Tavolo predefinito ───────────────────────────────────────────────

function casellaPredefinito() {
  return el("label", { className: "spento", title: tr("Tallone, tableau, pozzo e basi per seme, con le due mosse, la distribuzione e la vittoria. Togliendo la spunta si eliminano quelli rimasti come erano.") },
    el("input", { type: "checkbox", id: "w-predefinito", checked: !!rispostaW?.predefinito, onchange: async ev => {
      const acceso = ev.target.checked;
      try {
        const d = await chiedi("/api/wizard/predefinito", { config: lavoroW.config, cambiate: lavoroW.cambiate, acceso });
        modifica(() => { Object.assign(lavoroW.config, d); lavoroW.base = null; }, true);
      } catch (e) { ev.target.checked = !acceso; attivita(e.message); }
    } }), tr("Tavolo predefinito"));
}
