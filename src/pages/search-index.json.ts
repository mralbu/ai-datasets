import type { APIRoute } from 'astro';
import { getDatasets, getPapers, getTracks, MODALITIES, TAGS, trackCategory, url } from '../lib/data';

export const GET: APIRoute = async () => {
  const index = (await getDatasets()).map((d) => ({
    id: d.id,
    name: d.data.name,
    year: d.data.year,
    m: d.data.modality as string,
    cat: MODALITIES[d.data.modality] ?? d.data.modality,
    tags: d.data.tags.map((t) => TAGS[t]).join(' '),
    task: d.data.task,
    line: d.data.one_liner,
    who: d.data.creators ?? '',
    rel: (d.data.lineage ?? []).filter((l) => !l.id).map((l) => l.name),
    href: url(`/d/${d.id}`),
  }));

  // Papers search like datasets: by common name and title; the sub line says it is a paper.
  const papers = await getPapers();
  const pById = new Map(papers.map((p) => [p.id, p]));
  for (const p of papers) {
    index.push({
      id: p.id,
      name: p.data.short,
      year: p.data.year,
      m: p.data.category,
      cat: 'Paper',
      tags: '',
      task: `Paper: ${p.data.title}`,
      line: `${p.data.one_liner} paper`,
      who: p.data.authors,
      rel: [],
      href: url(`/p/${p.id}`),
    });
  }

  // Tracks: searchable by title, categories, intro and the papers they contain.
  for (const t of await getTracks()) {
    const stepPapers = t.data.steps.map((s) => pById.get(s.paper.id)!);
    index.push({
      id: t.id,
      name: t.data.title,
      year: Math.min(...stepPapers.map((p) => p.data.year)),
      m: trackCategory(t),
      cat: 'Track',
      tags: t.data.categories.map((c) => MODALITIES[c]).join(' '),
      task: `Track (${stepPapers.length} papers): ${t.data.one_liner}`,
      line: `${stepPapers.map((p) => p.data.short).join(' ')} ${t.data.intro} track`,
      who: '',
      rel: [],
      href: url(`/t/${t.id}`),
    });
  }

  return new Response(JSON.stringify(index), {
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
  });
};
