"""Unit tests for app.image_processor (T-001, T-002, T-003: DES-001, DES-002, DES-003).

Covers REQ-001, REQ-002, REQ-003, REQ-004 (AC-004-1), NFR-001 (NFR-001-1), and NFR-002.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from app import image_processor

REPO_ROOT = Path(__file__).resolve().parent.parent
TEST_IMAGES_DIR = REPO_ROOT / "data" / "test_images"
FACES_DIR = TEST_IMAGES_DIR / "faces"
NON_FACES_DIR = TEST_IMAGES_DIR / "non_faces"
GROUND_TRUTH_PATH = TEST_IMAGES_DIR / "ground_truth.json"
CASCADE_SRC_PATH = REPO_ROOT / "data" / "models" / "haarcascade_frontalface_default.xml"


class TestLoadImage(unittest.TestCase):
    """Tests for DES-001: load_image (REQ-001, NFR-002)."""

    def test_req_001_ac_001_1_load_image_formats_and_japanese_path(self) -> None:
        """REQ-001 (AC-001-1): PNG/JPEG/BMP/WEBP and Japanese paths load as uint8 BGR."""
        sample = np.zeros((64, 80, 3), dtype=np.uint8)
        sample[:, :, 0] = 30
        sample[:, :, 1] = 120
        sample[:, :, 2] = 210

        with tempfile.TemporaryDirectory() as tmpdir:
            jp_dir = Path(tmpdir) / "日本語フォルダ"
            jp_dir.mkdir(parents=True, exist_ok=True)

            for ext in (".png", ".jpg", ".bmp", ".webp"):
                file_path = jp_dir / f"テスト画像{ext}"
                ok, encoded = cv2.imencode(ext, sample)
                self.assertTrue(ok, f"Failed to encode test image for {ext}")
                file_path.write_bytes(encoded.tobytes())

                # Verify both Path and str inputs work.
                for candidate in (file_path, str(file_path)):
                    loaded = image_processor.load_image(candidate)
                    self.assertIsInstance(loaded, np.ndarray)
                    self.assertEqual(loaded.dtype, np.uint8)
                    self.assertEqual(loaded.ndim, 3)
                    self.assertEqual(loaded.shape, (64, 80, 3))

    def test_req_001_ac_001_4_load_image_invalid_inputs_raise_value_error(self) -> None:
        """REQ-001 (AC-001-4): Missing, empty, non-image, or directory paths raise ValueError."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)

            # Non-existent file (with Japanese characters)
            missing_path = tmp_path / "存在しない画像.png"
            with self.assertRaises(ValueError):
                image_processor.load_image(missing_path)

            # Non-image text file
            text_file = tmp_path / "not_an_image.png"
            text_file.write_text("this is not an image", encoding="utf-8")
            with self.assertRaises(ValueError):
                image_processor.load_image(text_file)

            # Empty 0-byte file
            empty_file = tmp_path / "empty.jpg"
            empty_file.write_bytes(b"")
            with self.assertRaises(ValueError):
                image_processor.load_image(empty_file)

            # Directory path instead of a file
            with self.assertRaises(ValueError):
                image_processor.load_image(tmp_path)


