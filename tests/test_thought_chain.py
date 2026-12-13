import ast
import copy
import json
import math
import os
import platform
import threading
import unittest
import uuid
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlparse

import thought_chain

ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "app.py"


def _load_app_parts():
    tree = ast.parse(APP_PATH.read_text(encoding="utf-8"))
    funcs = {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    }
    app_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "App")
    app_methods = {n.name: n for n in app_cls.body if isinstance(n, ast.FunctionDef)}
    handler_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Handler")
    handler_methods = {n.name: n for n in handler_cls.body if isinstance(n, ast.FunctionDef)}
    return funcs, app_methods, handler_methods


class ThoughtChainCoreTests(unittest.TestCase):
    def test_hotword_corrections_revert_and_sync(self):
        hotwords = [
            "法达盘推运",
            "法达盘退运=>法达盘推运",
            "Tauri",
            "阿卡西记录",
        ]
        raw_text = "今天讲法达盘退运和tauri壳，以及阿卡西记路里的细节，普通句子保持不变。"
        fixed, corrs = thought_chain.apply_hotword_corrections(raw_text, hotwords, "u1", 12.5)
        self.assertIn("法达盘推运", fixed)
        self.assertIn("Tauri", fixed)
        self.assertIn("阿卡西记录", fixed)
        self.assertIn("普通句子保持不变", fixed)
        self.assertEqual(len(corrs), 3)

        # 构建节点后测试一键还原与再取消还原
        state = thought_chain.empty_chain_state()
        state["corrections"] = corrs
        state["nodes"].append({
            "id": "n1",
            "title": "法达盘推运与Tauri壳",
            "summary": "解析法达盘推运和阿卡西记录的用法。",
            "utterances": [{"uid": "u1", "t": 12.5, "d": 3.0, "text": fixed}],
            "correctionIds": [c["id"] for c in corrs],
        })
        cid = corrs[0]["id"]
        thought_chain.revert_correction(state, cid, revert=True)
        self.assertTrue(corrs[0]["reverted"])
        self.assertIn("法达盘退运", state["nodes"][0]["utterances"][0]["text"])
        self.assertIn("法达盘退运", state["nodes"][0]["title"])

        thought_chain.revert_correction(state, cid, revert=False)
        self.assertFalse(corrs[0]["reverted"])
        self.assertIn("法达盘推运", state["nodes"][0]["utterances"][0]["text"])

        # 测试用户手动修改纠偏词（如模型纠错不精准时手动修正）
        thought_chain.update_correction(state, cid, "法达星限推运")
        self.assertEqual(corrs[0]["fixed"], "法达星限推运")
        self.assertEqual(corrs[0]["source"], "user")
        self.assertIn("法达星限推运", state["nodes"][0]["title"])
        self.assertIn("法达星限推运", state["nodes"][0]["summary"])
        self.assertIn("法达星限推运", state["nodes"][0]["utterances"][0]["text"])

        # 测试反补热词模板（去重 + .hotwords.txt 备份）
        with TemporaryDirectory() as tmp:
            tpl_store = {"templates": [{"id": "default", "name": "默认", "words": ["Tauri"]}], "active": "default"}
            hw_file = Path(tmp) / ".hotwords.txt"
            res = thought_chain.sync_hotwords_to_templates(
                ["Tauri", "法达盘推运", "阿卡西记录", "法达盘推运"],
                lambda: copy.deepcopy(tpl_store),
                lambda d: tpl_store.update(d),
                hw_file,
            )
            self.assertEqual(res["added"], ["法达盘推运", "阿卡西记录"])
            self.assertEqual(tpl_store["templates"][0]["words"], ["Tauri", "法达盘推运", "阿卡西记录"])
            self.assertIn("阿卡西记录", hw_file.read_text(encoding="utf-8"))

    def test_hold_flag_commit_flow_and_events(self):
        events = []
        replies = iter([
            '{"decision":"HOLD","keywords":["法达盘","主限"],"corrections":[{"raw":"流年退运","fixed":"流年推运"}]}',
            '```json\n{"decision":"COMMIT","title":"法达盘推运基础","tag":"原理拆解","summary":"解释法达盘主限与小限的起运规则。","structure":{"type":"cause_effect","items":[{"label":"起点","detail":"昼生盘太阳起"}]}}\n```',
        ])

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            rt = thought_chain.ThoughtChainRuntime(
                session_id="demo-1",
                session_dir=d,
                chat_fn=lambda cfg, msgs: next(replies),
                hotwords_fn=lambda: ["法达盘"],
                emit_fn=lambda **kw: events.append(kw),
                cfg_fn=lambda: {"enable": True, "chain_model": "test-model"},
            )
            # 未启动前推送仅进入被动缓存，不生成节点也不落盘
            rt.push_utterance("u0", 1.0, 2.0, "开场白测试")
            self.assertFalse(rt.is_active())
            self.assertFalse((d / thought_chain.THOUGHT_CHAIN_FILE).exists())

            # 启动并回填最近 60s 被动缓存
            snap = rt.start(backfill_secs=60.0)
            self.assertTrue(snap["active"])
            self.assertEqual(snap["buffer"]["utteranceCount"], 1)

            # 第 1 批：触发 HOLD + 插旗暂存到 pendingFlags
            rt.push_utterance("u1", 5.0, 3.0, "我们先看法达盘里的流年退运怎么排。")
            hold_res = rt.flush_once(force_commit=False)
            self.assertEqual(hold_res["buffer"]["state"], "hold")
            self.assertEqual(hold_res["buffer"]["keywords"], ["法达盘", "主限"])

            flag_res = rt.add_flag("这里要核对昼生盘例外", t=7.2)
            self.assertIsNone(flag_res["attachedNodeId"])
            self.assertEqual(len(flag_res["pendingFlags"]), 1)

            # 第 2 批：触发 COMMIT，自动吸附 pendingFlags
            rt.push_utterance("u2", 9.0, 4.0, "昼生盘从太阳开始走，夜生盘从月亮开始走。")
            commit_res = rt.flush_once(force_commit=False)
            node = commit_res["node"]
            self.assertEqual(node["title"], "法达盘推运基础")
            self.assertEqual(node["tag"], "原理拆解")
            self.assertTrue(node["unread"])
            self.assertEqual(len(node["flags"]), 1)
            self.assertEqual(node["flags"][0]["text"], "这里要核对昼生盘例外")
            self.assertEqual(commit_res["pendingFlags"], [])

            # 校验事件顺序与侧车落盘
            ev_types = [e["type"] for e in events]
            self.assertEqual(ev_types, ["chain_status", "chain_hold", "chain_flag", "chain_commit"])
            saved = thought_chain.read_thought_chain(d)
            self.assertEqual(len(saved["nodes"]), 1)
            self.assertEqual(len(saved["corrections"]), 1)
            self.assertEqual(saved["corrections"][0]["raw"], "流年退运")

            # 停止并清理线程
            end_snap = rt.stop(flush=True)
            self.assertFalse(end_snap["active"])

    def test_malformed_json_and_llm_error_resilience(self):
        parsed_bad = thought_chain.parse_gate_response("不是JSON的废话输出", fallback_text="占星宫位相位解析")
        self.assertEqual(parsed_bad["decision"], "HOLD")
        self.assertTrue(parsed_bad["keywords"])

        parsed_think = thought_chain.parse_gate_response(
            "<think>先思考一下</think>\n```json\n{\"decision\":\"COMMIT\",\"title\":\"宫位含义\",\"tag\":\"核心概念\",\"summary\":\"概括一宫与十宫\"}\n```"
        )
        self.assertEqual(parsed_think["decision"], "COMMIT")
        self.assertEqual(parsed_think["title"], "宫位含义")

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            def failing_chat(cfg, msgs):
                raise RuntimeError("网络超时")

            rt = thought_chain.ThoughtChainRuntime(
                session_id="err-1",
                session_dir=d,
                chat_fn=failing_chat,
            )
            rt.start()
            rt.push_utterance("u1", 2.0, 2.0, "测试断网时不会卡死")
            res_hold = rt.flush_once(force_commit=False)
            self.assertEqual(res_hold["buffer"]["state"], "hold")
            self.assertIn("网络超时", rt.snapshot()["lastError"])

            # stop(flush=True) 时即便网络异常也要兜底固化收尾节点，不丢数据
            end_snap = rt.stop(flush=True)
            self.assertEqual(len(end_snap["nodes"]), 1)
            self.assertFalse(end_snap["active"])

    def test_post_refinement_timeline_alignment_preserves_content(self):
        data = thought_chain.empty_chain_state()
        data["nodes"] = [
            {
                "id": "n1",
                "tStart": 10.0,
                "tEnd": 22.0,
                "alignedTStart": 10.0,
                "alignedTEnd": 22.0,
                "title": "法达盘起运规则",
                "tag": "原理拆解",
                "summary": "原始实时简介绝不能被改写",
                "starred": True,
                "confused": True,
                "flags": [{"id": "f1", "t": 15.0, "alignedT": 15.0, "text": "老师这里举例很关键"}],
                "utterances": [
                    {"uid": "u1", "t": 10.0, "d": 4.0, "text": "太阳主星管十年"},
                    {"uid": "u2", "t": 18.0, "d": 4.0, "text": "昼生盘和夜生盘不同"},
                ],
            }
        ]
        # 模拟停录后 Whisper 精修产生时间偏移与段落合并
        refined_segments = [
            {"t": 0.0, "d": 8.0, "text": "前面我们先暖场回顾一下基础概念"},
            {"t": 12.4, "d": 7.0, "text": "法达盘太阳主星管十年，我们来看昼生盘"},
            {"t": 19.4, "d": 6.5, "text": "昼生盘和夜生盘的起点完全不同"},
            {"t": 32.0, "d": 5.0, "text": "下一个章节讲月亮大运"},
        ]
        updated, cnt = thought_chain.align_chain_to_segments(data, refined_segments)
        self.assertEqual(cnt, 1)
        node = updated["nodes"][0]
        self.assertEqual(node["alignedTStart"], 12.4)
        self.assertEqual(node["alignedTEnd"], 25.9)
        self.assertEqual(node["alignedSegRange"], [1, 2])
        self.assertEqual(node["flags"][0]["alignedT"], 12.4)
        # 内容与标记严格保持原样
        self.assertEqual(node["title"], "法达盘起运规则")
        self.assertEqual(node["summary"], "原始实时简介绝不能被改写")
        self.assertTrue(node["starred"])
        self.assertTrue(node["confused"])
        self.assertEqual(node["flags"][0]["text"], "老师这里举例很关键")

    def test_three_level_outline_and_corrupt_sidecar_handling(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            self.assertIsNone(thought_chain.read_thought_chain(d))
            (d / thought_chain.THOUGHT_CHAIN_DIR).mkdir(parents=True, exist_ok=True)
            (d / thought_chain.THOUGHT_CHAIN_FILE).write_text("{corrupt json", encoding="utf-8")
            self.assertIsNone(thought_chain.read_thought_chain(d))

            data = thought_chain.empty_chain_state()
            data["nodes"] = [
                {"id": "n1", "tStart": 0, "tEnd": 10, "title": "节点一", "tag": "核心概念", "summary": "一"},
                {"id": "n2", "tStart": 10, "tEnd": 20, "title": "节点二", "tag": "案例", "summary": "二"},
                {"id": "n3", "tStart": 20, "tEnd": 30, "title": "节点三", "tag": "易错点", "summary": "三"},
            ]
            # 模拟云端大纲漏掉 n3，校验自动补全且不留空洞
            llm_reply = '{"sessionSummary":"整节聚焦法达盘核心应用","modules":[{"title":"阶段一","children":[{"title":"基础","nodeIds":["n1","n2"]}]}]}'
            thought_chain.build_three_level_outline(data, chat_fn=lambda cfg, msgs: llm_reply, cfg={})
            self.assertEqual(data["sessionSummary"], "整节聚焦法达盘核心应用")
            all_nids = [nid for m in data["outline"] for nid in m["nodeIds"]]
            self.assertEqual(sorted(all_nids), ["n1", "n2", "n3"])

            thought_chain.write_thought_chain(d, data)
            self.assertEqual([p.name for p in (d / thought_chain.THOUGHT_CHAIN_DIR).iterdir() if p.name.endswith(".tmp")], [])
            self.assertTrue((d / thought_chain.THOUGHT_CHAIN_FILE).is_file())
            self.assertFalse((d / "minutes.md").exists())
            reloaded = thought_chain.read_thought_chain(d)
            self.assertEqual(reloaded["sessionSummary"], "整节聚焦法达盘核心应用")

            md = thought_chain.export_chain_markdown(reloaded, title="法达盘")
            self.assertIn("# 法达盘", md)
            self.assertIn("节点三", md)

    def test_hold_cooldown_prevents_spin_loop_and_error_backoff(self):
        calls = []
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            rt = thought_chain.ThoughtChainRuntime(
                session_id="cost-1",
                session_dir=d,
                chat_fn=lambda cfg, msgs: (calls.append(msgs), '{"decision":"HOLD","keywords":["预热"]}')[1],
            )
            rt.start()
            # 塞入足以触发首次评估的文本（>= 160 字，跨度 >= 25s）
            rt.push_utterance("u1", 0.0, 8.0, "我们先来回顾一下上节课提到的整个系统架构设计思路和背景条件，把前面铺垫的几个关键前提串起来看。")
            rt.push_utterance("u2", 9.0, 9.0, "大家注意看这里的缓冲队列和消息流转关系，前面讲的只是铺垫，真正决定吞吐和稳定性的地方还没展开，我们一步步拆。")
            rt.push_utterance("u3", 19.0, 8.0, "接下来我们会对比两种不同的实现路径，先别急着下结论，再把最后一个前置约束条件和边界场景补齐之后就能彻底看清整体设计的全貌了。")

            should_1, force_1 = rt._should_evaluate_locked(flush=False)
            self.assertTrue(should_1)
            self.assertFalse(force_1)

            # 第 1 次评估返回 HOLD
            res = rt.flush_once(force_commit=False)
            self.assertEqual(res["buffer"]["state"], "hold")
            self.assertEqual(len(calls), 1)

            # 同一缓冲绝不能再次触发评估（彻底杜绝 HOLD 死循环烧 Token）
            self.assertEqual(rt._should_evaluate_locked(flush=False), (False, False))

            # 即使刚加了少量新字，冷却期内也不应触发
            rt.push_utterance("u4", 28.0, 3.0, "再补充一句很短的话。")
            self.assertEqual(rt._should_evaluate_locked(flush=False), (False, False))

            # 模拟超过冷却期且累计足够新字（>= HOLD_MIN_NEW_CHARS），才允许再次评估
            rt._last_eval_wall -= (thought_chain.HOLD_COOLDOWN_SECS + 1.0)
            rt.push_utterance(
                "u5", 35.0, 8.0,
                "现在把最终结论完整补齐：因为高并发场景下无冷却轮询会导致接口费用急剧飙升，所以必须在后端严格做增量字数门控与冷却退避机制。"
            )
            should_2, _ = rt._should_evaluate_locked(flush=False)
            self.assertTrue(should_2)
            rt.stop(flush=False)

    def test_hallucination_filter_and_rest_wakeup_cycle(self):
        self.assertTrue(thought_chain.is_hallucination_text("谢谢观看"))
        self.assertTrue(thought_chain.is_hallucination_text("请不吝点赞订阅转发打赏"))
        self.assertTrue(thought_chain.is_hallucination_text("Thank you for watching!"))
        self.assertTrue(thought_chain.is_hallucination_text("嗯嗯嗯嗯嗯嗯"))
        self.assertTrue(thought_chain.is_hallucination_text("好的", recent_texts=["好的", "好的"]))
        self.assertFalse(thought_chain.is_hallucination_text("接下来讨论缓存失效策略"))

        events = []
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            rt = thought_chain.ThoughtChainRuntime(
                session_id="rest-1",
                session_dir=d,
                chat_fn=lambda cfg, msgs: '{"decision":"HOLD","keywords":["测试"]}',
                emit_fn=lambda **kw: events.append(kw),
            )
            rt.start()
            # 连续幻觉句子会被拦截丢弃，并进入「休息中」状态
            rt.push_utterance("h1", 1.0, 2.0, "谢谢观看")
            rt.push_utterance("h2", 4.0, 2.0, "请不吝点赞订阅")
            snap = rt.snapshot()
            self.assertTrue(snap["buffer"]["resting"])
            self.assertEqual(snap["buffer"]["state"], "resting")
            self.assertEqual(snap["buffer"]["utteranceCount"], 0)
            self.assertEqual(rt._should_evaluate_locked(flush=False), (False, False))

            # 真实有效语音到来时自动唤醒恢复接收
            rt.push_utterance("u1", 10.0, 4.0, "现在正式开始讨论下周版本发布节奏。")
            snap2 = rt.snapshot()
            self.assertFalse(snap2["buffer"]["resting"])
            self.assertEqual(snap2["buffer"]["utteranceCount"], 1)

            # 录音暂停 -> 立即休息中；恢复 -> 唤醒
            rt.set_recording_paused(True)
            self.assertTrue(rt.snapshot()["buffer"]["resting"])
            rt.set_recording_paused(False)
            self.assertFalse(rt.snapshot()["buffer"]["resting"])

            # 无气口连续出字场景：流式 chunk 心跳可唤醒休息态，且 VAD 长时间未断句时自动补入缓冲
            rt._enter_rest_locked("silence")
            rt._last_seg_wall -= 12.0
            self.assertTrue(rt.notify_speech_activity("连续发言没有气口时也要保持活跃并及时入缓冲", t=25.0, d=3.0))
            snap3 = rt.snapshot()
            self.assertFalse(snap3["buffer"]["resting"])
            self.assertEqual(snap3["buffer"]["utteranceCount"], 2)
            rt.stop(flush=False)

    def test_dual_mode_seamless_switch_and_update_merge(self):
        seen_sys_prompts = []
        replies = iter([
            # 1) class mode COMMIT level 1
            '{"decision":"COMMIT","level":1,"parentId":null,"title":"缓存击穿的成因","content":"热点键过期瞬间大量并发直接打到数据库，**核心诱因是无互斥重建**。"}',
            # 2) class mode UPDATE merging into n1
            '{"decision":"UPDATE","targetNodeId":"n1","title":"缓存击穿的成因与防护","content":"热点键过期瞬间并发直击数据库，**核心诱因是无互斥重建**；因此常见做法是加分布式互斥锁或逻辑过期。"}',
            # 3) class mode COMMIT child level 2
            '{"decision":"COMMIT","level":2,"parentId":"n1","title":"逻辑过期的权衡","content":"把过期时间写进值里异步刷新，例如电商大促商品页宁可短时读旧值也不能阻塞主链路。"}',
            # 4) switched to meeting mode mid-session -> COMMIT meeting topic
            '{"decision":"COMMIT","title":"上线节奏确认","conclusion":"本周五晚八点灰度发布 v3.2。","content":"因接口联调还有两项回归未完，团队权衡后决定先放 10% 流量观察一晚再全量。","actionItems":["张三：完成回归测试（周四下班前）","李四：准备灰度监控看板 ⚠️待确认"]}',
        ])
        def fake_chat(cfg, msgs):
            seen_sys_prompts.append(msgs[0]["content"])
            return next(replies)

        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            rt = thought_chain.ThoughtChainRuntime(
                session_id="dual-1",
                session_dir=d,
                chat_fn=fake_chat,
                mode="class",
            )
            rt.start()
            rt.push_utterance("u1", 1.0, 4.0, "热点键过期时并发会直接打穿数据库。")
            c1 = rt.flush_once(force_commit=False)
            self.assertEqual(c1["node"]["id"], "n1")
            self.assertEqual(c1["node"]["level"], 1)
            self.assertIn("听课路标助手", seen_sys_prompts[0])

            # 后文补充 -> UPDATE 原节点 n1 而非新建孤立节点
            rt.push_utterance("u2", 6.0, 4.0, "补充一下，所以一般要加互斥锁或者用逻辑过期来兜底。")
            u1 = rt.flush_once(force_commit=False)
            self.assertEqual(u1["node"]["id"], "n1")
            self.assertIn("逻辑过期", u1["node"]["content"])
            self.assertEqual(len(rt.snapshot()["nodes"]), 1)

            # 子节点 level 2 挂载到 n1
            rt.push_utterance("u3", 12.0, 5.0, "例如电商大促商品页就会用逻辑过期，宁可读旧值也不阻塞。")
            c2 = rt.flush_once(force_commit=False)
            self.assertEqual(c2["node"]["id"], "n2")
            self.assertEqual(c2["node"]["level"], 2)
            self.assertEqual(c2["node"]["parentId"], "n1")

            # 课/会中无缝切换到 meeting 模式
            sw = rt.set_mode("meeting")
            self.assertEqual(sw["mode"], "meeting")
            self.assertEqual(len(sw["nodes"]), 2)

            rt.push_utterance("u4", 20.0, 5.0, "那我们定一下周五晚上八点灰度发布，张三周四前跑完回归。")
            c3 = rt.flush_once(force_commit=False)
            self.assertIn("资深项目制片人", seen_sys_prompts[-1])
            self.assertEqual(c3["node"]["mode"], "meeting")
            self.assertEqual(c3["node"]["conclusion"], "本周五晚八点灰度发布 v3.2。")
            self.assertEqual(len(c3["node"]["actionItems"]), 2)

            md = thought_chain.export_chain_markdown(rt.snapshot(), title="双模式测试")
            self.assertIn("**本周五晚八点灰度发布 v3.2。**", md)
            self.assertIn("- [ ] 张三：完成回归测试（周四下班前）", md)
            rt.stop(flush=False)


class AppAndHttpIntegrationTests(unittest.TestCase):
    def test_cloud_cfg_chain_model_and_fallback(self):
        funcs, _, _ = _load_app_parts()
        settings = {}
        ns = {
            "load_settings": lambda: settings,
            "cloud_key": lambda: "sk-test",
        }
        exec(compile(ast.Module(body=[funcs["cloud_cfg"]], type_ignores=[]), str(APP_PATH), "exec"), ns)
        cloud_cfg = ns["cloud_cfg"]

        # 独立配置优先
        settings.update({
            "cloud_base_url": "https://example.com/v1",
            "cloud_model": "main-model",
            "cloud_summary_model": "sum-model",
            "cloud_chain_model": "chain-fast",
        })
        cfg = cloud_cfg()
        self.assertEqual(cfg["chain_model"], "chain-fast")
        self.assertFalse(cfg["chain_think"])

        # 留空依次回退 summary_model -> model
        settings["cloud_chain_model"] = ""
        self.assertEqual(cloud_cfg()["chain_model"], "sum-model")
        settings["cloud_summary_model"] = ""
        self.assertEqual(cloud_cfg()["chain_model"], "main-model")

    def test_http_endpoints_and_flag_isolation(self):
        _, app_methods, handler_methods = _load_app_parts()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            sid = "lesson-20261208-140000"
            sdir = root / sid
            sdir.mkdir()
            (sdir / "session.json").write_text(json.dumps({
                "name": "法达盘实战",
                "segments": [
                    {"t": 5.2, "d": 4.0, "text": "太阳主星管理前十年"},
                    {"t": 12.0, "d": 5.0, "text": "这里需要注意昼生盘例外"},
                ],
                "notes": [],
            }, ensure_ascii=False), encoding="utf-8")

            templates = {"templates": [{"id": "default", "name": "默认", "words": []}], "active": "default"}
            hw_file = root / ".hotwords.txt"
            cloud_settings = {
                "enable": True,
                "provider": "openai",
                "base_url": "https://example.com/v1",
                "api_key": "sk-test",
                "model": "gpt-4o-mini",
                "chain_model": "gpt-4o-mini",
                "chain_think": False,
            }

            app_names = [
                "_validate_sid", "_read_thought_chain", "_chain_chat_fn",
                "_init_thought_chain", "_on_live_utterance", "_stop_thought_chain",
                "_align_thought_chain_safe", "_live_chain_for",
                "thought_chain_live", "thought_chain_get", "thought_chain_start",
                "thought_chain_set_mode",
                "thought_chain_stop", "thought_chain_flag", "thought_chain_mark",
                "thought_chain_revert_correction", "thought_chain_sync_hotwords",
                "thought_chain_fold", "thought_chain_align", "thought_chain_export",
            ]
            persisted_settings = {}
            app_ns = {
                "SESSIONS_DIR": root,
                "SR": 16000,
                "HOTWORDS_FILE": hw_file,
                "thought_chain": thought_chain,
                "cloud_cfg": lambda: dict(cloud_settings),
                "cloud_think_off_for": lambda prov, model, on: not on,
                "cloud_chat": lambda cfg, msgs, **kw: '{"decision":"COMMIT","title":"太阳主星周期","tag":"核心概念","summary":"介绍太阳主星管辖十年的规则。"}',
                "load_hotwords": lambda: list(templates["templates"][0]["words"]) + ["太阳主星"],
                "load_templates": lambda: copy.deepcopy(templates),
                "save_templates": lambda d: templates.update(d),
                "load_settings": lambda: dict(persisted_settings),
                "save_setting": lambda k, v: persisted_settings.__setitem__(k, v),
                "copy": copy,
                "json": json,
                "threading": threading,
            }
            exec(compile(ast.fix_missing_locations(ast.Module(
                body=[app_methods[n] for n in app_names], type_ignores=[]
            )), str(APP_PATH), "exec"), app_ns)

            app = type("AppHarness", (), app_ns)()
            app.lock = threading.RLock()
            app._chain_file_lock = threading.Lock()
            app._chain = None
            app._utt_seq = 0
            app.state = "recording"
            app.gen = 1
            app.total_samples = 16000 * 14
            app.events = []
            app.emit = lambda **kw: app.events.append(kw)
            app.history_snapshot = lambda: []
            app.session = {
                "name": "法达盘实战",
                "dir": sdir,
                "segments": [],
                "notes": [],
            }
            app._init_thought_chain(app.session)

            # 先模拟在未开启思维链时的被动句子
            app._on_live_utterance(app.session, 1, {"t": 4.8, "d": 4.0, "text": "太阳主星管理前十年"})
            self.assertFalse(app._chain.is_active())

            handler_ns = {
                "APP": app,
                "json": json,
                "urlparse": urlparse,
                "parse_qs": parse_qs,
                "unquote": unquote,
                "load_templates": app_ns["load_templates"],
                "save_templates": app_ns["save_templates"],
                "load_hotwords": app_ns["load_hotwords"],
                "load_setting": lambda k: None,
                "load_groups": lambda: [],
                "profile_username": lambda: "Ayin",
                "APP_VERSION": "3.1.10",
                "FRONTEND_PATCHES": None,
                "FRONTEND_HTML": None,
                "INDEX": ROOT / "index.html",
                "COMPANION_HTML": ROOT / "companion.html",
                "math": math,
                "platform": platform,
                "HOTWORDS_FILE": hw_file,
            }
            h_methods = [handler_methods[n] for n in ("log_message", "_json", "do_GET", "do_POST")]
            exec(compile(ast.fix_missing_locations(ast.Module(body=h_methods, type_ignores=[])), str(APP_PATH), "exec"), handler_ns)
            harness_handler = type(
                "ChainHandler",
                (BaseHTTPRequestHandler,),
                {n: handler_ns[n] for n in ("log_message", "_json", "do_GET", "do_POST")},
            )
            server = ThreadingHTTPServer(("127.0.0.1", 0), harness_handler)
            self.addCleanup(server.server_close)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            self.addCleanup(server.shutdown)

            def req(method, path, payload=None):
                conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
                headers = {}
                body = None
                if payload is not None:
                    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    headers = {"Content-Type": "application/json", "Content-Length": str(len(body))}
                conn.request(method, path, body=body, headers=headers)
                resp = conn.getresponse()
                data = json.loads(resp.read().decode("utf-8"))
                conn.close()
                return resp.status, data

            # 1. 启动实时思维链
            st, data = req("POST", "/api/thought_chain/start", {"backfill_secs": 60})
            self.assertEqual(st, 200)
            self.assertTrue(data["ok"])
            self.assertTrue(data["chain"]["active"])

            # 2. 插旗并核对严格不污染 session["notes"]
            st, data = req("POST", "/api/thought_chain/flag", {"text": "昼生盘例外记得核对", "t": 11.5})
            self.assertEqual(st, 200)
            self.assertEqual(app.session["notes"], [])
            self.assertEqual(json.loads((sdir / "session.json").read_text(encoding="utf-8"))["notes"], [])

            # 3. 停止思维链（自动 flush 收尾节点并吸附插旗）
            st, data = req("POST", "/api/thought_chain/stop", {})
            self.assertEqual(st, 200)
            self.assertEqual(len(data["chain"]["nodes"]), 1)
            node = data["chain"]["nodes"][0]
            self.assertEqual(node["flags"][0]["text"], "昼生盘例外记得核对")

            # 切换到已保存状态查询
            app.state = "idle"
            app._chain = None

            # 4. 星标/问号/已读标记
            st, data = req("POST", "/api/thought_chain/mark", {
                "id": sid, "node_id": node["id"], "starred": True, "confused": True, "unread": False,
            })
            self.assertEqual(st, 200)
            self.assertTrue(data["node"]["starred"])
            self.assertTrue(data["node"]["confused"])
            self.assertFalse(data["node"]["unread"])

            # 5. 热词反补与精修对齐、三层折叠、导出 Markdown
            st, data = req("POST", "/api/thought_chain/hotword_sync", {"id": sid, "words": ["昼生盘"]})
            self.assertEqual(st, 200)
            self.assertIn("昼生盘", data["words"])

            st, data = req("POST", "/api/thought_chain/align", {"id": sid})
            self.assertEqual(st, 200)
            self.assertEqual(data["count"], 1)
            self.assertEqual(data["chain"]["nodes"][0]["alignedTStart"], 5.2)

            st, data = req("POST", "/api/thought_chain/fold", {"id": sid})
            self.assertEqual(st, 200)
            self.assertTrue(data["chain"]["outline"])

            st, data = req("POST", "/api/thought_chain/export", {"id": sid})
            self.assertEqual(st, 200)
            self.assertIn("太阳主星周期", data["markdown"])

            st, data = req("GET", f"/api/thought_chain/{sid}")
            self.assertEqual(st, 200)
            self.assertEqual(len(data["nodes"]), 1)

            st, _ = req("GET", "/api/thought_chain/../evil")
            self.assertEqual(st, 404)

            # 6. 验证独立伴随窗 /companion 页面可正常返回并注入外观标记
            conn_comp = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            conn_comp.request("GET", "/companion")
            resp_comp = conn_comp.getresponse()
            comp_html = resp_comp.read().decode("utf-8")
            conn_comp.close()
            self.assertEqual(resp_comp.status, 200)
            self.assertIn("思考中...", comp_html)
            self.assertNotIn("正在听讲", comp_html)
            self.assertNotIn("__TINGDAO_THEME_COLOR__", comp_html)

    def test_class_style_prompt_and_runtime(self):
        self.assertEqual(thought_chain.normalize_class_style(None), "assist")
        self.assertEqual(thought_chain.normalize_class_style("detailed"), "detailed")
        self.assertEqual(thought_chain.normalize_class_style("unknown"), "assist")

        utts = [{"t": 1.0, "text": "我们先讲核心概念，再看一个例子。"}]
        assist_msgs = thought_chain._gate_messages([], utts, [], [], False, mode="class", class_style="assist")
        detailed_msgs = thought_chain._gate_messages([], utts, [], [], False, mode="class", class_style="detailed")
        self.assertIn("路标", assist_msgs[0]["content"])
        self.assertIn("25~60 字", assist_msgs[0]["content"])
        self.assertIn("金牌助教", detailed_msgs[0]["content"])
        self.assertIn("90~180 字", detailed_msgs[0]["content"])

        seen_prompts = []
        style_holder = {"style": "assist"}

        def fake_chat(_cfg, msgs):
            seen_prompts.append(msgs[0]["content"])
            return '{"decision":"COMMIT","level":1,"parentId":null,"title":"核心路标","content":"简短要点","corrections":[]}'

        with TemporaryDirectory() as tmp:
            rt = thought_chain.ThoughtChainRuntime(
                session_id="s_style",
                session_dir=Path(tmp),
                chat_fn=fake_chat,
                mode="class",
                class_style_fn=lambda: style_holder["style"],
            )
            rt.start(backfill_secs=0.0, mode="class")
            rt.push_utterance("u1", 1.0, 2.0, "第一段课程内容讲解完毕。")
            rt.flush_once(force_commit=True)

            style_holder["style"] = "detailed"
            rt.push_utterance("u2", 5.0, 2.0, "第二段课程内容继续展开。")
            rt.flush_once(force_commit=True)
            rt.stop(flush=False)

        self.assertEqual(len(seen_prompts), 2)
        self.assertIn("路标", seen_prompts[0])
        self.assertIn("金牌助教", seen_prompts[1])


if __name__ == "__main__":
    unittest.main()
