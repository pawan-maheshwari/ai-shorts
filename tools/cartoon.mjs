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
   3. Draws an original single-panel cartoon as SVG, in code (no image
      model): two recurring characters, Ada the analyst and Bolt the
      robot, in one of five scenes picked from the story's theme.
   4. Writes cartoon/YYYY-MM-DD.svg and cartoon/latest.json, which the
      front-page pop-over reads. Keeps the last 60 days of drawings.

   A cartoon already present for the edition is left alone, so one you
   publish by hand (your own SVG/PNG + latest.json) always wins. Set
   FORCE=1 to redraw today's auto cartoon.
--------------------------------------------------------------------- */
import fs from 'node:fs';
import path from 'node:path';

const DIR = 'cartoon';
const LATEST = path.join(DIR, 'latest.json');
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

/* ---------- drawing ---------- */
const INK = '#1b1a17';
const S = `stroke="${INK}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"`;

/* Ada: tall analyst with round glasses, bun, cardigan and lanyard. (x = centre, f = floor y) */
function ada(x, f, speaking) {
  const hy = f - 212;                       // head centre
  const arm = speaking
    ? `<path d="M${x + 22} ${hy + 52} q22 -6 30 -34" fill="none" ${S}/><path d="M${x + 52} ${hy + 18} l2 -12 M${x + 52} ${hy + 18} l7 -8" fill="none" ${S}/>`
    : `<path d="M${x + 22} ${hy + 52} q12 40 6 78" fill="none" ${S}/>`;
  return `<g class="ada">
  <path d="M${x - 14} ${f - 4} l-4 -80 M${x + 12} ${f - 4} l4 -80" fill="none" ${S}/>
  <ellipse cx="${x - 22}" cy="${f - 3}" rx="13" ry="5" fill="${INK}"/><ellipse cx="${x + 20}" cy="${f - 3}" rx="13" ry="5" fill="${INK}"/>
  <path d="M${x - 26} ${hy + 40} q-6 60 -4 98 h60 q2 -38 -4 -98 q-26 -10 -52 0z" fill="#d9c49a" ${S}/>
  <path d="M${x - 24} ${f - 72} h52 l6 -34 h-64z" fill="#5c6b73" ${S}/>
  <path d="M${x - 6} ${hy + 30} l6 26 l6 -26" fill="none" ${S}/><rect x="${x - 6}" y="${hy + 62}" width="13" height="16" rx="2" fill="#fff" ${S}/>
  <path d="M${x - 24} ${hy + 52} q-14 40 -8 78" fill="none" ${S}/>
  ${arm}
  <rect x="${x - 6}" y="${hy + 20}" width="12" height="14" fill="#f1d8bd" ${S}/>
  <circle cx="${x}" cy="${hy}" r="24" fill="#f1d8bd" ${S}/>
  <path d="M${x - 24} ${hy - 2} q4 -30 26 -28 q22 2 22 28 q-10 -14 -26 -14 q-12 0 -22 14z" fill="#3b2a20" ${S}/>
  <circle cx="${x + 4}" cy="${hy - 30}" r="9" fill="#3b2a20" ${S}/>
  <circle cx="${x - 9}" cy="${hy + 2}" r="7" fill="#fff" ${S}/><circle cx="${x + 11}" cy="${hy + 2}" r="7" fill="#fff" ${S}/>
  <path d="M${x - 2} ${hy + 2} h4" ${S}/><circle cx="${x - 8}" cy="${hy + 3}" r="1.8" fill="${INK}"/><circle cx="${x + 12}" cy="${hy + 3}" r="1.8" fill="${INK}"/>
  <path d="M${x + 1} ${hy + 7} q3 4 0 6" fill="none" ${S}/>
  <path d="M${x - 7} ${hy + 15} q7 ${speaking ? 6 : 2} 14 0" fill="${speaking ? '#7a2e2e' : 'none'}" ${S}/>
</g>`;
}

