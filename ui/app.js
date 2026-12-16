// Hearthkeep front end. Plain JavaScript, no build step.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const S = {
  asel: new Set(), boot: null, scan: null, inbox: null, paused: [], filter: "all", query: "", tag: "", draft: null };

const CAT = {
  script: { label: "Script mods", color: "#2F4A3A" },
  cas: { label: "CAS", color: "#B98276" },
  buildbuy: { label: "Build Buy", color: "#8FA584" },
  gameplay: { label: "Gameplay", color: "#6F8B98" },
  poses: { label: "Poses & animations", color: "#C9A24E" },
  overrides: { label: "Overrides & defaults", color: "#A48E76" },
  other: { label: "Unsorted", color: "#CDBBA3" },
  tray: { label: "Tray", color: "#A48E76" },
};
const STATUS = {
  unknown: "Not checked", working: "Working", broken: "Broken",
  updated: "Updated", update_available: "Update available",
};
const TAG_SUGGESTIONS = ["CAS", "Hair", "Clothing", "Makeup", "Accessories", "Furniture", "Build", "Buy",
  "Decor", "Homes", "Lots", "Gameplay", "Careers", "Traits", "Poses", "Overrides", "Script", "Favorites"];

// ------------------------------------------------------------------ basics
async function api(name, body = {}) {
  const r = await fetch(`/api/${name}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Hearthkeep-Token": window.HK_TOKEN },
    body: JSON.stringify(body),
  });
  const data = await r.json();
  if (!r.ok) {
    toast(data.error || "Something went wrong", true);
    throw new Error(data.error || "Something went wrong");
  }
  return data;
}

function toast(msg, bad = false) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false; t.classList.toggle("bad", bad);
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), bad ? 5200 : 3200);
}

function confirmBox(title, html, okLabel = "Go ahead", danger = false, typeWord = "") {
  return new Promise((resolve) => {
    $("#modal-title").textContent = title;
    $("#modal-body").innerHTML = html + (typeWord ? `<input id="modal-word" autocomplete="off" placeholder="Type ${esc(typeWord)} here">` : "");
    const ok = $("#modal-ok");
    ok.textContent = okLabel;
    ok.className = "btn " + (danger ? "danger" : "primary");
    ok.disabled = !!typeWord;
    if (typeWord) $("#modal-word").oninput = (e) => (ok.disabled = e.target.value.trim() !== typeWord);
    $("#modal").hidden = false;
    (typeWord ? $("#modal-word") : ok).focus();
    const done = (v) => { $("#modal").hidden = true; ok.onclick = null; $("#modal-cancel").onclick = null; resolve(v); };
    ok.onclick = () => done(typeWord ? $("#modal-word").value.trim() : true);
    $("#modal-cancel").onclick = () => done(false);
  });
}

async function waitJob(id, onProgress) {
  for (;;) {
    const j = await api("job", { id });
    if (onProgress) onProgress(j);
    if (j.status !== "running") return j;
    await new Promise((r) => setTimeout(r, 500));
  }
}

const fmtSize = (b) => b > 1e9 ? (b / 1e9).toFixed(1) + " GB" : b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB";
const fmtWhen = (t) => t ? new Date(t * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
const fmtDate = (t) => t ? new Date(t * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "";
const fileList = (files, n = 12) => `<ul>${files.slice(0, n).map((f) => `<li>${esc(f)}</li>`).join("")}${files.length > n ? `<li>and ${files.length - n} more</li>` : ""}</ul>`;
const packName = (code) => ((S.boot.packs.all || []).find((p) => p.code === code) || { name: code }).name;

// ------------------------------------------------------------------ look and feel
const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");
function applyLook() {
  const s = S.boot.settings;
  const dark = s.theme === "dark" || (s.theme === "system" && darkQuery.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.body.classList.toggle("large", s.text_size === "large");
  document.body.classList.toggle("calm", !!s.reduce_motion);
  $("#btn-theme").textContent = dark ? "☀ Light mode" : "☾ Dark mode";
  CAT.script.color = dark ? "#577F66" : "#2F4A3A";
}
darkQuery.addEventListener("change", () => S.boot && applyLook());
$("#btn-theme").onclick = async () => {
  const dark = document.documentElement.dataset.theme === "dark";
  await saveSettings({ theme: dark ? "light" : "dark" }, true);
  if (S.scan) renderHome();
};

async function saveSettings(patch, quiet) {
  const r = await api("save_settings", { settings: patch });
  S.boot.settings = r.settings;
  applyLook();
  if (!quiet) toast("Settings saved");
}

// ------------------------------------------------------------------ nav
function go(page) {
  $$("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.page === page));
  $$(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + page));
  closeDrawer();
  if (page === "arrivals") loadInbox();
  if (page === "history") loadHistory();
  if (page === "collection") Promise.all([loadPaused(), loadQuarantine()]).then(renderTable);
  if (page === "troubleshoot") renderTroubleshoot();
  if (page === "settings") fillSettings();
  if (page === "tidy") { loadAsideInfo(); loadImportSuggest(); }
  $("#main").scrollTop = 0;
}
$$("#nav button").forEach((b) => (b.onclick = () => go(b.dataset.page)));

// ------------------------------------------------------------------ scan + home
async function rescan(quiet) {
  if (!quiet) toast("Looking through your Mods folder…");
  S.scan = await api("scan");
  renderAll();
}

function renderAll() {
  renderHome(); renderTable(); renderIssues(); renderUpdates(); fillTagFilter();
  const st = S.scan.stats || {};
  $("#c-checkup").textContent = st.issues || "";
  const watched = S.scan.files.filter((f) => f.status === "update_available").length;
  $("#c-updates").textContent = (watched + (st.patch_checks ? 1 : 0)) || "";
  const v = S.scan.patch.version;
  $("#game-version").textContent = v ? `Game version ${v}` : "Game version not found";
}

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Burning the midnight oil" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

function patchBanner(target) {
  const p = S.scan.patch;
  const n = (S.scan.stats || {}).patch_checks || 0;
  if (!p.patched_at || !n) { target.innerHTML = ""; return; }
  target.innerHTML = `
    <div class="banner">
      <div class="moon">☾</div>
      <p><b>The game updated to ${esc(p.version)}.</b> ${n} script mod${n > 1 ? "s were" : " was"} last changed before the patch and may not work yet. Check the creators' pages or the EA broken mods list before playing.</p>
      <div class="actions">
        <button class="btn ghost small" data-act="pause-scripts">Pause script mods</button>
        <button class="btn ghost small" data-act="view-flagged">See which ones</button>
        <button class="btn link small" data-act="ack">I've checked</button>
      </div>
    </div>`;
  target.querySelector('[data-act="pause-scripts"]').onclick = pauseScripts;
  target.querySelector('[data-act="view-flagged"]').onclick = () => { S.filter = "flag"; syncSeg(); go("collection"); };
  target.querySelector('[data-act="ack"]').onclick = async () => { await api("ack_patch"); rescan(true); };
}

// ------------------------------------------------------------------ quick backup (Home)
const ago = (t) => {
  const s = Date.now() / 1000 - t;
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} minutes ago`;
  if (s < 86400 * 1.5) return `${Math.round(s / 3600)} hour${Math.round(s / 3600) === 1 ? "" : "s"} ago`;
  return `${Math.round(s / 86400)} days ago`;
};
let backupRunning = false;
async function renderBackupCard() {
  if (backupRunning || !S.scan?.exists) { if (!S.scan?.exists) $("#backup-card").innerHTML = ""; return; }
  const b = await api("quick_backup_status");
  const last = b.last || {};
  const modsBytes = S.scan.files.reduce((t, f) => t + (f.size || 0), 0);
  const due = !last.time || b.changed_since;
  let text;
  if (!last.time) text = `<b>Back up your Mods folder before you play.</b> The first backup copies everything (about ${fmtSize(modsBytes)}) to <span class="path">${esc(b.folder)}</span>. After that, only new and changed mods are copied, so it takes seconds.`;
  else if (b.changed_since) text = `<b>Your mods changed since the last backup</b> (${ago(last.time)}). Back up now so you can get back to a working folder if something breaks.`;
  else text = `<b>Backed up ${ago(last.time)}.</b> Nothing has changed since, so you're covered.`;
  const warn = b.in_onedrive ? `<p class="small warn-text">This backup folder is inside OneDrive, so every backup is uploaded to the cloud. Choose a folder outside OneDrive in Settings.</p>` : "";
  $("#backup-card").innerHTML = `<div class="banner ${due ? "" : "calm"}" id="bk-banner"><div class="moon">⛉</div>
    <div class="grow"><p>${text}</p>${warn}<div class="bk-progress" hidden><div class="bar"><span></span></div><span class="small muted" id="bk-msg"></span></div></div>
    <div class="actions">
      <button class="btn ${due ? "primary" : "ghost"} small" id="bk-go">Back up now</button>
      ${last.time ? `<button class="btn link small" id="bk-open">Open backup folder</button>` : ""}
    </div></div>`;
  $("#bk-go").onclick = runQuickBackup;
  if ($("#bk-open")) $("#bk-open").onclick = () => api("reveal", { path: b.folder });
}
async function runQuickBackup() {
  backupRunning = true;
  const go = $("#bk-go"); go.disabled = true; go.textContent = "Backing up…";
  const prog = $("#bk-banner .bk-progress"); prog.hidden = false;
  try {
    const { job } = await api("quick_backup");
    const j = await waitJob(job, (x) => {
      $("#bk-banner .bar span").style.width = `${x.progress || 0}%`;
      $("#bk-msg").textContent = x.message || "";
    });
    const r = j.result || {};
    if (j.status !== "done" || !r.ok) toast(r.error || j.error || "The backup didn't finish.", true);
    else toast(r.copied ? `Backed up: ${r.copied} file${r.copied > 1 ? "s" : ""} copied (${fmtSize(r.copied_bytes)})${r.removed ? `, ${r.removed} removed mod${r.removed > 1 ? "s" : ""} kept aside` : ""}.` : "Backed up. Nothing had changed.");
  } finally { backupRunning = false; renderBackupCard(); }
}

function renderHome() {
  renderBackupCard();
  const sc = S.scan;
  $("#greeting").textContent = greeting();
  $("#no-mods-banner").innerHTML = sc.exists ? "" : `
    <div class="banner alert"><div class="moon">✚</div>
      <p><b>No Mods folder yet.</b> Hearthkeep looked in <span class="path">${esc(sc.mods_dir)}</span>. It can create one for you with the right settings file, or you can point it somewhere else in Settings.</p>
      <div class="actions"><button class="btn primary small" id="home-create">Create Mods folder</button></div></div>`;
  if (!sc.exists) $("#home-create").onclick = createModsFolder;
  if (!sc.exists) {
    $("#home-lede").textContent = "Let's get your Mods folder set up.";
  } else {
    const st = sc.stats;
    const mood = st.issues ? `${st.issues} thing${st.issues > 1 ? "s" : ""} could use a look.` : "Everything is tidy.";
    $("#home-lede").textContent = `${st.packages} packages and ${st.scripts} script mods, ${fmtSize(st.total_size)} in all. ${mood}`;
  }
  patchBanner($("#patch-banner"));
  const loose = (sc.stats || {}).loose || 0;
  $("#tidy-banner").innerHTML = sc.exists && loose >= 10 ? `
    <div class="banner calm"><div class="moon">✧</div>
      <p><b>${loose} mods are sitting loose in your Mods folder.</b> Hearthkeep can sort them, and your other folders, into a tidy layout. You'll see every move before anything happens.</p>
      <div class="actions"><button class="btn primary small" id="home-tidy">Tidy up</button></div></div>` : "";
  if ($("#home-tidy")) $("#home-tidy").onclick = () => { go("tidy"); $("#org-plan").click(); };
  $("#shelf-wrap").hidden = !S.boot.settings.show_shelf;

  // Each category is a little row of books; more files, more (and taller) books.
  const groups = {};
  for (const f of sc.files) {
    const k = f.kind === "script" ? "script" : f.kind === "package" ? (f.category || "other") : null;
    if (k) groups[k] = (groups[k] || 0) + 1;
  }
  const order = ["script", "gameplay", "cas", "buildbuy", "poses", "overrides", "other"].filter((k) => groups[k]);
  const max = Math.max(1, ...Object.values(groups));
  const total = Object.values(groups).reduce((a, b) => a + b, 0);
  const shelf = $("#shelf");
  if (!total) {
    shelf.innerHTML = `<div class="shelf-empty">An empty shelf, waiting for its first mods</div>`;
  } else {
    let seed = 7;
    const rnd = () => ((seed = (seed * 9301 + 49297) % 233280) / 233280);
    shelf.innerHTML = order.map((k, ci) => {
      const n = groups[k];
      const cap = order.length > 5 ? 6 : 9;
      const books = Math.min(cap, Math.max(1, Math.ceil(Math.sqrt(n) * 1.6)));
      const base = 52 + Math.round((n / max) * 30);
      let html = `<div class="cluster" title="${esc(CAT[k].label)}: ${n}">`;
      for (let b = 0; b < books; b++) {
        const h = Math.min(98, base + Math.round((rnd() - 0.5) * 22));
        const w = 20 + Math.round(rnd() * 14);
        const shade = (rnd() - 0.5) * 0.22;
        const lean = ci === order.length - 1 && b === books - 1 && books > 1 ? " lean" : "";
        html += `<button class="spine${lean}" data-k="${k}" aria-label="${esc(CAT[k].label)}, ${n} files"
          style="height:${h}%;width:${w}px;background:${CAT[k].color};filter:brightness(${1 + shade})"></button>`;
      }
      return html + "</div>";
    }).join("");
    $$(".spine", shelf).forEach((s) => (s.onclick = () => {
      S.filter = s.dataset.k === "script" ? "script" : "package";
      S.query = s.dataset.k === "script" ? "" : CAT[s.dataset.k].label.split(" ")[0];
      $("#search").value = S.query; syncSeg(); go("collection");
    }));
  }
  $("#shelf-total").textContent = total ? `${total} files` : "";
  $("#shelf-legend").innerHTML = order.map((k) => `<span><i style="background:${CAT[k].color}"></i>${esc(CAT[k].label)} ${groups[k]}</span>`).join("");

  const top = sc.issues.filter((i) => i.severity !== "low").slice(0, 5);
  $("#home-issues").innerHTML = top.length
    ? top.map((i) => `<li><span class="dot ${i.severity}"></span><span><b>${esc(i.title)}</b><br><span class="muted small">${i.files.length ? i.files.length + " file" + (i.files.length > 1 ? "s" : "") : esc(i.detail)}</span></span></li>`).join("") +
      `<li><button class="btn link" onclick="go('checkup')">Open Checkup</button></li>`
    : `<li><span class="dot ok"></span><span>Nothing urgent. Your folder is in good shape.</span></li>`;

  const libs = sc.libraries.filter((l) => l.installed || l.needed_by.length || l.kind === "safety");
  $("#home-libs").innerHTML = libs.map((l) => {
    let state;
    if (!l.installed && l.needed_by.length) state = `<span class="state bad-text">Missing, needed by ${l.needed_by.length}</span>`;
    else if (!l.installed) state = `<span class="state warn-text">Recommended</span>`;
    else if (l.outdated_after_patch) state = `<span class="state warn-text">Older than the patch</span>`;
    else state = `<span class="state ok-text">Installed</span>`;
    return `<li><span>${esc(l.name)}</span>${state}</li>`;
  }).join("") || `<li class="muted">No helper mods found yet.</li>`;
}

async function createModsFolder() {
  const ok = await confirmBox("Create your Mods folder?", `Hearthkeep will make <span class="path">${esc(S.boot.paths.mods)}</span> with a standard Resource.cfg, a Script Mods folder, and a Tray folder. Remember to turn on mods in the game under Options, Game Options, Other.`, "Create Mods folder");
  if (!ok) return;
  const r = await api("create_mods");
  toast(r.created.length ? "Mods folder created" : "Your Mods folder was already there");
  S.boot = await api("bootstrap");
  rescan(true);
  if ($("#page-troubleshoot").classList.contains("active")) renderTroubleshoot();
}

// ------------------------------------------------------------------ arrivals
async function loadInbox() {
  if (!S.inbox) $("#arrivals-list").innerHTML = `<p class="muted">Checking your downloads…</p>`;
  S.inbox = await api("inbox");
  renderInbox();
  await placeAwaitedHelpers(S.inbox.items);
  if (S.boot.settings.auto_sort) {
    const ready = S.inbox.items.filter((i) => i.status === "ready").map((i) => i.id);
    if (ready.length) await placeIds(ready, false, true);
  }
}

const shortFolder = (p) => p.split(/[\\/]/).filter(Boolean).pop();

function renderArrivalsBar() {
  const bar = $("#arrivals-bar"), items = S.inbox?.items || [];
  if (!items.length) { bar.hidden = true; return; }
  bar.hidden = false;
  const picked = items.filter((i) => S.asel.has(i.id));
  const ready = picked.filter((i) => i.status === "ready");
  const n = picked.length;
  bar.innerHTML = n ? `<span><b>${n}</b> selected</span>
      <button class="btn primary small" id="ab-place" ${ready.length ? "" : "disabled"}>Place ${ready.length === n ? "" : `${ready.length} ready `}selected</button>
      <button class="btn ghost small" id="ab-aside">Set aside selected</button>
      <button class="btn link small" id="ab-clear">Clear</button>
      ${n < items.length ? `<button class="btn link small" id="ab-all">Select all ${items.length}</button>` : ""}`
    : `<span class="muted">Tick downloads to place or set aside several at once.</span>
      <button class="btn link small" id="ab-all">Select all ${items.length}</button>`;
  if ($("#ab-all")) $("#ab-all").onclick = () => { items.forEach((i) => S.asel.add(i.id)); renderInbox(); };
  if (!n) return;
  $("#ab-clear").onclick = () => { S.asel.clear(); renderInbox(); };
  $("#ab-place").onclick = async () => {
    const skip = n - ready.length;
    if (skip) toast(`${skip} selected download${skip > 1 ? "s aren't" : " isn't"} ready, so ${skip > 1 ? "they stay" : "it stays"} in Arrivals for you to look at.`);
    await placeIds(ready.map((i) => i.id));
    ready.forEach((i) => S.asel.delete(i.id));
  };
  $("#ab-aside").onclick = async () => {
    const ok = await confirmBox(`Set aside ${n} download${n > 1 ? "s" : ""}?`, `They move to <span class="path">Hearthkeep/Set Aside</span>. Nothing is deleted, and you can undo it in History.${fileList(picked.map((i) => i.title))}`, "Set aside");
    if (!ok) return;
    const r = await api("reject", { ids: picked.map((i) => i.id) });
    toast(`Set aside ${n} download${n > 1 ? "s" : ""}`);
    S.asel.clear(); loadInbox();
  };
}

function renderInbox() {
  const box = S.inbox;
  $("#inbox-paths").innerHTML = box.folders.map((f) => `<span class="path">${esc(f.path)}</span>`).join(" and ");
  const ready = box.items.filter((i) => i.status === "ready");
  $("#c-arrivals").textContent = ready.length || "";
  $("#btn-place-all").disabled = !ready.length;
  if (!box.folders.some((f) => f.exists)) {
    $("#arrivals-list").innerHTML = `<div class="empty"><h3>That downloads folder doesn't exist</h3><p>Pick a different one in Settings.</p><button class="btn ghost" onclick="go('settings')">Open Settings</button></div>`;
    return;
  }
  if (!box.items.length) {
    $("#arrivals-list").innerHTML = `<div class="empty"><h3>Nothing new to sort</h3><p>Download a mod or some CC and it shows up here, ready to place.</p></div>`;
    return;
  }
  const many = box.folders.length > 1;
  $("#arrivals-list").innerHTML = box.items.map((it, idx) => {
    const cat = it.category || it.kind || "other";
    const label = it.status === "blocked" ? "Not safe to install" : it.status === "manual" ? "Needs unzipping" : (CAT[cat] || { label: cat }).label;
    const tags = [
      `<span class="tag ${it.status === "blocked" ? "" : esc(cat)}">${esc(label)}</span>`,
      it.is_update ? `<span class="tag update">Replaces an older version</span>` : "",
      it.status === "installed" ? `<span class="tag installed">Already installed</span>` : "",
      `<span class="tag">${fmtSize(it.size)}</span>`,
      many ? `<span class="tag">from ${esc(shortFolder(it.folder))}</span>` : "",
    ].join("");
    const dests = it.placements.filter((p) => !p.same).map((p) => `<div>→ <b>${esc(p.rel)}</b>${p.replaces ? " (old copy set aside)" : ""}</div>`).join("");
    const warns = [...(it.warnings || [])].map((w) => `<div class="warn-line">${esc(w)}</div>`);
    for (const n of it.needs || []) warns.push(`<div class="warn-line">Needs <b>${esc(n.name)}</b>, which isn't installed. <button class="btn link" data-url="${esc(n.url)}">Get it from the official page</button></div>`);
    let btns = "";
    if (it.status === "ready") btns = `<button class="btn primary small" data-place="${idx}">Place</button>`;
    else if (it.status === "held") btns = `<button class="btn ghost small" data-force="${idx}">Place anyway</button>`;
    btns += ` <button class="btn ghost small" data-aside="${idx}">${it.status === "installed" ? "Clear from downloads" : "Set aside"}</button>`;
    return `<article class="arrival ${esc(it.status)} ${S.asel.has(it.id) ? "picked" : ""}">
      <div class="a-head"><input type="checkbox" class="a-pick" data-asel="${idx}" aria-label="Select ${esc(it.title)}" ${S.asel.has(it.id) ? "checked" : ""}>
        <div><h3>${esc(it.title)}</h3><div class="tags">${tags}</div></div></div>
      <div class="btns">${btns}</div>
      ${dests ? `<div class="dest">${dests}</div>` : ""}
      ${warns.length ? `<div class="warns">${warns.join("")}</div>` : ""}
    </article>`;
  }).join("");
  const item = (i) => box.items[+i];
  // keep only selections that are still in the list
  const live = new Set(box.items.map((i) => i.id));
  [...S.asel].forEach((id) => { if (!live.has(id)) S.asel.delete(id); });
  $$("[data-asel]").forEach((c) => (c.onchange = () => {
    const id = item(c.dataset.asel).id;
    c.checked ? S.asel.add(id) : S.asel.delete(id);
    c.closest(".arrival").classList.toggle("picked", c.checked);
    renderArrivalsBar();
  }));
  renderArrivalsBar();
  $$("[data-place]").forEach((b) => (b.onclick = () => placeIds([item(b.dataset.place).id])));
  $$("[data-force]").forEach((b) => (b.onclick = async () => {
    const ok = await confirmBox("Place this download anyway?", "Hearthkeep flagged something unusual about it. Only continue if you trust where it came from.", "Place anyway", true);
    if (ok) placeIds([item(b.dataset.force).id], true);
  }));
  $$("[data-aside]").forEach((b) => (b.onclick = async () => {
    const ok = await confirmBox("Set this download aside?", `It moves to <span class="path">Hearthkeep/Set Aside</span>. Nothing is deleted.`, "Set aside");
    if (ok) { await api("reject", { ids: [item(b.dataset.aside).id] }); toast("Set aside"); loadInbox(); }
  }));
  $$("#arrivals-list [data-url]").forEach((b) => (b.onclick = () => api("open_url", { url: b.dataset.url })));
}

async function placeIds(ids, force = false, auto = false) {
  const res = await api("place", { ids, force });
  const n = res.placed.length;
  toast(n ? `Placed ${n} download${n > 1 ? "s" : ""}${auto ? " automatically" : ""}` : "Nothing was placed");
  await loadInbox();
  rescan(true);
}

// Helper mods the player pressed Update on: place them as soon as the download lands.
let placingHelpers = false;
async function placeAwaitedHelpers(items) {
  const libs = (S.scan?.libraries || []).filter((l) => l.waiting_since);
  if (!libs.length || placingHelpers) return;
  const waiting = libs.map((l) => l.id);
  const hits = items.filter((i) => (i.helpers || []).some((h) => waiting.includes(h)));
  if (!hits.length) return;
  placingHelpers = true;
  try {
    const ready = hits.filter((i) => i.status === "ready");
    const held = hits.filter((i) => i.status !== "ready");
    if (ready.length) {
      await api("place", { ids: ready.map((i) => i.id) });
      const done = [...new Set(ready.flatMap((i) => i.helpers).filter((h) => waiting.includes(h)))];
      await api("helper_done", { libs: done });
      const names = done.map((id) => libs.find((l) => l.id === id)?.name || id).join(" and ");
      toast(`${names} updated. The old version is in Set Aside.`);
      S.inbox = await api("inbox"); renderInbox(); await rescan(true);
    }
    if (held.length) toast(`${held.map((i) => i.title).join(", ")} arrived, but Hearthkeep wants you to look at it first. Open Arrivals.`, true);
  } finally { placingHelpers = false; }
}

$("#btn-place-all").onclick = async () => {
  const ready = S.inbox.items.filter((i) => i.status === "ready");
  const ok = await confirmBox(`Place ${ready.length} download${ready.length > 1 ? "s" : ""}?`, `Each goes to the folder shown on its card.${fileList(ready.map((r) => r.title), 8)}`, "Place all");
  if (ok) placeIds(ready.map((r) => r.id));
};
$("#btn-refresh-inbox").onclick = loadInbox;

// ------------------------------------------------------------------ collection
async function loadPaused() {
  const r = await api("paused");
  S.paused = r.items;
}
async function loadQuarantine() {
  const r = await api("paused", { area: "quarantine" });
  S.quarantine = r.items;
}
const HOLD = {
  paused: { list: () => S.paused, load: loadPaused, empty: "No paused mods.", back: "Turn back on",
    foot: "Paused mods live in Documents/Hearthkeep/Paused Mods, outside the game's reach." },
  quarantine: { list: () => S.quarantine || [], load: loadQuarantine, empty: "Nothing in Quarantine. Select mods anywhere in Collection and choose Quarantine to switch them off for testing.",
    back: "Bring back", foot: "Quarantined mods live in Documents/Hearthkeep/Quarantine, outside the game's reach." },
};
async function bringBack(area, ids) {
  const r = await api("resume", { ids, area });
  toast(`Brought back ${r.count} file${r.count !== 1 ? "s" : ""}`);
  S.sel.clear(); await HOLD[area].load(); rescan(true);
}

function syncSeg() {
  $$("#kind-filter button").forEach((b) => b.classList.toggle("on", b.dataset.k === S.filter));
  $("#new-range").hidden = S.filter !== "new";
}
$("#new-range").onchange = () => renderTable();
$$("#kind-filter button").forEach((b) => (b.onclick = async () => {
  S.filter = b.dataset.k; S.sel.clear(); syncSeg();
  if (S.filter === "quarantine") await loadQuarantine();
  renderTable();
}));
$("#search").oninput = (e) => { S.query = e.target.value; renderTable(); };
$("#tag-filter").onchange = (e) => { S.tag = e.target.value; renderTable(); };

const allTags = (f) => [...(f.auto_tags || []), ...(f.tags || [])];
function fillTagFilter() {
  const tags = new Set();
  S.scan.files.forEach((f) => allTags(f).forEach((t) => tags.add(t)));
  const sel = $("#tag-filter");
  sel.innerHTML = `<option value="">Any tag</option>` + [...tags].sort().map((t) => `<option ${t === S.tag ? "selected" : ""}>${esc(t)}</option>`).join("");
}

const isFlagged = (f) => !f.keep && (f.patch_check || ["broken", "update_available"].includes(f.status) || f.unmet_packs?.length || f.unmet_mods?.length ||
  (f.needs || []).some((lid) => !(S.scan.libraries.find((l) => l.id === lid) || {}).installed));

function thumb(f) {
  return f.picture ? `<img class="thumb" src="/pictures/${encodeURIComponent(f.picture)}" alt="">`
    : `<span class="thumb blank">${f.kind === "script" ? "⚙" : "❦"}</span>`;
}

const SUB_LABEL = { hair: "Hair", clothing: "Clothing", shoes: "Shoes", accessories: "Accessories", makeup: "Makeup", skin: "Skin & body", sliders: "Sliders & presets", other: "CAS" };
const typeLabel = (f) => f.kind === "script" ? "Script" : f.category === "cas" && f.sub ? SUB_LABEL[f.sub] || "CAS" : (CAT[f.category] || CAT.other).label;
S.sel = new Set();
S.visible = [];

function filteredFiles() {
  const q = S.query.trim().toLowerCase();
  let files = S.scan.files.filter((f) => f.kind === "package" || f.kind === "script");
  if (S.filter === "script") files = files.filter((f) => f.kind === "script");
  if (S.filter === "package") files = files.filter((f) => f.kind === "package");
  if (S.filter === "flag") files = files.filter(isFlagged);
  if (S.filter === "new") {
    const since = Date.now() / 1000 - (+$("#new-range").value || 7) * 86400;
    files = files.filter((f) => (f.added || f.mtime) >= since).sort((a, b) => (b.added || 0) - (a.added || 0));
  }
  if (S.tag) files = files.filter((f) => allTags(f).includes(S.tag));
  if (q) files = files.filter((f) => `${f.id} ${f.creator} ${typeLabel(f)} ${allTags(f).join(" ")}`.toLowerCase().includes(q));
  return files;
}

function renderTable() {
  if (!S.scan) return;
  const q = S.query.trim().toLowerCase();
  const t = $("#mod-table");
  if (HOLD[S.filter]) {
    const area = S.filter, h = HOLD[area];
    const rows = h.list().filter((p) => !q || p.id.toLowerCase().includes(q));
    S.visible = rows.map((p) => p.id);
    const intro = area === "quarantine" && h.list().length ? `<caption class="hold-intro">
      <p>Testing which mod causes a problem? <b>Bring back half</b>, then play. If the problem comes back, it's in that half: quarantine half of those again. If not, it's in the half still here. Repeat until one is left.</p>
      <div class="row"><button class="btn primary small" id="q-half">Bring back half (${Math.ceil(h.list().length / 2)})</button>
      <button class="btn ghost small" id="q-all">Bring back all ${h.list().length}</button></div></caption>` : "";
    t.innerHTML = `${intro}<thead><tr><th class="ck"><input type="checkbox" id="sel-all" aria-label="Select all"></th><th>${area === "quarantine" ? "Quarantined file" : "Paused file"}</th><th>Type</th><th class="num">Size</th><th></th></tr></thead><tbody>${rows.map((p) => `
      <tr data-pid="${esc(p.id)}"><td class="ck"><input type="checkbox" data-sel="${esc(p.id)}" ${S.sel.has(p.id) ? "checked" : ""}></td><td><div class="name">${esc(p.name)}</div><div class="sub">${esc(p.id)}</div></td>
      <td>${p.kind === "script" ? "Script" : "Package"}</td><td class="num">${fmtSize(p.size)}</td>
      <td class="num"><button class="btn ghost small" data-resume="${esc(p.id)}">${h.back}</button></td></tr>`).join("") ||
      `<tr><td colspan="5" class="muted">${h.empty}</td></tr>`}</tbody>`;
    $$("[data-resume]").forEach((b) => (b.onclick = (e) => { e.stopPropagation(); bringBack(area, [b.dataset.resume]); }));
    if ($("#q-half")) $("#q-half").onclick = () => bringBack(area, h.list().slice(0, Math.ceil(h.list().length / 2)).map((p) => p.id));
    if ($("#q-all")) $("#q-all").onclick = () => bringBack(area, h.list().map((p) => p.id));
    $("#table-foot").textContent = h.foot;
    wireSelection();
    return;
  }
  const files = filteredFiles();
  const shown = files.slice(0, 400);
  S.visible = files.map((f) => f.id);
  t.innerHTML = `<thead><tr><th class="ck"><input type="checkbox" id="sel-all" aria-label="Select all"></th><th>Name</th><th>Type</th><th>Status</th><th>${S.filter === "new" ? "Added" : "Changed"}</th><th class="num">Size</th></tr></thead><tbody>${shown.map((f) => {
    const st = f.patch_check && f.status === "unknown" ? `<span class="pill check">Check after patch</span>` : `<span class="pill ${esc(f.status)}">${esc(STATUS[f.status] || f.status)}</span>`;
    const chips = [
      f.keep ? `<span class="chip kept">Kept</span>` : "",
      ...(f.tags || []).map((x) => `<span class="chip">${esc(x)}</span>`),
      ...(f.unmet_packs || []).map((c) => `<span class="chip need">Needs ${esc(packName(c))}</span>`),
      ...(f.unmet_mods || []).map((m) => `<span class="chip need">Needs ${esc(m)}</span>`),
    ].join("");
    return `<tr data-id="${esc(f.id)}" class="${S.sel.has(f.id) ? "picked" : ""}"><td class="ck"><input type="checkbox" data-sel="${esc(f.id)}" ${S.sel.has(f.id) ? "checked" : ""} aria-label="Select ${esc(f.name)}"></td><td><div class="namecell">${thumb(f)}<div><div class="name">${esc(f.name)}</div><div class="sub">${esc(f.id.split("/").slice(0, -1).join("/") || "Mods")}${f.creator ? ", by " + esc(f.creator) : ""}</div>${chips ? `<div class="chips">${chips}</div>` : ""}</div></div></td>
      <td>${esc(typeLabel(f))}</td><td>${st}</td><td class="num">${S.filter === "new" ? fmtWhen(f.added || f.mtime) : fmtDate(f.mtime)}</td><td class="num">${fmtSize(f.size)}</td></tr>`;
  }).join("") || `<tr><td colspan="6" class="muted">Nothing matches.</td></tr>`}</tbody>`;
  $("#table-foot").textContent = files.length > shown.length ? `Showing ${shown.length} of ${files.length}. Search to narrow it down, or use Select all ${files.length} below.` : `${files.length} file${files.length === 1 ? "" : "s"}`;
  $$("tbody tr[data-id]", t).forEach((r) => (r.onclick = (e) => {
    if (e.target.closest("input")) return;
    if (e.shiftKey || e.ctrlKey || e.metaKey || S.sel.size) { toggleSel(r.dataset.id); return; }
    openDrawer(r.dataset.id);
  }));
  wireSelection();
}

function toggleSel(id, on) {
  const want = on === undefined ? !S.sel.has(id) : on;
  want ? S.sel.add(id) : S.sel.delete(id);
  const box = $(`[data-sel="${CSS.escape(id)}"]`);
  if (box) { box.checked = want; box.closest("tr").classList.toggle("picked", want); }
  drawBulkBar();
}

function wireSelection() {
  $$("[data-sel]").forEach((c) => (c.onchange = () => toggleSel(c.dataset.sel, c.checked)));
  const all = $("#sel-all");
  if (all) {
    const vis = $$("[data-sel]").map((c) => c.dataset.sel);
    all.checked = vis.length && vis.every((id) => S.sel.has(id));
    all.onchange = () => { vis.forEach((id) => toggleSel(id, all.checked)); };
  }
  drawBulkBar();
}

function drawBulkBar() {
  const bar = $("#bulk-bar");
  const n = S.sel.size;
  bar.hidden = !n;
  if (!n) return;
  const hold = HOLD[S.filter] ? S.filter : "";
  const more = S.visible.length > n && S.visible.length > $$("[data-sel]").length;
  bar.innerHTML = `
    <span class="bulk-count"><b>${n}</b> selected${more ? ` <button class="btn link small" id="b-all">Select all ${S.visible.length}</button>` : ""}</span>
    ${hold ? `<button class="btn primary small" id="b-resume">${HOLD[hold].back}</button>` : `
    <select id="b-status" aria-label="Mark as"><option value="">Mark as…</option>${Object.entries(STATUS).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
    <button class="btn ghost small" id="b-tags">Tags…</button>
    <button class="btn ghost small" id="b-needs">Needs…</button>
    <button class="btn ghost small" id="b-move">Move to…</button>
    <button class="btn ghost small" id="b-keep">Keep</button>
    <button class="btn ghost small" id="b-pause">Pause</button>
    <button class="btn ghost small" id="b-quarantine">Quarantine</button>
    <button class="btn ghost small danger-text" id="b-delete">Delete</button>`}
    <button class="btn link small" id="b-clear">Clear</button>`;
  const ids = () => [...S.sel];
  if ($("#b-all")) $("#b-all").onclick = () => { S.visible.forEach((id) => S.sel.add(id)); renderTable(); };
  $("#b-clear").onclick = () => { S.sel.clear(); renderTable(); };
  if (hold) {
    $("#b-resume").onclick = () => bringBack(hold, ids());
    return;
  }
  $("#b-quarantine").onclick = () => quarantine(ids());
  $("#b-status").onchange = async (e) => {
    const v = e.target.value; if (!v) return;
    await api("bulk_mod", { ids: ids(), status: v });
    toast(`Marked ${n} as ${STATUS[v]}`); S.sel.clear(); rescan(true);
  };
  $("#b-keep").onclick = async () => {
    const ok = await confirmBox(`Keep ${n} mod${n > 1 ? "s" : ""}?`, "Kept mods are left out of Checkup, the Flagged filter and the broken mods scan, so you stop seeing warnings you've already checked. You can un-keep them any time.", "Keep");
    if (!ok) return;
    await api("bulk_mod", { ids: ids(), keep: true }); toast(`Kept ${n}`); S.sel.clear(); rescan(true);
  };
  $("#b-delete").onclick = async () => {
    const ok = await confirmBox(`Delete ${n} mod${n > 1 ? "s" : ""}?`, `They move to <span class="path">Hearthkeep/Set Aside</span>, out of the game's reach. Script mods take the files that came with them. One Undo in History puts them all back. They're only gone for good when you empty Set Aside in Tidy Up.`, "Delete", true);
    if (!ok) return;
    const r = await api("remove", { ids: ids() }); toast(`Deleted ${r.count} file${r.count !== 1 ? "s" : ""}. Undo it in History.`); S.sel.clear(); rescan(true);
  };
  $("#b-pause").onclick = async () => {
    const ok = await confirmBox(`Pause ${n} mod${n > 1 ? "s" : ""}?`, `They move to <span class="path">Hearthkeep/Paused Mods</span> so the game skips them. Script mods take the files that came with them.`, "Pause");
    if (!ok) return;
    const r = await api("pause", { ids: ids() }); toast(`Paused ${r.count} files`); S.sel.clear(); rescan(true);
  };
  $("#b-tags").onclick = () => bulkTags(ids());
  $("#b-needs").onclick = () => bulkNeeds(ids());
  $("#b-move").onclick = () => moveDialog(ids());
}

async function quarantine(idList, after) {
  const n = idList.length;
  const ok = await confirmBox(`Quarantine ${n} mod${n > 1 ? "s" : ""}?`, `They're switched off and listed under <b>Collection, Quarantine</b>, separate from Paused, so you can test whether they cause a problem. Bring them back all at once, or half at a time to narrow it down. Script mods take the files that came with them.`, "Quarantine");
  if (!ok) return;
  const r = await api("pause", { ids: idList, area: "quarantine" });
  toast(`Quarantined ${r.count} file${r.count !== 1 ? "s" : ""}`); S.sel.clear();
  if (after) after();
  rescan(true);
}

function formBox(title, html, okLabel) {
  // A small dialog with inputs; resolves with the dialog element (to read values) or null.
  return new Promise((resolve) => {
    $("#modal-title").textContent = title;
    $("#modal-body").innerHTML = html;
    const ok = $("#modal-ok"); ok.textContent = okLabel; ok.className = "btn primary"; ok.disabled = false;
    $("#modal").hidden = false;
    const first = $("#modal-body input, #modal-body select"); if (first) first.focus();
    const done = (v) => { $("#modal").hidden = true; ok.onclick = null; resolve(v); };
    ok.onclick = () => done($("#modal-body"));
    $("#modal-cancel").onclick = () => done(null);
  });
}

async function bulkTags(ids) {
  const existing = new Set(); S.scan.files.forEach((f) => (f.tags || []).forEach((t) => existing.add(t)));
  const opts = [...new Set([...TAG_SUGGESTIONS, ...existing])].map((t) => `<option value="${esc(t)}">`).join("");
  const box = await formBox(`Tags for ${ids.length} mod${ids.length > 1 ? "s" : ""}`, `
    <label class="field">Add tags <small>(separate with commas)</small><input id="f-add" list="dl-tags" placeholder="e.g. Favorites, Hair"></label>
    <label class="field">Remove tags<input id="f-rm" list="dl-tags" placeholder="e.g. Old"></label>
    <datalist id="dl-tags">${opts}</datalist>`, "Save tags");
  if (!box) return;
  const split = (v) => v.split(",").map((x) => x.trim()).filter(Boolean);
  await api("bulk_mod", { ids, add_tags: split($("#f-add", box).value), remove_tags: split($("#f-rm", box).value) });
  toast("Tags updated"); S.sel.clear(); rescan(true);
}

async function bulkNeeds(ids) {
  const packOptions = (S.boot.packs.all || []).map((p) => `<option value="${esc(p.name)} (${p.code})">`).join("");
  const box = await formBox(`What ${ids.length} mod${ids.length > 1 ? "s" : ""} need`, `
    <label class="field">Needs a pack<input id="f-pack" list="dl-bpacks" placeholder="Start typing a pack name"></label>
    <datalist id="dl-bpacks">${packOptions}</datalist>
    <label class="field">Needs a mod<input id="f-mod" placeholder="e.g. XML Injector"></label>`, "Add");
  if (!box) return;
  const v = $("#f-pack", box).value.trim();
  const m = v.match(/\(([A-Z]{2}\d{2})\)$/);
  const byName = (S.boot.packs.all || []).find((p) => p.name.toLowerCase() === v.toLowerCase());
  const code = m ? m[1] : byName ? byName.code : "";
  const mod = $("#f-mod", box).value.trim();
  if (!code && !mod) return toast("Pick a pack or type a mod name", true);
  await api("bulk_mod", { ids, add_needs_packs: code ? [code] : [], add_needs_mods: mod ? [mod] : [] });
  toast("Saved"); S.sel.clear(); rescan(true);
}

async function moveDialog(ids) {
  const folders = (await api("mods_folders")).items;
  const files = ids.map((id) => S.scan.files.find((f) => f.id === id)).filter(Boolean);
  const creators = [...new Set(files.map((f) => f.creator).filter(Boolean))];
  const scripts = files.some((f) => f.kind === "script");
  const box = await formBox(`Move ${ids.length} mod${ids.length > 1 ? "s" : ""}`, `
    <label class="field">To this folder inside Mods<input id="f-folder" list="dl-folders" placeholder="e.g. CAS/Accessories/Pralinesims"></label>
    <datalist id="dl-folders">${folders.map((x) => `<option value="${esc(x)}">`).join("")}</datalist>
    ${scripts ? `<p class="small">Script mods only load one folder deep, so they'll stay put unless the folder is directly inside Mods.</p>` : ""}
    <label class="check-row"><input type="checkbox" id="f-remember"> Remember this for new downloads</label>
    <div id="f-rule" class="rule-row" hidden>
      <select id="f-match"><option value="creator">Creator is</option><option value="name">Name contains</option></select>
      <input id="f-text" value="${esc(creators.length === 1 ? creators[0] : "")}" placeholder="${creators.length === 1 ? "" : "e.g. Pralinesims"}">
    </div>`, "Move");
  if (!box) return;
  const folder = $("#f-folder", box).value.trim();
  if (!folder) return toast("Choose a folder first", true);
  const remember = $("#f-remember", box).checked && $("#f-text", box).value.trim()
    ? { match: $("#f-match", box).value, text: $("#f-text", box).value.trim() } : null;
  const r = await api("move_to", { ids, folder, remember });
  toast(`Moved ${r.moved}${r.refused.length ? `, ${r.refused.length} script mod${r.refused.length > 1 ? "s" : ""} stayed put` : ""}${r.rule_added ? ". Rule saved" : ""}`);
  S.sel.clear(); S.boot = await api("bootstrap"); rescan(true);
}
document.addEventListener("change", (e) => {
  if (e.target && e.target.id === "f-remember") $("#f-rule").hidden = !e.target.checked;
});

function closeDrawer() { $("#drawer").hidden = true; S.draft = null; }

function openDrawer(id) {
  const f = S.scan.files.find((x) => x.id === id);
  if (!f) return;
  S.draft = { tags: [...(f.tags || [])], needs_packs: [...(f.needs_packs || [])], needs_mods: [...(f.needs_mods || [])] };
  const libName = (lid) => (S.scan.libraries.find((l) => l.id === lid) || { name: lid }).name;
  const d = $("#drawer");
  const packOptions = (S.boot.packs.all || []).map((p) => `<option value="${esc(p.name)} (${p.code})">`).join("");
  const modOptions = [...S.scan.libraries.map((l) => l.name)].map((n) => `<option value="${esc(n)}">`).join("");
  d.innerHTML = `
    <button class="btn link small" id="d-close">Close</button>
    <h2 style="margin-top:12px">${esc(f.name)}</h2>
    <div class="meta">
      <span>Location</span><b>Mods/${esc(f.id)}</b>
      <span>Type</span><b>${f.kind === "script" ? "Script mod" : esc((CAT[f.category] || CAT.other).label)}</b>
      <span>Added</span><b>${fmtDate(f.added || f.mtime)}</b>
      <span>Changed</span><b>${fmtDate(f.mtime)}</b>
      ${f.needs.length ? `<span>Uses</span><b>${f.needs.map(libName).map(esc).join(", ")}</b>` : ""}
      ${f.provides.length ? `<span>Provides</span><b>${f.provides.map(libName).map(esc).join(", ")}</b>` : ""}
      ${f.update_note ? `<span>Updates</span><b>${esc(f.update_note)}</b>` : ""}
    </div>
    <div class="picture-box">
      ${f.picture ? `<img src="/pictures/${encodeURIComponent(f.picture)}" alt="Picture of ${esc(f.name)}">` : `<div class="ph">No picture yet</div>`}
      <div class="actions"><button class="btn ghost small" id="d-pic">${f.picture ? "Change picture" : "Add a picture"}</button>
      ${f.picture ? `<button class="btn link small" id="d-pic-remove">Remove</button>` : ""}</div>
    </div>
    <div class="field">Tags<div class="tag-picker" id="d-tags"></div>
      <div class="add-row"><input id="d-tag-new" placeholder="Add your own tag"><button class="btn ghost small" id="d-tag-add">Add</button></div></div>
    <label class="field">Status
      <select id="d-status">${Object.entries(STATUS).map(([k, v]) => `<option value="${k}" ${k === f.status ? "selected" : ""}>${v}</option>`).join("")}</select>
    </label>
    <div class="field">Needs these packs
      <div class="need-list" id="d-packs"></div>
      <div class="add-row"><input id="d-pack-new" list="dl-packs" placeholder="Start typing a pack name"><button class="btn ghost small" id="d-pack-add">Add</button></div>
      <datalist id="dl-packs">${packOptions}</datalist>
      <small>${S.scan.packs.known ? "Hearthkeep warns you if you don't have one of these." : "Tell Hearthkeep your packs in Settings to get warnings."}</small>
    </div>
    <div class="field">Needs these mods
      <div class="need-list" id="d-mods"></div>
      <div class="add-row"><input id="d-mod-new" list="dl-mods" placeholder="e.g. XML Injector, MCCC"><button class="btn ghost small" id="d-mod-add">Add</button></div>
      <datalist id="dl-mods">${modOptions}</datalist>
    </div>
    <label class="field">Download page
      <input id="d-url" value="${esc(f.url)}" placeholder="Paste the CurseForge, Patreon or creator link">
      <small>Hearthkeep checks this page for new versions.</small>
    </label>
    <label class="field">Notes<textarea id="d-notes" placeholder="Settings you changed, why you have it…">${esc(f.notes)}</textarea></label>
    <label class="field check-field"><input type="checkbox" id="d-keep" ${f.keep ? "checked" : ""}> Keep: I've checked this one, stop flagging it</label>
    <div class="row">
      <button class="btn primary" id="d-save">Save</button>
      ${f.url ? `<button class="btn ghost" id="d-check">Check for update</button><button class="btn ghost" id="d-open">Open page</button>` : ""}
      <button class="btn ghost" id="d-reveal">Show in folder</button>
      <button class="btn ghost" id="d-move">Move to…</button>
      <button class="btn ghost" id="d-pause">Pause</button>
      <button class="btn ghost" id="d-quarantine">Quarantine</button>
      <button class="btn ghost danger-text" id="d-delete">Delete</button>
    </div>`;
  d.hidden = false;

  const drawTags = () => {
    const all = [...new Set([...TAG_SUGGESTIONS, ...S.draft.tags])];
    $("#d-tags").innerHTML = all.map((t) => `<button type="button" class="${S.draft.tags.includes(t) ? "on" : ""}">${esc(t)}</button>`).join("");
    $$("#d-tags button").forEach((b) => (b.onclick = () => {
      const t = b.textContent;
      S.draft.tags = S.draft.tags.includes(t) ? S.draft.tags.filter((x) => x !== t) : [...S.draft.tags, t];
      drawTags();
    }));
  };
  const drawList = (key, el, label) => {
    $(el).innerHTML = S.draft[key].map((v, i) => {
      const missing = key === "needs_packs" ? (f.unmet_packs || []).includes(v) : (f.unmet_mods || []).includes(v);
      return `<span class="chip ${missing ? "need" : ""}">${esc(label(v))}<button type="button" data-i="${i}" aria-label="Remove">×</button></span>`;
    }).join("") || `<span class="muted small">None noted</span>`;
    $$(`${el} button`).forEach((b) => (b.onclick = () => { S.draft[key].splice(+b.dataset.i, 1); drawList(key, el, label); }));
  };
  drawTags();
  drawList("needs_packs", "#d-packs", packName);
  drawList("needs_mods", "#d-mods", (x) => x);
  $("#d-tag-add").onclick = () => {
    const v = $("#d-tag-new").value.trim();
    if (v && !S.draft.tags.includes(v)) S.draft.tags.push(v);
    $("#d-tag-new").value = ""; drawTags();
  };
  $("#d-pack-add").onclick = () => {
    const v = $("#d-pack-new").value.trim();
    const m = v.match(/\(([A-Z]{2}\d{2})\)$/) || v.toUpperCase().match(/^([A-Z]{2}\d{2})$/);
    const byName = (S.boot.packs.all || []).find((p) => p.name.toLowerCase() === v.toLowerCase());
    const code = m ? m[1] : byName ? byName.code : "";
    if (!code) return toast("Pick a pack from the list", true);
    if (!S.draft.needs_packs.includes(code)) S.draft.needs_packs.push(code);
    $("#d-pack-new").value = ""; drawList("needs_packs", "#d-packs", packName);
  };
  $("#d-mod-add").onclick = () => {
    const v = $("#d-mod-new").value.trim();
    if (v && !S.draft.needs_mods.includes(v)) S.draft.needs_mods.push(v);
    $("#d-mod-new").value = ""; drawList("needs_mods", "#d-mods", (x) => x);
  };
  for (const [inp, btn] of [["#d-tag-new", "#d-tag-add"], ["#d-pack-new", "#d-pack-add"], ["#d-mod-new", "#d-mod-add"]])
    $(inp).onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); $(btn).click(); } };

  $("#d-close").onclick = closeDrawer;
  $("#d-save").onclick = async () => {
    await api("set_mod", { id: f.id, status: $("#d-status").value, url: $("#d-url").value.trim(), notes: $("#d-notes").value,
      tags: S.draft.tags, needs_packs: S.draft.needs_packs, needs_mods: S.draft.needs_mods, keep: $("#d-keep").checked });
    toast("Saved"); closeDrawer(); rescan(true);
  };
  $("#d-pic").onclick = () => {
    const input = $("#pic-input");
    input.value = "";
    input.onchange = () => {
      const file = input.files[0];
      if (!file) return;
      if (file.size > 10 * 1024 * 1024) return toast("That picture is over 10 MB. Try a smaller one.", true);
      const reader = new FileReader();
      reader.onload = async () => {
        await api("save_picture", { id: f.id, name: file.name, data: reader.result });
        toast("Picture added");
        await rescan(true); openDrawer(f.id);
      };
      reader.readAsDataURL(file);
    };
    input.click();
  };
  if ($("#d-pic-remove")) $("#d-pic-remove").onclick = async () => { await api("remove_picture", { id: f.id }); await rescan(true); openDrawer(f.id); };
  $("#d-reveal").onclick = () => api("reveal", { path: f.path });
  $("#d-move").onclick = () => { closeDrawer(); moveDialog([f.id]); };
  if ($("#d-open")) $("#d-open").onclick = () => api("open_url", { url: f.url });
  if ($("#d-check")) $("#d-check").onclick = async () => {
    toast("Checking the page…");
    const r = await api("check_update", { ids: [f.id] });
    const res = r.results[f.id] || {};
    toast(res.ok ? (res.changed ? "The page changed. There may be an update." : res.note || `No change${res.summary ? ": " + res.summary : ""}`) : res.error, !res.ok);
    rescan(true);
  };
  $("#d-quarantine").onclick = () => quarantine([f.id], closeDrawer);
  $("#d-delete").onclick = async () => {
    const ok = await confirmBox("Delete this mod?", `${f.kind === "script" ? "It and the files that came with it move" : "It moves"} to <span class="path">Hearthkeep/Set Aside</span>, out of the game's reach. Changed your mind? Undo it in History. It's only gone for good when you empty Set Aside in Tidy Up.`, "Delete", true);
    if (!ok) return;
    const r = await api("remove", { ids: [f.id] });
    toast(r.count ? "Deleted. Undo it in History." : "That file wasn't there anymore.");
    closeDrawer(); rescan(true);
  };
  $("#d-pause").onclick = async () => {
    const ok = await confirmBox("Pause this mod?", `${f.kind === "script" ? "It and the files that came with it move" : "The file moves"} to <span class="path">Hearthkeep/Paused Mods</span> so the game skips it. Turn it back on from Collection, Paused.`, "Pause");
    if (ok) { await api("pause", { ids: [f.id] }); toast("Paused"); closeDrawer(); rescan(true); }
  };
}

async function pauseScripts() {
  const n = S.scan.stats.scripts;
  const ok = await confirmBox(`Pause all ${n} script mods?`, "Handy right after a patch. Script mods and the files that came with them move to <span class=\"path\">Hearthkeep/Paused Mods</span>. Turn them back on one at a time as creators update.", "Pause script mods");
  if (ok) { const r = await api("pause_scripts"); toast(`Paused ${r.count} files`); rescan(true); }
}
$("#btn-pause-scripts").onclick = pauseScripts;

// ------------------------------------------------------------------ checkup
const FIX_LABEL = {
  lift_scripts: "Move to Script Mods", lift_packages: "Move up", set_aside: "Set aside",
  to_inbox: "Send to Arrivals", to_tray: "Move to Tray", remove_empty: "Remove empty folders",
  pause: "Pause these", goto_tidy: "Review in Tidy Up", use_folder: "Use that folder",
  import_folder: "Bring them over",
};

async function runFix(fix, files) {
  if (fix === "goto_tidy") { go("tidy"); $("#dup-find").click(); return false; }
  const ok = await confirmBox(`${FIX_LABEL[fix]}: ${files.length} item${files.length > 1 ? "s" : ""}`, `You can undo this from History.${fileList(files)}`, FIX_LABEL[fix]);
  if (!ok) return false;
  const r = fix === "pause" ? await api("pause", { ids: files }) : await api("fix", { fix, files });
  toast(r.ok ? `Done: ${r.count} fixed` : r.error, !r.ok);
  await rescan(true);
  return true;
}

function renderIssues() {
  const list = S.scan.issues;
  const box = $("#issues-list");
  const hidden = S.scan.hidden_checks || [];
  const keptTotal = S.scan.kept_total || 0;
  const foot = (keptTotal || hidden.length) ? `
    <div class="kept-foot muted small">
      ${keptTotal ? `${keptTotal} file${keptTotal > 1 ? "s" : ""} marked safe. ` : ""}${hidden.length ? `${hidden.length} check${hidden.length > 1 ? "s" : ""} hidden. ` : ""}
      <button class="btn link small" id="show-kept">See what's hidden</button>
    </div><div id="kept-list"></div>` : "";
  if (!list.length) {
    box.innerHTML = `<div class="all-clear"><div class="moon">☾</div><div><h3>All clear</h3><p class="muted">No problems found in your Mods folder.</p></div></div>` + foot;
  } else {
    box.innerHTML = list.map((i, idx) => `
    <div class="issue">
      <div class="issue-head">
        <span class="dot ${i.severity}" style="margin-top:8px"></span>
        <div class="grow"><h3>${esc(i.title)}</h3><p class="muted">${esc(i.detail)}</p></div>
        <div class="actions">
          ${i.id === "no_mods_folder" ? `<button class="btn primary small" data-create>Create Mods folder</button>` : ""}
          ${i.link ? `<button class="btn ghost small" data-link="${esc(i.link)}">Official page</button>` : ""}
          ${i.fix ? `<button class="btn primary small" data-fix="${idx}">${FIX_LABEL[i.fix]}</button>` : ""}
          ${i.files.length ? `<button class="btn ghost small" data-safe-all="${idx}">Mark all safe</button>` : `<button class="btn ghost small" data-hide="${idx}">Hide this</button>`}
        </div>
      </div>
      ${i.files.length ? `<ul class="issue-files">${i.files.slice(0, 40).map((f) => `<li><span>${esc(f)}</span><span class="file-acts"><button class="btn link small" data-safe="${idx}" data-file="${esc(f)}">Mark safe</button><button class="btn link small danger-text" data-del="${idx}" data-file="${esc(f)}">Delete</button></span></li>`).join("")}${i.files.length > 40 ? `<li>and ${i.files.length - 40} more</li>` : ""}</ul>` : ""}
    </div>`).join("") + foot;
  }
  $$("[data-link]", box).forEach((b) => (b.onclick = () => api("open_url", { url: b.dataset.link })));
  $$("[data-create]", box).forEach((b) => (b.onclick = createModsFolder));
  $$("[data-fix]", box).forEach((b) => (b.onclick = async () => {
    const i = list[+b.dataset.fix];
    if (i.fix === "use_folder") return useSimsFolder(i.path);
    if (i.fix === "import_folder") { go("tidy"); return planImport(i.path); }
    runFix(i.fix, i.files);
  }));
  $$("[data-safe]", box).forEach((b) => (b.onclick = async () => {
    await api("keep_files", { issue: list[+b.dataset.safe].id, files: [b.dataset.file] });
    toast("Marked safe for this check"); rescan(true);
  }));
  $$("[data-del]", box).forEach((b) => (b.onclick = async () => {
    const file = b.dataset.file;
    const ok = await confirmBox("Delete this file?", `<span class="path">${esc(file)}</span> moves to <span class="path">Hearthkeep/Set Aside</span>. Only this file goes, nothing that came with it. Undo it in History.`, "Delete", true);
    if (!ok) return;
    const r = await api("remove", { ids: [file], with_group: false });
    toast(r.count ? "Deleted. Undo it in History." : "Only files can be deleted here, not folders.", !r.count); rescan(true);
  }));
  $$("[data-safe-all]", box).forEach((b) => (b.onclick = async () => {
    const i = list[+b.dataset.safeAll];
    const ok = await confirmBox(`Mark ${i.files.length} file${i.files.length > 1 ? "s" : ""} safe?`, `They won't show up under "${esc(i.title)}" again. Other checks still look at them, and you can undo this at the bottom of Checkup.`, "Mark safe");
    if (!ok) return;
    await api("keep_files", { issue: i.id, files: i.files }); toast("Marked safe"); rescan(true);
  }));
  $$("[data-hide]", box).forEach((b) => (b.onclick = async () => {
    await api("hide_check", { issue: list[+b.dataset.hide].id }); toast("Hidden. Bring it back at the bottom of Checkup."); rescan(true);
  }));
  if ($("#show-kept")) $("#show-kept").onclick = showKept;
}

