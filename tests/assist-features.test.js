const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const html = fs.readFileSync('index.html', 'utf8');

function extractFunction(name) {
  const start = html.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `${name} 必须存在`);
  const end = html.indexOf('\n}', start);
  assert.ok(end >= 0, `${name} 结束位置未找到`);
  return html.slice(start, end + 2);
}

function makeClassList(initial = []) {
  const set = new Set(initial);
  return {
    add: (...c) => c.forEach(x => set.add(x)),
    remove: (...c) => c.forEach(x => set.delete(x)),
    contains: c => set.has(c),
    toggle(c, v) {
      const next = v === undefined ? !set.has(c) : !!v;
      if (next) set.add(c);
      else set.delete(c);
      return next;
    },
  };
}

test('appearance tab includes 辅助功能 group reusing existing pref-box/pref-row/seg structure', () => {
  const section = html.slice(html.indexOf('id="sec-appearance"'), html.indexOf('id="sec-sound"'));
  assert.match(section, /<h3 class="pref-cap">辅助功能<\/h3>\s*<div class="pref-box">/);
  for (const id of ['setCoursewarePreviewEnabled', 'setReviewEnabled', 'setMusicEnabled']) {
    const match = section.match(new RegExp(`<div class="seg" id="${id}"[^>]*>[\\s\\S]*?<\\/div>`));
    assert.ok(match, `${id} 必须存在于辅助功能分组中`);
    assert.match(match[0], /<i class="segin" aria-hidden="true"><\/i>/);
    assert.match(match[0], /data-v="on"[^>]*>开启<\/button>/);
    assert.match(match[0], /data-v="off"[^>]*>关闭<\/button>/);
  }
  assert.match(html, /#btnGlobalReview\[hidden\]\{display:none!important\}/);
});

test('courseware preview toggle hides and restores #transcriptImagePreview', () => {
  const start = html.indexOf("  const wrap=$('feedwrap'), feed=$('feed'), preview=$('transcriptImagePreview');");
  const end = html.indexOf("\n$('feedwrap').addEventListener('dragenter'", start);
  let frame = null, mutation = null;
  const wrapListeners = {};
  const imageStyle = { setProperty() {} };
  const previewStyle = { setProperty() {} };
  const art = { src: '' };
  const surface = { firstElementChild: art, style: imageStyle, addEventListener() {} };
  const preview = {
    firstElementChild: surface,
    hidden: true,
    inert: false,
    style: previewStyle,
    classList: makeClassList(['expanded']),
    matches: () => false,
    appendChild() {},
    addEventListener() {},
    querySelector: () => ({ addEventListener() {} }),
  };
  const wrap = {
    scrollTop: 100,
    classList: makeClassList(['viewing']),
    getBoundingClientRect: () => ({ top: 20, left: 300, right: 1000, bottom: 720, height: 700 }),
    addEventListener(type, fn) { wrapListeners[type] = fn; },
  };
  const img = {
    src: 'a.png',
    naturalWidth: 100,
    isConnected: true,
    classList: makeClassList(),
    closest: () => ({ dataset: { imageSessionId: 's1', imageFile: 'a.png', noteIndex: '0', noteContentIndex: '0' } }),
    getBoundingClientRect: () => ({ top: -200, bottom: -100, width: 120, height: 100 }),
  };
  const feed = { querySelectorAll: () => [img], addEventListener() {} };
  const ctx = vm.createContext({
    coursewarePreviewEnabled: false,
    transcriptSelectionPointer: null,
    $: id => ({ feedwrap: wrap, feed, transcriptImagePreview: preview }[id]),
    matchMedia: () => ({ matches: false }),
    document: {
      addEventListener() {},
      createElement: () => ({ setAttribute() {}, remove() {}, animate: () => ({}) }),
      body: { classList: makeClassList() },
    },
    innerWidth: 1100,
    innerHeight: 800,
    requestAnimationFrame: fn => { frame = fn; return 1; },
    MutationObserver: class { constructor(fn) { mutation = fn; } observe() {} },
    ResizeObserver: class { observe() {} },
  });
  vm.runInContext('{' + html.slice(start, end), ctx);
  mutation();
  frame();
  assert.equal(preview.hidden, true);
  assert.equal(preview.classList.contains('expanded'), false);

  ctx.coursewarePreviewEnabled = true;
  wrapListeners['courseware-preview-toggle']();
  frame();
  assert.equal(preview.hidden, false);
});

test('disabling review hides top entry and bookmark, blocks opening, and shifts music to top+46', () => {
  const nodes = {
    feedwrap: { getBoundingClientRect: () => ({ left: 260, top: 80, height: 700 }) },
    reviewBookmark: { hidden: false, style: {}, attrs: {}, classList: makeClassList(), setAttribute(k, v) { this.attrs[k] = v; } },
    reviewPanel: { hidden: true, style: {}, dataset: {}, attrs: {}, classList: makeClassList(), focus() {}, setAttribute(k, v) { this.attrs[k] = v; } },
    reviewToast: { classList: makeClassList() },
    reviewWeek: { getAttribute: () => 'false' },
    reviewBadge: { textContent: '' },
    musicBookmark: { hidden: false, style: {}, attrs: {}, classList: makeClassList(), setAttribute(k, v) { this.attrs[k] = v; } },
    musicPanel: { hidden: true, style: {}, classList: makeClassList() },
    musicFollow: { checked: false },
    musicActions: { classList: makeClassList() },
    musicVolumeButton: { setAttribute() {} },
    musicVolumeFan: { inert: true },
    musicAdd: { inert: false },
    musicMode: { inert: false },
    musicQueue: { inert: false },
    btnGlobalReview: { hidden: false, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, focus() {} },
    btnGlobalReviewSound: { hidden: true, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } },
    globalReviewPanel: { hidden: true, classList: makeClassList(), focus() {}, getAnimations: () => [] },
    feed: { classList: makeClassList(), style: { setProperty() {} } },
  };
  let paused = 0;
  const ctx = vm.createContext({
    reviewFeatureEnabled: true,
    musicFeatureEnabled: true,
    view: { id: 's1', review: { version: 1, items: [], days: {} }, music_follow: false },
    state: 'idle',
    reviewSid: null,
    reviewData: null,
    reviewUndo: null,
    gr: { open: false, busy: false, epoch: 0, slideToken: 0, loaded: true, loading: false, error: '' },
    window: { FSRS: {} },
    player: { paused: true, ended: true },
    musicSessionFollow: false,
    musicSessionId: null,
    musicImporting: false,
    musicDrag: null,
    musicCloseTimer: 0,
    musicOpenFrame: 0,
    musicPlayback: { play() {}, pause() { paused++; } },
    $: id => nodes[id],
    document: {
      hasFocus: () => true,
      querySelectorAll: () => [],
      body: { classList: makeClassList() },
    },
    matchMedia: () => ({ matches: true }),
    requestAnimationFrame: fn => { fn(); return 1; },
    cancelAnimationFrame() {},
    setTimeout,
    clearTimeout,
    toast() {},
    closePops() {},
    closeAllNotes() {},
    openDrawer() {},
    syncRailVisibility() {},
    grSoundSync() {},
    grRender() {},
    grSlide() {},
    reviewRenderWeek() {},
    reviewRenderDeck() {},
    reviewRenderList() {},
    reviewDue: () => [],
    reviewSlide() {},
    reviewTapeTranscript() {},
    musicVolumeOpen() {},
  });
  const grReloadCode = html.slice(html.indexOf('async function grReload('), html.indexOf('function grSetOpen('));
  const grSetOpenCode = html.slice(html.indexOf('function grSetOpen('), html.indexOf('function grSlide('));
  const musicCode = html.slice(html.indexOf('function musicPlace('), html.indexOf('function musicRender('));
  const reviewCode = [
    extractFunction('reviewHideToast'),
    extractFunction('reviewRenderBadge'),
    extractFunction('reviewRenderAll'),
    extractFunction('reviewPlace'),
    'const reviewCanPush=()=>false;',
    extractFunction('reviewApplyPush'),
    extractFunction('reviewSetOpen'),
    extractFunction('reviewOnSession'),
  ].join('\n');
  vm.runInContext(reviewCode + '\n' + grReloadCode + '\n' + grSetOpenCode + '\n' + musicCode, ctx);

  // 全部开启时（无论课件是否开启，方案 B 固定从 top+46 起排）：复习在 top+46，音乐在 top+84
  ctx.reviewOnSession();
  ctx.musicOnSession();
  assert.equal(nodes.reviewBookmark.hidden, false);
  assert.equal(nodes.reviewBookmark.style.top, '126px');
  assert.equal(nodes.musicBookmark.hidden, false);
  assert.equal(nodes.musicBookmark.style.top, '164px');

  // 关闭复习功能：复习隐藏且阻止打开，音乐自动补位到 top+46（126px）
  ctx.reviewFeatureEnabled = false;
  ctx.reviewOnSession();
  ctx.grSetOpen(true);
  ctx.reviewSetOpen(true);
  assert.equal(nodes.reviewBookmark.hidden, true);
  assert.equal(ctx.gr.open, false);
  assert.equal(nodes.reviewPanel.classList.contains('open'), false);
  assert.equal(nodes.musicBookmark.style.top, '126px');

  // 关闭配乐功能：音乐书签隐藏并暂停播放，随文稿播放也不启动
  ctx.musicFeatureEnabled = false;
  ctx.view.music_follow = true;
  ctx.player.paused = false;
  ctx.player.ended = false;
  ctx.musicOnSession();
  ctx.musicSetOpen(true);
  ctx.musicSyncFollow();
  assert.equal(nodes.musicBookmark.hidden, true);
  assert.equal(nodes.musicPanel.classList.contains('open'), false);
  assert.ok(paused >= 2);
});

