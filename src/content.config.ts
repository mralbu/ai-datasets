import { defineCollection, reference } from 'astro:content';
import { glob } from 'astro/loaders';
import { z } from 'astro/zod';
import { TAGS, type Tag } from './lib/tags';

const link = z.object({ title: z.string(), url: z.url() });

// How samples are rendered. Field names refer to columns in the Hugging Face dataset.
const display = z.discriminatedUnion('kind', [
  z.object({
    kind: z.literal('image'),
    image: z.string(),
    label: z.string().optional(),
    scale: z.number().default(4), // enlargement for small images
    thumb: z.number().optional(), // fixed thumbnail height (px) for large images
    class_grid: z.boolean().default(false), // also show one example per class
    short_labels: z.boolean().default(false), // "tench, Tinca tinca" -> "tench"
  }),
  z.object({
    kind: z.literal('boxes'),
    image: z.string(),
    objects: z.string(), // COCO-style struct of lists: bbox [x, y, w, h] in pixels, plus a label list
    label: z.string().default('label'), // name of the label list inside objects (Pascal VOC copies call it category)
    names: z.array(z.string()).optional(), // class names by id, when the labels are plain integers (KITTI's copy)
    ignore: z.array(z.string()).default([]), // classes drawn as dashed "don't care" regions, without a label
  }),
  z.object({
    kind: z.literal('text'),
    text: z.string(),
    label: z.string().optional(),
    summary: z.string().optional(), // reference summary, shown on demand (CNN/DailyMail)
    caption: z.string().optional(), // small muted line under the text, e.g. the source URL (C4)
  }),
  z.object({
    kind: z.literal('table'),
    chart: z
      .object({
        type: z.enum(['scatter', 'rate']).default('scatter'),
        x: z.string(),
        y: z.string(),
        color: z.string().optional(),
        title: z.string().optional(),
        y_title: z.string().optional(),
      })
      .optional(),
    columns: z.array(z.string()).optional(), // columns to show (default: all)
    // A suite of tables: the target column of each member (by config), when it is not the last one.
    targets: z.record(z.string(), z.string()).optional(),
  }),
  z.object({
    kind: z.literal('qa'),
    question: z.string(),
    answer: z.string(),
    tags: z.array(z.string()).default([]), // fields shown as small tags (e.g. MATH's subject and level)
    input: z.string().optional(), // extra input under the question (Alpaca), or {contexts, labels} sections (PubMedQA)
    verdict: z.string().optional(), // a short final answer shown as a badge above the answer (PubMedQA's yes/no/maybe)
    wrong: z.string().optional(), // list of incorrect answers, shown with the solution (TruthfulQA)
    step_labels: z.string().optional(), // parallel list of step ratings (e.g. PRM800K true/false per step)
    answer_label: z.string().default('Show solution'),
    math: z.boolean().default(false), // render $…$ LaTeX with KaTeX
  }),
  // answers: SQuAD's {text, answer_start}, or a list of {span_text, span_start} (Natural Questions);
  // question: a string, or a list of {input_text}.
  z.object({ kind: z.literal('extractive'), context: z.string(), question: z.string(), answers: z.string(), title: z.string().optional() }),
  // Multi-hop QA over several paragraphs (HotpotQA): context {title, sentences}, supporting_facts {title, sent_id}.
  z.object({
    kind: z.literal('multihop'), question: z.string(), answer: z.string(), context: z.string(), supporting: z.string(),
    tags: z.array(z.string()).default([]),
  }),
  z.object({ kind: z.literal('mcq'), question: z.string(), choices: z.string(), answer: z.string(), subject: z.string().optional(), context: z.string().optional() }),
  z.object({
    kind: z.literal('code'),
    prompt: z.string(),
    solution: z.string().optional(),
    tests: z.string().optional(),
    title: z.string().optional(),
    // Shiki language per field; 'text' renders the prompt as prose (a GitHub issue, say).
    prompt_lang: z.string().default('python'),
    solution_lang: z.string().default('python'),
    tests_lang: z.string().default('python'),
    prompt_label: z.string().default('The prompt the model sees:'),
    solution_label: z.string().default('Reference solution'),
    tests_label: z.string().default('Unit tests (not shown to the model)'),
  }),
  z.object({
    kind: z.literal('audio'),
    audio: z.string(),
    text: z.string().optional(), // transcript (speech recognition, text-to-speech)
    label: z.string().optional(), // class name, or a list of them (sound classification)
    speaker: z.string().optional(),
  }),
  z.object({ kind: z.literal('grid'), train: z.string(), test: z.string() }),
  z.object({ kind: z.literal('record'), label: z.string().optional() }),
  // A photo with what annotators said about it: a list of captions, or true/false attributes.
  // labels: a list-of-strings field shown as tags (ChestX-ray14's findings), with `none` when empty;
  // details: {Label: field} shown as a small line (age, sex, view).
  z.object({
    kind: z.literal('annotated'), image: z.string(), captions: z.string().optional(), attributes: z.boolean().default(false), thumb: z.number().default(220),
    labels: z.string().optional(), none: z.string().default('none'), details: z.record(z.string(), z.string()).default({}),
  }),
  // Multiple choice over one or more images (MMMU); options may be a list or a Python-style list string.
  z.object({ kind: z.literal('image_mcq'), images: z.array(z.string()), question: z.string(), options: z.string(), answer: z.string(), subject: z.string().optional() }),
  // Two answers to the same conversation, one preferred by a human rater (RLHF data).
  z.object({ kind: z.literal('preference'), chosen: z.string(), rejected: z.string() }),
  // Polygon segmentation (ADE20K-style objects with name, polygon {x, y}, depth rank and part level).
  z.object({ kind: z.literal('segmentation'), image: z.string(), objects: z.string(), scene: z.string().optional() }),
  // Per-pixel annotations rasterized by the sampler (source.dense): label maps, depth, surface normals.
  z.object({
    kind: z.literal('dense'),
    image: z.string(),
    layers: z.array(z.object({
      field: z.string(),
      type: z.enum(['labels', 'depth', 'normals']),
      name: z.string(),
      outline: z.boolean().default(false), // labels: draw region borders only (a lesion outline), not filled masks
      // labels: the pixel value is the id; classes without a color (void, unlabeled) stay transparent
      classes: z.array(z.object({ id: z.number(), name: z.string(), color: z.string().optional() })).optional(),
    })).min(1),
  }),
  // A search query with candidate passages, some marked relevant (MS MARCO); answers shown on demand.
  z.object({
    kind: z.literal('retrieval'), query: z.string(), passages: z.string(), text: z.string().default('passage_text'),
    selected: z.string().default('is_selected'), url: z.string().optional(), answers: z.string().optional(), type: z.string().optional(),
  }),
  // Visual question answering: a photo, a question and human answers (VQA v2 / TextVQA have ten;
  // DocVQA / ChartQA have 1–3 exact references, so set consensus: false and fit: contain).
  z.object({
    kind: z.literal('vqa'), image: z.string(), question: z.string(), answers: z.string(), answer_key: z.string().default('answer'),
    type: z.string().optional(),
    fit: z.enum(['cover', 'contain']).default('cover'),
    consensus: z.boolean().default(true),
  }),
  // Scene graphs (Visual Genome): objects with attributes, relationships between them, region phrases, Q&A.
  // Boxes are [x1, y1, x2, y2] as fractions of the image.
  z.object({
    kind: z.literal('scene_graph'), image: z.string(), objects: z.string(), relationships: z.string(),
    regions: z.string().optional(), qa: z.string().optional(),
  }),
  // Time series, drawn as line charts. value names the series: a list column (one row = one series,
  // the Chronos/GIFT-Eval layout) or one or more scalar columns of a window of consecutive rows
  // (one row = one time step; source.window). time: timestamps (a list, or a column of the window);
  // start: one start timestamp when there is no time list. future: the values to forecast,
  // drawn dashed after the history. title, label and tags name the series.
  z.object({
    kind: z.literal('series'),
    value: z.union([z.string(), z.array(z.string())]),
    time: z.string().optional(),
    start: z.string().optional(),
    future: z.string().optional(),
    future_start: z.string().optional(), // timestamp where the forecast starts
    title: z.string().optional(),
    label: z.string().optional(), // a class (UCR); integers are shown as "class 1"
    tags: z.array(z.string()).default([]),
    unit: z.string().optional(), // shown after the values in the hover readout, e.g. "kW"
    names: z.record(z.string(), z.string()).default({}), // readable names for value columns (ETT's HUFL…)
  }),
  // A Translation feature, e.g. {de: …, en: …}; source/target pick the order.
  z.object({ kind: z.literal('translation'), translation: z.string(), source: z.string(), target: z.string() }),
  // Graphs: molecules (1 row = 1 graph), node ego-subgraphs (1 large graph), or knowledge-graph neighborhoods.
  z.object({
    kind: z.literal('graph'),
    variant: z.enum(['molecule', 'ego', 'kg']).default('molecule'),
    label_names: z.array(z.string()).optional(),
    positive_label: z.number().int().optional(),
  }),
]);

