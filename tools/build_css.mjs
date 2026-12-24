// Builds public/static/css/app.css from app/assets/tailwind.css without the Tailwind CLI.
// Normally you'd use:  npm run build:css   (the official @tailwindcss/cli). This script is a fallback that uses only the
// "tailwindcss" package:  node tools/build_css.mjs [path/to/node_modules/tailwindcss]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { legacyCss } from './legacy_css.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const twDir = process.argv[2] || path.join(root, 'node_modules', 'tailwindcss');
const { compile } = await import(path.join(twDir, 'dist', 'lib.mjs'));

// app.css: business, platform and sign-in pages (own colour tokens). personal.css: CountWell Personal pages.
const builds = [
  { input: 'app/assets/tailwind.css', output: 'public/static/css/app.css', sources: ['app/templates', 'public/static/js', 'app/utils/ui.py'] },
  { input: 'app/assets/personal.css', output: 'public/static/css/personal.css',
    sources: ['app/templates/personal', 'app/templates/_app_head.html', 'public/static/js/tracker.js'] },
];

for (const b of builds) {
  // Every word in the sources is a possible class name; Tailwind ignores the rest.
  const files = [];
  const walk = p => fs.statSync(p).isDirectory() ? fs.readdirSync(p).forEach(f => walk(path.join(p, f))) : files.push(p);
  b.sources.forEach(s => walk(path.join(root, s)));
  const candidates = new Set();
  for (const f of files) {
    for (const word of fs.readFileSync(f, 'utf8').split(/[\s"'`{}=;\\]+/)) if (word) candidates.add(word);
  }
  const input = path.join(root, b.input);
  const compiler = await compile(fs.readFileSync(input, 'utf8'), {
    base: path.dirname(input),
    async loadStylesheet(id, base) {
      const file = id === 'tailwindcss' ? path.join(twDir, 'index.css')
        : id.startsWith('tailwindcss/') ? path.join(twDir, id.slice(12)) : path.resolve(base, id);
      return { content: fs.readFileSync(file, 'utf8'), base: path.dirname(file), path: file };
    },
  });
  let css = compiler.build([...candidates]);
  // a light minify (comments and extra spaces): Tailwind's own CLI does this with --minify
  css = css.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\s+/g, ' ').replace(/\s*([{};])\s*/g, '$1').trim();
  css = `/* Generated from ${b.input} — do not edit; run \`npm run build:css\` */\n` + css;
  fs.writeFileSync(path.join(root, b.output), css);
  console.log(`Wrote ${b.output} (${(css.length / 1024).toFixed(1)} KB) from ${files.length} files`);
  // the same, for phones whose browser is too old for it (tools/legacy_css.mjs)
  const old = legacyCss(css), oldPath = b.output.replace(/\.css$/, '-legacy.css');
  fs.writeFileSync(path.join(root, oldPath), old);
  console.log(`Wrote ${oldPath} (${(old.length / 1024).toFixed(1)} KB) for old browsers`);
}
