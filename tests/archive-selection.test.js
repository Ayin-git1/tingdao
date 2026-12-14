const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');
const html = fs.readFileSync('index.html', 'utf8');
function setup() {
  const start = html.indexOf('const archiveSelected = new Set();');
  assert.ok(start >= 0, 'archive selection should have independent state');
  const end = html.indexOf('function renderCollectionPanel()', start);
  const nodes = {};
  const context = vm.createContext({section:'archive', view:null, state:'idle', lastHistRaw:[{id:'a',archived:true},{id:'b',archived:true},{id:'pending',archived:true,pending:true},{id:'doc'}],
    sectionItems: (items)=>items.filter(it=>it.archived),
    $: id=>nodes[id] ||= {classList:{toggle(){}},hidden:false},
    renderCollectionPanel(){}, openDelModal(ids,options){context.deletion={ids,options};}
  });
  vm.runInContext(html.slice(start,end),context);
  return {context,nodes,run:code=>vm.runInContext(code,context)};
}
test('select all excludes pending and non-archived projects and toggles off',()=>{
  const {run,nodes}=setup();
  run('toggleArchiveAll()');
  assert.deepEqual(Array.from(run('[...archiveSelected]')),['a','b']);
  assert.equal(nodes.archiveSelectAll.textContent,'取消全选');
  run('toggleArchiveAll()');
  assert.equal(run('archiveSelected.size'),0);
});
test('refresh prunes restored or deleted projects and leaving page clears selection',()=>{
  const {run,context}=setup();
  run('toggleArchiveAll(); lastHistRaw = lastHistRaw.filter(it=>it.id !== "a"); syncArchiveSelection()');
  assert.deepEqual(Array.from(run('[...archiveSelected]')),['b']);
  context.section='favorites'; run('syncArchiveSelection()');
  assert.equal(run('archiveSelected.size'),0);
});
test('batch delete uses archive confirmation with only checked IDs',()=>{
  const {run,context,nodes}=setup();
  run('toggleArchiveSelection("b");');
  nodes.archiveDelete.onclick();
  assert.deepEqual(Array.from(context.deletion.ids),['b']);
  assert.equal(context.deletion.options.archiveDelete,true);
});

test('archiving selected projects exits multi-select when all selected items are archived', async () => {
  const start = html.indexOf('async function archiveProjects(ids){');
  assert.ok(start >= 0, 'archiveProjects should exist');
  const end = html.indexOf('const archiveSelected = new Set();', start);
  const state = { renderCalls: 0, exited: false };
  const context = vm.createContext({
    view: null,
    section: 'documents',
    selected: new Set(['a', 'b']),
    batchAnchorId: 'a',
    async setSessionFlags() { return { ok: true }; },
    renderSelState() { state.renderCalls++; },
    exitView() { state.exited = true; },
  });
  vm.runInContext(html.slice(start, end), context);

  await vm.runInContext('archiveProjects(["a", "b"])', context);
  assert.equal(context.selected.size, 0);
  assert.equal(context.batchAnchorId, null);
  assert.equal(state.renderCalls, 1);
  assert.equal(state.exited, false);
});

test('archiving a subset keeps remaining selection and failure keeps all selection', async () => {
  const start = html.indexOf('async function archiveProjects(ids){');
  const end = html.indexOf('const archiveSelected = new Set();', start);
  let ok = false;
  let renderCalls = 0;
  const context = vm.createContext({
    view: null,
    section: 'documents',
    selected: new Set(['a', 'b']),
    batchAnchorId: 'a',
    async setSessionFlags() { return { ok }; },
    renderSelState() { renderCalls++; },
    exitView() {},
  });
  vm.runInContext(html.slice(start, end), context);

  await vm.runInContext('archiveProjects(["a", "b"])', context);
  assert.deepEqual(Array.from(context.selected), ['a', 'b']);
  assert.equal(context.batchAnchorId, 'a');
  assert.equal(renderCalls, 0);

  ok = true;
  await vm.runInContext('archiveProjects(["a"])', context);
  assert.deepEqual(Array.from(context.selected), ['b']);
  assert.equal(context.batchAnchorId, null);
  assert.equal(renderCalls, 1);
});
