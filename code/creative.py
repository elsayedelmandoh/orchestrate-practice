"""Describe the supplied creative once, so every row can cite it.

There are 88 media files behind 221 ads, and a creative recommendation has to name the
exact thing it would change: an image detail, a line of on-screen copy, or a timestamp in
a video. This pass looks at each file once, caches the description, and the row prompt
reuses it for every request that touches the same creative.

    python code/creative.py                 # describe anything not yet cached
    python code/creative.py --limit 5       # try five files first

The cache lives in runs/creative.json. Videos are sampled into four frames with ffmpeg;
if ffmpeg is missing the video is described from its copy only and the cache says so.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATASET = ROOT / "dataset"
CACHE = ROOT / "runs" / "creative.json"

SYSTEM = (
    "You describe advertising creative for a media planner. You report only what is "
    "actually visible or audible in the file. You never guess brand claims that are not shown."
)

IMAGE_PROMPT = """Describe this ad creative in JSON with exactly these keys:
{"scene": "one sentence on the setting and framing",
 "subject": "who or what is the focus",
 "on_screen_text": "the exact text visible, or empty string",
 "product": "the product or offer shown",
 "cta": "the call to action visible in the image, or empty string",
 "notable_detail": "the one detail a media planner would change or keep, with where it appears"}
Keep every value under 30 words. No markdown."""

VIDEO_PROMPT = """These are frames sampled from one video ad, in order, starting at 0% of the
clip. Describe it in JSON with exactly these keys:
{"opening": "what the first frame shows",
 "sequence": "what happens across the sampled frames, in order",
 "product_moment": "when the product or offer first becomes clear, as an approximate timestamp like 0:03",
 "on_screen_text": "the exact text visible across the frames, or empty string",
 "cta": "the call to action, or empty string",
 "notable_detail": "the detail a media planner would move earlier or keep, with its approximate timestamp"}
Keep every value under 30 words. No markdown."""


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def _frames(video: Path, count: int = 4) -> list[tuple[bytes, str]]:
    """Sample frames across the clip with ffmpeg, if it is available."""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        return []
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
            capture_output=True, text=True, timeout=60,
        )
        duration = float(probe.stdout.strip() or 0)
    except (subprocess.SubprocessError, ValueError):
        return []
    if duration <= 0:
        return []
    shots: list[tuple[bytes, str]] = []
    with tempfile.TemporaryDirectory() as tmp:
        for index in range(count):
            at = duration * (index / count) + min(0.5, duration / (count * 4))
            target = Path(tmp) / f"frame{index}.jpg"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", f"{at:.2f}", "-i", str(video),
                 "-frames:v", "1", "-q:v", "3", str(target)],
                capture_output=True, timeout=120,
            )
            if target.is_file() and target.stat().st_size:
                shots.append((target.read_bytes(), "image/jpeg"))
    return shots


def load_cache() -> dict:
    if CACHE.is_file():
        try:
            return json.loads(CACHE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def save_cache(cache: dict) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")


def one_line(entry: dict) -> str:
    """The compact form the row prompt carries."""
    if not entry:
        return ""
    if entry.get("kind") == "video":
        bits = [entry.get("opening", ""), entry.get("sequence", "")]
        if entry.get("product_moment"):
            bits.append(f"product clear at {entry['product_moment']}")
        if entry.get("notable_detail"):
            bits.append(entry["notable_detail"])
        if entry.get("on_screen_text"):
            bits.append(f'on-screen: "{entry["on_screen_text"]}"')
    else:
        bits = [entry.get("scene", ""), entry.get("subject", "")]
        if entry.get("product"):
            bits.append(f"product: {entry['product']}")
        if entry.get("on_screen_text"):
            bits.append(f'on-screen: "{entry["on_screen_text"]}"')
        if entry.get("notable_detail"):
            bits.append(entry["notable_detail"])
    return " | ".join(b for b in bits if b)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Describe the supplied creative once.")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--model", default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    from llm import Model, ModelError  # imported here so --help works without a key

    import sqlite3

    conn = sqlite3.connect(DATASET / "ads.sqlite")
    media = sorted({row[0] for row in conn.execute("SELECT media_path FROM ads WHERE media_path != ''")})
    cache = {} if args.force else load_cache()
    todo = [m for m in media if m not in cache or not cache[m]]
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(media)} media files, {len(todo)} to describe", flush=True)
    if not todo:
        return 0

    model = Model(model=args.model)
    for index, relative in enumerate(todo, start=1):
        path = DATASET / relative
        if not path.is_file():
            cache[relative] = {"kind": "missing", "note": "file not in the dataset"}
            continue
        is_video = path.suffix.lower() in {".mp4", ".mov", ".webm"}
        try:
            if is_video:
                shots = _frames(path)
                if shots:
                    reply = model.describe_images(SYSTEM, VIDEO_PROMPT, shots)
                else:
                    reply = model.complete(
                        SYSTEM,
                        "A video ad exists at this path but frames could not be sampled. "
                        "Say only what the file name and copy imply, in JSON with the same keys.",
                    )
                kind = "video"
            else:
                reply = model.describe_images(
                    SYSTEM, IMAGE_PROMPT, [(path.read_bytes(), "image/jpeg")]
                )
                kind = "image"
            text = reply.text.strip()
            if text.startswith("```"):
                text = text.strip("`").split("\n", 1)[-1]
            entry = json.loads(text[text.find("{"): text.rfind("}") + 1])
            entry["kind"] = kind
            entry["hash"] = _hash(path)
            cache[relative] = entry
            print(f"[{index}/{len(todo)}] {relative}: ok", flush=True)
        except (ModelError, json.JSONDecodeError, OSError) as exc:
            print(f"[{index}/{len(todo)}] {relative}: FAILED {type(exc).__name__}: {exc}", flush=True)
            continue
        save_cache(cache)
    save_cache(cache)
    print(f"cache now holds {len(cache)} entries at {CACHE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
