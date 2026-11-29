# テスト画像データセット（`data/test_images/`）

`docs/specs/requirements.md`（REQ-001: AC-001-2, AC-001-3）の合否判定に使用するテスト画像と正解データです。
すべての画像はパブリックドメインまたは学術・商用利用可能な公開データセット（CC BY 4.0 / CC0）から取得しています。

## 構成
- `faces/`（計10枚：正面顔画像）
  - `face_01.png`: Grace Hopper 肖像（Public Domain, US Navy / `matplotlib` サンプル）
  - `face_02.png`: Eileen Collins 肖像（Public Domain, NASA / `scikit-image` サンプル）
  - `face_03.png` 〜 `face_10.png`: AT&T Laboratories Cambridge Olivetti Faces Dataset（CC BY 4.0）
- `non_faces/`（計2枚：顔を含まない画像）
  - `non_face_01.png`: コーヒーカップ写真（CC0 Public Domain / `scikit-image` サンプル）
  - `non_face_02.png`: チェッカーボード図形（Public Domain / `scikit-image` サンプル）
- `ground_truth.json`: 各画像の顔有無・画像サイズ・期待される顔中心座標と許容誤差（px）・出典ライセンスの記録
