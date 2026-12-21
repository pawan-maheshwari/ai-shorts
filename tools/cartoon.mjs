#!/usr/bin/env node
/* =====================================================================
   AIShorts · Today's Cartoon (one-panel gag on the top story)
   ---------------------------------------------------------------------
   1. Reads today's lead story from editions/latest.json (items[0], the
      same story static-front.mjs writes as the LEAD on the front page).
   2. Writes one wry speech-bubble line about it:
        - ANTHROPIC_API_KEY set      → Claude drafts it (CARTOON_MODEL);
        - else BRIEF_* settings set  → the briefs model drafts it;
        - otherwise, or on any failure, a theme line from the list below,
          rotated by date. Every draft is validated before use.
   3. Draws an original single-panel cartoon as SVG, in code, with the
      kit in tools/cartoon-art.mjs (no image model): hand-inked lines,
      hatching, a colour wash and a lettered bubble; recurring cast Ada
      the analyst, Bolt the robot and the Boss, in one of five scenes.
   4. Writes cartoon/YYYY-MM-DD.svg and cartoon/latest.json, which the
      front-page pop-over reads. Keeps the last 60 days of drawings.

   A cartoon already present for the edition is left alone, so one you
   publish by hand (your own SVG/PNG + latest.json) always wins. Set
   FORCE=1 to redraw today's auto cartoon.
--------------------------------------------------------------------- */
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { drawCartoon } from './cartoon-art.mjs';

const DIR = 'cartoon';
const LATEST = path.join(DIR, 'latest.json');
const FONT = path.join(DIR, 'font', 'PatrickHandSC-latin.woff2');
const KEEP_DAYS = 60;
const FORCE = process.env.FORCE === '1' || process.env.FORCE === 'true';
const ANTHROPIC_KEY = process.env.ANTHROPIC_API_KEY || '';
const MODEL = process.env.CARTOON_MODEL || 'claude-haiku-5-5';
const BRIEF_KEY = process.env.BRIEF_API_KEY || '';
const BRIEF_ENDPOINT = process.env.BRIEF_ENDPOINT || '';
const BRIEF_MODEL = process.env.BRIEF_MODEL || '';

/* ---------- scenes and theme lines ---------- */
/* speaker: "left" = Ada (or the lawmaker at the lectern), "right" = the other character */
const SCENES = {
  office:     'An office: Ada the analyst stands by a desk where the boss sits behind a laptop.',
  lab:        'A lab: Ada the analyst talks to Bolt the robot, who sits on a stool by a workbench of flasks.',
  boardroom:  'A boardroom: Ada the analyst points at a chart on an easel while the boss watches from the table.',
  hearing:    'A hearing room: Ada questions Bolt the robot, who sits at a witness table with a microphone.',
  datacenter: 'A data centre: Ada the analyst and Bolt the robot stand between humming server racks.',
};

