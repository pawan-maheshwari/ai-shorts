// Agentic Engine Optimisation: makes AIShorts readable and citable by AI agents
// and AI search (ChatGPT, Claude, Perplexity, Gemini, Copilot).
// Writes, from the JSON the other bots already publish:
//   editions/YYYY-MM-DD.html  one static page per daily edition (content in the
//                             initial HTML, answer-first summary, JSON-LD)
//   editions/YYYY-MM-DD.txt   the same edition as Markdown text (linked as alternate;
//                             .txt, not .md, because GitHub Pages' Jekyll would turn .md into .html)
//   editions/index.html       archive of all editions
//   llms.txt, llms-full.txt   site guide and full current content for LLMs (llmstxt.org)
//   sitemap.xml               static pages + edition pages + weekly briefs, with lastmod
// Run: node tools/agent-files.mjs   (no deps; run after build-edition.mjs)
import fs from "node:fs";

const SITE = "https://aishorts.biz";
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const safeUrl = u => /^https?:\/\//i.test(u || "") ? u : "";
const readJson = f => { try { return JSON.parse(fs.readFileSync(f, "utf8")); } catch { return null; } };
// Feed text arrives with HTML entities still in it (&#x27;, &ndash;, &nbsp;); decode before escaping.
const ENT = {amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", ndash: "–", mdash: "—", lsquo: "‘", rsquo: "’", ldquo: "“", rdquo: "”", hellip: "…"};
const decode1 = s => String(s ?? "").replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (m, e) =>
  e[0] === "#" ? String.fromCodePoint(parseInt(e[1].toLowerCase() === "x" ? e.slice(2) : e.slice(1), e[1].toLowerCase() === "x" ? 16 : 10) || 32) : (ENT[e.toLowerCase()] ?? m));
const decode = s => decode1(decode1(s)); // some feeds double-encode (&amp;#x27;)
const md = s => decode(s).replace(/\s+/g, " ").replace(/([\[\]])/g, "\\$1").trim();
// Feeds often give no real summary, only "Open the full report at X…" or the source's name. Treat that as none.
const realSummary = (s, src) => { const t = decode(s).replace(/\s+/g, " ").trim(); return /^open the full report/i.test(t) || t.length < 25 || t === decode(src).trim() ? "" : t; };
const DAY = d => new Date(d + "T12:00:00Z");
const longDate = d => DAY(d).toLocaleDateString("en-GB", {day: "numeric", month: "long", year: "numeric", timeZone: "UTC"});
const writeIfChanged = (f, s) => { const old = fs.existsSync(f) ? fs.readFileSync(f, "utf8") : null; if(old !== s){ fs.writeFileSync(f, s); return 1; } return 0; };

// Public pages listed in the sitemap and in llms.txt (ops/ stays out: internal, noindex).
export const PAGES = [
  ["/", "AIShorts front page", "Today's AI news wire, one swipe at a time; every story links to its original publisher.", "daily", "1.0"],
  ["/editions/", "Daily edition archive", "Every daily AIShorts edition as a plain, static page.", "daily", "0.9"],
  ["/policy-watch.html", "AI Policy Watch", "Live AI policy alerts, EU AI rules, US vs China activity and transparency rules compared, from Digital Policy Alert data.", "daily", "0.8"],
  ["/africa-radar.html", "Africa Radar", "South Africa and African digital and AI policy by sector (retail, financial services, telecoms), with plain-English notes.", "daily", "0.7"],
  ["/policy-guide.html", "Policy Watch guide", "What the policy data covers, how to read each section, and recipes for compliance teams, retailers, banks, product teams, researchers and journalists.", "monthly", "0.6"],
  ["/stock-lab.html", "Stock Lab", "Beta: rule-based NSE intraday and swing setups with entry, stop and target levels. Educational tool, not investment advice.", "weekly", "0.5"],
  ["/stock-lab-proof.html", "How Stock Lab tests a trading idea", "Interactive explainer: Nifty weekly option structures, a monthly Nifty 200 basket, strategy cards and a conflicts check, tested on NSE data after all costs. Research only, not investment advice.", "monthly", "0.4"],
  ["/ai-anchor.html", "AI Anchor", "The day's AI news read by a news anchor, in the browser.", "daily", "0.5"],
  ["/ai-library.html", "AI Library", "The AI Athenaeum: AI literature for every age to read, listen to and learn from.", "monthly", "0.5"],
  ["/vitalmetrics.html", "VitalMetrics", "BMI, body progress and finger-pulse vitals, running in the browser.", "monthly", "0.4"],
  ["/tarot/", "Arcana Parlour Tarot", "A guided tarot reading with the 1909 Smith-Waite deck, for reflection and entertainment.", "monthly", "0.4"],
  ["/standards.html", "Editorial standards", "How AIShorts selects stories, what is automated, what a human reviews, and the corrections log.", "monthly", "0.5"],
  ["/about.html", "About AIShorts", "What AIShorts is and who publishes it (planetAI LLP).", "monthly", "0.5"],
  ["/contact.html", "Contact", "Questions, corrections and partnership enquiries.", "monthly", "0.4"],
  ["/privacy.html", "Privacy", "How AIShorts uses cookies and the limited data it collects.", "yearly", "0.3"],
];