class TestExtractFaceOrCenter(unittest.TestCase):
    """Tests for DES-002: extract_face_or_center (REQ-001, NFR-002)."""

    def test_req_001_ac_001_2_detects_at_least_8_of_10_faces(self) -> None:
        """REQ-001 (AC-001-2): Detects faces in at least 8 of 10 test face images and outputs square BGR."""
        ground_truth = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
        face_entries = ground_truth["faces"]
        self.assertEqual(len(face_entries), 10)

        detected_count = 0
        for filename in sorted(face_entries.keys()):
            img = image_processor.load_image(FACES_DIR / filename)
            cropped, detected = image_processor.extract_face_or_center(img, out_size=160)

            self.assertIsInstance(cropped, np.ndarray)
            self.assertEqual(cropped.shape, (160, 160, 3))
            self.assertEqual(cropped.dtype, np.uint8)
            self.assertIsInstance(detected, bool)

            if detected:
                detected_count += 1

        self.assertGreaterEqual(
            detected_count,
            8,
            f"Expected at least 8/10 face detections, got {detected_count}/10",
        )

    def test_req_001_ac_001_2_crops_around_face_and_respects_out_size(self) -> None:
        """REQ-001 (AC-001-2): Face crop zooms to detected face region and matches requested out_size."""
        # face_02.png is 512x512 with face centered around (224, 113) — far from image center (256, 256).
        img = image_processor.load_image(FACES_DIR / "face_02.png")
        cropped, detected = image_processor.extract_face_or_center(img, out_size=128)

        self.assertEqual(cropped.shape, (128, 128, 3))
        self.assertEqual(cropped.dtype, np.uint8)
        self.assertTrue(detected, "Expected face_02.png to be detected as a face")

        naive_center_resize = cv2.resize(img, (128, 128), interpolation=cv2.INTER_AREA)
        self.assertFalse(
            np.array_equal(cropped, naive_center_resize),
            "Face-detected crop should focus on the face region rather than returning full image",
        )

    def test_req_001_ac_001_3_non_face_images_fallback_to_center_crop(self) -> None:
        """REQ-001 (AC-001-3): Non-face images return (center-cropped square, False) without raising."""
        ground_truth = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
        non_face_entries = ground_truth["non_faces"]
        self.assertGreaterEqual(len(non_face_entries), 2)

        for filename in sorted(non_face_entries.keys()):
            img = image_processor.load_image(NON_FACES_DIR / filename)
            cropped, detected = image_processor.extract_face_or_center(img, out_size=160)

            self.assertFalse(detected, f"Expected no face in {filename}")
            self.assertIsInstance(cropped, np.ndarray)
            self.assertEqual(cropped.shape, (160, 160, 3))
            self.assertEqual(cropped.dtype, np.uint8)

    def test_req_001_ac_001_3_synthetic_rectangle_exact_center_square_crop(self) -> None:
        """REQ-001 (AC-001-3): Rectangular non-face image is cropped strictly to the center maximum square."""
        img = np.zeros((200, 400, 3), dtype=np.uint8)
        # Left margin (blue), center 200x200 square (green), right margin (red)
        img[:, :100] = (255, 0, 0)
        img[:, 100:300] = (0, 255, 0)
        img[:, 300:] = (0, 0, 255)

        cropped, detected = image_processor.extract_face_or_center(img, out_size=100)

        self.assertFalse(detected)
        self.assertEqual(cropped.shape, (100, 100, 3))
        self.assertEqual(cropped.dtype, np.uint8)
        expected = np.full((100, 100, 3), (0, 255, 0), dtype=np.uint8)
        np.testing.assert_array_equal(cropped, expected)

    def test_req_001_extract_face_invalid_inputs_raise_value_error(self) -> None:
        """REQ-001 / DES-002: Empty image, invalid channel shape, or non-positive out_size raise ValueError."""
        valid_img = np.zeros((100, 100, 3), dtype=np.uint8)

        # Empty array
        with self.assertRaises(ValueError):
            image_processor.extract_face_or_center(np.empty((0, 0, 3), dtype=np.uint8))

        # 2D grayscale array
        with self.assertRaises(ValueError):
            image_processor.extract_face_or_center(np.zeros((100, 100), dtype=np.uint8))

        # 4-channel RGBA array
        with self.assertRaises(ValueError):
            image_processor.extract_face_or_center(np.zeros((100, 100, 4), dtype=np.uint8))

        # Non-positive out_size
        with self.assertRaises(ValueError):
            image_processor.extract_face_or_center(valid_img, out_size=0)
        with self.assertRaises(ValueError):
            image_processor.extract_face_or_center(valid_img, out_size=-16)

    def test_nfr_002_cascade_loads_from_non_ascii_path_without_pyqt5(self) -> None:
        """NFR-002 / DES-002: Works without PyQt5 and loads Haar Cascade XML even from a Japanese path."""
        self.assertNotIn("PyQt5", sys.modules)

        img = image_processor.load_image(FACES_DIR / "face_01.png")
        with tempfile.TemporaryDirectory() as tmpdir:
            jp_cascade_dir = Path(tmpdir) / "日本語モデル"
            jp_cascade_dir.mkdir(parents=True, exist_ok=True)
            jp_cascade_path = jp_cascade_dir / "haarcascade_frontalface_default.xml"
            shutil.copyfile(CASCADE_SRC_PATH, jp_cascade_path)

            with mock.patch.object(image_processor, "CASCADE_PATH", jp_cascade_path):
                cropped, detected = image_processor.extract_face_or_center(img, out_size=160)

        self.assertEqual(cropped.shape, (160, 160, 3))
        self.assertTrue(detected, "Expected face detection to succeed via ASCII temp copy")


