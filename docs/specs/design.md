# 設計書: フェイスバスター（Face Buster）

- バージョン: v1.5
- 対応する要求仕様書: docs/specs/requirements.md v1.6
- 最終更新日: 2026-12-14
- ステータス: 承認済み

## 1. 全体構成（モジュール構成図）
3人のメンバが **1人1モジュール（1ファイル）** を独立して開発・単体テストできるよう、アプリケーションを **① 画像処理モジュール（荘司悠翔）**、**② ゲームロジックモジュール（加藤樹）**、**③ GUI・画面制御モジュール（大谷万尋）** の3層に分割する。
画像処理モジュールとゲームロジックモジュールは `PyQt5` に一切依存しない設計とし、GUIを起動せずに `unittest` で高速・確実に単体テストできるようにする（`NFR-002-2`）。

```mermaid
flowchart LR
    User["プレイヤー（マウス操作）"] -->|"ファイルパス / クリック座標 / 設定変更"| GUI["app/gui_window.py<br/>GUI・画面描画モジュール<br/>（担当: 大谷万尋）"]
    GUI -->|"ファイルパス・エフェクト種別・サイズ"| IMG["app/image_processor.py<br/>画像認識・ターゲット生成モジュール<br/>（担当: 荘司悠翔）"]
    IMG -->|"TargetSprites（RGBA配列群）<br/>＋顔検出有無(bool)"| GUI
    GUI -->|"start / tick(0.05s) / handle_click(x, y)"| ENG["app/game_engine.py<br/>ゲーム進行・判定・スコア管理モジュール<br/>（担当: 加藤樹）"]
    ENG -->|"スロット・移動ターゲット状態 / ClickResult / スコア"| GUI
    ENG <-->|"JSON読み書き"| JSON["data/highscores.json"]
```

- データの流れ（概要）:
  1. **画像設定時**: `gui_window.py`（担当: 大谷万尋） → `ファイルパス, エフェクト種別` → `image_processor.py`（担当: 荘司悠翔） → `TargetSprites（通常・ダメージ・ニセモノ・強敵の円形RGBA画像配列）` → `gui_window.py`（`QPixmap` に変換して保持）
  2. **ゲーム進行時**: `gui_window.py`（担当: 大谷万尋） → `モード, 難易度, tick(), handle_click(x, y)` → `game_engine.py`（担当: 加藤樹） → `ターゲット座標・HP・スコア・コンボ・ハイスコア更新結果` → `gui_window.py`（キャンバス再描画）
  3. **ハイスコア永続化**: `game_engine.py`（担当: 加藤樹） ↔ `JSONデータ` ↔ `data/highscores.json`

## 2. モジュールと責務
| モジュール（ファイル） | 責務 | 担当者 | 依存してよいもの |
|------------------------|------|--------|------------------|
| `app/image_processor.py` | 日本語パス対応の画像読み込み、OpenCV Haar Cascade による顔検出と正方形切り抜き（非検出時は中央切り抜き）、3種のヒット時ダメージエフェクト加工、HSV色相変換によるニセモノ生成、強調加工＋二重赤枠＋上部王冠マーク（文字なし）による強敵画像生成、円形アルファマスクRGBA変換 | 荘司悠翔 | `cv2` (`opencv-contrib-python`), `numpy`, Python標準ライブラリ（`pathlib`, `dataclasses` 等）※`PyQt5` 禁止 |
| `app/game_engine.py` | 3段階難易度のパラメータ・得点倍率管理、モグラたたきモード（3×3穴）とシューティングモード（安全領域スポーン・等速移動・外周10px壁のみバウンド）の進行、クリック当たり判定（重なり時の最前面1体優先・強敵HP減少・ニセモノ減点・空振り減点）、スコア・コンボ・最大コンボ・ハイスコア更新フラグの集計、`data/highscores.json` の読み書き | 加藤樹 | Python標準ライブラリ（`math`, `random`, `json`, `pathlib`, `dataclasses` 等）※`PyQt5`・`cv2` 禁止 |
| `app/gui_window.py`（および起動エントリ `app/main.py`） | PyQt5 メインウィンドウ（部品①〜⑦・スコア拡大表示・常時1行ルールガイド）の構築、画像未選択時の開始エラーダイアログ表示、RGBA配列から `QPixmap` に変換、20FPS（50ms `QTimer`）ループ制御、穴・移動ターゲット・強敵HPゲージ・シアン色レーザー（0.25秒）・ダメージ画像（0.4秒）・終了時リザルトオーバーレイの描画 | 大谷万尋 | `PyQt5`, `numpy`, `app.image_processor`, `app.game_engine`, Python標準ライブラリ |

## 3. データ構造

### 3.1 画像データ表現と座標系
- **内部処理画像**: `numpy.ndarray`, `shape=(H, W, 3)`, `dtype=uint8`, 色順 `BGR`（OpenCV標準）
- **GUI受け渡し用スプライト画像**: `numpy.ndarray`, `shape=(S, S, 4)`, `dtype=uint8`, 色順 `RGBA`（円の外側は `alpha=0` の透過）
- **キャンバス座標系**: 幅 `W = 720 px`、高さ `H = 520 px`、左上を原点 `(0, 0)`、右方向を `+x`、下方向を `+y` とする。
  - モグラたたきモードの 3×3 穴中心座標: `x ∈ {140, 360, 580}`, `y ∈ {120, 275, 430}`（計9箇所）
  - シューティングモードのスポーン安全領域: `[r + 20, W - r - 20] × [r + 20, H - r - 60]`（`r` はターゲット半径）
  - シューティングモードの壁バウンド境界: 外周から `10 px` 内側（`x - r < 10` または `x + r > W - 10` で `vx` 反転、`y - r < 10` または `y + r > H - 10` で `vy` 反転）

