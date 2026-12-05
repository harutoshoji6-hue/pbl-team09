"""tests/test_gui_window.py — MainWindow (DES-008 / T-007) の単体テスト。

`unittest discover` 実行時に同一プロセス内の後続テスト（`tests/test_image_processor.py` の
`PyQt5` 非依存検証）へ `sys.modules["PyQt5"]` が波及しないよう、親プロセスでは `PyQt5` を
import せず、常駐ワーカーサブプロセス内で実 `QApplication` / `MainWindow` テストを実行する。
"""

from __future__ import annotations

import functools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any, Callable
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from app.game_engine import GameEngine, HighScoreStore

_WORKER_ENV_FLAG = "_FACE_BUSTER_GUI_WORKER"
_RESULT_PREFIX = "__GUI_TEST_RESULT__:"
_REPO_ROOT = Path(__file__).resolve().parent.parent

_worker_proc: subprocess.Popen[str] | None = None


def _ensure_worker() -> subprocess.Popen[str]:
    """テスト実行用の常駐 PyQt5 サブプロセスを起動・取得する。"""
    global _worker_proc
    if _worker_proc is None or _worker_proc.poll() is not None:
        env = dict(os.environ)
        env[_WORKER_ENV_FLAG] = "1"
        existing_pythonpath = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{_REPO_ROOT}{os.pathsep}{existing_pythonpath}"
            if existing_pythonpath
            else str(_REPO_ROOT)
        )
        _worker_proc = subprocess.Popen(
            [sys.executable, "-u", str(Path(__file__).resolve()), "--worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=str(_REPO_ROOT),
            env=env,
        )
    return _worker_proc


def tearDownModule() -> None:
    """モジュール終了時に常駐 PyQt5 サブプロセスを終了する。"""
    global _worker_proc
    if _worker_proc is not None:
        try:
            if _worker_proc.stdin is not None and _worker_proc.poll() is None:
                _worker_proc.stdin.write(json.dumps({"quit": True}) + "\n")
                _worker_proc.stdin.flush()
                _worker_proc.wait(timeout=5)
        except Exception:
            _worker_proc.kill()
            _worker_proc.wait(timeout=5)
        finally:
            for stream in (_worker_proc.stdin, _worker_proc.stdout, _worker_proc.stderr):
                if stream is not None:
                    stream.close()
            _worker_proc = None


def _isolated_qt_test(func: Callable[[Any], None]) -> Callable[[Any], None]:
    """親プロセスからはサブプロセスへ委譲し、ワーカー内では直接実行するデコレータ。"""

    @functools.wraps(func)
    def wrapper(self: unittest.TestCase) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) == "1":
            func(self)
            return

        proc = _ensure_worker()
        assert proc.stdin is not None and proc.stdout is not None
        req = {
            "class": type(self).__name__,
            "method": func.__name__,
        }
        proc.stdin.write(json.dumps(req) + "\n")
        proc.stdin.flush()

        while True:
            line = proc.stdout.readline()
            if not line:
                stderr_out = proc.stderr.read() if proc.stderr is not None else ""
                raise RuntimeError(
                    f"GUI test worker exited unexpectedly while running {func.__name__}.\n{stderr_out}"
                )
            if line.startswith(_RESULT_PREFIX):
                payload = json.loads(line[len(_RESULT_PREFIX) :])
                break

        if not payload["ok"]:
            if payload.get("kind") == "failure":
                self.fail(payload["traceback"])
            raise RuntimeError(payload["traceback"])

    return wrapper