class TestApplyHitEffect(unittest.TestCase):
    """Tests for DES-003: apply_hit_effect (REQ-002 / AC-002-1)."""

    def test_req_002_ac_002_1_three_effects_preserve_resolution_and_change_pixels(self) -> None:
        """REQ-002 (AC-002-1): mosaic/warp/edge keep exact shape & uint8 and alter pixel values."""
        src = image_processor.load_image(FACES_DIR / "face_01.png")
        square_img, _ = image_processor.extract_face_or_center(src, out_size=160)
        rect_img = cv2.resize(src, (140, 96), interpolation=cv2.INTER_AREA)

        for sample in (square_img, rect_img):
            original_copy = sample.copy()
            results: dict[str, np.ndarray] = {}

            for effect_type in ("mosaic", "warp", "edge"):
                out = image_processor.apply_hit_effect(sample, effect_type)

                self.assertIsInstance(out, np.ndarray)
                self.assertEqual(out.shape, sample.shape)
                self.assertEqual(out.dtype, np.uint8)
                np.testing.assert_array_equal(
                    sample,
                    original_copy,
                    err_msg=f"apply_hit_effect({effect_type!r}) must not mutate input in-place",
                )
                self.assertFalse(
                    np.array_equal(out, sample),
                    f"apply_hit_effect({effect_type!r}) must produce changed pixel values",
                )
                results[effect_type] = out

            # Ensure all 3 effects are visually distinct from one another.
            self.assertFalse(np.array_equal(results["mosaic"], results["warp"]))
            self.assertFalse(np.array_equal(results["mosaic"], results["edge"]))
            self.assertFalse(np.array_equal(results["warp"], results["edge"]))

    def test_req_002_ac_002_1_unknown_effect_or_invalid_image_raises_value_error(self) -> None:
        """REQ-002 (AC-002-1) / DES-003: Unknown effect_type or invalid image raises ValueError."""
        valid_img = np.full((80, 80, 3), (60, 120, 180), dtype=np.uint8)

        for bad_effect in ("unknown", "", "blur", "MOSAIC"):
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {bad_effect!r}"):
                image_processor.apply_hit_effect(valid_img, bad_effect)

        for bad_img in (
            np.empty((0, 0, 3), dtype=np.uint8),
            np.zeros((64, 64), dtype=np.uint8),
            np.zeros((64, 64, 4), dtype=np.uint8),
        ):
            with self.assertRaises(ValueError):
                image_processor.apply_hit_effect(bad_img, "mosaic")