### 3.2 主要データクラス・定数
- **モード識別子 (`mode`)**: `"whack"`（モグラたたき） / `"shooting"`（シューティング）
- **難易度識別子 (`difficulty`)**: `"easy"`（初級） / `"normal"`（中級） / `"hard"`（上級）
- **エフェクト識別子 (`effect_type`)**: `"mosaic"`（モザイク＋赤フラッシュ） / `"warp"`（膨張歪み） / `"edge"`（劇画エッジ化）
- **ターゲット種別 (`kind`)**: `"normal"`（通常） / `"decoy"`（ニセモノ） / `"boss"`（強敵 ※内部識別子は `"boss"` を使用）
- **`TargetSprites`**（`app/image_processor.py` で定義）:
  - `face_detected: bool` — 顔が検出されたか（`False` の場合は中央切り抜き）
  - `cropped_bgr: np.ndarray` — 切り抜き後の基準正方形BGR画像 `(base_size, base_size, 3)`
  - `normal_rgba: np.ndarray` — 金枠付きの円形通常ターゲットRGBA画像（文字表記なし）
  - `hit_rgba: np.ndarray` — 選択エフェクト適用済みの赤枠付き円形ダメージRGBA画像
  - `decoy_rgba: np.ndarray` — 青枠付きのHSV色相変換ニセモノRGBA画像（文字表記なし）
  - `boss_rgba: np.ndarray` — コントラスト・赤み強調＋二重赤枠＋上部王冠マーク付きの円形強敵RGBA画像（文字表記なし）
- **`DifficultyParams`**（`app/game_engine.py` で定義、`REQ-007` 表と完全一致）:
  - `score_multiplier: float`（`1.0` / `1.2` / `1.5`）
  - `whack_normal_radius: int`（`65` / `60` / `55`）
  - `shooting_radii: tuple[int, int, int]`（小・中・大: `(45, 58, 70)` / `(40, 55, 65)` / `(35, 48, 60)`）
  - `boss_radius: int`（`80` / `75` / `70`）
  - `boss_hp: int`（`3` / `4` / `5`）
  - `max_active_whack: int`（`2` / `3` / `4`）、`max_active_shooting: int`（`3` / `5` / `6`）
  - `decoy_ratio: float`（`0.10` / `0.20` / `0.30`）、`boss_ratio: float`（`0.10` / `0.15` / `0.20`）
  - `whack_duration_sec: float`（モグラ通常・ニセモノの出現秒数: `1.5` / `1.1` / `0.8`。20FPS換算で `30` / `22` / `16` tick）
  - `shooting_duration_sec: float`（射撃通常・ニセモノの出現秒数: `3.0` / `2.5` / `2.0`。20FPS換算で `60` / `50` / `40` tick）
  - ※ボス（`kind == "boss"`）の初期出現時間は、両モードとも上記出現時間の **2.0倍**（モグラ: `60` / `44` / `32` tick、射撃: `120` / `100` / `80` tick）とする。
  - `shooting_speed_range: tuple[float, float]`（`(3.5, 6.0)` / `(5.0, 8.5)` / `(7.0, 12.0)`）
  - `miss_penalty: int`（`0` / `20` / `50`）
- **`TargetEntity`**（`app/game_engine.py` で定義、モグラ・射撃共通のターゲット状態）:
  - `slot_index: int | None`（モグラ時は `0〜8`、射撃時は `None`）
  - `x: float`, `y: float`, `vx: float`, `vy: float`
  - `radius: int`
  - `size_tier: str`（`"small"` / `"medium"` / `"large"` / `"boss"`）
  - `kind: str`（`"normal"` / `"decoy"` / `"boss"`）
  - `hp: int`, `max_hp: int`
  - `state: str`（`"active"` / `"hit"`）
  - `remaining_ticks: int`（スポーン時は難易度・モード別の出現tick数、`"hit"` 遷移時は `8` tick = `0.4秒` 固定。`0` 以下になった時点で `engine.targets` から除去）
  - `last_delta_score: int`（ヒット・減点時に画面表示するスコア増減値）
- **`ClickResult`**（`handle_click` の戻り値）:
  - `outcome: str`（`"hit_normal"` / `"hit_boss_damage"` / `"hit_boss_defeat"` / `"hit_decoy"` / `"miss"` / `"ignored"`）
  - `score_delta: int`
  - `hit_target_pos: tuple[float, float] | None`
- **`data/highscores.json` の形式**:
  ```json
  {
    "whack": {"easy": 0, "normal": 0, "hard": 0},
    "shooting": {"easy": 0, "normal": 0, "hard": 0}
  }
  ```

## 4. 公開インタフェース

