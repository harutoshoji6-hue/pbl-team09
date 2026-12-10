"""Game engine parameters, high score persistence, and core game loop (DES-004, DES-005, DES-006)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import random

VALID_MODES: tuple[str, ...] = ("whack", "shooting")
VALID_DIFFICULTIES: tuple[str, ...] = ("easy", "normal", "hard")

# モグラたたきモードの 3x3 穴中心座標 (design.md 3.1: x ∈ {140, 360, 580}, y ∈ {120, 275, 430})
WHACK_SLOT_CENTERS: tuple[tuple[int, int], ...] = tuple(
    (sx, sy) for sy in (120, 275, 430) for sx in (140, 360, 580)
)

HIT_DISPLAY_TICKS: int = 8  # 0.4秒間 (@20FPS = 50ms/tick)
WHACK_SPAWN_PROB: float = 0.25
SHOOTING_SPAWN_PROB: float = 0.30
WALL_MARGIN: int = 10


@dataclass(frozen=True)
class DifficultyParams:
    """難易度別ゲームパラメータセット (REQ-007 / DES-004)."""

    score_multiplier: float
    whack_normal_radius: int
    shooting_radii: tuple[int, int, int]
    boss_radius: int
    boss_hp: int
    max_active_whack: int
    max_active_shooting: int
    decoy_ratio: float
    boss_ratio: float
    whack_duration_sec: float
    shooting_duration_sec: float
    shooting_speed_range: tuple[float, float]
    miss_penalty: int


@dataclass
class TargetEntity:
    """モグラ・シューティング共通のターゲット状態データクラス (DES-006)."""

    slot_index: int | None
    x: float
    y: float
    vx: float
    vy: float
    radius: int
    size_tier: str
    kind: str
    hp: int
    max_hp: int
    state: str
    remaining_ticks: int
    last_delta_score: int = 0


@dataclass(frozen=True)
class ClickResult:
    """クリック当たり判定の結果データクラス (DES-006)."""

    outcome: str
    score_delta: int
    hit_target_pos: tuple[float, float] | None


_DIFFICULTY_MAP: dict[str, DifficultyParams] = {
    "easy": DifficultyParams(
        score_multiplier=1.0,
        whack_normal_radius=65,
        shooting_radii=(45, 58, 70),
        boss_radius=80,
        boss_hp=3,
        max_active_whack=2,
        max_active_shooting=3,
        decoy_ratio=0.10,
        boss_ratio=0.10,
        whack_duration_sec=1.5,
        shooting_duration_sec=3.0,
        shooting_speed_range=(3.5, 6.0),
        miss_penalty=0,
    ),
    "normal": DifficultyParams(
        score_multiplier=1.2,
        whack_normal_radius=60,
        shooting_radii=(40, 55, 65),
        boss_radius=75,
        boss_hp=4,
        max_active_whack=3,
        max_active_shooting=5,
        decoy_ratio=0.20,
        boss_ratio=0.15,
        whack_duration_sec=1.1,
        shooting_duration_sec=2.5,
        shooting_speed_range=(5.0, 8.5),
        miss_penalty=20,
    ),
    "hard": DifficultyParams(
        score_multiplier=1.5,
        whack_normal_radius=55,
        shooting_radii=(35, 48, 60),
        boss_radius=70,
        boss_hp=5,
        max_active_whack=4,
        max_active_shooting=6,
        decoy_ratio=0.30,
        boss_ratio=0.20,
        whack_duration_sec=0.8,
        shooting_duration_sec=2.0,
        shooting_speed_range=(7.0, 12.0),
        miss_penalty=50,
    ),
}


def get_difficulty_params(difficulty: str) -> DifficultyParams:
    """指定された難易度識別子 ('easy' / 'normal' / 'hard') に対応する DifficultyParams を返す."""
    if difficulty not in _DIFFICULTY_MAP:
        raise ValueError(f"Unknown difficulty: {difficulty!r}. Expected one of {VALID_DIFFICULTIES}.")
    return _DIFFICULTY_MAP[difficulty]


def _validate_mode_and_difficulty(mode: str, difficulty: str) -> None:
    if mode not in VALID_MODES:
        raise ValueError(f"Unknown mode: {mode!r}. Expected one of {VALID_MODES}.")
    if difficulty not in VALID_DIFFICULTIES:
        raise ValueError(f"Unknown difficulty: {difficulty!r}. Expected one of {VALID_DIFFICULTIES}.")


class HighScoreStore:
    """モード×難易度別ハイスコアのJSON保存・読込・破損復旧を行うクラス (REQ-008 / DES-005)."""

    def __init__(self, json_path: str | Path = "data/highscores.json") -> None:
        self._path = Path(json_path)
        self._scores: dict[str, dict[str, int]] = {
            m: {d: 0 for d in VALID_DIFFICULTIES} for m in VALID_MODES
        }
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return

        if not isinstance(raw, dict):
            return

        for mode in VALID_MODES:
            mode_dict = raw.get(mode)
            if not isinstance(mode_dict, dict):
                continue
            for diff in VALID_DIFFICULTIES:
                val = mode_dict.get(diff)
                if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
                    self._scores[mode][diff] = val

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(self._scores, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def get(self, mode: str, difficulty: str) -> int:
        """指定された mode × difficulty のハイスコア（0以上の整数）を返す."""
        _validate_mode_and_difficulty(mode, difficulty)
        return self._scores[mode][difficulty]

    def update_if_higher(self, mode: str, difficulty: str, score: int) -> bool:
        """既存ハイスコアを上回る場合のみ更新・JSON保存して True を返す."""
        _validate_mode_and_difficulty(mode, difficulty)
        current = self._scores[mode][difficulty]
        if score > current:
            self._scores[mode][difficulty] = int(score)
            self._save()
            return True
        return False


class GameEngine:
    """ゲーム進行・当たり判定・スコア計算エンジン (REQ-002〜REQ-008 / DES-006)."""

    def __init__(
        self,
        canvas_width: int = 720,
        canvas_height: int = 520,
        rng: random.Random | None = None,
        highscore_store: HighScoreStore | None = None,
    ) -> None:
        self.canvas_width: int = canvas_width
        self.canvas_height: int = canvas_height
        self.score: int = 0
        self.combo: int = 0
        self.max_combo: int = 0
        self.is_new_highscore: bool = False
        self.remaining_sec: float = 30.0
        self.is_playing: bool = False
        self.mode: str = "whack"
        self.difficulty: str = "easy"
        self.targets: list[TargetEntity] = []
        self.highscore_store: HighScoreStore = (
            highscore_store if highscore_store is not None else HighScoreStore()
        )
        self._rng: random.Random = rng if rng is not None else random.Random()

    def start_game(self, mode: str, difficulty: str, duration_sec: float = 30.0) -> None:
        """スコア・コンボ・残り時間を初期化してゲームを開始する."""
        _validate_mode_and_difficulty(mode, difficulty)
        self.mode = mode
        self.difficulty = difficulty
        self.score = 0
        self.combo = 0
        self.max_combo = 0
        self.is_new_highscore = False
        self.remaining_sec = float(duration_sec)
        self.targets.clear()
        self.is_playing = True

    def reset(self, mode: str, difficulty: str) -> None:
        """プレイ停止状態のまま指定モード・難易度で初期状態にリセットする."""
        _validate_mode_and_difficulty(mode, difficulty)
        self.mode = mode
        self.difficulty = difficulty
        self.score = 0
        self.combo = 0
        self.max_combo = 0
        self.is_new_highscore = False
        self.remaining_sec = 30.0
        self.targets.clear()
        self.is_playing = False

    def get_current_highscore(self) -> int:
        """現在選択中の mode × difficulty のハイスコアを返す."""
        return self.highscore_store.get(self.mode, self.difficulty)

    def tick(self, dt_sec: float = 0.05) -> None:
        """1フレーム (既定 0.05秒 = 20FPS) 分のゲーム状態を更新する."""
        if not self.is_playing:
            return

        self.remaining_sec = max(0.0, round(self.remaining_sec - dt_sec, 4))
        if self.remaining_sec <= 0.0:
            self.remaining_sec = 0.0
            self.is_playing = False
            self.is_new_highscore = self.highscore_store.update_if_higher(
                self.mode, self.difficulty, self.score
            )
            return

        # 既存ターゲットの寿命減算と消滅
        survivors: list[TargetEntity] = []
        for target in self.targets:
            target.remaining_ticks -= 1
            if target.remaining_ticks > 0:
                survivors.append(target)
        self.targets = survivors

        params = get_difficulty_params(self.difficulty)
        if self.mode == "whack":
            self._spawn_whack_if_needed(params)
        else:
            self._update_shooting_movement()
            self._spawn_shooting_if_needed(params)

    def _choose_target_kind(self, params: DifficultyParams, max_active: int) -> str:
        """ボス同時1体上限・ニセモノ (上限-1) 体制限を守って種別を抽選する."""
        active_targets = [t for t in self.targets if t.state == "active"]
        can_boss = not any(t.kind == "boss" for t in active_targets)
        active_decoys = sum(1 for t in active_targets if t.kind == "decoy")
        can_decoy = active_decoys < max(0, max_active - 1)

        roll = self._rng.random()
        boss_cutoff = params.boss_ratio if can_boss else 0.0
        decoy_cutoff = boss_cutoff + (params.decoy_ratio if can_decoy else 0.0)

        if roll < boss_cutoff:
            return "boss"
        if roll < decoy_cutoff:
            return "decoy"
        return "normal"

    def _spawn_whack_if_needed(self, params: DifficultyParams) -> None:
        active_count = sum(1 for t in self.targets if t.state == "active")
        if active_count >= params.max_active_whack:
            return
        if self._rng.random() >= WHACK_SPAWN_PROB:
            return

        occupied_slots = {t.slot_index for t in self.targets if t.slot_index is not None}
        available_slots = [idx for idx in range(len(WHACK_SLOT_CENTERS)) if idx not in occupied_slots]
        if not available_slots:
            return

        slot_idx = self._rng.choice(available_slots)
        sx, sy = WHACK_SLOT_CENTERS[slot_idx]
        kind = self._choose_target_kind(params, params.max_active_whack)
        base_ticks = int(round(params.whack_duration_sec / 0.05))

        if kind == "boss":
            entity = TargetEntity(
                slot_index=slot_idx,
                x=float(sx),
                y=float(sy),
                vx=0.0,
                vy=0.0,
                radius=params.boss_radius,
                size_tier="boss",
                kind="boss",
                hp=params.boss_hp,
                max_hp=params.boss_hp,
                state="active",
                remaining_ticks=base_ticks * 2,
            )
        else:
            entity = TargetEntity(
                slot_index=slot_idx,
                x=float(sx),
                y=float(sy),
                vx=0.0,
                vy=0.0,
                radius=params.whack_normal_radius,
                size_tier="large",
                kind=kind,
                hp=1,
                max_hp=1,
                state="active",
                remaining_ticks=base_ticks,
            )
        self.targets.append(entity)

    def _update_shooting_movement(self) -> None:
        """シューティングモードで active ターゲットのみを等速移動し、外周10px壁のみでバウンドさせる."""
        for target in self.targets:
            if target.state != "active":
                continue

            target.x += target.vx
            target.y += target.vy
            r = target.radius

            min_x = float(WALL_MARGIN + r)
            max_x = float(self.canvas_width - WALL_MARGIN - r)
            if target.x < min_x:
                target.x = min_x
                target.vx = abs(target.vx)
            elif target.x > max_x:
                target.x = max_x
                target.vx = -abs(target.vx)

            min_y = float(WALL_MARGIN + r)
            max_y = float(self.canvas_height - WALL_MARGIN - r)
            if target.y < min_y:
                target.y = min_y
                target.vy = abs(target.vy)
            elif target.y > max_y:
                target.y = max_y
                target.vy = -abs(target.vy)

    def _spawn_shooting_if_needed(self, params: DifficultyParams) -> None:
        """シューティングモードで1tick最大1体を安全領域にスポーンさせる."""
        active_count = sum(1 for t in self.targets if t.state == "active")
        if active_count >= params.max_active_shooting:
            return
        if self._rng.random() >= SHOOTING_SPAWN_PROB:
            return

        kind = self._choose_target_kind(params, params.max_active_shooting)
        base_ticks = int(round(params.shooting_duration_sec / 0.05))

        if kind == "boss":
            radius = params.boss_radius
            size_tier = "boss"
            hp = params.boss_hp
            ticks = base_ticks * 2
        elif kind == "decoy":
            radius = params.shooting_radii[1]
            size_tier = "medium"
            hp = 1
            ticks = base_ticks
        else:
            tier_idx = self._rng.randrange(3)
            size_tier = ("small", "medium", "large")[tier_idx]
            radius = params.shooting_radii[tier_idx]
            hp = 1
            ticks = base_ticks

        low_x = float(radius + 20)
        high_x = max(low_x, float(self.canvas_width - radius - 20))
        low_y = float(radius + 20)
        high_y = max(low_y, float(self.canvas_height - radius - 60))
        x = self._rng.uniform(low_x, high_x)
        y = self._rng.uniform(low_y, high_y)

        speed = self._rng.uniform(
            params.shooting_speed_range[0],
            params.shooting_speed_range[1],
        )
        angle = self._rng.uniform(0.0, 2.0 * math.pi)
        vx = math.cos(angle) * speed
        vy = math.sin(angle) * speed

        self.targets.append(
            TargetEntity(
                slot_index=None,
                x=x,
                y=y,
                vx=vx,
                vy=vy,
                radius=radius,
                size_tier=size_tier,
                kind=kind,
                hp=hp,
                max_hp=hp,
                state="active",
                remaining_ticks=ticks,
            )
        )

    def handle_click(self, x: float, y: float) -> ClickResult:
        """クリック座標 (x, y) に対する当たり判定とスコア更新を行う."""
        if not self.is_playing:
            return ClickResult("ignored", 0, None)

        params = get_difficulty_params(self.difficulty)

        # 末尾（最前面に描画されている側）から逆順に走査し、最初に当たった active 1体のみ処理
        for target in reversed(self.targets):
            if target.state != "active":
                continue
            if math.hypot(x - target.x, y - target.y) <= target.radius:
                return self._apply_target_hit(target, params)

        # 空振り（どの active ターゲットにも当たらない）
        self.combo = 0
        prev_score = self.score
        self.score = max(0, self.score - params.miss_penalty)
        return ClickResult("miss", self.score - prev_score, None)

    def _apply_target_hit(self, target: TargetEntity, params: DifficultyParams) -> ClickResult:
        pos = (target.x, target.y)

        if target.kind == "decoy":
            self.combo = 0
            prev_score = self.score
            self.score = max(0, self.score - 150)
            target.state = "hit"
            target.vx = 0.0
            target.vy = 0.0
            target.remaining_ticks = HIT_DISPLAY_TICKS
            target.last_delta_score = -150
            return ClickResult("hit_decoy", self.score - prev_score, pos)

        if target.kind == "boss":
            target.hp -= 1
            if target.hp > 0:
                return ClickResult("hit_boss_damage", 0, pos)

            self.combo += 1
            self.max_combo = max(self.max_combo, self.combo)
            combo_bonus = min(self.combo * 20, 200)
            delta = int((500 + combo_bonus) * params.score_multiplier)
            self.score += delta
            target.state = "hit"
            target.vx = 0.0
            target.vy = 0.0
            target.remaining_ticks = HIT_DISPLAY_TICKS
            target.last_delta_score = delta
            return ClickResult("hit_boss_defeat", delta, pos)

        # kind == "normal"
        self.combo += 1
        self.max_combo = max(self.max_combo, self.combo)
        combo_bonus = min(self.combo * 20, 200)
        size_bonus = 0
        if self.mode == "shooting":
            if target.size_tier == "small":
                size_bonus = 100
            elif target.size_tier == "medium":
                size_bonus = 50
        delta = int((100 + size_bonus + combo_bonus) * params.score_multiplier)
        self.score += delta
        target.state = "hit"
        target.vx = 0.0
        target.vy = 0.0
        target.remaining_ticks = HIT_DISPLAY_TICKS
        target.last_delta_score = delta
        return ClickResult("hit_normal", delta, pos)
