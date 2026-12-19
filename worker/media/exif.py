"""사진 EXIF에서 촬영 시각과 GPS를 읽고, EXIF 없는 사본을 만든다(여행일지, 계약 docs/spec/editing-worker-contract.md 3장·5장).

GPS 좌표는 작업자 안에서만 쓴다. 이 모듈은 좌표를 로그에 남기지 않고, 부르는 쪽(compose 처리기)도 도시 이름으로
바꾼 뒤 좌표를 결과·산출물·로그로 내보내지 않는다(media/privacy.py가 검사한다).
"""

from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

GPS_IFD = 0x8825
EXIF_IFD = 0x8769
DATETIME_ORIGINAL = 0x9003
DATETIME = 0x0132
# 형식별 저장 이름(Pillow)과 올릴 때 Content-Type
FORMATS = {".jpg": ("JPEG", "image/jpeg"), ".jpeg": ("JPEG", "image/jpeg"), ".png": ("PNG", "image/png"),
           ".webp": ("WEBP", "image/webp")}


def read_photo_meta(path: Path) -> tuple[str | None, tuple[float, float] | None]:
    """(촬영 시각 "YYYY-MM-DDTHH:MM:SS" 또는 None, (위도, 경도) 또는 None). 읽지 못하면 None으로 둔다."""
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            taken = exif.get_ifd(EXIF_IFD).get(DATETIME_ORIGINAL) or exif.get(DATETIME)
            gps = dict(exif.get_ifd(GPS_IFD))
    except (OSError, ValueError, SyntaxError):
        return None, None
    return _taken_at(taken), _coords(gps)


def _taken_at(value) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("ascii", "ignore")
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value.strip("\x00 ")[:19], "%Y:%m:%d %H:%M:%S").isoformat()
    except ValueError:
        return None


def _degrees(value) -> float | None:
    try:
        d, m, s = (float(v) for v in value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    out = d + m / 60 + s / 3600
    return out if np.isfinite(out) else None


def _coords(gps: dict) -> tuple[float, float] | None:
    lat, lon = _degrees(gps.get(2)), _degrees(gps.get(4))
    if lat is None or lon is None:
        return None
    if str(gps.get(1, "N")).upper().startswith("S"):
        lat = -lat
    if str(gps.get(3, "E")).upper().startswith("W"):
        lon = -lon
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    return lat, lon


def load_clean(path: Path, max_side: int) -> np.ndarray:
    """EXIF 회전을 반영한 RGB 화소(긴 변 max_side 이하로 줄임). 메타데이터는 화소 배열로 옮기며 모두 버린다."""
    with Image.open(path) as raw:
        img = ImageOps.exif_transpose(raw)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            white = Image.new("RGBA", img.size, (255, 255, 255, 255))
            white.alpha_composite(img)
            img = white
        img = img.convert("RGB")
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        return np.asarray(img).copy()


def save_jpeg(rgb: np.ndarray, dest: Path, quality: int = 90) -> Path:
    """화소만으로 새 JPEG를 쓴다(EXIF·XMP·ICC 없음)."""
    Image.fromarray(rgb).save(dest, "JPEG", quality=quality)
    return dest


def strip_copy(src: Path, dest: Path) -> str:
    """원본과 같은 형식의 EXIF 없는 사본(회전은 화소에 반영, 크기는 그대로). 올릴 Content-Type을 돌려준다."""
    fmt, content_type = FORMATS[src.suffix.lower()]
    with Image.open(src) as raw:
        img = ImageOps.exif_transpose(raw)
        mode = "RGB" if fmt == "JPEG" or img.mode not in ("RGBA", "RGB") else img.mode
        if fmt == "JPEG" and img.mode in ("RGBA", "LA", "P"):
            rgba = img.convert("RGBA")
            img = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            img.alpha_composite(rgba)
        pixels = np.asarray(img.convert(mode)).copy()
    Image.fromarray(pixels).save(dest, fmt, **({"quality": 95} if fmt in ("JPEG", "WEBP") else {}))
    return content_type
