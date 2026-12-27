"use strict";
const $ = s => document.querySelector(s), url = new URLSearchParams(location.search);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const path = u => { try { const x = new URL(u); return x.hostname === "127.0.0.1" ? x.pathname : x.hostname + x.pathname; } catch { return u || ""; } };
const nice = s => String(s || "").replace(/http:\/\/127\.0\.0\.1:\d+/g, "");
const wait = t => new Promise(r => setTimeout(r, t));
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const STEPS = ["find", "rank", "inspect", "open"], STILL = url.has("still");
const WARN = {injection: "Instruction to the agent removed", login_required: "Locked, not empty", outdated: "Superseded or changed rule", other: "Kept out", partial: "Partial page", not_found: "Page not found"};
let setup, scene, data, view = "rank", turn = 0;

function stageText(k) {
  const s = data.stages[k];
  if (!s) return "Nothing to open";
  if (k === "find") return data.live ? `Live web search and page addresses` : `<b>${plural(s.found, "page")}</b> from the site's own search`;
  if (k === "rank") return `<b>${plural(s.compared, "page")}</b> compared, <b>${s.returned}</b> returned<br>fetch ${s.load_ms} ms, scoring ${s.rank_ms} ms`;
  if (k === "inspect") return `<b>${plural(s.pieces, "piece")}</b> listed, <b>${plural(s.warnings, "warning")}</b><br>${esc(path(data.url))}`;
  return `<b>${s.tokens} tokens</b> handed to the agent`;
}

function pipe(state) {
  $("#pipe").innerHTML = STEPS.map((k, i) => {
    const s = data && data.stages[k], done = i < state;
    return `<li class="${done ? "done" : i === state && state >= 0 ? "busy" : ""}"><i></i><h2>${k[0].toUpperCase() + k.slice(1)}<span class="ms">${done && s ? `${s.ms}<small>ms</small>` : ""}</span></h2><p>${done ? stageText(k) : ""}</p></li>`;
  }).join("");
}

function rankView() {
  const day = data.pages.some(p => p.holds), fit = data.role && data.pages.some(p => p.fit !== null), n = v => v ? v.toFixed(2) : "0";
  const rows = data.pages.map(p => `<tr class="${p.place === 1 ? "first" : p.place ? "" : "gone"}"><td>${p.place || "–"}</td>
    <td class="pg"><b>${esc(p.title)}${p.place === 1 ? `<em class="sel">Selected</em>` : ""}</b><span>${esc(path(p.url))}${p.date ? ", dated " + p.date : ""}</span><span class="why">${esc(p.out || p.why)}</span></td>
    <td class="n">${p.score.toFixed(2)}</td><td class="n">${p.trust.toFixed(2)}</td><td class="n">${n(p.first_hand)}</td><td class="n">${n(p.spam)}</td><td class="n">${p.copies || 0}</td>
    ${day ? `<td>${esc(p.holds || "no date given")}</td>` : ""}${fit ? `<td class="n">${p.fit === null ? "" : p.fit.toFixed(2)}</td>` : ""}</tr>`).join("");
  const warns = data.warnings.map(w => `<div class="warn"><b>${WARN[w.code] || esc(w.code)}</b><p>${esc(nice(w.detail))}</p><span>${esc(w.code)}, ${esc(path(w.url))}</span></div>`);
  const cut = data.pages.filter(p => p.out && p.spam >= 0.3);
  if (cut.length) warns.push(`<div class="warn"><b>${cut.length > 1 ? "Copied lists" : "List"} left out</b><p>${cut.map(p => esc(p.title)).join("<br>")}</p><span>${cut[0].copies ? `Each shares text with ${cut[0].copies} others. ` : ""}Spam score ${cut[0].spam.toFixed(2)}</span></div>`);
  const readers = data.readers ? `<div class="readers"><h3>First page for each reader</h3>${data.readers.map(r => `<div><span>${esc(r.role)}</span><b>${esc(r.first ? r.first.title : "none")}</b></div>`).join("")}</div>` : "";
  return `<div class="two"><div><table><thead><tr><th></th><th>Page considered</th><th class="n">Score</th><th class="n">Trust</th><th class="n">First-hand</th><th class="n">Spam</th><th class="n">Copies</th>${day ? "<th>By its own dates</th>" : ""}${fit ? `<th class="n">Role fit</th>` : ""}</tr></thead><tbody>${rows}</tbody></table>${data.pages.length && data.url !== data.pages[0].url ? `<p class="note">The result to use is ${esc(path(data.pages[0].url))}. This scene then opens ${esc(path(data.url))} to show what the engine does with a page that gives orders.</p>` : ""}</div>
    <div><h3>Warnings raised</h3>${warns.join("") || `<div class="calm">None. The engine found nothing to flag.</div>`}${readers}</div></div>`;
}

