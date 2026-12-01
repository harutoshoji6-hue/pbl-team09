"""Unit tests for app.image_processor (T-001: DES-001, DES-002).

Covers REQ-001 (AC-001-1, AC-001-2, AC-001-3) and NFR-002.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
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


if __name__ == "__main__":
    unittest.main()