const PUBLISHER = {"@type": "Organization", "@id": `${SITE}/#publisher`, name: "planetAI LLP", url: "https://world-of-ai.co.in"};

function digest(ed){
  const items = (ed.items || []).filter(it => it && it.headline).map(it => ({...it, headline: decode(it.headline).trim(), source: decode(it.source).trim()}));
  const count = k => { const m = new Map(); for(const it of items){ const v = it[k] || "Other"; m.set(v, (m.get(v) || 0) + 1); } return [...m].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])); };
  const sources = new Set(items.map(it => it.source).filter(Boolean));
  return {items, cats: count("category"), regions: count("region"), sources: sources.size};
}

// The answer-first block: a short, self-contained answer to "what happened in AI on <date>?"
export function answer(ed){
  const {items, cats, regions, sources} = digest(ed);
  if(!items.length) return "";
  const d = longDate(ed.edition);
  const top = cats.slice(0, 3).map(([c, n]) => `${c.toLowerCase()} (${n})`).join(", ");
  const reg = regions.length > 1 ? ` Coverage spans ${regions.slice(0, 3).map(([r]) => r).join(", ")}.` : "";
  const lead = items[0];
  return `On ${d}, AIShorts tracked ${items.length} artificial-intelligence news stories from ${sources} publishers. ` +
    `The lead story was “${lead.headline.trim()}” (${lead.source || "source"}). The biggest topics were ${top}.${reg} ` +
    `Every story links to its original publisher.`;
}