### DES-001: 画像読み込み関数 `load_image`
- シグネチャ: `def load_image(file_path: str | Path) -> np.ndarray:`
- 入力 / 出力:
  - 入力: 画像ファイルパス（日本語パスを含む PNG / JPEG / BMP / WEBP）
  - 出力: BGR形式の3チャンネル画像 `np.ndarray` (`dtype=uint8`, `ndim=3`)
- 事前条件 / 事後条件: `np.fromfile` と `cv2.imdecode` を用いて日本語パスでも正常にデコードし、3チャンネルBGR配列を返す。
- 例外: ファイルが存在しない、読み込めない、または非画像ファイルの場合は `ValueError` を送出する。
- 担当者: 荘司悠翔
- 対応REQ: REQ-001（AC-001-1, AC-001-4）, NFR-002

### DES-002: 顔自動検出・正方形切り抜き関数 `extract_face_or_center`
- シグネチャ: `def extract_face_or_center(bgr_img: np.ndarray, out_size: int = 160) -> tuple[np.ndarray, bool]:`
- 入力 / 出力:
  - 入力: `bgr_img`（BGR画像配列）、`out_size`（出力の一辺ピクセル数、正の整数）
  - 出力: `(切り抜き・リサイズ後のBGR画像 shape=(out_size, out_size, 3), 顔が検出されたかを表す bool)`
- 事前条件 / 事後条件:
  - リポジトリ同梱の `data/models/haarcascade_frontalface_default.xml`（OpenCV 5.0 等で `cv2.data` が存在しない環境および日本語パス環境に対応するため、非ASCIIパスの場合は `tempfile.gettempdir()` 配下のASCII一時ファイルへコピーしてロード）を用いて顔検出を行う。
  - 1つ以上検出された場合は最大面積の顔を中心に正方形領域を切り抜いて `(out_size, out_size)` にリサイズし `True` を返す。
  - 顔が検出されなかった場合は画像中央から最大正方形を切り抜いて `(out_size, out_size)` にリサイズし `False` を返す。
- 例外: `bgr_img` が空または不正な形状の場合は `ValueError` を送出する。
- 担当者: 荘司悠翔
- 対応REQ: REQ-001（AC-001-2, AC-001-3）, NFR-001

### DES-003: 各種ターゲット画像生成関数群（ダメージ・ニセモノ・強敵・スプライト一括生成）
- シグネチャ:
  - `def apply_hit_effect(bgr_img: np.ndarray, effect_type: str) -> np.ndarray:`
  - `def make_decoy_image(bgr_img: np.ndarray) -> np.ndarray:`
  - `def make_boss_image(bgr_img: np.ndarray) -> np.ndarray:`
  - `def to_circular_rgba(bgr_img: np.ndarray, border_rgb: tuple[int, int, int], is_boss: bool = False) -> np.ndarray:`
  - `def build_target_sprites(bgr_img: np.ndarray, effect_type: str, out_size: int = 160) -> TargetSprites:`
- 入力 / 出力:
  - `apply_hit_effect`: `"mosaic"` / `"warp"` / `"edge"` のいずれかを適用した同解像度BGR配列を返す。
  - `make_decoy_image`: HSV色相を `+90`（OpenCV Hue基準）シフトし彩度を強調した青系BGR配列を返す。
  - `make_boss_image`: コントラスト・赤み強調加工を施した同解像度BGR配列（強敵用ベース画像）を返す。
  - `to_circular_rgba`: 円形アルファマスクと枠線（`is_boss=True` の場合は **二重赤枠＋上部に王冠マーク（多角形描画）のみを付与し、文字表記は行わない**）を付与した `(H, W, 4)` RGBA配列を返す。
  - `build_target_sprites`: 元画像1枚から切り抜き〜4種RGBAスプライト生成までを一括実行し `TargetSprites` を返す。
- 事前条件 / 事後条件: 出力画像の幅・高さは入力（または `out_size`）と一致し、元画像と画素値が変化していること。1280×720画像に対し1.0秒以内に完了すること。
- 例外: 未知の `effect_type` が渡された場合は `ValueError` を送出する。
- 担当者: 荘司悠翔
- 対応REQ: REQ-001, REQ-002（AC-002-1）, REQ-003（AC-003-1）, REQ-004（AC-004-1）, NFR-001

### DES-004: 難易度パラメータ取得関数 `get_difficulty_params`
- シグネチャ: `def get_difficulty_params(difficulty: str) -> DifficultyParams:`
- 入力 / 出力: `"easy"` / `"normal"` / `"hard"` を受け取り、`REQ-007` 表の数値を格納した `DifficultyParams` を返す。
- 事前条件 / 事後条件: 初級・中級・上級の大小関係（`AC-007-2`）を厳密に満たす不変オブジェクトを返す。
- 例外: 未定義の `difficulty` に対して `ValueError` を送出する。
- 担当者: 加藤樹
- 対応REQ: REQ-007（AC-007-1, AC-007-2）

### DES-005: ハイスコア永続化クラス `HighScoreStore`
- シグネチャ:
  - `class HighScoreStore:`
  - `def __init__(self, json_path: str | Path = "data/highscores.json") -> None:`
  - `def get(self, mode: str, difficulty: str) -> int:`
  - `def update_if_higher(self, mode: str, difficulty: str, score: int) -> bool:`
