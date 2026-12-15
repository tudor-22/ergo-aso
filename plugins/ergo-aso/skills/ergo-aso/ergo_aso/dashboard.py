from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import __version__
from .planner import build_plan
from .store import Store


GENERATOR_MARKER = f'<meta name="generator" content="Ergo ASO dashboard v{__version__}">'


def build_dashboard_data(
    store: Store,
    run_id: int,
    *,
    brand: str | None = None,
    limit: int = 200,
    current_fields: dict[str, str] | None = None,
) -> dict[str, Any]:
    run = store.get_run(run_id)
    scored = store.scored_keywords(run_id)
    evidence = store.keyword_evidence(run_id)
    details: list[dict[str, Any]] = []
    for item in scored[: max(1, limit)]:
        raw = evidence.get(item["normalized"], {})
        top_results = [
            {
                "position": result.get("position"),
                "name": result.get("trackName"),
                "subtitle": result.get("subtitle"),
                "developer": result.get("sellerName"),
                "rating": result.get("averageUserRating"),
                "rating_count": result.get("userRatingCount"),
            }
            for result in raw.get("results", [])[:10]
        ]
        details.append({**item, "top_results": top_results})
    plan = (
        build_plan(scored, brand=brand, country=run["country"], current_fields=current_fields)
        if brand
        else None
    )
    prior_runs = [item for item in store.list_runs(100) if item["country"] == run["country"] and item["id"] < run_id]
    diff = store.compare_runs(prior_runs[0]["id"], run_id) if prior_runs else []
    counts = {"measured": 0, "mixed": 0, "public-signals": 0}
    for item in scored:
        counts[item["confidence"]] = counts.get(item["confidence"], 0) + 1
    return {
        "generated_by": f"ergo-aso {__version__}",
        "project": {
            "brand": brand,
            "concept": run["concept"],
            "app_id": run["app_id"],
        },
        "run": {
            "id": run["id"],
            "created_at": run["created_at"],
            "country": run["country"],
            "seeds": json.loads(run["seeds_json"]),
        },
        "counts": {"total": len(scored), **counts},
        "plan": plan,
        "diff": diff,
        "diff_from_run": prior_runs[0]["id"] if prior_runs else None,
        "keywords": details,
        "history": store.history_matrix(run["country"]),
    }


