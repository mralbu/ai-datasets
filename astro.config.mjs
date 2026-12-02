// @ts-check
import { defineConfig } from 'astro/config';

// GitHub Pages serves project sites from /<repo>/. Override locally with BASE_PATH=/.
const base = process.env.BASE_PATH ?? '/ai-datasets';

export default defineConfig({
  site: process.env.SITE_URL ?? 'https://mralbu.github.io',
  base,
  trailingSlash: 'ignore',
  // Retired track pages. Astro does not prefix redirect targets with base, so we do.
  // modern-llms was split into llm-scaling, llm-alignment and llm-reasoning;
  // semantic-segmentation became segmentation when it took in Mask R-CNN and SAM.
  redirects: {
    '/t/modern-llms': `${base.replace(/\/$/, '')}/tracks`,
    '/t/semantic-segmentation': `${base.replace(/\/$/, '')}/t/segmentation`,
  },
  // vega-embed is one large chunk, loaded only on pages with a chart.
  vite: { build: { chunkSizeWarningLimit: 1500 } },
});
