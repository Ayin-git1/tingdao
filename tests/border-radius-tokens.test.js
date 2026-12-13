const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');

const html = fs.readFileSync('index.html', 'utf8');

test('defines concentric radius tokens around macOS 27 (20px) and Windows 11 (8px) baselines', () => {
  const rootStart = html.indexOf(':root{');
  const rootEnd = html.indexOf('  *{', rootStart);
  assert.ok(rootStart >= 0 && rootEnd > rootStart, 'the root token block must exist');
  const root = html.slice(rootStart, rootEnd);
  assert.match(root, /--radius-window:20px/);
  assert.match(root, /--radius-surface:clamp\(/);
  assert.match(root, /--radius-card:clamp\(/);
  assert.match(root, /--radius-control:clamp\(/);
  assert.match(root, /--radius-1:4px/);
  assert.match(root, /--radius-2:99px/);
  assert.match(root, /--radius-3:var\(--radius-card\)/);
  assert.match(root, /--radius-4:999px/);
  assert.equal((root.match(/--radius-[1-4]:/g) || []).length, 4);

  const winStart = html.indexOf('html[data-platform="windows"]{');
  assert.ok(winStart >= 0, 'windows platform radius override must exist');
  const winBlock = html.slice(winStart, html.indexOf('}', winStart));
  assert.match(winBlock, /--radius-window:8px/);
  assert.match(winBlock, /--radius-control:4px/);
});

test('clip-path corners stay on the shared radius tokens', () => {
  assert.doesNotMatch(html, /\bround\s+[0-9.]+px/, 'clip-path corner radii must use the same tokens');
});

test('outer containers use radius-3 and nested controls use concentric inner radius tokens', () => {
  const radius2Usages = [...html.matchAll(/var\(--radius-2\)/g)];
  assert.equal(radius2Usages.length, 0, 'the 99px tier must not leak into ordinary controls');

  const ruleBody = (selector) => {
    const start = html.indexOf(selector);
    assert.ok(start >= 0, `missing CSS selector: ${selector}`);
    const end = html.indexOf('}', start);
    assert.ok(end > start, `unterminated CSS rule: ${selector}`);
    return html.slice(start, end);
  };

  for (const selector of [
    '.info-card{',
    'body:not(.batchmode) .hitem.on,body:not(.batchmode) .hitem.on:hover{',
    '.hmenu{',
    '.appearance-group{',
    '.drawer{',
  ]) {
    assert.match(ruleBody(selector), /border-radius:var\(--radius-3\)/, `${selector} should use radius-3`);
  }

  assert.match(ruleBody('.setpop .seg, .cloudpop .seg{'), /border-radius:var\(--radius-seg-outer\)/, 'segmented controls should use concentric outer radius');

  for (const selector of [
    '.cloudpop input{',
    '.tplpop .tpl{',
    '.tplpop .add{',
    '.tplpop .go{',
  ]) {
    assert.match(ruleBody(selector), /border-radius:var\(--radius-in-mid\)/, `${selector} should use concentric inner radius`);
  }

  assert.match(ruleBody('.cloudpop .thinksw{'), /border-radius:var\(--radius-4\)/, 'switch tracks remain pills');
  assert.match(ruleBody('  .sbtn{'), /border-radius:50%/, 'circular toolbar controls stay explicit circles');
});