async function showKept() {
  const k = await api("kept_list");
  const titles = {};
  (S.scan.hidden_checks || []).forEach((h) => (titles[h.id] = h.title));
  const rows = [];
  Object.entries(k.files).forEach(([issue, files]) => files.forEach((f) => rows.push(`<li><span>${esc(f)} <span class="muted">(marked safe for one check)</span></span><button class="btn link small" data-unkeep-issue="${esc(issue)}" data-file="${esc(f)}">Show again</button></li>`)));
  k.mods.forEach((m) => rows.push(`<li><span>${esc(m)} <span class="muted">(kept everywhere)</span></span><button class="btn link small" data-unkeep-mod="${esc(m)}">Un-keep</button></li>`));
  k.checks.forEach((c) => rows.push(`<li><span>${esc(titles[c] || c)} <span class="muted">(whole check hidden)</span></span><button class="btn link small" data-unhide="${esc(c)}">Show again</button></li>`));
  $("#kept-list").innerHTML = `<div class="panel" style="margin-top:12px"><h3>Hidden from Checkup</h3><ul class="issue-files kept">${rows.join("") || "<li>Nothing hidden.</li>"}</ul></div>`;
  $$("[data-unkeep-issue]").forEach((b) => (b.onclick = async () => { await api("unkeep", { issue: b.dataset.unkeepIssue, files: [b.dataset.file] }); await rescan(true); showKept(); }));
  $$("[data-unkeep-mod]").forEach((b) => (b.onclick = async () => { await api("unkeep", { mod: b.dataset.unkeepMod }); await rescan(true); showKept(); }));
  $$("[data-unhide]").forEach((b) => (b.onclick = async () => { await api("hide_check", { issue: b.dataset.unhide, show: true }); await rescan(true); showKept(); }));
}

