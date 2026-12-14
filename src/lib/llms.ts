// Plain-Markdown versions of the site for language models (https://llmstxt.org):
// /llms.txt (index), /llms-full.txt (every entry in full), /d/<id>.md, /p/<id>.md and /t/<id>.md.
import {
  getDatasets, getPapers, getSamples, getTracks, MODALITIES, paperLinks, TAGS, trackTimeline, url,
  type Dataset, type Paper, type Track,
} from './data';
import { snippets, downloadRepo } from './snippets';

/** Absolute URL of a site path, e.g. https://mralbu.github.io/ai-datasets/d/mnist. */
export const abs = (site: URL | undefined, path: string) => (site ? new URL(url(path), site).href : url(path));

const hf = (repo: string) => `https://huggingface.co/datasets/${repo}`;
const oneLine = (s: string) => s.replace(/\s+/g, ' ').trim();

export const SUMMARY =
  'A small, curated museum of classic AI datasets and benchmarks across vision, language models, text, ' +
  'tabular data, time series, audio and graphs. Each entry explains why the dataset mattered, lists the key facts, shows real ' +
  'samples from the Hugging Face dataset viewer, and gives copy-paste snippets to download the full data.';

const ABOUT = `## About the site

- Entries are chosen because they changed the field, were the standard benchmark for years, or appear in every introductory course. It is not a catalog: Hugging Face already is one.
- "LLMs" is the category for language-model benchmarks and training data (instructions, preferences).
- Papers: a short list of classic papers, each linked to at least one dataset on the site. The exception is Foundations, a papers-only category for training techniques that apply to any data and any model (optimizers, normalization, regularization, initialization, backpropagation); when their data is not on the site, the entry says in words what they were tested on. Summaries are written for the site; the alphaXiv link (or the publisher, for papers not on arXiv) leads to the full text.
- Tracks: curated sequences of 4–10 papers that trace the history of a field in reading order, each with a page at /t/<id> (and /t/<id>.md) with its datasets woven in by year, and as a filter on /timeline (\`?track=<id>\`).
- Samples are a fixed random selection of rows taken once from the Hugging Face dataset viewer, so pages are stable between visits. Where the official copy cannot be read by the viewer a community copy is used; each entry names the exact repository.
- Samples stay under each dataset's own license. Gated benchmarks whose authors ask that questions not be published (GPQA, Humanity's Last Exam) are linked but not sampled.
- Download snippets use the \`hf\` CLI, the 🤗 \`datasets\` library and Polars (\`hf://datasets/<repo>@~parquet/<config>/<split>/*.parquet\`). Check license and size first: some datasets are research-only, some are hundreds of gigabytes.`;

