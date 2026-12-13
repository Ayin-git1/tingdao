import ast
import json
import tempfile
import threading
import unittest
from pathlib import Path


def _load_stop_bg():
    src = Path("app.py").read_text(encoding="utf-8")
    tree = ast.parse(src, filename="app.py")
    fn_node = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_stop_bg":
            fn_node = node
            break
    assert fn_node is not None, "_stop_bg not found in app.py"
    mod = ast.Module(body=[fn_node], type_ignores=[])
    ast.fix_missing_locations(mod)
    ns = {
        "json": json,
        "platform": type("_P", (), {"system": staticmethod(lambda: "Darwin")}),
        "output_restore": lambda: None,
        "switch_output": lambda _x: None,
        "talk_mode": lambda: "cloud",
        "cloud_flow": lambda: "cloud_direct",
        "cloud_cfg": lambda: {"enable": True},
        "SR": 16000,
    }
    exec(compile(mod, "app.py", "exec"), ns)
    return ns["_stop_bg"]


class StopCloudConfirmTimingTests(unittest.TestCase):
    def test_cloud_confirm_emitted_before_stop_thought_chain(self):
        stop_bg = _load_stop_bg()
        with tempfile.TemporaryDirectory() as tmp:
            session_dir = Path(tmp) / "2026-12-08_180000"
            session_dir.mkdir()
            audio = session_dir / "audio.m4a"
            audio.write_bytes(b"0" * 2048)
            (session_dir / "session.json").write_text(
                json.dumps({"audio": "audio.m4a"}), encoding="utf-8"
            )

            order = []
            session = {"dir": session_dir, "lang": "zh", "mode": "mix", "total_samples": 32000}

            class FakeRecorder:
                def __init__(self):
                    self.lock = threading.Lock()
                    self.session = session
                    self.gen = 1
                    self.state = "stopping"

                def _kill_ffmpeg_sync(self):
                    order.append("kill_ffmpeg")

                def _finish(self, s, g):
                    order.append("finish")
                    return True

                def status(self):
                    return {"state": self.state}

                def emit(self, **payload):
                    order.append(("emit", payload["type"]))

                def _recording_audio_source(self, d, _meta):
                    return d / "audio.m4a"

                def _stop_thought_chain(self, _session):
                    order.append("stop_thought_chain")

            rec = FakeRecorder()
            stop_bg(rec, session, 1)

            self.assertIn(("emit", "cloud_confirm"), order)
            self.assertIn("stop_thought_chain", order)
            self.assertLess(
                order.index(("emit", "cloud_confirm")),
                order.index("stop_thought_chain"),
                f"cloud_confirm 必须在 _stop_thought_chain 之前发出，实际顺序: {order}",
            )


if __name__ == "__main__":
    unittest.main()