/* The boss: round, balding, moustache, seated (only above-desk part drawn). */
function boss(x, deskY, speaking) {
  const hy = deskY - 86;
  return `<g class="boss">
  <path d="M${x - 44} ${deskY} q0 -50 44 -54 q44 4 44 54z" fill="#7d8a6a" ${S}/>
  <path d="M${x - 8} ${deskY - 54} l8 30 l8 -30" fill="#efe9dc" ${S}/><path d="M${x - 3} ${deskY - 50} l3 22 l3 -22z" fill="#8a1a22" ${S}/>
  <circle cx="${x}" cy="${hy}" r="30" fill="#f0cfae" ${S}/>
  <path d="M${x - 30} ${hy - 2} q-4 -14 8 -18 M${x + 30} ${hy - 2} q4 -14 -8 -18" fill="none" ${S}/>
  <path d="M${x - 14} ${hy - 22} q14 -6 28 0" fill="none" stroke="${INK}" stroke-width="2"/>
  <circle cx="${x - 10}" cy="${hy - 2}" r="2.4" fill="${INK}"/><circle cx="${x + 10}" cy="${hy - 2}" r="2.4" fill="${INK}"/>
  <path d="M${x - 15} ${hy - 9} l8 2 M${x + 15} ${hy - 9} l-8 2" ${S}/>
  <path d="M${x - 16} ${hy + 12} q8 -8 16 -2 q8 -6 16 2 q-8 6 -16 1 q-8 5 -16 -1z" fill="#6b6b6b" ${S}/>
  ${speaking ? `<ellipse cx="${x}" cy="${hy + 20}" rx="6" ry="4" fill="#7a2e2e" ${S}/>` : `<path d="M${x - 5} ${hy + 20} h10" ${S}/>`}
</g>`;
}

/* Bolt: boxy robot with antenna, round lamp eyes and a screen mouth. (x = centre, f = floor/seat y) */
function bolt(x, f, speaking, seated) {
  const by = seated ? f - 96 : f - 130;
  const legs = seated
    ? `<path d="M${x - 18} ${by + 82} v26 M${x + 18} ${by + 82} v26" ${S}/>`
    : `<path d="M${x - 18} ${by + 82} v40 M${x + 18} ${by + 82} v40" ${S}/><rect x="${x - 34}" y="${f - 10}" width="30" height="10" rx="4" fill="${INK}"/><rect x="${x + 4}" y="${f - 10}" width="30" height="10" rx="4" fill="${INK}"/>`;
  const arm = speaking
    ? `<path d="M${x + 36} ${by + 20} q30 -6 34 -40" fill="none" ${S}/><circle cx="${x + 70}" cy="${by - 22}" r="6" fill="#c9d3e6" ${S}/>`
    : `<path d="M${x + 36} ${by + 20} q20 24 14 52" fill="none" ${S}/><circle cx="${x + 50}" cy="${by + 74}" r="6" fill="#c9d3e6" ${S}/>`;
  return `<g class="bolt">
  ${legs}
  <rect x="${x - 36}" y="${by}" width="72" height="84" rx="10" fill="#c9d3e6" ${S}/>
  <rect x="${x - 20}" y="${by + 18}" width="40" height="26" rx="4" fill="#eef2f8" ${S}/>
  <circle cx="${x - 9}" cy="${by + 31}" r="3" fill="#8a1a22"/><circle cx="${x + 3}" cy="${by + 31}" r="3" fill="#c8a43a"/><circle cx="${x + 14}" cy="${by + 31}" r="3" fill="#3f7a4c"/>
  <path d="M${x - 36} ${by + 20} q-20 24 -14 52" fill="none" ${S}/><circle cx="${x - 50}" cy="${by + 74}" r="6" fill="#c9d3e6" ${S}/>
  ${arm}
  <rect x="${x - 8}" y="${by - 14}" width="16" height="14" fill="#9aa6bb" ${S}/>
  <rect x="${x - 34}" y="${by - 70}" width="68" height="58" rx="12" fill="#c9d3e6" ${S}/>
  <path d="M${x} ${by - 70} v-20" ${S}/><circle cx="${x}" cy="${by - 94}" r="6" fill="#e4b84a" ${S}/>
  <circle cx="${x - 14}" cy="${by - 48}" r="10" fill="#fffbe8" ${S}/><circle cx="${x + 14}" cy="${by - 48}" r="10" fill="#fffbe8" ${S}/>
  <circle cx="${x - 12}" cy="${by - 47}" r="3.5" fill="${INK}"/><circle cx="${x + 16}" cy="${by - 47}" r="3.5" fill="${INK}"/>
  <rect x="${x - 16}" y="${by - 30}" width="32" height="10" rx="3" fill="${speaking ? '#3f7a4c' : '#55606f'}" ${S}/>
  ${speaking ? `<path d="M${x - 11} ${by - 25} l4 -3 l4 4 l4 -4 l4 4 l4 -3" fill="none" stroke="#dff5e2" stroke-width="2"/>` : ''}
</g>`;
}

