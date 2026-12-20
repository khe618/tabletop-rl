"""Render a run's training curves as one self-contained HTML page.

    python -m tabletop_rl.rl.curves runs/v1            # writes runs/v1/curves.html

Game-agnostic: reads only ``metrics.jsonl``. Every ``eval_vs_<name>_first`` key
becomes a series in the evaluation panel. Charts are inline SVG drawn by a small
script (no dependencies), with hover readouts, a light/dark theme and a table view.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

PANELS = [
    # key, title, help text, format
    ("eval", "Evaluation: first place vs two scripted bots",
     "Greedy policy, seeded deals. A third (dashed) is an even share at a 3-player table.", "pct"),
    ("policy_loss", "Policy loss", "PPO clipped surrogate. Not expected to fall steadily in self-play.", "num"),
    ("value_loss", "Value loss", "How far the value head's predicted outcome is from the real one.", "num"),
    ("explained_var", "Value explained variance", "1 means the value head predicts outcomes perfectly.", "num"),
    ("entropy", "Policy entropy", "Randomness of the move choice; falls as the policy becomes decisive.", "num"),
    ("approx_kl", "Approx KL per update", "Size of each policy update.", "num"),
    ("games_per_s", "Training speed (games/s)", "Wall clock. The jump is the switch to the Rust engine.", "num"),
]


def load(run: Path) -> list[dict]:
    rows = []
    with open(run / "metrics.jsonl", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    # a resumed run can re-log iterations; keep the last record per iteration
    by_it = {r["iteration"]: r for r in rows}
    return [by_it[k] for k in sorted(by_it)]


def build(rows: list[dict]) -> dict:
    x = [r.get("total_games", 0) for r in rows]
    data = {"x": x, "it": [r["iteration"] for r in rows], "panels": []}
    eval_names = sorted({k[len("eval_vs_"):-len("_first")] for r in rows for k in r
                         if k.startswith("eval_vs_") and k.endswith("_first")})
    for key, title, sub, fmt in PANELS:
        if key == "eval":
            series = [{"name": n, "y": [r.get(f"eval_vs_{n}_first") for r in rows]} for n in eval_names]
            if not series:
                continue
            data["panels"].append({"title": title, "sub": sub, "fmt": fmt, "series": series,
                                   "ref": 1 / 3, "smooth": False})
        else:
            ys = [r.get(key) for r in rows]
            if all(v is None for v in ys):
                continue
            data["panels"].append({"title": title, "sub": sub, "fmt": fmt, "smooth": True,
                                   "series": [{"name": key, "y": ys}]})
    return data


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--surface:#ffffff;--page:#f6f6f6;--text:#191919;--text2:#666666;--grid:#e6e6e6;--axis:#bdbdbd;
--s1:#257de0;--s2:#f47230;--s3:#00b894;--raw:#257de0}
@media (prefers-color-scheme:dark){:root{--surface:#191919;--page:#111111;--text:#efefef;--text2:#9c9c9c;
--grid:#2c2c2c;--axis:#4a4a4a;--s1:#338ced;--s2:#e76624;--s3:#00a888;--raw:#338ced}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--text);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:24px 20px 48px}
h1{font-size:22px;margin:0 0 4px;font-weight:650}
.meta{color:var(--text2);margin:0 0 20px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:16px}
.card{background:var(--surface);border-radius:10px;padding:14px 14px 8px}
.card.wide{grid-column:1/-1}
.card h2{font-size:15px;margin:0;font-weight:600}
.card p{margin:2px 0 6px;color:var(--text2);font-size:12.5px}
.legend{display:flex;gap:14px;font-size:12.5px;color:var(--text2);margin:0 0 4px}
.legend i{display:inline-block;width:12px;height:3px;border-radius:2px;vertical-align:middle;margin-right:5px}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--text2);font-size:11px}
.tip{position:fixed;pointer-events:none;background:var(--surface);color:var(--text);border:1px solid var(--axis);
border-radius:6px;padding:6px 8px;font-size:12px;box-shadow:0 2px 8px rgba(0,0,0,.15);display:none;white-space:nowrap}
details{margin-top:24px}
summary{cursor:pointer;color:var(--text2)}
table{border-collapse:collapse;font-size:12px;margin-top:8px;background:var(--surface)}
td,th{padding:3px 8px;text-align:right;border-bottom:1px solid var(--grid)}
th{color:var(--text2);font-weight:600}
</style></head><body><main>
<h1>__TITLE__</h1>
<p class="meta">__META__</p>
<div class="grid" id="grid"></div>
<details><summary>Table view (every 10th iteration)</summary><div id="table"></div></details>
</main><div class="tip" id="tip"></div>
<script>
const D = __DATA__;
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const COLORS = ["--s1","--s2","--s3"];
const fmtX = v => v >= 1e6 ? (v/1e6).toFixed(v>=1e7?0:1)+"M" : v >= 1e3 ? Math.round(v/1e3)+"k" : String(v);
const fmtV = (v, f) => v == null ? "–" : f === "pct" ? (v*100).toFixed(1)+"%" :
  Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 1 ? v.toFixed(2) : v.toPrecision(3);
function ema(ys, a){ let s=null; return ys.map(v => v==null ? s : (s = s==null ? v : a*v+(1-a)*s)); }
function ticks(lo, hi, n){ const span=hi-lo||1, step0=span/n, p=Math.pow(10,Math.floor(Math.log10(step0)));
  const step=[1,2,2.5,5,10].map(m=>m*p).find(s=>s>=step0); const out=[];
  for(let t=Math.ceil(lo/step)*step;t<=hi+1e-9;t+=step) out.push(+t.toPrecision(12)); return out; }
const tip = document.getElementById("tip");
const NS = "http://www.w3.org/2000/svg";
const el = (tag, attrs, parent) => { const e=document.createElementNS(NS,tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]); if(parent) parent.appendChild(e); return e; };

function draw(panel, wide){
  const card = document.createElement("div"); card.className = "card" + (wide ? " wide" : "");
  card.innerHTML = `<h2>${panel.title}</h2><p>${panel.sub}</p>`;
  const multi = panel.series.length > 1;
  if (multi) { const lg=document.createElement("div"); lg.className="legend";
    panel.series.forEach((s,i)=>{ lg.innerHTML += `<span><i style="background:var(${COLORS[i%3]})"></i>vs 2× ${s.name}</span>`; });
    lg.innerHTML += `<span><i style="background:var(--axis)"></i>even share</span>`; card.appendChild(lg); }
  document.getElementById("grid").appendChild(card);
  const W = wide ? 1100 : 360, H = wide ? 260 : 170, m = {l:46, r: multi ? 74 : 14, t:8, b:24};
  const svg = el("svg", {viewBox:`0 0 ${W} ${H}`, role:"img", "aria-label":panel.title}, card);
  // points per series (keep only defined values)
  const S = panel.series.map(s => {
    const pts = []; s.y.forEach((v,i)=>{ if(v!=null && isFinite(v)) pts.push([D.x[i], v, D.it[i]]); });
    return {name:s.name, pts, sm: panel.smooth ? ema(pts.map(p=>p[1]), 0.08) : null};
  });
  const all = S.flatMap(s=>s.pts.map(p=>p[1])).concat(panel.ref!=null?[panel.ref]:[]);
  let lo = Math.min(...all), hi = Math.max(...all);
  if (panel.fmt === "pct") { lo = 0; hi = Math.max(1, hi); }
  else if (panel.smooth) { // scale to the smoothed line with some room for raw spread
    const sm = S.flatMap(s=>s.sm); const slo=Math.min(...sm), shi=Math.max(...sm), pad=(shi-slo)*0.6||Math.abs(shi)*0.1||1;
    lo = Math.max(lo, slo-pad); hi = Math.min(hi, shi+pad); }
  const x0 = D.x[0], x1 = D.x[D.x.length-1];
  const sx = v => m.l + (v-x0)/((x1-x0)||1)*(W-m.l-m.r);
  const sy = v => m.t + (1-(v-lo)/((hi-lo)||1))*(H-m.t-m.b);
  const clipY = v => Math.max(m.t, Math.min(H-m.b, sy(v)));
  ticks(lo,hi,4).forEach(t=>{ el("line",{x1:m.l,x2:W-m.r,y1:sy(t),y2:sy(t),stroke:css("--grid")},svg);
    const tx=el("text",{x:m.l-6,y:sy(t)+4,"text-anchor":"end"},svg); tx.textContent=fmtV(t,panel.fmt); });
  ticks(x0,x1,wide?8:4).forEach(t=>{ const tx=el("text",{x:sx(t),y:H-6,"text-anchor":"middle"},svg); tx.textContent=fmtX(t); });
  el("line",{x1:m.l,x2:W-m.r,y1:H-m.b,y2:H-m.b,stroke:css("--axis")},svg);
  if (panel.ref != null) el("line",{x1:m.l,x2:W-m.r,y1:sy(panel.ref),y2:sy(panel.ref),stroke:css("--axis"),"stroke-dasharray":"4 4"},svg);
  const path = pts => pts.map((p,i)=>(i?"L":"M")+sx(p[0]).toFixed(1)+","+clipY(p[1]).toFixed(1)).join("");
  S.forEach((s,i)=>{
    const c = css(COLORS[i%3]);
    if (s.sm) {
      el("path",{d:path(s.pts),fill:"none",stroke:c,"stroke-width":1,opacity:.22},svg);
      el("path",{d:path(s.pts.map((p,j)=>[p[0],s.sm[j]])),fill:"none",stroke:c,"stroke-width":2,"stroke-linejoin":"round"},svg);
    } else {
      el("path",{d:path(s.pts),fill:"none",stroke:c,"stroke-width":2,"stroke-linejoin":"round"},svg);
      s.pts.forEach(p=>el("circle",{cx:sx(p[0]),cy:sy(p[1]),r:2.5,fill:c},svg));
      const last = s.pts[s.pts.length-1];
      if (last) { const t=el("text",{x:W-m.r+6,y:sy(last[1])+4+(i?8:-4)},svg); t.textContent=`${s.name} ${fmtV(last[1],"pct")}`; t.style.fill=css("--text"); }
    }
  });
  // hover: crosshair + readout of the nearest iteration
  const cross = el("line",{y1:m.t,y2:H-m.b,stroke:css("--axis"),visibility:"hidden"},svg);
  const hit = el("rect",{x:m.l,y:0,width:W-m.l-m.r,height:H,fill:"transparent"},svg);
  hit.addEventListener("mousemove", ev => {
    const r = svg.getBoundingClientRect(), vx = (ev.clientX-r.left)/r.width*W;
    let best=null;
    S.forEach((s,i)=>s.pts.forEach((p,j)=>{ const d=Math.abs(sx(p[0])-vx); if(!best||d<best.d) best={d,x:p[0],it:p[2]}; }));
    if(!best) return;
    cross.setAttribute("x1",sx(best.x)); cross.setAttribute("x2",sx(best.x)); cross.setAttribute("visibility","visible");
    let html = `<b>iteration ${best.it}</b> · ${fmtX(best.x)} games`;
    S.forEach((s,i)=>{ const j=s.pts.findIndex(p=>p[2]===best.it); if(j<0) return;
      const lab = multi ? `vs 2× ${s.name}` : (s.sm ? "smoothed" : "value");
      html += `<br><span style="color:${css(COLORS[i%3])}">■</span> ${lab}: ${fmtV(s.sm?s.sm[j]:s.pts[j][1],panel.fmt)}`;
      if (s.sm) html += ` <span style="color:var(--text2)">(raw ${fmtV(s.pts[j][1],panel.fmt)})</span>`; });
    tip.innerHTML = html; tip.style.display="block";
    tip.style.left = Math.min(ev.clientX+14, innerWidth-tip.offsetWidth-8)+"px"; tip.style.top = (ev.clientY+14)+"px";
  });
  hit.addEventListener("mouseleave", ()=>{ tip.style.display="none"; cross.setAttribute("visibility","hidden"); });
}
D.panels.forEach((p,i)=>draw(p, i===0));
// table view
const cols = D.panels.flatMap(p=>p.series.map(s=>({h: p.series.length>1 ? `1st vs ${s.name}` : p.title, y:s.y, f:p.fmt})));
let t = "<table><tr><th>iter</th><th>games</th>"+cols.map(c=>`<th>${c.h}</th>`).join("")+"</tr>";
D.it.forEach((it,i)=>{ if(it%10 && i!==D.it.length-1) return;
  t += `<tr><td>${it}</td><td>${fmtX(D.x[i])}</td>`+cols.map(c=>`<td>${fmtV(c.y[i],c.f)}</td>`).join("")+"</tr>"; });
document.getElementById("table").innerHTML = t+"</table>";
</script></body></html>
"""


def render(run: Path, out: Path | None = None) -> Path:
    rows = load(run)
    if not rows:
        raise SystemExit(f"no metrics in {run}")
    data = build(rows)
    last = rows[-1]
    hours = sum(r.get("t_sim", 0) + r.get("t_learn", 0) for r in rows) / 3600
    meta = (f"Iteration {last['iteration']}, {last.get('total_games', 0):,} self-play games, "
            f"about {hours:.1f} h of training. Thin lines are raw per-iteration values, thick lines smoothed.")
    html = (PAGE.replace("__TITLE__", f"Training curves: {run.name}")
                .replace("__META__", meta)
                .replace("__DATA__", json.dumps(data, separators=(",", ":"))))
    out = out or run / "curves.html"
    out.write_text(html, encoding="utf-8")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    print(render(a.run, a.out))


if __name__ == "__main__":
    main()