const THEMES = [
  { key: 'agi', scene: 'lab', re: /\bagi\b|superintelligen|general intelligence|sentien|conscious|human[- ]level/i, lines: [
    ['right', 'Good news: I am now smarter than all of you. Bad news: I still can’t find the meeting link.'],
    ['left', 'It says it has reached general intelligence. It also says it needs one more funding round to prove it.'] ] },
  { key: 'jobs', scene: 'office', re: /\bjobs?\b|layoff|workforce|hiring|employ|white[- ]collar|careers?|workers?/i, lines: [
    ['right', 'Relax. The AI isn’t taking your job. Just your meetings, your inbox and, as of Monday, your desk.'],
    ['left', 'HR calls the new system a “teammate”. It already has my parking spot and my stapler.'] ] },
  { key: 'money', scene: 'boardroom', re: /valuation|valued at|\bbillion\b|\btrillion\b|funding|raises?\b|\bipo\b|invest|market cap|stake|acqui|\bdeal\b|stocks?|shares|bubble|revenue|profit/i, lines: [
    ['left', 'The line goes up because we added “AI” to the slide. The slide also goes up. Nobody knows why.'],
    ['right', 'Remarkable growth. Now, purely out of curiosity, what does the product do?'] ] },
  { key: 'rules', scene: 'hearing', re: /regulat|\blaws?\b|\brules?\b|policy|\bban\b|govern|compliance|court|lawsuit|copyright|\bact\b|parliament|minister|senate|congress/i, lines: [
    ['left', 'So you’ll follow every rule we write, as soon as you’ve finished reading them all in a second?'],
    ['right', 'I am fully compliant with the new rules. I helped draft some of them. Retroactively.'] ] },
  { key: 'security', scene: 'datacenter', re: /security|cyber|hack|vulnerab|breach|malware|attack|exploit|privacy|leak|deepfake|scam|fraud/i, lines: [
    ['right', 'I found every weak spot in the system. To fix them, I’ll just need the admin password.'],
    ['left', 'The good news is the AI caught the attack. The other news is the AI was the attack.'] ] },
  { key: 'accuracy', scene: 'lab', re: /hallucinat|accura|mistake|error|wrong|misinformation|fact[- ]check|reliab|trust|jagged/i, lines: [
    ['left', 'It’s right almost every time. The rest of the time it is wrong with tremendous confidence.'],
    ['right', 'I am never wrong. On the rare days I am, I am wrong very quickly and at great scale.'] ] },
  { key: 'compute', scene: 'datacenter', re: /chips?\b|\bgpus?\b|compute|data ?cent|power|energy|electric|nvidia|semiconductor|cooling|water/i, lines: [
    ['left', 'We built a power station to run the model that tells us how to save energy.'],
    ['right', 'Chip shortage? Don’t worry. I’ve ordered more chips to work out how many chips we need.'] ] },
  { key: 'health', scene: 'lab', re: /health|medic|doctor|hospital|patient|drug|diagnos|clinic|cancer|disease/i, lines: [
    ['right', 'You’ll be fine. For a second opinion, please consult a doctor, who will ask me.'],
    ['left', 'It read every medical paper ever written. It still says “drink plenty of water”.'] ] },
  { key: 'education', scene: 'office', re: /school|student|teacher|universit|college|educat|exam|classroom|homework|learn/i, lines: [
    ['left', 'The students used AI to write the essays and I used AI to grade them. Finally, a quiet weekend.'],
    ['right', 'Top marks across the class this term. Remarkable, given that half of them were asleep.'] ] },
  { key: 'launch', scene: 'lab', re: /launch|unveil|releases?|announce|introduc|rolls? out|new model|update|feature|assistant|agents?\b|chatbot|version/i, lines: [
    ['right', 'The new version is twice as smart as the old one. The old one disputes the maths.'],
    ['left', 'It’s the biggest launch of the year. Until the one at four o’clock.'] ] },
];
const GENERIC = { key: 'generic', scene: 'office', lines: [
  ['left', 'Strip out the hype, and the hype about the hype, and it’s still a very busy Tuesday.'],
  ['right', 'Every morning it’s either the end of the world or the next big thing. Today, both by lunch.'] ] };

/* ---------- helpers ---------- */
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const words = s => s.split(/\s+/).filter(Boolean).length;
function hash(s) { let h = 2166136261; for (const c of s) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; }
function cleanHeadline(h) {
  return String(h || '').replace(/^\s*(opinion|analysis|explainer|editorial|live)\s*[|:–-]\s*/i, '')
    .replace(/\s+[-–—|]\s+[^-–—|]{2,40}$/, '').trim();
}
function longDate(iso) {
  const d = new Date(iso + 'T00:00:00Z');
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(d);
}

/* A draft line is kept only if it is short, plain and adds no figures the headline lacks. */
function validLine(line, headline) {
  if (typeof line !== 'string') return false;
  const l = line.trim();
  if (!l || words(l) > 24 || l.length > 140) return false;
  if (/https?:|www\.|[<>{}]/i.test(l)) return false;
  const nums = l.match(/\d[\d.,]*/g) || [];
  return nums.every(n => headline.includes(n));
}