function scene(name, speaker) {
  const f = 450;                                   // floor line
  const L = speaker === 'left', R = !L;
  const wall = `<rect x="10" y="10" width="620" height="${f - 10}" fill="#f4efe2"/>
  <rect x="10" y="${f}" width="620" height="${510 - f}" fill="url(#hatch)"/>
  <path d="M10 ${f} H630" ${S}/>`;
  let back = '', mid = '', front = '';
  if (name === 'office') {
    back = `<rect x="70" y="200" width="120" height="90" fill="#dfe8ec" ${S}/><path d="M130 200 v90 M70 245 h120" ${S}/>`;
    mid = ada(190, f, L);
    front = `${boss(450, 352, R)}
  <rect x="330" y="350" width="250" height="16" fill="#a9825a" ${S}/><path d="M345 366 V${f} M565 366 V${f}" ${S}/>
  <path d="M370 350 l10 -44 h70 l-6 44z" fill="#d4d7db" ${S}/><circle cx="412" cy="328" r="5" fill="#fff" stroke="${INK}" stroke-width="2"/>
  <rect x="500" y="330" width="26" height="20" rx="3" fill="#fff" ${S}/><path d="M526 336 q10 2 0 10" fill="none" ${S}/>`;
  } else if (name === 'lab') {
    back = `<rect x="430" y="190" width="160" height="12" fill="#a9825a" ${S}/>
  <path d="M450 190 v-26 h12 v26z M480 190 l-6 -30 h18 l-6 30z" fill="#cfe3d6" ${S}/><circle cx="530" cy="172" r="16" fill="#f2d9a0" ${S}/><path d="M530 156 v-14" ${S}/>`;
    mid = `<rect x="390" y="${f - 100}" width="160" height="14" fill="#a9825a" ${S}/><path d="M400 ${f - 86} V${f} M540 ${f - 86} V${f}" ${S}/>
  <path d="M410 ${f - 100} v-22 h14 v22z M500 ${f - 100} l-8 -36 h22 l-8 36z" fill="#cfe3d6" ${S}/>
  <path d="M300 ${f - 70} h60 M310 ${f - 70} V${f} M350 ${f - 70} V${f}" fill="none" ${S}/>`;
    front = ada(160, f, L) + bolt(330, f - 70, R, true);
  } else if (name === 'boardroom') {
    back = `<path d="M90 ${f} l40 -190 l40 190 M130 260 v-12" fill="none" ${S}/><rect x="60" y="150" width="150" height="112" fill="#fff" ${S}/>
  <path d="M74 246 l30 -20 l26 8 l28 -40 l38 -30" fill="none" stroke="#3f7a4c" stroke-width="4" stroke-linecap="round"/><path d="M190 162 l6 -6 l-1 10" fill="none" stroke="#3f7a4c" stroke-width="4"/>`;
    mid = ada(260, f, L);
    front = `${boss(470, 360, R)}<rect x="350" y="358" width="250" height="16" fill="#6e4b32" ${S}/><path d="M365 374 V${f} M585 374 V${f}" ${S}/>
  <rect x="400" y="346" width="40" height="12" fill="#fff" ${S}/>`;
  } else if (name === 'hearing') {
    back = `<circle cx="300" cy="262" r="38" fill="#e6dcc3" ${S}/><circle cx="300" cy="262" r="26" fill="none" stroke="${INK}" stroke-width="2" stroke-dasharray="5 6"/><path d="M300 248 l4 9 l10 1 l-8 6 l3 10 l-9 -5 l-9 5 l3 -10 l-8 -6 l10 -1z" fill="#c8a43a" stroke="${INK}" stroke-width="2"/>`;
    front = ada(160, f, L) +
      `<path d="M104 ${f} l14 -120 h84 l14 120z" fill="#8c6a48" ${S}/><path d="M200 ${f - 118} l18 -22" ${S}/><ellipse cx="220" cy="${f - 146}" rx="5" ry="8" fill="${INK}"/>
  ${bolt(470, f - 60, R, true)}<rect x="380" y="${f - 64}" width="190" height="16" fill="#8c6a48" ${S}/><path d="M395 ${f - 48} V${f} M555 ${f - 48} V${f}" ${S}/>
  <path d="M430 ${f - 64} v-30 l16 -10" fill="none" ${S}/><ellipse cx="450" cy="${f - 106}" rx="6" ry="9" fill="${INK}"/>
  <rect x="500" y="${f - 82}" width="54" height="18" fill="#fff" ${S}/><path d="M508 ${f - 73} h38" stroke="${INK}" stroke-width="2"/>`;
  } else { // datacenter
    let racks = '';
    for (const rx of [40, 520]) {
      racks += `<rect x="${rx}" y="170" width="80" height="${f - 170}" fill="#3b3f46" ${S}/>`;
      for (let y = 186; y < f - 20; y += 26) racks += `<rect x="${rx + 10}" y="${y}" width="60" height="16" fill="#555b64" stroke="${INK}" stroke-width="1.5"/><circle cx="${rx + 60}" cy="${y + 8}" r="2.5" fill="${(y / 26) % 3 < 1 ? '#7fd18b' : '#e4b84a'}"/>`;
    }
    back = racks;
    front = ada(220, f, L) + bolt(410, f, R, false);
  }
  return wall + back + mid + front;
}

