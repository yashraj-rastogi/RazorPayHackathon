import { build } from 'vite';
import react from '@vitejs/plugin-react';
import { mkdir, readFile, writeFile } from 'node:fs/promises';

// Use a separate entry point so the file contains no merchant login or API client.
const output = await build({
  configFile: false, publicDir: false, envDir: false, plugins: [react()],
  define: { 'process.env.NODE_ENV': JSON.stringify('production'), 'import.meta.env.VITE_FIREBASE_API_KEY': 'undefined' },
  build: {write: false, cssCodeSplit: false, lib: {
    entry: 'src/portable.jsx', name: 'RevGuardDemo', formats: ['iife'],
  }},
});
const files = [output].flat().flatMap(item => item.output);
const code = files.find(item => item.type === 'chunk').code;
const css = files.find(item => item.fileName.endsWith('.css')).source.replace(/@import[^;]*(?:;|$)/g, '');
if (/identitytoolkit|razorpay\.com|\/api\/v2|@import/.test(code + css)) throw Error('Unexpected external dependency');
const svg = (await readFile('public/favicon.svg', 'utf8')).replaceAll(/\s+/g, ' ').trim();
const icon = `data:image/svg+xml,${encodeURIComponent(svg)}`;
const html = `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'">
<link rel="icon" type="image/svg+xml" href="${icon}">
<title>RevGuard · Interactive recovery demo</title>
<style>${css}</style></head><body><div id="root"></div>
<script>${code.replaceAll(/<\/script/gi, '<\\/script')}</script></body></html>`;
await mkdir('dist/portable', {recursive: true});
await writeFile('dist/portable/RevGuard-Demo.html', html);