// ------------------------------------------------------------------ updates
function renderUpdates() {
  patchBanner($("#updates-patch"));
  const libs = S.scan.libraries;
  $("#updates-libs").innerHTML = libs.map((l) => {
    const state = l.installed ? (l.outdated_after_patch ? `<span class="warn-text small">Older than the patch</span>` : `<span class="ok-text small">Installed</span>`)
      : l.needed_by.length ? `<span class="bad-text small">Missing</span>` : `<span class="muted small">Not installed</span>`;
    return `<div class="lib"><div class="top"><b>${esc(l.name)}</b>${state}</div>
      <span class="muted small">${esc(l.creator)}${l.installed_date ? ", yours is from " + fmtDate(l.installed_date) : ""}</span>
      <span class="small">${esc(l.tip)}</span>
      ${l.needed_by.length ? `<span class="small">Used by ${l.needed_by.length} of your mods</span>` : ""}
      ${l.updated_at ? `<span class="ok-text small">Updated by Hearthkeep ${fmtDate(l.updated_at)}</span>` : ""}
      ${l.waiting_since ? `<div class="lib-wait"><span class="small">Waiting for the download. Save it to your downloads folder and Hearthkeep puts it in.</span>
        <button class="btn link small" data-cancel="${esc(l.id)}">Stop waiting</button></div>`
      : `<div class="row"><button class="btn ${l.installed && l.outdated_after_patch ? "primary" : "ghost"} small" data-upd="${esc(l.id)}">${l.installed ? "Update" : "Get it"}</button>
        <button class="btn link small" data-url="${esc(l.url)}">Official page</button></div>`}</div>`;
  }).join("");
  $$("#updates-libs [data-url]").forEach((b) => (b.onclick = () => api("open_url", { url: b.dataset.url })));
  $$("#updates-libs [data-upd]").forEach((b) => (b.onclick = async () => {
    const l = libs.find((x) => x.id === b.dataset.upd);
    const ok = await confirmBox(`${l.installed ? "Update" : "Get"} ${esc(l.name)}?`, `Hearthkeep opens the official page. Download the newest version there and save it to your downloads folder, as a zip or as the files themselves. As soon as it lands, Hearthkeep puts it in your Mods folder${l.installed ? " and moves the old version to Set Aside" : ""}. You don't have to do anything else.`, "Open the page");
    if (!ok) return;
    await api("helper_wait", { lib: l.id, url: l.url });
    await rescan(true); renderUpdates();
  }));
  $$("#updates-libs [data-cancel]").forEach((b) => (b.onclick = async () => {
    await api("helper_wait", { lib: b.dataset.cancel, cancel: true }); await rescan(true); renderUpdates();
  }));

  const watched = S.scan.files.filter((f) => f.url);
  $("#watch-list").innerHTML = watched.length ? watched.map((f) => `
    <div class="watch-row">
      <div><b>${esc(f.name)}</b><div class="muted small">${esc(f.update_note || "Not checked yet")}</div></div>
      <div class="actions"><span class="pill ${esc(f.status)}">${esc(STATUS[f.status] || f.status)}</span>
      <button class="btn ghost small" data-open="${esc(f.id)}">Edit</button></div>
    </div>`).join("")
    : `<div class="empty" style="padding:32px"><h3>No watched mods yet</h3><p>Open a mod in Collection and paste the page you downloaded it from. Start with your script mods, since they break most often.</p></div>`;
  $$("[data-open]").forEach((b) => (b.onclick = () => { go("collection"); openDrawer(b.dataset.open); }));
}
async function checkAll(quiet) {
  const n = S.scan.files.filter((f) => f.url).length;
  if (!n) { if (!quiet) toast("Add a download page to a mod first"); return; }
  if (!quiet) toast(`Checking ${n} page${n > 1 ? "s" : ""}…`);
  const r = await api("check_update", {});
  const changed = Object.values(r.results).filter((x) => x.changed).length;
  const failed = Object.values(r.results).filter((x) => !x.ok).length;
  if (!quiet || changed) toast(`${changed} possible update${changed === 1 ? "" : "s"}${failed ? `, ${failed} page${failed > 1 ? "s" : ""} could not be read` : ""}`);
  rescan(true);
}
$("#btn-check-all").onclick = () => checkAll(false);
$("#btn-broken-list").onclick = () => api("open_url", { url: (S.scan.links || {}).ea_broken_list });

