const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');

const html = fs.readFileSync('index.html', 'utf8');

function extractBlock(startMarker, endMarker) {
  const start = html.indexOf(startMarker);
  assert.notEqual(start, -1, `应找到 ${startMarker}`);
  const end = html.indexOf(endMarker, start);
  assert.notEqual(end, -1, `应找到 ${endMarker}`);
  return html.slice(start, end);
}

function extractShortcutHandler() {
  const marker = "document.addEventListener('keydown', e=>{";
  const start = html.indexOf(marker, html.indexOf('/* ---- 键盘快捷键 ----'));
  let depth = 0;
  let end = -1;
  for (let i = start + marker.length - 1; i < html.length; i++) {
    if (html[i] === '{') depth++;
    if (html[i] === '}' && --depth === 0) {
      end = i + 2;
      break;
    }
  }
  assert.notEqual(start, -1, '快捷键监听器应存在');
  assert.notEqual(end, -1, '快捷键监听器应完整');
  return html.slice(start, end);
}

function makeItemEl(id, { pending = false, collapsed = false } = {}) {
  const classes = new Set();
  const chk = { checked: false };
  return {
    dataset: pending ? { id, pending: '1' } : { id },
    classList: {
      toggle(cls, force) {
        if (force) classes.add(cls);
        else classes.delete(cls);
      },
      contains(cls) {
        return classes.has(cls);
      },
    },
    querySelector(sel) {
      return sel === '.hchk' ? chk : null;
    },
    closest(sel) {
      return sel === '.gbody.collapsed' && collapsed ? {} : null;
    },
    _chk: chk,
  };
}

function setupSidebarSelection(items) {
  const code = extractBlock('let batchAnchorId = null;', '/* ---- 分组分区:');
  const bodyClasses = new Set(['batchmode']);
  const selected = new Set();
  const context = vm.createContext({
    selected,
    document: {
      body: {
        classList: {
          contains: cls => bodyClasses.has(cls),
          toggle: (cls, force) => (force ? bodyClasses.add(cls) : bodyClasses.delete(cls)),
        },
      },
    },
    $: id => (id === 'histlist' ? { querySelectorAll: () => items } : null),
    renderSelState() {
      bodyClasses.toggle ? bodyClasses.toggle('batchmode', selected.size > 0) : null;
      if (selected.size > 0) bodyClasses.add('batchmode');
      else bodyClasses.delete('batchmode');
    },
  });
  vm.runInContext(code, context);
  return { context, selected, bodyClasses, run: expr => vm.runInContext(expr, context) };
}

test('Shift+Click range-selects visible items and skips pending/collapsed items', () => {
  const items = [
    makeItemEl('a'),
    makeItemEl('b', { pending: true }),
    makeItemEl('c', { collapsed: true }),
    makeItemEl('d'),
    makeItemEl('e'),
  ];
  const { context, selected } = setupSidebarSelection(items);

  context.toggleSel('a', items[0], { shiftKey: false });
  assert.deepEqual([...selected], ['a']);

  let prevented = false;
  context.toggleSel('e', items[4], { shiftKey: true, preventDefault: () => { prevented = true; } });
  assert.equal(prevented, true);
  assert.deepEqual([...selected], ['a', 'd', 'e']);
  assert.equal(items[0]._chk.checked, true);
  assert.equal(items[3]._chk.checked, true);
  assert.equal(items[4]._chk.checked, true);
  assert.equal(items[1]._chk.checked, false);
});

test('selectAllSidebarItems selects all visible selectable items', () => {
  const items = [
    makeItemEl('a'),
    makeItemEl('b', { pending: true }),
    makeItemEl('c'),
  ];
  const { context, selected } = setupSidebarSelection(items);

  assert.equal(context.selectAllSidebarItems(), true);
  assert.deepEqual([...selected], ['a', 'c']);
});

test('Cmd/Ctrl+A and Escape handle sidebar batchmode and archive multi-select', () => {
  const code = extractShortcutHandler();
  let handler;
  let selectAllCalls = 0;
  let cancelCalls = 0;
  let modalOpen = false;
  let gpopOpen = false;
  const bodyClasses = new Set(['batchmode']);
  const archiveSelected = new Set();

  const context = vm.createContext({
    document: {
      addEventListener: (_type, fn) => { handler = fn; },
      querySelector: sel => (sel === '.modal.show' && modalOpen ? {} : null),
      body: { classList: { contains: cls => bodyClasses.has(cls) } },
    },
    $: id => ({
      keymodal: { classList: { contains: () => false } },
      gpop: { classList: { contains: cls => cls === 'show' && gpopOpen } },
      hmenu: { classList: { contains: () => false } },
      tagpal: { classList: { contains: () => false } },
      findbar: { classList: { contains: () => false } },
      btnSelCancel: { onclick: () => { cancelCalls++; bodyClasses.delete('batchmode'); } },
    })[id],
    hostPlatform: 'Darwin',
    recordStartShortcut: { key: 'r', shift: true },
    state: 'idle',
    view: null,
    section: 'documents',
    archiveSelected,
    archiveSelectableItems: () => [{ id: 'x' }, { id: 'y' }],
    syncArchiveSelection: () => {},
    renderCollectionPanel: () => {},
    selectAllSidebarItems: () => { selectAllCalls++; return true; },
    typingHere: () => false,
    openKeyCard: () => {},
    closeKeyCard: () => {},
    toast: () => {},
  });
  vm.runInContext(code, context);

  let prevented = false;
  handler({ key: 'a', metaKey: true, ctrlKey: false, shiftKey: false, altKey: false, preventDefault: () => { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(selectAllCalls, 1);

  // Escape should not exit batchmode when gpop is open
  gpopOpen = true;
  prevented = false;
  handler({ key: 'Escape', metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, preventDefault: () => { prevented = true; } });
  assert.equal(prevented, false);
  assert.equal(cancelCalls, 0);

  // Escape exits batchmode when no overlay is open
  gpopOpen = false;
  handler({ key: 'Escape', metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, preventDefault: () => { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(cancelCalls, 1);

  // Archive multi-select: Cmd+A selects all, Escape clears
  context.section = 'archive';
  archiveSelected.add('x');
  prevented = false;
  handler({ key: 'a', metaKey: true, ctrlKey: false, shiftKey: false, altKey: false, preventDefault: () => { prevented = true; } });
  assert.equal(prevented, true);
  assert.deepEqual([...archiveSelected], ['x', 'y']);

  prevented = false;
  handler({ key: 'Escape', metaKey: false, ctrlKey: false, shiftKey: false, altKey: false, preventDefault: () => { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(archiveSelected.size, 0);
});

test('keyboard shortcut help modal documents batch selection shortcuts', () => {
  assert.match(html, /<h4>多选<\/h4>/);
  assert.match(html, /全选当前列表/);
  assert.match(html, /区间连选/);
  assert.match(html, /退出多选/);
});