/** Full Markdown description of one dataset. `level` is the heading level of its title. */
export function datasetMarkdown(ds: Dataset, site: URL | undefined, level = 1, papers: Paper[] = []): string {
  const d = ds.data;
  const h = (n: number) => '#'.repeat(level + n);
  const byId = (id: string) => abs(site, `/d/${id}`);
  const splits = Object.entries(d.splits).map(([k, v]) => `${k} ${v.toLocaleString('en-US')}`).join(', ');
  const tags = [MODALITIES[d.modality], ...d.tags.map((t) => TAGS[t])].join(', ');
  const s = getSamples(ds.id);

  const out: string[] = [
    `${h(0)} ${d.name} (${d.year})`,
    '',
    `> ${oneLine(d.one_liner)}`,
    '',
    `Page: ${byId(ds.id)}`,
    '',
    `${h(1)} Key facts`,
    '',
    `- Category: ${tags}`,
    `- Task: ${d.task}`,
    `- Creators: ${d.creators}`,
    `- Size: ${d.size}`,
    `- Splits: ${splits}`,
    `- Input: ${d.input}`,
    `- Labels: ${d.labels}`,
    `- License: ${d.license}`,
    d.paper && `- Paper: [${d.paper.title}](${d.paper.url})`,
    d.homepage && `- Homepage: ${d.homepage}`,
    d.pwc && `- Leaderboard (Papers with Code): ${d.pwc}`,
    `- Hugging Face: [${downloadRepo(ds)}](${hf(downloadRepo(ds))})`,
    downloadRepo(ds) !== d.source.hf && `- Samples on the site come from: [${d.source.hf}](${hf(d.source.hf)})`,
    s?.revision && `- Sampled at Hub revision ${s.revision} (${s.fetched_at.slice(0, 10)})`,
    '',
    `${h(1)} Why it matters`,
    '',
    oneLine(d.why),
  ].filter((x): x is string => x !== undefined && x !== false && x !== null);

  if (d.trivia.length) out.push('', `${h(1)} Worth knowing`, '', ...d.trivia.map((t) => `- ${oneLine(t)}`));

  const notes = Object.entries(d.config_notes);
  if (notes.length) out.push('', `${h(1)} Configs`, '', ...notes.map(([k, v]) => `- \`${k}\`: ${oneLine(v)}`));

  out.push('', `${h(1)} Get the data`, '');
  if (d.download.gated) out.push(`Gated: log in and accept the terms on ${hf(downloadRepo(ds))} first.`, '');
  if (d.download.note) out.push(oneLine(d.download.note), '');
  for (const sn of snippets(ds)) out.push('```' + sn.lang, sn.code, '```', '');
  out.pop();

  if (d.lineage.length) {
    out.push('', `${h(1)} Related datasets`, '');
    for (const l of d.lineage) {
      const href = l.hf ? hf(l.hf) : l.url;
      const name = href ? `[${l.name}](${href})` : l.name;
      out.push(`- ${name}${l.note ? `: ${l.note}` : ''}${l.id ? ` (on this site: ${byId(l.id)})` : ''}`);
    }
  }
  if (d.landmark_papers.length) {
    out.push('', `${h(1)} Landmark papers`, '', ...d.landmark_papers.map((p) => `- [${p.title}](${p.url}) (${p.year})`));
  }
  const here = papers.filter((p) => p.data.datasets.some((r) => r.id === ds.id));
  if (here.length) {
    out.push('', `${h(1)} Papers on this site that use it`, '', ...here.map((p) => `- [${p.data.short} (${p.data.year})](${abs(site, `/p/${p.id}.md`)}): ${oneLine(p.data.one_liner)}`));
  }
  return out.join('\n') + '\n';
}

/** Full Markdown description of one paper. `level` is the heading level of its title. */
export function paperMarkdown(
  p: Paper,
  site: URL | undefined,
  datasets: Dataset[],
  papers: Paper[],
  level = 1,
  tracks: Track[] = [],
): string {
  const d = p.data;
  const h = (n: number) => '#'.repeat(level + n);
  const l = paperLinks(d);
  const dsById = new Map(datasets.map((x) => [x.id, x]));
  const pById = new Map(papers.map((x) => [x.id, x]));
  const ref = (x: Paper) => `[${x.data.short} (${x.data.year})](${abs(site, `/p/${x.id}.md`)})`;
  const children = papers.filter((x) => x.data.builds_on.some((b) => b.id === p.id));
  const inTracks = tracks
    .map((t) => ({ t, idx: t.data.steps.findIndex((s) => s.paper.id === p.id) }))
    .filter((x) => x.idx >= 0);
  const out: string[] = [
    `${h(0)} ${d.short} (${d.year})`,
    '',
    `> ${oneLine(d.one_liner)}`,
    '',
    `Page: ${abs(site, `/p/${p.id}`)}`,
    '',
    `${h(1)} Key facts`,
    '',
    `- Title: ${d.title}`,
    `- Authors: ${d.authors}`,
    `- Venue: ${d.venue}`,
    `- Category: ${MODALITIES[d.category]}`,
    `- Paper: ${l.alphaxiv ?? l.main}`,
    '',
    `${h(1)} Why it matters`,
    '',
    oneLine(d.why),
    '',
    `${h(1)} The idea`,
    '',
    oneLine(d.idea),
    '',
    `${h(1)} The result`,
    '',
    oneLine(d.result),
    '',
    `${h(1)} The data`,
    '',
    ...d.datasets.map((r) => dsById.get(r.id)!).map((x) => `- [${x.data.name} (${x.data.year})](${abs(site, `/d/${x.id}.md`)}): ${oneLine(x.data.one_liner)}`),
    ...(d.tested_on ? [`- ${d.datasets.length ? 'Also tested on' : 'Tested on (not on this site)'}: ${oneLine(d.tested_on)}`] : []),
  ];
  if (d.builds_on.length) out.push('', `${h(1)} Builds on`, '', ...d.builds_on.map((r) => `- ${ref(pById.get(r.id)!)}`));
  if (children.length) out.push('', `${h(1)} Led to`, '', ...children.map((x) => `- ${ref(x)}`));
  if (inTracks.length) {
    out.push(
      '',
      `${h(1)} Part of`,
      '',
      ...inTracks.map(({ t, idx }) => `- [${t.data.title}](${abs(site, `/t/${t.id}.md`)}) (step ${idx + 1} of ${t.data.steps.length})`),
    );
  }
  return out.join('\n') + '\n';
}

