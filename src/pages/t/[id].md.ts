// Plain-Markdown version of each track page, linked from /llms.txt.
import type { APIRoute, GetStaticPaths } from 'astro';
import { getDatasets, getPapers, getTracks, type Dataset, type Paper, type Track } from '../../lib/data';
import { markdownResponse, trackMarkdown } from '../../lib/llms';

export const getStaticPaths = (async () => {
  const [datasets, papers, tracks] = await Promise.all([getDatasets(), getPapers(), getTracks()]);
  return tracks.map((t) => ({ params: { id: t.id }, props: { t, datasets, papers } }));
}) satisfies GetStaticPaths;

export const GET: APIRoute<{ t: Track; datasets: Dataset[]; papers: Paper[] }> = ({ props, site }) =>
  markdownResponse(trackMarkdown(props.t, site, props.datasets, props.papers, 1));
