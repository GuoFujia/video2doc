"""Strict, small data model for vision responses."""
from dataclasses import dataclass, asdict
import json
import re


@dataclass
class Block:
    kind: str
    bbox: tuple[float, float, float, float]
    text: str = ""
    caption: str = ""
    asset: str = ""
    timestamp: float = 0.0
    frame: int = 0
    fingerprint: str = ""
    level: int = 2

    def to_dict(self):
        return asdict(self)


def parse_blocks(raw: str) -> list[Block]:
    raw = raw.strip()
    raw = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", raw, flags=re.I)
    payload = json.loads(raw)
    if not isinstance(payload, dict) or not isinstance(payload.get("blocks"), list):
        raise ValueError("Expected a JSON object containing a blocks array")
    result = []
    for item in payload["blocks"]:
        if not isinstance(item, dict):
            raise ValueError("Invalid block")
        kind = item.get("kind")
        if kind not in {"heading", "paragraph", "list", "table", "code", "image", "video"}:
            raise ValueError(f"Unsupported block kind: {kind!r}")
        bbox = item.get("bbox")
        if not isinstance(bbox, list) or len(bbox) != 4:
            raise ValueError("Expected bbox [left, top, right, bottom]")
        try:
            box = tuple(float(x) for x in bbox)
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid bbox coordinates") from exc
        if (all(0 <= v <= 1000 for v in box) and
                ((box[1] == box[3] and box[1] in (0, 1000)) or
                 (box[0] == box[2] and box[0] in (0, 1000)))):
            # Some vision responses include an offscreen next heading at the
            # exact viewport boundary. There are no visible pixels to recover.
            import warnings
            warnings.warn("Ignored zero-area OCR block at viewport boundary", stacklevel=2)
            continue
        if not (0 <= box[0] < box[2] <= 1000 and 0 <= box[1] < box[3] <= 1000):
            raise ValueError("bbox must be ordered, in [0,1000]")
        text = item.get("text", "")
        caption = item.get("caption", "")
        if not isinstance(text, str) or not isinstance(caption, str):
            raise ValueError("text and caption must be strings")
        if kind not in {"image", "video"} and not text.strip():
            continue
        level = item.get("level", 2)
        if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 6:
            raise ValueError("heading level must be an integer in 1..6")
        result.append(Block(kind, box, text.strip(), caption.strip(), level=level))
    return result
