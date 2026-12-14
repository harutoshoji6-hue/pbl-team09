"""tests/test_gui_window.py — MainWindow / GameCanvas (DES-007, DES-008 / T-007, T-008) の単体テスト。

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

from app.game_engine import GameEngine, HighScoreStore, TargetEntity, WHACK_SLOT_CENTERS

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
    engine.max_combo = 0
    engine.is_new_highscore = False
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
        engine.max_combo = 0
        engine.is_new_highscore = False
        engine.remaining_sec = 30.0
        engine.is_playing = False
        engine.targets = []

    def _start_game(mode: str, difficulty: str, duration_sec: float = 30.0) -> None:
        engine.mode = mode
        engine.difficulty = difficulty
        engine.score = 0
        engine.combo = 0
        engine.max_combo = 0
        engine.is_new_highscore = False
        engine.remaining_sec = duration_sec
        engine.is_playing = True
        engine.targets = []

    def _get_current_highscore() -> int:
        return scores.get((engine.mode, engine.difficulty), 0)

    engine.reset.side_effect = _reset
    engine.start_game.side_effect = _start_game
    engine.get_current_highscore.side_effect = _get_current_highscore
    return engine


def _make_solid_pixmap(r: int, g: int, b: int, size: int = 160) -> Any:
    """テスト用の単色不透明 QPixmap を作成する（ワーカー内専用）。"""
    from app.gui_window import rgba_array_to_qpixmap

    arr = np.zeros((size, size, 4), dtype=np.uint8)
    arr[:, :] = [r, g, b, 255]
    return rgba_array_to_qpixmap(arr)


def _render_widget_to_qimage(widget: Any) -> Any:
    """QWidget を QImage (RGB32) にオフスクリーン描画して返す（ワーカー内専用）。"""
    from PyQt5.QtGui import QImage

    if widget.parentWidget() is not None:
        top = widget.window()
        if top is not None:
            top.ensurePolished()
            central = getattr(top, "centralWidget", lambda: None)()
            if central is not None and central.layout() is not None:
                central.layout().activate()
            elif top.layout() is not None:
                top.layout().activate()

    img = QImage(widget.width(), widget.height(), QImage.Format_RGB32)
    widget.render(img)
    return img


def _logical_px(canvas: Any, lx: float, ly: float) -> tuple[int, int]:
    """論理キャンバス座標 (lx, ly) を現在のウィジェット上の整数ピクセル座標へ変換する。"""
    wx, wy = canvas.logical_to_widget_pos(lx, ly)
    return (int(round(wx)), int(round(wy)))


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


class TestGameCanvasRender(unittest.TestCase):
    """T-008: GameCanvas の描画（3x3穴・射撃グリッド・描画順・強敵HPゲージ・ダメージ表示・レーザー）および20FPSタイマー制御のテスト。"""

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

        self.tmp_dir = tempfile.TemporaryDirectory()
        store = HighScoreStore(Path(self.tmp_dir.name) / "highscores.json")
        self.engine = GameEngine(highscore_store=store)
        self.window = MainWindow(engine=self.engine)
        self.window.has_loaded_image = True

        self.window.canvas.set_sprites(
            normal=_make_solid_pixmap(0, 220, 0),
            hit=_make_solid_pixmap(255, 40, 40),
            decoy=_make_solid_pixmap(30, 80, 255),
            boss=_make_solid_pixmap(200, 0, 200),
        )

    def tearDown(self) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) == "1":
            if hasattr(self, "window"):
                self.window.game_timer.stop()
                self.window.close()
            if hasattr(self, "tmp_dir"):
                self.tmp_dir.cleanup()

    @_isolated_qt_test
    def test_req_005_whack_canvas_renders_3x3_holes(self) -> None:
        """REQ-005, DES-007: モグラたたきモードで3x3の9箇所の穴が背景と異なる色で描画されること。"""
        self.engine.reset("whack", "easy")
        img = _render_widget_to_qimage(self.window.canvas)

        bg = img.pixelColor(*_logical_px(self.window.canvas, 20, 20))
        bg_rgb = (bg.red(), bg.green(), bg.blue())

        for hx, hy in WHACK_SLOT_CENTERS:
            hole_c = img.pixelColor(*_logical_px(self.window.canvas, hx, hy))
            hole_rgb = (hole_c.red(), hole_c.green(), hole_c.blue())
            self.assertNotEqual(
                hole_rgb,
                bg_rgb,
                f"Expected hole at ({hx}, {hy}) to differ from lawn background",
            )

    @_isolated_qt_test
    def test_req_006_shooting_canvas_renders_grid(self) -> None:
        """REQ-006, DES-007: シューティングモードで背景と射撃場グリッド線が描画されること。"""
        img_whack = _render_widget_to_qimage(self.window.canvas)
        whack_bg = img_whack.pixelColor(*_logical_px(self.window.canvas, 25, 25))

        self.window.mode_combo.setCurrentIndex(1)  # "shooting"
        img_shoot = _render_widget_to_qimage(self.window.canvas)
        shoot_cell = img_shoot.pixelColor(*_logical_px(self.window.canvas, 25, 25))

        self.assertNotEqual(
            (whack_bg.red(), whack_bg.green(), whack_bg.blue()),
            (shoot_cell.red(), shoot_cell.green(), shoot_cell.blue()),
        )

        # キャンバス内部に背景セル色と異なるグリッド線ピクセルが存在することを確認
        cell_rgb = (shoot_cell.red(), shoot_cell.green(), shoot_cell.blue())
        x_start, y_row = _logical_px(self.window.canvas, 20, 100)
        x_end, _ = _logical_px(self.window.canvas, 700, 100)
        found_grid_line = any(
            (
                img_shoot.pixelColor(x, y_row).red(),
                img_shoot.pixelColor(x, y_row).green(),
                img_shoot.pixelColor(x, y_row).blue(),
            )
            != cell_rgb
            for x in range(x_start, x_end)
        )
        self.assertTrue(found_grid_line, "Expected shooting grid lines to be rendered")

    @_isolated_qt_test
    def test_req_006_ac_006_2_targets_drawn_front_to_back_order(self) -> None:
        """REQ-006 (AC-006-2), DES-007: engine.targets の先頭→末尾順に描画され、重なり時は末尾が最前面に表示されること。"""
        self.engine.start_game("shooting", "easy")
        self.window.game_timer.stop()

        decoy_entity = TargetEntity(
            slot_index=None,
            x=300.0,
            y=250.0,
            vx=0.0,
            vy=0.0,
            radius=50,
            size_tier="medium",
            kind="decoy",
            hp=1,
            max_hp=1,
            state="active",
            remaining_ticks=40,
        )
        normal_entity = TargetEntity(
            slot_index=None,
            x=300.0,
            y=250.0,
            vx=0.0,
            vy=0.0,
            radius=50,
            size_tier="medium",
            kind="normal",
            hp=1,
            max_hp=1,
            state="active",
            remaining_ticks=40,
        )

        # decoy(先頭=奥) → normal(末尾=最前面)
        self.engine.targets = [decoy_entity, normal_entity]
        img1 = _render_widget_to_qimage(self.window.canvas)
        c1 = img1.pixelColor(*_logical_px(self.window.canvas, 300, 250))
        self.assertEqual((c1.red(), c1.green(), c1.blue()), (0, 220, 0))

        # normal(先頭=奥) → decoy(末尾=最前面)
        self.engine.targets = [normal_entity, decoy_entity]
        img2 = _render_widget_to_qimage(self.window.canvas)
        c2 = img2.pixelColor(*_logical_px(self.window.canvas, 300, 250))
        self.assertEqual((c2.red(), c2.green(), c2.blue()), (30, 80, 255))

    @_isolated_qt_test
    def test_req_004_ac_004_2_active_boss_draws_hp_gauge_and_updates_on_damage(self) -> None:
        """REQ-004 (AC-004-2), DES-007: active な強敵の上部に残りHPゲージが描画され、HP減少でゲージ表示が減少すること。"""
        self.engine.start_game("shooting", "normal")
        self.window.game_timer.stop()

        boss = TargetEntity(
            slot_index=None,
            x=360.0,
            y=260.0,
            vx=0.0,
            vy=0.0,
            radius=75,
            size_tier="boss",
            kind="boss",
            hp=4,
            max_hp=4,
            state="active",
            remaining_ticks=80,
        )
        self.engine.targets = [boss]

        img_full = _render_widget_to_qimage(self.window.canvas)
        gauge_y = int(round(boss.y - boss.radius - 11))
        left_full = img_full.pixelColor(
            *_logical_px(self.window.canvas, 360 - 30, gauge_y)
        )
        right_full = img_full.pixelColor(
            *_logical_px(self.window.canvas, 360 + 30, gauge_y)
        )
        self.assertGreater(left_full.red(), 180)
        self.assertGreater(right_full.red(), 180)

        # HPを 1/4 に減らすと右側は空ゲージ色に変化し、左側は赤系のまま残る
        boss.hp = 1
        img_damaged = _render_widget_to_qimage(self.window.canvas)
        left_dmg = img_damaged.pixelColor(
            *_logical_px(self.window.canvas, 360 - 40, gauge_y)
        )
        right_dmg = img_damaged.pixelColor(
            *_logical_px(self.window.canvas, 360 + 30, gauge_y)
        )
        self.assertGreater(left_dmg.red(), 180)
        self.assertLess(right_dmg.red(), 100)

    @_isolated_qt_test
    def test_req_002_ac_002_2_hit_target_renders_hit_sprite_and_delta_score_text(self) -> None:
        """REQ-002 (AC-002-2), DES-007: hit 状態のターゲットにダメージ画像とスコア増減テキスト（+120 / -150）が描画されること。"""
        from PyQt5.QtGui import QPainter

        self.engine.start_game("whack", "easy")
        self.window.game_timer.stop()

        hit_normal = TargetEntity(
            slot_index=0,
            x=140.0,
            y=120.0,
            vx=0.0,
            vy=0.0,
            radius=65,
            size_tier="large",
            kind="normal",
            hp=0,
            max_hp=1,
            state="hit",
            remaining_ticks=8,
            last_delta_score=120,
        )
        hit_decoy = TargetEntity(
            slot_index=1,
            x=360.0,
            y=120.0,
            vx=0.0,
            vy=0.0,
            radius=65,
            size_tier="large",
            kind="decoy",
            hp=0,
            max_hp=1,
            state="hit",
            remaining_ticks=8,
            last_delta_score=-150,
        )
        self.engine.targets = [hit_normal, hit_decoy]

        drawn_texts: list[str] = []
        orig_draw_text = QPainter.drawText

        def _spy_draw_text(painter: QPainter, *args: Any, **kwargs: Any) -> Any:
            for arg in args:
                if isinstance(arg, str):
                    drawn_texts.append(arg)
            return orig_draw_text(painter, *args, **kwargs)

        with patch.object(QPainter, "drawText", _spy_draw_text):
            img = _render_widget_to_qimage(self.window.canvas)

        # hit スプライト色 (255, 40, 40) が描画されていること
        center_px = img.pixelColor(*_logical_px(self.window.canvas, 140, 145))
        self.assertEqual((center_px.red(), center_px.green(), center_px.blue()), (255, 40, 40))

        self.assertIn("+120", drawn_texts)
        self.assertIn("-150", drawn_texts)

    @_isolated_qt_test
    def test_req_006_ac_006_3_shooting_click_renders_cyan_laser_4px_for_5_ticks(self) -> None:
        """REQ-006 (AC-006-3), DES-007: 射撃モード左クリックで下部中央からクリック位置へシアン色RGB(0,255,255)・幅4pxのレーザーを5tick描画すること。"""
        from PyQt5.QtCore import QEvent, QPoint, Qt
        from PyQt5.QtGui import QMouseEvent
        from PyQt5.QtWidgets import QApplication

        self.window.mode_combo.setCurrentIndex(1)  # "shooting"
        # レイアウト確定後のビューポート座標を取得
        _render_widget_to_qimage(self.window.canvas)
        click_wx, click_wy = _logical_px(self.window.canvas, 360, 200)

        # 待機中（is_playing == False）の左クリックではレーザーが出ないことを確認
        idle_left_press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPoint(click_wx, click_wy),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        self.assertFalse(self.engine.is_playing)
        QApplication.sendEvent(self.window.canvas, idle_left_press)
        self.assertEqual(self.window.canvas.laser_remaining_ticks, 0)

        self.window.start_button.click()
        self.window.game_timer.stop()
        self.engine.targets.clear()

        # 右クリックではレーザーが出ないことを確認
        right_press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPoint(click_wx, click_wy),
            Qt.RightButton,
            Qt.RightButton,
            Qt.NoModifier,
        )
        QApplication.sendEvent(self.window.canvas, right_press)
        self.assertEqual(self.window.canvas.laser_remaining_ticks, 0)

        # 左クリック (論理 360, 200) -> 画面下中央 (論理 360, 520) から垂直レーザー発射
        left_press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPoint(click_wx, click_wy),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        QApplication.sendEvent(self.window.canvas, left_press)
        self.assertEqual(self.window.canvas.laser_remaining_ticks, 5)

        img = _render_widget_to_qimage(self.window.canvas)
        scan_cx, scan_y = _logical_px(self.window.canvas, 360, 350)
        cyan_xs = [
            x
            for x in range(scan_cx - 10, scan_cx + 10)
            if (
                img.pixelColor(x, scan_y).red(),
                img.pixelColor(x, scan_y).green(),
                img.pixelColor(x, scan_y).blue(),
            )
            == (0, 255, 255)
        ]
        self.assertEqual(len(cyan_xs), 4, f"Expected 4px wide cyan laser, got xs={cyan_xs}")

        # 4 tick 経過時点ではまだ残り 1 tick なので描画継続
        for _ in range(4):
            self.engine.targets.clear()
            self.window.on_game_tick()
        self.assertEqual(self.window.canvas.laser_remaining_ticks, 1)
        img_tick4 = _render_widget_to_qimage(self.window.canvas)
        px_tick4 = img_tick4.pixelColor(cyan_xs[0], scan_y)
        self.assertEqual((px_tick4.red(), px_tick4.green(), px_tick4.blue()), (0, 255, 255))

        # 5 tick 目で 0 になり消滅
        self.engine.targets.clear()
        self.window.on_game_tick()
        self.assertEqual(self.window.canvas.laser_remaining_ticks, 0)
        img_tick5 = _render_widget_to_qimage(self.window.canvas)
        px_tick5 = img_tick5.pixelColor(cyan_xs[0], scan_y)
        self.assertNotEqual((px_tick5.red(), px_tick5.green(), px_tick5.blue()), (0, 255, 255))

    @_isolated_qt_test
    def test_nfr_001_2_timer_50ms_loop_starts_ticks_and_stops_on_reset_or_timeup(self) -> None:
        """NFR-001 (NFR-001-2), REQ-005, REQ-008: 50ms(20FPS) QTimer が開始・tick更新・切替停止・0.0秒終了停止を行うこと。"""
        self.assertEqual(self.window.game_timer.interval(), 50)
        self.assertFalse(self.window.game_timer.isActive())

        self.window.start_button.click()
        self.assertTrue(self.window.game_timer.isActive())
        self.assertTrue(self.engine.is_playing)

        # 1 tick (0.05秒) 進めると残り時間が 29.95 -> 表示 30.0 / 29.9 に更新される
        self.window.on_game_tick()
        self.assertAlmostEqual(self.engine.remaining_sec, 29.95, places=3)

        # モード切替時はタイマーが停止する
        self.window.mode_combo.setCurrentIndex(1)
        self.assertFalse(self.window.game_timer.isActive())
        self.assertFalse(self.engine.is_playing)

        # 再開し、残り時間 0.05 秒から 1 tick 進めて 0.0 秒に到達するとタイマー停止＆ハイスコア反映
        self.window.start_button.click()
        self.assertTrue(self.window.game_timer.isActive())
        self.engine.score = 1500
        self.engine.remaining_sec = 0.05
        self.window.on_game_tick()

        self.assertEqual(self.engine.remaining_sec, 0.0)
        self.assertFalse(self.engine.is_playing)
        self.assertFalse(self.window.game_timer.isActive())
        self.assertEqual(self.window.time_label.text(), "残り: 0.0秒")
        self.assertIn("1500", self.window.highscore_label.text())


class TestAppEntryAndWiring(unittest.TestCase):
    """T-009: app/main.py 起動・画像読込（正常/非顔/ValueError復帰）・エフェクト切替・GameEngine 実連携のテスト。"""

    @classmethod
    def setUpClass(cls) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) == "1":
            from PyQt5.QtWidgets import QApplication

            app = QApplication.instance()
            cls.app = app if app is not None else QApplication([])

    def setUp(self) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) != "1":
            return
        import random
        from app.gui_window import MainWindow

        self.tmp_dir = tempfile.TemporaryDirectory()
        self.highscore_path = Path(self.tmp_dir.name) / "highscores.json"
        self.store = HighScoreStore(self.highscore_path)
        self.engine = GameEngine(rng=random.Random(7), highscore_store=self.store)
        self.window = MainWindow(engine=self.engine)

    def tearDown(self) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) == "1":
            if hasattr(self, "window"):
                self.window.game_timer.stop()
                self.window.close()
            if hasattr(self, "tmp_dir"):
                self.tmp_dir.cleanup()

    @_isolated_qt_test
    def test_req_001_nfr_002_main_entry_launches_and_shows_window(self) -> None:
        """REQ-001, NFR-002 (DES-008): app.main.main() が MainWindow を生成・表示してイベントループを開始すること。"""
        from PyQt5.QtWidgets import QApplication
        from app.gui_window import MainWindow
        import app.main as app_main

        shown_windows: list[MainWindow] = []
        orig_show = MainWindow.show

        def _spy_show(win: MainWindow) -> None:
            shown_windows.append(win)
            orig_show(win)

        with (
            patch.object(MainWindow, "show", _spy_show),
            patch.object(QApplication, "exec_", return_value=0) as mock_exec,
        ):
            ret = app_main.main()
            self.assertIsNone(ret)
            self.assertEqual(len(shown_windows), 1)
            mock_exec.assert_called_once()
            shown_windows[0].close()

    @_isolated_qt_test
    def test_req_001_ac_001_1_ac_001_2_load_face_image_via_dialog_sets_sprites_and_status(self) -> None:
        """REQ-001 (AC-001-1, AC-001-2): ①で顔画像（日本語パス含む）を選択すると4種スプライト生成・顔検出ステータス更新・has_loaded_image=True になること。"""
        import shutil

        src_face = _REPO_ROOT / "data" / "test_images" / "faces" / "face_01.png"
        jp_face = Path(self.tmp_dir.name) / "ターゲット顔画像.png"
        shutil.copyfile(src_face, jp_face)

        with patch(
            "app.gui_window.QFileDialog.getOpenFileName",
            return_value=(str(jp_face), "Images (*)"),
        ):
            self.window.load_image_button.click()

        self.assertTrue(self.window.has_loaded_image)
        self.assertIn("顔", self.window.status_label.text())
        for key in ("normal", "hit", "decoy", "boss"):
            pix = self.window.canvas._sprites[key]
            self.assertIsNotNone(pix)
            assert pix is not None
            self.assertFalse(pix.isNull())
            self.assertEqual((pix.width(), pix.height()), (160, 160))

    @_isolated_qt_test
    def test_req_001_ac_001_3_load_non_face_image_sets_center_crop_status(self) -> None:
        """REQ-001 (AC-001-3): ①で非顔画像を選択したとき、エラーにならず中央切り抜きステータスとスプライトが設定されること。"""
        non_face = _REPO_ROOT / "data" / "test_images" / "non_faces" / "non_face_01.png"

        with patch(
            "app.gui_window.QFileDialog.getOpenFileName",
            return_value=(str(non_face), "Images (*)"),
        ):
            self.window.load_image_button.click()

        self.assertTrue(self.window.has_loaded_image)
        self.assertIn("画像中央を切り抜きました", self.window.status_label.text())
        self.assertIsNotNone(self.window.canvas._sprites["normal"])

    @_isolated_qt_test
    def test_req_001_ac_001_4_invalid_file_shows_warning_and_preserves_state(self) -> None:
        """REQ-001 (AC-001-4), DES-008: 破損ファイル・非画像選択時に警告ダイアログを表示し、クラッシュせず元の状態を維持すること。"""
        bad_file = Path(self.tmp_dir.name) / "broken_image.png"
        bad_file.write_bytes(b"not_a_valid_image_binary")

        # キャンセル時（空文字列）は何も起きず初期状態を維持
        with (
            patch("app.gui_window.QFileDialog.getOpenFileName", return_value=("", "")),
            patch("app.gui_window.QMessageBox.warning") as mock_warn_cancel,
        ):
            self.window.load_image_button.click()
            mock_warn_cancel.assert_not_called()
        self.assertFalse(self.window.has_loaded_image)

        # INIT 状態で破損ファイルを選択 -> 警告表示＆has_loaded_image=False のまま維持
        with (
            patch(
                "app.gui_window.QFileDialog.getOpenFileName",
                return_value=(str(bad_file), "Images (*)"),
            ),
            patch("app.gui_window.QMessageBox.warning") as mock_warn_init,
        ):
            self.window.load_image_button.click()
            mock_warn_init.assert_called_once()
        self.assertFalse(self.window.has_loaded_image)

        # READY 状態（有効画像読込済み）で破損ファイルを選択 -> 警告表示＆READY状態・既存スプライト維持
        valid_face = _REPO_ROOT / "data" / "test_images" / "faces" / "face_01.png"
        with patch(
            "app.gui_window.QFileDialog.getOpenFileName",
            return_value=(str(valid_face), "Images (*)"),
        ):
            self.window.load_image_button.click()
        self.assertTrue(self.window.has_loaded_image)
        prev_status = self.window.status_label.text()
        prev_normal_pix = self.window.canvas._sprites["normal"]

        with (
            patch(
                "app.gui_window.QFileDialog.getOpenFileName",
                return_value=(str(bad_file), "Images (*)"),
            ),
            patch("app.gui_window.QMessageBox.warning") as mock_warn_ready,
        ):
            self.window.load_image_button.click()
            mock_warn_ready.assert_called_once()

        self.assertTrue(self.window.has_loaded_image)
        self.assertEqual(self.window.status_label.text(), prev_status)
        self.assertIs(self.window.canvas._sprites["normal"], prev_normal_pix)

    @_isolated_qt_test
    def test_req_002_ac_002_1_effect_combo_change_regenerates_hit_sprite(self) -> None:
        """REQ-002 (AC-002-1), DES-008: ④ヒット処理プルダウン変更時に読み込み済み画像から hit スプライトが再生成されること。"""
        from PyQt5.QtGui import QImage

        # 画像未読込状態で切り替えてもエラーにならない
        self.window.effect_combo.setCurrentIndex(1)
        self.window.effect_combo.setCurrentIndex(0)

        face_path = _REPO_ROOT / "data" / "test_images" / "faces" / "face_01.png"
        with patch(
            "app.gui_window.QFileDialog.getOpenFileName",
            return_value=(str(face_path), "Images (*)"),
        ):
            self.window.load_image_button.click()

        def _hit_bytes() -> bytes:
            pix = self.window.canvas._sprites["hit"]
            assert pix is not None
            qimg = pix.toImage().convertToFormat(QImage.Format_RGBA8888)
            ptr = qimg.bits()
            ptr.setsize(qimg.byteCount())
            return bytes(ptr)

        mosaic_bytes = _hit_bytes()

        self.window.effect_combo.setCurrentIndex(1)  # "warp"
        warp_bytes = _hit_bytes()
        self.assertNotEqual(mosaic_bytes, warp_bytes)

        self.window.effect_combo.setCurrentIndex(2)  # "edge"
        edge_bytes = _hit_bytes()
        self.assertNotEqual(warp_bytes, edge_bytes)
        self.assertNotEqual(mosaic_bytes, edge_bytes)

        # プレイ中（M-04）に④ヒット処理を切り替えてもゲームが停止・リセットされないことを確認
        self.window.start_button.click()
        self.assertTrue(self.engine.is_playing)
        self.assertTrue(self.window.game_timer.isActive())
        self.engine.score = 300
        self.window.effect_combo.setCurrentIndex(0)  # "mosaic"
        self.assertTrue(self.engine.is_playing)
        self.assertTrue(self.window.game_timer.isActive())
        self.assertEqual(self.engine.score, 300)
        self.assertEqual(_hit_bytes(), mosaic_bytes)

        # プレイ中に①で新しい有効画像を読み込んだ場合はタイマー停止・リセットして待機中に戻ることを確認
        face2_path = _REPO_ROOT / "data" / "test_images" / "faces" / "face_02.png"
        with patch(
            "app.gui_window.QFileDialog.getOpenFileName",
            return_value=(str(face2_path), "Images (*)"),
        ):
            self.window.load_image_button.click()
        self.assertFalse(self.engine.is_playing)
        self.assertFalse(self.window.game_timer.isActive())
        self.assertEqual(self.engine.score, 0)

    @_isolated_qt_test
    def test_req_001_to_req_008_end_to_end_real_engine_wiring(self) -> None:
        """REQ-001〜REQ-008, DES-007, DES-008: 画像読込→開始→出現ターゲットのクリック撃破→時間終了＆ハイスコア保存まで実連携が動作すること。"""
        from PyQt5.QtCore import QEvent, QPoint, Qt
        from PyQt5.QtGui import QMouseEvent
        from PyQt5.QtWidgets import QApplication

        face_path = _REPO_ROOT / "data" / "test_images" / "faces" / "face_01.png"
        with patch(
            "app.gui_window.QFileDialog.getOpenFileName",
            return_value=(str(face_path), "Images (*)"),
        ):
            self.window.load_image_button.click()

        self.window.start_button.click()
        self.window.game_timer.stop()
        self.assertTrue(self.engine.is_playing)

        # 通常ターゲットが1体以上出現するまで tick を進める
        normal_target = None
        for _ in range(100):
            self.window.on_game_tick()
            for t in reversed(self.engine.targets):
                if t.state == "active" and t.kind == "normal":
                    normal_target = t
                    break
            if normal_target is not None:
                break

        self.assertIsNotNone(normal_target, "Expected a normal target to spawn")
        assert normal_target is not None

        click_ev = QMouseEvent(
            QEvent.MouseButtonPress,
            QPoint(int(round(normal_target.x)), int(round(normal_target.y))),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        QApplication.sendEvent(self.window.canvas, click_ev)

        self.assertEqual(normal_target.state, "hit")
        self.assertEqual(normal_target.remaining_ticks, 8)
        self.assertGreater(self.engine.score, 0)
        self.assertIn(str(self.engine.score), self.window.score_label.text())
        final_score = self.engine.score

        # 残り時間を 0.05 秒にして1 tick 進めるとゲーム終了＆ハイスコア JSON へ保存される
        self.engine.remaining_sec = 0.05
        self.window.game_timer.start(50)
        self.window.on_game_tick()

        self.assertFalse(self.engine.is_playing)
        self.assertFalse(self.window.game_timer.isActive())
        self.assertEqual(self.store.get("whack", "easy"), final_score)
        self.assertTrue(self.highscore_path.is_file())


class TestResultAndGuideUI(unittest.TestCase):
    """T-014 (CR-002): リザルトオーバーレイ・スコア18px太字強調・常時1行ルールガイドUIのテスト。"""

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

        self.tmp_dir = tempfile.TemporaryDirectory()
        self.store = HighScoreStore(Path(self.tmp_dir.name) / "highscores.json")
        self.engine = GameEngine(highscore_store=self.store)
        self.window = MainWindow(engine=self.engine)
        self.window.has_loaded_image = True

    def tearDown(self) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) == "1":
            if hasattr(self, "window"):
                self.window.game_timer.stop()
                self.window.close()
            if hasattr(self, "tmp_dir"):
                self.tmp_dir.cleanup()

    @_isolated_qt_test
    def test_req_005_req_006_score_bar_labels_use_18px_bold_font(self) -> None:
        """REQ-005, REQ-006, REQ-008 (CR-002 / DES-008): ⑥バーのスコア・ハイスコア・コンボ・残り時間が18px以上の太字で表示されること。"""
        for label in (
            self.window.score_label,
            self.window.highscore_label,
            self.window.combo_label,
            self.window.time_label,
        ):
            font = label.font()
            self.assertTrue(font.bold(), f"Expected bold font on {label.text()!r}")
            self.assertGreaterEqual(
                font.pixelSize(),
                18,
                f"Expected >= 18px font on {label.text()!r}, got {font.pixelSize()}",
            )

    @_isolated_qt_test
    def test_req_003_req_004_req_005_always_visible_rule_guide_label(self) -> None:
        """REQ-003, REQ-004, REQ-005 (CR-002 / DES-008): 常時表示の1行ルールガイドラベルが配置され、720x520キャンバス寸法が維持されること。"""
        from PyQt5.QtWidgets import QLabel

        self.assertTrue(hasattr(self.window, "rule_guide_label"))
        guide = self.window.rule_guide_label
        self.assertIsInstance(guide, QLabel)
        self.assertFalse(guide.isHidden())
        self.assertFalse(guide.wordWrap())

        text = guide.text()
        for keyword in (
            "通常",
            "金枠",
            "100",
            "コンボ",
            "ニセモノ",
            "青枠",
            "-150",
            "強敵",
            "王冠",
            "赤枠",
            "500",
        ):
            self.assertIn(keyword, text)

        self.assertEqual(self.window.canvas.width(), 720)
        self.assertEqual(self.window.canvas.height(), 520)

    @_isolated_qt_test
    def test_req_005_ac_005_4_result_overlay_not_shown_before_or_during_play(self) -> None:
        """REQ-005 (AC-005-4), DES-007: 待機中（remaining_sec=30.0）およびプレイ中はリザルトオーバーレイが描画されないこと。"""
        from PyQt5.QtGui import QPainter

        drawn_texts: list[str] = []
        orig_draw_text = QPainter.drawText

        def _spy_draw_text(painter: QPainter, *args: Any, **kwargs: Any) -> Any:
            for arg in args:
                if isinstance(arg, str):
                    drawn_texts.append(arg)
            return orig_draw_text(painter, *args, **kwargs)

        with patch.object(QPainter, "drawText", _spy_draw_text):
            # 待機中 (is_playing=False, remaining_sec=30.0)
            _render_widget_to_qimage(self.window.canvas)

            # プレイ中 (is_playing=True, remaining_sec=12.0)
            self.engine.start_game("whack", "easy")
            self.engine.remaining_sec = 12.0
            _render_widget_to_qimage(self.window.canvas)

        joined = " | ".join(drawn_texts)
        self.assertNotIn("もう一度プレイ", joined)
        self.assertNotIn("NEW HIGH SCORE!", joined)

    @_isolated_qt_test
    def test_req_005_ac_005_4_req_006_ac_006_5_result_overlay_with_new_highscore(self) -> None:
        """REQ-005 (AC-005-4), REQ-006 (AC-006-5), DES-007: 0.0秒終了かつハイスコア更新時に、最終スコア・最大コンボ・NEW HIGH SCORE!・リトライ案内が描画されること。"""
        from PyQt5.QtGui import QPainter

        img_ready = _render_widget_to_qimage(self.window.canvas)
        ready_px = img_ready.pixelColor(*_logical_px(self.window.canvas, 360, 260))

        # 実 GameEngine で 2連ヒット後に空振り（combo=0 でも max_combo=2 が保持される）して時間切れ終了
        self.engine.start_game("shooting", "easy")
        for idx in range(2):
            self.engine.targets.append(
                TargetEntity(
                    slot_index=None,
                    x=200.0 + idx * 120.0,
                    y=220.0,
                    vx=0.0,
                    vy=0.0,
                    radius=50,
                    size_tier="large",
                    kind="normal",
                    hp=1,
                    max_hp=1,
                    state="active",
                    remaining_ticks=40,
                )
            )
            self.engine.handle_click(200.0 + idx * 120.0, 220.0)

        # 空振りで現在コンボが0になっても max_combo=2 が残る
        self.engine.handle_click(10.0, 10.0)
        self.assertEqual(self.engine.combo, 0)
        self.assertEqual(self.engine.max_combo, 2)
        expected_score = self.engine.score
        self.assertGreater(expected_score, 0)

        self.engine.remaining_sec = 0.05
        self.window.on_game_tick()
        self.assertFalse(self.engine.is_playing)
        self.assertEqual(self.engine.remaining_sec, 0.0)
        self.assertTrue(self.engine.is_new_highscore)

        drawn_texts: list[str] = []
        orig_draw_text = QPainter.drawText

        def _spy_draw_text(painter: QPainter, *args: Any, **kwargs: Any) -> Any:
            for arg in args:
                if isinstance(arg, str):
                    drawn_texts.append(arg)
            return orig_draw_text(painter, *args, **kwargs)

        with patch.object(QPainter, "drawText", _spy_draw_text):
            img_result = _render_widget_to_qimage(self.window.canvas)

        result_px = img_result.pixelColor(*_logical_px(self.window.canvas, 360, 260))
        self.assertNotEqual(
            (ready_px.red(), ready_px.green(), ready_px.blue()),
            (result_px.red(), result_px.green(), result_px.blue()),
            "Expected semi-transparent result overlay panel to change canvas center pixels",
        )

        joined = " | ".join(drawn_texts)
        self.assertIn(str(expected_score), joined)
        self.assertIn("最大コンボ: 2", joined)
        self.assertIn("NEW HIGH SCORE!", joined)
        self.assertIn("ゲーム開始！", joined)
        self.assertIn("もう一度プレイ", joined)

    @_isolated_qt_test
    def test_req_005_ac_005_4_req_006_ac_006_5_result_overlay_without_new_highscore_and_clears_on_restart(
        self,
    ) -> None:
        """REQ-005 (AC-005-4), REQ-006 (AC-006-5), DES-007: ハイスコア未更新時は NEW HIGH SCORE! を表示せず、再スタートでオーバーレイが消えること。"""
        from PyQt5.QtGui import QPainter

        self.store.update_if_higher("whack", "easy", 5000)
        self.engine.start_game("whack", "easy")
        self.engine.score = 420
        self.engine.max_combo = 3
        self.engine.remaining_sec = 0.05
        self.window.on_game_tick()

        self.assertFalse(self.engine.is_playing)
        self.assertFalse(self.engine.is_new_highscore)

        drawn_texts: list[str] = []
        orig_draw_text = QPainter.drawText

        def _spy_draw_text(painter: QPainter, *args: Any, **kwargs: Any) -> Any:
            for arg in args:
                if isinstance(arg, str):
                    drawn_texts.append(arg)
            return orig_draw_text(painter, *args, **kwargs)

        with patch.object(QPainter, "drawText", _spy_draw_text):
            _render_widget_to_qimage(self.window.canvas)

        joined = " | ".join(drawn_texts)
        self.assertIn("420", joined)
        self.assertIn("最大コンボ: 3", joined)
        self.assertNotIn("NEW HIGH SCORE!", joined)
        self.assertIn("もう一度プレイ", joined)

        # ⑤「ゲーム開始！」押下で再スタートするとオーバーレイが解除される
        drawn_texts.clear()
        self.window.start_button.click()
        self.window.game_timer.stop()
        with patch.object(QPainter, "drawText", _spy_draw_text):
            _render_widget_to_qimage(self.window.canvas)

        self.assertNotIn("もう一度プレイ", " | ".join(drawn_texts))


class TestComboGaugeUI(unittest.TestCase):
    """T-015 (CR-004): コンボボーナス進捗ゲージ UI（0〜10コンボ・段階色変化・MAX強調・0リセット）のテスト。"""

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

        self.tmp_dir = tempfile.TemporaryDirectory()
        store = HighScoreStore(Path(self.tmp_dir.name) / "highscores.json")
        self.engine = GameEngine(highscore_store=store)
        self.window = MainWindow(engine=self.engine)
        self.window.has_loaded_image = True

    def tearDown(self) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) == "1":
            if hasattr(self, "window"):
                self.window.game_timer.stop()
                self.window.close()
            if hasattr(self, "tmp_dir"):
                self.tmp_dir.cleanup()

    @_isolated_qt_test
    def test_req_005_req_006_combo_gauge_initialized_at_zero(self) -> None:
        """REQ-005 (AC-005-2), REQ-006 (AC-006-2), DES-008 (CR-004): 起動直後に combo_gauge (0〜10, 初期値0) が配置されること。"""
        from PyQt5.QtWidgets import QProgressBar

        self.assertTrue(hasattr(self.window, "combo_gauge"))
        gauge = self.window.combo_gauge
        self.assertIsInstance(gauge, QProgressBar)
        self.assertFalse(gauge.isHidden())
        self.assertEqual(gauge.minimum(), 0)
        self.assertEqual(gauge.maximum(), 10)
        self.assertEqual(gauge.value(), 0)
        self.assertIn("+0", gauge.format())
        self.assertEqual(self.window.canvas.width(), 720)
        self.assertEqual(self.window.canvas.height(), 520)

    @_isolated_qt_test
    def test_req_005_ac_005_2_combo_gauge_grows_changes_tier_color_and_clamps_at_10_max(
        self,
    ) -> None:
        """REQ-005 (AC-005-2), REQ-006 (AC-006-2), DES-008 (CR-004): コンボ増加でゲージ値・ボーナス表記・段階色が変化し、10以上でMAXクランプされること。"""
        gauge = self.window.combo_gauge
        style_zero = gauge.styleSheet()

        self.engine.combo = 3
        self.window.update_status_bar()
        self.assertEqual(gauge.value(), 3)
        self.assertIn("+60", gauge.format())
        style_low = gauge.styleSheet()
        self.assertNotEqual(style_zero, style_low)

        self.engine.combo = 6
        self.window.update_status_bar()
        self.assertEqual(gauge.value(), 6)
        self.assertIn("+120", gauge.format())
        style_mid = gauge.styleSheet()
        self.assertNotEqual(style_low, style_mid)

        self.engine.combo = 10
        self.window.update_status_bar()
        self.assertEqual(gauge.value(), 10)
        self.assertIn("MAX", gauge.format())
        self.assertIn("200", gauge.format())
        style_max = gauge.styleSheet()
        self.assertNotEqual(style_mid, style_max)

        # 10コンボ超（14コンボ）でもプログレスバー値は 10 にクランプされ MAX 表示を維持
        self.engine.combo = 14
        self.window.update_status_bar()
        self.assertEqual(gauge.value(), 10)
        self.assertIn("MAX", gauge.format())

    @_isolated_qt_test
    def test_req_005_ac_005_3_req_003_ac_003_2_combo_gauge_resets_to_zero_on_miss_decoy_or_reset(
        self,
    ) -> None:
        """REQ-005 (AC-005-3), REQ-003 (AC-003-2), DES-008 (CR-004): 実クリックヒットでゲージが伸び、空振り・ニセモノ・モード切替で 0 に戻ること。"""
        from PyQt5.QtCore import QEvent, QPoint, Qt
        from PyQt5.QtGui import QMouseEvent
        from PyQt5.QtWidgets import QApplication

        self.window.start_button.click()
        self.window.game_timer.stop()

        # 通常ターゲットを2回ヒット -> コンボ2・ゲージ2 (+40)
        for idx in range(2):
            self.engine.targets = [
                TargetEntity(
                    slot_index=idx,
                    x=140.0,
                    y=120.0,
                    vx=0.0,
                    vy=0.0,
                    radius=65,
                    size_tier="large",
                    kind="normal",
                    hp=1,
                    max_hp=1,
                    state="active",
                    remaining_ticks=30,
                )
            ]
            hit_click = QMouseEvent(
                QEvent.MouseButtonPress,
                QPoint(140, 120),
                Qt.LeftButton,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            QApplication.sendEvent(self.window.canvas, hit_click)

        self.assertEqual(self.window.combo_gauge.value(), 2)
        self.assertIn("+40", self.window.combo_gauge.format())

        # 空振りクリック -> ゲージ 0 (+0) にリセット
        self.engine.targets.clear()
        miss_click = QMouseEvent(
            QEvent.MouseButtonPress,
            QPoint(10, 10),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        QApplication.sendEvent(self.window.canvas, miss_click)
        self.assertEqual(self.window.combo_gauge.value(), 0)
        self.assertIn("+0", self.window.combo_gauge.format())

        # 再度コンボを積んでからニセモノをクリック -> ゲージ 0 にリセット
        self.engine.combo = 5
        self.window.update_status_bar()
        self.assertEqual(self.window.combo_gauge.value(), 5)

        self.engine.targets = [
            TargetEntity(
                slot_index=2,
                x=580.0,
                y=120.0,
                vx=0.0,
                vy=0.0,
                radius=65,
                size_tier="large",
                kind="decoy",
                hp=1,
                max_hp=1,
                state="active",
                remaining_ticks=30,
            )
        ]
        decoy_click = QMouseEvent(
            QEvent.MouseButtonPress,
            QPoint(580, 120),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        QApplication.sendEvent(self.window.canvas, decoy_click)
        self.assertEqual(self.window.combo_gauge.value(), 0)

        # モード切替リセット時にも 0 に戻ること
        self.engine.combo = 8
        self.window.update_status_bar()
        self.window.mode_combo.setCurrentIndex(1)
        self.assertEqual(self.window.combo_gauge.value(), 0)

    @_isolated_qt_test
    def test_req_005_req_006_combo_gauge_is_large_vertical_on_right_side_of_canvas(
        self,
    ) -> None:
        """REQ-005 (AC-005-2), REQ-006 (AC-006-2, AC-006-4), DES-008 (CR-006): combo_gauge が縦向き大型サイズで GameCanvas の右隣パネルに配置され、ウィンドウ拡大に連動して縦に伸びること。"""
        from PyQt5.QtCore import Qt
        from PyQt5.QtWidgets import QApplication, QLabel, QWidget

        gauge = self.window.combo_gauge
        self.assertEqual(gauge.orientation(), Qt.Vertical)
        self.assertFalse(gauge.isTextVisible())
        self.assertTrue(hasattr(self.window, "combo_panel"))
        self.assertTrue(hasattr(self.window, "combo_bonus_label"))
        self.assertTrue(hasattr(self.window, "combo_step_label"))
        self.assertIsInstance(self.window.combo_panel, QWidget)
        self.assertIsInstance(self.window.combo_bonus_label, QLabel)
        self.assertIsInstance(self.window.combo_step_label, QLabel)

        self.window.show()
        QApplication.processEvents()

        canvas_geom = self.window.canvas.geometry()
        panel_geom = self.window.combo_panel.geometry()

        # ゲーム画面の右側に並べて配置されていること
        self.assertGreaterEqual(panel_geom.left(), canvas_geom.right())
        self.assertLessEqual(abs(panel_geom.top() - canvas_geom.top()), 10)
        self.assertGreaterEqual(panel_geom.height(), 500)

        # 縦に大きく視認しやすい寸法であること
        self.assertGreaterEqual(gauge.width(), 44)
        self.assertGreaterEqual(gauge.height(), 340)
        self.assertGreater(gauge.height(), gauge.width() * 4)
        initial_gauge_h = gauge.height()

        # 上下の横書き太字ラベル（ボーナス加算値・段階表示）が連動して更新・リセットされること
        self.assertIn("+0", self.window.combo_bonus_label.text())
        self.assertEqual(self.window.combo_step_label.text(), "0 / 10")
        self.engine.combo = 4
        self.window.update_status_bar()
        self.assertIn("+80", self.window.combo_bonus_label.text())
        self.assertEqual(self.window.combo_step_label.text(), "4 / 10")
        self.engine.combo = 10
        self.window.update_status_bar()
        self.assertIn("MAX", self.window.combo_bonus_label.text())
        self.assertIn("200", self.window.combo_bonus_label.text())
        self.assertIn("10 / 10", self.window.combo_step_label.text())
        self.assertIn("MAX", self.window.combo_step_label.text())
        self.engine.combo = 0
        self.window.update_status_bar()
        self.assertIn("+0", self.window.combo_bonus_label.text())
        self.assertEqual(self.window.combo_step_label.text(), "0 / 10")

        # ウィンドウを大きくリサイズすると縦ゲージの高さもさらに大きく伸びること
        self.window.resize(1600, 1250)
        QApplication.processEvents()
        self.assertGreater(gauge.height(), initial_gauge_h)


class TestCanvasAspectRatioScaling(unittest.TestCase):
    """T-016 (CR-005): ウィンドウ最大化・リサイズ時の 720:520 縦横比維持中央拡大描画・クリック逆変換・余白無視のテスト。"""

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

        self.tmp_dir = tempfile.TemporaryDirectory()
        store = HighScoreStore(Path(self.tmp_dir.name) / "highscores.json")
        self.engine = GameEngine(highscore_store=store)
        self.window = MainWindow(engine=self.engine)
        self.window.has_loaded_image = True

    def tearDown(self) -> None:
        if os.environ.get(_WORKER_ENV_FLAG) == "1":
            if hasattr(self, "window"):
                self.window.game_timer.stop()
                self.window.close()
            if hasattr(self, "tmp_dir"):
                self.tmp_dir.cleanup()

    @_isolated_qt_test
    def test_req_005_req_006_nfr_001_canvas_expands_and_preserves_720x520_viewport(
        self,
    ) -> None:
        """REQ-005, REQ-006, NFR-001 (CR-005 / DES-007, DES-008): GameCanvas が最小720x520で伸縮可能であり、720:520 縦横比を維持した中央ビューポートを計算すること。"""
        from PyQt5.QtWidgets import QApplication, QSizePolicy

        canvas = self.window.canvas
        self.assertEqual(canvas.minimumWidth(), 720)
        self.assertEqual(canvas.minimumHeight(), 520)
        self.assertGreater(canvas.maximumWidth(), 720)
        self.assertGreater(canvas.maximumHeight(), 520)
        self.assertEqual(
            canvas.sizePolicy().horizontalPolicy(), QSizePolicy.Expanding
        )
        self.assertEqual(
            canvas.sizePolicy().verticalPolicy(), QSizePolicy.Expanding
        )

        # 初期サイズ (720, 520) では等倍 (scale=1.0, offset=(0, 0))
        self.assertEqual(
            canvas.compute_viewport(),
            (0.0, 0.0, 720.0, 520.0, 1.0),
        )

        # 横長に拡大 (1640x1040) -> scale=2.0, view=(1440, 1040), 左右余白 offset_x=100.0
        canvas.resize(1640, 1040)
        ox, oy, vw, vh, scale = canvas.compute_viewport()
        self.assertAlmostEqual(ox, 100.0)
        self.assertAlmostEqual(oy, 0.0)
        self.assertAlmostEqual(vw, 1440.0)
        self.assertAlmostEqual(vh, 1040.0)
        self.assertAlmostEqual(scale, 2.0)
        self.assertAlmostEqual(vw / vh, 720.0 / 520.0)

        # 縦長に拡大 (1440x1240) -> scale=2.0, view=(1440, 1040), 上下余白 offset_y=100.0
        canvas.resize(1440, 1240)
        ox2, oy2, vw2, vh2, scale2 = canvas.compute_viewport()
        self.assertAlmostEqual(ox2, 0.0)
        self.assertAlmostEqual(oy2, 100.0)
        self.assertAlmostEqual(vw2, 1440.0)
        self.assertAlmostEqual(vh2, 1040.0)
        self.assertAlmostEqual(scale2, 2.0)

        # MainWindow 自体を大きくリサイズした際に中央レイアウト内の canvas も連動拡大されること
        self.window.show()
        self.window.resize(1600, 1150)
        QApplication.processEvents()
        self.assertGreater(canvas.width(), 720)
        self.assertGreater(canvas.height(), 520)

    @_isolated_qt_test
    def test_req_005_req_006_scaled_canvas_renders_centered_viewport_and_letterbox(
        self,
    ) -> None:
        """REQ-005, REQ-006 (CR-005 / DES-007): 拡大リサイズ時にターゲット・背景が 720:520 ビューポート内へ拡大描画され、外側にレターボックス余白が描画されること。"""
        from PyQt5.QtWidgets import QApplication
        from app.gui_window import GameCanvas

        green_pix = _make_solid_pixmap(0, 220, 0)
        standalone_canvas = GameCanvas(engine=self.engine)
        standalone_canvas.set_sprites(green_pix, green_pix, green_pix, green_pix)

        self.engine.start_game("whack", "easy")
        self.engine.targets = [
            TargetEntity(
                slot_index=4,
                x=300.0,
                y=250.0,
                vx=0.0,
                vy=0.0,
                radius=40,
                size_tier="normal",
                kind="normal",
                hp=1,
                max_hp=1,
                state="active",
                remaining_ticks=30,
            )
        ]

        # 横長拡大: 1640x1040 -> offset_x=100, offset_y=0, scale=2.0
        standalone_canvas.resize(1640, 1040)
        img = _render_widget_to_qimage(standalone_canvas)
        self.assertEqual((img.width(), img.height()), (1640, 1040))

        # 論理座標 (300, 250) はウィジェット座標 (100 + 300*2, 250*2) = (700, 500) に拡大描画される
        target_px = img.pixelColor(700, 500)
        self.assertEqual(
            (target_px.red(), target_px.green(), target_px.blue()),
            (0, 220, 0),
        )

        # ビューポート内側の左上 (120, 40) はモグラたたき芝生色 (46, 92, 50)
        grass_px = img.pixelColor(120, 40)
        self.assertEqual(
            (grass_px.red(), grass_px.green(), grass_px.blue()),
            (46, 92, 50),
        )

        # ビューポート外側の左右レターボックス余白 (20, 500) / (1620, 500) は暗色余白であり芝生色ではない
        left_margin_px = img.pixelColor(20, 500)
        right_margin_px = img.pixelColor(1620, 500)
        self.assertNotEqual(
            (left_margin_px.red(), left_margin_px.green(), left_margin_px.blue()),
            (46, 92, 50),
        )
        self.assertEqual(
            (left_margin_px.red(), left_margin_px.green(), left_margin_px.blue()),
            (right_margin_px.red(), right_margin_px.green(), right_margin_px.blue()),
        )
        standalone_canvas.close()

        # MainWindow 拡大リサイズ時にも window.canvas 上の拡大座標へ正確に描画されること
        self.window.canvas.set_sprites(green_pix, green_pix, green_pix, green_pix)
        self.window.show()
        self.window.resize(1600, 1150)
        QApplication.processEvents()
        _, _, _, _, win_scale = self.window.canvas.compute_viewport()
        self.assertGreater(win_scale, 1.2)
        win_img = _render_widget_to_qimage(self.window.canvas)
        win_target_px = win_img.pixelColor(
            *_logical_px(self.window.canvas, 300, 250)
        )
        self.assertEqual(
            (win_target_px.red(), win_target_px.green(), win_target_px.blue()),
            (0, 220, 0),
        )

    @_isolated_qt_test
    def test_req_005_req_006_scaled_click_inverse_maps_to_logical_coords_and_ignores_letterbox(
        self,
    ) -> None:
        """REQ-005 (AC-005-2), REQ-006 (AC-006-2, AC-006-3), DES-007 (CR-005): 拡大表示時のクリック座標が論理座標へ逆変換されて当たり判定・レーザー終点と一致し、レターボックス余白クリックは無視されること。"""
        from PyQt5.QtCore import QEvent, QPoint, Qt
        from PyQt5.QtGui import QMouseEvent
        from PyQt5.QtWidgets import QApplication

        # シューティング・中級（空振りすると -20 点＆コンボ 0 になる設定）で開始
        self.window.mode_combo.setCurrentIndex(1)  # "shooting"
        self.window.difficulty_combo.setCurrentIndex(1)  # "normal"
        self.window.start_button.click()
        self.window.game_timer.stop()

        canvas = self.window.canvas
        # 1640x1040 -> offset_x=100.0, offset_y=0.0, scale=2.0
        canvas.resize(1640, 1040)

        # 座標逆変換メソッドの直接検証
        self.assertIsNone(canvas.widget_to_logical_pos(40.0, 240.0))
        self.assertIsNone(canvas.widget_to_logical_pos(1600.0, 240.0))
        mapped = canvas.widget_to_logical_pos(380.0, 240.0)
        self.assertIsNotNone(mapped)
        assert mapped is not None
        self.assertAlmostEqual(mapped[0], 140.0)
        self.assertAlmostEqual(mapped[1], 120.0)

        # 論理座標 (140, 120), radius=40 に通常ターゲットを配置（逆変換なしだと (380, 240) は完全に外れる）
        target = TargetEntity(
            slot_index=None,
            x=140.0,
            y=120.0,
            vx=0.0,
            vy=0.0,
            radius=40,
            size_tier="normal",
            kind="normal",
            hp=1,
            max_hp=1,
            state="active",
            remaining_ticks=40,
        )
        self.engine.targets = [target]

        # 拡大画面上のターゲット中心 (100 + 140*2, 120*2) = (380, 240) を左クリック -> ヒット＆論理終点へレーザー発射
        scaled_hit_ev = QMouseEvent(
            QEvent.MouseButtonPress,
            QPoint(380, 240),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        QApplication.sendEvent(canvas, scaled_hit_ev)

        self.assertEqual(target.state, "hit")
        self.assertEqual(self.engine.combo, 1)
        self.assertGreater(self.engine.score, 0)
        self.assertIsNotNone(canvas.laser_target)
        assert canvas.laser_target is not None
        self.assertAlmostEqual(canvas.laser_target[0], 140.0)
        self.assertAlmostEqual(canvas.laser_target[1], 120.0)

        # 左右レターボックス余白 (40, 240) および (1600, 240) をクリック -> 無視され、空振り減点・コンボリセット・レーザー発射が起きないこと
        canvas.clear_effects()
        score_after_hit = self.engine.score
        for margin_x in (40, 1600):
            margin_ev = QMouseEvent(
                QEvent.MouseButtonPress,
                QPoint(margin_x, 240),
                Qt.LeftButton,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            QApplication.sendEvent(canvas, margin_ev)

        self.assertEqual(self.engine.combo, 1)
        self.assertEqual(self.engine.score, score_after_hit)
        self.assertIsNone(canvas.laser_target)

    @_isolated_qt_test
    def test_req_005_req_006_initial_show_adjusts_window_height_to_eliminate_horizontal_letterbox(
        self,
    ) -> None:
        """REQ-005, REQ-006 (CR-005 / DES-008): 初回 show() 時に上部バーの横幅で canvas 幅が 720px を超える場合、初期ウィンドウ高さが 720:520 比率に自動調整されて左右黒帯余白がなくなること。"""
        from PyQt5.QtWidgets import QApplication

        # 低DPI環境でも確実に canvas.width() > 720 になるよう最低幅 900px を保証
        self.window.rule_guide_label.setMinimumWidth(900)
        self.window.show()
        QApplication.processEvents()

        canvas = self.window.canvas
        self.assertGreater(canvas.width(), 720)
        ox, oy, vw, vh, scale = canvas.compute_viewport()
        self.assertGreater(scale, 1.0)
        self.assertLess(
            ox,
            1.0,
            f"Expected horizontal letterbox margin < 1px on initial show, got ox={ox} (canvas={canvas.width()}x{canvas.height()})",
        )
        self.assertLess(
            oy,
            1.0,
            f"Expected vertical letterbox margin < 1px on initial show, got oy={oy} (canvas={canvas.width()}x{canvas.height()})",
        )
        self.assertAlmostEqual(vw / vh, 720.0 / 520.0, places=3)

        # 左端付近 (4, height // 2) もレターボックス黒帯ではなくモグラたたき芝生色 (46, 92, 50) であること
        img = _render_widget_to_qimage(canvas)
        left_edge_px = img.pixelColor(4, canvas.height() // 2)
        self.assertEqual(
            (left_edge_px.red(), left_edge_px.green(), left_edge_px.blue()),
            (46, 92, 50),
        )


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