// ------------------------------------------------------------------ troubleshoot
async function renderTroubleshoot() {
  const exists = S.boot.paths.mods_exists || (S.scan && S.scan.exists);
  $("#t-mods-text").innerHTML = exists
    ? `Your Mods folder is in place at <span class="path">${esc(S.boot.paths.mods)}</span>. This adds anything missing, like Resource.cfg or the Script Mods folder.`
    : `No Mods folder found. This makes one at <span class="path">${esc(S.boot.paths.mods)}</span>, with a standard Resource.cfg and a Script Mods folder.`;
  $("#t-create").textContent = exists ? "Repair Mods folder" : "Create Mods folder";
  const r = await api("broken_scan");
  const job = await waitJob(r.job);
  if (job.status === "done") renderLogs(job.result.logs);
}

function renderLogs(logs) {
  const box = $("#t-logs");
  if (!logs.length) { box.innerHTML = `<p class="muted">No error logs right now. That's a good sign.</p>`; return; }
  box.innerHTML = logs.map((l) => `
    <div class="log-row"><div><b>${esc(l.kind)}</b>, ${new Date(l.time * 1000).toLocaleString()}
      <div class="muted small">${esc(l.summary || l.name)}</div>
      ${l.mods.length ? `<div class="chips">${l.mods.map((m) => `<span class="chip need">${esc(m)}</span>`).join("")}</div>` : `<div class="muted small">No mod named. Better Exceptions by TwistedMexi can usually find the cause.</div>`}</div>
      <div class="actions"><button class="btn ghost small" data-reveal="${esc(l.path)}">Open</button></div></div>`).join("") +
    `<div class="actions" style="margin-top:12px"><button class="btn ghost small" id="t-clear-logs">Set these logs aside</button></div>`;
  $$("[data-reveal]", box).forEach((b) => (b.onclick = () => api("reveal", { path: b.dataset.reveal })));
  $("#t-clear-logs").onclick = async () => {
    const ok = await confirmBox("Set the error logs aside?", "Clearing old logs makes it easy to see whether new errors appear. They move to Set Aside.", "Set aside");
    if (ok) { await api("clear_logs"); toast("Logs set aside"); renderLogs([]); }
  };
}

