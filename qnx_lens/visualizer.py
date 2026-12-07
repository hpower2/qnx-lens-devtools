"""Self-contained interactive dark-mode HTML5 Trace & Real-Time Audit Dashboard for QNX 8.0."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, Optional

from qnx_lens.models import AuditReport


def render_html_report(report: AuditReport, diff_data: Optional[Dict[str, Any]] = None) -> str:
    """Render a standalone, offline-ready interactive HTML5 dashboard for a QNX 8.0 AuditReport."""
    data_json = json.dumps(report.to_dict()).replace("</", "<\\/")
    diff_json = json.dumps(diff_data).replace("</", "<\\/") if diff_data else "null"
    status_color = {
        "PASS": "#22c55e",
        "WARN": "#f59e0b",
        "FAIL": "#ef4444",
    }.get(report.status, "#38bdf8")

    title_os = html.escape(f"{report.target_os} ({report.target_arch})")
    bundle_esc = html.escape(report.bundle_path)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>QNX-Lens — Real-Time Trace &amp; Diagnostics Dashboard</title>
<style>
  :root {{
    --bg: #0b1020;
    --panel: #121a2e;
    --panel2: #18233d;
    --border: #253456;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --green: #22c55e;
    --amber: #f59e0b;
    --red: #ef4444;
    --purple: #a78bfa;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
  }}
  header {{
    background: linear-gradient(135deg, #0f172a 0%, #172554 100%);
    border-bottom: 1px solid var(--border);
    padding: 20px 28px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 16px;
  }}
  .brand h1 {{ margin: 0; font-size: 22px; letter-spacing: 0.3px; }}
  .brand .sub {{ color: var(--muted); font-size: 13px; margin-top: 2px; }}
  .badge {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 8px 16px;
    border-radius: 999px;
    font-weight: 700;
    font-size: 14px;
    background: rgba(255,255,255,0.06);
    border: 1px solid {status_color};
    color: {status_color};
  }}
  .container {{ max-width: 1380px; margin: 0 auto; padding: 22px 24px 48px; }}
  .grid-4 {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 14px;
    margin-bottom: 20px;
  }}
  .card {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px 18px;
    margin-bottom: 18px;
  }}
  .kpi-label {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.6px; }}
  .kpi-val {{ font-size: 26px; font-weight: 700; margin-top: 4px; }}
  .kpi-sub {{ font-size: 12px; color: var(--muted); margin-top: 2px; }}
  h2 {{
    margin: 0 0 12px;
    font-size: 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .controls {{
    display: flex;
    gap: 8px;
    align-items: center;
    flex-wrap: wrap;
  }}
  button {{
    background: var(--panel2);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 12px;
    cursor: pointer;
  }}
  button:hover {{ border-color: var(--accent); color: var(--accent); }}
  #timeline-wrap {{
    position: relative;
    background: #070b16;
    border: 1px solid var(--border);
    border-radius: 8px;
    overflow: hidden;
  }}
  canvas {{ display: block; width: 100%; height: 290px; cursor: crosshair; }}
  #tooltip {{
    position: absolute;
    pointer-events: none;
    display: none;
    background: rgba(15, 23, 42, 0.96);
    border: 1px solid var(--accent);
    border-radius: 6px;
    padding: 8px 10px;
    font-size: 12px;
    color: var(--text);
    z-index: 20;
    max-width: 320px;
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid var(--border);
  }}
  th {{ color: var(--muted); font-weight: 600; font-size: 12px; text-transform: uppercase; }}
  .pill {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
  }}
  .pill-red {{ background: rgba(239,68,68,0.18); color: #fca5a5; }}
  .pill-amber {{ background: rgba(245,158,11,0.18); color: #fcd34d; }}
  .pill-green {{ background: rgba(34,197,94,0.18); color: #86efac; }}
  .pill-blue {{ background: rgba(56,189,248,0.18); color: #7dd3fc; }}
  .rec-item {{
    background: var(--panel2);
    border-left: 3px solid var(--accent);
    padding: 10px 14px;
    border-radius: 6px;
    margin-bottom: 10px;
    font-size: 13px;
  }}
  .rec-item.crit {{ border-left-color: var(--red); }}
  .bar-track {{
    width: 140px;
    height: 8px;
    background: #1e293b;
    border-radius: 4px;
    overflow: hidden;
    display: inline-block;
    vertical-align: middle;
    margin-right: 6px;
  }}
  .bar-fill {{ height: 100%; border-radius: 4px; }}
  .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }}
  @media (max-width: 920px) {{ .two-col {{ grid-template-columns: 1fr; }} }}
  code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; color: #7dd3fc; }}
</style>
</head>
<body>
<header>
  <div class="brand">
    <h1>QNX-Lens — QNX SDP 8.0 Real-Time Trace &amp; Latency Auditor</h1>
    <div class="sub">Target: <code>{title_os}</code> &nbsp;|&nbsp; Bundle: <code>{bundle_esc}</code></div>
  </div>
  <div class="badge">
    <span>{report.status}</span>
    <span>&bull;</span>
    <span>Score {report.health_score}/100</span>
  </div>
</header>

<div class="container">
  <div class="grid-4" id="kpi-grid"></div>

  <div id="diff-banner" class="card" style="display:none;"></div>

  <div class="card">
    <h2>
      <span>Interactive QNX Kernel Trace Timeline (CPU Swimlanes &amp; Priority Inversion Bands)</span>
      <span class="controls">
        <button id="btn-zoom-in">Zoom In (+)</button>
        <button id="btn-zoom-out">Zoom Out (-)</button>
        <button id="btn-reset">Reset View</button>
      </span>
    </h2>
    <div id="timeline-wrap">
      <canvas id="timeline" width="1320" height="290"></canvas>
      <div id="tooltip"></div>
    </div>
    <div style="font-size:12px; color:var(--muted); margin-top:8px;">
      Tip: Hover over events to inspect exact QNX <code>ClockCycles</code> timestamp, CPU, thread priority, and event class. Red shaded regions mark detected unbounded Priority Inversion windows.
    </div>
  </div>

  <div class="card">
    <h2>Actionable QNX 8.0 Engineering Recommendations</h2>
    <div id="recs"></div>
  </div>

  <div class="card">
    <h2>Detected Priority Inversions</h2>
    <div id="inversions-table"></div>
  </div>

  <div class="card">
    <h2>Per-Thread Dispatch Latency &amp; Real-Time Jitter</h2>
    <div id="threads-table"></div>
  </div>

  <div class="two-col">
    <div class="card">
      <h2>QNX MsgSend / MsgReply IPC Bottlenecks</h2>
      <div id="ipc-table"></div>
    </div>
    <div class="card">
      <h2>ISR Latency &amp; Interrupt Storm Audit</h2>
      <div id="isr-table"></div>
    </div>
  </div>

  <div class="two-col">
    <div class="card">
      <h2>pidin Blocked-On Dependency Chains</h2>
      <div id="chains-box"></div>
    </div>
    <div class="card">
      <h2>Correlated slog2info Anomalies</h2>
      <div id="slog2-table"></div>
    </div>
  </div>
</div>

<script>
const REPORT = {data_json};
const DIFF = {diff_json};

function esc(s) {{
  return String(s ?? "").replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[c]));
}}

// 1. KPI Cards
const maxDisp = REPORT.thread_stats.reduce((m, t) => Math.max(m, t.dispatch_max_us), 0);
const invCount = REPORT.priority_inversions.length;
const invTotal = REPORT.priority_inversions.reduce((s, i) => s + i.duration_us, 0);
const maxIsr = REPORT.isr_stats.reduce((m, i) => Math.max(m, i.max_us), 0);

const kpis = [
  {{ label: "Real-Time Health Score", val: REPORT.health_score + "/100", sub: "Status: " + REPORT.status, color: REPORT.status === "PASS" ? "var(--green)" : (REPORT.status === "WARN" ? "var(--amber)" : "var(--red)") }},
  {{ label: "Priority Inversions", val: String(invCount), sub: invCount ? (invTotal.toFixed(1) + " µs total blocked") : "Zero inversions detected", color: invCount ? "var(--red)" : "var(--green)" }},
  {{ label: "Worst Dispatch Latency", val: maxDisp.toFixed(1) + " µs", sub: "SLA budget: " + REPORT.thresholds.max_dispatch_us + " µs", color: maxDisp > REPORT.thresholds.max_dispatch_us ? "var(--red)" : "var(--green)" }},
  {{ label: "Worst ISR Duration", val: maxIsr.toFixed(1) + " µs", sub: "SLA budget: " + REPORT.thresholds.max_isr_us + " µs", color: maxIsr > REPORT.thresholds.max_isr_us ? "var(--amber)" : "var(--green)" }},
  {{ label: "Trace Events Parsed", val: String(REPORT.total_events), sub: (REPORT.trace_duration_us / 1000).toFixed(2) + " ms across " + REPORT.num_cpus + " CPU(s)", color: "var(--accent)" }},
];

document.getElementById("kpi-grid").innerHTML = kpis.map(k => `
  <div class="card" style="margin-bottom:0;">
    <div class="kpi-label">${{esc(k.label)}}</div>
    <div class="kpi-val" style="color:${{k.color}};">${{esc(k.val)}}</div>
    <div class="kpi-sub">${{esc(k.sub)}}</div>
  </div>
`).join("");

// 2. Optional Before/After Diff Banner
if (DIFF) {{
  const el = document.getElementById("diff-banner");
  el.style.display = "block";
  const color = DIFF.verdict === "IMPROVED" ? "var(--green)" : (DIFF.verdict === "REGRESSION" ? "var(--red)" : "var(--accent)");
  el.innerHTML = `
    <h2><span>Before vs. After Regression Comparison</span><span class="pill pill-green" style="color:${{color}};">${{esc(DIFF.verdict)}}</span></h2>
    <div style="font-size:13px; color:var(--muted);">
      Health Score: <b>${{DIFF.health_score.baseline}} &rarr; ${{DIFF.health_score.candidate}} (${{DIFF.health_score.delta >= 0 ? "+" : ""}}${{DIFF.health_score.delta}})</b> &nbsp;|&nbsp;
      Priority Inversions: <b>${{DIFF.priority_inversions.baseline_count}} &rarr; ${{DIFF.priority_inversions.candidate_count}}</b> &nbsp;|&nbsp;
      Worst Dispatch Max: <b>${{DIFF.worst_dispatch_max_us.baseline}} µs &rarr; ${{DIFF.worst_dispatch_max_us.candidate}} µs</b> &nbsp;|&nbsp;
      Worst IPC Max: <b>${{DIFF.worst_ipc_max_us.baseline}} µs &rarr; ${{DIFF.worst_ipc_max_us.candidate}} µs</b>
    </div>
  `;
}}

// 3. Recommendations
document.getElementById("recs").innerHTML = REPORT.recommendations.map(r => `
  <div class="rec-item ${{r.includes("PRIORITY INVERSION") || r.includes("DEADLOCK") ? "crit" : ""}}">${{esc(r)}}</div>
`).join("");

// 4. Priority Inversions Table
if (!REPORT.priority_inversions.length) {{
  document.getElementById("inversions-table").innerHTML = `<div style="color:var(--green); font-size:13px;">No priority inversions detected in this QNX 8.0 trace.</div>`;
}} else {{
  document.getElementById("inversions-table").innerHTML = `
    <table>
      <thead><tr><th>Severity</th><th>Window (µs)</th><th>Duration</th><th>High-Prio Blocked</th><th>Low Holder</th><th>Medium Preemptor</th><th>Sync</th></tr></thead>
      <tbody>
        ${{REPORT.priority_inversions.map(i => `
          <tr>
            <td><span class="pill pill-red">${{esc(i.severity)}}</span></td>
            <td>${{i.start_us.toFixed(1)}} &ndash; ${{i.end_us.toFixed(1)}}</td>
            <td><b>${{i.duration_us.toFixed(1)}} µs</b></td>
            <td>${{esc(i.high_thread)}} <span class="pill pill-blue">P${{i.high_prio}}</span></td>
            <td>${{esc(i.low_holder_thread)}} <span class="pill pill-amber">P${{i.low_holder_prio}}</span></td>
            <td>${{esc(i.medium_preemptor_thread)}} <span class="pill pill-red">P${{i.medium_preemptor_prio}}</span></td>
            <td><code>${{esc(i.sync_object)}}</code></td>
          </tr>
        `).join("")}}
      </tbody>
    </table>
  `;
}}

// 5. Threads Table
const maxP99 = Math.max(REPORT.thresholds.max_dispatch_us, ...REPORT.thread_stats.map(t => t.dispatch_max_us), 1);
document.getElementById("threads-table").innerHTML = `
  <table>
    <thead><tr><th>Process (PID:TID)</th><th>Prio</th><th>Runs</th><th>CPU (µs)</th><th>p50 (µs)</th><th>p99 (µs)</th><th>Max (µs)</th><th>SLA Bar</th><th>Misses</th></tr></thead>
    <tbody>
      ${{REPORT.thread_stats.map(t => {{
        const pct = Math.min(100, (t.dispatch_max_us / maxP99) * 100);
        const col = t.deadline_misses > 0 ? "var(--red)" : "var(--green)";
        return `
          <tr>
            <td><b>${{esc(t.process_name)}}</b> <code>(${{t.pid}}:${{t.tid}})</code></td>
            <td><span class="pill pill-blue">${{t.priority}}</span></td>
            <td>${{t.run_count}}</td>
            <td>${{t.total_cpu_us.toFixed(1)}}</td>
            <td>${{t.dispatch_p50_us.toFixed(1)}}</td>
            <td>${{t.dispatch_p99_us.toFixed(1)}}</td>
            <td><b>${{t.dispatch_max_us.toFixed(1)}}</b></td>
            <td><span class="bar-track"><span class="bar-fill" style="width:${{pct}}%;background:${{col}};"></span></span></td>
            <td>${{t.deadline_misses > 0 ? `<span class="pill pill-red">${{t.deadline_misses}}</span>` : `<span class="pill pill-green">0</span>`}}</td>
          </tr>`;
      }}).join("")}}
    </tbody>
  </table>
`;

// 6. IPC Table
document.getElementById("ipc-table").innerHTML = REPORT.ipc_bottlenecks.length ? `
  <table>
    <thead><tr><th>Client &rarr; Server</th><th>Chan</th><th>Count</th><th>p95</th><th>Max</th><th>Status</th></tr></thead>
    <tbody>
      ${{REPORT.ipc_bottlenecks.map(b => `
        <tr>
          <td>${{esc(b.client_thread)}} &rarr; ${{esc(b.server_thread)}}</td>
          <td><code>${{esc(b.channel_id)}}</code></td>
          <td>${{b.count}}</td>
          <td>${{b.p95_us.toFixed(1)}} µs</td>
          <td><b>${{b.max_us.toFixed(1)}} µs</b></td>
          <td>${{b.exceeds_budget ? `<span class="pill pill-red">SLOW</span>` : `<span class="pill pill-green">OK</span>`}}</td>
        </tr>
      `).join("")}}
    </tbody>
  </table>
` : `<div style="color:var(--muted); font-size:13px;">No MsgSend/MsgReply IPC transactions recorded.</div>`;

// 7. ISR Table
document.getElementById("isr-table").innerHTML = REPORT.isr_stats.length ? `
  <table>
    <thead><tr><th>IRQ</th><th>Count</th><th>p95</th><th>Max</th><th>Rate</th><th>Status</th></tr></thead>
    <tbody>
      ${{REPORT.isr_stats.map(i => `
        <tr>
          <td><code>IRQ ${{i.irq}}</code></td>
          <td>${{i.count}}</td>
          <td>${{i.p95_us.toFixed(1)}} µs</td>
          <td><b>${{i.max_us.toFixed(1)}} µs</b></td>
          <td>${{i.rate_hz}} Hz</td>
          <td>${{(i.exceeds_budget || i.storm_detected) ? `<span class="pill pill-amber">OVERRUN</span>` : `<span class="pill pill-green">OK</span>`}}</td>
        </tr>
      `).join("")}}
    </tbody>
  </table>
` : `<div style="color:var(--muted); font-size:13px;">No interrupt events recorded.</div>`;

// 8. pidin Blocked Chains
document.getElementById("chains-box").innerHTML = REPORT.blocked_chains.length ? REPORT.blocked_chains.map(c => `
  <div class="rec-item ${{c.is_cycle ? "crit" : ""}}">
    <b>${{c.is_cycle ? "DEADLOCK CYCLE" : "Blocked Chain (depth " + c.depth + ")"}}:</b><br/>
    <code>${{c.chain.map(esc).join(" &rarr; ")}}</code>
  </div>
`).join("") : `<div style="color:var(--green); font-size:13px;">No blocked-on dependency chains detected in pidin snapshot.</div>`;

// 9. Correlated slog2
document.getElementById("slog2-table").innerHTML = REPORT.correlated_logs.length ? `
  <table>
    <thead><tr><th>Sev</th><th>Buffer</th><th>Message</th></tr></thead>
    <tbody>
      ${{REPORT.correlated_logs.map(l => `
        <tr>
          <td><span class="pill ${{l.severity === "ERROR" || l.severity === "CRITICAL" ? "pill-red" : "pill-amber"}}">${{esc(l.severity)}}</span></td>
          <td><code>${{esc(l.buffer)}}</code></td>
          <td>${{esc(l.message)}}</td>
        </tr>
      `).join("")}}
    </tbody>
  </table>
` : `<div style="color:var(--green); font-size:13px;">Zero WARNING/ERROR/CRITICAL slog2 entries in trace window.</div>`;

// 10. Interactive Canvas Swimlane Timeline
const canvas = document.getElementById("timeline");
const ctx = canvas.getContext("2d");
const tooltip = document.getElementById("tooltip");
const events = REPORT.timeline_events || [];
const maxTs = Math.max(REPORT.trace_duration_us || 1, ...events.map(e => e.ts_us), 1);

let viewStart = 0;
let viewEnd = maxTs;

const palette = ["#38bdf8", "#a78bfa", "#34d399", "#fbbf24", "#f472b6", "#fb7185"];
const threads = Array.from(new Set(events.filter(e => e.name).map(e => e.name)));
const colorOf = name => palette[Math.max(0, threads.indexOf(name)) % palette.length];

function drawTimeline() {{
  const W = canvas.width;
  const H = canvas.height;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#070b16";
  ctx.fillRect(0, 0, W, H);

  const leftPad = 140;
  const topPad = 28;
  const plotW = W - leftPad - 20;
  const rows = Math.max(threads.length, 1);
  const rowH = Math.min(44, (H - topPad - 24) / rows);
  const span = Math.max(viewEnd - viewStart, 1);
  const xOf = ts => leftPad + ((ts - viewStart) / span) * plotW;

  // Time axis grid
  ctx.strokeStyle = "#1e293b";
  ctx.fillStyle = "#94a3b8";
  ctx.font = "11px ui-monospace, monospace";
  for (let i = 0; i <= 8; i++) {{
    const ts = viewStart + (span * i) / 8;
    const x = xOf(ts);
    ctx.beginPath(); ctx.moveTo(x, topPad); ctx.lineTo(x, H - 16); ctx.stroke();
    ctx.fillText(ts.toFixed(0) + "µs", x - 16, 16);
  }}

  // Priority inversion highlight bands
  for (const inv of REPORT.priority_inversions) {{
    const x1 = Math.max(leftPad, xOf(inv.start_us));
    const x2 = Math.min(W - 20, xOf(inv.end_us));
    if (x2 > x1) {{
      ctx.fillStyle = "rgba(239, 68, 68, 0.22)";
      ctx.fillRect(x1, topPad, x2 - x1, H - topPad - 16);
      ctx.strokeStyle = "#ef4444";
      ctx.strokeRect(x1, topPad, x2 - x1, H - topPad - 16);
    }}
  }}

  // Thread lanes
  threads.forEach((name, idx) => {{
    const y = topPad + idx * rowH;
    ctx.fillStyle = "#cbd5e1";
    ctx.font = "12px ui-monospace, monospace";
    ctx.fillText(name.slice(0, 17), 10, y + rowH * 0.6);
    ctx.strokeStyle = "#152038";
    ctx.beginPath(); ctx.moveTo(leftPad, y + rowH); ctx.lineTo(W - 20, y + rowH); ctx.stroke();
  }});

  // Plot events
  for (const ev of events) {{
    if (ev.ts_us < viewStart || ev.ts_us > viewEnd) continue;
    const idx = threads.indexOf(ev.name);
    if (idx < 0) continue;
    const x = xOf(ev.ts_us);
    const y = topPad + idx * rowH + rowH * 0.5;
    ctx.fillStyle = ev.ev === "THMUTEX" ? "#ef4444" : (ev.ev === "INT_ENTR" ? "#f59e0b" : colorOf(ev.name));
    ctx.beginPath();
    ctx.arc(x, y, ev.ev === "THRUNNING" ? 4.5 : 3.2, 0, Math.PI * 2);
    ctx.fill();
  }}
}}

drawTimeline();

document.getElementById("btn-zoom-in").onclick = () => {{
  const mid = (viewStart + viewEnd) / 2;
  const half = (viewEnd - viewStart) * 0.35;
  viewStart = Math.max(0, mid - half);
  viewEnd = Math.min(maxTs, mid + half);
  drawTimeline();
}};
document.getElementById("btn-zoom-out").onclick = () => {{
  const mid = (viewStart + viewEnd) / 2;
  const half = Math.min(maxTs / 2, (viewEnd - viewStart) * 0.75);
  viewStart = Math.max(0, mid - half);
  viewEnd = Math.min(maxTs, mid + half);
  drawTimeline();
}};
document.getElementById("btn-reset").onclick = () => {{
  viewStart = 0; viewEnd = maxTs; drawTimeline();
}};

canvas.addEventListener("mousemove", e => {{
  const rect = canvas.getBoundingClientRect();
  const scaleX = canvas.width / rect.width;
  const mx = (e.clientX - rect.left) * scaleX;
  const leftPad = 140;
  const plotW = canvas.width - leftPad - 20;
  if (mx < leftPad) {{ tooltip.style.display = "none"; return; }}
  const ts = viewStart + ((mx - leftPad) / plotW) * (viewEnd - viewStart);
  let closest = null, bestDist = Infinity;
  for (const ev of events) {{
    const d = Math.abs(ev.ts_us - ts);
    if (d < bestDist) {{ bestDist = d; closest = ev; }}
  }}
  if (closest && bestDist <= (viewEnd - viewStart) * 0.03) {{
    tooltip.style.display = "block";
    tooltip.style.left = Math.min(rect.width - 260, e.clientX - rect.left + 12) + "px";
    tooltip.style.top = Math.max(8, e.clientY - rect.top - 10) + "px";
    tooltip.innerHTML = `
      <b>${{esc(closest.name)}}</b> (P${{closest.prio}}) &bull; CPU ${{closest.cpu}}<br/>
      <code>${{esc(closest.cls)}}:${{esc(closest.ev)}}</code> @ <b>${{closest.ts_us.toFixed(1)}} µs</b>
    `;
  }} else {{
    tooltip.style.display = "none";
  }}
}});
canvas.addEventListener("mouseleave", () => {{ tooltip.style.display = "none"; }});
</script>
</body>
</html>
"""


def write_html_report(
    report: AuditReport,
    out_path: str | Path,
    diff_data: Optional[Dict[str, Any]] = None,
) -> Path:
    """Write the interactive HTML5 dashboard to disk."""
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render_html_report(report, diff_data=diff_data), encoding="utf-8")
    return p