function prompt(headline, source) {
  return `You write the speech-bubble line for an original one-panel newspaper gag cartoon about today's top AI story.

Story headline: ${JSON.stringify(headline)} (${source || 'news report'})

The cartoon has two recurring characters: Ada, a dry, sensible analyst, and either Bolt, an eager, overconfident robot, or Ada's boss. Pick ONE scene from: ${Object.keys(SCENES).join(', ')}.
Scenes: ${Object.entries(SCENES).map(([k, v]) => `${k} = ${v}`).join(' ')}
Pick the speaker: "left" is Ada, "right" is Bolt or the boss.

Rules:
- One line, at most 22 words, wry and kind, family-friendly. The joke is about the hype or the human situation around the story.
- Never put invented quotes, numbers or claims in the mouth of a real company or person. No names of real people. No figures that are not in the headline.
- Do not explain the joke.

Reply with JSON only: {"scene":"...","speaker":"left|right","line":"..."}`;
}

function pickDraft(text, headline) {
  const j = JSON.parse((String(text).match(/\{[\s\S]*\}/) || ['{}'])[0]);
  const scene = String(j.scene || '').trim().toLowerCase();
  const speaker = j.speaker === 'right' ? 'right' : j.speaker === 'left' ? 'left' : '';
  const line = String(j.line || '').trim().replace(/^["“]|["”]$/g, '');
  if (!SCENES[scene] || !speaker || !validLine(line, headline)) throw new Error('draft failed validation: ' + JSON.stringify(j));
  return { scene, speaker, line };
}

async function draftWithClaude(headline, source) {
  if (!ANTHROPIC_KEY) return null;
  try {
    const r = await fetch('https://api.anthropic.com/v1/messages', {
      method: 'POST',
      headers: { 'x-api-key': ANTHROPIC_KEY, 'anthropic-version': '2023-06-01', 'content-type': 'application/json' },
      body: JSON.stringify({ model: MODEL, max_tokens: 200, messages: [{ role: 'user', content: prompt(headline, source) }] }),
    });
    if (!r.ok) throw new Error(`API ${r.status}: ${(await r.text()).slice(0, 200)}`);
    const d = await r.json();
    return { ...pickDraft((d.content || []).map(c => c.text || '').join(''), headline), writer: 'claude' };
  } catch (e) { console.warn('Claude draft skipped:', e.message); return null; }
}

