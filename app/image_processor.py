"""Image loading, face cropping, and target effect generation module (DES-001..003).

This module has no dependency on PyQt5 so it can be unit-tested headlessly (NFR-002).
"""

from __future__ import annotations

from dataclasses import dataclass
import functools
import hashlib
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np


@dataclass
class TargetSprites:
    """Pre-generated target image sprites passed to the GUI module (DES-003)."""

    face_detected: bool
    cropped_bgr: np.ndarray
    normal_rgba: np.ndarray
    hit_rgba: np.ndarray
    decoy_rgba: np.ndarray
    boss_rgba: np.ndarray

CASCADE_PATH: Path = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "models"
    / "haarcascade_frontalface_default.xml"
)

_FACE_CROP_MARGIN_SCALE: float = 1.35
_VALID_EFFECT_TYPES: frozenset[str] = frozenset({"mosaic", "warp", "edge"})


def _validate_bgr_image(bgr_img: np.ndarray) -> np.ndarray:
    """Validate that input is a non-empty 3-channel BGR ndarray and return uint8 view/copy."""
    if (
        not isinstance(bgr_img, np.ndarray)
        or bgr_img.size == 0
        or bgr_img.ndim != 3
        or bgr_img.shape[2] != 3
    ):
        raise ValueError("bgr_img must be a non-empty 3-channel BGR numpy.ndarray.")
    if bgr_img.dtype != np.uint8:
        return bgr_img.astype(np.uint8)
    return bgr_img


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
    img = _validate_bgr_image(bgr_img)
    if isinstance(out_size, bool) or not isinstance(out_size, int) or out_size <= 0:
        raise ValueError("out_size must be a positive integer.")

    img_h, img_w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    classifier = _load_face_cascade_cached(str(CASCADE_PATH))

    max_dim = max(img_h, img_w)
    if max_dim > 640:
        det_scale = 640.0 / max_dim
        det_w = max(1, int(round(img_w * det_scale)))
        det_h = max(1, int(round(img_h * det_scale)))
        det_gray = cv2.resize(gray, (det_w, det_h), interpolation=cv2.INTER_AREA)
        min_face = max(20, int(round(30 * det_scale)))
    else:
        det_scale = 1.0
        det_gray = gray
        min_face = 30

    raw_faces = classifier.detectMultiScale(
        det_gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(min_face, min_face),
    )

    if len(raw_faces) > 0:
        rx, ry, rw, rh = max(raw_faces, key=lambda rect: int(rect[2]) * int(rect[3]))
        x = rx / det_scale
        y = ry / det_scale
        w = rw / det_scale
        h = rh / det_scale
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

    crop = img[y1 : y1 + side, x1 : x1 + side]
    interpolation = cv2.INTER_AREA if side > out_size else cv2.INTER_LINEAR
    resized = cv2.resize(crop, (out_size, out_size), interpolation=interpolation)
    if resized.dtype != np.uint8:
        resized = resized.astype(np.uint8)

    return resized, detected