$("#t-scan").onclick = async () => {
  const btn = $("#t-scan");
  btn.disabled = true; btn.textContent = "Scanning…";
  const r = await api("broken_scan");
  const job = await waitJob(r.job);
  btn.disabled = false; btn.textContent = "Scan for broken mods";
  if (job.status !== "done") return toast(job.error || "The scan didn't finish", true);
  const rep = job.result;
  renderLogs(rep.logs);
  const box = $("#t-report");
  box.innerHTML = `<div class="panel"><h2>${rep.counts.flagged ? `${rep.counts.flagged} mod${rep.counts.flagged > 1 ? "s" : ""} to look at` : "No broken mods found"}</h2>
    <p class="muted small">Checked ${rep.counts.files} files. No tool can prove a mod works; this shows the likely suspects. Compare with the <button class="btn link" id="t-ea">EA broken mods list</button>.</p>
    ${rep.sections.map((s, i) => `<div class="report-section"><h3>${esc(s.title)}</h3><p class="muted">${esc(s.why)}</p>
      <ul class="issue-files" style="margin-left:0">${s.files.slice(0, 30).map((f) => `<li>${esc(f)}</li>`).join("")}${s.files.length > 30 ? `<li>and ${s.files.length - 30} more</li>` : ""}</ul>
      ${s.action ? `<div class="actions"><button class="btn ghost small" data-sec="${i}">${FIX_LABEL[s.action]}</button></div>` : ""}</div>`).join("")}
  </div>`;
  $("#t-ea").onclick = () => api("open_url", { url: (rep.links || {}).ea_broken_list });
  $$("[data-sec]", box).forEach((b) => (b.onclick = async () => {
    const s = rep.sections[+b.dataset.sec];
    if (await runFix(s.action, s.files)) $("#t-scan").click();
  }));
  box.scrollIntoView({ behavior: S.boot.settings.reduce_motion ? "auto" : "smooth" });
  rescan(true);
};

