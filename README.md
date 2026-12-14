# AI Datasets

[![Live site](https://img.shields.io/badge/live%20site-mralbu.github.io%2Fai--datasets-2f5bd3?style=flat-square)](https://mralbu.github.io/ai-datasets/)
[![Deploy](https://img.shields.io/github/actions/workflow/status/mralbu/ai-datasets/deploy.yml?branch=main&label=deploy&style=flat-square)](https://github.com/mralbu/ai-datasets/actions/workflows/deploy.yml)

A small static site showing what classic AI datasets and benchmarks actually look like:
why each one mattered, the key facts, real samples, and a copy-paste snippet to download it.

**→ [mralbu.github.io/ai-datasets](https://mralbu.github.io/ai-datasets/)**

[![The MNIST page: why it matters, link buttons, the download box, key facts, and a digit at its real 28×28 size next to an 8× enlargement](docs/screenshot.png)](https://mralbu.github.io/ai-datasets/d/mnist)

Not a catalog; Hugging Face already does that. The goal is a few dozen historically important
datasets across vision, LLMs, text, tabular data, time series, audio and graphs, each shown well enough that you come
away knowing the data.

## How it works

```
datasets/<id>.yaml      one file per dataset: facts, description, Hugging Face source, how to display it
papers/<id>.yaml        one file per classic paper: our own summary, an alphaXiv link, the datasets it used
tracks/<id>.yaml        one file per reading track: 4–10 papers in order, a page at /t/<id>, a filter on /timeline
scripts/papers.py       (uv) first-page images of papers, and the data behind their figures
scripts/sample.py       (uv: polars, altair, pillow) samples rows from the Hugging Face dataset viewer
                        into a snapshot, then copies it to src/generated/ and public/samples/
src/                    Astro site: catalog, papers, tracks, timeline, one page per dataset, paper and track, search (press /)
                        and, for language models, /llms.txt, /llms-full.txt and .md pages (src/lib/llms.ts)
samples branch          the snapshot: sampled rows, media and a manifest (generated, data only)
justfile                shortcuts for everything below (run `just` to list them)
```

### Where samples come from

Samples are fetched once and kept on the **`samples` branch**, an orphan branch that holds only
data. Each dataset has a fingerprint (its `source` block and chart config). On every deploy the
workflow checks out `samples` into `.samples/`, re-fetches only datasets that are new or whose
fingerprint changed, prunes removed ones, commits the snapshot back to `samples`, and builds.
A normal push touches Hugging Face not at all.

- `--strict` in CI: if a fetch fails, the build fails and Pages keeps serving the last good site.
  The previous sample of that dataset is kept in the snapshot.
- `manifest.json` on the branch records, per dataset, the Hugging Face revision and fetch time;
  each page shows it under the samples.
- To re-fetch on purpose: `just deploy-refetch <ids>` (or `all`), which runs the deploy workflow
  with `refetch` set; or bump `SAMPLER_VERSION` in `scripts/sample.py`.
- Taking a sample down: delete or edit it on the `samples` branch (squash or recreate the branch
  if it must leave history); nothing on `main` needs rewriting.
- A monthly workflow (`check-sources.yml`) makes one tiny request per source and fails if a
  dataset was renamed, gated or deleted upstream. Run the same check locally with `just check`.

## Develop

Needs Node 22+, [uv](https://docs.astral.sh/uv/) and, for the shortcuts, [just](https://just.systems/).

```sh
just setup     # npm install, and the published snapshot checked out in .samples/
just fetch     # sample whatever is new or changed (nothing, right after setup)
just dev       # http://localhost:4321
```

| command | does |
|---|---|
| `just fetch [ids…]` | sample datasets that are new or changed (all, or only the given ids) |
| `just refetch ids…` | re-sample the given ids even if unchanged |
| `just check` | check that every Hugging Face source still serves rows |
| `just dev` | dev server at the site root |
| `just build` / `just preview` | build at the site root (as `dev` does), and serve it locally |
| `just new <id> <like>` | start `datasets/<id>.yaml` from an existing entry |
| `just paper-pages [ids…]` | render the first-page image of papers that have none yet (needs `pdftoppm`) |
| `just paper-figures [names…]` | recompute the data behind the paper figures drawn from site datasets |
| `just demo-video [url]` | record the site tour into `docs/demo/ai-datasets-demo.mp4` from the storyboards there (needs `shot-scraper` and `ffmpeg`) |
| `just deploy-refetch ids…` | run the deploy workflow on GitHub with forced re-fetches (needs `gh`) |
| `just clean` | remove build output and caches (keeps `.samples/`) |

Without just, the same commands are `npm install`, `uv run scripts/sample.py [--force|--check] [ids…]`
and `BASE_PATH=/ npm run dev`. Without the `samples` worktree, `.samples/` is just a local cache and
the first fetch fills it, which takes 10 minutes or more for the whole catalog.

## Add a dataset

1. `just new <id> <similar-id>` and fill it in. `modality` is the category (`vision`, `text`,
   `llm` (shown as "LLMs"), `tabular`, `timeseries`, `audio`, `graphs`, `other`). **LLMs or Text?** `llm` is
   for data used today mainly to test or train general-purpose language models: knowledge, reasoning,
   math and code evals, and instruction or preference data (MMLU, GSM8K, HumanEval, Alpaca,
   HH-RLHF). `text` is for NLP task datasets and corpora: classify, extract, translate, summarize,
   retrieve, pretrain (IMDB, SQuAD, WMT14, MS MARCO, C4). The test is what the data is used for
   now, not when it was made: ARC and HellaSwag predate LLMs but are LLM evals today, while
   SuperGLUE and Natural Questions stay in Text. Optional `tags` cut across
   categories: `medical`, `remote-sensing`, `driving`, `retrieval` (the list lives in `src/lib/tags.ts`). `display.kind` picks the renderer;
   field names are columns of the Hugging Face dataset:

   | kind | fields | used by |
   |---|---|---|
   | `image` | `image`, `label`, `scale` (enlarge tiny images), `thumb` (px height for photos), `class_grid`, `short_labels` | MNIST, Fashion-MNIST, CIFAR-10, SVHN, ImageNet, EuroSAT, UC Merced |
   | `boxes` | `image`, `objects` (COCO-style `bbox` `[x, y, w, h]` + a label list), `label` (its name, default `label`), `names` (when labels are plain integers), `ignore` (classes drawn as dashed "don't care" regions) | COCO, PASCAL VOC, KITTI |
   | `segmentation` | `image`, `objects` (ADE20K-style: `name`, `polygon {x, y}`, `depth_ordering_rank`, `parts.part_level`), `scene` | ADE20K |
   | `dense` | `image`, `layers` (each a `field`, `type` (`labels`, `depth` or `normals`), `name`, and for labels `classes: [{id, name, color}]` and `outline`); needs `source.dense` | Cityscapes, NYU Depth V2, ISIC |
   | `vqa` | `image`, `question`, `answers` (list of strings or `{answer}`), `answer_key`, `type`, `fit` (`cover` \| `contain`), `consensus` (10-person bar chart, default `true`) | VQA v2, TextVQA, DocVQA, ChartQA |
   | `scene_graph` | `image`, `objects` (`object_id`, `labels`, `attributes`, `bbox` as fractions `[x1, y1, x2, y2]`), `relationships` (`subject`, `predicate`, `participant`), `regions`, `qa` | Visual Genome |
   | `retrieval` | `query`, `passages` (a struct of lists: `text`, `selected`, `url`), `answers`, `type` | MS MARCO |
   | `annotated` | `image`, `captions` (list) or `attributes: true` (yes/no columns) or `labels` (a list of strings, `none` when empty), `details` (`{Label: field}`), `thumb` | Flickr30k, CelebA, ChestX-ray14 |
   | `text` | `text`, `label`, `summary` (shown on demand), `caption` (small line, e.g. a URL) | IMDB, 20 Newsgroups, WikiText-103, CNN/DailyMail, C4 |
   | `record` | `label`; shows every text field, per config | GLUE, SuperGLUE, SNLI |
   | `extractive` | `context`, `question` (a string or a list of `{input_text}`), `answers` (SQuAD's `{text, answer_start}` or a list of `{span_text, span_start}`), `title` | SQuAD, Natural Questions |
   | `multihop` | `question`, `answer`, `context` (`{title, sentences}`), `supporting` (`{title, sent_id}`), `tags` | HotpotQA |
   | `translation` | `translation` (a Translation feature), `source`, `target` (language codes) | WMT14 |
   | `qa` | `question`, `answer` (a list renders as items), `tags` (fields shown as tags; lists become one tag each), `math` (LaTeX via KaTeX), `input` (text, or `{contexts, labels}` sections), `verdict` (a short final answer as a badge), `wrong` (list of false answers), `step_labels` (per-step true/false ratings), `answer_label` | GSM8K, MATH, PRM800K, TruthfulQA, Alpaca, AIME 2025, IFEval, SimpleQA Verified, PubMedQA |
   | `mcq` | `question`, `choices` (a list, `{text, label}`, or `{A: text, …}`), `answer` (index or key), `subject`, `context` (reading passage) | MMLU, MMLU-Pro, HellaSwag, AI2 ARC, MedQA, RACE |
   | `image_mcq` | `images` (list of image columns), `question`, `options`, `answer` (letter), `subject` | MMMU |
   | `code` | `prompt`, `solution` (optional), `tests`, `title`; `*_lang` (Shiki language, `text` for prose) and `*_label` | HumanEval, LiveCodeBench, SWE-bench, SWE-bench Pro, Terminal-Bench |
   | `preference` | `chosen`, `rejected` (Human:/Assistant: transcripts or `[{role, content}]` message lists) | Anthropic HH-RLHF, UltraFeedback |
   | `grid` | `train`, `test` (ARC-style pairs of integer grids) | ARC-AGI |
   | `audio` | `audio`, `text` and/or `label` (a class or a list of classes), `speaker` | LibriSpeech, AudioSet, Speech Commands, LJSpeech |
   | `table` | `columns` (default: all); `chart: {type: scatter \| rate, x, y, color}` | Iris, Titanic, Palmer Penguins, MovieLens |
   | `series` | `value` (a list column, one series per row; or scalar columns of a `source.window`), `time`, `start`, `future` and `future_start` (the forecast target, drawn dashed), `title`, `label` (a class), `tags`, `unit`, `names` (`{column: readable name}`) | Air Passengers, Sunspot Number, ETT, Electricity, M4, M5, UCR, GIFT-Eval |
   | `graph` | `variant` (`molecule` \| `ego` \| `kg`), `label_names`, `positive_label`; needs `source.graph` (pure-NumPy 2D layout, ego-subgraph or KG neighborhood extraction) | Zachary's Karate Club, MUTAG, Cora, ZINC, FB15k-237, OGB-MolHIV |

   Useful `source` options:
   - `n` (rows to sample) and `seed`.
   - `configs: [...]` samples several configs, like GLUE's tasks or MMMU's subjects.
   - `fetch_all: true` reads a small table whole (needed for charts).
   - `rows_per_page` (default 8): lower it when the split is sorted by a label with many values,
     as ImageNet's is.
   - `min_length: {field: n}` skips rows whose field is shorter, like WikiText's blank lines.
   - `drop: [columns]` leaves columns out of the sample.
   - `unpack: {column, files: {name: path}}` reads files out of a `.tar.gz` binary column into text
     columns (Terminal-Bench's task archives); pair it with `min_length` to skip rows missing a file.
   - `max_image_px` downscales big photos; annotations keep their original coordinates.
   - `dense: {column: image | labels | mask | depth | normals}` turns per-pixel annotations (mask images or
     raw arrays) into small PNGs the `dense` view colors and reads back on hover.
   - `page` (default 100) is the number of rows per request; set it to 1 when rows are megabytes each,
     like NYU's raw arrays.
   - `window: {n, start}` (or `within: [lo, hi]` for a seeded random start) fetches `n` consecutive rows
     of a long-format series (one row per time step) instead of a random sample, like ETT or Sunspots.
   - `max_points` cuts each long list column (a series and its timestamps) to that many points:
     `trim: end` keeps the last ones (what a forecaster sees), the default a seeded random stretch.

   The "Get the data" box shows snippets for the `hf` CLI, 🤗 `datasets` and Polars, built from
   `source`. Override it with an optional `download` block: `hf` (the canonical repo, when the sample
   comes from a mirror), `config`, `split`, `include` (glob for `hf download --include`, for one config
   of a big repo), `revision`, `gated: true` and `note`.
2. `just fetch <id>` and check the page with `just dev`. Look at the sampled rows before publishing:
   some datasets contain offensive material, and a different `seed` picks other rows.
3. Related datasets (`lineage`) take `hf: <owner/name>` to link to Hugging Face, or `url:` when
   there is no HF copy, and `id:` when the dataset also has a page on this site. Link back from the
   related entries too, except on hub datasets (MMLU, SQuAD, ImageNet, MNIST) that many entries
   point to; there, keep only the closest relatives.

The schema lives in `src/content.config.ts`; the build fails on a malformed entry.

Gotchas:
- Some Hugging Face repos are not readable by the dataset viewer (loading scripts, odd layouts).
  Search for a community Parquet copy with a working viewer and say so in `download.note`.
- The viewer's signed media links fail for config names containing `+`; use another copy.
- Gated datasets (GPQA, Humanity's Last Exam) cannot be sampled. Link them from `lineage` instead.

## Add a paper

Papers live in `papers/<id>.yaml` and need no sampling. The rule: a paper is in only if it
changed its field **and** was trained or measured on at least one dataset on the site; `datasets`
lists those ids, and the build fails if one does not exist.

`category` takes the dataset categories plus one for papers only, `foundations`: **a training
technique or empirical principle that applies across models and data** (optimizers, normalization,
regularization, initialization, scaling laws, generalization and training dynamics, backpropagation).
The test is "is it about how models train, scale, generalize or form representations, not a specific
architecture?" Architectures and model
families (Transformer, ResNet, GANs) are not foundations, even when they spread to every kind of
data; they go in the category of the data they were introduced on. Foundations papers still list
datasets when theirs are on the site; when none are, `tested_on` says in plain text what the
paper was shown on (only this category may leave `datasets` empty). Keep `builds_on` to direct
lineage: "Adam builds on backpropagation" is true of everything and says nothing.

```yaml
title: Deep Residual Learning for Image Recognition   # as published
short: ResNet                                         # the name people use
year: 2015                                            # first appearance (preprint if earlier)
venue: CVPR 2016
authors: Kaiming He, Xiangyu Zhang, Shaoqing Ren, Jian Sun
category: vision                                      # same categories as datasets
arxiv: "1512.03385"                                   # gives the alphaXiv link; else `url:` (and `pdf:` for the first page)
one_liner: …
idea: …                                               # the key idea, in plain words
result: …                                             # the headline result, with numbers
why: …                                                # why it mattered, in our own words
datasets: [imagenet, cifar10, coco]
builds_on: [alexnet]                                  # other paper ids, direct lineage only; "Led to" is computed
tested_on: …                                          # optional: data not on the site, in words
```

Images on the paper page, both committed to the repository:

- **First page**: `just paper-pages <id>` downloads the PDF (from arXiv, or the `pdf:` field for papers
  not on arXiv), renders page 1 with poppler's `pdftoppm` and saves `public/papers/<id>.webp`
  (about 50 KB). Papers whose PDF is not reachable simply have no image.
- **Figure**: the paper's idea drawn on data from this site, one Astro component per paper in
  `src/components/figures/` (registered with its caption in `PaperFigure.astro`). Figures that need
  a whole dataset rather than the sampled rows (Fisher's discriminant on all 150 irises, Yule's
  AR(2) fit on a century of sunspots) get their numbers from `just paper-figures`, which writes
  `src/paper-figures/<id>.json`. No figures copied from the papers: everything is drawn here.

Write `why`, `idea` and `result` yourself, in the same voice as the dataset pages; use alphaXiv
or the paper for research, not as copy. A dataset page lists the papers here that use it under
"Landmark papers" (matched by arXiv id or URL, added when missing), so there is nothing to edit on
the dataset side.

## Add a track

Tracks live in `tracks/<id>.yaml`. Each follows the history of a field through 4–10 papers in
reading order. It gets a page at `/t/<id>` (and `/t/<id>.md`) with its datasets woven in by year,
is listed on `/tracks` under its first category, and filters `/timeline?track=<id>` (old
`/papers?track=<id>` links redirect to the track page). Keep `steps` linear (never re-sorted by year, so same-year papers stay in
editorial order). The first `note` says what that paper set up; every later one is one sentence on
what the previous step left open and what changed—don't repeat the paper's `idea` or `why`. Tracks
are ordered by category, then by `order` if set, then by the year of their first paper.

At build time, Astro warns if a step after the first has no `builds_on` link to an earlier step in
the track, if a note runs past 25 words, or if the intro runs past 60. Mark a step `standalone: true` when it
answers what the previous step left open without being its direct descendant: Foundations
techniques (which keep `builds_on` empty by rule) or a rival approach (Whisper after HuBERT). Use it
sparingly; a track whose steps are mostly standalone is a list, not a history.

```yaml
title: Scaling language models
categories: [llm, text]             # optional; the first one groups and colors the track
order: 1                            # optional; position within that category
one_liner: …
intro: …
datasets: [wmt14, wikitext, superglue, mmlu]  # optional; woven in by year
steps:
  - paper: transformer
    note: …                         # one sentence: what changed from what came before
  - paper: gpt-3
    note: …
    # standalone: true              # optional, for steps with no builds_on link; see above
```

## Deploy

`.github/workflows/deploy.yml` updates the snapshot, builds, and publishes to GitHub Pages on every
push to `main`. In the repo settings, set **Pages → Source** to **GitHub Actions**.
