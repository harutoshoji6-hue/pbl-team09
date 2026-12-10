from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
import math
from pathlib import Path
import random
import tempfile
import unittest

from app.game_engine import (
    ClickResult,
    DifficultyParams,
    GameEngine,
    HighScoreStore,
    TargetEntity,
    WHACK_SLOT_CENTERS,
    get_difficulty_params,
)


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


class TestWhackGameEngineReq002To005(unittest.TestCase):
    """REQ-002〜REQ-005 / DES-006: モグラたたきモード進行・スコア・ボスHP・空振り処理の単体テスト."""

    def _make_engine(self, tmpdir: str, seed: int = 42) -> GameEngine:
        store = HighScoreStore(Path(tmpdir) / "highscores.json")
        return GameEngine(rng=random.Random(seed), highscore_store=store)

    def test_req_005_ac_005_1_public_attributes_start_and_spawn_caps(self) -> None:
        """REQ-005 / AC-005-1 & DES-006: 公開属性・1tick最大1体出現・3x3穴配置・ボス1体/ニセモノ上限-1制限・ボス寿命2倍."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir, seed=7)
            self.assertEqual(engine.canvas_width, 720)
            self.assertEqual(engine.canvas_height, 520)
            self.assertEqual(engine.score, 0)
            self.assertEqual(engine.combo, 0)
            self.assertEqual(engine.remaining_sec, 30.0)
            self.assertFalse(engine.is_playing)
            self.assertEqual(engine.mode, "whack")
            self.assertEqual(engine.difficulty, "easy")
            self.assertEqual(engine.targets, [])
            self.assertEqual(engine.get_current_highscore(), 0)

            engine.start_game("whack", "normal", duration_sec=30.0)
            self.assertTrue(engine.is_playing)

            params = get_difficulty_params("normal")
            normal_ticks = int(round(params.whack_duration_sec / 0.05))  # 22 ticks
            seen_any_spawn = False
            prev_ids: set[int] = set()

            for _ in range(120):
                before_ids = {id(t) for t in engine.targets}
                engine.tick(0.05)
                after_ids = {id(t) for t in engine.targets}
                newly_spawned = [t for t in engine.targets if id(t) in (after_ids - before_ids)]
                # 1回の tick で新規スポーンは最大1体
                self.assertLessEqual(len(newly_spawned), 1)
                for nt in newly_spawned:
                    seen_any_spawn = True
                    self.assertIn(nt.slot_index, range(9))
                    sx, sy = WHACK_SLOT_CENTERS[nt.slot_index]  # type: ignore[index]
                    self.assertEqual((nt.x, nt.y), (float(sx), float(sy)))
                    expected_ticks = normal_ticks * 2 if nt.kind == "boss" else normal_ticks
                    self.assertEqual(nt.remaining_ticks, expected_ticks)

                active = [t for t in engine.targets if t.state == "active"]
                active_bosses = [t for t in active if t.kind == "boss"]
                active_decoys = [t for t in active if t.kind == "decoy"]
                self.assertLessEqual(len(active), params.max_active_whack)
                self.assertLessEqual(len(active_bosses), 1)
                self.assertLessEqual(len(active_decoys), params.max_active_whack - 1)
                prev_ids = after_ids

            self.assertTrue(seen_any_spawn)
            _ = prev_ids

    def test_req_005_ac_005_2_and_req_002_ac_002_2_normal_hit_combo_and_8tick_display(self) -> None:
        """REQ-005 (AC-005-2) & REQ-002 (AC-002-2): 通常ヒット時のコンボ上限200・倍率切捨・0.4秒(8tick)固定表示."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir)
            engine.start_game("whack", "normal")  # 倍率 1.2
            engine.combo = 9  # 次のヒットで combo=10 -> min(10*20, 200) = 200
            target = TargetEntity(
                slot_index=0, x=140.0, y=120.0, vx=0.0, vy=0.0,
                radius=60, size_tier="large", kind="normal",
                hp=1, max_hp=1, state="active", remaining_ticks=22,
            )
            engine.targets.append(target)

            res = engine.handle_click(140.0, 120.0)
            self.assertIsInstance(res, ClickResult)
            self.assertEqual(res.outcome, "hit_normal")
            # int((100 + 200) * 1.2) = 360
            self.assertEqual(res.score_delta, 360)
            self.assertEqual(engine.score, 360)
            self.assertEqual(engine.combo, 10)
            self.assertEqual(target.state, "hit")
            self.assertEqual(target.remaining_ticks, 8)
            self.assertEqual(target.last_delta_score, 360)

            # コンボ上限200の確認 (combo=11 でも min(220, 200)=200)
            target2 = TargetEntity(
                slot_index=1, x=360.0, y=120.0, vx=0.0, vy=0.0,
                radius=60, size_tier="large", kind="normal",
                hp=1, max_hp=1, state="active", remaining_ticks=22,
            )
            engine.targets.append(target2)
            res2 = engine.handle_click(360.0, 120.0)
            self.assertEqual(engine.combo, 11)
            self.assertEqual(res2.score_delta, 360)

            # 8tick 経過で hit 表示ターゲットが消滅すること (7tick後はまだ残る)
            engine._rng = random.Random(0)
            for _ in range(7):
                engine.tick(0.05)
            self.assertIn(target, engine.targets)
            engine.tick(0.05)
            self.assertNotIn(target, engine.targets)

    def test_req_003_ac_003_2_decoy_hit_deducts_150_clamps_zero_and_resets_combo(self) -> None:
        """REQ-003 / AC-003-2: ニセモノクリック時に -150点（下限0点）およびコンボ0リセット."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir)
            engine.start_game("whack", "hard")
            engine.score = 200
            engine.combo = 5
            decoy1 = TargetEntity(
                slot_index=2, x=580.0, y=120.0, vx=0.0, vy=0.0,
                radius=55, size_tier="large", kind="decoy",
                hp=1, max_hp=1, state="active", remaining_ticks=16,
            )
            engine.targets.append(decoy1)

            res1 = engine.handle_click(580.0, 120.0)
            self.assertEqual(res1.outcome, "hit_decoy")
            self.assertEqual(engine.score, 50)
            self.assertEqual(engine.combo, 0)
            self.assertEqual(decoy1.state, "hit")
            self.assertEqual(decoy1.remaining_ticks, 8)

            # スコア50点の状態でさらにニセモノを叩いても下限0点になること
            decoy2 = TargetEntity(
                slot_index=3, x=140.0, y=275.0, vx=0.0, vy=0.0,
                radius=55, size_tier="large", kind="decoy",
                hp=1, max_hp=1, state="active", remaining_ticks=16,
            )
            engine.targets.append(decoy2)
            engine.handle_click(140.0, 275.0)
            self.assertEqual(engine.score, 0)

    def test_req_004_ac_004_2_and_ac_004_3_boss_multi_hp_and_defeat_continues_game(self) -> None:
        """REQ-004 (AC-004-2, AC-004-3) & AC-005-4: ボス途中ヒットはHP減少のみ、HP0で撃破ボーナス加算・ゲーム継続."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir)
            engine.start_game("whack", "easy")  # boss_hp=3, 倍率 1.0
            boss = TargetEntity(
                slot_index=4, x=360.0, y=275.0, vx=0.0, vy=0.0,
                radius=80, size_tier="boss", kind="boss",
                hp=3, max_hp=3, state="active", remaining_ticks=60,
            )
            engine.targets.append(boss)

            # 1回目・2回目ヒット: HPが減るだけで消滅せずスコア・コンボも変化しない
            r1 = engine.handle_click(360.0, 275.0)
            self.assertEqual(r1.outcome, "hit_boss_damage")
            self.assertEqual(boss.hp, 2)
            self.assertEqual(boss.state, "active")
            self.assertEqual(engine.score, 0)
            self.assertEqual(engine.combo, 0)

            r2 = engine.handle_click(360.0, 275.0)
            self.assertEqual(r2.outcome, "hit_boss_damage")
            self.assertEqual(boss.hp, 1)
            self.assertEqual(boss.state, "active")

            # 3回目ヒット: HP=0 で撃破 -> combo=1, int((500 + 20) * 1.0) = 520
            r3 = engine.handle_click(360.0, 275.0)
            self.assertEqual(r3.outcome, "hit_boss_defeat")
            self.assertEqual(boss.hp, 0)
            self.assertEqual(boss.state, "hit")
            self.assertEqual(boss.remaining_ticks, 8)
            self.assertEqual(engine.combo, 1)
            self.assertEqual(engine.score, 520)
            # ボス撃破後も残り時間0.0秒までゲームが継続すること
            self.assertTrue(engine.is_playing)

    def test_req_005_ac_005_3_miss_click_penalty_by_difficulty(self) -> None:
        """REQ-005 / AC-005-3: 空振り時はコンボ0リセット＆初級0点・中級-20点・上級-50点（下限0点）."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir)

            # 初級: 減点0
            engine.start_game("whack", "easy")
            engine.score = 100
            engine.combo = 3
            res_easy = engine.handle_click(10.0, 10.0)
            self.assertEqual(res_easy.outcome, "miss")
            self.assertEqual(engine.score, 100)
            self.assertEqual(engine.combo, 0)

            # 中級: -20点
            engine.start_game("whack", "normal")
            engine.score = 100
            engine.combo = 4
            res_norm = engine.handle_click(10.0, 10.0)
            self.assertEqual(res_norm.outcome, "miss")
            self.assertEqual(engine.score, 80)
            self.assertEqual(engine.combo, 0)

            # 上級: -50点（下限0点）
            engine.start_game("whack", "hard")
            engine.score = 30
            engine.combo = 2
            res_hard = engine.handle_click(10.0, 10.0)
            self.assertEqual(res_hard.outcome, "miss")
            self.assertEqual(engine.score, 0)
            self.assertEqual(engine.combo, 0)

    def test_req_005_ac_005_4_time_up_ends_game_without_time_bonus_and_saves_highscore(self) -> None:
        """REQ-005 / AC-005-4 & REQ-008: 残り0.0秒で終了し、秒数はスコア換算せずハイスコアを更新すること."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir)
            engine.start_game("whack", "easy", duration_sec=0.10)
            engine.score = 450

            engine.tick(0.05)
            self.assertTrue(engine.is_playing)
            self.assertAlmostEqual(engine.remaining_sec, 0.05)

            engine.tick(0.05)
            self.assertFalse(engine.is_playing)
            self.assertEqual(engine.remaining_sec, 0.0)
            # 秒数はスコアに換算されない
            self.assertEqual(engine.score, 450)
            # ハイスコアに保存される
            self.assertEqual(engine.get_current_highscore(), 450)
            # 終了後のクリックは ignored
            self.assertEqual(engine.handle_click(140.0, 120.0).outcome, "ignored")