$("#t-backup").onclick = async () => {
  const include = $$(".checks input:checked").map((c) => c.value);
  if (!include.length) return toast("Tick at least one thing to back up", true);
  const btn = $("#t-backup"); btn.disabled = true;
  const bar = $("#t-progress"); bar.hidden = false;
  const r = await api("backup", { include });
  const job = await waitJob(r.job, (j) => { bar.firstElementChild.style.width = j.progress + "%"; bar.lastElementChild.textContent = `${j.progress}% ${j.message}`; });
  btn.disabled = false;
  if (job.status === "done" && job.result.ok) {
    bar.lastElementChild.textContent = `Saved ${fmtSize(job.result.size)}, ${job.result.files} files`;
    toast("Backup saved");
  } else {
    bar.hidden = true;
    toast((job.result && job.result.error) || job.error || "Backup failed", true);
  }
};
$("#t-backups-open").onclick = async () => { const r = await api("backups"); api("reveal", { path: r.folder }); };

$("#t-cache").onclick = async () => {
  const r = await api("cache_items");
  if (!r.items.length) return toast("There's no cache to clear right now");
  const total = r.items.reduce((a, b) => a + b.size, 0);
  const ok = await confirmBox("Clear the game cache?", `These files are deleted for good, which is safe: the game rebuilds them next time it starts. Frees ${fmtSize(total)}.${fileList(r.items.map((i) => i.name))}`, "Clear cache");
  if (!ok) return;
  const res = await api("clear_cache");
  toast(`Cache cleared, ${fmtSize(res.freed)} freed`);
};
$("#t-create").onclick = createModsFolder;
$("#t-remove").onclick = async () => {
  const ok = await confirmBox("Remove all mods?", "Everything in your Mods folder moves to <span class=\"path\">Documents/Hearthkeep/Removed Mods</span>. Resource.cfg stays. Use Undo in History to bring it all back.", "Remove all mods", true);
  if (!ok) return;
  const r = await api("remove_all");
  toast(`Moved ${r.count} items out of Mods`);
  rescan(true);
};
$("#t-delete").onclick = async () => {
  const word = await confirmBox("Permanently delete all mods?", "<b>This cannot be undone.</b> Everything in your Mods folder except Resource.cfg is deleted for good. If you're not sure, use Remove all mods instead, or back up first.", "Delete everything", true, "DELETE");
  if (!word) return;
  const r = await api("delete_all", { word });
  toast(r.ok ? `Deleted ${r.count} items` : r.error, !r.ok);
  rescan(true);
};

// ------------------------------------------------------------------ tidy up
let PLAN = null, DUPES = null;
const UNIT_LABEL = { loose: "Loose in Mods", folder: "Your folder", load_order: "Load-order folder", managed: "Hearthkeep folder" };

$("#org-plan").onclick = async () => {
  const btn = $("#org-plan"); btn.disabled = true; btn.textContent = "Planning…";
  $("#org-result").innerHTML = `<p class="muted" style="margin-top:14px">Reading every file in your Mods folder. Big folders take a minute the first time.</p>`;
  const r = await api("organize_plan", { include_managed: $("#org-managed").checked });
  const job = await waitJob(r.job);
  btn.disabled = false; btn.textContent = "Make a new plan";
  if (job.status !== "done") { $("#org-result").innerHTML = ""; return toast(job.error || "Couldn't make a plan", true); }
  PLAN = job.result;
  PLAN.include_managed = $("#org-managed").checked;
  renderPlan();
};

function renderPlan() {
  const box = $("#org-result");
  if (!PLAN.exists) { box.innerHTML = `<p class="muted" style="margin-top:14px">There's no Mods folder yet. Create one from Troubleshoot.</p>`; return; }
  if (!PLAN.units.length) {
    box.innerHTML = `<div class="all-clear" style="margin-top:16px"><div class="moon">☾</div><div><h3>Already tidy</h3><p class="muted">Everything is where Hearthkeep would put it.</p></div></div>`;
    return;
  }
  const sm = PLAN.summary;
  box.innerHTML = `
    <div class="plan-summary">
      <div><b>${sm.files}</b><span>files checked</span></div>
      <div><b>${sm.moves}</b><span>would move</span></div>
      <div><b>${sm.scripts}</b><span>into Script Mods</span></div>
      <div><b>${sm.set_aside}</b><span>set aside (readmes, clutter)</span></div>
    </div>
    <div class="actions" style="margin:4px 0 6px"><button class="btn link small" id="org-all">Tick all</button><button class="btn link small" id="org-none">Untick all</button></div>
    ${PLAN.units.map((u, i) => `
      <div class="unit ${u.selected ? "" : "off"}" data-u="${i}">
        <label class="unit-head">
          <input type="checkbox" ${u.selected ? "checked" : ""} ${u.moves.length ? "" : "disabled"} data-tick="${i}">
          <span class="grow"><b>${esc(u.label)}</b> <span class="muted small">${u.kind === "loose" ? "" : esc(UNIT_LABEL[u.kind]) + ", "}${u.files} file${u.files === 1 ? "" : "s"}</span>
            ${u.note ? `<br><span class="muted small">${esc(u.note)}</span>` : ""}</span>
          <span class="muted small">${u.moves.length} move${u.moves.length === 1 ? "" : "s"}</span>
        </label>
        ${u.moves.length || u.skipped.length ? `<details><summary>See where each file goes</summary><ul class="moves">
          ${u.moves.map((m) => `<li><span>${esc(m.src)}</span><span class="muted">→</span><span class="to">${esc(m.dst)}</span><span class="why">${esc(m.why)}</span></li>`).join("")}
          ${u.skipped.map((m) => `<li><span>${esc(m.src)}</span><span class="muted">stays</span><span class="to">${esc(m.skip)}</span></li>`).join("")}
        </ul></details>` : ""}
      </div>`).join("")}
    ${PLAN.already_tidy.length ? `<p class="muted small" style="margin-top:12px">Already tidy: ${PLAN.already_tidy.map(esc).join(", ")}</p>` : ""}
    <div class="plan-foot">
      <span class="muted small" id="org-count"></span>
      <button class="btn primary" id="org-apply">Organize</button>
    </div>`;
  const count = () => {
    const on = PLAN.units.filter((u) => u.selected);
    const n = on.reduce((a, u) => a + u.moves.length, 0);
    $("#org-count").textContent = `${n} file${n === 1 ? "" : "s"} from ${on.length} folder${on.length === 1 ? "" : "s"} will move.`;
    $("#org-apply").disabled = !n;
  };
  const setAll = (on) => { $$("[data-tick]:not(:disabled)", box).forEach((c) => { c.checked = on; PLAN.units[+c.dataset.tick].selected = on; c.closest(".unit").classList.toggle("off", !on); }); count(); };
  $("#org-all").onclick = () => setAll(true);
  $("#org-none").onclick = () => setAll(false);
  $$("[data-tick]", box).forEach((c) => (c.onchange = () => {
    PLAN.units[+c.dataset.tick].selected = c.checked;
    c.closest(".unit").classList.toggle("off", !c.checked);
    count();
  }));
  count();
  $("#org-apply").onclick = async () => {
    const on = PLAN.units.filter((u) => u.selected);
    const n = on.reduce((a, u) => a + u.moves.length, 0);
    const ok = await confirmBox(`Organize ${n} files?`, `Files move to the places shown in the plan. Folders left empty are removed. You can undo the whole thing from History in one click.${fileList(on.map((u) => u.label))}`, "Organize");
    if (!ok) return;
    $("#org-result").innerHTML = `<div class="progress" style="margin-top:14px"><div style="width:40%"></div><span>Moving files…</span></div>`;
    const jr = await api("organize_apply", { units: on.map((u) => u.key), include_managed: PLAN.include_managed });
    const job = await waitJob(jr.job);
    if (job.status !== "done") return toast(job.error || "Organizing didn't finish", true);
    const r = job.result;
    toast(`Organized ${r.moved} files`);
    PLAN = null; $("#org-result").innerHTML = `<div class="all-clear" style="margin-top:16px"><div class="moon">☾</div><div><h3>All organized</h3><p class="muted">${r.moved} files moved. Changed your mind? Undo it from History.</p></div></div>`;
    $("#org-plan").textContent = "Make a plan";
    rescan(true);
  };
}

const DUP_KIND = {
  exact: "Exact copies", version: "Older versions", same_item: "Same item, different file",
  overlap: "Overlaps to check",
};
$("#dup-find").onclick = async () => {
  const btn = $("#dup-find"); btn.disabled = true; btn.textContent = "Looking…";
  $("#dup-result").innerHTML = `<p class="muted" style="margin-top:14px">Comparing your files. This reads inside your CC, so big folders take a little while.</p>`;
  const r = await api("dupes_find");
  const job = await waitJob(r.job);
  btn.disabled = false; btn.textContent = "Look again";
  if (job.status !== "done") { $("#dup-result").innerHTML = ""; return toast(job.error || "Couldn't finish", true); }
  DUPES = job.result;
  renderDupes();
};

function renderDupes() {
  const box = $("#dup-result");
  if (!DUPES.groups.length) {
    box.innerHTML = `<div class="all-clear" style="margin-top:16px"><div class="moon">☾</div><div><h3>No duplicates</h3><p class="muted">Every mod is in your folder just once.</p></div></div>`;
    return;
  }
  const order = ["exact", "version", "same_item", "overlap"];
  let html = `<div class="dup-bar"><span class="muted small">${DUPES.groups.length} groups found. Tick the ones to clear out.</span>
    <button class="btn ghost small" id="dup-all">Tick all</button><button class="btn ghost small" id="dup-none">Untick all</button></div>`;
  for (const kind of order) {
    const gs = DUPES.groups.map((g, i) => [g, i]).filter(([g]) => g.kind === kind);
    if (!gs.length) continue;
    html += `<div class="dup-kind">${DUP_KIND[kind]} <span class="muted small">${gs.length}</span>
      <span class="kind-acts"><button class="btn link small" data-kall="${kind}">Tick all</button><button class="btn link small" data-knone="${kind}">Untick all</button></span></div>`;
    html += gs.map(([g, i]) => `
      <label class="dup"><input type="checkbox" data-g="${i}" ${g.ticked ? "checked" : ""}>
        <div class="files">
          <span class="keep">Keep: ${esc(g.keep.id)} <span class="muted small">${fmtDate(g.keep.mtime)}</span></span>
          ${g.remove.map((r) => `<span class="go">Set aside: ${esc(r.id)} <span class="muted small">${fmtDate(r.mtime)}, ${fmtSize(r.size)}</span></span>`).join("")}
          <span class="why">${esc(g.why)}</span>
        </div></label>`).join("");
  }
  box.innerHTML = html + `<div class="plan-foot"><span class="muted small" id="dup-count"></span><button class="btn primary" id="dup-apply">Set aside ticked</button></div>`;
  const count = () => {
    const on = DUPES.groups.filter((g) => g.ticked);
    const n = on.reduce((a, g) => a + g.remove.length, 0);
    const size = on.reduce((a, g) => a + g.space, 0);
    $("#dup-count").textContent = `${n} older cop${n === 1 ? "y" : "ies"} ticked, ${fmtSize(size)}.`;
    $("#dup-apply").disabled = !n;
  };
  $$("[data-g]", box).forEach((c) => (c.onchange = () => { DUPES.groups[+c.dataset.g].ticked = c.checked; count(); }));
  const tick = (pred, on) => {
    DUPES.groups.forEach((g, i) => { if (pred(g)) { g.ticked = on; const c = $(`[data-g="${i}"]`, box); if (c) c.checked = on; } });
    count();
  };
  $("#dup-all").onclick = () => tick(() => true, true);
  $("#dup-none").onclick = () => tick(() => true, false);
  $$("[data-kall]", box).forEach((b) => (b.onclick = (e) => { e.preventDefault(); tick((g) => g.kind === b.dataset.kall, true); }));
  $$("[data-knone]", box).forEach((b) => (b.onclick = (e) => { e.preventDefault(); tick((g) => g.kind === b.dataset.knone, false); }));
  count();
  $("#dup-apply").onclick = async () => {
    const files = DUPES.groups.filter((g) => g.ticked).flatMap((g) => g.remove.map((r) => r.id));
    const ok = await confirmBox(`Set aside ${files.length} older cop${files.length === 1 ? "y" : "ies"}?`, `They move to <span class="path">Hearthkeep/Set Aside</span>. The newest copy of each stays in Mods. Undo from History, or empty Set Aside when you're sure.${fileList(files)}`, "Set aside");
    if (!ok) return;
    const r = await api("dupes_set_aside", { files });
    toast(`Set aside ${r.count} duplicate${r.count === 1 ? "" : "s"}`);
    DUPES = null;
    $("#dup-result").innerHTML = `<div class="all-clear" style="margin-top:16px"><div class="moon">☾</div><div><h3>Done</h3><p class="muted">${r.count} older copies are in Set Aside.</p></div></div>`;
    $("#dup-find").textContent = "Find duplicates";
    loadAsideInfo(); rescan(true);
  };
}