def _make_mock_engine(highscores: dict[tuple[str, str], int] | None = None) -> MagicMock:
    """DES-006 の公開インタフェースを満たすモック GameEngine を作成する。"""
    scores = highscores or {}
    engine = MagicMock()
    engine.canvas_width = 720
    engine.canvas_height = 520
    engine.score = 0
    engine.combo = 0
    engine.remaining_sec = 30.0
    engine.is_playing = False
    engine.mode = "whack"
    engine.difficulty = "easy"
    engine.targets = []

    def _reset(mode: str, difficulty: str) -> None:
        engine.mode = mode
        engine.difficulty = difficulty
        engine.score = 0
        engine.combo = 0
        engine.remaining_sec = 30.0
        engine.is_playing = False
        engine.targets = []

    def _start_game(mode: str, difficulty: str, duration_sec: float = 30.0) -> None:
        engine.mode = mode
        engine.difficulty = difficulty
        engine.score = 0
        engine.combo = 0
        engine.remaining_sec = duration_sec
        engine.is_playing = True
        engine.targets = []

    def _get_current_highscore() -> int:
        return scores.get((engine.mode, engine.difficulty), 0)

    engine.reset.side_effect = _reset
    engine.start_game.side_effect = _start_game
    engine.get_current_highscore.side_effect = _get_current_highscore
    return engine