class TestShootingGameEngineReq006(unittest.TestCase):
    """REQ-006 / REQ-007 / REQ-008 / DES-006: シューティングモードの移動・壁バウンド・重なり優先判定の単体テスト."""

    def _make_engine(self, tmpdir: str, seed: int = 123) -> GameEngine:
        store = HighScoreStore(Path(tmpdir) / "highscores.json")
        return GameEngine(rng=random.Random(seed), highscore_store=store)

    def test_req_006_ac_006_1_spawn_safe_zone_decoy_medium_size_and_lifetime(self) -> None:
        """REQ-006 / AC-006-1: 安全領域スポーン・1tick最大1体・ニセモノ中サイズ固定・強敵1体/ニセモノ上限-1・寿命消滅."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir, seed=19)
            engine.start_game("shooting", "normal", duration_sec=30.0)
            params = get_difficulty_params("normal")
            base_ticks = int(round(params.shooting_duration_sec / 0.05))  # 50 ticks

            spawned_kinds: set[str] = set()
            for _ in range(200):
                before_ids = {id(t) for t in engine.targets}
                engine.tick(0.05)
                after_ids = {id(t) for t in engine.targets}
                newly_spawned = [t for t in engine.targets if id(t) in (after_ids - before_ids)]
                self.assertLessEqual(len(newly_spawned), 1)

                for nt in newly_spawned:
                    spawned_kinds.add(nt.kind)
                    self.assertIsNone(nt.slot_index)
                    r = nt.radius
                    # スポーン安全領域: [r + 20, W - r - 20] x [r + 20, H - r - 60]
                    self.assertGreaterEqual(nt.x, r + 20)
                    self.assertLessEqual(nt.x, engine.canvas_width - r - 20)
                    self.assertGreaterEqual(nt.y, r + 20)
                    self.assertLessEqual(nt.y, engine.canvas_height - r - 60)

                    # 速度範囲検証
                    speed = math.hypot(nt.vx, nt.vy)
                    self.assertGreaterEqual(speed, params.shooting_speed_range[0] - 1e-6)
                    self.assertLessEqual(speed, params.shooting_speed_range[1] + 1e-6)

                    # ニセモノは中サイズ固定、強敵は寿命2倍
                    if nt.kind == "decoy":
                        self.assertEqual(nt.size_tier, "medium")
                        self.assertEqual(nt.radius, params.shooting_radii[1])
                        self.assertEqual(nt.remaining_ticks, base_ticks)
                    elif nt.kind == "boss":
                        self.assertEqual(nt.size_tier, "boss")
                        self.assertEqual(nt.radius, params.boss_radius)
                        self.assertEqual(nt.remaining_ticks, base_ticks * 2)
                    else:
                        self.assertIn(nt.size_tier, ("small", "medium", "large"))
                        self.assertIn(nt.radius, params.shooting_radii)
                        self.assertEqual(nt.remaining_ticks, base_ticks)

                active = [t for t in engine.targets if t.state == "active"]
                self.assertLessEqual(len(active), params.max_active_shooting)
                self.assertLessEqual(sum(1 for t in active if t.kind == "boss"), 1)
                self.assertLessEqual(
                    sum(1 for t in active if t.kind == "decoy"),
                    params.max_active_shooting - 1,
                )

            self.assertEqual(spawned_kinds, {"normal", "decoy", "boss"})

    def test_req_006_ac_006_1_wall_bounce_10px_pass_through_and_hit_state_stops(self) -> None:
        """REQ-006 (AC-006-1) & REQ-002 (AC-002-2): 外周10px壁のみバウンド・ターゲット間すり抜け・hit状態は移動停止."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir)
            engine.start_game("shooting", "easy")
            # 新規ランダムスポーンを抑止して物理挙動のみ厳密に検証
            engine._rng = mock_zero_spawn_rng = random.Random(0)
            mock_zero_spawn_rng.random = lambda: 0.99  # type: ignore[method-assign]

            # 1. 左壁・上壁でのバウンド (r=45, 境界は 10+45=55)
            t_tl = TargetEntity(
                slot_index=None, x=58.0, y=58.0, vx=-10.0, vy=-10.0,
                radius=45, size_tier="small", kind="normal",
                hp=1, max_hp=1, state="active", remaining_ticks=30,
            )
            # 2. 右壁・下壁でのバウンド (W=720 -> 710-45=665, H=520 -> 510-45=465)
            t_br = TargetEntity(
                slot_index=None, x=662.0, y=462.0, vx=10.0, vy=10.0,
                radius=45, size_tier="small", kind="normal",
                hp=1, max_hp=1, state="active", remaining_ticks=30,
            )
            # 3. 中央で互いに衝突・重なる2体（反発せずすり抜けること）
            t_cross_a = TargetEntity(
                slot_index=None, x=350.0, y=260.0, vx=8.0, vy=0.0,
                radius=50, size_tier="medium", kind="normal",
                hp=1, max_hp=1, state="active", remaining_ticks=30,
            )
            t_cross_b = TargetEntity(
                slot_index=None, x=360.0, y=260.0, vx=-8.0, vy=0.0,
                radius=50, size_tier="medium", kind="decoy",
                hp=1, max_hp=1, state="active", remaining_ticks=30,
            )
            engine.targets = [t_tl, t_br, t_cross_a, t_cross_b]

            engine.tick(0.05)

            # 左上壁バウンド後: 速度が正に反転し、境界内に収まる
            self.assertGreater(t_tl.vx, 0.0)
            self.assertGreater(t_tl.vy, 0.0)
            self.assertGreaterEqual(t_tl.x - t_tl.radius, 10.0)
            self.assertGreaterEqual(t_tl.y - t_tl.radius, 10.0)

            # 右下壁バウンド後: 速度が負に反転し、境界内に収まる
            self.assertLess(t_br.vx, 0.0)
            self.assertLess(t_br.vy, 0.0)
            self.assertLessEqual(t_br.x + t_br.radius, engine.canvas_width - 10.0)
            self.assertLessEqual(t_br.y + t_br.radius, engine.canvas_height - 10.0)

            # ターゲット同士は反発せず等速直進のまま通過（すり抜け）すること
            self.assertEqual(t_cross_a.vx, 8.0)
            self.assertEqual(t_cross_b.vx, -8.0)
            self.assertEqual(t_cross_a.x, 358.0)
            self.assertEqual(t_cross_b.x, 352.0)

            # ヒット後 (state == "hit") は tick が進んでも座標が一切動かないこと
            # (t_cross_b と重なっていない右端付近をクリックして t_cross_a をヒットさせる)
            engine.handle_click(405.0, 260.0)
            self.assertEqual(t_cross_a.state, "hit")
            frozen_pos = (t_cross_a.x, t_cross_a.y)
            engine.tick(0.05)
            self.assertEqual((t_cross_a.x, t_cross_a.y), frozen_pos)

    def test_req_006_ac_006_2_overlap_frontmost_priority_and_size_bonus(self) -> None:
        """REQ-006 / AC-006-2: 重なりクリック時は最前面(末尾)のactive 1体のみ判定し、サイズボーナスを適用."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir)
            engine.start_game("shooting", "hard")  # 倍率 1.5
            engine.score = 300

            # 同一座標 (300, 250) に奥から [強敵(active), ニセモノ(active), 通常(すでにhit)] が重なる状態
            back_boss = TargetEntity(
                slot_index=None, x=300.0, y=250.0, vx=2.0, vy=2.0,
                radius=70, size_tier="boss", kind="boss",
                hp=5, max_hp=5, state="active", remaining_ticks=80,
            )
            mid_decoy = TargetEntity(
                slot_index=None, x=300.0, y=250.0, vx=-2.0, vy=2.0,
                radius=48, size_tier="medium", kind="decoy",
                hp=1, max_hp=1, state="active", remaining_ticks=40,
            )
            front_already_hit = TargetEntity(
                slot_index=None, x=300.0, y=250.0, vx=0.0, vy=0.0,
                radius=60, size_tier="large", kind="normal",
                hp=1, max_hp=1, state="hit", remaining_ticks=5,
            )
            engine.targets = [back_boss, mid_decoy, front_already_hit]

            # 1回目のクリック: 既に hit の front は無視され、最前面の active である mid_decoy だけに当たる
            r1 = engine.handle_click(300.0, 250.0)
            self.assertEqual(r1.outcome, "hit_decoy")
            self.assertEqual(mid_decoy.state, "hit")
            self.assertEqual(back_boss.hp, 5)  # 奥の強敵は無傷
            self.assertEqual(engine.score, 150)

            # 2回目のクリック: 今度は back_boss が最前面の active なので強敵にダメージが入る
            r2 = engine.handle_click(300.0, 250.0)
            self.assertEqual(r2.outcome, "hit_boss_damage")
            self.assertEqual(back_boss.hp, 4)

            # サイズボーナス検証 (小:+100, 中:+50, 大:+0) × 倍率 1.5
            engine.targets.clear()
            engine.score = 0
            engine.combo = 0
            t_small = TargetEntity(None, 100.0, 100.0, 0.0, 0.0, 35, "small", "normal", 1, 1, "active", 40)
            t_med = TargetEntity(None, 200.0, 100.0, 0.0, 0.0, 48, "medium", "normal", 1, 1, "active", 40)
            t_large = TargetEntity(None, 300.0, 100.0, 0.0, 0.0, 60, "large", "normal", 1, 1, "active", 40)
            engine.targets = [t_small, t_med, t_large]

            # combo=1, small(+100): int((100 + 100 + 20) * 1.5) = 330
            self.assertEqual(engine.handle_click(100.0, 100.0).score_delta, 330)
            # combo=2, medium(+50): int((100 + 50 + 40) * 1.5) = 285
            self.assertEqual(engine.handle_click(200.0, 100.0).score_delta, 285)
            # combo=3, large(+0): int((100 + 0 + 60) * 1.5) = 240
            self.assertEqual(engine.handle_click(300.0, 100.0).score_delta, 240)

    def test_req_006_ac_006_4_and_ac_006_5_miss_and_end_saves_shooting_highscore(self) -> None:
        """REQ-006 (AC-006-4, AC-006-5) & REQ-008: 射撃モードの空振り減点・強敵撃破後継続・終了時ハイスコア更新."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir)
            engine.start_game("shooting", "normal", duration_sec=0.10)
            boss = TargetEntity(None, 250.0, 200.0, 3.0, 3.0, 75, "boss", "boss", 1, 4, "active", 100)
            engine.targets = [boss]

            # 強敵撃破 -> ゲームは終了せず継続
            res_defeat = engine.handle_click(250.0, 200.0)
            self.assertEqual(res_defeat.outcome, "hit_boss_defeat")
            self.assertTrue(engine.is_playing)
            score_after_boss = engine.score  # int((500 + 20) * 1.2) = 624
            self.assertEqual(score_after_boss, 624)

            # 空振りクリック -> 中級なので -20点、コンボ0
            res_miss = engine.handle_click(10.0, 10.0)
            self.assertEqual(res_miss.outcome, "miss")
            self.assertEqual(engine.score, 604)
            self.assertEqual(engine.combo, 0)

            # 残り時間 0.0秒まで進める -> 終了＆秒数非換算＆shooting×normal のハイスコア保存
            engine.tick(0.05)
            engine.tick(0.05)
            self.assertFalse(engine.is_playing)
            self.assertEqual(engine.remaining_sec, 0.0)
            self.assertEqual(engine.score, 604)
            self.assertEqual(engine.highscore_store.get("shooting", "normal"), 604)
            self.assertEqual(engine.highscore_store.get("whack", "normal"), 0)