// ---- bring mods over
async function useSimsFolder(path) {
  const ok = await confirmBox("Use this Sims 4 folder?", `Hearthkeep will use <span class="path">${esc(path)}</span>, the folder with your saves. Your mods in the other folder stay where they are until you bring them over from Tidy Up.`, "Use this folder");
  if (!ok) return;
  await api("use_sims_folder", { path });
  S.boot = await api("bootstrap");
  toast("Now using the right Sims 4 folder");
  await rescan(true);
}

async function loadImportSuggest() {
  const r = await api("sims_folders");
  const others = r.items.filter((c) => !c.current && c.mods);
  $("#import-suggest").innerHTML = others.map((c) => `
    <div class="suggest"><span>Found <b>${c.mods} mods</b> in another Sims 4 folder:</span><span class="path">${esc(c.mods_path)}</span>
    <button class="btn primary small" data-imp="${esc(c.mods_path)}">See what would move</button></div>`).join("");
  $$("[data-imp]").forEach((b) => (b.onclick = () => planImport(b.dataset.imp)));
}

$("#import-choose").onclick = async () => {
  const path = await pickFolder("Choose the Mods folder to bring over", S.boot.paths.sims);
  if (path) planImport(path);
};

async function planImport(folder) {
  const box = $("#import-result");
  box.innerHTML = `<p class="muted" style="margin-top:14px">Reading <span class="path">${esc(folder)}</span>. Big folders take a minute.</p>`;
  $("#import-panel").scrollIntoView({ behavior: S.boot.settings.reduce_motion ? "auto" : "smooth" });
  const r = await api("import_plan", { folder });
  const job = await waitJob(r.job);
  if (job.status !== "done") { box.innerHTML = ""; return toast(job.error || "Couldn't read that folder", true); }
  const pl = job.result, c = pl.counts;
  if (!pl.items.length) { box.innerHTML = `<p class="muted" style="margin-top:14px">No mods in that folder.</p>`; return; }
  const ready = (c.ready || 0), held = c.held || 0;
  const order = { ready: 0, held: 1, installed: 2, blocked: 3, manual: 3 };
  const rows = [...pl.items].sort((a, b) => (order[a.status] ?? 4) - (order[b.status] ?? 4)).slice(0, 400);
  const label = { ready: "", held: "Needs a look: ", installed: "Already in your Mods, left there: ", blocked: "Won't move: ", manual: "Won't move: " };
  box.innerHTML = `
    <div class="plan-summary">
      <div><b>${pl.files}</b><span>files found</span></div>
      <div><b>${ready}</b><span>mods will move</span></div>
      <div><b>${c.installed || 0}</b><span>already in your Mods</span></div>
      ${held ? `<div><b>${held}</b><span>need a look</span></div>` : ""}
    </div>
    <details><summary class="small" style="cursor:pointer;color:var(--primary-ink)">See where each mod goes</summary>
      <ul class="moves" style="margin-top:8px">${rows.map((it) => `<li><span>${esc(label[it.status] || "")}${esc(it.title)}${it.files > 1 ? ` <span class="muted">(${it.files} files)</span>` : ""}</span><span class="muted">${it.dest ? "→" : ""}</span><span class="to">${esc(it.dest)}</span>${it.warnings.length ? `<span class="why">${esc(it.warnings.join(" "))}</span>` : ""}</li>`).join("")}</ul>
    </details>
    ${pl.archives ? `<p class="muted small" style="margin-top:8px">${pl.archives} zip file${pl.archives > 1 ? "s" : ""} in there weren't opened. Move them to your downloads folder to sort them.</p>` : ""}
    <div class="plan-foot">
      ${held ? `<label class="small" style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="imp-held"> Also bring the ${held} that need a look (CC that comes with a script file)</label>` : "<span></span>"}
      <button class="btn primary" id="imp-go" ${ready || held ? "" : "disabled"}>Bring them over</button>
    </div>`;
  $("#imp-go").onclick = async () => {
    const withHeld = $("#imp-held") ? $("#imp-held").checked : false;
    const ok = await confirmBox(`Bring ${ready + (withHeld ? held : 0)} mods over?`, `They move out of <span class="path">${esc(pl.folder)}</span> into your Mods folder, sorted the usual way. Identical copies stay where they are. One Undo in History moves everything back.`, "Bring them over");
    if (!ok) return;
    box.innerHTML = `<div class="progress" style="margin-top:14px"><div></div><span>Starting…</span></div>`;
    const bar = box.firstElementChild;
    const jr = await api("import_apply", { folder: pl.folder, include_held: withHeld });
    const j = await waitJob(jr.job, (x) => { bar.firstElementChild.style.width = x.progress + "%"; bar.lastElementChild.textContent = `${x.progress}% ${x.message}`; });
    if (j.status !== "done") { box.innerHTML = ""; return toast(j.error || "That didn't finish", true); }
    const res = j.result;
    box.innerHTML = `<div class="all-clear" style="margin-top:16px"><div class="moon">☾</div><div><h3>Brought over ${res.moved} files</h3>
      <p class="muted">${res.left ? `${res.left} were already in your Mods and stayed put. ` : ""}${res.held ? `${res.held} that need a look were left. ` : ""}Undo it from History any time.</p></div></div>`;
    toast(`Brought over ${res.moved} files`);
    loadImportSuggest(); rescan(true);
  };
}

// ---- Set Aside review
$("#aside-review").onclick = async () => {
  const box = $("#aside-result");
  box.innerHTML = `<p class="muted" style="margin-top:14px">Checking each file against your Mods folder…</p>`;
  const r = await api("aside_list");
  const job = await waitJob(r.job);
  if (job.status !== "done") { box.innerHTML = ""; return toast(job.error || "Couldn't finish", true); }
  const batches = job.result.batches;
  if (!batches.length) { box.innerHTML = `<p class="muted" style="margin-top:14px">Nothing in Set Aside can go back into Mods.</p>`; return; }
  // Group by kind of batch so it reads as a short list, not dozens of timestamps.
  const groups = {};
  batches.forEach((b) => (groups[b.label] = groups[b.label] || []).push(...b.files));
  const labels = Object.keys(groups).sort((a, b) => (a === "Replaced by a download" ? -1 : b === "Replaced by a download" ? 1 : a.localeCompare(b)));
  box.innerHTML = labels.map((lab, gi) => `
    <div class="batch">
      <label class="batch-head"><input type="checkbox" data-all="${gi}"> <b>${esc(lab)}</b> <span class="muted small">${groups[lab].length} file${groups[lab].length > 1 ? "s" : ""}</span></label>
      ${groups[lab].map((f, fi) => `
        <label class="afile"><input type="checkbox" data-g="${gi}" data-f="${fi}" ${f.ticked ? "checked" : ""} ${f.restorable === false ? "disabled" : ""}>
          <span>${esc(f.name)} <span class="muted small">${fmtSize(f.size)}</span></span>
          <span class="to">${f.dest ? "→ " + esc(f.dest) : ""}</span>
          <span class="note">${esc(f.note)}</span></label>`).join("")}
    </div>`).join("") + `<div class="plan-foot"><span class="muted small" id="aside-count"></span><button class="btn primary" id="aside-restore">Put back into Mods</button></div>`;
  const picked = () => $$("input[data-f]:checked", box).map((c) => groups[labels[+c.dataset.g]][+c.dataset.f].path);
  const count = () => { const n = picked().length; $("#aside-count").textContent = `${n} file${n === 1 ? "" : "s"} ticked`; $("#aside-restore").disabled = !n; };
  $$("[data-all]", box).forEach((c) => (c.onchange = () => { $$(`input[data-g="${c.dataset.all}"]:not(:disabled)`, box).forEach((x) => (x.checked = c.checked)); count(); }));
  $$("input[data-f]", box).forEach((c) => (c.onchange = count));
  count();
  $("#aside-restore").onclick = async () => {
    const paths = picked();
    const ok = await confirmBox(`Put ${paths.length} file${paths.length === 1 ? "" : "s"} back into Mods?`, "Each one is sorted into your Mods folder like a new download. If a file would replace a mod you have, the one in Mods is set aside instead. One Undo in History reverses it all.", "Put back");
    if (!ok) return;
    box.innerHTML = `<div class="progress" style="margin-top:14px"><div></div><span>Starting…</span></div>`;
    const bar = box.firstElementChild;
    const jr = await api("aside_restore", { paths });
    const j = await waitJob(jr.job, (x) => { bar.firstElementChild.style.width = x.progress + "%"; bar.lastElementChild.textContent = `${x.progress}% ${x.message}`; });
    if (j.status !== "done") { box.innerHTML = ""; return toast(j.error || "That didn't finish", true); }
    box.innerHTML = `<div class="all-clear" style="margin-top:16px"><div class="moon">☾</div><div><h3>Put back ${j.result.restored} files</h3><p class="muted">${j.result.skipped.length ? `${j.result.skipped.length} were skipped because they're already in Mods or can't be placed. ` : ""}Undo it from History any time.</p></div></div>`;
    toast(`Put back ${j.result.restored} files`);
    loadAsideInfo(); rescan(true);
  };
};

async function loadAsideInfo() {
  const i = await api("set_aside_info");
  $("#aside-info").textContent = i.files
    ? `${i.files} file${i.files === 1 ? "" : "s"} waiting, ${fmtSize(i.size)}. Look through them, then empty it when you're sure.`
    : "Empty. Files Hearthkeep takes out of Mods wait here until you empty it.";
  $("#aside-empty").disabled = !i.files;
  S.aside = i;
}
$("#aside-open").onclick = () => api("reveal", { path: S.aside ? S.aside.folder : S.boot.paths.data });
$("#aside-empty").onclick = async () => {
  const i = S.aside;
  const ok = await confirmBox("Empty Set Aside?", `<b>This permanently deletes ${i.files} file${i.files === 1 ? "" : "s"} (${fmtSize(i.size)}).</b> It can't be undone, and History can no longer bring these files back.`, "Delete for good", true);
  if (!ok) return;
  const r = await api("empty_set_aside");
  toast(`Deleted ${r.deleted} files, ${fmtSize(r.freed)} freed`);
  loadAsideInfo();
};

// ------------------------------------------------------------------ history
async function loadHistory() {
  const r = await api("history");
  $("#history-list").innerHTML = r.items.length ? r.items.map((h) => `
    <div class="hist ${h.undone ? "undone" : ""}">
      <div><b>${esc(h.title)}</b><div class="muted small">${new Date(h.time * 1000).toLocaleString()}, ${h.count} change${h.count === 1 ? "" : "s"}${h.undone ? ", undone" : ""}</div></div>
      ${h.undone ? "" : `<button class="btn ghost small" data-undo="${h.id}">Undo</button>`}
    </div>`).join("") : `<div class="empty"><h3>No changes yet</h3><p>When Hearthkeep moves files, each step shows up here.</p></div>`;
  $$("[data-undo]").forEach((b) => (b.onclick = async () => {
    const ok = await confirmBox("Undo this change?", "Files go back where they were. Anything Hearthkeep unpacked moves to Set Aside.", "Undo");
    if (!ok) return;
    const res = await api("undo", { id: b.dataset.undo });
    toast(res.ok ? "Undone" : (res.problems || [res.error]).join(" "), !res.ok);
    loadHistory(); rescan(true);
  }));
}

// ------------------------------------------------------------------ settings
function setSeg(name, value) {
  $$(`.seg[data-name="${name}"] button`).forEach((b) => b.classList.toggle("on", b.dataset.v === value));
}
function segValue(name) {
  const on = $(`.seg[data-name="${name}"] button.on`);
  return on ? on.dataset.v : S.boot.settings[name];
}
$$(".seg[data-name] button").forEach((b) => (b.onclick = () => {
  setSeg(b.parentElement.dataset.name, b.dataset.v);
  if (b.parentElement.dataset.name === "packs_mode") drawPacks();
}));

function drawInboxList() {
  const list = S.draftInbox;
  $("#inbox-list").innerHTML = list.length ? list.map((p, i) => `<div class="folder-item"><span>${esc(p)}</span>${list.length > 1 ? `<button type="button" class="btn link small" data-rm="${i}">Remove</button>` : ""}</div>`).join("")
    : `<div class="folder-item"><span>${esc(S.boot.paths.downloads)}</span><span class="muted small">(usual Downloads)</span></div>`;
  $$("#inbox-list [data-rm]").forEach((b) => (b.onclick = () => { S.draftInbox.splice(+b.dataset.rm, 1); drawInboxList(); }));
}
async function pickFolder(title, start) {
  const r = await api("pick_folder", { title, start });
  if (r.error) toast(r.error, true);
  return r.path;
}
$("#add-inbox").onclick = async () => {
  const p = await pickFolder("Choose a downloads folder to watch", S.boot.paths.downloads);
  if (p && !S.draftInbox.includes(p)) {
    if (!S.draftInbox.length) S.draftInbox.push(S.boot.paths.downloads);
    S.draftInbox.push(p); drawInboxList();
  }
};

function drawPacks() {
  const manual = segValue("packs_mode") === "manual";
  const info = S.boot.packs;
  $("#packs-status").textContent = info.detected.length
    ? `Found ${info.detected.length} packs in ${info.game_dir}.`
    : "Hearthkeep couldn't find your game folder, so it can't see your packs. Set the game install folder above, or tick your packs by hand.";
  const owned = new Set(manual ? (S.draftPacks || S.boot.settings.owned_packs) : info.detected);
  $("#packs-grid").classList.toggle("locked", !manual);
  $("#packs-grid").innerHTML = info.all.map((p) => `<label><input type="checkbox" value="${p.code}" ${owned.has(p.code) ? "checked" : ""}> ${esc(p.name)} <span class="code">${p.code}</span></label>`).join("");
  $$("#packs-grid input").forEach((c) => (c.onchange = () => { S.draftPacks = $$("#packs-grid input:checked").map((x) => x.value); }));
}

