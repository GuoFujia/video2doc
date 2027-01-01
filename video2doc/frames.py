"""Adaptive frame selection and exact crops in original screenshot coordinates."""
from dataclasses import dataclass
from pathlib import Path

@dataclass
class Frame:
    index: int
    timestamp: float
    image: object
    change: float


def _cv():
    import cv2
    return cv2


def thumbnail(image):
    cv = _cv()
    return cv.resize(cv.cvtColor(image, cv.COLOR_BGR2GRAY), (256, 144), interpolation=cv.INTER_AREA)


def difference(a, b):
    cv = _cv()
    diff = cv.absdiff(a, b)
    # Fraction of changed pixels, robust to small compression artefacts.
    return float((diff > 12).mean())


def crop_box(image, bbox):
    h, w = image.shape[:2]
    x1, y1, x2, y2 = bbox
    left, top = int(w * x1 / 1000), int(h * y1 / 1000)
    right, bottom = min(w, max(left+1, round(w*x2/1000))), min(h, max(top+1, round(h*y2/1000)))
    return image[top:bottom, left:right].copy()


def encode_png(image):
    ok, data = _cv().imencode(".png", image)
    if not ok:
        raise RuntimeError("Failed to encode screenshot")
    return data.tobytes()


def visual_hash(image):
    cv = _cv()
    gray = cv.resize(cv.cvtColor(image, cv.COLOR_BGR2GRAY), (17, 16), interpolation=cv.INTER_AREA)
    bits = (gray[:, 1:] > gray[:, :-1]).flatten()
    return f"{int(''.join('1' if b else '0' for b in bits), 2):064x}"


def select_frames(path, interval=0.5, threshold=0.025, max_gap=8.0, max_frames=200, roi=None, start=0.0, duration=None):
    cv = _cv()
    cap = cv.VideoCapture(str(path))
    if not cap.isOpened():
        cap.release()
        raise ValueError(f"Cannot open video: {Path(path).name}")
    fps = cap.get(cv.CAP_PROP_FPS)
    if not fps > 0:
        cap.release()
        raise ValueError("Cannot determine video FPS")
    step = max(1, round(interval * fps))
    first = round(start * fps)
    if first:
        cap.set(cv.CAP_PROP_POS_FRAMES, first)
    index, emitted = first - 1, 0
    last_thumb, previous_thumb, last_time = None, None, -1.0
    pending = None
    try:
        while cap.grab():
            index += 1
            if duration is not None and index / fps >= start + duration:
                break
            if (index - first) % step:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                continue
            if roi:
                frame = crop_box(frame, roi)
            timestamp = index / fps
            thumb = thumbnail(frame)
            change = 1.0 if last_thumb is None else difference(last_thumb, thumb)
            stable = previous_thumb is None or difference(previous_thumb, thumb) < threshold
            previous_thumb = thumb
            item = Frame(index, timestamp, frame, change)
            # Save stable page transitions, not every transient scrolling frame.
            if last_thumb is None or change >= threshold:
                pending = item
                if last_thumb is None or stable or timestamp - last_time >= max_gap:
                    last_thumb, last_time, pending = thumb, timestamp, None
                    emitted += 1
                    yield item
                    if emitted >= max_frames:
                        return
            else:
                pending = None
        if pending is not None and emitted < max_frames:
            yield pending
    finally:
        cap.release()
