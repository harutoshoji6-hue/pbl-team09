# トレーサビリティ表: フェイスバスター（Face Buster）

- 作成日: 2026-12-10
- 対応: requirements.md v1.3 / design.md v1.2 / tasks.md v1.4

## ユーザーストーリーと要求の対応
| ユーザーストーリー | 対応 REQ / NFR |
|--------------------|----------------|
| US-01（好きな写真・イラストを読み込んで的にする） | REQ-001, NFR-001, NFR-002 |
| US-02（モグラたたきモード・シューティングモードの切替） | REQ-005, REQ-006 |
| US-03（ヒット時のリアルタイムダメージ画像変化） | REQ-002, NFR-001 |
| US-04（ニセモノ判別・強敵複数回ヒット撃破・ハイスコア更新） | REQ-003, REQ-004, REQ-005, REQ-006, REQ-008 |
| US-05（初級・中級・上級の3段階難易度と高倍率スコア） | REQ-007, REQ-008 |

## 要求・受け入れ基準・設計・タスク・テストの対応表
| REQ / NFR | AC | DES | タスク | 担当者 | テスト関数 / 手動テストNo | 変更要求 |
|-----------|----|-----|--------|--------|---------------------------|----------|
| REQ-001 | AC-001-1 | DES-001, DES-003, DES-008 | T-001, T-003, T-007, T-009 | 荘司悠翔, 大谷万尋 | `test_image_processor`: `test_req_001_ac_001_1_load_image_formats_and_japanese_path`, `test_req_001_ac_001_1_circular_rgba_alpha_mask_and_border_rgb`, `test_req_001_to_circular_rgba_invalid_inputs_raise_value_error`, `test_req_001_and_req_004_build_target_sprites_returns_complete_distinct_sprites`<br>`test_gui_window`: `test_req_001_req_007_ui_widgets_initialized`, `test_req_001_ac_001_1_rgba_array_to_qpixmap_valid`, `test_req_001_ac_001_1_rgba_array_to_qpixmap_invalid_raises`, `test_req_001_ac_001_1_ac_001_2_load_face_image_via_dialog_sets_sprites_and_status`<br>手動: `M-02` | - |
| REQ-001 | AC-001-2 | DES-002, DES-008 | T-001, T-009 | 荘司悠翔, 大谷万尋 | `test_image_processor`: `test_req_001_ac_001_2_detects_at_least_8_of_10_faces`, `test_req_001_ac_001_2_crops_around_face_and_respects_out_size`, `test_req_001_extract_face_invalid_inputs_raise_value_error`<br>`test_gui_window`: `test_req_001_ac_001_1_ac_001_2_load_face_image_via_dialog_sets_sprites_and_status`<br>手動: `M-02` | CR-001 |
| REQ-001 | AC-001-3 | DES-002, DES-008 | T-001, T-009 | 荘司悠翔, 大谷万尋 | `test_image_processor`: `test_req_001_ac_001_3_non_face_images_fallback_to_center_crop`, `test_req_001_ac_001_3_synthetic_rectangle_exact_center_square_crop`<br>`test_gui_window`: `test_req_001_ac_001_3_load_non_face_image_sets_center_crop_status`<br>手動: `M-03` | - |
| REQ-001 | AC-001-4 | DES-001, DES-008 | T-001, T-007, T-009 | 荘司悠翔, 大谷万尋 | `test_image_processor`: `test_req_001_ac_001_4_load_image_invalid_inputs_raise_value_error`<br>`test_gui_window`: `test_req_001_ac_001_4_start_without_image_shows_warning_and_blocks`, `test_req_001_ac_001_4_start_with_loaded_image_starts_game`, `test_req_001_ac_001_4_invalid_file_shows_warning_and_preserves_state`<br>手動: `M-01` | - |
| REQ-002 | AC-002-1 | DES-003, DES-008 | T-002, T-009 | 荘司悠翔, 大谷万尋 | `test_image_processor`: `test_req_002_ac_002_1_three_effects_preserve_resolution_and_change_pixels`, `test_req_002_ac_002_1_unknown_effect_or_invalid_image_raises_value_error`<br>`test_gui_window`: `test_req_002_ac_002_1_effect_combo_change_regenerates_hit_sprite`<br>手動: `M-04` | - |
| REQ-002 | AC-002-2 | DES-006, DES-007 | T-005, T-006, T-008 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_005_ac_005_2_and_req_002_ac_002_2_normal_hit_combo_and_8tick_display`, `test_req_006_ac_006_1_wall_bounce_10px_pass_through_and_hit_state_stops`<br>`test_gui_window`: `test_req_002_ac_002_2_hit_target_renders_hit_sprite_and_delta_score_text`<br>手動: `M-04` | - |
| REQ-003 | AC-003-1 | DES-003 | T-002 | 荘司悠翔 | `test_image_processor`: `test_req_003_ac_003_1_make_decoy_image_shifts_hsv_hue_on_color_image`, `test_req_003_ac_003_1_make_decoy_image_shifts_hue_on_grayscale_face`, `test_req_003_make_decoy_image_invalid_image_raises_value_error` | - |
| REQ-003 | AC-003-2 | DES-006 | T-005 | 加藤樹 | `test_game_engine`: `test_req_003_ac_003_2_decoy_hit_deducts_150_clamps_zero_and_resets_combo`<br>手動: `M-05` | - |
| REQ-004 | AC-004-1 | DES-003 | T-003 | 荘司悠翔 | `test_image_processor`: `test_req_004_ac_004_1_make_boss_image_enhances_red_and_preserves_shape`, `test_req_004_make_boss_image_invalid_image_raises_value_error`, `test_req_004_ac_004_1_boss_circular_rgba_double_red_border_and_crown_without_text`, `test_req_001_and_req_004_build_target_sprites_returns_complete_distinct_sprites`<br>手動: `M-06` | CR-001 |
| REQ-004 | AC-004-2 | DES-006, DES-007 | T-005, T-008 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_004_ac_004_2_and_ac_004_3_boss_multi_hp_and_defeat_continues_game`<br>`test_gui_window`: `test_req_004_ac_004_2_active_boss_draws_hp_gauge_and_updates_on_damage`<br>手動: `M-06` | CR-001 |
| REQ-004 | AC-004-3 | DES-006 | T-005 | 加藤樹 | `test_game_engine`: `test_req_004_ac_004_2_and_ac_004_3_boss_multi_hp_and_defeat_continues_game`<br>手動: `M-06` | CR-001 |
| REQ-005 | AC-005-1 | DES-006, DES-007 | T-005, T-008 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_005_ac_005_1_public_attributes_start_and_spawn_caps`<br>`test_gui_window`: `test_req_005_whack_canvas_renders_3x3_holes`<br>手動: `M-05`, `M-06` | - |
| REQ-005 | AC-005-2 | DES-006 | T-005, T-009 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_005_ac_005_2_and_req_002_ac_002_2_normal_hit_combo_and_8tick_display`<br>`test_gui_window`: `test_req_001_to_req_008_end_to_end_real_engine_wiring` | - |
| REQ-005 | AC-005-3 | DES-006 | T-005 | 加藤樹 | `test_game_engine`: `test_req_005_ac_005_3_miss_click_penalty_by_difficulty`<br>手動: `M-05` | - |
| REQ-005 | AC-005-4 | DES-006, DES-007, DES-008 | T-005, T-013, T-014 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_005_ac_005_4_time_up_ends_game_without_time_bonus_and_saves_highscore`, `test_req_005_ac_005_4_max_combo_tracks_peak_across_hits_resets_and_restarts`, `test_req_004_ac_004_2_and_ac_004_3_boss_multi_hp_and_defeat_continues_game`<br>`test_gui_window`: `test_nfr_001_2_timer_50ms_loop_starts_ticks_and_stops_on_reset_or_timeup`（＋`T-014` でリザルトオーバーレイUIテスト追加予定）<br>手動: `M-06`, `M-09` | CR-001, CR-002 |
| REQ-006 | AC-006-1 | DES-006, DES-007 | T-006, T-008 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_006_ac_006_1_spawn_safe_zone_decoy_medium_size_and_lifetime`, `test_req_006_ac_006_1_wall_bounce_10px_pass_through_and_hit_state_stops`<br>`test_gui_window`: `test_req_006_shooting_canvas_renders_grid`<br>手動: `M-07` | - |
| REQ-006 | AC-006-2 | DES-006, DES-007 | T-006, T-008 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_006_ac_006_2_overlap_frontmost_priority_and_size_bonus`<br>`test_gui_window`: `test_req_006_ac_006_2_targets_drawn_front_to_back_order`<br>手動: `M-07` | - |
| REQ-006 | AC-006-3 | DES-007 | T-008 | 大谷万尋 | `test_gui_window`: `test_req_006_ac_006_3_shooting_click_renders_cyan_laser_4px_for_5_ticks`<br>手動: `M-07` | - |
| REQ-006 | AC-006-4 | DES-006 | T-006 | 加藤樹 | `test_game_engine`: `test_req_006_ac_006_4_and_ac_006_5_miss_and_end_saves_shooting_highscore` | - |
| REQ-006 | AC-006-5 | DES-006, DES-007, DES-008 | T-006, T-013, T-014 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_006_ac_006_4_and_ac_006_5_miss_and_end_saves_shooting_highscore`, `test_req_006_ac_006_5_and_req_008_ac_008_1_is_new_highscore_flag_on_end_and_reset`<br>`test_gui_window`: `test_nfr_001_2_timer_50ms_loop_starts_ticks_and_stops_on_reset_or_timeup`（＋`T-014` でリザルトオーバーレイUIテスト追加予定）<br>手動: `M-09` | CR-001, CR-002 |
| REQ-007 | AC-007-1 | DES-004, DES-006, DES-008 | T-004, T-007 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_007_ac_007_1_exact_parameter_sets`, `test_req_007_invalid_difficulty_raises_value_error`<br>`test_gui_window`: `test_req_007_req_008_mode_change_resets_engine_and_updates_highscore`, `test_req_007_req_008_difficulty_change_resets_engine_and_updates_highscore`, `test_req_007_req_008_with_real_game_engine_and_highscore_store` | - |
| REQ-007 | AC-007-2 | DES-004 | T-004 | 加藤樹 | `test_game_engine`: `test_req_007_ac_007_2_difficulty_ordering_and_immutability` | - |
| REQ-008 | AC-008-1 | DES-005, DES-006, DES-008 | T-004, T-006, T-009, T-013 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_008_ac_008_1_update_and_persist_to_json`, `test_req_008_invalid_mode_or_difficulty_raises_value_error`, `test_req_005_ac_005_4_time_up_ends_game_without_time_bonus_and_saves_highscore`, `test_req_006_ac_006_4_and_ac_006_5_miss_and_end_saves_shooting_highscore`, `test_req_006_ac_006_5_and_req_008_ac_008_1_is_new_highscore_flag_on_end_and_reset`<br>`test_gui_window`: `test_req_001_to_req_008_end_to_end_real_engine_wiring`<br>手動: `M-08` | CR-002 |
| REQ-008 | AC-008-2 | DES-005, DES-008 | T-004, T-007 | 加藤樹, 大谷万尋 | `test_game_engine`: `test_req_008_ac_008_2_missing_file_initializes_zero`, `test_req_008_ac_008_2_corrupted_or_partial_json_recovers_to_zero`<br>`test_gui_window`: `test_req_008_ac_008_2_initial_highscore_displayed_on_startup`, `test_req_007_req_008_mode_change_resets_engine_and_updates_highscore`, `test_req_007_req_008_difficulty_change_resets_engine_and_updates_highscore`<br>手動: `M-08` | - |
| NFR-001 | NFR-001-1 | DES-002, DES-003 | T-003 | 荘司悠翔 | `test_image_processor`: `test_nfr_001_1_build_target_sprites_1280x720_completes_within_1_second` | - |
| NFR-001 | NFR-001-2 | DES-007, DES-008 | T-008, T-012 | 大谷万尋, 全員 | `test_gui_window`: `test_nfr_001_2_timer_50ms_loop_starts_ticks_and_stops_on_reset_or_timeup`<br>手動: `M-06`, `M-07` | - |
| NFR-002 | NFR-002-1 | DES-001〜DES-008 | T-009, T-010, T-011, T-012 | 全員 | `test_gui_window`: `test_req_001_nfr_002_main_entry_launches_and_shows_window`<br>全自動テスト61件パス（Windows）＋手動テスト `M-01`〜`M-08`（Windows: チーム09確認 / macOS: チーム10受け入れテスト確認） | - |
| NFR-002 | NFR-002-2 | DES-001〜DES-006 | T-001〜T-006, T-013 | 荘司悠翔, 加藤樹 | `test_image_processor`: `test_nfr_002_cascade_loads_from_non_ascii_path_without_pyqt5`（`PyQt5` 未ロード検証含む全21件）<br>`test_game_engine`: 全19件（`PyQt5`・`cv2` 非依存） | - |

