"""app/gui_window.py — GUI・画面描画モジュール（DES-007, DES-008）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PyQt5.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import (
    QCloseEvent,
    QColor,
    QFont,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QShowEvent,
)
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.game_engine import GameEngine, WALL_MARGIN, WHACK_SLOT_CENTERS
from app.image_processor import TargetSprites, build_target_sprites, load_image

CANVAS_WIDTH = 720
CANVAS_HEIGHT = 520
LETTERBOX_COLOR = QColor(18, 22, 30)

TIMER_INTERVAL_MS = 50  # 20 FPS
DT_SEC = 0.05

LASER_COLOR = QColor(0, 255, 255)  # シアン RGB(0, 255, 255)
LASER_WIDTH = 4
LASER_DISPLAY_TICKS = 5  # 0.25秒 (@20FPS)

SHOOTING_GRID_STEP = 60

SCORE_BAR_FONT_PX = 18
COMBO_GAUGE_MAX = 10  # min(combo * 20, 200) の上限 (10コンボ = +200点 MAX)
RULE_GUIDE_TEXT = (
    "【ルール】通常(金枠): +100点＋コンボ ｜ "
    "ニセモノ(青枠): -150点＆コンボ0 ｜ "
    "強敵(王冠＋二重赤枠): 複数回ヒットで+500点"
)

IMAGE_FILE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.webp);;All Files (*)"


def _combo_gauge_tier(combo: int) -> int:
    """コンボ数に応じた視覚ティア (0: なし, 1: 1〜4, 2: 5〜9, 3: 10+ MAX) を返す。"""
    if combo <= 0:
        return 0
    if combo < 5:
        return 1
    if combo < COMBO_GAUGE_MAX:
        return 2
    return 3


def _combo_tier_palette(tier: int) -> tuple[str, str, str, str]:
    """ティア別の (border_hex, bg_hex, chunk_hex, text_hex) を返す。"""
    if tier == 0:
        return ("#546e7a", "#1c262b", "#607d8b", "#b0bec5")
    if tier == 1:
        return ("#00bcd4", "#10222e", "#00e5ff", "#4dd0e1")
    if tier == 2:
        return ("#fb8c00", "#26180c", "#ff9100", "#ffb74d")
    return ("#ffd700", "#2e2400", "#ffd700", "#ffd700")


def _combo_gauge_stylesheet(tier: int) -> str:
    """コンボティア別の縦置き大型 QProgressBar スタイルシートを返す。"""
    border, bg, chunk, fg = _combo_tier_palette(tier)
    return (
        f"QProgressBar {{"
        f" border: 3px solid {border};"
        f" border-radius: 8px;"
        f" background-color: {bg};"
        f" color: {fg};"
        f" font-weight: bold;"
        f" text-align: center;"
        f"}}"
        f"QProgressBar::chunk {{"
        f" background-color: {chunk};"
        f" border-radius: 5px;"
        f" margin: 1px;"
        f"}}"
    )


def _combo_panel_stylesheet(tier: int) -> str:
    """ゲーム画面右隣のコンボゲージ専用サイドパネルのスタイルシートを返す。"""
    border, _, _, _ = _combo_tier_palette(tier)
    panel_bg = "#282005" if tier >= 3 else "#141a24"
    border_px = 3 if tier >= 3 else 2
    return (
        f"QWidget#comboPanel {{"
        f" background-color: {panel_bg};"
        f" border: {border_px}px solid {border};"
        f" border-radius: 10px;"
        f"}}"
    )


def _combo_bonus_label_stylesheet(tier: int) -> str:
    """コンボボーナス加算値ラベルのスタイルシートを返す。"""
    _, _, _, text_color = _combo_tier_palette(tier)
    font_px = 19 if tier >= 3 else 18
    return (
        f"QLabel {{"
        f" color: {text_color};"
        f" font-size: {font_px}px;"
        f" font-weight: bold;"
        f" border: none;"
        f" background: transparent;"
        f"}}"
    )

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
    """ゲームキャンバスウィジェット（部品⑦ / DES-007）。"""

    clicked = pyqtSignal(float, float)

    def __init__(
        self,
        engine: Any = None,
        width: int = CANVAS_WIDTH,
        height: int = CANVAS_HEIGHT,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.logical_width: int = int(width)
        self.logical_height: int = int(height)
        self.setMinimumSize(self.logical_width, self.logical_height)
        self.resize(self.logical_width, self.logical_height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self._sprites: dict[str, QPixmap | None] = {
            "normal": None,
            "hit": None,
            "decoy": None,
            "boss": None,
        }
        self.laser_target: tuple[float, float] | None = None
        self.laser_remaining_ticks: int = 0

    def sizeHint(self) -> QSize:  # noqa: N802
        """初期・推奨サイズとして論理キャンバス寸法 (720×520) を返す。"""
        return QSize(self.logical_width, self.logical_height)

    def compute_viewport(self) -> tuple[float, float, float, float, float]:
        """現在のウィジェット寸法内で 720:520 縦横比を維持した最大中央ビューポート (offset_x, offset_y, view_w, view_h, scale) を返す（CR-005 / DES-007）。"""
        actual_w = max(1.0, float(self.width()))
        actual_h = max(1.0, float(self.height()))
        lw = float(self.logical_width)
        lh = float(self.logical_height)
        scale = min(actual_w / lw, actual_h / lh)
        view_w = lw * scale
        view_h = lh * scale
        offset_x = (actual_w - view_w) * 0.5
        offset_y = (actual_h - view_h) * 0.5
        return (offset_x, offset_y, view_w, view_h, scale)

    def widget_to_logical_pos(
        self,
        wx: float,
        wy: float,
    ) -> tuple[float, float] | None:
        """ウィジェット座標 (wx, wy) を論理座標 (0..720, 0..520) へ逆変換する。レターボックス余白外は None を返す（CR-005 / DES-007）。"""
        offset_x, offset_y, view_w, view_h, scale = self.compute_viewport()
        if scale <= 0.0:
            return None
        if (
            wx < offset_x
            or wx > offset_x + view_w
            or wy < offset_y
            or wy > offset_y + view_h
        ):
            return None
        lx = (wx - offset_x) / scale
        ly = (wy - offset_y) / scale
        lx = min(max(0.0, lx), float(self.logical_width))
        ly = min(max(0.0, ly), float(self.logical_height))
        return (lx, ly)

    def logical_to_widget_pos(
        self,
        lx: float,
        ly: float,
    ) -> tuple[float, float]:
        """論理座標 (lx, ly) を現在のビューポート上のウィジェット座標 (wx, wy) へ順変換する（CR-005 / DES-007）。"""
        offset_x, offset_y, _, _, scale = self.compute_viewport()
        return (offset_x + float(lx) * scale, offset_y + float(ly) * scale)

    def set_sprites(
        self,
        normal: QPixmap,
        hit: QPixmap,
        decoy: QPixmap,
        boss: QPixmap,
    ) -> None:
        """4種のターゲット QPixmap スプライトを設定して再描画する。"""
        self._sprites["normal"] = normal
        self._sprites["hit"] = hit
        self._sprites["decoy"] = decoy
        self._sprites["boss"] = boss
        self.update()

    def trigger_laser(self, target_x: float, target_y: float) -> None:
        """シューティングモードのレーザー演出を 5 tick (0.25秒) 開始する（AC-006-3）。"""
        self.laser_target = (float(target_x), float(target_y))
        self.laser_remaining_ticks = LASER_DISPLAY_TICKS
        self.update()

    def step_effects(self) -> None:
        """1 tick 分のキャンバス演出（レーザー寿命）を更新する。"""
        if self.laser_remaining_ticks > 0:
            self.laser_remaining_ticks -= 1
            if self.laser_remaining_ticks <= 0:
                self.laser_remaining_ticks = 0
                self.laser_target = None

    def clear_effects(self) -> None:
        """レーザー等のキャンバス一時演出をクリアする。"""
        self.laser_remaining_ticks = 0
        self.laser_target = None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """左クリック座標を論理座標へ逆変換して MainWindow へ通知する（レターボックス余白外は無視 / DES-007）。"""
        if event.button() == Qt.LeftButton:
            pos = event.pos()
            logical_pos = self.widget_to_logical_pos(float(pos.x()), float(pos.y()))
            if logical_pos is not None:
                self.clicked.emit(logical_pos[0], logical_pos[1])
        super().mousePressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802, ARG002
        """720:520 縦横比維持の中央ビューポート内にモード別背景・ターゲット群・強敵HPゲージ・レーザー・リザルトを描画する。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        offset_x, offset_y, view_w, view_h, scale = self.compute_viewport()
        if offset_x > 0.0 or offset_y > 0.0:
            painter.fillRect(self.rect(), LETTERBOX_COLOR)

        painter.save()
        painter.setClipRect(QRectF(offset_x, offset_y, view_w, view_h))
        if offset_x != 0.0 or offset_y != 0.0 or scale != 1.0:
            painter.translate(offset_x, offset_y)
            painter.scale(scale, scale)

        mode = getattr(self.engine, "mode", "whack") if self.engine is not None else "whack"
        if mode == "shooting":
            self._draw_shooting_background(painter)
        else:
            self._draw_whack_background(painter)

        targets = getattr(self.engine, "targets", []) if self.engine is not None else []
        for target in targets:
            self._draw_target(painter, target)

        if (
            mode == "shooting"
            and self.laser_remaining_ticks > 0
            and self.laser_target is not None
        ):
            self._draw_laser(painter, self.laser_target)

        if self._is_result_state():
            self._draw_result_overlay(painter)

        painter.restore()
        painter.end()

    def _is_result_state(self) -> bool:
        """終了・リザルト表示状態（not is_playing and remaining_sec <= 0.0）かを判定する。"""
        if self.engine is None:
            return False
        is_playing = bool(getattr(self.engine, "is_playing", False))
        remaining_sec = float(getattr(self.engine, "remaining_sec", 30.0))
        return (not is_playing) and (remaining_sec <= 0.0)

    def _draw_whack_background(self, painter: QPainter) -> None:
        """モグラたたきモードの芝生背景と 3×3 の穴を描画する（REQ-005）。"""
        logical_rect = QRect(0, 0, self.logical_width, self.logical_height)
        painter.fillRect(logical_rect, QColor(46, 92, 50))

        hole_fill = QColor(24, 34, 24)
        hole_rim_pen = QPen(QColor(95, 138, 98), 3)
        painter.setPen(hole_rim_pen)
        painter.setBrush(hole_fill)

        hole_w = 136
        hole_h = 52
        for hx, hy in WHACK_SLOT_CENTERS:
            painter.drawEllipse(
                QRect(hx - hole_w // 2, hy - hole_h // 2, hole_w, hole_h)
            )

    def _draw_shooting_background(self, painter: QPainter) -> None:
        """シューティングモードの暗色背景とグリッド・外周10px境界を描画する（REQ-006）。"""
        w = self.logical_width
        h = self.logical_height
        painter.fillRect(QRect(0, 0, w, h), QColor(15, 22, 38))

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, False)

        grid_pen = QPen(QColor(35, 52, 84), 1)
        painter.setPen(grid_pen)
        for x in range(SHOOTING_GRID_STEP, w, SHOOTING_GRID_STEP):
            painter.drawLine(x, 0, x, h)
        for y in range(SHOOTING_GRID_STEP, h, SHOOTING_GRID_STEP):
            painter.drawLine(0, y, w, y)

        border_pen = QPen(QColor(55, 80, 125), 1)
        painter.setPen(border_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(
            WALL_MARGIN,
            WALL_MARGIN,
            w - WALL_MARGIN * 2 - 1,
            h - WALL_MARGIN * 2 - 1,
        )
        painter.restore()

    def _select_target_pixmap(self, target: Any) -> QPixmap | None:
        if target.state == "hit":
            return self._sprites.get("hit")
        if target.kind == "boss":
            return self._sprites.get("boss")
        if target.kind == "decoy":
            return self._sprites.get("decoy")
        return self._sprites.get("normal")

    def _draw_target(self, painter: QPainter, target: Any) -> None:
        """単一ターゲット本体・active強敵のHPゲージ・hit時の増減スコアを描画する。"""
        r = int(round(target.radius))
        cx = int(round(target.x))
        cy = int(round(target.y))
        target_rect = QRect(cx - r, cy - r, r * 2, r * 2)

        pixmap = self._select_target_pixmap(target)
        if pixmap is not None and not pixmap.isNull():
            painter.drawPixmap(target_rect, pixmap)
        else:
            fallback_color = QColor(240, 200, 60)
            if target.state == "hit":
                fallback_color = QColor(220, 60, 60)
            elif target.kind == "decoy":
                fallback_color = QColor(70, 140, 245)
            elif target.kind == "boss":
                fallback_color = QColor(220, 70, 70)
            painter.setPen(QPen(QColor(255, 255, 255), 2))
            painter.setBrush(fallback_color)
            painter.drawEllipse(target_rect)

        # AC-004-2: 強敵が active の間は上部に残りHPゲージを描画
        if target.kind == "boss" and target.state == "active" and target.max_hp > 0:
            self._draw_boss_hp_gauge(painter, cx, cy, r, target.hp, target.max_hp)

        # AC-002-2: hit 状態ではダメージ画像とともに獲得/減点スコアを表示
        if target.state == "hit":
            self._draw_hit_score_text(painter, cx, cy, r, int(target.last_delta_score))

    def _draw_boss_hp_gauge(
        self,
        painter: QPainter,
        cx: int,
        cy: int,
        radius: int,
        hp: int,
        max_hp: int,
    ) -> None:
        bar_w = max(80, int(round(radius * 1.4)))
        bar_h = 10
        bar_x = cx - bar_w // 2
        bar_y = max(4, cy - radius - bar_h - 6)

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, False)

        # 外枠
        painter.setPen(QPen(QColor(220, 220, 220), 1))
        painter.setBrush(QColor(40, 40, 40))
        painter.drawRect(bar_x - 1, bar_y - 1, bar_w + 1, bar_h + 1)

        # 背景（空ゲージ）
        painter.fillRect(bar_x, bar_y, bar_w, bar_h, QColor(40, 40, 40))

        # 残りHP割合バー
        ratio = max(0.0, min(1.0, float(hp) / float(max_hp)))
        fill_w = int(round(bar_w * ratio))
        if fill_w > 0:
            painter.fillRect(bar_x, bar_y, fill_w, bar_h, QColor(235, 50, 50))

        painter.restore()

    def _draw_hit_score_text(
        self,
        painter: QPainter,
        cx: int,
        cy: int,
        radius: int,
        delta_score: int,
    ) -> None:
        text = f"+{delta_score}" if delta_score >= 0 else str(delta_score)
        text_rect = QRect(cx - 75, max(2, cy - radius - 28), 150, 24)

        painter.save()
        font = QFont()
        font.setPointSize(12)
        font.setBold(True)
        painter.setFont(font)

        color = QColor(255, 235, 59) if delta_score >= 0 else QColor(255, 110, 110)
        painter.setPen(color)
        painter.drawText(text_rect, Qt.AlignCenter, text)
        painter.restore()

    def _draw_laser(
        self,
        painter: QPainter,
        laser_target: tuple[float, float],
    ) -> None:
        """画面下部中央 (W // 2, H) からクリック座標までシアン色・幅4pxのレーザーを描画する（AC-006-3）。"""
        origin = QPoint(self.logical_width // 2, self.logical_height)
        end = QPoint(int(round(laser_target[0])), int(round(laser_target[1])))

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, False)
        pen = QPen(LASER_COLOR, LASER_WIDTH, Qt.SolidLine, Qt.FlatCap)
        painter.setPen(pen)
        painter.drawLine(origin, end)
        painter.restore()

    def _draw_result_overlay(self, painter: QPainter) -> None:
        """終了状態（RESULT）のリザルトオーバーレイを描画する（AC-005-4, AC-006-5 / DES-007）。"""
        w = self.logical_width
        h = self.logical_height
        score = int(getattr(self.engine, "score", 0))
        max_combo = int(getattr(self.engine, "max_combo", 0))
        is_new_highscore = bool(getattr(self.engine, "is_new_highscore", False))

        painter.save()

        # キャンバス全体の半透明暗転ヴェール
        painter.fillRect(QRect(0, 0, w, h), QColor(0, 0, 0, 155))

        # 中央リザルトパネル
        panel_w = 480
        panel_h = 310
        panel_x = (w - panel_w) // 2
        panel_y = (h - panel_h) // 2
        panel_rect = QRect(panel_x, panel_y, panel_w, panel_h)

        painter.setPen(QPen(QColor(255, 215, 0), 3))
        painter.setBrush(QColor(20, 28, 45, 235))
        painter.drawRoundedRect(panel_rect, 14, 14)

        # 見出し
        title_font = QFont()
        title_font.setPixelSize(26)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(
            QRect(panel_x, panel_y + 18, panel_w, 36),
            Qt.AlignCenter,
            "TIME UP!  リザルト",
        )

        # ハイスコア更新時のみ NEW HIGH SCORE! バッジを表示
        if is_new_highscore:
            badge_font = QFont()
            badge_font.setPixelSize(20)
            badge_font.setBold(True)
            painter.setFont(badge_font)
            painter.setPen(QColor(255, 215, 0))
            painter.drawText(
                QRect(panel_x, panel_y + 62, panel_w, 30),
                Qt.AlignCenter,
                "NEW HIGH SCORE!",
            )

        # 最終スコア
        score_font = QFont()
        score_font.setPixelSize(28)
        score_font.setBold(True)
        painter.setFont(score_font)
        painter.setPen(QColor(255, 245, 160))
        painter.drawText(
            QRect(panel_x, panel_y + 112, panel_w, 40),
            Qt.AlignCenter,
            f"最終スコア: {score}",
        )

        # 最大コンボ数
        combo_font = QFont()
        combo_font.setPixelSize(20)
        combo_font.setBold(True)
        painter.setFont(combo_font)
        painter.setPen(QColor(130, 225, 255))
        painter.drawText(
            QRect(panel_x, panel_y + 168, panel_w, 32),
            Qt.AlignCenter,
            f"最大コンボ: {max_combo}",
        )

        # リトライ案内
        retry_font = QFont()
        retry_font.setPixelSize(16)
        retry_font.setBold(True)
        painter.setFont(retry_font)
        painter.setPen(QColor(220, 230, 245))
        painter.drawText(
            QRect(panel_x, panel_y + 240, panel_w, 30),
            Qt.AlignCenter,
            "⑤「ゲーム開始！」ボタンでもう一度プレイ",
        )

        painter.restore()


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
        self._loaded_bgr: np.ndarray | None = None
        self._last_combo_tier: int | None = None
        self._initial_aspect_adjusted: bool = False

        self.game_timer = QTimer(self)
        self.game_timer.setInterval(TIMER_INTERVAL_MS)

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

        # ⑥ ステータス・スコア表示バー（スコア・ハイスコア・コンボ・残り時間は 18px 太字強調）
        status_layout = QHBoxLayout()
        status_layout.setSpacing(12)
        self.status_label = QLabel("画像状態: 未選択", self)
        self.score_label = QLabel("スコア: 0", self)
        self.highscore_label = QLabel("ハイスコア: 0", self)
        self.combo_label = QLabel("コンボ: 0", self)
        self.time_label = QLabel("残り: 30.0秒", self)

        score_bar_font = QFont()
        score_bar_font.setPixelSize(SCORE_BAR_FONT_PX)
        score_bar_font.setBold(True)
        for metric_label in (
            self.score_label,
            self.highscore_label,
            self.combo_label,
            self.time_label,
        ):
            metric_label.setFont(score_bar_font)

        status_layout.addWidget(self.status_label, stretch=1)
        status_layout.addWidget(self.score_label)
        status_layout.addWidget(self.highscore_label)
        status_layout.addWidget(self.combo_label)
        status_layout.addWidget(self.time_label)

        root_layout.addLayout(status_layout)

        # 常時表示の1行ルールガイドラベル（CR-002 / DES-008）
        self.rule_guide_label = QLabel(RULE_GUIDE_TEXT, self)
        self.rule_guide_label.setWordWrap(False)
        root_layout.addWidget(self.rule_guide_label)

        # ⑦ ゲームキャンバス ＋ 右側・大型縦置きコンボゲージパネル（CR-005, CR-006 / DES-007, DES-008）
        game_area_layout = QHBoxLayout()
        game_area_layout.setSpacing(10)

        self.canvas = GameCanvas(
            engine=self.engine,
            width=CANVAS_WIDTH,
            height=CANVAS_HEIGHT,
            parent=self,
        )
        game_area_layout.addWidget(self.canvas, stretch=1)

        self.combo_panel = QWidget(self)
        self.combo_panel.setObjectName("comboPanel")
        self.combo_panel.setAttribute(Qt.WA_StyledBackground, True)
        self.combo_panel.setFixedWidth(108)
        self.combo_panel.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

        combo_panel_layout = QVBoxLayout(self.combo_panel)
        combo_panel_layout.setContentsMargins(10, 10, 10, 10)
        combo_panel_layout.setSpacing(6)

        self.combo_title_label = QLabel("コンボ\nボーナス", self.combo_panel)
        self.combo_title_label.setAlignment(Qt.AlignCenter)
        self.combo_title_label.setStyleSheet(
            "QLabel { color: #cfd8dc; font-size: 13px; font-weight: bold;"
            " border: none; background: transparent; }"
        )
        combo_panel_layout.addWidget(self.combo_title_label)

        self.combo_bonus_label = QLabel("+0", self.combo_panel)
        self.combo_bonus_label.setAlignment(Qt.AlignCenter)
        combo_panel_layout.addWidget(self.combo_bonus_label)

        self.combo_gauge = QProgressBar(self.combo_panel)
        self.combo_gauge.setOrientation(Qt.Vertical)
        self.combo_gauge.setRange(0, COMBO_GAUGE_MAX)
        self.combo_gauge.setValue(0)
        self.combo_gauge.setTextVisible(False)
        self.combo_gauge.setFixedWidth(52)
        self.combo_gauge.setMinimumHeight(340)
        self.combo_gauge.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        combo_panel_layout.addWidget(
            self.combo_gauge,
            stretch=1,
            alignment=Qt.AlignHCenter,
        )

        self.combo_step_label = QLabel(f"0 / {COMBO_GAUGE_MAX}", self.combo_panel)
        self.combo_step_label.setAlignment(Qt.AlignCenter)
        self.combo_step_label.setStyleSheet(
            "QLabel { color: #eceff1; font-size: 13px; font-weight: bold;"
            " border: none; background: transparent; }"
        )
        combo_panel_layout.addWidget(self.combo_step_label)

        game_area_layout.addWidget(self.combo_panel, stretch=0)
        root_layout.addLayout(game_area_layout, stretch=1)

    def _connect_signals(self) -> None:
        self.load_image_button.clicked.connect(self.on_load_image_clicked)
        self.start_button.clicked.connect(self.on_start_clicked)
        self.mode_combo.currentIndexChanged.connect(self.on_mode_or_difficulty_changed)
        self.difficulty_combo.currentIndexChanged.connect(
            self.on_mode_or_difficulty_changed
        )
        self.effect_combo.currentIndexChanged.connect(self.on_effect_changed)
        self.canvas.clicked.connect(self.on_canvas_clicked)
        self.game_timer.timeout.connect(self.on_game_tick)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        """初回表示時に上部バー横幅でキャンバスが横長になっている場合、720:520 比率に初期高さを自動調整する（CR-005 / DES-008）。"""
        super().showEvent(event)
        if self._initial_aspect_adjusted:
            return
        self._initial_aspect_adjusted = True

        if self.isMaximized() or self.isFullScreen():
            return

        central = self.centralWidget()
        if central is not None and central.layout() is not None:
            central.layout().activate()

        canvas_w = self.canvas.width()
        canvas_h = self.canvas.height()
        if (
            canvas_w > self.canvas.logical_width
            and canvas_h <= self.canvas.logical_height
        ):
            ideal_canvas_h = int(
                round(
                    canvas_w
                    * float(self.canvas.logical_height)
                    / float(self.canvas.logical_width)
                )
            )
            overhead_h = max(0, self.height() - canvas_h)
            target_win_h = ideal_canvas_h + overhead_h

            screen = self.screen() or QApplication.primaryScreen()
            if screen is not None:
                avail_h = screen.availableGeometry().height()
                max_win_h = max(self.height(), avail_h - 40)
                target_win_h = min(target_win_h, max_win_h)

            if target_win_h > self.height():
                self.resize(self.width(), target_win_h)
                if central is not None and central.layout() is not None:
                    central.layout().activate()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        """ウィンドウ終了時にゲームループタイマーを確実に停止する。"""
        if self.game_timer.isActive():
            self.game_timer.stop()
        super().closeEvent(event)

    def current_mode(self) -> str:
        """現在選択されているモード識別子（'whack' / 'shooting'）を返す。"""
        return str(self.mode_combo.currentData())

    def current_difficulty(self) -> str:
        """現在選択されている難易度識別子（'easy' / 'normal' / 'hard'）を返す。"""
        return str(self.difficulty_combo.currentData())

    def current_effect(self) -> str:
        """現在選択されているヒットエフェクト識別子（'mosaic' / 'warp' / 'edge'）を返す。"""
        return str(self.effect_combo.currentData())

    def _apply_target_sprites(self, sprites: TargetSprites) -> None:
        """TargetSprites の RGBA 配列群を QPixmap に変換してキャンバスへ反映する。"""
        self.canvas.set_sprites(
            normal=rgba_array_to_qpixmap(sprites.normal_rgba),
            hit=rgba_array_to_qpixmap(sprites.hit_rgba),
            decoy=rgba_array_to_qpixmap(sprites.decoy_rgba),
            boss=rgba_array_to_qpixmap(sprites.boss_rgba),
        )

    def on_load_image_clicked(self) -> None:
        """①「画像を貼り付ける」ボタン押下時にファイル選択ダイアログを開く（REQ-001 / DES-008）。"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "ターゲット画像を選択",
            "",
            IMAGE_FILE_FILTER,
        )
        if not file_path:
            return
        self.load_target_image(file_path)

    def load_target_image(self, file_path: str | Path) -> bool:
        """指定パスの画像を読み込んで4種スプライトを生成・設定する（ValueError時は警告復帰）。"""
        try:
            bgr_img = load_image(file_path)
            sprites = build_target_sprites(bgr_img, effect_type=self.current_effect())
        except ValueError as exc:
            QMessageBox.warning(
                self,
                "画像読み込みエラー",
                f"画像を読み込めませんでした。\n{exc}",
            )
            return False

        if self.game_timer.isActive() or getattr(self.engine, "is_playing", False):
            self.game_timer.stop()
            self.canvas.clear_effects()
            self.engine.reset(self.current_mode(), self.current_difficulty())
            self.update_status_bar()

        self._loaded_bgr = bgr_img
        self.has_loaded_image = True
        self._apply_target_sprites(sprites)

        if sprites.face_detected:
            self.status_label.setText("画像状態: 顔を自動検出して切り抜きました！")
        else:
            self.status_label.setText("画像状態: 画像中央を切り抜きました")

        return True

    def on_effect_changed(self) -> None:
        """④ヒット画像処理プルダウン変更時に読み込み済み画像からスプライトを再生成する（DES-008）。"""
        if not self.has_loaded_image or self._loaded_bgr is None:
            return
        sprites = build_target_sprites(
            self._loaded_bgr,
            effect_type=self.current_effect(),
        )
        self._apply_target_sprites(sprites)

    def on_start_clicked(self) -> None:
        """⑤「ゲーム開始！」押下時のハンドラ（AC-001-4, NFR-001-2）。"""
        if not self.has_loaded_image:
            QMessageBox.warning(self, "画像未選択", "画像を選択してください")
            return

        self.canvas.clear_effects()
        self.engine.start_game(self.current_mode(), self.current_difficulty())
        self.game_timer.start(TIMER_INTERVAL_MS)
        self.update_status_bar()
        self.canvas.update()

    def on_mode_or_difficulty_changed(self) -> None:
        """②モード・③難易度切替時のリセットおよびハイスコア更新ハンドラ（REQ-007, REQ-008）。"""
        if self.game_timer.isActive():
            self.game_timer.stop()
        self.canvas.clear_effects()
        self.engine.reset(self.current_mode(), self.current_difficulty())
        self.update_status_bar()
        self.canvas.update()

    def on_canvas_clicked(self, x: float, y: float) -> None:
        """⑦キャンバス左クリック時の当たり判定・レーザー発射・表示更新ハンドラ（DES-007）。"""
        if not self.engine.is_playing:
            return

        if self.engine.mode == "shooting":
            self.canvas.trigger_laser(x, y)

        self.engine.handle_click(x, y)
        self.update_status_bar()
        self.canvas.update()

    def on_game_tick(self) -> None:
        """20FPS (50ms) ごとのゲーム状態・演出更新ハンドラ（NFR-001-2）。"""
        self.engine.tick(DT_SEC)
        self.canvas.step_effects()
        self.update_status_bar()
        if not self.engine.is_playing and self.game_timer.isActive():
            self.game_timer.stop()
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
        self._update_combo_gauge(int(combo))
        self.time_label.setText(f"残り: {remaining_sec:.1f}秒")

    def _update_combo_gauge(self, combo: int) -> None:
        """コンボ数に応じて右側大型縦置きコンボゲージ (0〜10)・ボーナス表記・段階色を更新する（CR-004, CR-006）。"""
        clamped = min(max(0, combo), COMBO_GAUGE_MAX)
        self.combo_gauge.setValue(clamped)

        if combo >= COMBO_GAUGE_MAX:
            self.combo_gauge.setFormat("MAX +200!")
            self.combo_bonus_label.setText("MAX!\n+200")
            self.combo_step_label.setText(f"{COMBO_GAUGE_MAX} / {COMBO_GAUGE_MAX} MAX")
        else:
            bonus_text = f"+{clamped * 20}"
            self.combo_gauge.setFormat(bonus_text)
            self.combo_bonus_label.setText(bonus_text)
            self.combo_step_label.setText(f"{clamped} / {COMBO_GAUGE_MAX}")

        tier = _combo_gauge_tier(combo)
        if tier != self._last_combo_tier:
            self._last_combo_tier = tier
            self.combo_gauge.setStyleSheet(_combo_gauge_stylesheet(tier))
            self.combo_panel.setStyleSheet(_combo_panel_stylesheet(tier))
            self.combo_bonus_label.setStyleSheet(_combo_bonus_label_stylesheet(tier))
