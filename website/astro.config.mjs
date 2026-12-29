// @ts-check
import { defineConfig } from 'astro/config';
import { evalsAssetsIntegration } from './src/lib/evals-assets.mjs';

// https://astro.build/config
export default defineConfig({
	site: 'https://davidkoleczek.github.io',
	// GitHub Pages serves the site from a path named after the repository.
	base: '/3d-modeling-smart-tool/',
	integrations: [evalsAssetsIntegration()],
});
