# タスクリスト: フェイスバスター（Face Buster）

- バージョン: v1.1
- 対応: requirements.md v1.2 / design.md v1.1

## 記入ルール
- 1タスクは30分以内で終わり、テストで完了を確認できる大きさにする
- 各タスクでは TDD（先にテストを書いて失敗を確認してから実装する）で進め、テスト関数名・docstring に対応する REQ の ID を含める
- 1タスク = 1ブランチ = 1PR
- 自分の担当モジュール以外のファイルは変更しない（衝突防止）
- 完了（PR がマージされた）したら `[ ]` を `[x]` にする

## 担当者別タスク

### ① 画像認識・ターゲット画像生成モジュール（担当: 荘司悠翔）
- [ ] T-001 画像読み込みと顔自動検出・正方形切り抜き機能のテストと実装
  - 担当者: 荘司悠翔
  - ブランチ: `T-001-face-extract`
  - 対応: REQ-001（AC-001-1, AC-001-2, AC-001-3）, NFR-002 / DES-001, DES-002
  - 完了条件: 日本語パス対応の `load_image` と `extract_face_or_center`（ASCII一時パス経由での `haarcascade_frontalface_default.xml` 読込）の単体テストを先に書き、`data/test_images/faces/` 10枚中8枚以上で顔検出成功・非顔画像で中央切り抜きフォールバック（`False` 返却）・不在/破損ファイルで `ValueError` 送出の全テストが通ること
  - 確認方法: 自動テスト（`python -m unittest discover -s tests -v`）
  - ファイル: `app/image_processor.py`, `tests/test_image_processor.py`

- [ ] T-002 ダメージ画像処理3種およびニセモノHSV色相変換のテストと実装
  - 担当者: 荘司悠翔
  - ブランチ: `T-002-hit-decoy-effects`
  - 対応: REQ-002（AC-002-1）, REQ-003（AC-003-1） / DES-003
  - 完了条件: `apply_hit_effect`（`"mosaic"`, `"warp"`, `"edge"` の3種それぞれで同解像度・元画像と画素変化があること、未知の `effect_type` で `ValueError`）および `make_decoy_image`（HSV色相平均の変化・同解像度）の単体テストを先に書き、全テストが通ること
  - 確認方法: 自動テスト（`python -m unittest discover -s tests -v`）
  - ファイル: `app/image_processor.py`, `tests/test_image_processor.py`

- [ ] T-003 強敵強調＆王冠マーク・円形RGBA変換・スプライト一括生成のテストと実装
  - 担当者: 荘司悠翔
  - ブランチ: `T-003-boss-and-sprites`
  - 対応: REQ-001, REQ-004（AC-004-1）, NFR-001（NFR-001-1） / DES-003
  - 完了条件: `make_boss_image`, `to_circular_rgba`（円外の `alpha==0` 透過、`is_boss=True` での二重赤枠＋上部王冠マーク描画・文字表記なし）, `build_target_sprites`（`TargetSprites` 返却、および 1280×720 画像入力に対して 1.0秒以内に完了）の単体テストを先に書き、全テストが通ること
  - 確認方法: 自動テスト（`python -m unittest discover -s tests -v`）
  - ファイル: `app/image_processor.py`, `tests/test_image_processor.py`

### ② ゲーム進行・当たり判定・スコア・ハイスコア管理モジュール（担当: 加藤樹）
- [x] T-004 難易度パラメータ管理とハイスコアJSON永続化クラスのテストと実装
  - 担当者: 加藤樹
  - ブランチ: `T-004-params-and-highscore`
  - 対応: REQ-007（AC-007-1, AC-007-2）, REQ-008（AC-008-1, AC-008-2）, NFR-002 / DES-004, DES-005
  - 完了条件: `DifficultyParams` / `get_difficulty_params`（初級・中級・上級の全パラメータ・得点倍率・大小関係・不正値 `ValueError`）および `HighScoreStore`（JSON保存・読込・ファイル不在時や破損JSON時の `0` 安全初期化）の単体テストを先に書き、全テストが通ること
  - 確認方法: 自動テスト（`python -m unittest discover -s tests -v`）
  - ファイル: `app/game_engine.py`, `tests/test_game_engine.py`

