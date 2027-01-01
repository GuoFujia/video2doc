import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from . import __version__
from .frames import select_frames, encode_png, crop_box, visual_hash
from .vision import DeepSeekVision
from .merge import merge_blocks, stabilize_headings
from .export import export_document


def roi_arg(value):
    try:
        box = tuple(float(v) for v in value.split(","))
        if len(box) == 4 and 0 <= box[0] < box[2] <= 1000 and 0 <= box[1] < box[3] <= 1000:
            return box
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("ROI must be left,top,right,bottom in normalized 0..1000 coordinates")


def parser():
    p = argparse.ArgumentParser(description="Recover an ordered multimodal document from a screen recording")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--input", "-i", type=Path, required=True)
    p.add_argument("--output", "-o", type=Path, default=Path("output"))
    p.add_argument("--interval", type=float, default=.5, help="Inspect a frame every N seconds")
    p.add_argument("--threshold", type=float, default=.025, help="Changed pixel fraction required to select a frame")
    p.add_argument("--max-gap", type=float, default=8.0, help="Select changed frames after this many seconds even if unstable")
    p.add_argument("--max-frames", type=int, default=200, help="Hard upper bound on selected frames and normal API calls")
    p.add_argument("--roi", type=roi_arg, help="Only process this rectangle (0–1000 coordinates)")
    p.add_argument("--start", type=float, default=0, help="Start time in seconds")
    p.add_argument("--duration", type=float, help="Process only N seconds, useful for inexpensive tests")
    p.add_argument("--docx", action="store_true", help="Also export an editable Word document")
    p.add_argument("--dry-run", action="store_true", help="Extract candidate screenshots and manifest without network calls")
    p.add_argument("--allow-cloud", action="store_true", help="Authorize sending selected screenshots to the configured API")
    p.add_argument("--base-url", default=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"))
    p.add_argument("--model", default=os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"))
    return p


def run(args, recognizer=None):
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    # Prevent accidental mixing of unrelated videos in a resumed output directory.
    identity = hashlib.sha256()
    with args.input.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            identity.update(chunk)
    source_hash = identity.hexdigest()
    old_meta = output / "metadata.json"
    if old_meta.exists():
        previous = json.loads(old_meta.read_text(encoding="utf-8"))
        if previous.get("source_sha256") and previous["source_sha256"] != source_hash:
            raise ValueError("Output belongs to a different video; choose a new output directory")
    if not args.dry_run and recognizer is None:
        recognizer = DeepSeekVision(os.environ.get("DEEPSEEK_API_KEY"), args.base_url, args.model, output / "cache")
    manifest, document, errors = [], [], []
    created_assets = set()
    assets = output / "assets"
    frames_dir = output / "frames"
    if args.dry_run:
        frames_dir.mkdir(exist_ok=True)
    else:
        assets.mkdir(exist_ok=True)
    for frame in select_frames(args.input, args.interval, args.threshold, args.max_gap, args.max_frames, args.roi, args.start, args.duration):
        entry = {"index": frame.index, "timestamp": frame.timestamp, "change": frame.change}
        manifest.append(entry)
        print(f"[{len(manifest)}] frame {frame.index}, {frame.timestamp:.2f}s", flush=True)
        png = encode_png(frame.image)
        if args.dry_run:
            name = f"frame_{frame.index:08d}.png"
            (frames_dir / name).write_bytes(png)
            entry["path"] = f"frames/{name}"
            continue
        try:
            blocks = recognizer.recognize(png)
            for i, b in enumerate(blocks):
                b.timestamp, b.frame = frame.timestamp, frame.index
                if b.kind in {"image", "video"}:
                    crop = crop_box(frame.image, b.bbox)
                    b.fingerprint = visual_hash(crop)
                    data = encode_png(crop)
                    name = f"{b.kind}_{hashlib.sha256(data).hexdigest()[:24]}.png"
                    b.asset = f"assets/{name}"
                    target = assets / name
                    if not target.exists():
                        target.write_bytes(data)
                        created_assets.add(target)
                    # A later screenshot can show a more complete version of a
                    # figure clipped at the screen edge. Compare actual pixels.
                    import cv2
                    import numpy as np
                    for old in reversed(document[-30:]):
                        if old.kind != b.kind or not old.asset:
                            continue
                        prior = cv2.imdecode(np.frombuffer((output / old.asset).read_bytes(), np.uint8), cv2.IMREAD_COLOR)
                        if prior is None:
                            continue
                        small, large = sorted([prior, crop], key=lambda a: a.shape[0]*a.shape[1])
                        sh, sw = small.shape[:2]
                        lh, lw = large.shape[:2]
                        if sh > lh or sw > lw or sw < lw * .85 or small.std() < 10:
                            continue
                        score = cv2.matchTemplate(large, small, cv2.TM_CCOEFF_NORMED).max()
                        if score >= .90:
                            if crop.size > prior.size:
                                old.asset, old.caption, old.fingerprint = b.asset, b.caption, b.fingerprint
                            else:
                                b.asset, b.caption, b.fingerprint = old.asset, old.caption, old.fingerprint
                            break
            document = merge_blocks(document, blocks)
            entry["blocks"] = len(blocks)
        except (RuntimeError, ValueError) as exc:
            errors.append({"frame": frame.index, "error": str(exc)})
            entry["error"] = str(exc)
            # Preserve all work done; fail loudly rather than silently skip frames.
            break
    metadata = {"version": __version__, "source": args.input.name, "frames": manifest,
                "dry_run": args.dry_run, "model": args.model if not args.dry_run else None,
                "frame_limit_reached": len(manifest) >= args.max_frames, "errors": errors,
                "source_sha256": source_hash, "start": args.start, "duration": args.duration,
                "roi": args.roi, "embedded_video_analysis": "not implemented; still image only"}
    if metadata["frame_limit_reached"]:
        print("Warning: frame limit reached; output may cover only part of the requested interval", file=sys.stderr)
    if recognizer is not None:
        metadata.update(api_calls=getattr(recognizer, "calls", 0),
                        cache_hits=getattr(recognizer, "cache_hits", 0), usage=getattr(recognizer, "usage", {}))
    if not manifest:
        errors.append({"error": "No video frames decoded"})
    if args.dry_run:
        (output / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        export_document(output, stabilize_headings(document), metadata, docx=args.docx)
        retained = {b.asset for b in document if b.asset}
        # Remove redundant crops created in this run only (not unrelated files).
        for file in created_assets:
            if f"assets/{file.name}" not in retained:
                file.unlink()
    return 1 if errors else 0


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if not args.input.is_file():
        p.error("Input must be an existing video file")
    if not (args.interval > 0 and 0 < args.threshold <= 1 and args.max_gap > 0 and args.max_frames > 0):
        p.error("Invalid sampling configuration")
    import math
    if not all(math.isfinite(x) for x in (args.start, args.interval, args.threshold, args.max_gap)) or args.start < 0 or (args.duration is not None and (not math.isfinite(args.duration) or args.duration <= 0)):
        p.error("Start must be nonnegative; duration and sampling values must be finite and positive")
    if not args.dry_run and not args.allow_cloud:
        p.error("Use --allow-cloud to authorize screenshot upload, or --dry-run for local extraction")
    try:
        return run(args)
    except (ValueError, RuntimeError, OSError, ImportError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