// One YAML file per dataset in /datasets. scripts/sample.py reads the same files.
const datasets = defineCollection({
  loader: glob({ pattern: '*.yaml', base: './datasets' }),
  schema: z.object({
    name: z.string(),
    year: z.number().int(),
    modality: z.enum(['vision', 'text', 'tabular', 'timeseries', 'audio', 'llm', 'graphs', 'other']),
    tags: z.array(z.enum(Object.keys(TAGS) as [Tag, ...Tag[]])).default([]), // see src/lib/tags.ts
    task: z.string(),
    one_liner: z.string(),
    creators: z.string(),
    size: z.string(),
    splits: z.record(z.string(), z.number()),
    input: z.string(),
    labels: z.string(),
    license: z.string(),
    paper: link.optional(),
    homepage: z.url().optional(),
    pwc: z.url().optional(), // Papers with Code benchmark/leaderboard page
    why: z.string(),
    trivia: z.array(z.string()).default([]),
    config_notes: z.record(z.string(), z.string()).default({}),
    // Related datasets: link to Hugging Face (hf), or a homepage (url) when there is no HF copy,
    // plus id when the dataset also has a page on this site.
    lineage: z
      .array(z.object({ name: z.string(), note: z.string().optional(), hf: z.string().optional(), url: z.url().optional(), id: z.string().optional() }))
      .default([]),
    landmark_papers: z
      .array(z.object({ title: z.string(), year: z.number().int(), url: z.url() }))
      .default([]),
    source: z.object({
      hf: z.string(),
      config: z.string().optional(),
      split: z.string().optional(),
      configs: z.array(z.union([z.string(), z.object({ config: z.string(), split: z.string().optional() })])).optional(),
      n: z.number().int().optional(),
      seed: z.number().int().optional(),
      fetch_all: z.boolean().optional(),
      rows_per_page: z.number().int().optional(),
      min_length: z.record(z.string(), z.number().int()).optional(), // skip rows whose field is shorter (WikiText's blank lines)
      drop: z.array(z.string()).optional(), // columns to leave out of the sample
      unpack: z.object({ column: z.string(), files: z.record(z.string(), z.string()) }).optional(), // files read from a .tar.gz binary column
      max_image_px: z.number().int().optional(), // downscale larger images (annotations keep original coordinates)
      dense: z.record(z.string(), z.enum(['image', 'labels', 'mask', 'depth', 'normals'])).optional(), // per-pixel annotations rasterized to PNG/JPEG
      page: z.number().int().optional(), // rows per request, for rows that are megabytes each
      // Time series: a window of consecutive rows (one row per time step), from row start or a
      // seeded random row inside within; and/or long list columns cut to max_points points.
      window: z.object({ n: z.number().int(), start: z.number().int().optional(), within: z.tuple([z.number().int(), z.number().int()]).optional() }).optional(),
      max_points: z.number().int().optional(),
      trim: z.enum(['random', 'end']).optional(),
      // Graphs: layout and subgraph extraction config read by scripts/sample.py.
      graph: z.object({
        mode: z.enum(['graphs', 'ego', 'triples', 'adjacency']),
        // graphs mode (1 row = 1 graph)
        edge_index: z.string().optional(),
        node_feat: z.string().optional(),
        edge_attr: z.string().optional(),
        target: z.string().optional(),
        atom_encoding: z.enum(['ogb_atomic_num', 'mutag_onehot', 'zinc_atom']).optional(),
        bond_encoding: z.enum(['ogb_bond_type', 'mutag_onehot', 'zinc_bond']).optional(),
        max_nodes: z.number().int().optional(),
        min_positive: z.number().int().optional(),
        // ego mode (1 large node table -> k-hop ego-subgraphs)
        id_col: z.string().optional(),
        neighbors_col: z.string().optional(),
        label_col: z.string().optional(),
        feature_prefix: z.string().optional(),
        hops: z.number().int().optional(),
        min_subgraph_nodes: z.number().int().optional(),
        max_subgraph_nodes: z.number().int().optional(),
        // triples mode (knowledge graph -> entity neighborhood subgraphs)
        text_col: z.string().optional(),
        triples_file: z.string().optional(),
        entity_names_file: z.string().optional(),
        pool_rows: z.number().int().optional(),
        min_degree: z.number().int().optional(),
        max_degree: z.number().int().optional(),
        // adjacency mode (single small graph stored as an NxN matrix)
        adj_col: z.string().optional(),
        community_groups: z.array(z.number().int()).optional(),
        community_names: z.array(z.string()).optional(),
        highlight_nodes: z.array(z.number().int()).optional(),
      }).optional(),
    }),
    // How to get the full dataset (the download box). Defaults to the sampled source repo.
    download: z
      .object({
        hf: z.string().optional(), // when the sample comes from a mirror, the canonical repo
        config: z.string().optional(),
        split: z.string().optional(),
        include: z.string().optional(), // glob for `hf download --include`, for one config of a big repo
        revision: z.string().optional(), // e.g. refs/convert/parquet for loading-script repos
        gated: z.boolean().default(false), // needs `hf auth login` and accepting terms on the Hub
        // The canonical repo (hf) has the Hub's Parquet conversion, so the Polars snippet can use it.
        // Assumed for the sampled repo; set it when hf points elsewhere and the conversion is checked.
        parquet: z.boolean().optional(),
        note: z.string().optional(),
      })
      .default({ gated: false }),
    display,
  }),
});