/** Full Markdown description of one track. `level` is the heading level of its title. */
export function trackMarkdown(t: Track, site: URL | undefined, datasets: Dataset[], papers: Paper[], level = 1): string {
  const d = t.data;
  const h = (n: number) => '#'.repeat(level + n);
  const dsById = new Map(datasets.map((x) => [x.id, x]));
  const pById = new Map(papers.map((x) => [x.id, x]));
  const items = trackTimeline(t, dsById, pById);
  const cats = d.categories.map((c) => MODALITIES[c]).join(', ');
  const out: string[] = [
    `${h(0)} ${d.title}`,
    '',
    `> ${oneLine(d.one_liner)}`,
    '',
    `Page: ${abs(site, `/t/${t.id}`)}`,
    `Timeline: ${abs(site, `/timeline?track=${t.id}`)}`,
    ...(d.pwc ? [`Papers with Code: ${d.pwc}`] : []),
    ...d.links.map((l) => `${l.title}: ${l.url}`),
    ...(cats ? [`Categories: ${cats}`] : []),
    '',
    oneLine(d.intro),
    '',
    `${h(1)} Sequence`,
    '',
    ...items.map((it) =>
      it.kind === 'dataset'
        ? `- **${it.year} · Dataset:** [${it.ds.data.name}](${abs(site, `/d/${it.ds.id}.md`)}) — ${oneLine(it.ds.data.one_liner)}`
        : `- **${it.year} · Step ${it.step}:** [${it.p.data.short}](${abs(site, `/p/${it.p.id}.md`)}) — ${oneLine(it.note)}`,
    ),
  ];
  return out.join('\n') + '\n';
}

async function grouped() {
  const all = await getDatasets();
  return Object.keys(MODALITIES)
    .map((m) => ({ m, items: all.filter((d) => d.data.modality === m) }))
    .filter((g) => g.items.length);
}