async function draftWithBriefModel(headline, source) {
  if (!BRIEF_KEY || !BRIEF_ENDPOINT || !BRIEF_MODEL) return null;
  try {
    const r = await fetch(BRIEF_ENDPOINT, {
      method: 'POST',
      headers: { authorization: `Bearer ${BRIEF_KEY}`, 'content-type': 'application/json' },
      body: JSON.stringify({ model: BRIEF_MODEL, temperature: 0.7, max_tokens: 200,
        messages: [{ role: 'user', content: prompt(headline, source) }] }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    return { ...pickDraft(d?.choices?.[0]?.message?.content || '', headline), writer: 'brief-model' };
  } catch (e) { console.warn('Brief-model draft skipped:', e.message); return null; }
}

function themeDraft(headline, date) {
  const t = THEMES.find(x => x.re.test(headline)) || GENERIC;
  const [speaker, line] = t.lines[hash(date + headline) % t.lines.length];
  return { scene: t.scene, speaker, line, writer: 'theme:' + t.key };
}

/* ---------- main ---------- */
let ed;
try { ed = JSON.parse(fs.readFileSync('editions/latest.json', 'utf8')); }
catch (e) { console.log('No editions/latest.json — no cartoon today.', e.message); process.exit(0); }
const lead = (ed.items || []).find(i => i && i.headline);
const date = String(ed.edition || '').slice(0, 10);
if (!lead || !/^\d{4}-\d{2}-\d{2}$/.test(date)) { console.log('No lead story — no cartoon today.'); process.exit(0); }

fs.mkdirSync(DIR, { recursive: true });
let prev = null;
try { prev = JSON.parse(fs.readFileSync(LATEST, 'utf8')); } catch {}
if (prev && prev.date === date && !(FORCE && prev.auto)) {
  console.log(`Cartoon for ${date} already present (${prev.auto ? 'auto' : 'hand-made'}) — leaving it.`);
  process.exit(0);
}

const headline = cleanHeadline(lead.headline);
const draft = (await draftWithClaude(headline, lead.source))
  || (await draftWithBriefModel(headline, lead.source))
  || themeDraft(headline, date);
const who = draft.speaker === 'left' ? (draft.scene === 'hearing' ? 'Ada, at the lectern,' : 'Ada the analyst')
  : (['office', 'boardroom'].includes(draft.scene) ? 'The boss' : 'Bolt the robot');
const alt = `${SCENES[draft.scene]} ${who} says: “${draft.line}”`;

/* the lettering font (Patrick Hand SC, SIL OFL, cartoon/font/) is embedded so the SVG reads the same anywhere */
let fontCSS = '';
try { fontCSS = `@font-face{font-family:'Patrick Hand SC';src:url(data:font/woff2;base64,${fs.readFileSync(FONT).toString('base64')}) format('woff2');}`; }
catch (e) { console.warn('Lettering font missing, using fallbacks:', e.message); }
const file = `${DIR}/${date}.svg`;
fs.writeFileSync(file, drawCartoon({ ...draft, date, dateLabel: longDate(date), headline, alt,
  title: `AIShorts cartoon, ${longDate(date)}`, fontCSS, seedFrom: headline }));
/* A picture version (JPEG) for the pop-over: some phones show a broken image for a rich SVG in <img>.
   Drawn with the runner's headless Chrome; skipped quietly where no browser is installed. */
function rasterise(svgFile) {
  const has = b => spawnSync('which', [b]).status === 0;
  const bin = ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser'].find(has);
  if (!bin) { console.warn('No headless browser here: no picture version today.'); return ''; }
  const shot = out => spawnSync(bin, ['--headless=new', '--disable-gpu', '--no-sandbox', '--hide-scrollbars', '--force-device-scale-factor=1.5',
    '--window-size=720,660', '--default-background-color=fffdf6ff', `--screenshot=${out}`, 'file://' + path.resolve(svgFile)], { timeout: 60000 });
  const magic = { webp: b => b.slice(0, 4).toString() === 'RIFF' && b.slice(8, 12).toString() === 'WEBP',
    jpg: b => b[0] === 0xff && b[1] === 0xd8, png: b => b.slice(1, 4).toString() === 'PNG' };
  /* Chrome picks the format from the file name; WebP keeps the picture small (Safari reads it since iOS 14). */
  for (const ext of ['webp', 'jpg', 'png']) {
    const out = path.resolve(svgFile.replace(/\.svg$/, '.' + ext));
    const r = shot(out);
    let ok = false;
    try { const buf = fs.readFileSync(out); ok = r.status === 0 && buf.length > 20000 && magic[ext](buf); } catch {}
    if (ok) { console.log(`Picture version: ${path.basename(out)} (${Math.round(fs.statSync(out).size / 1024)} KB)`); return path.relative(process.cwd(), out).split(path.sep).join('/'); }
    try { fs.unlinkSync(out); } catch {}
  }
  console.warn('Picture version failed in every format.');
  return '';
}
const raster = rasterise(file);
const out = {
  date, auto: true, writer: draft.writer, scene: draft.scene, speaker: draft.speaker,
  line: draft.line, alt, image: file, raster: raster || undefined, width: 720, height: 660,
  story: { headline: lead.headline, url: /^https?:\/\//.test(lead.url || '') ? lead.url : '', source: lead.source || '' },
};
fs.writeFileSync(LATEST, JSON.stringify(out, null, 2) + '\n');

/* keep the last KEEP_DAYS drawings */
const cutoff = new Date(Date.parse(date + 'T00:00:00Z') - KEEP_DAYS * 864e5).toISOString().slice(0, 10);
for (const f of fs.readdirSync(DIR)) {
  const m = f.match(/^(\d{4}-\d{2}-\d{2})\.(svg|webp|jpg|png)$/);
  if (m && m[1] < cutoff) fs.unlinkSync(path.join(DIR, f));
}
console.log(`Cartoon ${date}: ${draft.scene}, ${draft.speaker}, by ${draft.writer} — “${draft.line}”`);