const category = z.enum(['foundations', 'vision', 'text', 'tabular', 'timeseries', 'audio', 'llm', 'graphs', 'other']);

// One YAML file per classic paper in /papers. Every paper links to at least one dataset on the site:
// the section is about the history of the field as told through its data, not a reading list.
// The one exception is Foundations (papers only): training techniques and empirical principles that
// apply across models and data (optimizers, normalization, regularization, initialization,
// scaling laws, generalization and training dynamics, backprop). When none of their data is on the site, tested_on says in plain text
// what they were shown on.
const papers = defineCollection({
  loader: glob({ pattern: '*.yaml', base: './papers' }),
  schema: z
    .object({
      title: z.string(), // full title, as published
      short: z.string(), // the name people use: "AlexNet", "Transformer"
      year: z.number().int(), // year it first appeared (the arXiv preprint, if earlier than the venue)
      venue: z.string(),
      authors: z.string(),
      category,
      arxiv: z.string().regex(/^\d{4}\.\d{4,5}$/).optional(), // gives the arXiv and alphaXiv links
      url: z.url().optional(), // canonical page, for papers that are not on arXiv
      pdf: z.url().optional(), // direct PDF for the first-page image (scripts/papers.py), when not on arXiv
      one_liner: z.string(),
      idea: z.string(), // the key idea, in a few plain sentences
      result: z.string(), // the headline result, with numbers
      why: z.string(), // why it mattered: our own words, not a copied abstract
      datasets: z.array(reference('datasets')).default([]),
      tested_on: z.string().optional(), // data the paper used that is not on the site (Foundations only, when datasets is empty)
      builds_on: z.array(reference('papers')).default([]),
    })
    .refine((p) => p.arxiv || p.url, { message: 'A paper needs an arxiv id or a url' })
    .refine((p) => p.datasets.length > 0 || (p.category === 'foundations' && p.tested_on), {
      message: 'A paper needs at least one dataset on the site; only Foundations papers may use tested_on instead',
    }),
});

