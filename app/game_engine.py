"""Game engine parameters and high score persistence module (DES-004, DES-005)."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

VALID_MODES: tuple[str, ...] = ("whack", "shooting")
VALID_DIFFICULTIES: tuple[str, ...] = ("easy", "normal", "hard")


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
