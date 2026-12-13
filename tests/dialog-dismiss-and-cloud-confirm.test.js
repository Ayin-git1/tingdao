const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');

const html = fs.readFileSync('index.html', 'utf8');

function extractSlice(startMarker, endMarker) {
  const start = html.indexOf(startMarker);
  assert.notEqual(start, -1, `应找到 ${startMarker}`);
  const end = html.indexOf(endMarker, start);
  assert.notEqual(end, -1, `应找到 ${endMarker}`);
  return html.slice(start, end);
}

function makeEl(id, shown = false) {
  const classes = new Set(shown ? ['show'] : []);
  return {
    id,
    classList: {
      contains: name => classes.has(name),
      add: name => classes.add(name),
      remove: name => classes.delete(name),
    },
    onclick: null,
  };
}

function setupScrimEnv(openIds = [], tplMode = 'gen') {
  const ids = [
    'popscrim', 'subscrim', 'devpop', 'tplpop', 'copypop', 'gpop',
    'setpop', 'popStopCloud', 'popSilence', 'popCloud', 'popBatch', 'popAlert',
    'sortpop', 'mvpop', 'hmenu', 'appMenu',
  ];
  const openSet = new Set(openIds);
  const els = Object.fromEntries(ids.map(id => [id, makeEl(id, openSet.has(id))]));
  const confirmIds = ['popStopCloud', 'popSilence', 'popCloud', 'popBatch', 'popAlert'];
  const calls = [];
  let docClick = null;

  const snippet = extractSlice(
    'function hasLockedDialogOpen(){',
    '/* ---- 通用玻璃选择器:',
  );

  const ctx = {
    $: id => els[id],
    tplMode,
    document: {
      querySelector: sel => {
        if (sel === '.confirm.show') {
          return confirmIds.find(id => els[id].classList.contains('show')) ? {} : null;
        }
        return null;
      },
      addEventListener: (type, fn) => {
        if (type === 'click') docClick = fn;
      },
    },
    pickClose: () => calls.push('pickClose'),
    closeTplPop: () => calls.push('closeTplPop'),
    closeCopyFormatMenu: () => calls.push('closeCopyFormatMenu'),
    closePops: () => calls.push('closePops'),
    closeMv: () => calls.push('closeMv'),
    closeItemMenu: () => calls.push('closeItemMenu'),
    setAppMenuOpen: () => calls.push('setAppMenuOpen'),
  };

  const fn = new Function(
    ...Object.keys(ctx),
    `${snippet}\nreturn { hasLockedDialogOpen, docClick: () => null };`,
  );
  fn(...Object.values(ctx));

  return { els, calls, docClick };
}

test('点击遮罩不关闭确认类弹窗与设置面板', () => {
  for (const id of ['popStopCloud', 'popSilence', 'popCloud', 'popBatch', 'popAlert', 'setpop']) {
    const { els, calls } = setupScrimEnv([id, 'popscrim']);
    els.popscrim.onclick();
    assert.deepEqual(calls, [], `${id} 点遮罩不应关闭`);
  }
});

test('点击遮罩仅在选笔记模板时关闭模板弹窗，管理模式不误触关闭', () => {
  const genEnv = setupScrimEnv(['tplpop', 'popscrim'], 'gen');
  genEnv.els.popscrim.onclick();
  assert.deepEqual(genEnv.calls, ['closeTplPop']);

  const manageEnv = setupScrimEnv(['setpop', 'tplpop', 'popscrim'], 'manage');
  manageEnv.els.popscrim.onclick();
  assert.deepEqual(manageEnv.calls, []);
});

test('点击遮罩与空白处不影响下拉/分组/复制等菜单类弹层', () => {
  const devEnv = setupScrimEnv(['setpop', 'devpop', 'popscrim']);
  devEnv.els.popscrim.onclick();
  assert.deepEqual(devEnv.calls, ['pickClose']);

  const copyEnv = setupScrimEnv(['copypop', 'popscrim']);
  copyEnv.els.popscrim.onclick();
  assert.deepEqual(copyEnv.calls, ['closeCopyFormatMenu']);

  const groupEnv = setupScrimEnv(['gpop', 'popscrim']);
  groupEnv.els.popscrim.onclick();
  assert.deepEqual(groupEnv.calls, ['closePops']);

  const menuEnv = setupScrimEnv(['sortpop']);
  menuEnv.docClick({ target: { closest: () => null } });
  assert.deepEqual(menuEnv.calls, ['closePops']);

  const lockedEnv = setupScrimEnv(['popStopCloud', 'popscrim']);
  lockedEnv.docClick({ target: { closest: () => null } });
  assert.deepEqual(lockedEnv.calls, []);
});

test('所有居中 .modal 弹窗均取消点击空白处退出', () => {
  for (const id of ['stopmodal', 'delmodal', 'grpdelmodal', 'keymodal', 'noteImportModal', 'patchmodal']) {
    assert.equal(
      html.includes(`$('${id}').addEventListener('click'`),
      false,
      `${id} 不应再绑定点空白处关闭`,
    );
  }
  assert.equal(
    html.includes('modal.onclick=e=>{if(e.target===modal)hide();};'),
    false,
    'grReadModal 不应再绑定点空白处关闭',
  );
});

test('SSE 收到 idle / cloud_confirm 时立即唤醒 waitForFinishThenLoad，不空等 1 秒', async () => {
  const snippet = extractSlice(
    'let stopFinishWake = null;',
    'let pausePending = false;',
  );
  let polls = 0;
  let loaded = null;
  let state = 'stopping';
  const ctx = {
    transcriptViewGeneration: 1,
    fetchStatus: async () => {
      polls += 1;
      return { state };
    },
    applyStatus: () => {},
    loadSession: async sid => { loaded = sid; },
    toast: () => {},
    playCompletionSound: () => {},
  };
  const fn = new Function(
    ...Object.keys(ctx),
    `${snippet}\nreturn { waitForFinishThenLoad, wakeWaitForFinish };`,
  );
  const { waitForFinishThenLoad, wakeWaitForFinish } = fn(...Object.values(ctx));

  const t0 = Date.now();
  const pending = waitForFinishThenLoad('2026-12-08_demo');
  setTimeout(() => {
    state = 'idle';
    wakeWaitForFinish();
  }, 25);
  await pending;
  const elapsed = Date.now() - t0;

  assert.equal(loaded, '2026-12-08_demo');
  assert.equal(polls, 2);
  assert.ok(elapsed < 400, `应在唤醒后立即完成，而不是等待 1000ms（实际 ${elapsed}ms）`);
});