- 入力 / 出力:
  - `get`: 指定された `mode` × `difficulty` のハイスコア（整数、`0` 以上）を返す。
  - `update_if_higher`: `score` が既存ハイスコアを上回る場合のみ内部辞書とJSONファイルを更新して `True` を返し、それ以外は `False` を返す。
- 事前条件 / 事後条件: JSONファイルが存在しない場合やJSON構文エラー・キー欠損がある場合は例外で停止せず、全区分 `0` で初期化する（`AC-008-2`）。保存時は親ディレクトリが無ければ自動作成する。
- 例外: 未知の `mode` / `difficulty` のみ `ValueError`。ファイル破損時は例外を送出せず安全にフォールバックする。
- 担当者: 加藤樹
- 対応REQ: REQ-008（AC-008-1, AC-008-2）

### DES-006: ゲーム進行・判定エンジンクラス `GameEngine`
- シグネチャおよび公開属性（GUI側 `gui_window.py` から参照する属性名を以下に統一する）:
  - `class GameEngine:`
  - **公開インスタンス属性**:
    - `canvas_width: int`（既定 `720`）、`canvas_height: int`（既定 `520`）
    - `score: int`（現在のスコア、初期値 `0`）
    - `combo: int`（現在のコンボ数、初期値 `0`）
    - `max_combo: int`（そのプレイ中に達成した最大コンボ数、初期値 `0`）
    - `is_new_highscore: bool`（ゲーム終了時にハイスコアを更新したかどうか、初期値 `False`）
    - `remaining_sec: float`（残り秒数、初期値 `30.0`）
    - `is_playing: bool`（プレイ中かどうか、初期値 `False`）
    - `mode: str`（`"whack"` または `"shooting"`、初期値 `"whack"`）
    - `difficulty: str`（`"easy"` / `"normal"` / `"hard"`、初期値 `"easy"`）
    - `targets: list[TargetEntity]`（現在画面上に存在する `"active"` および `"hit"` 状態のターゲット一覧。先頭が奥・末尾が最前面）
    - `highscore_store: HighScoreStore`（ハイスコア管理インスタンス）
  - **公開メソッド**:
    - `def __init__(self, canvas_width: int = 720, canvas_height: int = 520, rng: random.Random | None = None, highscore_store: HighScoreStore | None = None) -> None:`
    - `def start_game(self, mode: str, difficulty: str, duration_sec: float = 30.0) -> None:`
    - `def reset(self, mode: str, difficulty: str) -> None:`
    - `def get_current_highscore(self) -> int:`
    - `def tick(self, dt_sec: float = 0.05) -> None:`
    - `def handle_click(self, x: float, y: float) -> ClickResult:`
- 入力 / 出力・動作仕様:
  - `start_game`: `mode`・`difficulty` を設定し、`score = 0`, `combo = 0`, `max_combo = 0`, `is_new_highscore = False`, `remaining_sec = duration_sec`, `targets.clear()`, `is_playing = True` に初期化する（`reset` は `is_playing = False` のまま同様に初期化する）。
  - `get_current_highscore`: 現在の `self.mode`, `self.difficulty` に対する `self.highscore_store.get(self.mode, self.difficulty)` を返す。
  - `tick`:
    1. `is_playing == False` のときは何もしない。`remaining_sec = max(0.0, round(remaining_sec - dt_sec, 4))` とし、`remaining_sec <= 0.0` に達したら `is_playing = False` に遷移して `self.is_new_highscore = self.highscore_store.update_if_higher(mode, difficulty, score)` を実行・保持し終了する（経過・残り秒数はスコアに加算しない）。
    2. **既存ターゲットの更新と寿命消滅**: `self.targets` の各要素の `remaining_ticks` を `1` 減算し、`remaining_ticks > 0` のものだけを `self.targets` に残す（モグラ・射撃ともに時間経過で自動消滅するため、ニセモノで出現枠が埋まり続けることはない）。
    3. **移動と壁バウンド（`"active"` のみ・`"hit"` は停止）**: シューティングモードでは **`state == "active"` のターゲットのみ** `x += vx, y += vy` で移動し、外周10px壁のみでバウンドする（ターゲット同士はすり抜け）。**`state == "hit"`（ダメージ表示中の0.4秒間）のターゲットは移動せずその場に固定（停止）する**。
    4. **新規スポーンと種別ごとの同時出現上限**:
       - 1回の `tick()` で新規スポーンするのは **最大1体まで** とする（現在 `state == "active"` の個体数が `max_active_whack` / `max_active_shooting` 未満のとき、スポーン確率 モグラ `0.25` / 射撃 `0.30` で1体生成し `self.targets.append(...)` する。モグラでは現在 `"active"` / `"hit"` が占有していない空き `slot_index` から選ぶ）。
       - **ボスの同時出現上限**: `self.targets` 内で `state == "active"` かつ `kind == "boss"` の個体は **同時に最大1体まで** とする（すでに `"active"` なボスがいる場合はボス抽選を行わない）。
       - **ニセモノの同時出現上限**: `state == "active"` かつ `kind == "decoy"` の個体は **`同時出現上限 - 1` 体まで** とする（画面上がすべてニセモノになるのを防止）。
       - **シューティング時のサイズ決定**: ボスは `boss_radius` (`size_tier = "boss"`)、**ニセモノは中サイズ `shooting_radii[1]` (`size_tier = "medium"`) 固定**、通常ターゲットは小・中・大 (`shooting_radii[0..2]`) から等確率でランダム選択する。
       - **初期寿命 `remaining_ticks`**: モグラ通常・ニセモノは `int(round(whack_duration_sec / 0.05))`、射撃通常・ニセモノは `int(round(shooting_duration_sec / 0.05))`、ボスは両モードともその **2倍** とする。
  - `handle_click`:
    - `is_playing == False` のときは `ClickResult("ignored", 0, None)` を返す。
    - 複数ターゲットが重なる座標では、`self.targets` の**末尾（後から出現し最前面に描画される側）から逆順に走査**し、最初に `hypot(x - tx, y - ty) <= radius` を満たした `state == "active"` な1体のみを処理する（`AC-006-2`）。
    - 通常ヒット: `combo += 1`、`max_combo = max(max_combo, combo)`、`delta = int((100 + size_bonus + min(combo * 20, 200)) * multiplier)` を加算し、`state = "hit"`, `vx = 0.0`, `vy = 0.0`, `remaining_ticks = 8`（`0.4秒`）にしてその場に停止させる。
    - ニセモノヒット: `combo = 0`、`score = max(0, score - 150)`、`state = "hit"`, `vx = 0.0`, `vy = 0.0`, `remaining_ticks = 8` にしてその場に停止させる。
    - ボスヒット: `hp -= 1`。`hp > 0` なら `"active"` のまま移動・出現を継続（スコア・コンボ不変）。`hp == 0` で撃破したら `combo += 1`、`max_combo = max(max_combo, combo)`、`delta = int((500 + min(combo * 20, 200)) * multiplier)` を加算し、`state = "hit"`, `vx = 0.0`, `vy = 0.0`, `remaining_ticks = 8` にして停止させる（ゲーム自体は `remaining_sec == 0.0` まで継続）。
    - 空振り（どの `"active"` ターゲットにも当たらない）: `combo = 0`、`score = max(0, score - params.miss_penalty)`（初級 `0` / 中級 `20` / 上級 `50`）。
