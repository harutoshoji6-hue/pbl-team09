# フェイスバスター（Face Buster） — チーム09

自分の好きな写真やイラスト1枚を読み込み、OpenCV による**顔自動検出・切り抜き**、**3種のリアルタイムダメージ画像処理**、**HSV色相変換によるニセモノ生成**、**強調加工＋二重赤枠・王冠マークによる強敵生成**を適用して遊べるデスクトップゲームです。
「モグラたたきモード」と「シューティングモード」の2モード ×「初級・中級・上級」の3難易度に対応しています。

## 1. 動作環境
- **OS**: Windows / macOS
- **Python**: 3.10 以上
- **使用ライブラリ**: `opencv-contrib-python`, `numpy`, `PyQt5`（および Python 標準ライブラリ）
  - ※授業の画像処理演習で作成した仮想環境（Windows: `C:\sdd\improc\.venv` / macOS: `~/sdd/improc/.venv`）には上記ライブラリがすべて導入済みのため、追加インストールなしでそのまま起動できます。

## 2. アプリの起動方法
> **注意**: Antigravity 2.0 内蔵ターミナルでは GUI ウィンドウが表示されないため、**Windows PowerShell**（macOS は標準の**ターミナル**）を開いて実行してください。

### Windows（PowerShell）
授業の仮想環境をそのまま使う場合：
```powershell
cd <cloneしたpbl-team09フォルダのパス>
C:\sdd\improc\.venv\Scripts\python.exe -m app.main
```

新しく仮想環境を作る場合：
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install opencv-contrib-python numpy PyQt5
python -m app.main
```

### macOS（ターミナル）
授業の仮想環境をそのまま使う場合：
```bash
cd <cloneしたpbl-team09フォルダのパス>
~/sdd/improc/.venv/bin/python -m app.main
```

新しく仮想環境を作る場合：
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install opencv-contrib-python numpy PyQt5
python -m app.main
```

## 3. 自動テストの実行方法
```powershell
# Windows（授業の仮想環境を使う場合）
C:\sdd\improc\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
```bash
# macOS（授業の仮想環境を使う場合）
~/sdd/improc/.venv/bin/python -m unittest discover -s tests -v
```

## 4. 仕様書・テスト画像の場所
- **要求仕様書**: `docs/specs/requirements.md`（画面スケッチ: `docs/specs/screen_sketch.png`）
- **設計書**: `docs/specs/design.md`
- **タスクリスト・手動テスト項目（`M-01`〜`M-08`）**: `docs/specs/tasks.md`
- **変更要求記録**: `docs/specs/change_requests.md`
- **テスト用画像**:
  - 正面顔画像（10枚）: `data/test_images/faces/face_01.png` 〜 `face_10.png`
  - 非顔画像（2枚）: `data/test_images/non_faces/non_face_01.png` 〜 `non_face_02.png`