- [x] T-005 モグラたたきモード進行・スコア計算・強敵複数HP・空振り処理のテストと実装
  - 担当者: 加藤樹
  - ブランチ: `T-005-whack-engine`
  - 対応: REQ-002（AC-002-2）, REQ-003（AC-003-2）, REQ-004（AC-004-2, AC-004-3）, REQ-005（AC-005-1〜4） / DES-006
  - 完了条件: `GameEngine` の公開属性・`start_game` / `reset`・モグラモードの `tick`（1tick最大1体スポーン・ボス同時1体上限・ニセモノ `上限-1` 体・ボス寿命2倍・30.0秒終了・秒数非換算）および `handle_click`（通常加点・コンボ上限200・難易度倍率切捨・ニセモノ-150下限0・ボス途中HP減少と撃破+500・空振り減点0/-20/-50・hit時8tick停止）の単体テストを先に書き、全テストが通ること
  - 確認方法: 自動テスト（`python -m unittest discover -s tests -v`）
  - ファイル: `app/game_engine.py`, `tests/test_game_engine.py`

- [ ] T-006 シューティングモードの移動・壁のみバウンド・重なり最前面優先判定のテストと実装
  - 担当者: 加藤樹
  - ブランチ: `T-006-shooting-engine`
  - 対応: REQ-006（AC-006-1, AC-006-2, AC-006-4, AC-006-5）, REQ-007, REQ-008 / DES-006
  - 完了条件: シューティングモードの安全領域スポーン・ニセモノ中サイズ固定・射撃寿命消滅・等速直線移動・外周10px壁のみバウンド（ターゲット間すり抜け）・`"hit"` 状態での移動停止・重なり座標クリック時の最前面（`targets` 末尾）1体のみ判定・サイズボーナス（小100/中50/大0）・終了時の `HighScoreStore` 自動更新の単体テストを先に書き、全テストが通ること
  - 確認方法: 自動テスト（`python -m unittest discover -s tests -v`）
  - ファイル: `app/game_engine.py`, `tests/test_game_engine.py`

### ③ GUI描画・イベント制御モジュール（担当: 大谷万尋）
- [ ] T-007 メインウィンドウ構成（部品①〜⑥）と画像未選択エラー制御のテストと実装
  - 担当者: 大谷万尋
  - ブランチ: `T-007-main-window-ui`
  - 対応: REQ-001（AC-001-1, AC-001-4）, REQ-007, REQ-008 / DES-008
  - 完了条件: `MainWindow` のUI部品①〜⑦配置、RGBA配列→`QPixmap` 変換ヘルパ、起動直後（`has_loaded_image == False`）で「ゲーム開始！」押下時の警告ダイアログ表示と開始防止（`AC-001-4`）、モード・難易度切替時のリセット制御の単体テスト（モック利用可）を先に書き、全テストが通ること
  - 確認方法: 自動テスト（`python -m unittest discover -s tests -v`）
  - ファイル: `app/gui_window.py`, `tests/test_gui_window.py`

- [ ] T-008 ゲームキャンバス描画（3×3穴・射撃グリッド・レーザー0.25秒・ボスHPバー）のテストと実装
  - 担当者: 大谷万尋
  - ブランチ: `T-008-game-canvas-render`
  - 対応: REQ-002（AC-002-2）, REQ-004（AC-004-2）, REQ-005, REQ-006（AC-006-2, AC-006-3）, NFR-001（NFR-001-2） / DES-007
  - 完了条件: `GameCanvas` の描画処理（`engine.targets` 先頭→末尾順描画、3×3穴、射撃場グリッド、ボス残りHPゲージ、`"hit"` 時のダメージ画像＆スコア表示、シューティングクリック時のシアン色 `RGB(0,255,255)` 幅4pxレーザーの5tick=0.25秒保持と減算）および20FPS（50ms `QTimer`）ループ制御のテストを先に書き、全テストが通ること
  - 確認方法: 自動テスト（`python -m unittest discover -s tests -v`）
  - ファイル: `app/gui_window.py`, `tests/test_gui_window.py`

