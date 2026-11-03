import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { check, links } from './check.mjs';

test('extracts Markdown links but ignores fenced and inline code', () => {
  assert.deepEqual(links('[real](doc.md) `[code](fake.md)`\n```md\n[x](fake.md)\n```'), ['doc.md']);
});

test('reports missing files; permits external and fragment-only links', () => {
  const parent = resolve(dirname(fileURLToPath(import.meta.url)), '../../.tmp/doc-tests');
  mkdirSync(parent, { recursive: true });
  const root = mkdtempSync(resolve(parent, 'links-'));
  try {
    writeFileSync(resolve(root, 'a.md'), '[self](a.md#x) [web](https://example.com) [x](#x) [bad](b.md)');
    assert.equal(check(root).failures.length, 1);
    writeFileSync(resolve(root, 'b.md'), 'ok');
    assert.equal(check(root).failures.length, 0);
  } finally {
    // mkdtempSync created this directory strictly beneath the worktree .tmp.
    assert.ok(root.startsWith(parent));
    rmSync(root, { recursive: true });
  }
});
