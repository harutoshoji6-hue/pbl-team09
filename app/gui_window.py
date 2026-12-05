"""app/gui_window.py — GUI・画面描画モジュール（DES-007, DES-008）。"""

from __future__ import annotations

from typing import Any

import numpy as np
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.game_engine import GameEngine

CANVAS_WIDTH = 720
CANVAS_HEIGHT = 520

MODE_OPTIONS: list[tuple[str, str]] = [
    ("モグラたたきモード", "whack"),
    ("シューティングモード", "shooting"),
]

DIFFICULTY_OPTIONS: list[tuple[str, str]] = [
    ("初級", "easy"),
    ("中級", "normal"),
    ("上級", "hard"),
]

EFFECT_OPTIONS: list[tuple[str, str]] = [
    ("モザイク＋赤フラッシュ", "mosaic"),
    ("膨張歪み", "warp"),
    ("劇画エッジ化", "edge"),
]


def rgba_array_to_qpixmap(rgba: np.ndarray) -> QPixmap:
    """RGBA (H, W, 4) uint8 の NumPy 配列を QPixmap に変換する。"""
    if not isinstance(rgba, np.ndarray):
        raise ValueError("rgba must be a numpy.ndarray")
    if rgba.ndim != 3 or rgba.shape[2] != 4:
        raise ValueError(f"rgba must have shape (H, W, 4), got {rgba.shape}")
    if rgba.shape[0] <= 0 or rgba.shape[1] <= 0:
        raise ValueError(f"rgba height and width must be positive, got {rgba.shape}")
    if rgba.dtype != np.uint8:
        raise ValueError(f"rgba dtype must be uint8, got {rgba.dtype}")

    contiguous = np.ascontiguousarray(rgba)
    height, width, _ = contiguous.shape
    bytes_per_line = width * 4
    qimage = QImage(
        contiguous.data,
        width,
        height,
        bytes_per_line,
        QImage.Format_RGBA8888,
    ).copy()
    return QPixmap.fromImage(qimage)


class GameCanvas(QWidget):
    """ゲームキャンバスウィジェット（部品⑦）。詳細描画は T-008 で実装する。"""

    def __init__(
        self,
        width: int = CANVAS_WIDTH,
        height: int = CANVAS_HEIGHT,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(width, height)


class MainWindow(QMainWindow):
    """フェイスバスター（Face Buster）のメインウィンドウ（DES-008）。"""

    def __init__(
        self,
        engine: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine if engine is not None else GameEngine()
        self.has_loaded_image: bool = False

        self.setWindowTitle("フェイスバスター（Face Buster）")
        self._init_ui()
        self._connect_signals()
        self.update_status_bar()

    def _init_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)

        root_layout = QVBoxLayout(central)

        # 上部コントロールバー（部品①〜⑤）
        controls_layout = QHBoxLayout()

        # ① 「画像を貼り付ける」ボタン
        self.load_image_button = QPushButton("画像を貼り付ける", self)
        controls_layout.addWidget(self.load_image_button)

        # ② モード切替プルダウン
        self.mode_combo = QComboBox(self)
        for label, value in MODE_OPTIONS:
            self.mode_combo.addItem(label, value)
        controls_layout.addWidget(self.mode_combo)

        # ③ 難易度切替プルダウン
        self.difficulty_combo = QComboBox(self)
        for label, value in DIFFICULTY_OPTIONS:
            self.difficulty_combo.addItem(label, value)
        controls_layout.addWidget(self.difficulty_combo)

        # ④ ヒット画像処理プルダウン
        self.effect_combo = QComboBox(self)
        for label, value in EFFECT_OPTIONS:
            self.effect_combo.addItem(label, value)
        controls_layout.addWidget(self.effect_combo)

        # ⑤ 「ゲーム開始！」ボタン
        self.start_button = QPushButton("ゲーム開始！", self)
        controls_layout.addWidget(self.start_button)

        root_layout.addLayout(controls_layout)

        # ⑥ ステータス・スコア表示バー
        status_layout = QHBoxLayout()
        self.status_label = QLabel("画像状態: 未選択", self)
        self.score_label = QLabel("スコア: 0", self)
        self.highscore_label = QLabel("ハイスコア: 0", self)
        self.combo_label = QLabel("コンボ: 0", self)
        self.time_label = QLabel("残り: 30.0秒", self)

        status_layout.addWidget(self.status_label, stretch=1)
        status_layout.addWidget(self.score_label)
        status_layout.addWidget(self.highscore_label)
        status_layout.addWidget(self.combo_label)
        status_layout.addWidget(self.time_label)

        root_layout.addLayout(status_layout)

        # ⑦ ゲームキャンバス
        self.canvas = GameCanvas(CANVAS_WIDTH, CANVAS_HEIGHT, parent=self)
        root_layout.addWidget(self.canvas)

    def _connect_signals(self) -> None:
        self.start_button.clicked.connect(self.on_start_clicked)
        self.mode_combo.currentIndexChanged.connect(self.on_mode_or_difficulty_changed)
        self.difficulty_combo.currentIndexChanged.connect(
            self.on_mode_or_difficulty_changed
        )

    def current_mode(self) -> str:
        """現在選択されているモード識別子（'whack' / 'shooting'）を返す。"""
        return str(self.mode_combo.currentData())

    def current_difficulty(self) -> str:
        """現在選択されている難易度識別子（'easy' / 'normal' / 'hard'）を返す。"""
        return str(self.difficulty_combo.currentData())

    def current_effect(self) -> str:
        """現在選択されているヒットエフェクト識別子（'mosaic' / 'warp' / 'edge'）を返す。"""
        return str(self.effect_combo.currentData())

    def on_start_clicked(self) -> None:
        """⑤「ゲーム開始！」押下時のハンドラ（AC-001-4）。"""
        if not self.has_loaded_image:
            QMessageBox.warning(self, "画像未選択", "画像を選択してください")
            return

        self.engine.start_game(self.current_mode(), self.current_difficulty())
        self.update_status_bar()

    def on_mode_or_difficulty_changed(self) -> None:
        """②モード・③難易度切替時のリセットおよびハイスコア更新ハンドラ（REQ-007, REQ-008）。"""
        self.engine.reset(self.current_mode(), self.current_difficulty())
        self.update_status_bar()
        self.canvas.update()

    def update_status_bar(self) -> None:
        """⑥ステータス・スコア表示バーを現在のエンジン状態と同期する。"""
        score = self.engine.score
        combo = self.engine.combo
        remaining_sec = self.engine.remaining_sec
        highscore = self.engine.get_current_highscore()

        self.score_label.setText(f"スコア: {score}")
        self.highscore_label.setText(f"ハイスコア: {highscore}")
        self.combo_label.setText(f"コンボ: {combo}")
        self.time_label.setText(f"残り: {remaining_sec:.1f}秒")
