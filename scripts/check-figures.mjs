// Post-build smoke check for paper figures in dist/.
// Verifies every entry in PaperFigure.astro renders non-empty markup (when its required samples
// are present), contains no broken template artifacts (undefined, NaN, [object ), and points only
// to local sample assets that exist in dist/.
import fs from 'node:fs';
import path from 'node:path';

const dist = path.resolve('dist');
const pf = fs.readFileSync(path.resolve('src/components/figures/PaperFigure.astro'), 'utf8');
const hasSamples = fs.existsSync(path.resolve('src/generated')) &&
  fs.readdirSync(path.resolve('src/generated')).some((f) => f.endsWith('.json'));

// Parse entries from FIGURES in PaperFigure.astro.
const block = pf.slice(pf.indexOf('const FIGURES'), pf.indexOf('const entry = FIGURES'));
const entries = [...block.matchAll(/^\s+'?([a-z0-9-]+)'?:\s*\{([\s\S]*?)^\s+\},/gm)].map((m) => ({
  id: m[1],
  needsSample: /\bneeds:\s*/.test(m[2]),
}));

if (!entries.length) {
  console.error('check-figures: could not parse any entries from PaperFigure.astro');
  process.exit(1);
}

const errors = [];
let checked = 0;

for (const { id, needsSample } of entries) {
  const page = path.join(dist, 'p', id, 'index.html');
  if (!fs.existsSync(page)) {
    errors.push(`${id}: missing built page dist/p/${id}/index.html`);
    continue;
  }
  const html = fs.readFileSync(page, 'utf8');
  const m = html.match(/<figure class="card fig"[^>]*>([\s\S]*?)<\/figure>/);
  if (!m) {
    if (!needsSample || hasSamples) {
      errors.push(`${id}: <figure class="card fig"> was not rendered`);
    }
    continue;
  }

  checked++;
  const body = m[1].split('<figcaption')[0].trim();
  if (!body) {
    errors.push(`${id}: figure rendered empty (only <figcaption>)`);
    continue;
  }
  for (const bad of ['undefined', 'NaN', '[object ', '>null<']) {
    if (body.includes(bad)) errors.push(`${id}: figure HTML contains ${JSON.stringify(bad)}`);
  }
  for (const attr of body.matchAll(/(?:src|href)="([^"]*\/samples\/[^"]+)"/g)) {
    const rel = attr[1].replace(/^\/(?:[^/]+\/)?samples\//, 'samples/');
    if (!fs.existsSync(path.join(dist, rel))) {
      errors.push(`${id}: missing sample asset dist/${rel}`);
    }
  }
}

if (errors.length) {
  console.error(`check-figures: ${errors.length} issue(s) found:\n` + errors.map((e) => `  - ${e}`).join('\n'));
  process.exit(1);
}
console.log(`check-figures: OK (${checked}/${entries.length} figures verified${hasSamples ? ' with samples' : ', no local samples'})`);
