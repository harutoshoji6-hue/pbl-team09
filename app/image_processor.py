"""Image loading and face detection / square cropping module (DES-001, DES-002).

This module has no dependency on PyQt5 so it can be unit-tested headlessly (NFR-002).
"""

from __future__ import annotations

import functools
import hashlib
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np

CASCADE_PATH: Path = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "models"
    / "haarcascade_frontalface_default.xml"
)

_FACE_CROP_MARGIN_SCALE: float = 1.35


@functools.lru_cache(maxsize=4)
def _load_face_cascade_cached(cascade_path_str: str) -> cv2.CascadeClassifier:
    """Load Haar Cascade XML, copying to an ASCII temp path if the path is non-ASCII."""
    cascade_path = Path(cascade_path_str)
    if not cascade_path.is_file():
        raise FileNotFoundError(f"Haar Cascade file not found: {cascade_path}")

    if cascade_path_str.isascii():
        load_target = cascade_path_str
    else:
        digest = hashlib.sha256(cascade_path_str.encode("utf-8")).hexdigest()[:12]
        ascii_copy = Path(tempfile.gettempdir()) / f"face_buster_cascade_{digest}.xml"
        if (
            not ascii_copy.is_file()
            or ascii_copy.stat().st_size != cascade_path.stat().st_size
        ):
            shutil.copyfile(cascade_path, ascii_copy)
        load_target = str(ascii_copy)

    classifier = cv2.CascadeClassifier(load_target)
    if classifier.empty():
        raise RuntimeError(f"Failed to load Haar Cascade classifier: {cascade_path}")
    return classifier


def load_image(file_path: str | Path) -> np.ndarray:
    """Load an image file (including Japanese paths) as a 3-channel uint8 BGR ndarray.

    Args:
        file_path: Path to an image file (PNG, JPEG, BMP, WEBP).

    Returns:
        Decoded BGR image as ``np.ndarray`` with ``dtype=uint8`` and ``shape=(H, W, 3)``.

    Raises:
        ValueError: If the file does not exist, cannot be read, or is not a valid image.
    """
    if not file_path:
        raise ValueError("file_path must not be empty.")

    path = Path(file_path)
    if not path.is_file():
        raise ValueError(f"Image file does not exist: {path}")

    try:
        raw_bytes = np.fromfile(str(path), dtype=np.uint8)
    except OSError as exc:
        raise ValueError(f"Failed to read image file: {path}") from exc

    if raw_bytes.size == 0:
        raise ValueError(f"Image file is empty: {path}")

    bgr_img = cv2.imdecode(raw_bytes, cv2.IMREAD_COLOR)
    if (
        bgr_img is None
        or bgr_img.size == 0
        or bgr_img.ndim != 3
        or bgr_img.shape[2] != 3
    ):
        raise ValueError(f"File is not a valid image: {path}")

    if bgr_img.dtype != np.uint8:
        bgr_img = bgr_img.astype(np.uint8)

    return bgr_img


def extract_face_or_center(
    bgr_img: np.ndarray,
    out_size: int = 160,
) -> tuple[np.ndarray, bool]:
    """Detect the largest frontal face and crop a square around it, or fall back to center crop.

    Args:
        bgr_img: Input 3-channel BGR image array.
        out_size: Output square edge length in pixels (positive integer).

    Returns:
        Tuple of ``(cropped_bgr, face_detected)`` where ``cropped_bgr`` has shape
        ``(out_size, out_size, 3)`` and ``dtype=uint8``.

    Raises:
        ValueError: If ``bgr_img`` is empty or has an invalid shape, or ``out_size <= 0``.
    """
    if (
        not isinstance(bgr_img, np.ndarray)
        or bgr_img.size == 0
        or bgr_img.ndim != 3
        or bgr_img.shape[2] != 3
    ):
        raise ValueError("bgr_img must be a non-empty 3-channel BGR numpy.ndarray.")

    if isinstance(out_size, bool) or not isinstance(out_size, int) or out_size <= 0:
        raise ValueError("out_size must be a positive integer.")

    img_h, img_w = bgr_img.shape[:2]
    gray = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY)
    classifier = _load_face_cascade_cached(str(CASCADE_PATH))
    faces = classifier.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(30, 30),
    )

    if len(faces) > 0:
        x, y, w, h = max(faces, key=lambda rect: int(rect[2]) * int(rect[3]))
        cx = x + w / 2.0
        cy = y + h / 2.0
        side = int(round(max(w, h) * _FACE_CROP_MARGIN_SCALE))
        side = max(1, min(side, img_h, img_w))
        x1 = int(round(cx - side / 2.0))
        y1 = int(round(cy - side / 2.0))
        x1 = max(0, min(x1, img_w - side))
        y1 = max(0, min(y1, img_h - side))
        detected = True
    else:
        side = min(img_h, img_w)
        x1 = (img_w - side) // 2
        y1 = (img_h - side) // 2
        detected = False

    crop = bgr_img[y1 : y1 + side, x1 : x1 + side]
    interpolation = cv2.INTER_AREA if side > out_size else cv2.INTER_LINEAR
    resized = cv2.resize(crop, (out_size, out_size), interpolation=interpolation)
    if resized.dtype != np.uint8:
        resized = resized.astype(np.uint8)

    return resized, detected
