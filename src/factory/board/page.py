"""The board's single-page UI (vanilla HTML/JS, served by board.server)."""

PAGE_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Factory Board</title>
<style>
  :root {
    --bg: #101418; --panel: #1a2026; --panel2: #232b33; --line: #2e3942;
    --text: #dce5ec; --dim: #8a99a6; --accent: #4cc38a; --warn: #e5b567;
    --bad: #e06c75; --info: #61afef;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text);
         font: 14px/1.45 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
  header.top { padding: 14px 22px; border-bottom: 1px solid var(--line);
               display: flex; align-items: baseline; gap: 12px; }
  header.top h1 { margin: 0; font-size: 17px; letter-spacing: .4px; }
  header.top .sub { color: var(--dim); font-size: 12px; }
  main { padding: 18px 22px 60px; display: flex; flex-direction: column; gap: 26px; }
  .project { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; }
  .phead { padding: 14px 18px; border-bottom: 1px solid var(--line);
           display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; }
  .phead .pid { font-weight: 600; font-size: 15px; }
  .phead .intent { color: var(--dim); font-style: italic; }
  .badge { padding: 2px 9px; border-radius: 20px; font-size: 11px; text-transform: uppercase;
           letter-spacing: .6px; border: 1px solid var(--line); color: var(--dim); }
  .badge.phase { color: var(--info); border-color: var(--info); }
  .badge.live { color: var(--accent); border-color: var(--accent); }
  .badge.paused { color: var(--warn); border-color: var(--warn); }
  .budget { color: var(--dim); font-size: 12px; margin-left: auto; }
  .toggle { display: flex; align-items: center; gap: 7px; font-size: 12.5px; color: var(--dim);
            cursor: pointer; user-select: none; }
  .toggle input { accent-color: var(--accent); width: 15px; height: 15px; cursor: pointer; }
  .pbody { padding: 16px 18px; display: flex; flex-direction: column; gap: 18px; }
  .gates { border: 1px solid var(--warn); border-radius: 8px; padding: 10px 14px;
           background: rgba(229,181,103,.06); }
  .gates h3 { margin: 0 0 8px; font-size: 12px; text-transform: uppercase;
              letter-spacing: .8px; color: var(--warn); }
  .gate { display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
          padding: 7px 0; border-top: 1px dotted var(--line); }
  .gate:first-of-type { border-top: none; }
  .gate .gsub { flex: 1 1 320px; }
  .gate .gid { color: var(--dim); font-size: 12px; margin-right: 6px; }
  .gate input[type=text] { background: var(--bg); color: var(--text); border: 1px solid var(--line);
                           border-radius: 6px; padding: 5px 8px; width: 210px; }
  button { border: 1px solid var(--line); border-radius: 6px; padding: 5px 12px;
           background: var(--panel2); color: var(--text); cursor: pointer; font-size: 12.5px; }
  button.ok { border-color: var(--accent); color: var(--accent); }
  button.no { border-color: var(--bad); color: var(--bad); }
  button:hover { filter: brightness(1.25); }
  .cols { display: grid; grid-template-columns: repeat(5, minmax(150px, 1fr)); gap: 12px; }
  .col { background: var(--panel2); border-radius: 8px; padding: 10px; min-height: 90px; }
  .col h4 { margin: 0 0 8px; font-size: 11px; text-transform: uppercase; letter-spacing: .8px;
            color: var(--dim); display: flex; justify-content: space-between; }
  .card { background: var(--panel); border: 1px solid var(--line);
          border-left: 3px solid var(--info);
          border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; }
  .card.done { border-left-color: var(--accent); }
  .card.escalated { border-left-color: var(--bad); }
  .card.dropped { border-left-color: var(--dim); opacity: .65; }
  .card.in_progress { border-left-color: var(--warn); }
  .card .tid { font-size: 11.5px; color: var(--dim); }
  .card .ttl { font-size: 13px; margin: 2px 0 4px; }
  .card .meta { font-size: 11px; color: var(--dim); }
  .strip { display: flex; flex-wrap: wrap; gap: 10px; }
  .agent { background: var(--panel2); border: 1px solid var(--line); border-radius: 8px;
           padding: 8px 12px; min-width: 150px; }
  .agent .aname { font-weight: 600; font-size: 12.5px; }
  .agent .ainfo { color: var(--dim); font-size: 11.5px; margin-top: 2px; }
  details.events summary { cursor: pointer; color: var(--dim); font-size: 12.5px; }
  .evt { font-size: 12px; padding: 3px 0; border-bottom: 1px dotted var(--line);
         color: var(--dim); }
  .evt b { color: var(--text); font-weight: 500; }
  .evt .actor { color: var(--info); }
  .empty { color: var(--dim); padding: 40px; text-align: center; }
  .fbrow { display: flex; gap: 8px; }
  .fbrow input { flex: 1; background: var(--bg); color: var(--text); border: 1px solid var(--line);
                 border-radius: 6px; padding: 6px 9px; }
  h3.sect { margin: 0; font-size: 11px; text-transform: uppercase; letter-spacing: .8px;
            color: var(--dim); }
</style>
</head>
<body>
<header class="top">
  <h1>Factory Board</h1>
  <span class="sub">agent work per project &middot; refreshes automatically</span>
  <span class="sub" id="status"></span>
</header>
<main id="root"><div class="empty">loading&hellip;</div></main>
<script>
const COLS = [
  ["todo", "To do"], ["in_progress", "In progress"], ["done", "Done"],
  ["escalated", "Escalated"], ["dropped", "Dropped"],
];
const esc = s => String(s ?? "").replace(/[&<>"']/g,
  c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

async function post(path, body) {
  const res = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"},
                                 body: JSON.stringify(body)});
  const data = await res.json().catch(() => ({}));
  if (!res.ok) alert("action failed: " + (data.error || res.status));
  refresh();
}
function decideGate(pid, gid, approved) {
  const note = document.getElementById(`note-${pid}-${gid}`)?.value || "";
  post(`/api/projects/${pid}/gates/${gid}`, {approved, note});
}
function toggleApproval(pid, enabled) {
  post(`/api/projects/${pid}/ticket-approval`, {enabled});
}
function sendFeedback(pid) {
  const el = document.getElementById(`fb-${pid}`);
  if (!el || !el.value.trim()) return;
  post(`/api/projects/${pid}/feedback`, {text: el.value.trim()});
  el.value = "";
}

function ticketCard(t) {
  return `<div class="card ${t.status}">
    <span class="tid">${esc(t.id)} &middot; ${esc(t.story_id)}</span>
    <div class="ttl">${esc(t.title)}</div>
    <div class="meta">attempts ${t.attempts} &middot; review rounds ${t.review_rounds}</div>
  </div>`;
}

function render(projects) {
  if (!projects.length) {
    return `<div class="empty">No projects yet — run <code>factory submit "..."</code></div>`;
  }
  return projects.map(p => {
    const s = p.state, cfg = s.config, b = cfg.budget;
    const openGates = (s.gates || []).filter(g => g.status === "open");
    const cols = COLS.map(([key, label]) => {
      const cards = (s.tickets || []).filter(t => t.status === key);
      return `<div class="col"><h4>${label}<span>${cards.length}</span></h4>
              ${cards.map(ticketCard).join("")}</div>`;
    }).join("");
    const agents = (p.agents || []).map(a => `
      <div class="agent"><div class="aname">${esc(a.role)}</div>
      <div class="ainfo">${a.tasks} task(s) &middot; $${a.usd.toFixed(4)}</div>
      <div class="ainfo">last: ${esc(a.last_task)}</div></div>`).join("")
      || `<span class="sub" style="color:var(--dim)">no agent activity yet</span>`;
    const gates = openGates.length ? `<div class="gates">
      <h3>Waiting on you (${openGates.length})</h3>
      ${openGates.map(g => `<div class="gate">
        <span class="gsub"><span class="gid">${esc(g.id)} &middot; ${esc(g.kind)}</span>
          ${esc(g.subject)}</span>
        <input type="text" id="note-${esc(s.id)}-${esc(g.id)}" placeholder="note (optional)">
        <button class="ok" onclick="decideGate('${esc(s.id)}','${esc(g.id)}',true)">Approve</button>
        <button class="no" onclick="decideGate('${esc(s.id)}','${esc(g.id)}',false)">Reject</button>
      </div>`).join("")}</div>` : "";
    const events = (p.events || []).map(e => `<div class="evt">
      <b>${esc(e.kind)}</b> <span class="actor">[${esc(e.actor)}]</span>
      ${esc(e.message)}</div>`).join("");
    return `<section class="project">
      <div class="phead">
        <span class="pid">${esc(s.id)}</span>
        <span class="intent">&ldquo;${esc(s.intent)}&rdquo;</span>
        <span class="badge phase">${esc(s.phase)}</span>
        ${s.paused ? '<span class="badge paused">paused</span>' : ""}
        ${p.live ? '<span class="badge live">live</span>' : '<span class="badge">snapshot</span>'}
        <label class="toggle"><input type="checkbox" ${cfg.require_ticket_approval ? "checked" : ""}
          ${p.live ? "" : "disabled"}
          onchange="toggleApproval('${esc(s.id)}', this.checked)">every ticket needs
          my approval</label>
        <span class="budget">increment ${s.increment} &middot;
          budget $${b.spent_usd.toFixed(2)} / $${b.max_usd.toFixed(2)}</span>
      </div>
      <div class="pbody">
        ${gates}
        <div class="cols">${cols}</div>
        <h3 class="sect">Agents</h3>
        <div class="strip">${agents}</div>
        ${p.live ? `<div class="fbrow">
          <input type="text" id="fb-${esc(s.id)}"
                 placeholder="customer feedback for the next increment&hellip;"
                 onkeydown="if(event.key==='Enter')sendFeedback('${esc(s.id)}')">
          <button onclick="sendFeedback('${esc(s.id)}')">Send</button></div>` : ""}
        <details class="events"><summary>activity log (${(p.events || []).length} recent)</summary>
          ${events}</details>
      </div>
    </section>`;
  }).join("");
}

let openLogs = new Set();
async function refresh() {
  // don't clobber a note the human is typing
  const active = document.activeElement;
  const typing = active && (active.tagName === "INPUT" || active.tagName === "TEXTAREA");
  if (typing && active.value) return;
  try {
    const res = await fetch("/api/projects");
    const data = await res.json();
    document.querySelectorAll("details.events[open]").forEach(d =>
      openLogs.add(d.closest("section")?.querySelector(".pid")?.textContent));
    document.getElementById("root").innerHTML = render(data.projects || []);
    document.querySelectorAll("section.project").forEach(sec => {
      if (openLogs.has(sec.querySelector(".pid")?.textContent))
        sec.querySelector("details.events")?.setAttribute("open", "");
    });
    document.getElementById("status").textContent =
      "updated " + new Date().toLocaleTimeString();
  } catch (e) {
    document.getElementById("status").textContent = "refresh failed: " + e;
  }
}
refresh();
setInterval(refresh, 2500);
</script>
</body>
</html>
"""