def apply_hit_effect(bgr_img: np.ndarray, effect_type: str) -> np.ndarray:
    """Apply one of the 3 hit damage effects to a BGR image without mutating the input.

    Args:
        bgr_img: Input 3-channel BGR image array.
        effect_type: One of ``"mosaic"`` (mosaic + red flash), ``"warp"`` (radial bulge),
            or ``"edge"`` (dramatic comic edge).

    Returns:
        Processed BGR ``np.ndarray`` with the exact same shape and ``dtype=uint8``.

    Raises:
        ValueError: If ``bgr_img`` is invalid or ``effect_type`` is unknown.
    """
    img = _validate_bgr_image(bgr_img)
    if not isinstance(effect_type, str) or effect_type not in _VALID_EFFECT_TYPES:
        raise ValueError(f"Unknown effect_type: {effect_type!r}")

    h, w = img.shape[:2]

    if effect_type == "mosaic":
        block = max(4, min(h, w) // 12)
        small_w = max(1, w // block)
        small_h = max(1, h // block)
        small = cv2.resize(img, (small_w, small_h), interpolation=cv2.INTER_AREA)
        mosaic = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)
        red_overlay = np.zeros_like(mosaic)
        red_overlay[:, :, 2] = 255
        result = cv2.addWeighted(mosaic, 0.65, red_overlay, 0.35, 0)

    elif effect_type == "warp":
        cx = (w - 1) / 2.0
        cy = (h - 1) / 2.0
        rx = max(1.0, w / 2.0)
        ry = max(1.0, h / 2.0)
        xs = (np.arange(w, dtype=np.float32) - cx) / rx
        ys = (np.arange(h, dtype=np.float32) - cy) / ry
        nx, ny = np.meshgrid(xs, ys)
        radius = np.hypot(nx, ny)

        scale = np.ones_like(radius, dtype=np.float32)
        inside = (radius > 1e-6) & (radius < 1.0)
        scale[inside] = np.power(radius[inside], 0.85)

        map_x = (cx + nx * scale * rx).astype(np.float32)
        map_y = (cy + ny * scale * ry).astype(np.float32)
        result = cv2.remap(
            img,
            map_x,
            map_y,
            interpolation=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REFLECT_101,
        )

    else:  # effect_type == "edge"
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        high_contrast = cv2.convertScaleAbs(gray, alpha=1.35, beta=-25)
        toned = ((high_contrast // 64) * 85).astype(np.uint8)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 45, 120)
        thick_edges = cv2.dilate(edges, np.ones((2, 2), dtype=np.uint8), iterations=1)
        toned[thick_edges > 0] = 0
        result = cv2.cvtColor(toned, cv2.COLOR_GRAY2BGR)

    # Guarantee AC-002-1 pixel change even on degenerate uniform solid-color inputs.
    if np.array_equal(result, img):
        result = result.copy()
        result[:, :, 2] = np.bitwise_xor(result[:, :, 2], np.uint8(0x80))

    return result


def make_decoy_image(bgr_img: np.ndarray) -> np.ndarray:
    """Generate a blue-tinted decoy BGR image by shifting HSV Hue by +90 and boosting saturation.

    Args:
        bgr_img: Input 3-channel BGR image array.

    Returns:
        Same-resolution uint8 BGR ``np.ndarray`` shifted in HSV color space.

    Raises:
        ValueError: If ``bgr_img`` is empty or has an invalid shape.
    """
    img = _validate_bgr_image(bgr_img)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h_ch, s_ch, v_ch = cv2.split(hsv)

    h_shifted = ((h_ch.astype(np.uint16) + 90) % 180).astype(np.uint8)
    s_boosted = np.clip(s_ch.astype(np.float32) * 1.4 + 90.0, 90.0, 255.0).astype(np.uint8)
    v_boosted = np.maximum(v_ch, np.uint8(40))

    decoy_hsv = cv2.merge((h_shifted, s_boosted, v_boosted))
    shifted_bgr = cv2.cvtColor(decoy_hsv, cv2.COLOR_HSV2BGR)
    blue_tint = np.empty_like(shifted_bgr)
    blue_tint[:, :] = (255, 110, 0)
    return cv2.addWeighted(shifted_bgr, 0.82, blue_tint, 0.18, 0)


def _validate_rgb_tuple(border_rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """Validate an RGB color tuple of 3 integers in [0, 255]."""
    if not isinstance(border_rgb, (tuple, list)) or len(border_rgb) != 3:
        raise ValueError("border_rgb must be a 3-tuple of integers in [0, 255].")
    validated: list[int] = []
    for channel in border_rgb:
        if isinstance(channel, bool) or not isinstance(channel, (int, np.integer)):
            raise ValueError("border_rgb channels must be integers.")
        val = int(channel)
        if val < 0 or val > 255:
            raise ValueError("border_rgb channels must be in range [0, 255].")
        validated.append(val)
    return (validated[0], validated[1], validated[2])


def make_boss_image(bgr_img: np.ndarray) -> np.ndarray:
    """Generate a high-contrast, red-emphasized strong-enemy base BGR image (DES-003).

    Args:
        bgr_img: Input 3-channel BGR image array.

    Returns:
        Same-resolution uint8 BGR ``np.ndarray`` with enhanced contrast and crimson tint.

    Raises:
        ValueError: If ``bgr_img`` is empty or has an invalid shape.
    """
    img = _validate_bgr_image(bgr_img)
    contrasted = cv2.convertScaleAbs(img, alpha=1.35, beta=-15)
    b_ch = np.clip(contrasted[:, :, 0].astype(np.float32) * 0.65, 0.0, 255.0).astype(np.uint8)
    g_ch = np.clip(contrasted[:, :, 1].astype(np.float32) * 0.65, 0.0, 255.0).astype(np.uint8)
    r_ch = np.clip(contrasted[:, :, 2].astype(np.float32) * 1.25 + 45.0, 45.0, 255.0).astype(np.uint8)
    result = cv2.merge((b_ch, g_ch, r_ch))

    if np.array_equal(result, img):
        result = result.copy()
        result[:, :, 1] = np.uint8(30)

    return result


def to_circular_rgba(
    bgr_img: np.ndarray,
    border_rgb: tuple[int, int, int],
    is_boss: bool = False,
) -> np.ndarray:
    """Convert a BGR image into a circular RGBA sprite with border (and crown for strong enemy).

    When ``is_boss=True``, draws a double red border and an upper polygon crown mark with
    no text (per CR-001 / DES-003). Pixels outside the circle always have ``alpha == 0``.

    Args:
        bgr_img: Input 3-channel BGR image array.
        border_rgb: Border color in ``(R, G, B)`` order.
        is_boss: Whether to render strong-enemy double red border and upper crown mark.

    Returns:
        Circular RGBA ``np.ndarray`` with ``shape=(H, W, 4)`` and ``dtype=uint8``.

    Raises:
        ValueError: If ``bgr_img`` or ``border_rgb`` is invalid.
    """
    img = _validate_bgr_image(bgr_img)
    rgb_color = _validate_rgb_tuple(border_rgb)

    h, w = img.shape[:2]
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    alpha = np.zeros((h, w), dtype=np.uint8)

    cx = (w - 1) / 2.0
    cy = (h - 1) / 2.0
    max_r = min(h, w) / 2.0 - 0.5

    yy, xx = np.ogrid[:h, :w]
    dist = np.hypot(xx - cx, yy - cy)
    inside_circle = dist <= max_r
    alpha[inside_circle] = 255

    min_dim = min(h, w)
    if not is_boss:
        thickness = max(2, int(round(min_dim * 0.04)))
        ring_mask = inside_circle & (dist >= max_r - thickness)
        rgb[ring_mask] = rgb_color
    else:
        boss_red = rgb_color if rgb_color[0] > rgb_color[2] else (230, 25, 25)
        outer_t = max(2, int(round(min_dim * 0.035)))
        gap_t = max(2, int(round(min_dim * 0.02)))
        inner_t = max(2, int(round(min_dim * 0.025)))

        r1 = max_r - outer_t
        r2 = r1 - gap_t
        r3 = r2 - inner_t

        outer_ring = inside_circle & (dist >= r1)
        gap_ring = (dist < r1) & (dist >= r2)
        inner_ring = (dist < r2) & (dist >= r3)

        rgb[outer_ring] = boss_red
        rgb[gap_ring] = (25, 15, 15)
        rgb[inner_ring] = boss_red

        # Draw upper polygon crown mark strictly inside the circle (no text per CR-001).
        cx_i = w // 2
        y_bot = int(round(h * 0.25))
        y_val = int(round(h * 0.19))
        y_side = int(round(h * 0.14))
        y_mid = int(round(h * 0.11))
        hw_base = max(3, int(round(w * 0.12)))
        hw_tip = max(4, int(round(w * 0.14)))
        hw_val = max(2, int(round(w * 0.065)))

        crown_pts = np.array(
            [
                [cx_i - hw_base, y_bot],
                [cx_i - hw_tip, y_side],
                [cx_i - hw_val, y_val],
                [cx_i, y_mid],
                [cx_i + hw_val, y_val],
                [cx_i + hw_tip, y_side],
                [cx_i + hw_base, y_bot],
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(rgb, [crown_pts], (255, 215, 0), lineType=cv2.LINE_AA)
        outline_thickness = max(1, min_dim // 80)
        cv2.polylines(
            rgb,
            [crown_pts],
            isClosed=True,
            color=(150, 25, 0),
            thickness=outline_thickness,
            lineType=cv2.LINE_AA,
        )

    # Ensure every pixel outside the circle is strictly (0, 0, 0, 0).
    outside_circle = ~inside_circle
    rgb[outside_circle] = 0
    alpha[outside_circle] = 0

    return np.dstack((rgb, alpha))


def build_target_sprites(
    bgr_img: np.ndarray,
    effect_type: str,
    out_size: int = 160,
) -> TargetSprites:
    """Crop face/center and build all 4 circular RGBA target sprites in one call (DES-003).

    Args:
        bgr_img: Input 3-channel BGR image array.
        effect_type: Hit damage effect identifier (``"mosaic"``, ``"warp"``, ``"edge"``).
        out_size: Square output sprite dimension in pixels (default ``160``).

    Returns:
        ``TargetSprites`` containing ``face_detected``, ``cropped_bgr``, and 4 RGBA sprites.

    Raises:
        ValueError: If ``bgr_img``, ``effect_type``, or ``out_size`` is invalid.
    """
    if not isinstance(effect_type, str) or effect_type not in _VALID_EFFECT_TYPES:
        raise ValueError(f"Unknown effect_type: {effect_type!r}")

    cropped_bgr, face_detected = extract_face_or_center(bgr_img, out_size=out_size)
    hit_bgr = apply_hit_effect(cropped_bgr, effect_type)
    decoy_bgr = make_decoy_image(cropped_bgr)
    boss_bgr = make_boss_image(cropped_bgr)

    normal_rgba = to_circular_rgba(cropped_bgr, border_rgb=(255, 215, 0), is_boss=False)
    hit_rgba = to_circular_rgba(hit_bgr, border_rgb=(255, 50, 50), is_boss=False)
    decoy_rgba = to_circular_rgba(decoy_bgr, border_rgb=(50, 150, 255), is_boss=False)
    boss_rgba = to_circular_rgba(boss_bgr, border_rgb=(230, 25, 25), is_boss=True)

    return TargetSprites(
        face_detected=face_detected,
        cropped_bgr=cropped_bgr,
        normal_rgba=normal_rgba,
        hit_rgba=hit_rgba,
        decoy_rgba=decoy_rgba,
        boss_rgba=boss_rgba,
    )