function wrap(text, max) {
  const out = []; let cur = '';
  for (const w of text.split(/\s+/)) {
    if ((cur + ' ' + w).trim().length > max && cur) { out.push(cur); cur = w; } else cur = (cur + ' ' + w).trim();
  }
  if (cur) out.push(cur);
  return out;
}

/* speaker head anchor per scene, for the bubble tail */
const HEAD = {
  office: { left: [190, 214], right: [450, 236] }, lab: { left: [160, 214], right: [330, 190] },
  boardroom: { left: [260, 214], right: [470, 244] }, hearing: { left: [160, 214], right: [470, 196] },
  datacenter: { left: [220, 214], right: [410, 226] },
};

function drawSVG({ scene: sc, speaker, line, date, alt }) {
  let size = 21, max = 40, lines = wrap(line.toUpperCase(), max);
  if (lines.length > 4) { size = 17.5; max = 50; lines = wrap(line.toUpperCase(), max); }
  const lh = size * 1.3, bh = lines.length * lh + 30;
  const [hx, hy] = HEAD[sc][speaker];
  const by = 24;
  const bubbleBottom = by + bh;
  const tx = Math.min(Math.max(hx, 120), 520);
  const tail = `M${tx - 18} ${bubbleBottom - 2} Q${tx - 6} ${(bubbleBottom + hy - 30) / 2} ${hx + (speaker === 'left' ? 10 : -10)} ${hy - 22} Q${tx + 10} ${(bubbleBottom + hy - 30) / 2} ${tx + 14} ${bubbleBottom - 2}`;
  const text = lines.map((l, i) => `<tspan x="320" y="${by + 22 + size * 0.8 + i * lh}">${esc(l)}</tspan>`).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 540" width="640" height="540" role="img" aria-labelledby="t d">
<title id="t">AIShorts cartoon, ${esc(longDate(date))}</title>
<desc id="d">${esc(alt)}</desc>
<defs>
  <pattern id="hatch" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(35)"><rect width="9" height="9" fill="#e8e0cc"/><path d="M0 0 V9" stroke="#b7ab90" stroke-width="2"/></pattern>
  <filter id="ink" x="-2%" y="-2%" width="104%" height="104%"><feTurbulence type="fractalNoise" baseFrequency="0.02" numOctaves="2" seed="${hash(date) % 97}" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="2.6" xChannelSelector="R" yChannelSelector="G"/></filter>
</defs>
<rect width="640" height="540" fill="#fffdf6"/>
<g filter="url(#ink)">
${scene(sc, speaker)}
<path d="${tail}" fill="#fff" ${S}/>
<rect x="34" y="${by}" width="572" height="${bh}" rx="26" fill="#fff" ${S}/>
<path d="${tail.split(' Q')[0]} L${tx + 14} ${bubbleBottom - 2}" stroke="#fff" stroke-width="5"/>
<rect x="10" y="10" width="620" height="500" fill="none" stroke="${INK}" stroke-width="4"/>
</g>
<text font-family="'Comic Neue','Comic Sans MS','Chalkboard SE','Marker Felt','Segoe Print',cursive" font-size="${size}" font-weight="700" fill="${INK}" text-anchor="middle" letter-spacing=".4">${text}</text>
<text x="14" y="530" font-family="Georgia,serif" font-size="12" font-style="italic" fill="#555">AIShorts cartoon · ${esc(longDate(date))}</text>
<text x="626" y="530" font-family="Georgia,serif" font-size="12" fill="#555" text-anchor="end">aishorts.biz</text>
</svg>
`;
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

const file = `${DIR}/${date}.svg`;
fs.writeFileSync(file, drawSVG({ ...draft, date, alt }));
const out = {
  date, auto: true, writer: draft.writer, scene: draft.scene, speaker: draft.speaker,
  line: draft.line, alt, image: file, width: 640, height: 540,
  story: { headline: lead.headline, url: /^https?:\/\//.test(lead.url || '') ? lead.url : '', source: lead.source || '' },
};
fs.writeFileSync(LATEST, JSON.stringify(out, null, 2) + '\n');

/* keep the last KEEP_DAYS drawings */
const cutoff = new Date(Date.parse(date + 'T00:00:00Z') - KEEP_DAYS * 864e5).toISOString().slice(0, 10);
for (const f of fs.readdirSync(DIR)) {
  const m = f.match(/^(\d{4}-\d{2}-\d{2})\.svg$/);
  if (m && m[1] < cutoff) fs.unlinkSync(path.join(DIR, f));
}
console.log(`Cartoon ${date}: ${draft.scene}, ${draft.speaker}, by ${draft.writer} — “${draft.line}”`);