/** /llms.txt: what the site is, then one linked line per dataset, grouped by category. */
export async function llmsTxt(site: URL | undefined): Promise<string> {
  const groups = await grouped();
  const count = groups.reduce((n, g) => n + g.items.length, 0);
  const out = [
    '# AI Datasets',
    '',
    `> ${SUMMARY}`,
    '',
    `The site has ${count} datasets, a list of classic papers that use them, and curated reading tracks, each with its own page. Every dataset, paper and track page has a plain-Markdown version at the same URL plus \`.md\` ` +
      `(for example ${abs(site, '/d/mnist.md')}); ${abs(site, '/llms-full.txt')} has all of them in one file. ` +
      `The source, one YAML file per dataset, paper or track, is at https://github.com/mralbu/ai-datasets.`,
    '',
    ABOUT,
  ];
  for (const { m, items } of groups) {
    out.push('', `## ${MODALITIES[m]}`, '');
    for (const ds of items) {
      const tags = ds.data.tags.length ? ` [${ds.data.tags.map((t) => TAGS[t]).join(', ')}]` : '';
      out.push(`- [${ds.data.name} (${ds.data.year})](${abs(site, `/d/${ds.id}.md`)}): ${oneLine(ds.data.one_liner)} ${ds.data.task}.${tags}`);
    }
  }
  const [papers, tracks] = await Promise.all([getPapers(), getTracks()]);
  const dsById = new Map(groups.flatMap((g) => g.items).map((x) => [x.id, x]));
  const pById = new Map(papers.map((x) => [x.id, x]));
  if (tracks.length) {
    out.push(
      '',
      '## Tracks',
      '',
      'Curated sequences of papers tracing the history of a field. Each has a page at /t/<id> and a Markdown version at /t/<id>.md; the same ids filter /timeline?track=<id>.',
      '',
      ...tracks.map((t) => {
        const chain = t.data.steps.map((s) => pById.get(s.paper.id)!.data.short).join(' → ');
        return `- [${t.data.title}](${abs(site, `/t/${t.id}.md`)}): ${oneLine(t.data.one_liner)} (${chain})`;
      }),
    );
  }
  out.push(
    '',
    '## Papers',
    '',
    `Classic papers, linked to the datasets on this site they were trained or measured on. Each has a Markdown page at /p/<id>.md.`,
    '',
    ...papers.map((p) => `- [${p.data.short} (${p.data.year})](${abs(site, `/p/${p.id}.md`)}): ${oneLine(p.data.one_liner)} ${p.data.datasets.length ? `Data: ${p.data.datasets.map((r) => dsById.get(r.id)!.data.name).join(', ')}.` : `Tested on: ${oneLine(p.data.tested_on!)}`} [${MODALITIES[p.data.category]}]`),
  );
  out.push(
    '',
    '## Optional',
    '',
    `- [Everything in full](${abs(site, '/llms-full.txt')}): every dataset, paper and track entry in one file`,
    `- [Catalog](${abs(site, '/')}): the HTML catalog, filterable by category and by tag (\`?tag=medical\`, \`remote-sensing\`, \`driving\`, \`retrieval\`)`,
    `- [Papers](${abs(site, '/papers')}): the HTML list of papers, filterable by category`,
    `- [Tracks](${abs(site, '/tracks')}): every reading track, grouped by category`,
    `- [Timeline](${abs(site, '/timeline')}): datasets, papers, or both by year (\`?show=datasets|papers|both\`, \`?track=<id>\`)`,
    `- [About](${abs(site, '/about')}): how entries are chosen and where samples come from`,
    `- [Source on GitHub](https://github.com/mralbu/ai-datasets): the Astro site, the dataset, paper and track YAML files, and the sampling script`,
  );
  return out.join('\n') + '\n';
}

/** /llms-full.txt: the index header, then every dataset, track and paper in full. */
export async function llmsFullTxt(site: URL | undefined): Promise<string> {
  const groups = await grouped();
  const [datasets, papers, tracks] = await Promise.all([getDatasets(), getPapers(), getTracks()]);
  const out = ['# AI Datasets', '', `> ${SUMMARY}`, '', `Index: ${abs(site, '/llms.txt')}`, '', ABOUT];
  for (const { m, items } of groups) {
    out.push('', `## ${MODALITIES[m]}`);
    for (const ds of items) out.push('', datasetMarkdown(ds, site, 3, papers).trimEnd());
  }
  if (tracks.length) {
    out.push('', '## Tracks');
    for (const t of tracks) out.push('', trackMarkdown(t, site, datasets, papers, 3).trimEnd());
  }
  out.push('', '## Papers');
  for (const p of papers) out.push('', paperMarkdown(p, site, datasets, papers, 3, tracks).trimEnd());
  return out.join('\n') + '\n';
}

export const markdownResponse = (body: string) =>
  new Response(body, { headers: { 'Content-Type': 'text/markdown; charset=utf-8' } });
