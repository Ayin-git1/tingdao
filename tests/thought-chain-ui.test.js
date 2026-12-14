const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');

const html = fs.readFileSync('index.html', 'utf8');
const companionHtml = fs.readFileSync('companion.html', 'utf8');
const backend = fs.readFileSync('app.py', 'utf8');

function blockBetween(source, start, end) {
  const from = source.indexOf(start);
  const to = source.indexOf(end, from + start.length);
  assert.ok(from >= 0 && to > from, `missing block: ${start}`);
  return source.slice(from, to);
}

test('settings adds a dedicated thought-chain model row with thinking disabled by default', () => {
  assert.match(html, /id="cloudChainModel"/);
  const swMatch = html.match(/<button[^>]*id="swChain"[^>]*>/);
  assert.ok(swMatch, 'missing #swChain switch');
  assert.match(swMatch[0], /aria-checked="false"/);
  assert.match(html, /id="capChain"/);
  assert.match(html, /cloud_chain_model/);
  assert.match(html, /cloud_chain_think/);
  assert.match(html, /let chatThink = true, summaryThink = true, noteThink = true, chainThink = false;/);
  assert.match(html, /chain_model:\$\('cloudChainModel'\)\.value\.trim\(\)/);
  assert.match(html, /d\.think_chain/);
});

test('recording trigger sits right of recording find and does not auto-open on recording start', () => {
  const findIdx = html.indexOf('id="btnRecordingFind"');
  const chainIdx = html.indexOf('id="btnRecordingChain"');
  const paneIdx = html.indexOf('id="chainExtPane"');
  assert.ok(findIdx > 0 && chainIdx > findIdx, '#btnRecordingChain must follow #btnRecordingFind');
  assert.ok(paneIdx > chainIdx);
  assert.match(html, /<button[^>]*id="btnRecordingChain"[^>]*hidden/);
  assert.match(html, /<aside[^>]*id="chainExtPane"[^>]*hidden/);
  assert.match(html, /chainMode = 'idle'/);
});

test('recording stage-1 pane preserves original UI layout and removes flag dock UI', () => {
  assert.match(html, /body\.chain-expanded\{--chain-ext:288px;\}/);
  assert.match(html, /body\.chain-expanded \.hang\{right:calc\(45px \+ var\(--chain-ext, 0px\)\);\}/);
  assert.match(html, /body\.chain-expanded \.dockgrp:not\(\.attached\)\{right:calc\(24px \+ var\(--chain-ext, 0px\)\);\}/);
  assert.match(html, /body\.chain-expanded \.recording-image-stack\{right:calc\(24px \+ var\(--chain-ext, 0px\)\);\}/);
  assert.match(html, /id="btnChainDetach"/);

  assert.doesNotMatch(html, /id="chainFlagDock"|id="chainFlagInput"|id="chainFlagSend"|\/api\/thought_chain\/flag/);
  assert.doesNotMatch(companionHtml, /id="flagDock"|id="flagInput"|id="flagSend"|\/api\/thought_chain\/flag/);
  assert.doesNotMatch(html, /暂无星标、疑问或插旗节点/);
});