class TestMainWindowUI(unittest.TestCase):
    """T-007: MainWindow のUI構成・RGBA変換・画像未選択エラー・モード/難易度リセットのテスト。"""

    @classmethod
    def setUpClass(cls) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) == "1":
            from PyQt5.QtWidgets import QApplication

            app = QApplication.instance()
            cls.app = app if app is not None else QApplication([])

    def setUp(self) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) != "1":
            return
        from app.gui_window import MainWindow

        self.mock_engine = _make_mock_engine(
            {
                ("whack", "easy"): 750,
                ("shooting", "easy"): 1850,
                ("whack", "hard"): 3200,
            }
        )
        self.window = MainWindow(engine=self.mock_engine)

    def tearDown(self) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) == "1" and hasattr(self, "window"):
            self.window.close()

    @_isolated_qt_test
    def test_req_001_req_007_ui_widgets_initialized(self) -> None:
        """REQ-001, REQ-007, REQ-008: MainWindow に部品①〜⑦が正しく配置され、初期値が仕様通りであること。"""
        from PyQt5.QtWidgets import QComboBox, QLabel, QPushButton, QWidget

        self.assertIn("フェイスバスター", self.window.windowTitle())

        # ① 画像を貼り付けるボタン
        self.assertIsInstance(self.window.load_image_button, QPushButton)
        self.assertIn("画像を貼り付ける", self.window.load_image_button.text())

        # ② モード切替プルダウン
        self.assertIsInstance(self.window.mode_combo, QComboBox)
        mode_values = [
            self.window.mode_combo.itemData(i)
            for i in range(self.window.mode_combo.count())
        ]
        self.assertEqual(mode_values, ["whack", "shooting"])
        self.assertEqual(self.window.current_mode(), "whack")

        # ③ 難易度切替プルダウン
        self.assertIsInstance(self.window.difficulty_combo, QComboBox)
        diff_values = [
            self.window.difficulty_combo.itemData(i)
            for i in range(self.window.difficulty_combo.count())
        ]
        self.assertEqual(diff_values, ["easy", "normal", "hard"])
        self.assertEqual(self.window.current_difficulty(), "easy")

        # ④ ヒット画像処理プルダウン
        self.assertIsInstance(self.window.effect_combo, QComboBox)
        effect_values = [
            self.window.effect_combo.itemData(i)
            for i in range(self.window.effect_combo.count())
        ]
        self.assertEqual(effect_values, ["mosaic", "warp", "edge"])
        self.assertEqual(self.window.current_effect(), "mosaic")

        # ⑤ ゲーム開始！ボタン
        self.assertIsInstance(self.window.start_button, QPushButton)
        self.assertIn("ゲーム開始", self.window.start_button.text())

        # ⑥ ステータス・スコア表示バー
        self.assertIsInstance(self.window.status_label, QLabel)
        self.assertIsInstance(self.window.score_label, QLabel)
        self.assertIsInstance(self.window.highscore_label, QLabel)
        self.assertIsInstance(self.window.combo_label, QLabel)
        self.assertIsInstance(self.window.time_label, QLabel)

        # ⑦ ゲームキャンバス（720x520）
        self.assertIsInstance(self.window.canvas, QWidget)
        self.assertEqual(self.window.canvas.width(), 720)
        self.assertEqual(self.window.canvas.height(), 520)

        # 起動直後は画像未選択状態
        self.assertFalse(self.window.has_loaded_image)

    @_isolated_qt_test
    def test_req_001_ac_001_1_rgba_array_to_qpixmap_valid(self) -> None:
        """REQ-001 (AC-001-1): RGBA uint8 配列（非連続スライス含む）を同サイズ・透過保持の QPixmap に変換できること。"""
        from PyQt5.QtGui import QImage, QPixmap
        from app.gui_window import rgba_array_to_qpixmap

        base = np.zeros((160, 320, 4), dtype=np.uint8)
        rgba = base[:, ::2, :]  # shape=(160, 160, 4), 非連続配列
        self.assertFalse(rgba.flags["C_CONTIGUOUS"])
        rgba[80, 80] = [255, 128, 64, 255]

        pixmap = rgba_array_to_qpixmap(rgba)

        self.assertIsInstance(pixmap, QPixmap)
        self.assertFalse(pixmap.isNull())
        self.assertEqual(pixmap.width(), 160)
        self.assertEqual(pixmap.height(), 160)

        img = pixmap.toImage().convertToFormat(QImage.Format_RGBA8888)
        corner_color = img.pixelColor(0, 0)
        self.assertEqual(corner_color.alpha(), 0)

        center_color = img.pixelColor(80, 80)
        self.assertEqual(
            (
                center_color.red(),
                center_color.green(),
                center_color.blue(),
                center_color.alpha(),
            ),
            (255, 128, 64, 255),
        )

    @_isolated_qt_test
    def test_req_001_ac_001_1_rgba_array_to_qpixmap_invalid_raises(self) -> None:
        """REQ-001 (AC-001-1): 不正な形状または dtype の配列を rgba_array_to_qpixmap に渡すと ValueError を送出すること。"""
        from app.gui_window import rgba_array_to_qpixmap

        with self.assertRaises(ValueError):
            rgba_array_to_qpixmap("not_an_array")  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            rgba_array_to_qpixmap(np.zeros((160, 160, 3), dtype=np.uint8))

        with self.assertRaises(ValueError):
            rgba_array_to_qpixmap(np.zeros((160, 160, 4), dtype=np.float32))

        with self.assertRaises(ValueError):
            rgba_array_to_qpixmap(np.zeros((0, 160, 4), dtype=np.uint8))

    @_isolated_qt_test
    def test_req_001_ac_001_4_start_without_image_shows_warning_and_blocks(self) -> None:
        """REQ-001 (AC-001-4): 画像未選択状態（has_loaded_image=False）で「ゲーム開始！」押下時、警告ダイアログを表示しゲームを開始しないこと。"""
        self.assertFalse(self.window.has_loaded_image)

        with patch("app.gui_window.QMessageBox.warning") as mock_warning:
            self.window.start_button.click()

            mock_warning.assert_called_once()
            args = mock_warning.call_args[0]
            self.assertIn("画像を選択してください", args[2])
            self.mock_engine.start_game.assert_not_called()

    @_isolated_qt_test
    def test_req_001_ac_001_4_start_with_loaded_image_starts_game(self) -> None:
        """REQ-001 (AC-001-4): 画像読み込み済み状態（has_loaded_image=True）で「ゲーム開始！」押下時、警告を出さず start_game を呼ぶこと。"""
        self.window.has_loaded_image = True

        with patch("app.gui_window.QMessageBox.warning") as mock_warning:
            self.window.start_button.click()

            mock_warning.assert_not_called()
            self.mock_engine.start_game.assert_called_once_with("whack", "easy")

    @_isolated_qt_test
    def test_req_008_ac_008_2_initial_highscore_displayed_on_startup(self) -> None:
        """REQ-008 (AC-008-2): 起動時に現在のモード・難易度のハイスコアが⑥ステータスバーに表示されること。"""
        self.assertIn("750", self.window.highscore_label.text())

    @_isolated_qt_test
    def test_req_007_req_008_mode_change_resets_engine_and_updates_highscore(self) -> None:
        """REQ-007, REQ-008 (AC-007-1, AC-008-2): ②モード切替時にゲームをリセットし、該当ハイスコア表示を更新すること。"""
        self.mock_engine.score = 500
        self.mock_engine.combo = 3
        self.mock_engine.remaining_sec = 12.5
        self.mock_engine.reset.reset_mock()

        self.window.mode_combo.setCurrentIndex(1)  # "shooting"

        self.mock_engine.reset.assert_called_once_with("shooting", "easy")
        self.assertIn("1850", self.window.highscore_label.text())
        self.assertEqual(self.window.score_label.text(), "スコア: 0")
        self.assertEqual(self.window.combo_label.text(), "コンボ: 0")
        self.assertEqual(self.window.time_label.text(), "残り: 30.0秒")

    @_isolated_qt_test
    def test_req_007_req_008_difficulty_change_resets_engine_and_updates_highscore(self) -> None:
        """REQ-007, REQ-008 (AC-007-1, AC-008-2): ③難易度切替時にゲームをリセットし、該当ハイスコア表示を更新すること。"""
        self.mock_engine.score = 900
        self.mock_engine.combo = 5
        self.mock_engine.remaining_sec = 10.0
        self.mock_engine.reset.reset_mock()

        self.window.difficulty_combo.setCurrentIndex(2)  # "hard"

        self.mock_engine.reset.assert_called_once_with("whack", "hard")
        self.assertIn("3200", self.window.highscore_label.text())
        self.assertEqual(self.window.score_label.text(), "スコア: 0")
        self.assertEqual(self.window.combo_label.text(), "コンボ: 0")
        self.assertEqual(self.window.time_label.text(), "残り: 30.0秒")

    @_isolated_qt_test
    def test_req_007_req_008_with_real_game_engine_and_highscore_store(self) -> None:
        """REQ-007, REQ-008: 実 GameEngine + HighScoreStore でもモード・難易度切替時にリセットとハイスコア更新が行われること。"""
        from app.gui_window import MainWindow

        with tempfile.TemporaryDirectory() as tmp_dir:
            store = HighScoreStore(Path(tmp_dir) / "highscores.json")
            store.update_if_higher("shooting", "normal", 2400)
            real_engine = GameEngine(highscore_store=store)

            win = MainWindow(engine=real_engine)
            try:
                win.has_loaded_image = True
                win.start_button.click()
                self.assertTrue(real_engine.is_playing)

                win.mode_combo.setCurrentIndex(1)  # "shooting"
                self.assertFalse(real_engine.is_playing)
                self.assertEqual(real_engine.mode, "shooting")

                win.difficulty_combo.setCurrentIndex(1)  # "normal"
                self.assertEqual(real_engine.difficulty, "normal")
                self.assertIn("2400", win.highscore_label.text())
            finally:
                win.close()