def render_dashboard(data: dict[str, Any]) -> str:
    embedded = (
        json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    return HTML_TEMPLATE.replace("__GENERATOR__", GENERATOR_MARKER).replace("__DATA__", embedded)


def write_dashboard(
    data: dict[str, Any],
    path: str | Path,
    *,
    force: bool = False,
) -> Path:
    target = Path(path).expanduser().resolve()
    if target.exists():
        existing = target.read_text(encoding="utf-8", errors="replace")
        if 'name="generator" content="Ergo ASO dashboard ' not in existing and not force:
            raise FileExistsError(f"refusing to overwrite a non-Ergo report without --force: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_dashboard(data), encoding="utf-8")
    return target


HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src 'none'; connect-src 'none'">
__GENERATOR__
<title>Ergo ASO report</title>
<style>
:root{--ink:#122036;--muted:#617089;--line:#dde4ee;--paper:#f5f7fb;--panel:#fff;--blue:#1769e0;--cyan:#0c94b6;--green:#168463;--amber:#ad6900;--red:#c33b4a;--shadow:0 12px 35px rgba(22,40,72,.08)}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:var(--paper);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
button,input,select{font:inherit}button{cursor:pointer}
.hero{background:linear-gradient(135deg,#102344,#174b8d 62%,#0a7f94);color:white;padding:34px max(24px,calc((100vw - 1500px)/2)) 88px}
.hero-top{display:flex;justify-content:space-between;gap:20px;align-items:flex-start}.eyebrow{font-size:12px;text-transform:uppercase;letter-spacing:.14em;opacity:.75}.hero h1{font-size:clamp(30px,4vw,50px);line-height:1.05;margin:8px 0 10px;max-width:900px}.hero p{margin:0;color:#d9e7fb;max-width:760px}
.meta{display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end}.pill{padding:5px 10px;border:1px solid rgba(255,255,255,.24);border-radius:999px;background:rgba(255,255,255,.1);font-size:12px;white-space:nowrap}
.shell{max-width:1540px;margin:-52px auto 50px;padding:0 24px}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}.card{background:var(--panel);border:1px solid rgba(204,214,229,.85);border-radius:16px;box-shadow:var(--shadow)}
.stat{padding:18px 20px}.stat .label{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.08em}.stat strong{font-size:28px;display:block;margin-top:3px}.notice{margin:16px 0;padding:13px 16px;border-radius:12px;background:#fff5dc;border:1px solid #f0d28a;color:#664200}.notice strong{color:#4f3100}
.section{margin-top:16px;padding:22px}.section h2{margin:0 0 4px;font-size:20px}.section .sub{color:var(--muted);margin:0 0 18px}.plan{display:grid;grid-template-columns:1.1fr 1fr 1.6fr;gap:12px}.field{border:1px solid var(--line);border-radius:12px;padding:14px;min-height:108px;background:#fbfcfe}.field .top{display:flex;justify-content:space-between;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.07em}.field .value{font-size:18px;font-weight:700;margin-top:8px;overflow-wrap:anywhere}.field.keywords .value{font-size:14px;font-weight:600}.confidence{font-weight:650}.confidence.measured{color:var(--green)}.confidence.mixed{color:var(--amber)}.confidence.public-signals{color:var(--blue)}
.toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:4px 0 14px}.toolbar input[type=search]{min-width:270px;flex:1}.toolbar input,.toolbar select{padding:9px 11px;border:1px solid #cbd5e2;border-radius:10px;background:white;color:var(--ink)}.toolbar .spacer{flex:1}.small{font-size:12px;color:var(--muted)}
.table-wrap{overflow:auto;border:1px solid var(--line);border-radius:12px;max-height:690px}.table-wrap table{border-collapse:separate;border-spacing:0;width:100%;min-width:1020px}th{position:sticky;top:0;z-index:2;background:#f0f4f9;text-align:left;padding:0;border-bottom:1px solid var(--line)}th button{border:0;background:none;padding:11px 12px;width:100%;text-align:left;font-weight:650;color:#40506a;white-space:nowrap}th button:hover{color:var(--blue)}td{padding:11px 12px;border-bottom:1px solid #edf0f5;white-space:nowrap}tbody tr{cursor:pointer}tbody tr:hover{background:#f3f8ff}tbody tr:last-child td{border-bottom:0}.keyword{font-weight:650;max-width:360px;overflow:hidden;text-overflow:ellipsis}.num{font-variant-numeric:tabular-nums}.score{display:inline-flex;align-items:center;gap:7px;font-weight:700}.score i{display:inline-block;height:7px;width:34px;background:#e4eaf2;border-radius:99px;position:relative;overflow:hidden}.score i:after{content:"";position:absolute;inset:0 auto 0 0;width:var(--width);background:var(--blue);border-radius:99px}.badge{padding:3px 8px;border-radius:99px;font-size:11px;font-weight:650}.badge.measured{background:#dcf5eb;color:#0d6d50}.badge.mixed{background:#fff0cb;color:#8a5200}.badge.public-signals{background:#e0edff;color:#165cb7}.sources{color:var(--muted);font-size:12px}.empty{padding:30px;text-align:center;color:var(--muted)}
.diff{margin-top:8px}.diff table{width:100%;border-collapse:collapse}.diff td,.diff th{white-space:normal;border-bottom:1px solid var(--line);padding:9px 6px}.delta.up{color:var(--green);font-weight:700}.delta.down{color:var(--red);font-weight:700}
.drawer-backdrop{position:fixed;inset:0;background:rgba(10,22,40,.3);opacity:0;pointer-events:none;transition:.18s;z-index:10}.drawer{position:fixed;top:0;right:0;bottom:0;width:min(560px,100vw);background:#fff;z-index:11;transform:translateX(102%);transition:.22s ease;box-shadow:-16px 0 45px rgba(12,27,51,.18);overflow:auto}.open .drawer{transform:none}.open .drawer-backdrop{opacity:1;pointer-events:auto}.drawer-head{position:sticky;top:0;z-index:1;padding:20px 22px;background:#fff;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;gap:14px}.drawer-head h2{margin:0;font-size:22px;overflow-wrap:anywhere}.close{border:0;background:#edf2f8;border-radius:50%;width:34px;height:34px;font-size:19px;flex:none}.drawer-body{padding:20px 22px 40px}.bars{display:grid;gap:11px;margin:18px 0 24px}.bar-row{display:grid;grid-template-columns:92px 1fr 45px;align-items:center;gap:10px}.bar{height:8px;background:#e8edf4;border-radius:99px;overflow:hidden}.bar span{display:block;height:100%;background:linear-gradient(90deg,var(--cyan),var(--blue));border-radius:99px}.facts{display:grid;grid-template-columns:1fr 1fr;gap:9px}.fact{padding:11px;border:1px solid var(--line);border-radius:10px}.fact small{display:block;color:var(--muted)}.fact strong{font-size:16px}.results{margin-top:14px}.result{padding:11px 0;border-bottom:1px solid var(--line)}.result .rank{font-size:12px;color:var(--muted)}.result .name{font-weight:650}.result .subrow{color:var(--muted);font-size:12px}.foot{color:var(--muted);text-align:center;padding:28px 10px;font-size:12px}
@media(max-width:900px){.grid{grid-template-columns:repeat(2,1fr)}.plan{grid-template-columns:1fr}.hero-top{display:block}.meta{justify-content:flex-start;margin-top:16px}}@media(max-width:540px){.shell{padding:0 12px}.grid{grid-template-columns:1fr 1fr}.hero{padding-left:18px;padding-right:18px}.section{padding:16px}.toolbar input[type=search]{min-width:100%}.facts{grid-template-columns:1fr}}
/* Per-keyword history trends */
.trend{margin:22px 0}.trend h3{margin:0 0 9px}.trend-list{display:grid;gap:7px;border:1px solid var(--line);border-radius:11px;padding:10px}.trend-row{display:grid;grid-template-columns:78px 1fr 46px 52px;gap:8px;align-items:center;font-size:12px}.trend-row time{color:var(--muted)}.trendbar{height:7px;background:#e8edf4;border-radius:99px;overflow:hidden}.trendbar i{display:block;height:100%;background:linear-gradient(90deg,var(--cyan),var(--blue));border-radius:99px}.trend-row strong{text-align:right;font-variant-numeric:tabular-nums}.trend-row em{text-align:right;color:var(--muted);font-style:normal}
</style>
</head>
<body>
<header class="hero">
  <div class="hero-top">
    <div><div class="eyebrow">Ergo ASO · evidence report</div><h1 id="headline">Keyword opportunity snapshot</h1><p id="subhead"></p></div>
    <div class="meta" id="meta"></div>
  </div>
</header>
<main class="shell">
  <div class="grid" id="stats"></div>
  <div id="notice"></div>
  <section class="card section" id="plan-section">
    <h2>Metadata allocation</h2><p class="sub" id="plan-sub"></p><div id="plan"></div>
  </section>
  <section class="card section">
    <h2>Keyword opportunities</h2><p class="sub">Sort any column. Select a keyword to inspect its score components, provenance, and visible App Store competition.</p>
    <div class="toolbar">
      <input id="search" type="search" placeholder="Filter keywords…" aria-label="Filter keywords">
      <select id="confidence" aria-label="Filter confidence"><option value="">All confidence levels</option><option value="measured">Measured</option><option value="mixed">Mixed</option><option value="public-signals">Public signals</option></select>
      <span class="small" id="visible-count"></span>
    </div>
    <div class="table-wrap"><table><thead id="thead"></thead><tbody id="tbody"></tbody></table></div>
  </section>
  <section class="card section diff" id="diff-section"><h2>Changes since the previous snapshot</h2><p class="sub" id="diff-sub"></p><div id="diff"></div></section>
  <div class="foot">Generated locally by Ergo ASO. No data from this report is sent anywhere when you open it.</div>
</main>
<div class="drawer-backdrop" id="backdrop"></div>
<aside class="drawer" id="drawer" aria-hidden="true"><div class="drawer-head"><div><div class="eyebrow" style="color:#617089">Keyword evidence</div><h2 id="drawer-title"></h2></div><button class="close" id="close" aria-label="Close details">×</button></div><div class="drawer-body" id="drawer-body"></div></aside>
<script>
const DATA=__DATA__;
const state={search:"",confidence:"",sort:"opportunity",dir:-1};
const $=s=>document.querySelector(s);
const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
const fmt=(n,d=1)=>n===null||n===undefined?"—":Number(n).toLocaleString(undefined,{maximumFractionDigits:d,minimumFractionDigits:d});
const esc=value=>String(value??"");
function pill(text,cls=""){return el("span","pill "+cls,text)}
function confidenceBadge(value){return el("span","badge "+value,value)}
function initHeader(){
  const brand=DATA.project.brand||"ASO project";
  $("#headline").textContent=brand+" · keyword opportunities";
  $("#subhead").textContent=(DATA.project.concept||DATA.run.seeds.join(", ")||"App Store research")+" · "+DATA.run.country.toUpperCase()+" storefront";
  const m=$("#meta");m.append(pill("Snapshot #"+DATA.run.id),pill(DATA.run.created_at.slice(0,10)),pill(DATA.counts.total+" candidates"));
  const defs=[["Candidates",DATA.counts.total,""],["Measured",DATA.counts.measured,"measured"],["Mixed",DATA.counts.mixed,"mixed"],["Public signals",DATA.counts["public-signals"],"public-signals"]];
  const stats=$("#stats");for(const [label,value,cls] of defs){const c=el("div","card stat");c.append(el("div","label",label),el("strong",cls,value));stats.append(c)}
  if(DATA.counts["public-signals"]>0||DATA.counts.mixed>0){const n=el("div","notice");const strong=el("strong",null,"Read the confidence label. ");n.append(strong,document.createTextNode("Public-signals demand is an autocomplete priority signal, not search volume. Mixed or measured rows include supplied provider data."));$("#notice").append(n)}
}
function renderPlan(){
  const p=DATA.plan;if(!p){$("#plan-sub").textContent="Add a brand with ergo-aso init --brand <name>, then regenerate this report.";$("#plan").append(el("div","empty","No metadata plan configured."));return}
  let intro="Generated from eligible snapshot terms. Confidence: "+p.evidence.confidence+". Empty fields are intentional when no remaining phrase clears the fit and duplication rules.";
  if(p.current_listing){const c=p.current_listing;intro="Current listing coverage "+fmt(c.current.coverage_score)+" → proposed "+fmt(c.proposed.coverage_score)+" ("+(c.coverage_delta>=0?"+":"")+fmt(c.coverage_delta)+"). Confidence: "+p.evidence.confidence+".";}
  $("#plan-sub").textContent=intro;
  const wrap=el("div","plan");
  for(const [label,key] of [["Name","name"],["Subtitle","subtitle"],["Keyword field","keywords"]]){const f=el("div","field "+key);const top=el("div","top");top.append(el("span",null,label),el("span",null,p.characters[key]+(key==="name"? "/30":key==="subtitle"?"/30":"/100")));f.append(top,el("div","value",p[key]||"Left empty"));wrap.append(f)}
  $("#plan").append(wrap);
}
const columns=[["keyword","Keyword"],["opportunity","Opportunity"],["demand","Demand"],["winnability","Win"],["fit","Fit"],["confidence","Confidence"],["hint_rank","Hints #"],["own_rank","Own #"],["search_count","Results"],["sources","Sources"]];
function renderHead(){const tr=el("tr");for(const [key,label] of columns){const th=el("th");const b=el("button",null,label+(state.sort===key?(state.dir<0?" ↓":" ↑"):""));b.onclick=()=>{if(state.sort===key)state.dir*=-1;else{state.sort=key;state.dir=key==="keyword"||key==="confidence"?1:-1}renderHead();renderRows()};th.append(b);tr.append(th)}$("#thead").replaceChildren(tr)}
function currentRows(){
  const q=state.search.trim().toLowerCase();let rows=DATA.keywords.filter(x=>(!q||x.keyword.toLowerCase().includes(q))&&(!state.confidence||x.confidence===state.confidence));
  rows.sort((a,b)=>{let av=a[state.sort],bv=b[state.sort];if(Array.isArray(av)){av=av.join(", ");bv=(bv||[]).join(", ")}if(av===null||av===undefined)return 1;if(bv===null||bv===undefined)return -1;if(typeof av==="number"&&typeof bv==="number")return (av-bv)*state.dir;return String(av).localeCompare(String(bv))*state.dir});return rows;
}
function scoreCell(value){const s=el("span","score");const i=el("i");i.style.setProperty("--width",Math.max(0,Math.min(100,value))+"%");s.append(i,document.createTextNode(fmt(value)));return s}
function renderRows(){
  const rows=currentRows(),body=$("#tbody");body.replaceChildren();$("#visible-count").textContent=rows.length+" of "+DATA.keywords.length+" shown";
  if(!rows.length){const tr=el("tr"),td=el("td","empty","No keywords match these filters.");td.colSpan=columns.length;tr.append(td);body.append(tr);return}
  for(const row of rows){const tr=el("tr");const k=el("td","keyword",row.keyword);k.title=row.keyword;tr.append(k);
    for(const key of ["opportunity","demand","winnability","fit"]){const td=el("td","num");td.append(scoreCell(row[key]));tr.append(td)}
    const c=el("td");c.append(confidenceBadge(row.confidence));tr.append(c);
    for(const key of ["hint_rank","own_rank","search_count"]){const td=el("td","num",row[key]===null||row[key]===undefined?"—":String(row[key]));tr.append(td)}
    tr.append(el("td","sources",(row.sources||[]).join(", ")||"public Apple data"));tr.onclick=()=>openDetail(row);body.append(tr)}
}
function renderDiff(){
  const changes=DATA.diff||[];$("#diff-sub").textContent=DATA.diff_from_run?("Comparing snapshot #"+DATA.diff_from_run+" with #"+DATA.run.id+"."):"This is the first snapshot for this storefront.";
  if(!changes.length){$("#diff").append(el("div","empty",DATA.diff_from_run?"No rank or opportunity changes were detected.":"Run research again to unlock change tracking."));return}
  const table=el("table"),head=el("tr");for(const x of ["Change","Keyword","Rank","Opportunity Δ","Confidence"]){head.append(el("th",null,x))}table.append(head);
  for(const x of changes){const tr=el("tr"),d=el("td",null,x.status.replace("_"," ")),rank=el("td",null,(x.rank_before??"—")+" → "+(x.rank_after??"—")),delta=el("td","delta "+((x.opportunity_delta||0)>=0?"up":"down"),x.opportunity_delta===null?"—":(x.opportunity_delta>0?"+":"")+fmt(x.opportunity_delta));tr.append(d,el("td",null,x.keyword),rank,delta);const c=el("td");c.append(confidenceBadge(x.confidence));tr.append(c);table.append(tr)}$("#diff").append(table);
}
function openDetail(row){
  $("#drawer-title").textContent=row.keyword;const body=$("#drawer-body");body.replaceChildren();
  const badge=confidenceBadge(row.confidence);body.append(badge);
  const bars=el("div","bars");for(const [label,key] of [["Demand","demand"],["Winnability","winnability"],["Fit","fit"],["Opportunity","opportunity"]]){const r=el("div","bar-row");r.append(el("span",null,label));const bar=el("div","bar"),fill=el("span");fill.style.width=row[key]+"%";bar.append(fill);r.append(bar,el("strong",null,fmt(row[key])));bars.append(r)}body.append(bars);
  const facts=el("div","facts");const add=(label,value)=>{const f=el("div","fact");f.append(el("small",null,label),el("strong",null,value));facts.append(f)};
  add("Autocomplete position",row.hint_rank===null?"Not returned":("#"+(row.hint_rank+1)));add("Own app rank",row.own_rank===null?"Not visible":("#"+row.own_rank));add("Visible results",String(row.search_count));add("Title saturation",fmt(row.saturation)+"%");add("Incumbent strength",fmt(row.incumbent_strength));add("Provider metrics",row.confidence==="public-signals"?"None supplied":Object.entries(row.measured).filter(x=>x[1]!==null).map(x=>x[0]+" "+fmt(x[1])).join(" · "));body.append(facts);
  const note=el("p","small",(row.evidence&&row.evidence.note)||"Public App Store signals; not a forecast of installs.");body.append(note);
  const hist=(DATA.history&&DATA.history[row.normalized])||[];if(hist.length>1){const section=el("section","trend");section.append(el("h3",null,"Tracked history"));const list=el("div","trend-list");for(const h of hist.slice(-20)){const r=el("div","trend-row");const bar=el("div","trendbar"),fill=el("i");fill.style.width=Math.max(0,Math.min(100,h.opportunity))+"%";bar.append(fill);r.append(el("time",null,h.created_at.slice(0,10)),bar,el("strong",null,fmt(h.opportunity)),el("em",null,h.own_rank===null?"no rank":"#"+h.own_rank));list.append(r)}section.append(list);body.append(section)}
  if(row.top_results&&row.top_results.length){const title=el("h3",null,"Visible App Store results");body.append(title);const list=el("div","results");for(const r of row.top_results){const item=el("div","result");item.append(el("div","rank","#"+(r.position??"–")+" · "+fmt(r.rating_count,0)+" ratings"+(r.rating?" · ★ "+fmt(r.rating):"")),el("div","name",r.name||"—"));const sub=el("div","subrow",[r.subtitle,r.developer].filter(Boolean).join(" · "));item.append(sub);list.append(item)}body.append(list)}
  $("#drawer").classList.add("open");$("#backdrop").style.pointerEvents="auto";document.body.classList.add("open");$("#drawer").setAttribute("aria-hidden","false");$("#close").focus();
}
function closeDetail(){document.body.classList.remove("open");$("#drawer").setAttribute("aria-hidden","true");$("#backdrop").style.pointerEvents="none"}
$("#close").onclick=closeDetail;$("#backdrop").onclick=closeDetail;document.addEventListener("keydown",e=>{if(e.key==="Escape")closeDetail()});
$("#search").oninput=e=>{state.search=e.target.value;renderRows()};$("#confidence").onchange=e=>{state.confidence=e.target.value;renderRows()};
initHeader();renderPlan();renderHead();renderRows();renderDiff();
</script>
</body>
</html>
"""

