from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import tempfile
import unittest

from app.game_engine import DifficultyParams, HighScoreStore, get_difficulty_params


class TestDifficultyParamsReq007(unittest.TestCase):
    """REQ-007 (AC-007-1, AC-007-2) / DES-004: 難易度別パラメータセットと大小関係の単体テスト."""

    def test_req_007_ac_007_1_exact_parameter_sets(self) -> None:
        """REQ-007 / AC-007-1: 初級・中級・上級それぞれのパラメータ値と得点倍率が仕様表と一致すること."""
        easy = get_difficulty_params("easy")
        normal = get_difficulty_params("normal")
        hard = get_difficulty_params("hard")

        self.assertIsInstance(easy, DifficultyParams)
        self.assertEqual(easy.score_multiplier, 1.0)
        self.assertEqual(easy.whack_normal_radius, 65)
        self.assertEqual(easy.shooting_radii, (45, 58, 70))
        self.assertEqual(easy.boss_radius, 80)
        self.assertEqual(easy.boss_hp, 3)
        self.assertEqual(easy.max_active_whack, 2)
        self.assertEqual(easy.max_active_shooting, 3)
        self.assertAlmostEqual(easy.decoy_ratio, 0.10)
        self.assertAlmostEqual(easy.boss_ratio, 0.10)
        self.assertAlmostEqual(easy.whack_duration_sec, 1.5)
        self.assertAlmostEqual(easy.shooting_duration_sec, 3.0)
        self.assertEqual(easy.shooting_speed_range, (3.5, 6.0))
        self.assertEqual(easy.miss_penalty, 0)

        self.assertEqual(normal.score_multiplier, 1.2)
        self.assertEqual(normal.whack_normal_radius, 60)
        self.assertEqual(normal.shooting_radii, (40, 55, 65))
        self.assertEqual(normal.boss_radius, 75)
        self.assertEqual(normal.boss_hp, 4)
        self.assertEqual(normal.max_active_whack, 3)
        self.assertEqual(normal.max_active_shooting, 5)
        self.assertAlmostEqual(normal.decoy_ratio, 0.20)
        self.assertAlmostEqual(normal.boss_ratio, 0.15)
        self.assertAlmostEqual(normal.whack_duration_sec, 1.1)
        self.assertAlmostEqual(normal.shooting_duration_sec, 2.5)
        self.assertEqual(normal.shooting_speed_range, (5.0, 8.5))
        self.assertEqual(normal.miss_penalty, 20)

        self.assertEqual(hard.score_multiplier, 1.5)
        self.assertEqual(hard.whack_normal_radius, 55)
        self.assertEqual(hard.shooting_radii, (35, 48, 60))
        self.assertEqual(hard.boss_radius, 70)
        self.assertEqual(hard.boss_hp, 5)
        self.assertEqual(hard.max_active_whack, 4)
        self.assertEqual(hard.max_active_shooting, 6)
        self.assertAlmostEqual(hard.decoy_ratio, 0.30)
        self.assertAlmostEqual(hard.boss_ratio, 0.20)
        self.assertAlmostEqual(hard.whack_duration_sec, 0.8)
        self.assertAlmostEqual(hard.shooting_duration_sec, 2.0)
        self.assertEqual(hard.shooting_speed_range, (7.0, 12.0))
        self.assertEqual(hard.miss_penalty, 50)

    def test_req_007_ac_007_2_difficulty_ordering_and_immutability(self) -> None:
        """REQ-007 / AC-007-2: 初級・中級・上級の大小関係がすべて成立し、不変オブジェクトであること."""
        easy = get_difficulty_params("easy")
        normal = get_difficulty_params("normal")
        hard = get_difficulty_params("hard")

        # 初級 < 中級 < 上級 となるべき項目
        self.assertTrue(easy.score_multiplier < normal.score_multiplier < hard.score_multiplier)
        self.assertTrue(easy.shooting_speed_range[0] < normal.shooting_speed_range[0] < hard.shooting_speed_range[0])
        self.assertTrue(easy.shooting_speed_range[1] < normal.shooting_speed_range[1] < hard.shooting_speed_range[1])
        self.assertTrue(easy.max_active_whack < normal.max_active_whack < hard.max_active_whack)
        self.assertTrue(easy.max_active_shooting < normal.max_active_shooting < hard.max_active_shooting)
        self.assertTrue(easy.decoy_ratio < normal.decoy_ratio < hard.decoy_ratio)
        self.assertTrue(easy.boss_ratio < normal.boss_ratio < hard.boss_ratio)
        self.assertTrue(easy.boss_hp < normal.boss_hp < hard.boss_hp)
        self.assertTrue(easy.miss_penalty < normal.miss_penalty < hard.miss_penalty)

        # 初級 > 中級 > 上級 となるべき項目（半径・出現時間）
        self.assertTrue(easy.whack_normal_radius > normal.whack_normal_radius > hard.whack_normal_radius)
        self.assertTrue(easy.boss_radius > normal.boss_radius > hard.boss_radius)
        for idx in range(3):
            self.assertTrue(easy.shooting_radii[idx] > normal.shooting_radii[idx] > hard.shooting_radii[idx])
        self.assertTrue(easy.whack_duration_sec > normal.whack_duration_sec > hard.whack_duration_sec)
        self.assertTrue(easy.shooting_duration_sec > normal.shooting_duration_sec > hard.shooting_duration_sec)

        # 不変オブジェクト確認
        with self.assertRaises(FrozenInstanceError):
            easy.boss_hp = 99  # type: ignore[misc]

    def test_req_007_invalid_difficulty_raises_value_error(self) -> None:
        """REQ-007 / DES-004: 未定義の難易度文字列に対して ValueError を送出すること."""
        for invalid in ("", "lunatic", "EASY", "medium"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    get_difficulty_params(invalid)


class TestHighScoreStoreReq008(unittest.TestCase):
    """REQ-008 (AC-008-1, AC-008-2) / DES-005: ハイスコア記録とJSON保存・破損復旧の単体テスト."""

    def test_req_008_ac_008_2_missing_file_initializes_zero(self) -> None:
        """REQ-008 / AC-008-2: JSONファイルが存在しない場合は例外なく全6区分を 0 で初期化すること."""
        with tempfile.TemporaryDirectory() as tmpdir:
            json_path = Path(tmpdir) / "nested" / "highscores.json"
            store = HighScoreStore(json_path)
            for mode in ("whack", "shooting"):
                for diff in ("easy", "normal", "hard"):
                    self.assertEqual(store.get(mode, diff), 0)

    def test_req_008_ac_008_1_update_and_persist_to_json(self) -> None:
        """REQ-008 / AC-008-1: ハイスコアを上回ったときのみ更新・JSON保存し、再読込後も保持されること."""
        with tempfile.TemporaryDirectory() as tmpdir:
            json_path = Path(tmpdir) / "sub" / "highscores.json"
            store = HighScoreStore(json_path)

            # 上回る場合は True を返し保存される
            self.assertTrue(store.update_if_higher("whack", "normal", 1250))
            self.assertEqual(store.get("whack", "normal"), 1250)
            self.assertEqual(store.get("whack", "easy"), 0)
            self.assertTrue(json_path.exists())

            # 同点または下回る場合は False を返し更新しない
            self.assertFalse(store.update_if_higher("whack", "normal", 1250))
            self.assertFalse(store.update_if_higher("whack", "normal", 900))
            self.assertEqual(store.get("whack", "normal"), 1250)

            # 別インスタンスで再読み込みしても保持されていること
            reloaded = HighScoreStore(json_path)
            self.assertEqual(reloaded.get("whack", "normal"), 1250)
            self.assertEqual(reloaded.get("shooting", "hard"), 0)

    def test_req_008_ac_008_2_corrupted_or_partial_json_recovers_to_zero(self) -> None:
        """REQ-008 / AC-008-2: JSONが破損している場合やキー欠損がある場合もエラー停止せず 0 に復旧すること."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. 構文エラーの破損JSON
            broken_path = Path(tmpdir) / "broken.json"
            broken_path.write_text("{broken json!!!", encoding="utf-8")
            broken_store = HighScoreStore(broken_path)
            self.assertEqual(broken_store.get("shooting", "hard"), 0)

            # 2. キー欠損・不正な型が混在するJSON
            partial_path = Path(tmpdir) / "partial.json"
            partial_path.write_text(
                json.dumps({"whack": {"easy": 500, "normal": -10, "hard": "bad"}}),
                encoding="utf-8",
            )
            partial_store = HighScoreStore(partial_path)
            self.assertEqual(partial_store.get("whack", "easy"), 500)
            self.assertEqual(partial_store.get("whack", "normal"), 0)
            self.assertEqual(partial_store.get("whack", "hard"), 0)
            self.assertEqual(partial_store.get("shooting", "easy"), 0)

    def test_req_008_invalid_mode_or_difficulty_raises_value_error(self) -> None:
        """REQ-008 / DES-005: 未知のモードまたは難易度に対して ValueError を送出すること."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store = HighScoreStore(Path(tmpdir) / "highscores.json")
            with self.assertRaises(ValueError):
                store.get("puzzle", "easy")
            with self.assertRaises(ValueError):
                store.get("whack", "extreme")
            with self.assertRaises(ValueError):
                store.update_if_higher("puzzle", "easy", 100)
            with self.assertRaises(ValueError):
                store.update_if_higher("shooting", "unknown", 100)


if __name__ == "__main__":
    unittest.main()