class TestResultStatsReq005Req006Req008(unittest.TestCase):
    """REQ-005 (AC-005-4) / REQ-006 (AC-006-5) / REQ-008 (AC-008-1) / DES-006: CR-002 リザルト集計属性の単体テスト."""

    def _make_engine(self, tmpdir: str, seed: int = 99) -> GameEngine:
        store = HighScoreStore(Path(tmpdir) / "highscores.json")
        return GameEngine(rng=random.Random(seed), highscore_store=store)

    def test_req_005_ac_005_4_max_combo_tracks_peak_across_hits_resets_and_restarts(self) -> None:
        """REQ-005 / AC-005-4 & DES-006: max_combo が通常ヒット・強敵撃破で更新され、ニセモノ/空振り後も最大値を保持し、start/resetで0に戻ること."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir)
            self.assertEqual(engine.max_combo, 0)
            self.assertFalse(engine.is_new_highscore)

            engine.start_game("whack", "normal")
            t1 = TargetEntity(0, 140.0, 120.0, 0.0, 0.0, 60, "large", "normal", 1, 1, "active", 22)
            t2 = TargetEntity(1, 360.0, 120.0, 0.0, 0.0, 60, "large", "normal", 1, 1, "active", 22)
            boss = TargetEntity(2, 580.0, 120.0, 0.0, 0.0, 75, "boss", "boss", 2, 4, "active", 44)
            decoy = TargetEntity(3, 140.0, 275.0, 0.0, 0.0, 60, "large", "decoy", 1, 1, "active", 22)
            t3 = TargetEntity(4, 360.0, 275.0, 0.0, 0.0, 60, "large", "normal", 1, 1, "active", 22)
            engine.targets = [t1, t2, boss, decoy, t3]

            # 通常2連続ヒット -> combo=2, max_combo=2
            engine.handle_click(140.0, 120.0)
            engine.handle_click(360.0, 120.0)
            self.assertEqual(engine.combo, 2)
            self.assertEqual(engine.max_combo, 2)

            # 強敵の途中ヒット (HP 2->1) -> コンボは増えず max_combo=2 のまま
            engine.handle_click(580.0, 120.0)
            self.assertEqual(engine.combo, 2)
            self.assertEqual(engine.max_combo, 2)

            # 強敵撃破 (HP 1->0) -> combo=3, max_combo=3
            engine.handle_click(580.0, 120.0)
            self.assertEqual(engine.combo, 3)
            self.assertEqual(engine.max_combo, 3)

            # ニセモノヒットで combo=0 にリセットされても max_combo=3 は保持される
            engine.handle_click(140.0, 275.0)
            self.assertEqual(engine.combo, 0)
            self.assertEqual(engine.max_combo, 3)

            # その後1回ヒット (combo=1) および空振り (combo=0) でも max_combo=3 を維持
            engine.handle_click(360.0, 275.0)
            self.assertEqual(engine.combo, 1)
            self.assertEqual(engine.max_combo, 3)
            engine.handle_click(10.0, 10.0)
            self.assertEqual(engine.combo, 0)
            self.assertEqual(engine.max_combo, 3)

            # reset および start_game で 0 に初期化されること
            engine.reset("whack", "normal")
            self.assertEqual(engine.max_combo, 0)

            engine.start_game("shooting", "easy")
            st = TargetEntity(None, 200.0, 200.0, 0.0, 0.0, 45, "small", "normal", 1, 1, "active", 60)
            engine.targets = [st]
            engine.handle_click(200.0, 200.0)
            self.assertEqual(engine.max_combo, 1)
            engine.start_game("shooting", "easy")
            self.assertEqual(engine.max_combo, 0)

    def test_req_006_ac_006_5_and_req_008_ac_008_1_is_new_highscore_flag_on_end_and_reset(self) -> None:
        """REQ-006 / AC-006-5 & REQ-008 / AC-008-1: 時間切れ終了時にハイスコア更新有無を is_new_highscore に保持し、再開/resetで False に戻ること."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._make_engine(tmpdir)

            # 1回目: スコアを獲得して 0.0秒終了 -> ハイスコア更新 (True)
            engine.start_game("shooting", "easy", duration_sec=0.05)
            t1 = TargetEntity(None, 200.0, 200.0, 0.0, 0.0, 70, "large", "normal", 1, 1, "active", 60)
            engine.targets = [t1]
            engine.handle_click(200.0, 200.0)  # +120点
            self.assertFalse(engine.is_new_highscore)

            engine.tick(0.05)
            self.assertFalse(engine.is_playing)
            self.assertEqual(engine.remaining_sec, 0.0)
            self.assertTrue(engine.is_new_highscore)
            self.assertEqual(engine.get_current_highscore(), 120)

            # 2回目: start_game 直後に False にリセットされ、同点 (120点) で終了した場合は更新なし (False)
            engine.start_game("shooting", "easy", duration_sec=0.05)
            self.assertFalse(engine.is_new_highscore)
            t2 = TargetEntity(None, 200.0, 200.0, 0.0, 0.0, 70, "large", "normal", 1, 1, "active", 60)
            engine.targets = [t2]
            engine.handle_click(200.0, 200.0)  # +120点（既存ハイスコアと同点）
            engine.tick(0.05)
            self.assertFalse(engine.is_playing)
            self.assertFalse(engine.is_new_highscore)

            # 3回目: 上回るスコア (300点) で True になった後、reset() でも False に戻ること
            engine.start_game("shooting", "easy", duration_sec=0.05)
            engine.score = 300
            engine.tick(0.05)
            self.assertTrue(engine.is_new_highscore)
            engine.reset("shooting", "easy")
            self.assertFalse(engine.is_new_highscore)


if __name__ == "__main__":
    unittest.main()