class TestMakeDecoyImage(unittest.TestCase):
    """Tests for DES-003: make_decoy_image (REQ-003 / AC-003-1)."""

    def test_req_003_ac_003_1_make_decoy_image_shifts_hsv_hue_on_color_image(self) -> None:
        """REQ-003 (AC-003-1): Decoy image preserves resolution and changes mean HSV Hue to blue."""
        src = image_processor.load_image(FACES_DIR / "face_01.png")
        square_img, _ = image_processor.extract_face_or_center(src, out_size=160)
        rect_img = cv2.resize(src, (150, 100), interpolation=cv2.INTER_AREA)

        for sample in (square_img, rect_img):
            original_copy = sample.copy()
            decoy = image_processor.make_decoy_image(sample)

            self.assertIsInstance(decoy, np.ndarray)
            self.assertEqual(decoy.shape, sample.shape)
            self.assertEqual(decoy.dtype, np.uint8)
            np.testing.assert_array_equal(sample, original_copy)
            self.assertFalse(np.array_equal(decoy, sample))

            orig_hsv = cv2.cvtColor(sample, cv2.COLOR_BGR2HSV)
            decoy_hsv = cv2.cvtColor(decoy, cv2.COLOR_BGR2HSV)
            orig_hue_mean = float(orig_hsv[:, :, 0].mean())
            decoy_hue_mean = float(decoy_hsv[:, :, 0].mean())
            self.assertNotAlmostEqual(orig_hue_mean, decoy_hue_mean, places=1)
            self.assertGreater(abs(decoy_hue_mean - orig_hue_mean), 15.0)
            # Decoy should be bluish (Blue channel mean > Red channel mean on portrait).
            self.assertGreater(float(decoy[:, :, 0].mean()), float(decoy[:, :, 2].mean()))

    def test_req_003_ac_003_1_make_decoy_image_shifts_hue_on_grayscale_face(self) -> None:
        """REQ-003 (AC-003-1): Even on grayscale BGR portraits (S=0), decoy shifts HSV Hue mean."""
        gray_face = image_processor.load_image(FACES_DIR / "face_03.png")
        decoy = image_processor.make_decoy_image(gray_face)

        self.assertEqual(decoy.shape, gray_face.shape)
        self.assertEqual(decoy.dtype, np.uint8)
        self.assertFalse(np.array_equal(decoy, gray_face))

        orig_hue_mean = float(cv2.cvtColor(gray_face, cv2.COLOR_BGR2HSV)[:, :, 0].mean())
        decoy_hue_mean = float(cv2.cvtColor(decoy, cv2.COLOR_BGR2HSV)[:, :, 0].mean())
        self.assertGreater(abs(decoy_hue_mean - orig_hue_mean), 30.0)

    def test_req_003_make_decoy_image_invalid_image_raises_value_error(self) -> None:
        """REQ-003 / DES-003: Empty or malformed BGR array raises ValueError."""
        for bad_img in (
            np.empty((0, 0, 3), dtype=np.uint8),
            np.zeros((64, 64), dtype=np.uint8),
            np.zeros((64, 64, 4), dtype=np.uint8),
        ):
            with self.assertRaises(ValueError):
                image_processor.make_decoy_image(bad_img)


class TestMakeBossImage(unittest.TestCase):
    """Tests for DES-003: make_boss_image (REQ-004 / AC-004-1)."""

    def test_req_004_ac_004_1_make_boss_image_enhances_red_and_preserves_shape(self) -> None:
        """REQ-004 (AC-004-1): Strong-enemy base image preserves resolution and enhances red/contrast."""
        src = image_processor.load_image(FACES_DIR / "face_01.png")
        square_img, _ = image_processor.extract_face_or_center(src, out_size=160)
        rect_img = cv2.resize(src, (150, 110), interpolation=cv2.INTER_AREA)

        for sample in (square_img, rect_img):
            original_copy = sample.copy()
            boss_bgr = image_processor.make_boss_image(sample)
            decoy_bgr = image_processor.make_decoy_image(sample)

            self.assertIsInstance(boss_bgr, np.ndarray)
            self.assertEqual(boss_bgr.shape, sample.shape)
            self.assertEqual(boss_bgr.dtype, np.uint8)
            np.testing.assert_array_equal(sample, original_copy)
            self.assertFalse(np.array_equal(boss_bgr, sample))
            self.assertFalse(np.array_equal(boss_bgr, decoy_bgr))
            # Red channel should dominate Blue channel in strong-enemy base image.
            self.assertGreater(float(boss_bgr[:, :, 2].mean()), float(boss_bgr[:, :, 0].mean()))

    def test_req_004_make_boss_image_invalid_image_raises_value_error(self) -> None:
        """REQ-004 / DES-003: Empty or malformed BGR array raises ValueError."""
        for bad_img in (
            np.empty((0, 0, 3), dtype=np.uint8),
            np.zeros((64, 64), dtype=np.uint8),
            np.zeros((64, 64, 4), dtype=np.uint8),
        ):
            with self.assertRaises(ValueError):
                image_processor.make_boss_image(bad_img)