test('post-recording bookmark and seamless sidebar overlay preserve background and skip footer buttons', () => {
  const sidebarBlock = blockBetween(html, '<div class="sidebar">', '<div class="main">');
  assert.match(sidebarBlock, /id="chainPanel"/);
  assert.match(sidebarBlock, /id="chainFilter"/);
  assert.doesNotMatch(sidebarBlock, /同步热词|导出大纲/);

  const panelCss = blockBetween(html, '.chain-sidebar-panel{', '.chain-sb-tabs{');
  assert.match(panelCss, /top:86px/);
  assert.match(panelCss, /background:var\(--side\)/);
  assert.match(panelCss, /opacity:0/);
  assert.match(panelCss, /translateY\(10px\) scale\(\.975\)/);

  const setOpen = blockBetween(html, 'function chainSetOpen(', '\nfunction chainOnSession(');
  assert.match(setOpen, /classList\.contains\('sidehide'\)/);
  assert.match(setOpen, /chainAutoOpenedSide = true/);

  const jumpFn = blockBetween(html, 'function jumpToChainNode(', '\nasync function handleChainEvent(');
  assert.doesNotMatch(jumpFn, /player\.play\(/);
  assert.doesNotMatch(jumpFn, /\.scrollIntoView\s*\(/);
  assert.match(jumpFn, /\$\('feedwrap'\)/);
  assert.match(jumpFn, /wrap\.scrollTo\(/);
  assert.doesNotMatch(sidebarBlock, /audio|playBtn/i);

  assert.match(html, /id="chainBookmark"/);
  assert.match(html, /body\.global-review-open[\s\S]*#chainBookmark,#chainPanel/);
});

test('companion HTML and backend /companion route are wired', () => {
  assert.match(backend, /COMPANION_HTML = Path\(__file__\)\.parent \/ "companion\.html"/);
  assert.match(backend, /if u\.path in \("\/", "\/index\.html", "\/companion"\):/);
  assert.match(companionHtml, /思考中\.\.\./);
  assert.doesNotMatch(companionHtml, /正在听讲/);
  assert.match(companionHtml, /tingdao-companion:\/\//);
  assert.match(companionHtml, /--material-rest-background/);
  assert.match(companionHtml, /micro-handle/);
  assert.match(companionHtml, /correction_id:/);
  assert.match(companionHtml, /data-act="starred"/);
  assert.match(html, /correction_id:/);
  assert.match(html, /data-act="starred"/);
});

test('thought-chain state declarations avoid TDZ when early chrome hooks invoke syncRecordingChain', () => {
  const ctrlStart = html.indexOf('/* ============ 实时纪要 / 思维链前端控制器 ============ */');
  const ctrlEnd = html.indexOf('function sendCompanionShell(', ctrlStart);
  assert.ok(ctrlStart >= 0 && ctrlEnd > ctrlStart, 'missing thought-chain controller header');
  const declBlock = html.slice(ctrlStart, ctrlEnd);
  assert.doesNotMatch(declBlock, /^\s*(?:let|const)\s+/m, 'controller state after updateChrome() must use hoisted var declarations');
  assert.match(declBlock, /var chainMode = 'idle';/);
});

test('stage-1 header uses top gradient veil with detach-only action, shadow seam, morphing trigger, and Direction B micro-cards', () => {
  const headCss = blockBetween(html, '.chain-ext-head{', '.chain-icon-btn{');
  assert.match(headCss, /position:absolute/);
  assert.match(headCss, /z-index:var\(--z-chrome\)/);
  assert.match(headCss, /linear-gradient\(to bottom/);
  assert.doesNotMatch(headCss, /border-bottom:1px solid/);

  const paneCss = blockBetween(html, '.chain-ext-pane{', '.chain-ext-head{');
  assert.match(paneCss, /background:var\(--side\)/);
  assert.match(paneCss, /\.chain-ext-pane::before\{[\s\S]*box-shadow:8px 0 20px/);
  assert.doesNotMatch(paneCss, /border-left:1px solid var\(--line\)/);

  const paneHtml = blockBetween(html, '<aside class="chain-ext-pane" id="chainExtPane"', '</aside>');
  assert.match(paneHtml, /id="btnChainDetach"/);
  assert.doesNotMatch(paneHtml, /id="btnChainClose"|chain-ext-title/);

  const triggerHtml = blockBetween(html, '<button type="button" class="tpb" id="btnRecordingChain"', '</button>');
  assert.match(triggerHtml, /class="ui-icon rc-ico-star"/);
  assert.match(triggerHtml, /class="ui-icon rc-ico-close"/);
  assert.match(html, /#btnRecordingChain\[aria-expanded="true"\] \.rc-ico-close\{opacity:1;/);

  const cardCss = blockBetween(html, '.chain-tl-card{', '.chain-tl-listen-label{');
  assert.match(cardCss, /border-radius:var\(--radius-3\)/);
  assert.match(cardCss, /border-bottom:1px dashed/);
  assert.match(html, /class="chain-tl-card"/);
  assert.match(html, /class="chain-tl-body"/);
  assert.match(companionHtml, /class="tl-item folder/);
  assert.match(companionHtml, /class="folder-sheet"/);
  assert.match(companionHtml, /class="write-stage"/);
  assert.doesNotMatch(companionHtml, /border-bottom:1px dashed/);

  const syncFn = blockBetween(html, 'function syncRecordingChain(', '\nfunction expandChainPane(');
  assert.match(syncFn, /collapseChainPane\(wasCompact\)/);
  assert.match(syncFn, /recording-compact\?on=1&width=760&height=552/);
  assert.match(syncFn, /recording-compact\?on=0/);
  assert.match(syncFn, /收起实时纪要/);

  const expandFn = blockBetween(html, 'function expandChainPane(', '\nfunction collapseChainPane(');
  const lockPos = expandFn.indexOf("lockMainWidthDuringChainAnim('expand')");
  const unhidePos = expandFn.indexOf('pane.hidden = false');
  const renderPos = expandFn.indexOf('renderLiveChainPane()');
  const shellPos = expandFn.indexOf("sendCompanionShell('expand?delta=288')");
  assert.ok(lockPos >= 0 && unhidePos > lockPos && renderPos > unhidePos && shellPos > renderPos,
    'must lock .main, unhide pane, and render real live content before requesting native window expand');
  assert.doesNotMatch(expandFn, /renderLiveChainSkeleton/, 'must not flash skeleton loader during wipe reveal');

  const btnBlock = blockBetween(html, 'btn.onclick = async ()=>{', '$(\'btnChainDetach\').onclick');
  const expandCallPos = btnBlock.indexOf('expandChainPane()');
  const apiCallPos = btnBlock.indexOf("api('/api/thought_chain/start'");
  assert.ok(expandCallPos >= 0 && apiCallPos > expandCallPos, 'must mount real live pane immediately before awaiting start API');

  const snapBlock = blockBetween(html, '</div><!-- /cols -->', '<button type="button" class="all-notes-button"');
  assert.match(snapBlock, /id="chainSnapArc"/);
  assert.match(snapBlock, /class="chain-snap-arc-aura"/);
  assert.doesNotMatch(snapBlock, /chain-snap-arc-wash|<svg|<path/, 'snap indicator must be a single unified breathing gradient, not stacked layers, lines, or blocks');
  assert.match(html, /setSnapIndicator\s*\(side,\s*immediate\s*=\s*false\)/);
  assert.match(html, /onWindowAnimEnd\s*\(phase\)/);
  assert.match(html, /class="chain-think-orb"/);
  assert.match(companionHtml, /class="think-orb"/);
  assert.doesNotMatch(html, /\.chain-tl-flag\{|resizeChainFlagInput|submitChainFlag/);
  assert.doesNotMatch(companionHtml, /\.tl-flag\{|resizeFlagInput|submitFlag/);
});

test('floating companion header stays minimal with split dock/edge actions and compact semi-rounded edge handle', () => {
  const headHtml = blockBetween(companionHtml, '<header class="cp-head"', '</header>');
  assert.match(headHtml, /id="btnDock"/);
  assert.match(headHtml, /id="btnPin"/);
  assert.match(headHtml, /id="btnHandle"/);
  assert.doesNotMatch(headHtml, /id="cpTimer"|id="cpTag"|id="btnStop"|cp-rec-dot/);
  assert.ok(headHtml.indexOf('id="btnDock"') < headHtml.indexOf('id="btnPin"'));
  assert.ok(headHtml.indexOf('id="btnPin"') < headHtml.indexOf('cp-drag-spacer'));
  assert.ok(headHtml.indexOf('cp-drag-spacer') < headHtml.indexOf('id="btnHandle"'));

  const microHtml = blockBetween(companionHtml, '<div class="micro-strip"', '</div>');
  assert.match(microHtml, /class="micro-arrow"/);
  assert.doesNotMatch(microHtml, /micro-title|cp-rec-dot/);
  assert.match(companionHtml, /border-radius:0 14px 14px 0/);
  assert.match(companionHtml, /microArrowFloat/);
});

test('sidebar switcher matches sidebar-tabs design and bookmark icon morphs to close icon when expanded', () => {
  assert.match(html, /class="chain-sb-tabs"/);
  assert.match(html, /class="chain-tab-slider"/);
  assert.match(html, /sidebarListFromRight/);
  assert.match(html, /sidebarListFromLeft/);
  assert.match(html, /data-slide-direction="from-right"/);
  assert.match(html, /class="cb-ico-close"/);
  assert.match(html, /#chainBookmark\[aria-expanded="true"\] \.cb-ico-close\{opacity:1;/);
});

test('thinking orb uses mercury morph with occasional 3D rotation and drops legacy ring/link clutter', () => {
  for (const [label, src] of [['index.html', html], ['companion.html', companionHtml]]) {
    assert.match(src, /function evalMercuryThinkOrb\(/, `${label} missing evalMercuryThinkOrb`);
    assert.match(src, /mode:\s*'orbit3d'/, `${label} missing 3D rotation phase`);
    assert.match(src, /feGaussianBlur/, `${label} missing mercury gooey filter`);
    assert.match(src, /feColorMatrix/, `${label} missing mercury color matrix`);
    assert.doesNotMatch(src, /class="orb-ring"|class="orb-link"/, `${label} should not render legacy orbit ring or link lines`);
  }
  assert.match(html, /startChainThinkOrbLoop\(\)/);
  assert.match(companionHtml, /startThinkOrbLoop\(\)/);
});

test('thinking status drops 正在听讲, uses smooth rolling replacement, and swaps orb/text colors', () => {
  assert.doesNotMatch(html, /正在听讲/);
  assert.doesNotMatch(companionHtml, /正在听讲/);
  assert.match(html, /思考中\.\.\./);
  assert.match(companionHtml, /思考中\.\.\./);

  // 思索图标更浅 (--g-ink)，思索中文字更深 (--gd)
  assert.match(html, /\.chain-think-orb \.orb-node\{fill:var\(--g-ink\);\}/);
  assert.match(html, /\.chain-tl-listen-label\{[^}]*color:var\(--gd\);/);
  assert.match(companionHtml, /\.think-orb \.orb-node\{fill:var\(--g-ink\);\}/);
  assert.match(companionHtml, /\.tl-listen-label\{[^}]*color:var\(--gd\);/);

  // 滚动替换动画与原地平滑切换
  assert.match(html, /class="chain-think-roll/);
  assert.match(html, /@keyframes chainThinkRollOut/);
  assert.match(html, /@keyframes chainThinkRollIn/);
  assert.match(companionHtml, /class="think-roll/);
  assert.match(companionHtml, /@keyframes thinkRollOut/);
  assert.match(companionHtml, /@keyframes thinkRollIn/);
});

test('dual-mode switcher uses text-only sidebar-style segmented control and resting state retracts orb with 休息中', () => {
  // 主窗与浮窗均采用无图标纯文字的课堂/会议切换条
  const paneHead = blockBetween(html, '<header class="chain-ext-head"', '</header>');
  assert.match(paneHead, /id="chainModeTrack"/);
  assert.match(paneHead, /class="chain-mode-slider"/);
  assert.match(paneHead, /data-mode="class">课堂<\/button>/);
  assert.match(paneHead, /data-mode="meeting">会议<\/button>/);

  const cpHead = blockBetween(companionHtml, '<header class="cp-head"', '</header>');
  assert.match(cpHead, /id="cpModeTrack"/);
  assert.match(cpHead, /class="cp-mode-slider"/);
  assert.match(cpHead, /data-mode="class">课堂<\/button>/);
  assert.match(cpHead, /data-mode="meeting">会议<\/button>/);

  // 休息中状态与思索球收回圆点停止动画
  for (const [label, src] of [['index.html', html], ['companion.html', companionHtml]]) {
    assert.match(src, /休息中/, `${label} missing 休息中 label`);
    assert.match(src, /is-resting/, `${label} missing is-resting state class`);
    assert.match(src, /\/api\/thought_chain\/mode/, `${label} missing mode switch API call`);
    assert.match(src, /actionItems/, `${label} missing meeting actionItems rendering`);
    assert.match(src, /conclusion/, `${label} missing meeting conclusion rendering`);
    assert.match(src, /data-level=/, `${label} missing class tree level attribute`);
  }
});