- [ ] T-009 エントリポイント `app/main.py` と画像読込・エフェクト切替・エンジン実連携の実装
  - 担当者: 大谷万尋
  - ブランチ: `T-009-app-entry-wiring`
  - 対応: REQ-001〜REQ-008, NFR-001, NFR-002 / DES-007, DES-008
  - 完了条件: `app/main.py` からの起動、ファイル選択から `image_processor.load_image` / `build_target_sprites` の呼び出し（`ValueError` 時の警告ダイアログ復帰）、ヒット処理プルダウン変更時のスプライト再生成、`GameEngine` との実連携のテストを書き、全テストが通ること
  - 確認方法: 自動テスト ＋ 手動起動確認
  - ファイル: `app/gui_window.py`, `app/main.py`, `tests/test_gui_window.py`

## 統合と確認（Day 4 全員）
- [ ] T-010 全モジュールの結合と動作確認（ブランチ: `T-010-integration`）
- [ ] T-011 全自動テスト（`python -m unittest discover -s tests -v`）の実行とパス確認
- [ ] T-012 Windows / macOS 両環境での手動テスト実施

## 手動テスト項目
| No | AC | 手順 | 期待結果 | Windows | macOS |
|----|----|------|----------|---------|-------|
| M-01 | AC-001-4 | アプリ起動直後、画像を選択せずに⑤「ゲーム開始！」を押す | 「画像を選択してください」の警告ダイアログが表示され、ゲームが開始されない | | |
| M-02 | AC-001-1, AC-001-2 | ①「画像を貼り付ける」で日本語パスまたは `data/test_images/faces/face_01.png` を選択する | ステータスに顔検出成功が表示され、丸く切り抜かれたターゲットが設定される | | |
| M-03 | AC-001-3 | ①で非顔画像（`data/test_images/non_faces/non_face_01.png`）を選択する | エラーにならず中央が丸く切り抜かれ、ゲームを開始できる | | |
| M-04 | AC-002-1, AC-002-2 | ④ヒット処理を「モザイク」「膨張歪み」「劇画エッジ化」に切り替えながらターゲットを叩く | ヒットしたターゲットがその場に停止し、約0.4秒間それぞれの加工済みダメージ画像と獲得点が表示される | | |
| M-05 | AC-003-2, AC-005-3 | 中級でモグラたたきを開始し、青いニセモノおよび何もない背景をそれぞれクリックする | ニセモノで -150点＆コンボ0、背景空振りで -20点＆コンボ0になる（初級では空振り減点0点） | | |
| M-06 | AC-004-1, AC-004-2, AC-004-3 | 二重赤枠＋王冠マーク付きの強敵をクリックし続け、HPを0にする | クリックごとに上部HPゲージが減少し、HP0で撃破ボーナス（+500×倍率）が加算され、残り時間0.0秒までゲームが継続する | | |
| M-07 | AC-006-1, AC-006-2, AC-006-3 | シューティングモードで画面をクリックし、重なったターゲットや壁際を観察する | 画面下中央からクリック位置へシアン色のレーザーが約0.25秒描画され、ターゲットは壁のみで跳ね返り、重なり時は一番手前の1体のみに当たる | | |
| M-08 | AC-008-1, AC-008-2 | 30.0秒プレイしてハイスコアを更新した後、アプリを再起動する | `data/highscores.json` が生成・更新され、再起動後も更新後のハイスコアが表示される | | |

## 変更履歴
| バージョン | 日付 | 変更内容 |
|------------|------|----------|
| v0.1 | 2026-11-17 | 初版（テンプレート配置） |
| v1.0 | 2026-12-01 | `design.md v1.0` に基づき、3人分9タスク（T-001〜T-009）・統合タスク（T-010〜T-012）・手動テスト項目（M-01〜M-08）を作成 |
| v1.1 | 2026-12-01 | CR-001反映：強敵呼称および「二重赤枠＋王冠マークのみ」仕様へ更新（T-003, M-06）、完了済み T-004・T-005 にチェック反映 |