- 事前条件 / 事後条件: `rng`（乱数生成器）を外部注入できるため、単体テストでシード固定による完全な再現テストが可能。
- 例外: 未定義の `mode` / `difficulty` 指定時は `ValueError`。
- 担当者: 加藤樹
- 対応REQ: REQ-002（AC-002-2）, REQ-003（AC-003-2）, REQ-004（AC-004-2, AC-004-3）, REQ-005（AC-005-1〜4）, REQ-006（AC-006-1, AC-006-2, AC-006-4, AC-006-5）, REQ-007, REQ-008

### DES-007: ゲームキャンバスウィジェット `GameCanvas`
- シグネチャ: `class GameCanvas(QWidget):`（`app/gui_window.py` 内）
- 入力 / 出力: `GameEngine` の現在のターゲット一覧と `QPixmap` スプライト群を参照して描画し、マウス左クリックイベントを `MainWindow` 経由で `GameEngine.handle_click` に渡す。
- 事前条件 / 事後条件:
  - ターゲットは `engine.targets` の先頭から末尾の順に描画する（末尾が最前面になり、当たり判定の優先順と完全一致する）。
  - ボスが `"active"` の間はターゲット上部に残りHPゲージを描画する（`AC-004-2`）。
  - `"hit"` 状態のターゲット（`8 tick = 0.4秒`）はダメージ画像とスコア増減テキストを描画する（`AC-002-2`）。
  - シューティングモードでのクリック時は、画面下部中央 `(W // 2, H)` からクリック座標まで **シアン色 `RGB(0, 255, 255)`・線幅 `4px` のレーザーを `5 tick`（`0.25秒間`）** 描画する（`AC-006-3`）。
  - ゲーム終了状態（`not engine.is_playing and engine.remaining_sec <= 0.0`）のときは、キャンバス上に半透明パネルのリザルトオーバーレイを描画し、最終スコア（`engine.score`）、最大コンボ数（`engine.max_combo`）、ハイスコア更新時（`engine.is_new_highscore == True`）の `"NEW HIGH SCORE!"` バッジ、および「⑤『ゲーム開始！』ボタンでもう一度プレイ」のリトライ案内を表示する（`AC-005-4`, `AC-006-5`）。
  - 最小サイズを `720×520` とした上で伸縮可能（`QSizePolicy.Expanding`）とし、ウィンドウ最大化・リサイズ時は論理座標系 `720×520` の縦横比（`720:520`）を維持した中央ビューポート（`scale = min(width / 720, height / 520)`）へ `QPainter` 変換で拡大描画する。左クリック時はウィジェット座標を論理座標 `(0..720, 0..520)` へ逆変換（`widget_to_logical_pos`）して `clicked` シグナルを発火し、外周レターボックス余白のクリックは無視する（`CR-005`）。
- 例外: なし
- 担当者: 大谷万尋
- 対応REQ: REQ-002（AC-002-2）, REQ-004（AC-004-2）, REQ-005（AC-005-4）, REQ-006（AC-006-2, AC-006-3, AC-006-5）