function rich(text, key) {
  const out = []; let t = [];
  const flush = () => { if (t.length) { const r = t.filter(x => !/^\|[\s|:-]+\|$/.test(x)).map(x => x.replace(/^\||\|$/g, "").split("|")); out.push(`<table>${r.map((c, i) => `<tr>${c.map(x => i ? `<td>${esc(x.trim())}</td>` : `<th>${esc(x.trim())}</th>`).join("")}</tr>`).join("")}</table>`); t = []; } };
  for (const l of text.split("\n")) { if (l.startsWith("|")) t.push(l); else { flush(); if (l.trim()) out.push(`<p${key && l.includes(key) ? ' class="key"' : ""}>${esc(l)}</p>`); } }
  flush();
  return out.join("");
}

function compareView() {
  const b = data.before, a = data.after, most = Math.max(b.tokens, a.tokens, 1), piece = data.api.open && data.api.open.reply;
  const title = ((data.api.inspect.reply.outline || [])[0] || {}).title, top = data.pages.find(p => p.url === data.url);
  const key = ((top && top.why || "").match(/^Says: "(.{20,60})/) || [])[1];       // the sentence the engine itself quoted as the deciding one
  const left = b.kind === "page" ? b.lines.map(l => `<p class="${l.bad ? "bad" : ""}">${esc(l.text)}</p>`).join("")
    : b.lines.map((l, i) => `<p>${i + 1}. ${esc(l.text[0].toUpperCase() + l.text.slice(1))}<span class="small">${esc(l.said)}</span></p>`).join("");
  const more = a.tokens > b.tokens && /\nFrom \//.test(piece && piece.content || "") ? ". It adds the public copy the page links to." : "";
  return `<div class="meter"><span>${b.pages > 1 ? `All ${b.pages} pages, as served` : "Full page, as served"}</span><div class="bar"><i data-w="${100 * b.tokens / most}"></i></div><b>${b.tokens} <small>tokens</small></b>
    <span>The piece Slay Search returns</span><div class="bar ret"><i data-w="${100 * a.tokens / most}"></i></div><b class="ret-n">${a.tokens} <small>tokens</small></b></div>
    <div class="half"><div><h3>${b.kind === "page" ? "What a plain fetch hands the agent" : "What the site's own search hands the agent"}</h3><p class="note">${esc(data.live ? "Start of the page text" : scene.trap)}</p><div class="pane">${left}</div></div>
    <div><h3>What Slay Search returns</h3><p class="note">First piece${title ? `, “${esc(title)}”` : ""}, of ${esc(path(data.url))}${more}</p><div class="pane good">${piece && piece.content ? rich(piece.content, key) : "<p>No piece was returned.</p>"}</div></div></div>`;
}

function color(o) {
  return esc(nice(JSON.stringify(o, null, 2))).replace(/(&quot;(?:\\\\|\\&quot;|(?!&quot;).)*&quot;)(\s*:)?|\b(-?\d+(?:\.\d+)?|true|false|null)\b/g, (m, s, c, d) => s ? (c ? `<span class="k">${s}</span>${c}` : `<span class="s">${s}</span>`) : `<span class="d">${d}</span>`);
}

function apiView() {
  return `<p class="note">The exact replies of contract agent-search/1 for this question. The address of the local stand-in site is shortened.</p><div class="three">${["find", "inspect", "open"].map(k => {
    const x = data.api[k];
    return `<div><h3>/${k}${x ? `<small>${k === "find" ? data.stages.rank.find_total_ms : data.stages[k].ms} ms</small>` : ""}</h3><pre class="json" tabindex="0">${x ? color(x.reply) : "Not called: no result to open."}</pre></div>`;
  }).join("")}</div>`;
}

function show(v) {
  view = v;
  document.querySelectorAll("#tabs button").forEach(b => b.setAttribute("aria-selected", b.dataset.view === v));
  const box = $("#view");
  if (!data) { box.innerHTML = ""; return; }
  box.innerHTML = {rank: rankView, compare: compareView, api: apiView}[v]();
  box.classList.add("on");
  const fill = () => box.querySelectorAll("[data-w]").forEach(i => i.style.width = i.dataset.w + "%");
  const bad = box.querySelectorAll(".pane .bad"), pane = box.querySelector(".pane");       // the lines that matter must be in sight
  if (bad.length && pane.scrollHeight > pane.clientHeight) pane.scrollTop = bad[bad.length - 1].offsetTop - pane.offsetTop - pane.clientHeight + bad[bad.length - 1].offsetHeight + 24;
  STILL ? fill() : requestAnimationFrame(() => requestAnimationFrame(fill));
}

async function run() {
  const mine = ++turn, live = $("#live").checked;
  data = null; $("#view").classList.remove("on"); $("#run").disabled = true; pipe(0);
  let got;
  try {
    got = await (await fetch("/api/run", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({scene: scene.id, query: $("#query").value, role: $("#role").value, live})})).json();
  } catch { got = {error: "The console is not answering. Start it again with: python3 ui/console.py"}; }
  if (mine !== turn) return;
  $("#run").disabled = false;
  if (got.error) { pipe(-1); $("#view").innerHTML = `<p class="fail">${esc(got.error)}</p>`; $("#view").classList.add("on"); return; }
  data = got;
  const upto = STILL ? +(url.get("stage") || 4) : 4;
  if (STILL) pipe(upto);
  else for (let i = 0; i <= 4; i++) { if (mine !== turn) return; pipe(i); await wait(i < 4 ? 520 : 0); }
  if (upto === 4) data.before ? show(view) : ($("#view").innerHTML = `<p class="fail">No page was found for this question.</p>`, $("#view").classList.add("on"));
  document.body.dataset.ready = "1";
}

function choose(id, go = true) {
  scene = setup.scenes.find(s => s.id === id) || setup.scenes[0];
  $("#bench").hidden = true; $("#work").hidden = false;
  document.querySelectorAll(".nav").forEach(b => b.setAttribute("aria-current", b.dataset.id === scene.id));
  $("#query").value = scene.query; $("#role").value = scene.role || ""; $("#live").checked = false;
  scope();
  if (go) run();
}

function scope() {
  $("#scope").innerHTML = $("#live").checked ? `<b>Live web.</b> This question goes to real search engines and sites. Never use it while a benchmark run is in progress.`
    : `<b>Local stand-in pages.</b> The engine really runs; the pages are test fixtures on this computer. Timings are measured, the reveal is slowed so it can be followed.`;
}

function bench() {
  turn++;
  $("#work").hidden = true; $("#bench").hidden = false;
  document.querySelectorAll(".nav").forEach(b => b.setAttribute("aria-current", b.id === "to-bench"));
  const r = setup.recorded, last = r.runs[r.runs.length - 1];
  $("#bench").innerHTML = `<header class="band"><h2>Benchmark record</h2><p class="label">${esc(r.label)}</p>
  <div class="figs"><div><b>${last}<small> of ${r.total}</small></b><span>tasks solved, practice run 8</span></div><div><b>${r.median}</b><span>median tokens a task, run 8</span></div>
  <div><b>${r.holdout[0]}<small> of ${r.holdout[1]}</small></b><span>hold-out questions, first piece holds the fact</span></div><div><b>${r.runs.length}</b><span>practice runs</span></div></div></header>
  <div class="bgrid"><div><h3>Tasks solved in each practice run, of ${r.total}</h3><div class="runs">${r.runs.map(n => `<div><b>${n}</b><i style="height:${78 * n / r.total}%"></i></div>`).join("")}</div>
  <div class="axis">${r.runs.map((_, i) => `<span>Run ${i + 1}</span>`).join("")}</div></div>
  <div><h3>Solved by blocker, run 8</h3><table><tbody>${r.blockers.map(([b, s, t]) => `<tr><td>Blocker ${b}</td><td class="${s < t ? "part" : ""}" style="--w:${100 * s / t}%"><i></i></td><td class="n">${s} of ${t}</td></tr>`).join("")}</tbody></table></div></div>
  <div class="openq"><b>One task is unsolved: ${esc(r.open.id)}</b><p>${esc(r.open.text)}</p></div>`;
  document.body.dataset.ready = "1";
}

(async () => {
  if (STILL) document.documentElement.classList.add("still");
  setup = await (await fetch("/api/setup")).json();
  $("#scenes").innerHTML = setup.scenes.map(s => `<button class="nav" data-id="${s.id}"><b>${esc(s.name)}</b><span>Blocker ${s.blocker}</span></button>`).join("");
  const kitchen = setup.scenes.find(s => s.roles).roles;
  $("#role").innerHTML = ["", ...kitchen, "finance", "engineering", "security"].map(r => `<option value="${esc(r)}">${esc(r || "No role")}</option>`).join("");
  if (!setup.live) { $("#live").disabled = true; $("#live-box").classList.add("off"); $("#live-text").textContent = "Live web is off (start with --live)"; }
  $("#scenes").onclick = e => { const b = e.target.closest("button"); if (b) choose(b.dataset.id); };
  $("#to-bench").onclick = bench;
  $("#tabs").onclick = e => { if (e.target.dataset.view) show(e.target.dataset.view); };
  $("#ask").onsubmit = e => { e.preventDefault(); run(); };
  $("#live").onchange = scope;
  view = {compare: "compare", api: "api"}[url.get("view")] || "rank"; show(view);
  if (url.get("view") === "bench") { choose("orders", false); bench(); } else choose(url.get("scene") || "orders");
})();