## 抜け・食い違いの確認
- 対応するテストがない AC: **なし**（機能要求 `AC-001-1`〜`AC-008-2` の24件および非機能要求 `NFR-001-1`〜`NFR-002-2` の4件、計28件すべてに自動テストおよび手動テスト項目が対応している）。
- どの REQ にも対応しないテスト・公開関数: **なし**（`app/image_processor.py` の `DES-001`〜`003`、`app/game_engine.py` の `DES-004`〜`006`、`app/gui_window.py`・`app/main.py` の `DES-007`〜`008` および全61件の自動テスト関数すべてが `REQ-001`〜`008` / `NFR-001`〜`002` のいずれかに対応している）。
- 仕様と実装が食い違っている可能性がある箇所:
  - Day 4 受け入れテストに基づく仕様更新 `CR-002`（`requirements.md v1.3` / `design.md v1.2`）のうち、ゲームエンジン側の `T-013`（`max_combo`, `is_new_highscore`）は PR #18 で実装・マージ済みであり、GUI側の `T-014`（終了時リザルトオーバーレイ描画・スコア18px太字拡大・常時1行ルールガイド表示）および手動テスト `M-09` が残タスク（`tasks.md v1.4` 参照）となっている。`T-014` のマージと `M-09` 確認をもって `v1.3` 全仕様と実装が完全一致する。