### DES-008: メインウィンドウ `MainWindow` およびエントリポイント `app/main.py`
- シグネチャ: `class MainWindow(QMainWindow):` / `def main() -> None:`
- 入力 / 出力: GUI部品①〜⑦を配置し、ユーザー操作を受け付ける。
- 事前条件 / 事後条件:
  - 起動直後は `has_loaded_image = False`（画像未選択状態）とする。この状態で⑤「ゲーム開始！」が押された場合は `QMessageBox.warning` で「画像を選択してください」を表示し、`engine.start_game` を呼ばない（`AC-001-4`）。
  - ①で有効な画像を読み込んだら `build_target_sprites` を呼び、`has_loaded_image = True` に更新する。
  - ④ヒット画像処理プルダウン変更時は、読み込み済み画像に対してスプライトを再生成する。
  - ②モード・③難易度変更時はゲームをリセットし、⑥バーのハイスコア表示を `HighScoreStore.get` の値に更新する。
  - ⑥ステータス・スコア表示バーのスコア・ハイスコア・コンボ数・残り時間は拡大太字（`18px` bold 以上）で表示し、プレイ中の視認性を確保する。
  - ⑦ `GameCanvas` の右隣（同一 `QHBoxLayout` 内）に縦長の専用サイドパネル `combo_panel` を配置し、その中に縦向き（`Qt.Vertical`、下から上へ伸長、バー内テキスト非表示 `setTextVisible(False)`、高さ方向に伸縮する大型サイズ）のコンボボーナス進捗ゲージ `combo_gauge: QProgressBar`（範囲 `0..10`）、上部の現在ボーナス加算値ラベル `combo_bonus_label: QLabel`（横書き太字 `"+0"`〜`"MAX!\n+200"`）、および下部の段階表示ラベル `combo_step_label: QLabel`（横書き太字 `"0 / 10"`〜`"10 / 10 MAX"`）を配置する。`update_status_bar` にて `min(engine.combo, 10)` を反映し、コンボ数に応じてバー・パネル枠・ラベルの色を段階的に変化させ（`0`: グレー、`1..4`: シアン/青緑、`5..9`: オレンジ、`10` 以上: 金色MAX強調）、空振り・ニセモノ被弾・ゲームリセット時は `0`（`"+0"`, `"0 / 10"`）に戻す（`CR-004`, `CR-006`）。
  - ウィンドウ上部に常時表示の1行ルールガイドラベル（通常＝金枠 `+100点＋コンボ`、ニセモノ＝青枠 `-150点＆コンボ0`、強敵＝王冠＋二重赤枠 `複数回ヒットで+500点`）を配置する。
  - 初回ウィンドウ表示時（`showEvent`、未最大化・明示リサイズ前の場合）、上部バーの横幅により `canvas.width() > 720` となっていれば、利用可能デスクトップ高さを上限として初期ウィンドウ高さを `canvas` が `720:520` 比率になる高さへ自動調整し、起動直後の左右黒帯余白をなくす（`CR-005`）。
- 例外: `load_image` が `ValueError` を送出した場合は `QMessageBox.warning` でエラー通知し、クラッシュさせずに再選択可能な状態を維持する。
- 担当者: 大谷万尋
- 対応REQ: REQ-001（AC-001-1, AC-001-4）, REQ-007, REQ-008, NFR-001, NFR-002

## 5. 画面の状態遷移
| 現在の状態 | イベント | 次の状態 | 備考 |
|------------|----------|----------|------|
| `INIT`（初期・画像未選択） | ⑤「ゲーム開始！」押下 | `INIT`（変化なし） | エラーダイアログ「画像を選択してください」を表示（`AC-001-4`） |
| `INIT`（初期・画像未選択） | ①「画像を貼り付ける」で有効な画像を選択 | `READY`（待機中） | 顔自動切り抜き＆4種スプライト生成、ステータスバー更新 |
| `INIT` / `READY` | ①で破損ファイル・非画像を選択 | 元の状態を維持 | エラーダイアログを表示し、異常終了しない |
| `READY`（待機中） | ⑤「ゲーム開始！」押下 | `PLAYING`（プレイ中） | スコア0・コンボ0・残り30.0秒で `QTimer(50ms)` 開始 |
| `PLAYING`（プレイ中） | ⑦キャンバス左クリック | `PLAYING`（プレイ中） | 当たり判定・スコア計算・0.4秒ダメージ表示・0.25秒レーザー描画 |
| `PLAYING`（プレイ中） | ②モード切替 または ③難易度切替 | `READY`（待機中） | タイマー停止・初期状態リセット・該当ハイスコア表示更新 |
| `PLAYING`（プレイ中） | 残り時間が `0.0秒` に到達 | `RESULT`（終了・結果表示） | タイマー停止・キャンバス上にリザルトオーバーレイ（最終スコア・最大コンボ・ハイスコア更新有無・リトライ案内）を表示・ハイスコア更新時は `data/highscores.json` 保存 |
| `RESULT`（終了・結果表示） | ⑤「ゲーム開始！」押下 | `PLAYING`（プレイ中） | 同じ画像・選択中モード＆難易度で再スタート |
| `RESULT`（終了・結果表示） | ①で別の画像を選択 | `READY`（待機中） | 新しい画像でスプライトを再生成 |

