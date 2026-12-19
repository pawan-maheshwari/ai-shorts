// Writes today's lead headline and top 5 stories into index.html as plain HTML,
// so link previews, crawlers and readers without JavaScript see real news instead
// of "Loading…". Reads editions/latest.json (built by build-edition.mjs).
// Run: node tools/static-front.mjs   (no deps)
import fs from "node:fs";
import { answer } from "./agent-files.mjs";

const PAGE = "index.html";
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const safeUrl = u => /^https?:\/\//i.test(u || "") ? u : "";

export function render(page, edition){
  const items = (edition?.items || []).filter(it => it && it.headline);
  if(!items.length) return page;
  const top = items.slice(0, 5).map(it => {
    const url = safeUrl(it.url);
    const h = esc(it.headline.trim());
    const src = it.source ? ` <span class="st-src">${esc(it.source)}</span>` : "";
    return `        <li>${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${h}</a>` : h}${src}</li>`;
  }).join("\n");

  const list = /(<!-- STATIC-TOP5:START[^>]*-->\s*<ol class="static-top5"[^>]*>)[\s\S]*?(<\/ol>\s*<!-- STATIC-TOP5:END -->)/;
  const lead = /(<!--LEAD:START-->)[\s\S]*?(<!--LEAD:END-->)/;
  if(!list.test(page) || !lead.test(page)) throw new Error("static-front: markers missing in index.html");
  // Answer-first line for agents and AI search: what happened in AI today, plus a link
  // to the full static edition page written by tools/agent-files.mjs. Optional marker.
  const today = /(<!--TODAY:START-->)[\s\S]*?(<!--TODAY:END-->)/;
  const d = /^\d{4}-\d{2}-\d{2}$/.test(edition?.edition || "") ? edition.edition : "";
  const todayHtml = d ? `${esc(answer(edition))} <a href="editions/${d}.html">Read the full edition</a> &middot; <a href="editions/">Archive</a>` : "";
  return page
    .replace(list, (_, a, b) => `${a}\n${top}\n      ${b}`)
    .replace(lead, (_, a, b) => `${a}${esc(items[0].headline.trim())}${b}`)
    .replace(today, (_, a, b) => `${a}${todayHtml}${b}`);
}

if(process.argv[1] && import.meta.url.endsWith(process.argv[1].split("/").pop())){
  const edition = JSON.parse(fs.readFileSync("editions/latest.json", "utf8"));
  const before = fs.readFileSync(PAGE, "utf8");
  const after = render(before, edition);
  if(after !== before){ fs.writeFileSync(PAGE, after); console.log("static-front: index.html updated"); }
  else console.log("static-front: no change");
}