def _run_worker_loop() -> None:
    """サブプロセス側のリクエスト処理ループ。"""
    initialized_classes: dict[str, type[unittest.TestCase]] = {}
    current_module = sys.modules[__name__]

    try:
        for raw_line in sys.stdin:
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            msg = json.loads(raw_line)
            if msg.get("quit"):
                break

            cls_name = msg["class"]
            method_name = msg["method"]
            cls = getattr(current_module, cls_name)
            if cls_name not in initialized_classes:
                cls.setUpClass()
                initialized_classes[cls_name] = cls

            case = cls(method_name)
            result = unittest.TestResult()
            case.run(result)

            if result.wasSuccessful():
                resp = {"ok": True, "kind": "ok", "traceback": ""}
            elif result.failures:
                resp = {
                    "ok": False,
                    "kind": "failure",
                    "traceback": result.failures[0][1],
                }
            else:
                resp = {
                    "ok": False,
                    "kind": "error",
                    "traceback": result.errors[0][1],
                }

            sys.stdout.write(_RESULT_PREFIX + json.dumps(resp) + "\n")
            sys.stdout.flush()
    finally:
        for cls in initialized_classes.values():
            cls.tearDownClass()


if __name__ == "__main__":
    if "--worker" in sys.argv:
        os.environ[_WORKER_ENV_FLAG] = "1"
        _run_worker_loop()
    else:
        unittest.main()