## 6. エラー処理の方針
1. **日本語パス・画像およびカスケードXML読み込み対応**: Windows 環境の OpenCV は日本語を含むファイルパスを直接開けないため、画像は `cv2.imread` を使わず必ず `np.fromfile` + `cv2.imdecode` を使用し、カスケード識別器（`data/models/haarcascade_frontalface_default.xml`）もパスに非ASCII文字が含まれる場合は `tempfile.gettempdir()` 下のASCIIファイル名にコピーしてから `cv2.CascadeClassifier` で読み込む。存在しないファイルや壊れた画像では `image_processor.load_image` が `ValueError` を送出し、`gui_window` 側がキャッチして警告ダイアログを表示する。
2. **顔未検出時のフォールバック**: イラスト・風景など顔が検出されない画像では例外にせず、中央の最大正方形領域を切り抜いて `(cropped, False)` を返し、ステータスバーに「画像中央を切り抜きました」と表示する（`AC-001-3`）。
3. **画像未選択での開始防止**: 起動直後（または読み込み失敗直後）の `has_loaded_image == False` 状態ではゲーム開始をブロックし、「画像を選択してください」ダイアログを表示する（`AC-001-4`）。
4. **ハイスコアJSONの不在・破損**: 初回起動時（ファイルなし）や手動編集によるJSON破損時は、`HighScoreStore` 内で `OSError` / `json.JSONDecodeError` を捕捉し、全区分 `0` で安全に初期化する（`AC-008-2`）。

## 7. テスト方針
- **単体テスト（自動実行：`python -m unittest discover -s tests -v`）**:
  - `tests/test_image_processor.py`:
    - 日本語ファイル名を含む画像読み込みテスト（`AC-001-1`）
    - `data/test_images/faces/` 10枚に対する顔検出成功枚数（8枚以上）と切り抜き検証（`AC-001-2`）
    - `data/test_images/non_faces/` に対する中央切り抜きフォールバック検証（`AC-001-3`）
    - 3種ダメージエフェクト・HSVニセモノ生成・BOSS強調画像の解像度一致および画素変化検証（`AC-002-1`, `AC-003-1`, `AC-004-1`）
    - 1280×720画像の1.0秒以内処理完了ベンチマーク（`NFR-001-1`）
  - `tests/test_game_engine.py`:
    - 3段階難易度のパラメータ大小関係・得点倍率検証（`AC-007-1`, `AC-007-2`）
    - 通常ヒット・コンボ上限200・サイズボーナス・ニセモノ-150（下限0・コンボ0）・空振り減点（0/-20/-50）の計算検証（`AC-003-2`, `AC-005-2`, `AC-005-3`, `AC-006-2`, `AC-006-4`）
    - ボス途中ヒット（HP減少・消滅しない）とHP=0撃破（+500×倍率・0.4秒=8tickヒット表示・ゲーム継続）検証（`AC-002-2`, `AC-004-2`, `AC-004-3`）
    - シューティングモードの外周10px壁バウンド・ターゲット同士すり抜け・重なり座標クリック時の最前面1体のみヒット検証（`AC-006-1`, `AC-006-2`）
    - 30.0秒経過でのゲーム終了・経過秒数がスコアに加算されないこと・`max_combo` および `is_new_highscore` が正しく集計・リセットされることの検証（`AC-005-4`, `AC-006-5`, `AC-008-1`）
    - 一時ディレクトリを用いた `HighScoreStore` の保存・読み込み・破損JSON復旧テスト（`AC-008-1`, `AC-008-2`）
  - `tests/test_gui_window.py`:
    - 画像未選択時の開始警告ダイアログ・開始防止検証（`AC-001-4`）
    - キャンバス描画（3×3穴・射撃グリッド・強敵HPバー・0.25秒シアンレーザー・0.4秒ダメージ表示）および終了時リザルトオーバーレイ・スコア文字拡大・常時ルールガイド表示の検証（`AC-002-2`, `AC-004-2`, `AC-005-4`, `AC-006-3`, `AC-006-5`）
- **テスト画像の置き場所と正解定義**:
  - `data/test_images/faces/`: 利用条件を確認済みの正面顔画像10枚（`face_01.png` 〜 `face_10.png`）を配置し、`data/test_images/ground_truth.json` に各画像の期待される顔中心座標範囲を記録する。
  - `data/test_images/non_faces/`: 顔を含まない風景・図形画像2枚以上を配置する。
- **手動テスト（Day 4 統合時に Windows / macOS 両方で確認）**:
  - 画像未選択で「ゲーム開始！」を押した際にエラーダイアログが出ること（`AC-001-4`）
  - シューティングモードでクリック時にシアン色レーザー（幅4px）が約0.25秒表示されること（`AC-006-3`）
  - 強敵のHPゲージと二重赤枠＋王冠マークが視認でき、20FPSで遅延なく操作できること（`NFR-001-2`）