test('wireAssistToggle persists settings, syncs UI/top button, and rolls back on failure', async () => {
  const makeSeg = id => {
    const onBtn = { dataset: { v: 'on' }, classList: makeClassList(['on']), attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
    const offBtn = { dataset: { v: 'off' }, classList: makeClassList(), attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
    const listeners = {};
    return {
      id,
      offsetWidth: 200,
      buttons: [onBtn, offBtn],
      querySelectorAll: () => [onBtn, offBtn],
      querySelector: sel => (sel === 'button.on' ? [onBtn, offBtn].find(b => b.classList.contains('on')) : null),
      addEventListener: (t, fn) => { listeners[t] = fn; },
      clickOff: () => listeners.click({ target: { closest: () => offBtn } }),
    };
  };
  const segs = {
    setCoursewarePreviewEnabled: makeSeg('setCoursewarePreviewEnabled'),
    setReviewEnabled: makeSeg('setReviewEnabled'),
    setMusicEnabled: makeSeg('setMusicEnabled'),
  };
  const nodes = {
    ...segs,
    feedwrap: { dispatchEvent() {} },
    transcriptImagePreview: { hidden: false, classList: makeClassList(['expanded']) },
    btnGlobalReview: { hidden: false },
    btnGlobalReviewSound: { hidden: false },
    reviewPanel: { classList: makeClassList(['open']) },
  };
  let shouldFail = false, savedCalls = [], toasts = [], grClosed = 0, rvClosed = 0, musicPaused = 0;
  const ctx = vm.createContext({
    coursewarePreviewEnabled: true,
    reviewFeatureEnabled: true,
    musicFeatureEnabled: true,
    gr: { open: true, busy: false, loaded: true },
    musicPlayback: { pause() { musicPaused++; } },
    Event: class { constructor(type) { this.type = type; } },
    $: id => nodes[id],
    segInd() {},
    grSetOpen(v) { if (!v) { ctx.gr.open = false; grClosed++; } },
    reviewSetOpen(v) { if (!v) rvClosed++; },
    reviewOnSession() {},
    grReload() {},
    musicSetOpen() {},
    musicOnSession() {},
    musicPlace() {},
    toast(msg) { toasts.push(msg); },
    async savePersonalSetting(key, value) {
      savedCalls.push([key, value]);
      if (shouldFail) throw new Error('network error');
    },
  });
  const start = html.indexOf('function syncAssistToggleUI(');
  const end = html.indexOf('function applyTranscriptReading(');
  vm.runInContext(html.slice(start, end), ctx);

  await segs.setReviewEnabled.clickOff();
  assert.deepEqual(savedCalls, [['review_enabled', false]]);
  assert.equal(ctx.reviewFeatureEnabled, false);
  assert.equal(nodes.btnGlobalReview.hidden, true);
  assert.equal(nodes.btnGlobalReviewSound.hidden, true);
  assert.equal(grClosed, 1);
  assert.equal(rvClosed, 1);
  assert.equal(segs.setReviewEnabled.buttons[1].classList.contains('on'), true);

  shouldFail = true;
  await segs.setMusicEnabled.clickOff();
  assert.equal(ctx.musicFeatureEnabled, true);
  assert.equal(segs.setMusicEnabled.buttons[0].classList.contains('on'), true);
  assert.match(toasts[0], /保存失败/);
  assert.ok(musicPaused >= 1);
});

test('appearance tab includes 课堂纪要风格 (辅助/详细) toggle and ? hover tooltip', async () => {
  const section = html.slice(html.indexOf('id="sec-appearance"'), html.indexOf('id="sec-sound"'));
  assert.match(section, /id="classChainStyleLabel">课堂纪要风格<\/span>/);
  assert.match(section, /id="classChainStyleHelp"[^>]*data-tip="[^"]*辅助（默认）[^"]*详细[^"]*"[^>]*>\?<\/button>/);
  const segMatch = section.match(/<div class="seg" id="setClassChainStyle"[^>]*>[\s\S]*?<\/div>/);
  assert.ok(segMatch, 'setClassChainStyle 必须存在于外观与阅读页');
  assert.match(segMatch[0], /data-v="assist"[^>]*>辅助<\/button>/);
  assert.match(segMatch[0], /data-v="detailed"[^>]*>详细<\/button>/);

  const assistBtn = { dataset: { v: 'assist' }, classList: makeClassList(['on']), attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
  const detailedBtn = { dataset: { v: 'detailed' }, classList: makeClassList(), attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
  const listeners = {};
  const seg = {
    offsetWidth: 200,
    querySelectorAll: () => [assistBtn, detailedBtn],
    querySelector: sel => (sel === 'button.on' ? [assistBtn, detailedBtn].find(b => b.classList.contains('on')) : null),
    addEventListener: (t, fn) => { listeners[t] = fn; },
  };
  let shouldFail = false, savedCalls = [], toasts = [];
  const ctx = vm.createContext({
    thoughtChainClassStyle: 'assist',
    $: id => (id === 'setClassChainStyle' ? seg : null),
    segInd() {},
    toast(msg) { toasts.push(msg); },
    async savePersonalSetting(key, value) {
      savedCalls.push([key, value]);
      if (shouldFail) throw new Error('network error');
    },
  });
  const start = html.indexOf('function syncClassChainStyleUI(');
  const end = html.indexOf('function applyTranscriptReading(');
  vm.runInContext(html.slice(start, end), ctx);

  await listeners.click({ target: { closest: () => detailedBtn } });
  assert.deepEqual(savedCalls, [['thought_chain_class_style', 'detailed']]);
  assert.equal(ctx.thoughtChainClassStyle, 'detailed');
  assert.equal(detailedBtn.classList.contains('on'), true);

  shouldFail = true;
  await listeners.click({ target: { closest: () => assistBtn } });
  assert.equal(ctx.thoughtChainClassStyle, 'detailed');
  assert.equal(detailedBtn.classList.contains('on'), true);
  assert.match(toasts[0], /保存失败/);
});
