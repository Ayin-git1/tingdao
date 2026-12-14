"""听道实时思维链 / 实时会议纪要核心模块。

负责：
1. 实时热词库纠偏、纠偏溯源与一键还原 / 热词反补；
2. 双模式（课堂思维链路 / 实时会议纪要）独立提示词管线与无缝切换；
3. 句级微批缓冲、HOLD / COMMIT / UPDATE 语义门控与防空转冷却退避；
4. 静音 / Whisper 幻觉检测与自动休眠（休息中）接收门控；
5. 灵感先插旗后挂载（严格隔离于 session["notes"]）；
6. 项目侧车 .thought-chain.json 原子读写；
7. 课后/会后三层折叠大纲归拢、精修后时间轴对齐与结构化 Markdown 导出。
"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
import uuid
from collections import deque
from pathlib import Path

THOUGHT_CHAIN_DIR = "minutes"
THOUGHT_CHAIN_FILE = "minutes/minutes.json"
LEGACY_THOUGHT_CHAIN_FILE = ".thought-chain.json"
THOUGHT_CHAIN_MAX_BYTES = 4 * 1024 * 1024

VALID_MODES = ("class", "meeting")
DEFAULT_MODE = "class"

CLASS_STYLE_ASSIST = "assist"
CLASS_STYLE_DETAILED = "detailed"
VALID_CLASS_STYLES = (CLASS_STYLE_ASSIST, CLASS_STYLE_DETAILED)
DEFAULT_CLASS_STYLE = CLASS_STYLE_ASSIST

MAX_HOLD_CHARS = 650
MAX_HOLD_SECS = 150.0
MIN_EVAL_CHARS = 160
MIN_EVAL_SECS = 25.0
HOLD_COOLDOWN_SECS = 15.0
HOLD_MIN_NEW_CHARS = 70
IDLE_REST_SECS = 18.0
ERROR_BACKOFF_SCHEDULE = (10.0, 30.0, 60.0)

ALLOWED_TAGS = ("原理拆解", "核心概念", "案例", "对比辨析", "易错点", "实操步骤", "总结")

# 常见 Whisper 静音幻觉短语（中英日韩高频片尾/字幕组/无意义循环）
_HALLUCINATION_PATTERNS = (
    re.compile(r"(?:谢谢|感谢)(?:大家)?(?:观看|收看|聆听|收听|支持)"),
    re.compile(r"请不吝点赞|点赞订阅|订阅(?:我的)?频道|转发打赏|支持明镜"),
    re.compile(r"字幕(?:由|制作|提供|组)|中文字幕|双语字幕|优优独播剧场|Amara\.org", re.IGNORECASE),
    re.compile(r"thank(?:s|\s+you)\s+for\s+watching|please\s+subscribe|subtitles?\s+by", re.IGNORECASE),
    re.compile(r"ご視聴ありがとう|구독과\s*좋아요|MBC\s*뉴스", re.IGNORECASE),
)
_PUNCT_ONLY_RE = re.compile(r"^[\s，。！？、；：,.!?;:\"'()（）【】《》\-—…·~～•*#]+$")
_REPEAT_UNIT_RE = re.compile(r"^(.{1,4})\1{3,}$")


def normalize_mode(mode: str | None) -> str:
    m = str(mode or "").strip().lower()
    return m if m in VALID_MODES else DEFAULT_MODE


def normalize_class_style(style: str | None) -> str:
    s = str(style or "").strip().lower()
    return s if s in VALID_CLASS_STYLES else DEFAULT_CLASS_STYLE


def is_hallucination_text(text: str, recent_texts: list[str] | None = None) -> bool:
    """识别 Whisper 静音幻觉或无意义重复文本，避免误送云端模型浪费 Token。"""
    clean = (text or "").strip()
    if not clean or _PUNCT_ONLY_RE.match(clean):
        return True
    compact = re.sub(r"[\s，。！？、；：,.!?;:\"'()（）【】《》\-—…·~～]+", "", clean)
    if not compact:
        return True
    for pat in _HALLUCINATION_PATTERNS:
        if pat.search(clean):
            return True
    if _REPEAT_UNIT_RE.match(compact):
        return True
    # 同一短句连续重复出现 >= 3 次，高度疑似静音循环幻觉
    if recent_texts and len(compact) <= 24:
        same_tail = 0
        for prev in reversed(recent_texts):
            p_compact = re.sub(r"[\s，。！？、；：,.!?;:\"'()（）【】《》\-—…·~～]+", "", (prev or "").strip())
            if p_compact == compact:
                same_tail += 1
            else:
                break
        if same_tail >= 2:
            return True
    return False


def empty_chain_state(mode: str = DEFAULT_MODE) -> dict:
    """返回一份全新的空白思维链/实时纪要数据结构。"""
    return {
        "version": 1,
        "mode": normalize_mode(mode),
        "active": False,
        "sessionSummary": "",
        "outline": [],
        "nodes": [],
        "groups": [],
        "pendingFlags": [],
        "corrections": [],
        "buffer": {
            "state": "idle",
            "resting": False,
            "restReason": "",
            "keywords": [],
            "tStart": None,
            "tEnd": None,
            "utteranceCount": 0,
        },
        "lastError": "",
    }


def _normalize_chain_state(raw: dict | None) -> dict:
    base = empty_chain_state(raw.get("mode") if isinstance(raw, dict) else DEFAULT_MODE)
    if not isinstance(raw, dict):
        return base
    base["mode"] = normalize_mode(raw.get("mode"))
    for key in ("version", "active", "sessionSummary", "lastError"):
        if key in raw:
            base[key] = raw[key]
    for key in ("outline", "nodes", "pendingFlags", "corrections"):
        if isinstance(raw.get(key), list):
            base[key] = copy.deepcopy(raw[key])
    if isinstance(raw.get("groups"), list):
        valid_ids = {str(n.get("id")) for n in base["nodes"] if isinstance(n, dict) and n.get("id")}
        base["groups"] = sanitize_groups(raw.get("groups"), valid_ids)
    buf = raw.get("buffer")
    if isinstance(buf, dict):
        merged_buf = dict(base["buffer"])
        state_val = buf.get("state") if buf.get("state") in ("idle", "hold", "resting") else "idle"
        resting = bool(buf.get("resting")) or state_val == "resting"
        merged_buf.update({
            "state": "resting" if resting else state_val,
            "resting": resting,
            "restReason": str(buf.get("restReason") or ""),
            "keywords": list(buf.get("keywords") or []),
            "tStart": buf.get("tStart"),
            "tEnd": buf.get("tEnd"),
            "utteranceCount": int(buf.get("utteranceCount") or 0),
        })
        base["buffer"] = merged_buf
    return base


def sanitize_groups(raw_groups: list | None, valid_ids: set[str] | None = None, max_per_group: int = 5) -> list[list[str]]:
    """清洗并校验卡片叠放分组：去重、过滤无效节点、每组最多 5 张。"""
    if not isinstance(raw_groups, list):
        return []
    used: set[str] = set()
    cleaned: list[list[str]] = []
    for g in raw_groups:
        if not isinstance(g, list):
            continue
        item: list[str] = []
        for raw_id in g:
            nid = str(raw_id or "").strip()
            if not nid or nid in used:
                continue
            if valid_ids is not None and nid not in valid_ids:
                continue
            if len(item) >= max_per_group:
                break
            used.add(nid)
            item.append(nid)
        if item:
            cleaned.append(item)
    return cleaned


def _chain_path(session_dir: Path) -> Path:
    return Path(session_dir) / THOUGHT_CHAIN_FILE


def _legacy_chain_path(session_dir: Path) -> Path:
    return Path(session_dir) / LEGACY_THOUGHT_CHAIN_FILE


def read_thought_chain(session_dir: Path) -> dict | None:
    """安全读取项目独立纪要文件 minutes/minutes.json（兼容旧版 .thought-chain.json）。"""
    for path in (_chain_path(session_dir), _legacy_chain_path(session_dir)):
        if not path.is_file():
            continue
        try:
            if path.stat().st_size > THOUGHT_CHAIN_MAX_BYTES:
                continue
            parsed = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict) and isinstance(parsed.get("nodes"), list):
                return _normalize_chain_state(parsed)
        except Exception:
            continue
    return None


def write_thought_chain(session_dir: Path, data: dict):
    """校验结构与体积上限后原子写入项目独立目录 minutes/minutes.json（不生成多余 .md）。"""
    d = Path(session_dir)
    if not d.is_dir():
        raise RuntimeError("项目目录不存在")
    normalized = _normalize_chain_state(data)
    payload = json.dumps(normalized, ensure_ascii=False, indent=1)
    encoded = payload.encode("utf-8")
    if len(encoded) > THOUGHT_CHAIN_MAX_BYTES:
        raise RuntimeError("思维链数据超过体积上限")
    target = _chain_path(d)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".minutes.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    try:
        tmp.write_bytes(encoded)
        os.replace(tmp, target)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    # 若存在旧版隐藏侧车文件，迁移完成后清理，保持单一数据源
    legacy = _legacy_chain_path(d)
    if legacy.is_file():
        try:
            legacy.unlink()
        except OSError:
            pass


def _parse_hotword_entry(entry: str) -> tuple[str | None, str]:
    """解析热词条目；支持 `原错词=>标准词` 或 `原错词->标准词` 显式映射。"""
    s = (entry or "").strip()
    if not s:
        return None, ""
    for sep in ("=>", "->"):
        if sep in s:
            raw, fixed = s.split(sep, 1)
            raw = raw.strip()
            fixed = fixed.strip()
            if raw and fixed:
                return raw, fixed
    return None, s


def _is_boundary_ok(text: str, start: int, end: int, term: str) -> bool:
    """纯 ASCII 词仅在单词边界匹配，避免把长词拆断。"""
    if not term.isascii():
        return True
    before = text[start - 1] if start > 0 else ""
    after = text[end] if end < len(text) else ""
    if before and before.isascii() and (before.isalnum() or before == "_"):
        return False
    if after and after.isascii() and (after.isalnum() or after == "_"):
        return False
    return True


def apply_hotword_corrections(
    text: str,
    hotwords: list[str],
    uid: str,
    t: float,
    source: str = "hotword",
) -> tuple[str, list[dict]]:
    """对单句实时字幕做高置信热词纠偏，并返回纠偏记录列表。"""
    if not text or not hotwords:
        return text, []

    explicit_rules: list[tuple[str, str]] = []
    ascii_terms: list[str] = []
    cjk_terms: list[str] = []

    for item in hotwords:
        raw_map, target = _parse_hotword_entry(item)
        if not target:
            continue
        if raw_map:
            if raw_map != target:
                explicit_rules.append((raw_map, target))
        elif target.isascii():
            if len(target) >= 2:
                ascii_terms.append(target)
        else:
            if len(target) >= 3:
                cjk_terms.append(target)

    # 先按长度降序，优先匹配更具体词条
    explicit_rules.sort(key=lambda pair: len(pair[0]), reverse=True)
    ascii_terms.sort(key=len, reverse=True)
    cjk_terms.sort(key=len, reverse=True)

    # spans: [(start, end, raw_slice, fixed)]
    occupied = [False] * len(text)
    replacements: list[tuple[int, int, str, str]] = []

    def _claim(start: int, end: int, raw_slice: str, fixed: str):
        if any(occupied[start:end]):
            return
        for idx in range(start, end):
            occupied[idx] = True
        replacements.append((start, end, raw_slice, fixed))

    # 1. 显式映射替换
    for raw_term, fixed_term in explicit_rules:
        pos = 0
        while True:
            idx = text.find(raw_term, pos)
            if idx < 0:
                break
            end = idx + len(raw_term)
            if _is_boundary_ok(text, idx, end, raw_term):
                _claim(idx, end, text[idx:end], fixed_term)
            pos = idx + 1

    # 2. ASCII 术语大小写规范化（如 tauri -> Tauri）
    for term in ascii_terms:
        pattern = re.compile(re.escape(term), re.IGNORECASE)
        for m in pattern.finditer(text):
            raw_slice = m.group(0)
            if raw_slice == term:
                # 已完全规范，占用位置防止被短规则干扰
                for idx in range(m.start(), m.end()):
                    occupied[idx] = True
                continue
            if _is_boundary_ok(text, m.start(), m.end(), raw_slice):
                _claim(m.start(), m.end(), raw_slice, term)

    # 3. 长度 >= 3 的中文/混合热词近形滑窗匹配（防误伤：仅容忍 1 字替换）
    punctuation_re = re.compile(r"[\s，。！？、；：,.!?;:\"'()（）【】《》]")
    for term in cjk_terms:
        n = len(term)
        # 原文已准确包含该词时，先标记占用
        pos = 0
        while True:
            hit = text.find(term, pos)
            if hit < 0:
                break
            for idx in range(hit, hit + n):
                occupied[idx] = True
            pos = hit + 1
        # 滑窗查 1 字偏差
        for start in range(0, len(text) - n + 1):
            end = start + n
            if any(occupied[start:end]):
                continue
            cand = text[start:end]
            if cand == term or punctuation_re.search(cand):
                continue
            diff = sum(1 for a, b in zip(cand, term) if a != b)
            if diff == 1:
                _claim(start, end, cand, term)

    if not replacements:
        return text, []

    replacements.sort(key=lambda item: item[0])
    out_parts: list[str] = []
    corrections: list[dict] = []
    cursor = 0
    for start, end, raw_slice, fixed in replacements:
        out_parts.append(text[cursor:start])
        out_parts.append(fixed)
        cursor = end
        corrections.append({
            "id": f"c_{uuid.uuid4().hex[:10]}",
            "uid": uid,
            "t": round(float(t), 2),
            "raw": raw_slice,
            "fixed": fixed,
            "source": source,
            "reverted": False,
            "syncedHotword": False,
        })
    out_parts.append(text[cursor:])
    return "".join(out_parts), corrections


def revert_correction(data: dict, correction_id: str, revert: bool = True) -> dict:
    """按 correction_id 切换纠偏还原态，并同步刷新相关节点文本。"""
    corrections = data.get("corrections") or []
    target = next((c for c in corrections if c.get("id") == correction_id), None)
    if target is None:
        raise RuntimeError("未找到对应的纠偏记录")

    want = bool(revert)
    if bool(target.get("reverted")) == want:
        return target

    src_text = target["fixed"] if want else target["raw"]
    dst_text = target["raw"] if want else target["fixed"]
    uid = target.get("uid")
    target["reverted"] = want

    for node in data.get("nodes") or []:
        cid_match = correction_id in (node.get("correctionIds") or [])
        utt_match = any(u.get("uid") == uid for u in (node.get("utterances") or []))
        if not (cid_match or utt_match):
            continue
        for utt in node.get("utterances") or []:
            if not uid or utt.get("uid") == uid:
                if isinstance(utt.get("text"), str) and src_text in utt["text"]:
                    utt["text"] = utt["text"].replace(src_text, dst_text)
        for field in ("title", "summary", "content", "conclusion"):
            if isinstance(node.get(field), str) and src_text in node[field]:
                node[field] = node[field].replace(src_text, dst_text)
        if isinstance(node.get("actionItems"), list):
            node["actionItems"] = [
                item.replace(src_text, dst_text) if isinstance(item, str) and src_text in item else item
                for item in node["actionItems"]
            ]
    return target


def update_correction(data: dict, correction_id: str, new_fixed: str) -> dict:
    """将纠偏词修改为用户指定的新词，并同步替换关联节点与句子中的文本。"""
    clean = str(new_fixed or "").strip()
    if not clean:
        raise RuntimeError("修正词不能为空")
    corrections = data.get("corrections") or []
    target = next((c for c in corrections if c.get("id") == correction_id), None)
    if target is None:
        raise RuntimeError("未找到对应的纠偏记录")

    old_text = target["raw"] if target.get("reverted") else target["fixed"]
    target["fixed"] = clean
    target["reverted"] = False
    target["source"] = "user"
    if not old_text or old_text == clean:
        return target

    uid = target.get("uid")
    for node in data.get("nodes") or []:
        cid_match = correction_id in (node.get("correctionIds") or [])
        utt_match = any(u.get("uid") == uid for u in (node.get("utterances") or []))
        if not (cid_match or utt_match):
            continue
        for utt in node.get("utterances") or []:
            if not uid or utt.get("uid") == uid:
                if isinstance(utt.get("text"), str) and old_text in utt["text"]:
                    utt["text"] = utt["text"].replace(old_text, clean)
        for field in ("title", "summary", "content", "conclusion"):
            if isinstance(node.get(field), str) and old_text in node[field]:
                node[field] = node[field].replace(old_text, clean)
        if isinstance(node.get("actionItems"), list):
            node["actionItems"] = [
                item.replace(old_text, clean) if isinstance(item, str) and old_text in item else item
                for item in node["actionItems"]
            ]
    return target


def sync_hotwords_to_templates(
    words: list[str],
    load_templates_fn,
    save_templates_fn,
    hotwords_file: Path | None = None,
) -> dict:
    """将纠偏词或新词去重写入当前激活热词模板，并同步旧 .hotwords.txt 备份。"""
    cleaned: list[str] = []
    for w in words or []:
        token = str(w or "").strip()
        if token and token not in cleaned:
            cleaned.append(token)
    if not cleaned:
        raise RuntimeError("没有可同步的热词")

    tpl_data = load_templates_fn()
    active_id = tpl_data.get("active")
    target_tpl = None
    for tpl in tpl_data.get("templates") or []:
        if tpl.get("id") == active_id:
            target_tpl = tpl
            break
    if target_tpl is None and tpl_data.get("templates"):
        target_tpl = tpl_data["templates"][0]
        tpl_data["active"] = target_tpl.get("id")
    if target_tpl is None:
        target_tpl = {"id": "default", "name": "默认", "words": []}
        tpl_data["templates"] = [target_tpl]
        tpl_data["active"] = "default"

    existing = list(target_tpl.get("words") or [])
    added: list[str] = []
    for w in cleaned:
        if w not in existing:
            existing.append(w)
            added.append(w)
    target_tpl["words"] = existing[:500]
    save_templates_fn(tpl_data)

    if hotwords_file is not None:
        try:
            hotwords_file.parent.mkdir(parents=True, exist_ok=True)
            hotwords_file.write_text("\n".join(target_tpl["words"]), encoding="utf-8")
        except OSError:
            pass

    return {"added": added, "words": list(target_tpl["words"])}


def _extract_fallback_keywords(text: str, limit: int = 4) -> list[str]:
    """当大模型未返回或解析失败时，提取简单关键词气泡。"""
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9_+-]{1,18}|[\u4e00-\u9fff]{2,6}", text or "")
    seen: list[str] = []
    stop = {"这个", "那个", "就是", "然后", "因为", "所以", "我们", "大家", "什么", "如果", "可以", "其实"}
    for tok in tokens:
        if tok in stop or tok in seen:
            continue
        seen.append(tok)
        if len(seen) >= limit:
            break
    return seen


def parse_gate_response(
    raw_reply: str,
    fallback_text: str = "",
    mode: str = DEFAULT_MODE,
) -> dict:
    """容错解析 HOLD / COMMIT / UPDATE 门控输出（支持 <think> 与 Markdown 代码块）。"""
    mode = normalize_mode(mode)
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", raw_reply or "", flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()

    parsed = None
    try:
        parsed = json.loads(cleaned)
    except Exception:
        m = re.search(r"\{[\s\S]*\}", cleaned)
        if m:
            try:
                parsed = json.loads(m.group(0))
            except Exception:
                parsed = None

    if not isinstance(parsed, dict):
        return {
            "decision": "HOLD",
            "keywords": _extract_fallback_keywords(fallback_text),
            "corrections": [],
        }

    decision = str(parsed.get("decision") or "HOLD").strip().upper()
    if decision not in ("HOLD", "COMMIT", "UPDATE"):
        decision = "HOLD"

    keywords = [str(k).strip()[:16] for k in (parsed.get("keywords") or []) if str(k).strip()][:5]
    raw_corrs = parsed.get("corrections") if isinstance(parsed.get("corrections"), list) else []
    corrections = []
    for item in raw_corrs:
        if isinstance(item, dict):
            rw = str(item.get("raw") or "").strip()
            fx = str(item.get("fixed") or "").strip()
            if rw and fx and rw != fx:
                corrections.append({"raw": rw, "fixed": fx})

    if decision == "HOLD":
        return {
            "decision": "HOLD",
            "keywords": keywords or _extract_fallback_keywords(fallback_text),
            "corrections": corrections,
        }

    title = str(parsed.get("title") or "").strip()[:28]
    tag = str(parsed.get("tag") or "").strip()[:12]
    conclusion = str(parsed.get("conclusion") or "").strip()[:220]
    raw_content = str(parsed.get("content") or "").strip()
    raw_summary = str(parsed.get("summary") or "").strip()
    content = (raw_content or raw_summary)[:600]
    summary = (raw_summary or raw_content or conclusion)[:320]

    raw_actions = parsed.get("actionItems") if isinstance(parsed.get("actionItems"), list) else []
    action_items = [str(a).strip()[:160] for a in raw_actions if str(a).strip()][:10]

    try:
        level = int(parsed.get("level") or 1)
    except (TypeError, ValueError):
        level = 1
    level = 1 if mode == "meeting" else max(1, min(3, level))

    parent_id = parsed.get("parentId")
    if isinstance(parent_id, str):
        parent_id = parent_id.strip() or None
    else:
        parent_id = None
    if level == 1 or mode == "meeting":
        parent_id = None

    target_node_id = str(parsed.get("targetNodeId") or "").strip() or None
    if decision == "UPDATE" and not target_node_id:
        decision = "COMMIT"

    if not title and decision == "COMMIT":
        title = (keywords[0] if keywords else ("会议议题" if mode == "meeting" else "阶段要点"))[:28]
    if not content and not conclusion:
        fallback_clip = (fallback_text or title)[:220]
        content = fallback_clip
        summary = fallback_clip[:220]
    elif not summary:
        summary = (conclusion or content)[:220]

    structure = parsed.get("structure")
    if not isinstance(structure, dict) or not structure.get("type"):
        structure = None

    out = {
        "decision": decision,
        "mode": mode,
        "title": title,
        "tag": tag,
        "level": level,
        "parentId": parent_id,
        "conclusion": conclusion,
        "content": content,
        "summary": summary,
        "actionItems": action_items,
        "structure": structure,
        "keywords": keywords,
        "corrections": corrections,
    }
    if decision == "UPDATE":
        out["targetNodeId"] = target_node_id
    return out


_SHARED_GUARDRAILS = (
    "- 先校验再落笔：字幕来自语音识别，遇到成语、专业术语或固定词组的同音误识时，结合上下文语境与常识主动修正，标题与正文一律写正确词，并把确信的纠偏写入 corrections。\n"
    "- 表达质感：用精炼准确的现代书面语，剥离口语废词与重复停顿，严禁照抄逐字稿；每张卡片大方用 **加粗** 标出 2~4 处关键概念、转折或结论短语。\n"
    "- 去 AI 味：避免使用「核心、启示、理论、定调、底层逻辑、方法论、洞见」等 AI 爱用套话；> 标注块直接写内容本身，不加「XX启示：/核心逻辑：」这类机械前缀。\n"
    "- 实体不串场：近期节点仅作脉络参考；人名、案例对象或执行人必须严格以「本批实时字幕」实际出现为准，本批未提及的人名绝不从前文节点带入。\n"
)


def _format_recent_nodes_desc(recent_nodes: list[dict], mode: str) -> str:
    if not recent_nodes:
        return "无（本段为开端）"
    lines: list[str] = []
    # 仅保留最近 2 条作轻量脉络参考，减少前文人名/细节向本批串场，同时省 Token
    for n in recent_nodes[-2:]:
        nid = n.get("id", "")
        lvl = n.get("level", 1)
        pid = n.get("parentId")
        title = n.get("title", "")
        if mode == "meeting":
            body = (n.get("content") or n.get("summary") or "").replace("\n", " ")[:120]
            conc = n.get("conclusion") or ""
            acts = n.get("actionItems") or []
            act_str = f"；待办：{' | '.join(acts)}" if acts else ""
            conc_str = f"结论：{conc}；" if conc else ""
            lines.append(f"- [{nid}] {title}｜{conc_str}{body}{act_str}")
        else:
            p_str = f", parentId={pid}" if pid else ""
            lines.append(f"- [{nid} L{lvl}{p_str}] {title}")
    return "\n".join(lines)


def _gate_messages_class(
    recent_nodes: list[dict],
    utterances: list[dict],
    pending_flags: list[dict],
    hotwords: list[str],
    force_commit: bool,
    class_style: str = DEFAULT_CLASS_STYLE,
) -> list[dict]:
    """模式 B：课堂思维链路（支持 assist 极简路标 / detailed 详细推演双风格，纯 HOLD/COMMIT 不覆盖旧卡）。"""
    style = normalize_class_style(class_style)
    lines = [f"[{u['t']:.1f}s] {u['text']}" for u in utterances]
    recent_desc = _format_recent_nodes_desc(recent_nodes, "class")
    flags_desc = "无"
    if pending_flags:
        flags_desc = "；".join(f"[{f['t']:.1f}s] {f['text']}" for f in pending_flags)
    hw_desc = "、".join(hotwords[:60]) if hotwords else "无"
    if style == CLASS_STYLE_DETAILED:
        force_hint = (
            "【强制收束】本批禁止输出 HOLD，必须输出 COMMIT，用精炼书面语提炼本段重点。"
            if force_commit
            else "默认优先输出 HOLD 继续攒完整论述；只有当本段已讲完「观点+解释/案例」完整闭环，或讲者明显转向下一个话题时，才输出 COMMIT。宁可多等，绝不切碎半截观点。"
        )
        system_prompt = (
            "角色：你是深度理解课程脉络的金牌助教，负责实时整理可复习的思维推演笔记。只输出合法 JSON，不附加解释。\n"
            "动作：\n"
            "1. 顺着课程逻辑链条（概念→原理→案例）纵向生长层级（最多 3 层：level 1 主论点 → 2/3 递进展开，挂对应 parentId）；只新增不改写旧卡。\n"
            "2. 宁等勿碎：语义未闭环时优先 HOLD 等待，不把一个完整观点拆成多张零碎小卡；闭环后输出约 90~180 字的精炼正文，并列要点可适度用 2~4 条「- 要点」排布。\n"
            "3. 用 **加粗** 突出关键定义与转折，直接陈述知识本身，拒绝流水账与「老师/讲者/学员」转述腔；仅在遇到特别精彩的例证、易踩坑提醒或真正点睛的一句话时，才偶尔另起一行用 > 标注块（克制使用，不必每张卡都放，也别完全不用）。\n"
            "4. 语气专业通透，带一点克制的 ENTP 式温和引导感与恰到好处的轻盈俏皮/微卖萌（像机灵又耐心的助教顺手帮你点破要害，但绝不喧宾夺主、不堆颜文字）；在真正值得延伸的节点，可自然融入一句简短思考（不单设板块，不强行每条都写）。\n"
            + _SHARED_GUARDRAILS
            + "JSON 二选一：\n"
            '1) {"decision":"HOLD","keywords":["关键词1","关键词2"],"corrections":[{"raw":"错词","fixed":"正词"}]}\n'
            '2) {"decision":"COMMIT","level":1,"parentId":null,"title":"简短书面标题","content":"结构清晰的书面正文(善用**加粗**，按需适度用-要点)","corrections":[]}\n'
            "corrections 仅填确信为同音误识且 raw 确实出现在本批字幕中的词（最多3条）。"
            + force_hint
        )
    else:
        force_hint = (
            "【强制收束】本批禁止输出 HOLD，必须输出 COMMIT，用极简一两句话点出本段核心路标。"
            if force_commit
            else "默认优先输出 HOLD 继续等待完整语义；只有当本段已形成明确的核心点或讲者转向下一个话题时，才输出 COMMIT。宁可多等，绝不切碎半截观点。"
        )
        system_prompt = (
            "角色：你是极简克制的听课路标助手。用户正在专心听课，你的输出绝不争夺注意力，只为让用户走神回来扫一眼就能立刻接上刚才讲了什么。只输出合法 JSON，不附加解释。\n"
            "动作：\n"
            "1. 顺着课程脉络纵向生长层级（最多 3 层：level 1 主话题 → 2/3 子要点，挂对应 parentId）；只新增不改写旧卡。\n"
            "2. 宁等勿碎、极简低打扰：语义未闭环时优先 HOLD；闭环后只提炼 1~2 句核心路标（约 25~60 字，严禁展开长段落），让人一眼看清「刚才讲了什么、核心结论是什么」。\n"
            "3. 标题极短醒目（6~14 字）；正文直接点出知识要点，仅对最关键的词做少量 **加粗**，拒绝流水账与「老师/讲者/学员」转述腔，不堆多条列表、不用 > 标注块、不写额外延伸评论或俏皮话。\n"
            + _SHARED_GUARDRAILS
            + "JSON 二选一：\n"
            '1) {"decision":"HOLD","keywords":["关键词1","关键词2"],"corrections":[{"raw":"错词","fixed":"正词"}]}\n'
            '2) {"decision":"COMMIT","level":1,"parentId":null,"title":"极短话题路标","content":"1~2句极简核心要点(25~60字，少量**加粗**)","corrections":[]}\n'
            "corrections 仅填确信为同音误识且 raw 确实出现在本批字幕中的词（最多3条）。"
            + force_hint
        )
    user_prompt = (
        f"近期节点：\n{recent_desc}\n"
        f"热词参考：{hw_desc}\n"
        f"待挂载标记：{flags_desc}\n"
        "本批实时字幕：\n" + "\n".join(lines)
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _gate_messages_meeting(
    recent_nodes: list[dict],
    utterances: list[dict],
    pending_flags: list[dict],
    hotwords: list[str],
    force_commit: bool,
) -> list[dict]:
    """模式 A：实时会议纪要（资深项目制片人 · 零废话决策与行动清单，遇推翻改口可 UPDATE）。"""
    lines = [f"[{u['t']:.1f}s] {u['text']}" for u in utterances]
    recent_desc = _format_recent_nodes_desc(recent_nodes, "meeting")
    flags_desc = "无"
    if pending_flags:
        flags_desc = "；".join(f"[{f['t']:.1f}s] {f['text']}" for f in pending_flags)
    hw_desc = "、".join(hotwords[:60]) if hotwords else "无"
    force_hint = (
        "【强制收束】本批禁止输出 HOLD，必须输出 COMMIT 或 UPDATE，提炼零废话的议题结论与待办。"
        if force_commit
        else "默认优先输出 HOLD 继续收敛讨论；只有当本议题已形成明确阶段结论/待办，或明显切入下一个议题时，才输出 COMMIT；仅当同一议题结论被推翻或明确改口时输出 UPDATE。"
    )
    system_prompt = (
        "角色：你是结果导向的资深项目制片人，负责实时输出零废话的决策与行动清单。只输出合法 JSON，不附加解释。\n"
        "动作：\n"
        "1. 过滤寒暄与冗余背景，横向提炼明确共识（conclusion，无定论可留空）、关键权衡与待决分歧（content，70~140 字扁平克制）及明确待办（actionItems）。\n"
        "2. 待办项必须绑定具体执行人与时间节点，格式为「执行人：具体事项（截止时间）」；缺执行人或时间在句末轻标「⚠️待确认」；无待办填 []。\n"
        "3. 仅当同一议题发生观点推翻或明确改口时，才输出 UPDATE（填 targetNodeId）覆盖更新为最新结论；正常推进新议题一律 COMMIT。\n"
        + _SHARED_GUARDRAILS
        + "JSON 三选一：\n"
        '1) {"decision":"HOLD","keywords":["议题词1","议题词2"],"corrections":[{"raw":"错词","fixed":"正词"}]}\n'
        '2) {"decision":"COMMIT","title":"议题标题","conclusion":"明确共识或定论","content":"关键权衡与待决分歧","actionItems":[],"corrections":[]}\n'
        '3) {"decision":"UPDATE","targetNodeId":"n1","title":"议题标题","conclusion":"推翻/改口后的最新结论","content":"更新后的权衡说明","actionItems":[],"corrections":[]}\n'
        "corrections 仅填确信为同音误识且 raw 确实出现在本批字幕中的词（最多3条）。"
        + force_hint
    )
    user_prompt = (
        f"近期议题：\n{recent_desc}\n"
        f"热词参考：{hw_desc}\n"
        f"待挂载标记：{flags_desc}\n"
        "本批实时字幕：\n" + "\n".join(lines)
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _gate_messages(
    prev_or_recent: dict | list[dict] | None,
    utterances: list[dict],
    pending_flags: list[dict],
    hotwords: list[str],
    force_commit: bool,
    mode: str = DEFAULT_MODE,
    class_style: str = DEFAULT_CLASS_STYLE,
) -> list[dict]:
    """按双模式分流构建门控提示词（兼容单 prev_node 或 recent_nodes 列表）。"""
    if isinstance(prev_or_recent, list):
        recent = [n for n in prev_or_recent if isinstance(n, dict)]
    elif isinstance(prev_or_recent, dict):
        recent = [prev_or_recent]
    else:
        recent = []
    if normalize_mode(mode) == "meeting":
        return _gate_messages_meeting(recent, utterances, pending_flags, hotwords, force_commit)
    return _gate_messages_class(
        recent, utterances, pending_flags, hotwords, force_commit, class_style=class_style
    )


class ThoughtChainRuntime:
    """单场录音的实时思维链 / 会议纪要运行时（线程安全，不阻塞 ASR 线程）。"""

    def __init__(
        self,
        session_id: str,
        session_dir: Path,
        chat_fn,
        hotwords_fn=None,
        emit_fn=None,
        cfg_fn=None,
        mode: str = DEFAULT_MODE,
        class_style_fn=None,
    ):
        self.session_id = session_id
        self.session_dir = Path(session_dir)
        self._chat_fn = chat_fn
        self._hotwords_fn = hotwords_fn or (lambda: [])
        self._emit_fn = emit_fn or (lambda **kw: None)
        self._cfg_fn = cfg_fn or (lambda: {})
        self._class_style_fn = class_style_fn or (lambda: DEFAULT_CLASS_STYLE)

        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._passive: deque[dict] = deque(maxlen=200)
        self._buf: list[dict] = []
        self._last_buf_wall = 0.0
        self._last_valid_speech_wall = 0.0
        self._last_seg_wall = 0.0
        self._last_eval_wall = 0.0
        self._last_eval_chars = 0
        self._last_eval_utt_count = 0
        self._consecutive_errors = 0
        self._error_backoff_until = 0.0
        self._recent_raw_texts: deque[str] = deque(maxlen=6)
        self._hallucination_streak = 0
        self._resting = False
        self._rest_reason = ""
        self._recording_paused = False
        self._node_seq = 0
        self._stop_requested = False
        self._worker: threading.Thread | None = None
        self._in_flight = False

        existing = read_thought_chain(self.session_dir)
        if existing is not None:
            self.data = existing
            self.data["active"] = False
            if mode and not existing.get("mode"):
                self.data["mode"] = normalize_mode(mode)
            self._node_seq = len(self.data.get("nodes") or [])
        else:
            self.data = empty_chain_state(mode=mode)

    def _persist_locked(self):
        write_thought_chain(self.session_dir, self.data)

    def _emit(self, event_type: str, **payload):
        try:
            self._emit_fn(type=event_type, id=self.session_id, **payload)
        except Exception:
            pass

    def snapshot(self) -> dict:
        with self._lock:
            return copy.deepcopy(self.data)

    def is_active(self) -> bool:
        with self._lock:
            return bool(self.data.get("active"))

    def has_content(self) -> bool:
        with self._lock:
            return bool(
                self.data.get("active")
                or self.data.get("nodes")
                or self.data.get("pendingFlags")
                or self.data.get("corrections")
                or self._buf
            )

    def get_mode(self) -> str:
        with self._lock:
            return normalize_mode(self.data.get("mode"))

    def set_mode(self, mode: str) -> dict:
        """在课/会中无缝切换纪要模式，不丢失已有节点与未提交缓冲。"""
        target = normalize_mode(mode)
        changed = False
        with self._lock:
            if self.data.get("mode") != target:
                self.data["mode"] = target
                # 切模式后允许当前缓冲用新管线重新评估
                self._last_eval_chars = 0
                self._last_eval_utt_count = 0
                self._last_eval_wall = 0.0
                if self.has_content() or (self.session_dir / THOUGHT_CHAIN_FILE).is_file():
                    self._persist_locked()
                changed = True
                self._cond.notify_all()
            snap = copy.deepcopy(self.data)
        if changed:
            self._emit("chain_mode", mode=target)
        return snap

    def _enter_rest_locked(self, reason: str) -> bool:
        if self._resting and self._rest_reason == reason:
            return False
        self._resting = True
        self._rest_reason = reason
        self._sync_buffer_meta_locked(state="resting")
        if self.data.get("active"):
            try:
                self._persist_locked()
            except Exception:
                pass
        return True

    def _leave_rest_locked(self) -> bool:
        if not self._resting:
            return False
        self._resting = False
        self._rest_reason = ""
        self._sync_buffer_meta_locked(state="hold" if self._buf else "idle")
        if self.data.get("active"):
            try:
                self._persist_locked()
            except Exception:
                pass
        return True

    def set_recording_paused(self, paused: bool) -> dict | None:
        """同步录音暂停/恢复状态：暂停时进入休息中并停止模型接收，恢复时唤醒。"""
        want = bool(paused)
        emit_rest = None
        with self._lock:
            self._recording_paused = want
            if not self.data.get("active"):
                return None
            if want:
                if self._enter_rest_locked("paused"):
                    emit_rest = (True, "paused", copy.deepcopy(self.data["buffer"]))
            else:
                self._last_valid_speech_wall = time.monotonic()
                self._hallucination_streak = 0
                if self._leave_rest_locked():
                    emit_rest = (False, "", copy.deepcopy(self.data["buffer"]))
            self._cond.notify_all()
        if emit_rest is not None:
            self._emit("chain_rest", resting=emit_rest[0], reason=emit_rest[1], buffer=emit_rest[2])
            return {"resting": emit_rest[0], "reason": emit_rest[1], "buffer": emit_rest[2]}
        return None

    def push_passive(self, uid: str, t: float, d: float, text: str):
        """未开启思维链时只缓存近期句子，绝不触发 LLM 或写盘。"""
        clean = (text or "").strip()
        if not clean:
            return
        with self._lock:
            if is_hallucination_text(clean, list(self._recent_raw_texts)):
                self._recent_raw_texts.append(clean)
                return
            self._recent_raw_texts.append(clean)
            self._passive.append({
                "uid": uid,
                "t": round(float(t), 2),
                "d": round(float(d), 2),
                "text": clean,
                "rawText": clean,
            })

    def start(self, backfill_secs: float = 60.0, mode: str | None = None) -> dict:
        """显式启动实时思维链（可回填最近 N 秒被动缓存的实时句，并指定模式）。"""
        with self._lock:
            if mode is not None:
                self.data["mode"] = normalize_mode(mode)
            if self.data.get("active"):
                return copy.deepcopy(self.data)
            self._stop_requested = False
            self.data["active"] = True
            self.data["lastError"] = ""
            self._consecutive_errors = 0
            self._error_backoff_until = 0.0
            self._hallucination_streak = 0
            self._last_eval_wall = 0.0
            self._last_eval_chars = 0
            self._last_eval_utt_count = 0
            now = time.monotonic()
            self._last_valid_speech_wall = now
            self._last_seg_wall = now
            self._resting = bool(self._recording_paused)
            self._rest_reason = "paused" if self._recording_paused else ""

            if backfill_secs and self._passive:
                latest_t = self._passive[-1]["t"]
                cutoff = latest_t - float(backfill_secs)
                hotwords = list(self._hotwords_fn() or [])
                seen_uids = {u.get("uid") for u in self._buf}
                for item in self._passive:
                    if item["t"] >= cutoff and item["uid"] not in seen_uids:
                        fixed, corrs = apply_hotword_corrections(
                            item["text"], hotwords, item["uid"], item["t"]
                        )
                        if corrs:
                            self.data["corrections"].extend(corrs)
                        self._buf.append({
                            "uid": item["uid"],
                            "t": item["t"],
                            "d": item["d"],
                            "text": fixed,
                            "rawText": item["rawText"],
                        })
                        seen_uids.add(item["uid"])
                if self._buf:
                    self._last_buf_wall = now
                    self._sync_buffer_meta_locked(state="resting" if self._resting else "hold")
            elif self._resting:
                self._sync_buffer_meta_locked(state="resting")

            self._persist_locked()
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._worker_loop, daemon=True)
                self._worker.start()
            snap = copy.deepcopy(self.data)
            self._cond.notify_all()
        self._emit("chain_status", active=True, mode=snap["mode"], nodeCount=len(snap["nodes"]))
        return snap

    def _sync_buffer_meta_locked(self, state: str, keywords: list[str] | None = None):
        resting = self._resting or state == "resting"
        if not self._buf:
            self.data["buffer"] = {
                "state": "resting" if resting else "idle",
                "resting": resting,
                "restReason": self._rest_reason if resting else "",
                "keywords": [],
                "tStart": None,
                "tEnd": None,
                "utteranceCount": 0,
            }
            return
        self.data["buffer"] = {
            "state": "resting" if resting else state,
            "resting": resting,
            "restReason": self._rest_reason if resting else "",
            "keywords": list(keywords if keywords is not None else (self.data["buffer"].get("keywords") or [])),
            "tStart": self._buf[0]["t"],
            "tEnd": round(self._buf[-1]["t"] + self._buf[-1].get("d", 0.0), 2),
            "utteranceCount": len(self._buf),
        }

    def push_utterance(self, uid: str, t: float, d: float, text: str) -> tuple[str, list[dict]]:
        """接入实时句：未激活仅被动缓存；激活时过滤静音幻觉、热词纠偏并进入微批队列。"""
        clean = (text or "").strip()
        if not clean:
            return text, []
        emit_rest = None
        with self._lock:
            if not self.data.get("active"):
                self.push_passive(uid, t, d, clean)
                return clean, []

            if is_hallucination_text(clean, list(self._recent_raw_texts)):
                self._recent_raw_texts.append(clean)
                self._hallucination_streak += 1
                if self._hallucination_streak >= 2 and self._enter_rest_locked("hallucination"):
                    emit_rest = (True, "hallucination", copy.deepcopy(self.data["buffer"]))
                fixed, corrs = clean, []
            else:
                self._recent_raw_texts.append(clean)
                self._hallucination_streak = 0
                now = time.monotonic()
                self._last_valid_speech_wall = now
                self._last_seg_wall = now
                if self._resting and not self._recording_paused:
                    if self._leave_rest_locked():
                        emit_rest = (False, "", copy.deepcopy(self.data["buffer"]))
                hotwords = list(self._hotwords_fn() or [])
                fixed, corrs = apply_hotword_corrections(clean, hotwords, uid, t)
                if corrs:
                    self.data["corrections"].extend(corrs)
                self._buf.append({
                    "uid": uid,
                    "t": round(float(t), 2),
                    "d": round(float(d), 2),
                    "text": fixed,
                    "rawText": clean,
                })
                self._last_buf_wall = now
                self._sync_buffer_meta_locked(state="resting" if self._resting else "hold")
                self._cond.notify_all()

        if emit_rest is not None:
            self._emit("chain_rest", resting=emit_rest[0], reason=emit_rest[1], buffer=emit_rest[2])
        return fixed, corrs

    def notify_speech_activity(self, text: str, t: float | None = None, d: float = 3.0) -> bool:
        """接收流式转写块（chunk）心跳：只要仍在持续出字就保持唤醒；若 VAD 长时间未断句（>=10s），顺带补入缓冲防延迟。"""
        clean = (text or "").strip()
        if not clean:
            return False
        emit_rest = None
        woke_or_fed = False
        with self._lock:
            if not self.data.get("active") or self._recording_paused:
                return False
            if is_hallucination_text(clean, list(self._recent_raw_texts)):
                return False
            now = time.monotonic()
            self._hallucination_streak = 0
            self._last_valid_speech_wall = now
            woke_or_fed = True
            if self._resting and self._leave_rest_locked():
                emit_rest = (False, "", copy.deepcopy(self.data["buffer"]))
            # 若 VAD 超过 10 秒未切出正式句，说明连续无气口或人声偏轻，直接把流式块补入缓冲避免纪要滞后
            if self._last_seg_wall > 0 and (now - self._last_seg_wall) >= 10.0:
                last_txt = self._buf[-1]["rawText"] if self._buf else ""
                if clean != last_txt:
                    uid = f"ck_{uuid.uuid4().hex[:8]}"
                    ts = round(float(t if t is not None else (self._buf[-1]["t"] + self._buf[-1].get("d", 0.0) if self._buf else 0.0)), 2)
                    hotwords = list(self._hotwords_fn() or [])
                    fixed, corrs = apply_hotword_corrections(clean, hotwords, uid, ts)
                    if corrs:
                        self.data["corrections"].extend(corrs)
                    self._recent_raw_texts.append(clean)
                    self._buf.append({
                        "uid": uid,
                        "t": ts,
                        "d": round(float(d), 2),
                        "text": fixed,
                        "rawText": clean,
                    })
                    self._last_buf_wall = now
                    self._sync_buffer_meta_locked(state="hold")
            self._cond.notify_all()
        if emit_rest is not None:
            self._emit("chain_rest", resting=emit_rest[0], reason=emit_rest[1], buffer=emit_rest[2])
        return woke_or_fed

    def _should_evaluate_locked(self, flush: bool = False) -> tuple[bool, bool]:
        """判断当前缓冲是否达到门控评估条件，返回 (should_run, force_commit)。

        内置防空转与成本门控：
        - 休眠/暂停或异常退避期间不调用模型；
        - 返回 HOLD 后，若没有足够新增文本且未过冷却时间，绝不重复请求相同缓冲。
        """
        if not self._buf:
            return False, False
        if flush:
            return True, True
        if self._resting or self._recording_paused:
            return False, False
        now = time.monotonic()
        if self._error_backoff_until and now < self._error_backoff_until:
            return False, False

        total_chars = sum(len(u["text"]) for u in self._buf)
        t0 = self._buf[0]["t"]
        t1 = self._buf[-1]["t"] + self._buf[-1].get("d", 0.0)
        elapsed = max(0.0, t1 - t0)
        force = total_chars >= MAX_HOLD_CHARS or elapsed >= MAX_HOLD_SECS

        has_evaluated = self._last_eval_chars > 0 or self._last_eval_utt_count > 0
        if has_evaluated:
            new_chars = total_chars - self._last_eval_chars
            since_eval = now - self._last_eval_wall
            if not force:
                # 严禁对相同缓冲重复调用；HOLD 后必须累积足够新内容并过冷却期
                if new_chars <= 0:
                    return False, False
                if since_eval < HOLD_COOLDOWN_SECS or new_chars < HOLD_MIN_NEW_CHARS:
                    return False, False
            elif new_chars <= 0 and since_eval < HOLD_COOLDOWN_SECS:
                return False, False

        if force:
            return True, True
        if total_chars >= MIN_EVAL_CHARS and elapsed >= MIN_EVAL_SECS:
            return True, False
        if len(self._buf) >= 10 and total_chars >= 120:
            return True, False
        if len(self._buf) >= 2:
            gap = self._buf[-1]["t"] - (self._buf[-2]["t"] + self._buf[-2].get("d", 0.0))
            if gap >= 8.0 and total_chars >= 80:
                return True, False
        if not has_evaluated and self._last_buf_wall and (now - self._last_buf_wall) >= 8.0 and total_chars >= 80:
            return True, False
        return False, False

    def flush_once(self, force_commit: bool = False) -> dict | None:
        """执行单轮 HOLD / COMMIT / UPDATE 门控评估（测试和停录收尾也可直接调用）。"""
        with self._lock:
            if not self._buf or self._in_flight:
                return None
            self._in_flight = True
            batch = copy.deepcopy(self._buf)
            mode = normalize_mode(self.data.get("mode"))
            recent_nodes = copy.deepcopy(self.data["nodes"][-3:]) if self.data["nodes"] else []
            pending_flags = copy.deepcopy(self.data["pendingFlags"])
            hotwords = list(self._hotwords_fn() or [])
            cfg = dict(self._cfg_fn() or {})
            class_style = normalize_class_style(self._class_style_fn())

        fallback_text = " ".join(u["text"] for u in batch)
        t0 = batch[0]["t"]
        t1 = round(batch[-1]["t"] + batch[-1].get("d", 0.0), 2)
        elapsed = max(0.0, t1 - t0)
        total_chars = sum(len(u["text"]) for u in batch)
        must_commit = force_commit or total_chars >= MAX_HOLD_CHARS or elapsed >= MAX_HOLD_SECS

        error_msg = ""
        parsed = None
        try:
            msgs = _gate_messages(
                recent_nodes, batch, pending_flags, hotwords, must_commit,
                mode=mode, class_style=class_style,
            )
            reply = self._chat_fn(cfg, msgs)
            parsed = parse_gate_response(reply, fallback_text=fallback_text, mode=mode)
        except Exception as exc:
            error_msg = str(exc)[:160]
            if force_commit:
                parsed = {
                    "decision": "COMMIT",
                    "mode": mode,
                    "title": (_extract_fallback_keywords(fallback_text, 1) or ["阶段记录"])[0][:28],
                    "tag": "",
                    "level": 1,
                    "parentId": None,
                    "conclusion": "",
                    "content": fallback_text[:220],
                    "summary": fallback_text[:220],
                    "actionItems": [],
                    "structure": None,
                    "keywords": _extract_fallback_keywords(fallback_text),
                    "corrections": [],
                }
            else:
                parsed = {
                    "decision": "HOLD",
                    "keywords": _extract_fallback_keywords(fallback_text),
                    "corrections": [],
                }

        if force_commit and parsed["decision"] == "HOLD":
            kws = parsed.get("keywords") or _extract_fallback_keywords(fallback_text)
            parsed = {
                "decision": "COMMIT",
                "mode": mode,
                "title": (kws[0] if kws else "阶段记录")[:28],
                "tag": "",
                "level": 1,
                "parentId": None,
                "conclusion": "",
                "content": fallback_text[:220],
                "summary": fallback_text[:220],
                "actionItems": [],
                "structure": None,
                "keywords": kws,
                "corrections": parsed.get("corrections") or [],
            }

        event_payload = None
        now_wall = time.monotonic()
        with self._lock:
            try:
                self.data["lastError"] = error_msg
                if error_msg:
                    self._consecutive_errors += 1
                    b_idx = min(self._consecutive_errors - 1, len(ERROR_BACKOFF_SCHEDULE) - 1)
                    self._error_backoff_until = now_wall + ERROR_BACKOFF_SCHEDULE[b_idx]
                else:
                    self._consecutive_errors = 0
                    self._error_backoff_until = 0.0

                # 校验 LLM 提出的纠偏词确实出现在本批句中
                batch_uids = {u["uid"] for u in batch}
                llm_cids: list[str] = []
                for corr in parsed.get("corrections") or []:
                    raw_w, fixed_w = corr["raw"], corr["fixed"]
                    for u in self._buf:
                        if u["uid"] not in batch_uids:
                            continue
                        if raw_w in u["text"]:
                            u["text"] = u["text"].replace(raw_w, fixed_w)
                            cid = f"c_{uuid.uuid4().hex[:10]}"
                            self.data["corrections"].append({
                                "id": cid,
                                "uid": u["uid"],
                                "t": u["t"],
                                "raw": raw_w,
                                "fixed": fixed_w,
                                "source": "llm",
                                "reverted": False,
                                "syncedHotword": False,
                            })
                            llm_cids.append(cid)
                            break

                if parsed["decision"] == "HOLD":
                    self._last_eval_wall = now_wall
                    # 仅在正常返回 HOLD 时锁住已评估字数；若是网络/接口报错，退避后允许重试该批内容
                    if not error_msg:
                        self._last_eval_chars = total_chars
                        self._last_eval_utt_count = len(batch)
                    self._sync_buffer_meta_locked(state="resting" if self._resting else "hold", keywords=parsed.get("keywords") or [])
                    self._persist_locked()
                    event_payload = ("chain_hold", {"buffer": copy.deepcopy(self.data["buffer"])})
                else:
                    # 收集落入本批次或热词阶段产生的纠偏 ID
                    batch_cids = [
                        c["id"]
                        for c in self.data["corrections"]
                        if c.get("uid") in batch_uids
                    ]
                    for cid in llm_cids:
                        if cid not in batch_cids:
                            batch_cids.append(cid)

                    attached_flags: list[dict] = []
                    remaining_flags: list[dict] = []
                    for fl in self.data["pendingFlags"]:
                        if force_commit or float(fl.get("t", 0)) <= t1 + 2.0:
                            attached_flags.append(fl)
                        else:
                            remaining_flags.append(fl)
                    self.data["pendingFlags"] = remaining_flags

                    committed_utts = [u for u in self._buf if u["uid"] in batch_uids]
                    # 保留未包含在 batch 中的后续新句
                    self._buf = [u for u in self._buf if u["uid"] not in batch_uids]
                    self._last_eval_wall = 0.0
                    self._last_eval_chars = 0
                    self._last_eval_utt_count = 0

                    # UPDATE：寻找目标已有节点并无缝合并润色
                    target_node = None
                    if parsed["decision"] == "UPDATE" and parsed.get("targetNodeId"):
                        tid = parsed["targetNodeId"]
                        target_node = next((n for n in reversed(self.data["nodes"]) if n.get("id") == tid), None)

                    if target_node is not None:
                        if parsed.get("title"):
                            target_node["title"] = parsed["title"]
                        if parsed.get("conclusion") is not None and mode == "meeting":
                            target_node["conclusion"] = parsed["conclusion"]
                        if parsed.get("content"):
                            target_node["content"] = parsed["content"]
                            target_node["summary"] = parsed.get("summary") or parsed["content"][:320]
                        if mode == "meeting" and isinstance(parsed.get("actionItems"), list):
                            target_node["actionItems"] = list(parsed["actionItems"])
                        target_node["tEnd"] = max(float(target_node.get("tEnd") or t1), t1)
                        target_node["alignedTEnd"] = max(float(target_node.get("alignedTEnd") or t1), t1)
                        target_node["unread"] = True
                        target_node["updatedAt"] = round(time.time(), 2)
                        if attached_flags:
                            target_node.setdefault("flags", []).extend(attached_flags)
                        existing_cids = target_node.setdefault("correctionIds", [])
                        for cid in batch_cids:
                            if cid not in existing_cids:
                                existing_cids.append(cid)
                        target_node.setdefault("utterances", []).extend(copy.deepcopy(committed_utts))
                        self._sync_buffer_meta_locked(state="hold" if self._buf else "idle", keywords=[])
                        self._persist_locked()
                        event_payload = (
                            "chain_update",
                            {
                                "node": copy.deepcopy(target_node),
                                "pendingFlags": copy.deepcopy(self.data["pendingFlags"]),
                            },
                        )
                    else:
                        self._node_seq += 1
                        node_id = f"n{self._node_seq}"
                        # 课堂模式校验 parentId 存在且层级不超过 3 层
                        level = 1 if mode == "meeting" else max(1, min(3, int(parsed.get("level") or 1)))
                        parent_id = parsed.get("parentId") if mode == "class" and level > 1 else None
                        if parent_id:
                            p_node = next((n for n in reversed(self.data["nodes"]) if n.get("id") == parent_id), None)
                            if p_node is None:
                                parent_id = None
                                level = 1
                            else:
                                level = min(3, max(2, int(p_node.get("level") or 1) + 1))

                        node = {
                            "id": node_id,
                            "mode": mode,
                            "level": level,
                            "parentId": parent_id,
                            "tStart": t0,
                            "tEnd": max(t0, t1),
                            "alignedTStart": t0,
                            "alignedTEnd": max(t0, t1),
                            "alignedSegRange": None,
                            "title": parsed["title"],
                            "tag": parsed.get("tag", ""),
                            "conclusion": parsed.get("conclusion", "") if mode == "meeting" else "",
                            "content": parsed.get("content") or parsed.get("summary") or "",
                            "summary": parsed.get("summary") or parsed.get("content") or "",
                            "actionItems": list(parsed.get("actionItems") or []) if mode == "meeting" else [],
                            "structure": parsed.get("structure"),
                            "starred": False,
                            "confused": False,
                            "unread": True,
                            "flags": attached_flags,
                            "correctionIds": batch_cids,
                            "utterances": copy.deepcopy(committed_utts),
                        }
                        self.data["nodes"].append(node)
                        self._sync_buffer_meta_locked(state="hold" if self._buf else "idle", keywords=[])
                        self._persist_locked()
                        event_payload = (
                            "chain_commit",
                            {
                                "node": copy.deepcopy(node),
                                "pendingFlags": copy.deepcopy(self.data["pendingFlags"]),
                            },
                        )
            finally:
                self._in_flight = False

        if event_payload:
            self._emit(event_payload[0], **event_payload[1])
            return event_payload[1]
        return None

    def _worker_loop(self):
        while True:
            emit_rest = None
            with self._lock:
                if self._stop_requested:
                    return
                should_run, force = self._should_evaluate_locked(flush=False)
                if not should_run:
                    # 静音 / 无新有效文本超过 IDLE_REST_SECS 自动进入休息中，暂停模型接收
                    now = time.monotonic()
                    if (
                        self.data.get("active")
                        and not self._resting
                        and not self._recording_paused
                        and self._last_valid_speech_wall > 0
                        and (now - self._last_valid_speech_wall) >= IDLE_REST_SECS
                    ):
                        if self._enter_rest_locked("silence"):
                            emit_rest = (True, "silence", copy.deepcopy(self.data["buffer"]))
                    if emit_rest is None:
                        self._cond.wait(timeout=1.0)
                        continue
            if emit_rest is not None:
                self._emit("chain_rest", resting=emit_rest[0], reason=emit_rest[1], buffer=emit_rest[2])
                continue
            try:
                self.flush_once(force_commit=force)
            except Exception as exc:
                with self._lock:
                    self.data["lastError"] = str(exc)[:160]
                    self._consecutive_errors += 1
                    b_idx = min(self._consecutive_errors - 1, len(ERROR_BACKOFF_SCHEDULE) - 1)
                    self._error_backoff_until = time.monotonic() + ERROR_BACKOFF_SCHEDULE[b_idx]

    def add_flag(self, text: str, t: float | None = None) -> dict:
        """添加灵感插旗：严格只存于思维链内部，不碰 session['notes']。"""
        clean = (text or "").strip()
        if not clean:
            raise RuntimeError("插旗内容不能为空")
        with self._lock:
            now_t = round(float(t if t is not None else (
                (self._buf[-1]["t"] if self._buf else (
                    self.data["nodes"][-1]["tEnd"] if self.data["nodes"] else 0.0
                ))
            )), 2)
            flag = {
                "id": f"f_{uuid.uuid4().hex[:10]}",
                "t": now_t,
                "alignedT": now_t,
                "text": clean,
            }
            attached_node_id = None
            if self._buf or self.data["buffer"].get("state") == "hold":
                self.data["pendingFlags"].append(flag)
            elif self.data["nodes"]:
                target_node = None
                for node in reversed(self.data["nodes"]):
                    if node["tStart"] - 1.0 <= now_t <= node["tEnd"] + 20.0:
                        target_node = node
                        break
                if target_node is not None:
                    target_node.setdefault("flags", []).append(flag)
                    attached_node_id = target_node["id"]
                else:
                    self.data["pendingFlags"].append(flag)
            else:
                self.data["pendingFlags"].append(flag)

            self._persist_locked()
            res = {
                "flag": copy.deepcopy(flag),
                "attachedNodeId": attached_node_id,
                "pendingFlags": copy.deepcopy(self.data["pendingFlags"]),
            }
        self._emit("chain_flag", **res)
        return res

    def mark_node(
        self,
        node_id: str | None = None,
        starred=None,
        confused=None,
        unread=None,
        mark_all_read: bool = False,
    ) -> dict:
        with self._lock:
            if mark_all_read:
                for node in self.data.get("nodes") or []:
                    node["unread"] = False
                self._persist_locked()
                return {"ok": True, "nodes": copy.deepcopy(self.data["nodes"])}

            target = next((n for n in (self.data.get("nodes") or []) if n.get("id") == node_id), None)
            if target is None:
                raise RuntimeError("未找到目标思维链节点")
            if starred is not None:
                target["starred"] = bool(starred)
            if confused is not None:
                target["confused"] = bool(confused)
            if unread is not None:
                target["unread"] = bool(unread)
            self._persist_locked()
            return {"ok": True, "node": copy.deepcopy(target)}

    def stop(self, flush: bool = True) -> dict:
        """停止实时思维链，可选强制收尾剩余缓冲并落盘。"""
        with self._lock:
            self._stop_requested = True
            self._cond.notify_all()
        worker = self._worker
        if worker and worker.is_alive() and threading.current_thread() is not worker:
            worker.join(timeout=15)

        if flush:
            while True:
                with self._lock:
                    has_buf = bool(self._buf)
                    in_flight = self._in_flight
                if not has_buf:
                    break
                if in_flight:
                    time.sleep(0.05)
                    continue
                self.flush_once(force_commit=True)

        with self._lock:
            # 若仍有孤立 pendingFlags 且已有节点，收归最后一个节点避免丢失
            if self.data["pendingFlags"] and self.data["nodes"]:
                self.data["nodes"][-1].setdefault("flags", []).extend(self.data["pendingFlags"])
                self.data["pendingFlags"] = []
            self.data["active"] = False
            self._resting = False
            self._rest_reason = ""
            self._sync_buffer_meta_locked(state="idle", keywords=[])
            if self.has_content() or (self.session_dir / THOUGHT_CHAIN_FILE).is_file():
                self._persist_locked()
            snap = copy.deepcopy(self.data)
        self._emit("chain_status", active=False, nodeCount=len(snap["nodes"]))
        return snap


def _fallback_three_level_outline(nodes: list[dict]) -> tuple[str, list[dict]]:
    """无云端模型或节点较少时的确定性三层大纲兜底。"""
    if not nodes:
        return "", []
    first_title = nodes[0].get("title") or "本节内容"
    session_summary = f"围绕「{first_title}」等 {len(nodes)} 个核心节点展开。"

    chunk_size = max(1, (len(nodes) + 3) // 4) if len(nodes) > 4 else len(nodes)
    modules: list[dict] = []
    for idx in range(0, len(nodes), chunk_size):
        group = nodes[idx:idx + chunk_size]
        m_idx = len(modules) + 1
        children = []
        for n in group:
            children.append({
                "id": f"s_{n['id']}",
                "level": 2,
                "title": n.get("title") or "要点",
                "nodeIds": [n["id"]],
            })
        modules.append({
            "id": f"m{m_idx}",
            "level": 1,
            "title": group[0].get("title") or f"阶段 {m_idx}",
            "nodeIds": [n["id"] for n in group],
            "children": children,
        })
    return session_summary, modules


def build_three_level_outline(data: dict, chat_fn=None, cfg: dict | None = None) -> dict:
    """将扁平思维链节点归拢为全课一句话总纲 + 3~5 个顶层模块的三层骨架。"""
    nodes = data.get("nodes") or []
    if not nodes:
        data["sessionSummary"] = ""
        data["outline"] = []
        return data

    if chat_fn is None or len(nodes) < 3:
        summary, outline = _fallback_three_level_outline(nodes)
        data["sessionSummary"] = summary
        data["outline"] = outline
        return data

    mode = normalize_mode(data.get("mode"))
    catalog = [
        {
            "id": n["id"],
            "title": n.get("title", ""),
            "conclusion": n.get("conclusion", ""),
            "summary": (n.get("content") or n.get("summary") or "")[:180],
        }
        for n in nodes
    ]
    role_desc = (
        "你是会议纪要大纲整理器。根据议题节点列表，输出严格 JSON，将全部议题归拢为 3 到 5 个核心板块：\n"
        if mode == "meeting"
        else "你是课程知识大纲整理器。根据思维链节点列表，输出严格 JSON，将全部节点归拢为 3 到 5 个核心阶段：\n"
    )
    msgs = [
        {
            "role": "system",
            "content": (
                role_desc
                + '{"sessionSummary":"一句话总纲(<=40字)",'
                '"modules":[{"title":"核心阶段标题","children":[{"title":"分论点标题","nodeIds":["n1","n2"]}]}]}\n'
                "规则：每个已提供的节点 id 必须且只能出现一次，禁止编造新 id。"
            ),
        },
        {"role": "user", "content": json.dumps(catalog, ensure_ascii=False)},
    ]
    try:
        raw = chat_fn(cfg or {}, msgs)
        cleaned = re.sub(r"<think>[\s\S]*?</think>", "", raw or "", flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
        parsed = json.loads(cleaned)
        valid_ids = {n["id"] for n in nodes}
        used: set[str] = set()
        modules: list[dict] = []
        for m_i, mod in enumerate(parsed.get("modules") or [], 1):
            if not isinstance(mod, dict):
                continue
            children_out = []
            mod_nids: list[str] = []
            for s_i, ch in enumerate(mod.get("children") or [], 1):
                if not isinstance(ch, dict):
                    continue
                nids = [nid for nid in (ch.get("nodeIds") or []) if nid in valid_ids and nid not in used]
                if not nids:
                    continue
                used.update(nids)
                mod_nids.extend(nids)
                children_out.append({
                    "id": f"m{m_i}_{s_i}",
                    "level": 2,
                    "title": str(ch.get("title") or "分论点").strip()[:24],
                    "nodeIds": nids,
                })
            if mod_nids:
                modules.append({
                    "id": f"m{m_i}",
                    "level": 1,
                    "title": str(mod.get("title") or f"阶段 {m_i}").strip()[:24],
                    "nodeIds": mod_nids,
                    "children": children_out,
                })
        # 补齐模型遗漏的节点
        missed = [n["id"] for n in nodes if n["id"] not in used]
        if missed:
            if not modules:
                raise ValueError("empty modules")
            modules[-1]["nodeIds"].extend(missed)
            modules[-1]["children"].append({
                "id": f"m{len(modules)}_rest",
                "level": 2,
                "title": "补充要点",
                "nodeIds": missed,
            })
        data["sessionSummary"] = str(parsed.get("sessionSummary") or "").strip()[:80] or (
            _fallback_three_level_outline(nodes)[0]
        )
        data["outline"] = modules
        return data
    except Exception:
        summary, outline = _fallback_three_level_outline(nodes)
        data["sessionSummary"] = summary
        data["outline"] = outline
        return data


def _bigrams(text: str) -> set[str]:
    clean = re.sub(r"[\s，。！？、；：,.!?;:\"'()（）【】《》]", "", (text or "").lower())
    if len(clean) < 2:
        return set(clean)
    return {clean[i:i + 2] for i in range(len(clean) - 1)}


def _overlap_score(query_grams: set[str], target_text: str) -> float:
    if not query_grams or not target_text:
        return 0.0
    t_grams = _bigrams(target_text)
    if not t_grams:
        return 0.0
    return len(query_grams & t_grams) / max(1, len(query_grams))


def align_chain_to_segments(data: dict, segments: list[dict]) -> tuple[dict, int]:
    """精修完成后对齐思维链与插旗的时间轴（绝不改动节点标题/简介/标签/星标/问号/插旗正文）。"""
    valid_segs = [
        (idx, s)
        for idx, s in enumerate(segments or [])
        if isinstance(s, dict) and s.get("text") is not None
    ]
    if not valid_segs:
        return data, 0

    aligned_count = 0
    for node in data.get("nodes") or []:
        t_start = float(node.get("tStart") or 0.0)
        t_end = max(t_start, float(node.get("tEnd") or t_start))
        utts = node.get("utterances") or []
        first_txt = utts[0]["text"] if utts else node.get("title", "")
        last_txt = utts[-1]["text"] if utts else node.get("summary", "")
        full_txt = " ".join(u.get("text", "") for u in utts) or f"{node.get('title', '')} {node.get('summary', '')}"

        win = [
            (idx, s)
            for idx, s in valid_segs
            if (float(s.get("t", 0)) + float(s.get("d", 0))) >= t_start - 15.0
            and float(s.get("t", 0)) <= t_end + 15.0
        ] or valid_segs

        q_start = _bigrams(first_txt)
        q_end = _bigrams(last_txt)
        q_all = _bigrams(full_txt)

        def _pick_seg(target_t: float, grams: set[str]) -> tuple[int, dict]:
            best_pair = win[0]
            best_score = -1e9
            for idx, seg in win:
                st = float(seg.get("t", 0.0))
                sd = float(seg.get("d", 0.0))
                mid = st + sd * 0.5
                txt_sim = max(
                    _overlap_score(grams, seg.get("text", "")),
                    0.6 * _overlap_score(q_all, seg.get("text", "")),
                )
                dist_penalty = abs(mid - target_t) / 25.0
                score = txt_sim * 3.0 - dist_penalty
                if score > best_score:
                    best_score = score
                    best_pair = (idx, seg)
            return best_pair

        i0, s0 = _pick_seg(t_start, q_start)
        i1, s1 = _pick_seg(t_end, q_end)
        if i1 < i0:
            i1, s1 = i0, s0

        aligned_t0 = round(float(s0.get("t", t_start)), 2)
        aligned_t1 = round(max(aligned_t0, float(s1.get("t", t_end)) + float(s1.get("d", 0.0))), 2)
        node["alignedTStart"] = aligned_t0
        node["alignedTEnd"] = aligned_t1
        node["alignedSegRange"] = [i0, i1]
        aligned_count += 1

        for fl in node.get("flags") or []:
            ft = float(fl.get("t") or t_start)
            _, best_fseg = min(
                win,
                key=lambda item: abs((float(item[1].get("t", 0.0)) + float(item[1].get("d", 0.0)) * 0.5) - ft),
            )
            fl["alignedT"] = round(float(best_fseg.get("t", ft)), 2)

    for fl in data.get("pendingFlags") or []:
        ft = float(fl.get("t") or 0.0)
        _, best_fseg = min(
            valid_segs,
            key=lambda item: abs((float(item[1].get("t", 0.0)) + float(item[1].get("d", 0.0)) * 0.5) - ft),
        )
        fl["alignedT"] = round(float(best_fseg.get("t", ft)), 2)

    return data, aligned_count


def _fmt_mmss(sec: float) -> str:
    total = max(0, int(round(float(sec or 0))))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def export_chain_markdown(data: dict, title: str = "") -> str:
    """将思维链导出为结构化 Markdown 笔记。"""
    nodes = data.get("nodes") or []
    by_id = {n["id"]: n for n in nodes}
    lines = [f"# {title or '课程思维链笔记'}", ""]
    if data.get("sessionSummary"):
        lines += [f"> {data['sessionSummary']}", ""]

    def _append_node(n: dict, indent: str = ""):
        t0 = n.get("alignedTStart", n.get("tStart", 0))
        t1 = n.get("alignedTEnd", n.get("tEnd", t0))
        marks = []
        if n.get("starred"):
            marks.append("★重点")
        if n.get("confused"):
            marks.append("？待巩固")
        mark_str = f" {' '.join(marks)}" if marks else ""
        lvl = max(1, min(3, int(n.get("level") or 1)))
        depth_indent = indent + ("  " * (lvl - 1) if n.get("mode") != "meeting" else "")
        lines.append(f"{depth_indent}- **{_fmt_mmss(t0)} - {_fmt_mmss(t1)}** {n.get('title', '')}{mark_str}")
        if n.get("conclusion"):
            lines.append(f"{depth_indent}  **{n['conclusion']}**")
        body = n.get("content") or n.get("summary") or ""
        if body:
            for seg in str(body).splitlines():
                if seg.strip():
                    lines.append(f"{depth_indent}  {seg.strip()}")
        for act in n.get("actionItems") or []:
            if str(act).strip():
                lines.append(f"{depth_indent}  - [ ] {str(act).strip()}")
        for fl in n.get("flags") or []:
            ft = fl.get("alignedT", fl.get("t", t0))
            lines.append(f"{depth_indent}  - 插旗 [{_fmt_mmss(ft)}]：{fl.get('text', '')}")

    outline = data.get("outline") or []
    if outline:
        for mod in outline:
            lines.append(f"## {mod.get('title', '核心阶段')}")
            lines.append("")
            children = mod.get("children") or []
            if children:
                for ch in children:
                    lines.append(f"### {ch.get('title', '分论点')}")
                    for nid in ch.get("nodeIds") or []:
                        if nid in by_id:
                            _append_node(by_id[nid])
                    lines.append("")
            else:
                for nid in mod.get("nodeIds") or []:
                    if nid in by_id:
                        _append_node(by_id[nid])
                lines.append("")
    else:
        for n in nodes:
            _append_node(n)

    if data.get("pendingFlags"):
        lines += ["## 未挂载插旗", ""]
        for fl in data["pendingFlags"]:
            lines.append(f"- [{_fmt_mmss(fl.get('alignedT', fl.get('t', 0)))}] {fl.get('text', '')}")

    return "\n".join(lines).rstrip() + "\n"