## 8. 要求との対応表
| REQ / NFR | DES | 備考 |
|-----------|-----|------|
| REQ-001（画像読込・顔切抜・未選択エラー） | DES-001, DES-002, DES-003, DES-008 | 読込・顔切抜は `image_processor`、未選択ダイアログは `gui_window` |
| REQ-002（ダメージ画像処理・0.4秒表示） | DES-003, DES-006, DES-007 | 画像加工は `image_processor`、8tick管理と描画は `game_engine`・`gui_window` |
| REQ-003（ニセモノ色相変換・-150減点） | DES-003, DES-006 | HSV変換は `image_processor`、減点・コンボリセットは `game_engine` |
| REQ-004（強敵強調＆王冠マーク・複数HP撃破） | DES-003, DES-006, DES-007 | 二重赤枠＋王冠マークは `image_processor`、HP管理は `game_engine`、HPバーは `gui_window` |
| REQ-005（モグラたたき進行・空振り処理） | DES-006, DES-007, DES-008 | 3×3穴ロジック・スコア・30秒管理は `game_engine` |
| REQ-006（射撃進行・壁バウンド・最前面判定・レーザー） | DES-006, DES-007, DES-008 | 移動・壁バウンド・重なり逆順判定は `game_engine`、レーザー描画は `gui_window` |
| REQ-007（3段階難易度パラメータ・得点倍率） | DES-004, DES-006, DES-008 | パラメータ定義と倍率適用は `game_engine` |
| REQ-008（ハイスコア記録・JSON保存） | DES-005, DES-006, DES-008 | JSON読み書き・破損復旧は `HighScoreStore`（`game_engine`） |
| NFR-001（1.0秒以内生成・20FPS動作） | DES-002, DES-003, DES-007, DES-008 | スプライト事前生成方式によりプレイ中の画像加工負荷をゼロにする |
| NFR-002（Win/Mac対応・GUIなし単体テスト） | DES-001〜DES-008 | `image_processor` と `game_engine` から `PyQt5` 依存を完全排除 |

## 9. 設計判断の記録
| 論点 | 採用案 | 却下案 | 理由 |
|------|--------|--------|------|
| モジュール間の画像受け渡し形式 | `image_processor` は `RGBA uint8` の `np.ndarray` を返し、`gui_window` 側で `QPixmap` に変換する | `image_processor` 内で `QPixmap` を生成して返す | `image_processor` が `PyQt5`（および `QApplication` 初期化）に依存しなくなり、ヘッドレス環境でも単体テストが容易になるため（`NFR-002-2`） |
| ヒット時ダメージ画像・ニセモノ・ボス画像の生成タイミング | 画像選択時（およびエフェクト変更時）に4種のスプライトを事前生成してキャッシュする | ゲーム中のヒット・出現のたびに毎フレームOpenCV加工を実行する | プレイ中（20FPSループ中）のCPU負荷を最小化し、`NFR-001` の応答性を確実に満たすため |
| 重なり時の最前面判定と描画順の整合 | `targets` リストを先頭→末尾の順で描画し、クリック判定は末尾→先頭へ逆順走査する | 描画順と判定順を別々のZ値で管理する | 追加の状態変数なしで「見た目の最前面＝当たり判定の最優先」が常に保証され、バグが起きにくいため（`AC-006-2`） |

## 10. 変更履歴
| バージョン | 日付 | 変更内容 |
|------------|------|----------|
| v0.1 | 2026-11-17 | 初版（テンプレート配置） |
| v0.2 | 2026-11-30 | `requirements.md v1.0` に基づき、3モジュール構成・データ構造・公開インタフェース（DES-001〜008）・状態遷移・エラー処理・テスト方針・要求対応表の草案を作成（担当者はDay 3で決定するため空欄） |
| v0.3 | 2026-11-30 | PR #4 レビュー反映：`GameEngine` の公開属性名（`targets`, `remaining_sec` 等）の統一・明記、シューティング出現寿命（`shooting_duration_sec`・ボス2倍寿命）、1tick1体スポーンとボス同時1体/ニセモノ `上限-1` 制限＆ニセモノ中サイズ固定、`"hit"` 状態中の移動停止を明記 |
| v1.0 | 2026-12-01 | Day 3 設計レビューにて3モジュールの担当者（①荘司悠翔、②加藤樹、③大谷万尋）を記入し、v1.0（承認済み）として確定 |
| v1.1 | 2026-12-01 | CR-001反映：呼称を「ボス」から「強敵」に統一（内部識別子は維持）、強敵スプライトの描画を「二重赤枠＋上部王冠マークのみ（文字なし）」に変更、`opencv-contrib-python` を明記 |
| v1.2 | 2026-12-08 | CR-002反映：`GameEngine` に `max_combo`・`is_new_highscore` 属性を追加（DES-006）、`GameCanvas` の終了時リザルトオーバーレイ描画（DES-007）、`MainWindow` のスコア18px太字強調および常時1行ルールガイド表示（DES-008）を追記 |
| v1.3 | 2026-12-13 | CR-004反映：`MainWindow`（DES-008）の⑥バーにコンボボーナス進捗ゲージ `combo_gauge`（0〜10コンボ・段階色変化・10コンボMAX強調）を追記 |
| v1.4 | 2026-12-14 | CR-005反映：`GameCanvas`（DES-007）に縦横比（`720:520`）維持中央拡大描画・クリック論理座標逆変換（レターボックス余白無視）、`MainWindow`（DES-008）に初回表示時の `720:520` 比率ウィンドウ高さ自動調整を追記 |
| v1.5 | 2026-12-14 | CR-006反映：`MainWindow`（DES-008）の `combo_gauge` を `GameCanvas` 右隣の専用縦長パネル `combo_panel` 内での大型縦置き（`Qt.Vertical`）＋`combo_bonus_label` 構成へ更新 |