class TestToCircularRgba(unittest.TestCase):
    """Tests for DES-003: to_circular_rgba (REQ-001, REQ-004 / AC-004-1)."""

    def test_req_001_ac_001_1_circular_rgba_alpha_mask_and_border_rgb(self) -> None:
        """REQ-001 (AC-001-1): Outside circle has alpha==0, inside alpha==255, and border uses RGB order."""
        bgr = np.full((160, 160, 3), (80, 90, 100), dtype=np.uint8)
        rgba = image_processor.to_circular_rgba(bgr, border_rgb=(255, 215, 0), is_boss=False)

        self.assertIsInstance(rgba, np.ndarray)
        self.assertEqual(rgba.shape, (160, 160, 4))
        self.assertEqual(rgba.dtype, np.uint8)

        # Every pixel strictly outside the circle must be transparent (alpha == 0).
        yy, xx = np.ogrid[:160, :160]
        dist = np.hypot(xx - 79.5, yy - 79.5)
        outside = dist > 79.5
        self.assertTrue(np.all(rgba[outside, 3] == 0), "All pixels outside circle must have alpha == 0")

        # Center must be opaque and preserve converted RGB=(100, 90, 80).
        self.assertEqual(tuple(int(v) for v in rgba[80, 80]), (100, 90, 80, 255))

        # Top border pixel at (y=2, x=80) (dist=77.5) must have gold RGB=(255, 215, 0) and alpha=255.
        self.assertEqual(tuple(int(v) for v in rgba[2, 80]), (255, 215, 0, 255))

    def test_req_004_ac_004_1_boss_circular_rgba_double_red_border_and_crown_without_text(self) -> None:
        """REQ-004 (AC-004-1): is_boss=True draws double red border + upper crown polygon, no text, alpha==0 outside."""
        neutral_bgr = np.full((160, 160, 3), (100, 100, 100), dtype=np.uint8)

        with mock.patch("cv2.putText") as mock_put_text:
            boss_rgba = image_processor.to_circular_rgba(
                neutral_bgr, border_rgb=(230, 25, 25), is_boss=True
            )
            mock_put_text.assert_not_called()

        normal_rgba = image_processor.to_circular_rgba(
            neutral_bgr, border_rgb=(230, 25, 25), is_boss=False
        )

        # Outside circle remains strictly transparent (alpha == 0).
        yy, xx = np.ogrid[:160, :160]
        outside = np.hypot(xx - 79.5, yy - 79.5) > 79.5
        self.assertTrue(np.all(boss_rgba[outside, 3] == 0))

        # Scan left horizontal radius (y=80, x=0..30) to verify DOUBLE red ring (2 distinct red runs).
        row = boss_rgba[80, :30]
        is_red = (row[:, 3] == 255) & (row[:, 0] >= 180) & (row[:, 1] <= 80) & (row[:, 2] <= 80)
        red_runs = 0
        in_run = False
        for flag in is_red:
            if bool(flag) and not in_run:
                red_runs += 1
                in_run = True
            elif not bool(flag):
                in_run = False
        self.assertEqual(
            red_runs,
            2,
            f"Expected 2 separated red border rings on horizontal scan, got {red_runs}",
        )

        # Upper interior region (y=16..45, x=52..108) must contain the drawn crown mark,
        # whereas normal_rgba in that interior stays neutral gray (100, 100, 100).
        boss_upper = boss_rgba[16:45, 52:108, :3]
        normal_upper = normal_rgba[16:45, 52:108, :3]
        self.assertFalse(
            np.array_equal(boss_upper, normal_upper),
            "Expected upper crown mark in boss_rgba that is absent in normal_rgba",
        )
        crown_pixels = np.sum((boss_upper[:, :, 0] > 200) & (boss_upper[:, :, 1] > 150))
        self.assertGreater(int(crown_pixels), 50, "Expected visible gold crown polygon in upper region")

        # Lower interior region (y=105..130, x=60..100) must remain untouched neutral gray.
        lower_patch = boss_rgba[105:130, 60:100, :3]
        np.testing.assert_array_equal(lower_patch, np.full_like(lower_patch, 100))

    def test_req_001_to_circular_rgba_invalid_inputs_raise_value_error(self) -> None:
        """REQ-001 / DES-003: Invalid image or malformed border_rgb raises ValueError."""
        valid_img = np.zeros((64, 64, 3), dtype=np.uint8)
        with self.assertRaises(ValueError):
            image_processor.to_circular_rgba(np.empty((0, 0, 3), dtype=np.uint8), (255, 0, 0))
        for bad_rgb in ((255, 0), (255, 0, 0, 255), (-1, 0, 0), (256, 0, 0)):  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                image_processor.to_circular_rgba(valid_img, bad_rgb)  # type: ignore[arg-type]