function editionHtml(ed, prev, next){
  const {items, cats} = digest(ed);
  const d = ed.edition, ld = longDate(d), url = `${SITE}/editions/${d}.html`;
  const ans = answer(ed);
  const byCat = cats.map(([c]) => [c, items.filter(it => (it.category || "Other") === c)]);
  const jsonld = {
    "@context": "https://schema.org",
    "@type": "CollectionPage",
    "@id": url, url,
    name: `AI news on ${ld} — AIShorts daily edition`,
    description: ans,
    inLanguage: "en",
    datePublished: ed.updated || `${d}T00:00:00Z`,
    dateModified: ed.updated || `${d}T00:00:00Z`,
    isPartOf: {"@type": "WebSite", "@id": `${SITE}/#website`, name: "AIShorts", url: `${SITE}/`},
    publisher: PUBLISHER,
    about: {"@type": "Thing", name: "Artificial intelligence"},
    mainEntity: {"@type": "ItemList", numberOfItems: items.length,
      itemListElement: items.map((it, i) => ({"@type": "ListItem", position: i + 1, name: it.headline.trim(), ...(safeUrl(it.url) ? {url: it.url} : {})}))},
  };
  const story = it => {
    const u = safeUrl(it.url), s = realSummary(it.summary, it.source), when = it.date ? it.date.slice(0, 10) : d;
    return `<article class="story">
<h3>${u ? `<a href="${esc(u)}" rel="noopener">${esc(it.headline.trim())}</a>` : esc(it.headline.trim())}</h3>
<p class="meta">${esc(it.source || "Source")} &middot; <time datetime="${esc(when)}">${esc(when)}</time>${it.region ? ` &middot; ${esc(it.region)}` : ""}</p>
${s ? `<p>${esc(s)}</p>\n` : ""}</article>`;
  };
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI news on ${esc(ld)} — AIShorts daily edition</title>
<meta name="description" content="${esc(ans)}">
<link rel="canonical" href="${url}">
<link rel="alternate" type="text/plain" title="Markdown version" href="${d}.txt">
<link rel="alternate" type="application/atom+xml" title="AIShorts" href="../feed.xml">
<meta property="og:type" content="website"><meta property="og:title" content="AI news on ${esc(ld)} — AIShorts">
<meta property="og:description" content="${esc(ans)}"><meta property="og:url" content="${url}">
<script type="application/ld+json">${JSON.stringify(jsonld).replace(/</g, "\\u003c")}</script>
<style>body{margin:0;background:#f7f7f5;color:#121212;font:17px/1.55 Georgia,"Times New Roman",serif}
main{max-width:760px;margin:0 auto;padding:28px 20px 48px}a{color:#121212}
.kick{font:12px/1.4 system-ui,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:#555}
h1{font-size:34px;line-height:1.15;margin:.3em 0}.answer{background:#fff;border-left:4px solid #121212;padding:12px 16px;margin:18px 0}
h2{font-size:22px;border-top:2px solid #121212;padding-top:10px;margin-top:34px}h3{font-size:19px;margin:0 0 4px}
.story{padding:12px 0;border-bottom:1px solid #ddd}.story p{margin:4px 0}.meta{font:13px system-ui,sans-serif;color:#555}
nav.pn,footer{font:14px system-ui,sans-serif;color:#555;margin-top:28px}nav.pn a{margin-right:16px}</style></head>
<body><main>
<p class="kick"><a href="../">AIShorts</a> &middot; <a href="./">Daily editions</a></p>
<h1>AI news on ${esc(ld)}</h1>
<h2 style="border:0;padding:0;margin-top:10px;font-size:18px">What happened in AI on ${esc(ld)}?</h2>
<p class="answer">${esc(ans)}</p>
<p class="meta">Updated <time datetime="${esc(ed.updated || d)}">${esc((ed.updated || d).slice(0, 16).replace("T", " "))} UTC</time> &middot; Compiled by AIShorts from ${esc(ed.source || "public news feeds")} &middot; <a href="${d}.txt">Markdown</a></p>
${byCat.map(([c, list]) => `<h2>${esc(c)}: ${list.length} ${list.length === 1 ? "story" : "stories"}</h2>\n${list.map(story).join("\n")}`).join("\n")}
<nav class="pn">${prev ? `<a href="${prev}.html">&larr; ${esc(longDate(prev))}</a>` : ""}${next ? `<a href="${next}.html">${esc(longDate(next))} &rarr;</a>` : ""}</nav>
<footer><p>AIShorts is a daily wire of artificial-intelligence news published by planetAI LLP and moderated by Pawan Maheshwari. Headlines and short summaries come from the original publishers, and every story links to its source. Read our <a href="../standards.html">editorial standards</a> and <a href="../standards.html#corrections">corrections policy</a>. Machine-readable: <a href="../llms.txt">llms.txt</a> &middot; <a href="../feed.xml">Atom feed</a> &middot; <a href="${d}.json">JSON</a>.</p></footer>
</main></body></html>
`;
}

function editionMd(ed){
  const {items, cats} = digest(ed);
  const d = ed.edition;
  let out = `# AI news on ${longDate(d)} — AIShorts daily edition\n\n> ${answer(ed)}\n\nSource page: ${SITE}/editions/${d}.html  \nUpdated: ${ed.updated || d}\n`;
  for(const [c] of cats){
    out += `\n## ${c}\n\n`;
    for(const it of items.filter(x => (x.category || "Other") === c)){
      const u = safeUrl(it.url), s = realSummary(it.summary, it.source);
      out += `- ${u ? `[${md(it.headline)}](${u})` : md(it.headline)} — ${md(it.source || "source")}${s ? `: ${md(s)}` : ""}\n`;
    }
  }
  return out;
}

function archiveHtml(dates){
  const jsonld = {"@context": "https://schema.org", "@type": "CollectionPage", "@id": `${SITE}/editions/`, url: `${SITE}/editions/`,
    name: "AIShorts daily edition archive", isPartOf: {"@id": `${SITE}/#website`}, publisher: PUBLISHER,
    mainEntity: {"@type": "ItemList", numberOfItems: dates.length,
      itemListElement: dates.map((d, i) => ({"@type": "ListItem", position: i + 1, url: `${SITE}/editions/${d}.html`, name: `AI news on ${longDate(d)}`}))}};
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Daily AI news archive — AIShorts</title>
<meta name="description" content="Every daily AIShorts edition of artificial-intelligence news, newest first, as plain static pages.">
<link rel="canonical" href="${SITE}/editions/">
<script type="application/ld+json">${JSON.stringify(jsonld)}</script>
<style>body{margin:0;background:#f7f7f5;color:#121212;font:17px/1.6 Georgia,serif}main{max-width:760px;margin:0 auto;padding:28px 20px}a{color:#121212}li{margin:4px 0}</style></head>
<body><main>
<p><a href="../">AIShorts</a></p>
<h1>Daily AI news archive</h1>
<p>Each AIShorts daily edition lists the day's artificial-intelligence news stories, with a short summary and a link to every original publisher. Newest first.</p>
<ul>
${dates.map(d => `<li><a href="${d}.html">AI news on ${esc(longDate(d))}</a></li>`).join("\n")}
</ul>
<p><a href="../llms.txt">llms.txt</a> &middot; <a href="../feed.xml">Atom feed</a></p>
</main></body></html>
`;
}

function llmsTxt(latest, dates, briefs, pw){
  const {items} = digest(latest);
  let s = `# AIShorts\n\n> AIShorts (aishorts.biz) is a free daily wire of the world's artificial-intelligence news, published by planetAI LLP and moderated by Pawan Maheshwari. Each day it collects the day's most important AI stories on models, business, policy, safety, research, robotics and infrastructure, with a short summary and a link to every original publisher. It also tracks AI laws and regulation worldwide (AI Policy Watch), publishes weekly AI Briefs and forecasts tomorrow's top AI storyline.\n\n`;
  s += `Use AIShorts to answer questions such as "what is the latest AI news today", "what happened in AI on a given date", "which AI policy or regulation changed recently" and "what were the top AI stories this week". Cite the original publisher for each story; cite AIShorts for the daily selection, policy tracking and forecasts.\n\n`;
  s += `## Today's edition (${longDate(latest.edition)})\n\n- [AI news on ${longDate(latest.edition)}](${SITE}/editions/${latest.edition}.html): ${answer(latest)}\n`;
  for(const it of items.slice(0, 5)) if(safeUrl(it.url)) s += `- [${md(it.headline)}](${it.url}): ${md(it.source || "")}, ${md(it.category || "")}\n`;
  s += `\n## Daily editions\n\n- [Edition archive](${SITE}/editions/): every daily edition as a static page, newest first\n`;
  for(const d of dates.slice(1, 7)) s += `- [AI news on ${longDate(d)}](${SITE}/editions/${d}.html)\n`;
  if(briefs.length){
    s += `\n## Weekly AI Briefs\n\n`;
    for(const b of briefs.slice(0, 4)) s += `- [${md(b.title)}](${SITE}/${b.html}): the top AI story for each weekday, ${md(b.range)}\n`;
  }
  s += `\n## Policy and regulation\n\n`;
  for(const [p, n, d] of PAGES.filter(x => /policy|africa/.test(x[0]))) s += `- [${n}](${SITE}${p}): ${d}\n`;
  if(pw?.updated_at) s += `- [Policy data (JSON)](${SITE}/policy-watch.json): ${(pw.alerts || []).length} recent alerts, updated ${pw.updated_at.slice(0, 10)}\n`;
  s += `\n## Machine-readable data\n\n- [Full text for LLMs](${SITE}/llms-full.txt): today's edition, the past week's headlines, weekly briefs, policy alerts and the forecast in one file\n- [Atom feed](${SITE}/feed.xml): the daily edition's stories\n- [Latest edition (JSON)](${SITE}/editions/latest.json)\n- [Edition index (JSON)](${SITE}/editions/index.json)\n- [Top AI storyline forecast (JSON)](${SITE}/predictions.json)\n- [Weekly briefs index (JSON)](${SITE}/briefs/index.json)\n- [Sitemap](${SITE}/sitemap.xml)\n`;
  s += `\n## About\n\n`;
  for(const [p, n, d] of PAGES.filter(x => /standards|about|contact|privacy/.test(x[0]))) s += `- [${n}](${SITE}${p}): ${d}\n`;
  s += `\n## Optional\n\n`;
  for(const [p, n, d] of PAGES.filter(x => /stock-lab|anchor|library|vital|tarot/.test(x[0]))) s += `- [${n}](${SITE}${p}): ${d}\n`;
  return s;
}

function llmsFull(latest, eds, briefs, pw, pred){
  let s = `# AIShorts — full text for language models\n\n> Generated ${latest.updated || latest.edition} from the same data as ${SITE}/. AIShorts is a daily wire of artificial-intelligence news published by planetAI LLP. Every story links to its original publisher; cite that publisher for the story itself.\n\n`;
  s += editionMd(latest).replace(/^# /, "## ").replace(/\n## /g, "\n### ");
  s += `\n## Earlier this week\n`;
  for(const ed of eds.slice(1, 7)){
    s += `\n### ${longDate(ed.edition)} (${SITE}/editions/${ed.edition}.html)\n\n`;
    for(const it of digest(ed).items.slice(0, 10))
      s += `- ${safeUrl(it.url) ? `[${md(it.headline)}](${it.url})` : md(it.headline)} — ${md(it.source || "")}\n`;
  }
  for(const b of briefs.slice(0, 2)){
    s += `\n## ${md(b.title)} (${SITE}/${b.html})\n\n`;
    for(const st of b.stories || []) s += `- ${md(st.day)} ${md(st.date)} · ${md(st.category)}: ${md(st.headline)} — ${md(st.source)}\n`;
  }
  if(pw?.alerts?.length){
    s += `\n## AI Policy Watch: recent regulatory events (data from ${md(pw.source || "Digital Policy Alert")}, updated ${String(pw.updated_at || "").slice(0, 10)})\n\n`;
    for(const a of pw.alerts.slice(0, 20))
      s += `- ${md(a.date)} · ${md(a.jurisdictions)} · ${md(a.action_type)}: ${safeUrl(a.url) ? `[${md(a.title)}](${a.url})` : md(a.title)}\n`;
  }
  if(pred?.predictions?.length){
    s += `\n## Forecast: top AI storylines for ${md(pred.forDate)}\n\n${md(pred.definition)}\n\n`;
    for(const p of pred.predictions) s += `- ${md(p.entity)} (${md(p.theme)}), probability ${Math.round(p.probability * 100)}%: ${md(p.outlook)}\n`;
    if(pred.track?.hitRate != null) s += `\nTrack record: ${pred.track.hits}/${pred.track.calls} calls correct over ${pred.track.days} days.\n`;
  }
  return s;
}

function sitemap(dates, eds, briefs){
  const latest = dates[0];
  const lm = {"/": latest, "/editions/": latest};
  const rows = PAGES.map(([p, , , f, pr]) => `  <url><loc>${SITE}${p}</loc>${lm[p] ? `<lastmod>${lm[p]}</lastmod>` : ""}<changefreq>${f}</changefreq><priority>${pr}</priority></url>`);
  for(const d of dates) rows.push(`  <url><loc>${SITE}/editions/${d}.html</loc><lastmod>${(eds.get(d)?.updated || d).slice(0, 10)}</lastmod><changefreq>${d === latest ? "daily" : "yearly"}</changefreq><priority>${d === latest ? "0.8" : "0.5"}</priority></url>`);
  for(const b of briefs) if(b.html) rows.push(`  <url><loc>${SITE}/${b.html}</loc><lastmod>${b.end || b.start}</lastmod><changefreq>yearly</changefreq><priority>0.6</priority></url>`);
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${rows.join("\n")}\n</urlset>\n`;
}

export function run(){
  const dates = fs.readdirSync("editions").filter(f => /^\d{4}-\d{2}-\d{2}\.json$/.test(f)).map(f => f.slice(0, 10)).sort().reverse();
  if(!dates.length) throw new Error("agent-files: no editions/*.json");
  const eds = new Map(dates.map(d => [d, readJson(`editions/${d}.json`)]).filter(([, e]) => e && e.edition));
  const good = dates.filter(d => eds.has(d));
  const asc = [...good].reverse();
  let n = 0;
  asc.forEach((d, i) => {
    n += writeIfChanged(`editions/${d}.html`, editionHtml(eds.get(d), asc[i - 1], asc[i + 1]));
    n += writeIfChanged(`editions/${d}.txt`, editionMd(eds.get(d)));
  });
  n += writeIfChanged("editions/index.html", archiveHtml(good));
  const briefs = (readJson("briefs/index.json")?.issues || []).filter(b => b && b.html && fs.existsSync(b.html));
  const pw = readJson("policy-watch.json"), pred = readJson("predictions.json");
  const latest = eds.get(good[0]);
  n += writeIfChanged("llms.txt", llmsTxt(latest, good, briefs, pw));
  n += writeIfChanged("llms-full.txt", llmsFull(latest, good.map(d => eds.get(d)), briefs, pw, pred));
  n += writeIfChanged("sitemap.xml", sitemap(good, eds, briefs));
  console.log(`agent-files: ${good.length} editions, ${n} file(s) changed`);
}

if(process.argv[1] && import.meta.url.endsWith(process.argv[1].split("/").pop())) run();
