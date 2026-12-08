// AIShorts Daily: emails today's top 5 stories to subscribers through Loops.
//
// Reads editions/latest.json (built by build-edition.mjs), builds one Loops
// campaign per edition day for contacts with userGroup "AIShorts" (the group the
// front-page subscribe box sets), fills in the email and, when DIGEST_AUTOSEND=1,
// schedules it to send. Safe to re-run: a day that already has a sent or
// scheduled campaign is skipped, and a leftover draft is reused.
//
// Env:
//   LOOPS_API_KEY    required to talk to Loops (repo secret). Without it: dry run.
//   DIGEST_FROM      sender local part on the Loops sending domain (default "news")
//   DIGEST_REPLY_TO  reply-to address (optional)
//   DIGEST_AUTOSEND  "1" to schedule the send; otherwise the campaign stays a draft
// Run: node tools/digest.mjs [--dry]
import fs from "node:fs";

const API = "https://app.loops.so/api/v1";
const GROUP = "AIShorts";
const SITE = "https://aishorts.biz/";
const KEY = process.env.LOOPS_API_KEY || "";
const DRY = process.argv.includes("--dry") || !KEY;

const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const clip = (s, n) => { s = String(s || "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1).replace(/\s+\S*$/, "") + "…" : s; };
const decode = s => String(s ?? "")
  .replace(/&nbsp;/gi, " ").replace(/&#x([0-9a-f]+);/gi, (_, h) => String.fromCodePoint(parseInt(h, 16)))
  .replace(/&#(\d+);/g, (_, d) => String.fromCodePoint(+d)).replace(/&quot;/g, '"').replace(/&apos;/g, "'")
  .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&").replace(/\s+/g, " ").trim();
const usable = (t, src = "") => { t = decode(t); const s = decode(src).toLowerCase().replace(/[^a-z]/g, "");
  return t.length > 40 && !/^open the full report/i.test(t) && !(s && t.toLowerCase().replace(/[^a-z]/g, "") === s); };
const safeUrl = u => /^https?:\/\//i.test(u || "") ? u : SITE;
const utm = (u, day) => { try { const x = new URL(u); if(x.hostname.endsWith("aishorts.biz")){ x.searchParams.set("utm_source","digest"); x.searchParams.set("utm_campaign", day); } return x.toString(); } catch { return SITE; } };

export function buildEmail(edition){
  const day = edition.edition;
  const items = (edition.items || []).filter(it => it && it.headline).slice(0, 5);
  if(items.length < 3) throw new Error(`digest: only ${items.length} stories in ${day}, not sending`);
  const nice = new Date(day + "T00:00:00Z").toLocaleDateString("en-GB", {weekday:"long", day:"numeric", month:"long", year:"numeric", timeZone:"UTC"});
  const stories = items.map((it, i) => [
    `<H3>${i + 1}. <Link href="${esc(safeUrl(it.url))}">${esc(clip(decode(it.headline), 140))}</Link></H3>`,
    usable(it.summary, it.source) ? `<Paragraph>${esc(clip(decode(it.summary), 260))}</Paragraph>` : "",
    `<Paragraph>${esc([decode(it.source), it.category].filter(Boolean).join(" · "))}</Paragraph>`
  ].filter(Boolean).join("\n")).join("\n<Divider />\n");
  const lmx = [
    `<H1>The AIShorts Daily</H1>`,
    `<Paragraph>${esc(nice)}. The five AI stories that matter today. Each one links to its original source.</Paragraph>`,
    `<Divider />`,
    stories,
    `<Divider />`,
    `<Button href="${esc(utm(SITE, day))}" align="center">Read the full wire on AIShorts</Button>`,
    `<Paragraph>AIShorts is free and ad-free, published by planetAI LLP. Stories are picked automatically from world AI coverage and checked against our <Link href="${esc(utm(SITE + "standards.html", day))}">editorial standards</Link>.</Paragraph>`
  ].join("\n");
  return {
    day,
    name: `AIShorts Daily · ${day}`,
    subject: `AI today: ${clip(decode(items[0].headline), 70)}`,
    previewText: clip(`Plus ${items.slice(1, 3).map(i => clip(decode(i.headline), 50)).join("; ")}`, 140),
    lmx
  };
}

async function loops(method, path, body){
  const r = await fetch(API + path, {
    method,
    headers: {"Authorization": `Bearer ${KEY}`, "Content-Type": "application/json"},
    body: body ? JSON.stringify(body) : undefined
  });
  const text = await r.text();
  let data; try { data = text ? JSON.parse(text) : {}; } catch { data = {raw: text}; }
  if(!r.ok) throw new Error(`Loops ${method} ${path} → ${r.status}: ${data.message || text.slice(0, 300)}`);
  return data;
}

async function findCampaign(name){
  let cursor = "";
  for(let page = 0; page < 20; page++){
    const q = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
    const res = await loops("GET", "/campaigns" + q);
    const hit = (res.data || []).find(c => c.name === name);
    if(hit) return hit;
    cursor = res.pagination?.nextCursor;
    if(!cursor) return null;
  }
  return null;
}

async function main(){
  const edition = JSON.parse(fs.readFileSync("editions/latest.json", "utf8"));
  const mail = buildEmail(edition);
  if(DRY){
    console.log(`digest (dry run${KEY ? "" : ": no LOOPS_API_KEY"}): ${mail.name}\nSubject: ${mail.subject}\nPreview: ${mail.previewText}\n\n${mail.lmx}`);
    return;
  }
  let camp = await findCampaign(mail.name);
  if(camp && camp.status !== "Draft"){ console.log(`digest: ${mail.name} already ${camp.status}, skipping`); return; }
  let revision;
  if(!camp){
    camp = await loops("POST", "/campaigns", {
      name: mail.name,
      audienceFilter: {match: "all", conditions: [{type: "property", key: "userGroup", operator: "equals", value: GROUP}]}
    });
    revision = camp.emailMessageContentRevisionId;
  } else {
    revision = (await loops("GET", `/email-messages/${camp.emailMessageId}`)).contentRevisionId;
  }
  const msg = {
    expectedRevisionId: revision,
    subject: mail.subject,
    previewText: mail.previewText,
    fromName: "AIShorts",
    fromEmail: process.env.DIGEST_FROM || "news",
    emailFormat: "styled",
    lmx: mail.lmx
  };
  if(process.env.DIGEST_REPLY_TO) msg.replyToEmail = process.env.DIGEST_REPLY_TO;
  const saved = await loops("POST", `/email-messages/${camp.emailMessageId}`, msg);
  for(const w of saved.warnings || []) console.warn(`digest warning: ${w.message}`);
  // Fail closed: send only when Guardian answered and reported no errors.
  let guard;
  try { guard = await loops("GET", `/email-messages/${camp.emailMessageId}/guardian`); }
  catch(e){ throw new Error(`digest: Guardian check failed (${e.message}); draft left unsent → ${camp.url}`); }
  if(!guard || !Array.isArray(guard.errors)) throw new Error(`digest: Guardian gave no verdict; draft left unsent → ${camp.url}`);
  if(guard.errors.length){ throw new Error(`digest: Loops Guardian blocked the email: ${guard.errors.map(e => e.message || JSON.stringify(e)).join("; ")}; draft left unsent → ${camp.url}`); }
  if(process.env.DIGEST_AUTOSEND === "1"){
    const sent = await loops("POST", `/campaigns/${camp.id}`, {scheduling: {method: "now"}});
    console.log(`digest: ${mail.name} → ${sent.status} (${camp.url})`);
  } else {
    console.log(`digest: draft ready for review → ${camp.url}`);
  }
}

if(process.argv[1] && import.meta.url.endsWith(process.argv[1].split("/").pop())){
  main().catch(e => { console.error(e.message || e); process.exit(1); });
}