class TestBuildTargetSprites(unittest.TestCase):
    """Tests for DES-003: TargetSprites & build_target_sprites (REQ-001, REQ-004, NFR-001-1)."""

    def test_req_001_and_req_004_build_target_sprites_returns_complete_distinct_sprites(self) -> None:
        """REQ-001 & REQ-004 (AC-004-1): build_target_sprites returns TargetSprites with 4 distinct RGBA sprites."""
        face_img = image_processor.load_image(FACES_DIR / "face_01.png")
        sprites = image_processor.build_target_sprites(face_img, effect_type="mosaic", out_size=160)

        self.assertIsInstance(sprites, image_processor.TargetSprites)
        self.assertTrue(sprites.face_detected)
        self.assertEqual(sprites.cropped_bgr.shape, (160, 160, 3))
        self.assertEqual(sprites.cropped_bgr.dtype, np.uint8)

        rgba_list = [
            sprites.normal_rgba,
            sprites.hit_rgba,
            sprites.decoy_rgba,
            sprites.boss_rgba,
        ]
        for sprite in rgba_list:
            self.assertEqual(sprite.shape, (160, 160, 4))
            self.assertEqual(sprite.dtype, np.uint8)
            self.assertEqual(int(sprite[0, 0, 3]), 0)
            self.assertEqual(int(sprite[80, 80, 3]), 255)

        for i in range(len(rgba_list)):
            for j in range(i + 1, len(rgba_list)):
                self.assertFalse(
                    np.array_equal(rgba_list[i], rgba_list[j]),
                    f"Sprite {i} and sprite {j} must be visually distinct",
                )

        # Non-face fallback also succeeds and sets face_detected=False.
        non_face_img = image_processor.load_image(NON_FACES_DIR / "non_face_01.png")
        nf_sprites = image_processor.build_target_sprites(non_face_img, effect_type="edge", out_size=120)
        self.assertFalse(nf_sprites.face_detected)
        self.assertEqual(nf_sprites.normal_rgba.shape, (120, 120, 4))

        # Unknown effect_type raises ValueError.
        with self.assertRaises(ValueError):
            image_processor.build_target_sprites(face_img, effect_type="invalid_effect")

    def test_nfr_001_1_build_target_sprites_1280x720_completes_within_1_second(self) -> None:
        """NFR-001 (NFR-001-1): Full sprite generation for a 1280x720 image completes within 1.0 second."""
        face_img = image_processor.load_image(FACES_DIR / "face_01.png")
        hd_canvas = np.full((720, 1280, 3), (45, 55, 65), dtype=np.uint8)
        fh, fw = face_img.shape[:2]
        y0 = (720 - fh) // 2
        x0 = (1280 - fw) // 2
        hd_canvas[y0 : y0 + fh, x0 : x0 + fw] = face_img

        # Warm up cascade cache if cold, then measure full end-to-end sprite build on 1280x720.
        start = time.perf_counter()
        sprites = image_processor.build_target_sprites(hd_canvas, effect_type="warp", out_size=160)
        elapsed = time.perf_counter() - start

        self.assertTrue(sprites.face_detected)
        self.assertLess(
            elapsed,
            1.0,
            f"Expected 1280x720 sprite build under 1.0s (NFR-001-1), took {elapsed:.3f}s",
        )


if __name__ == "__main__":
    unittest.main()