function fillSettings() {
  const s = S.boot.settings, f = $("#settings-form");
  for (const k of ["sims_dir", "game_dir", "script_folder", "curseforge_api_key", "registry_url"]) f[k].value = s[k] || "";
  for (const k of ["auto_sort", "use_creator_subfolders", "cas_subfolders", "show_shelf", "reduce_motion", "check_updates_on_open", "check_app_updates", "guard_game_running"]) f[k].checked = !!s[k];
  S.draftRules = JSON.parse(JSON.stringify(s.sort_rules || []));
  drawRules();
  api("mods_folders").then((r) => { $("#dl-rule-folders").innerHTML = r.items.map((x) => `<option value="${esc(x)}">`).join(""); });
  f.start_page.value = s.start_page;
  for (const [k, v] of Object.entries(s.category_folders)) if (f["cat_" + k]) f["cat_" + k].value = v;
  f.sims_dir.placeholder = S.boot.paths.sims;
  f.backup_dir.value = s.backup_dir || "";
  api("quick_backup_status").then((b) => { f.backup_dir.placeholder = b.default_folder; });
  f.bk_saves.checked = (s.backup_include || []).includes("saves");
  f.bk_tray.checked = (s.backup_include || []).includes("tray");
  f.game_dir.placeholder = S.boot.packs.game_dir || "Not found yet";
  setSeg("theme", s.theme); setSeg("text_size", s.text_size); setSeg("packs_mode", s.packs_mode);
  S.draftInbox = [...(s.inbox_dirs || [])];
  S.draftPacks = null;
  drawInboxList(); drawPacks();
  $("#data-path").textContent = `Hearthkeep keeps its files in ${S.boot.paths.data}`;
}
$("#settings-form").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target;
  const cats = {};
  for (const k of Object.keys(S.boot.settings.category_folders)) cats[k] = f["cat_" + k].value.trim() || S.boot.settings.category_folders[k];
  const patch = {
    sims_dir: f.sims_dir.value.trim(), game_dir: f.game_dir.value.trim(), inbox_dirs: S.draftInbox,
    script_folder: f.script_folder.value.trim() || "Script Mods", curseforge_api_key: f.curseforge_api_key.value.trim(),
    registry_url: f.registry_url.value.trim(), start_page: f.start_page.value, category_folders: cats,
    theme: segValue("theme"), text_size: segValue("text_size"), packs_mode: segValue("packs_mode"),
  };
  for (const k of ["auto_sort", "use_creator_subfolders", "cas_subfolders", "show_shelf", "reduce_motion", "check_updates_on_open", "check_app_updates", "guard_game_running"]) patch[k] = f[k].checked;
  patch.sort_rules = S.draftRules;
  patch.backup_dir = f.backup_dir.value.trim();
  patch.backup_include = [f.bk_saves.checked && "saves", f.bk_tray.checked && "tray"].filter(Boolean);
  if (S.draftPacks) patch.owned_packs = S.draftPacks;
  await saveSettings(patch);
  S.boot = await api("bootstrap");
  applyLook(); fillSettings(); rescan(true);
};
$("#rerun-welcome").onclick = () => showWelcome();
$("#pick-backup").onclick = async () => {
  const f = $("#settings-form");
  const p = await pickFolder("Choose where quick backups go", f.backup_dir.value || f.backup_dir.placeholder);
  if (p) f.backup_dir.value = p;
};

function drawRules() {
  const rules = S.draftRules || [];
  $("#rules-list").innerHTML = rules.length ? rules.map((r, i) => `
    <div class="rule"><span>${r.match === "creator" ? "Creator is" : "Name contains"} <b>${esc(r.text)}</b> → <span class="path">Mods/${esc(r.folder)}</span></span>
    <button type="button" class="btn link small" data-rm-rule="${i}">Remove</button></div>`).join("")
    : `<p class="muted small">No rules yet.</p>`;
  $$("[data-rm-rule]").forEach((b) => (b.onclick = () => { S.draftRules.splice(+b.dataset.rmRule, 1); drawRules(); }));
}
$("#r-add").onclick = () => {
  const text = $("#r-text").value.trim(), folder = $("#r-folder").value.trim().replace(/^Mods[\/]/i, "");
  if (!text || !folder) return toast("Fill in both boxes", true);
  S.draftRules.unshift({ match: $("#r-match").value, text, folder });
  $("#r-text").value = ""; $("#r-folder").value = "";
  drawRules();
  toast("Rule added. Press Save settings to keep it.");
};

// ------------------------------------------------------------------ welcome
let wStep = 0;
const W = {};
function showWelcome() {
  wStep = 0;
  W.inbox = [...(S.boot.settings.inbox_dirs || [])];
  if (!W.inbox.length) W.inbox = [S.boot.paths.downloads];
  W.theme = S.boot.settings.theme;
  $("#welcome").hidden = false;
  drawWelcome();
}
function drawWelcome() {
  $$("#w-steps i").forEach((el, i) => el.classList.toggle("on", i <= wStep));
  $("#w-back").style.visibility = wStep ? "visible" : "hidden";
  $("#w-next").textContent = wStep === 3 ? "Start using Hearthkeep" : "Next";
  const b = $("#w-body");
  const p = S.boot.paths;
  if (wStep === 0) {
    b.innerHTML = `<h1>Welcome to Hearthkeep</h1>
      <p class="lede">A calm home for your mods and CC. First, let's find your Sims 4 folder.</p>
      <div class="status-line"><span class="dot ${p.mods_exists ? "ok" : "high"}"></span><span>${p.mods_exists ? `Found your Mods folder at <span class="path">${esc(p.mods)}</span>` : `No Mods folder at <span class="path">${esc(p.mods)}</span> yet`}</span></div>
      ${p.mods_exists ? `<p class="muted small" style="margin:0 0 12px">Already have lots of mods? After setup, open Tidy Up and Hearthkeep will organize them for you, showing every move first.</p>` : ""}
      <div class="actions">${p.mods_exists ? "" : `<button class="btn primary small" id="w-create">Create it for me</button>`}
      <button class="btn ghost small" id="w-choose-sims">Use a different Sims 4 folder</button></div>`;
    if ($("#w-create")) $("#w-create").onclick = async () => { await api("create_mods"); S.boot = await api("bootstrap"); drawWelcome(); };
    $("#w-choose-sims").onclick = async () => {
      const path = await pickFolder("Choose your The Sims 4 folder (the one with Mods and saves)", p.sims);
      if (path) { await saveSettings({ sims_dir: path }, true); S.boot = await api("bootstrap"); drawWelcome(); }
    };
  } else if (wStep === 1) {
    b.innerHTML = `<h1>Where do your downloads land?</h1>
      <p class="lede">Hearthkeep watches these folders for new mods and CC, then sorts them into the right place in Mods. Most people use their normal Downloads folder. You can add a separate Sims folder too.</p>
      <div class="folder-list" id="w-inbox"></div>
      <div class="actions" style="margin-top:10px"><button class="btn ghost small" id="w-add">Add a folder</button></div>`;
    const draw = () => {
      $("#w-inbox").innerHTML = W.inbox.map((x, i) => `<div class="folder-item"><span>${esc(x)}</span>${W.inbox.length > 1 ? `<button class="btn link small" data-i="${i}">Remove</button>` : ""}</div>`).join("");
      $$("#w-inbox [data-i]").forEach((btn) => (btn.onclick = () => { W.inbox.splice(+btn.dataset.i, 1); draw(); }));
    };
    draw();
    $("#w-add").onclick = async () => { const path = await pickFolder("Choose a downloads folder", p.downloads); if (path && !W.inbox.includes(path)) { W.inbox.push(path); draw(); } };
  } else if (wStep === 2) {
    const pk = S.boot.packs;
    b.innerHTML = `<h1>Your packs</h1>
      <p class="lede">${pk.detected.length ? `Hearthkeep found ${pk.detected.length} packs installed. It uses this to warn you when a mod needs a pack you don't have.` : "Hearthkeep couldn't find your game folder, so it can't see your packs yet. You can tick them in Settings, under Packs, any time."}</p>
      ${pk.detected.length ? `<div class="chips">${pk.detected.map((c) => `<span class="chip">${esc(packName(c))}</span>`).join("")}</div>` : ""}`;
  } else {
    const sw = (bg, books) => `<div class="swatch" style="background:${bg}">${books.map((c, i) => `<i style="background:${c};height:${30 + (i * 13) % 26}px"></i>`).join("")}</div>`;
    b.innerHTML = `<h1>Pick your look</h1><p class="lede">You can change this any time from the sidebar or Settings.</p>
      <div class="theme-pick">
        <button data-t="light">${sw("#FBF7F1", ["#2F4A3A", "#B98276", "#8FA584", "#C9A24E"])}<span>Light</span></button>
        <button data-t="dark">${sw("#1B1814", ["#577F66", "#B98276", "#8FA584", "#D9B35F"])}<span>Dark</span></button>
        <button data-t="system">${sw("linear-gradient(90deg,#FBF7F1 50%,#1B1814 50%)", ["#2F4A3A", "#B98276", "#577F66", "#D9B35F"])}<span>Match my computer</span></button>
      </div>`;
    const mark = () => $$(".theme-pick button").forEach((x) => x.classList.toggle("on", x.dataset.t === W.theme));
    mark();
    $$(".theme-pick button").forEach((x) => (x.onclick = async () => { W.theme = x.dataset.t; mark(); await saveSettings({ theme: W.theme }, true); }));
  }
}
$("#w-back").onclick = () => { wStep = Math.max(0, wStep - 1); drawWelcome(); };
$("#w-next").onclick = async () => {
  if (wStep < 3) { wStep++; drawWelcome(); return; }
  const home = S.boot.paths.downloads;
  const inbox = W.inbox.length === 1 && W.inbox[0] === home ? [] : W.inbox;
  await saveSettings({ inbox_dirs: inbox, theme: W.theme, first_run_done: true }, true);
  S.boot = await api("bootstrap");
  $("#welcome").hidden = true;
  await rescan(true);
  loadInbox();
};

// ------------------------------------------------------------------ app updates
function aboutLine() {
  const b = S.boot;
  $("#about-version").textContent = `Version ${b.version}` +
    (b.frozen ? "" : ". You're running it from the code files, so updates come from GitHub by hand.");
}

function showAppUpdate(info, quiet) {
  const box = $("#app-update-banner"), status = $("#about-status");
  if (!info || info.error) {
    status.textContent = quiet ? "" : `Couldn't check for updates: ${(info && info.error) || "no connection"}.`;
    return;
  }
  if (!info.available) { box.innerHTML = ""; status.textContent = quiet ? "" : `You have the newest version (${S.boot.version}).`; return; }
  const notes = info.notes ? `<details><summary>What's new</summary><div class="small pre">${esc(info.notes)}</div></details>` : "";
  let action;
  if (info.kind === "code" && S.boot.frozen) action = `<button class="btn primary small" id="upd-go">Update now</button>`;
  else action = `<a class="btn primary small" href="${esc((info.kind === "full" && info.installer) || info.page || S.boot.releases)}" target="_blank" rel="noopener">Get it from GitHub</a>`;
  const why = info.kind === "full" ? " This one needs the new installer, since the app itself changed."
    : !S.boot.frozen ? " Download the new version and replace your files." : " It's a small download and your mods aren't touched.";
  box.innerHTML = `<div class="banner"><div class="moon">☾</div>
    <div class="grow"><p><b>Hearthkeep ${esc(info.latest)} is ready.</b>${why}</p>${notes}</div>
    <div class="actions" id="upd-actions">${action}</div></div>`;
  status.textContent = `Version ${info.latest} is available.`;
  const go = $("#upd-go");
  if (go) go.onclick = async () => {
    go.disabled = true; go.textContent = "Downloading…";
    const r = await api("app_update_install");
    if (!r.ok) { go.disabled = false; go.textContent = "Try again"; toast(r.error || "The update didn't download.", true); return; }
    $("#upd-actions").innerHTML = `<span class="small">Updated. Restart to start using it.</span>
      <button class="btn primary small" id="upd-restart">Restart Hearthkeep</button>`;
    $("#upd-restart").onclick = () => { api("app_restart").catch(() => {}); document.body.innerHTML = "<p style='padding:3rem'>Restarting…</p>"; };
  };
}

async function checkAppUpdate(quiet = false) {
  if (!quiet) $("#about-status").textContent = "Checking…";
  try { showAppUpdate(await api("app_update_check"), quiet); }
  catch (e) { showAppUpdate({ error: String(e.message || e) }, quiet); }
}
$("#about-check").onclick = () => checkAppUpdate(false);

// ------------------------------------------------------------------ start
$("#btn-rescan").onclick = () => rescan();
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") { closeDrawer(); if (!$("#modal").hidden) $("#modal-cancel").click(); }
});

(async function start() {
  S.boot = await api("bootstrap");
  applyLook();
  await rescan(true);
  S.inbox = await api("inbox");
  renderInbox();
  if (!S.boot.settings.first_run_done) showWelcome();
  else if (S.boot.settings.start_page !== "home") go(S.boot.settings.start_page);
  if (S.boot.settings.check_updates_on_open) checkAll(true);
  aboutLine();
  if (S.boot.settings.check_app_updates !== false) checkAppUpdate(true);
  setInterval(() => api("ping").catch(() => {}), 10000);
  // Keep an eye on downloads while the app is open.
  setInterval(async () => {
    const before = (S.inbox?.items || []).map((i) => i.id);
    const fresh = await api("inbox").catch(() => null);
    if (!fresh) return;
    const after = fresh.items.map((i) => i.id);
    if (after.join("|") !== before.join("|")) {
      S.inbox = fresh; renderInbox();
      await placeAwaitedHelpers(fresh.items);
      const newOnes = after.filter((id) => !before.includes(id));
      if (newOnes.length) toast(`${newOnes.length} new download${newOnes.length > 1 ? "s" : ""} in Arrivals`);
      if (S.boot.settings.auto_sort) loadInbox();
    }
  }, 6000);
})();
