import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { dirname, resolve, extname } from 'node:path';
import { fileURLToPath } from 'node:url';

export function links(text) {
  const prose = text.replace(/```[\s\S]*?```/g, '').replace(/`[^`\n]+`/g, '');
  return [...prose.matchAll(/\[[^\]]*\]\(([^)]+)\)/g)].map(m => m[1].split(' "')[0]);
}

export function check(root) {
  const failures = [];
  let count = 0;
  const walk = directory => {
    for (const entry of readdirSync(directory, { withFileTypes: true })) {
      if (entry.name.startsWith('.') || ['node_modules', 'state', 'build', 'dist'].includes(entry.name)) continue;
      const path = resolve(directory, entry.name);
      if (entry.isDirectory()) walk(path);
      else if (extname(path) === '.md') {
        count++;
        for (const link of links(readFileSync(path, 'utf8'))) {
          if (/^(https?:|mailto:|plugin:|#)/.test(link)) continue;
          const target = decodeURIComponent(link.split('#')[0].replace(/^<|>$/g, ''));
          if (target && !existsSync(resolve(dirname(path), target))) failures.push(`${path}: ${link}`);
        }
      }
    }
  };
  walk(root);
  return { count, failures };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const result = check(resolve(dirname(fileURLToPath(import.meta.url)), '../..'));
  for (const failure of result.failures) console.error(failure);
  console.log(`Documentation: ${result.count} Markdown files; ${result.failures.length} broken local links`);
  process.exitCode = result.failures.length ? 1 : 0;
}