// Curated reading tracks in /tracks: each follows the history of a field through 4–10 papers
// in editorial order (never re-sorted by year), with a page at /t/<id> and a filter on /timeline
// (with its datasets woven in). Step 1's note says what it set up; every later note is
// one sentence on what the previous step left open and what changed. The build warns when a note
// runs past 25 words or an intro past 60 (checkTrack in src/lib/data.ts).
const tracks = defineCollection({
  loader: glob({ pattern: '*.yaml', base: './tracks' }),
  schema: z.object({
    title: z.string(),
    categories: z.array(category).default([]), // the first one groups and colors the track
    // Position within its category on /tracks and in the track pickers; default: by first paper's year.
    order: z.number().int().optional(),
    one_liner: z.string(),
    intro: z.string(),
    pwc: z.url().optional(), // Papers with Code task/SOTA or method page
    links: z.array(link).default([]), // further reading shown in the track's Elsewhere box
    datasets: z.array(reference('datasets')).default([]),
    steps: z
      .array(
        z.object({
          paper: reference('papers'),
          note: z.string(), // step 1: what it set up; later: what the previous step left open, and what changed
          // The step answers the problem the previous one left open without citing it as lineage
          // (Foundations techniques, rival approaches). Skips the builds_on warning; use sparingly.
          standalone: z.boolean().default(false),
        }),
      )
      .min(4, { message: 'A track needs at least 4 steps' })
      .max(10, { message: 'A track has at most 10 steps; split it into two' }),
  }),
});

export const collections = { datasets, papers, tracks };
