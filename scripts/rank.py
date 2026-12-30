"""Offline visual shortlist for cached profile backgrounds. No account or network calls."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

RGB = np.linspace(0, 1, 256, dtype="f")
LINEAR = np.where(RGB < .04045, RGB / 12.92, ((RGB + .055) / 1.055) ** 2.4)
XYZ = np.array([[.41246, .35758, .18044], [.21267, .71515, .07218],
                [.01933, .11919, .95030]], dtype="f") / np.array([[.95047], [1], [1.08883]], dtype="f")


def lab(rgb):
    xyz = LINEAR[rgb] @ XYZ.T
    f = np.where(xyz > .008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    x, y, z = f.transpose(2, 0, 1)
    return np.stack((116 * y - 16, 500 * (x - y), 200 * (y - z)), -1)


def signature(pixels):
    """Soft hue histogram, achromatic fraction and tonal spread."""
    l, a, b = pixels.reshape(-1, 3).T
    hue = (np.arctan2(b, a) * (6 / np.pi)) % 12
    chroma = np.hypot(a, b)
    # Bright accents on low-key designs matter even when they occupy few pixels.
    w = np.clip(chroma / 23, 0, 1) * np.minimum(l / 12, 1)
    h = np.bincount(hue.astype(int) % 12, weights=w, minlength=12) / len(l)
    accent = np.bincount(hue.astype(int) % 12, weights=w * chroma**2, minlength=12)
    if accent.sum() > len(l) * 2:
        accent /= accent.sum()
        h = .68 * h + .32 * accent
    smooth = (np.roll(h, 1) + 2 * h + np.roll(h, -1)) / 4
    return np.r_[smooth, 1 - h.sum()], l.mean(), l.std(), chroma.mean()


def similarity(pixels, target):
    hist, light, spread, chroma = signature(pixels)
    h, lum, contrast, c = target
    loss = (.50 * np.abs(hist - h).sum() / 2
            + .24 * min(1, abs(light - lum) / 58)
            + .12 * min(1, abs(contrast - spread) / 25)
            + .14 * min(1, abs(c - chroma) / 45))
    return float(1 - loss)


def subject(path, focus):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source)
        if focus:
            x, y, x2, y2 = focus
            image = image.crop((math.floor(x * image.width), math.floor(y * image.height),
                                math.ceil(x2 * image.width), math.ceil(y2 * image.height)))
        image = image.convert("RGBA")
    bounds = image.getchannel("A").getbbox()
    if not bounds:
        raise ValueError("No visible subject. Adjust --focus.")
    image = image.crop(bounds)
    image.thumbnail((384, 384), Image.Resampling.LANCZOS)
    data = np.asarray(image.resize((96, 96), Image.Resampling.BOX))
    colors = lab(data[..., :3])
    opaque = data[..., 3] > 8
    if not opaque.any():
        raise ValueError("Subject too transparent for comparison.")
    rim = opaque.copy()
    rim[12:-12, 12:-12] = False
    return image, signature(colors[opaque]), signature(colors[rim if rim.any() else opaque])


def read_still(path, sample_width):
    with Image.open(path) as im:
        im.draft("RGB", (sample_width, sample_width * 9 // 16))
        im = ImageOps.exif_transpose(im)
        im.thumbnail((sample_width, sample_width), Image.Resampling.BILINEAR)
        if "A" in im.getbands() or "transparency" in im.info:
            result = Image.new("RGB", im.size)
            im = im.convert("RGBA")
            result.paste(im, mask=im.getchannel("A"))
            return result
        return im.convert("RGB")


def sample_video(path, sample_width):
    import av
    with av.open(str(path), format="webm" if path.suffix.lower() == ".webm" else "mp4",
                 options={"protocol_whitelist": "file"}) as doc:
        stream = doc.streams.video[0]
        yield stream.width, stream.height
        seconds = (float(stream.duration * stream.time_base) if stream.duration
                   else (doc.duration or 0) / av.time_base)
        target = 0
        for i, frame in enumerate(doc.decode(stream)):
            if i > 300:
                break
            if i:
                if frame.time is None or not seconds:
                    if i % 16:
                        continue
                elif frame.time < seconds * target / 5:
                    continue
            target += 1
            yield frame.reformat(width=sample_width, height=max(1, round(
                frame.height * sample_width / frame.width)), format="rgb24").to_image()
            if target == 5:
                break


def sources(base, item):
    seen = set()
    for key in ("video_path", "path", "thumb_path"):
        value = item.get(key)
        if not isinstance(value, str) or not value or value in seen:
            continue
        seen.add(value)
        if Path(value).anchor or ":" in value or ".." in Path(value).parts:
            continue
        try:
            file = (base / value).resolve()
            file.relative_to(base)
        except (ValueError, OSError, RuntimeError):
            continue
        if not file.is_file():
            continue
        kind = "video" if key == "video_path" else "thumb" if value == item.get("thumb_path") else "image"
        yield file, kind


def geometry(item, size, args, kind):
    # Only infer native scale for previews. Avoid treating a thumbnail as a 320px viewport.
    width, height = size
    if kind == "thumb":
        ratio = height / width
        width = item.get("width") or 1920
        height = item.get("height") or round(width * ratio)
    width, height = int(width), int(height)
    x, y = args.origin or (width // 2 - 465, 256)
    if width <= args.profile_width or height <= 0:
        raise ValueError("No visible side margins")
    return width, height, x, y


def evaluate(image, geom, args, colors, edge):
    width, height, x, y = geom
    w, h = args.size
    pix = lab(np.asarray(image))
    nx, ny = image.width, image.height
    left = max(1, round((width - args.profile_width) / 2 * nx / width))
    # Center area is covered by the profile. Score the exposed wings independently.
    wings = [pix[:, :left], pix[:, -left:]]
    sides = [similarity(p, colors) for p in wings]
    balance = 1 - abs(sides[0] - sides[1])
    t, b = max(0, round(y / height * ny)), min(ny, round((y + h) / height * ny))
    strips = []
    for at in (x, x + w):
        start = max(0, round((at - 42) * nx / width))
        stop = min(nx, round((at + 42) * nx / width))
        if stop > start and b > t:
            strips.append(pix[t:b, start:stop])
    if not strips:
        raise ValueError("No seam in the texture. Check --origin/--size.")
    match = np.mean([similarity(p, edge) for p in strips])
    merged = np.concatenate(wings, axis=1)[..., 0]
    busy = min(1, (np.abs(np.diff(merged, axis=0)).mean() +
                   np.abs(np.diff(merged, axis=1)).mean()) / 30)
    return [*sides, match, balance, 1 - busy,
            np.mean([np.mean(p[..., 0] < 3) for p in strips]),
            np.mean(merged < 3)]


def score(item, path, kind, args, colors, edge):
    if kind == "video":
        frames = sample_video(path, 128)
        native = next(frames)
        samples = list(frames)
        geom = geometry(item, native, args, kind)
    else:
        with Image.open(path) as raw:
            geom = geometry(item, raw.size, args, kind)
        samples = [read_still(path, 128)]
    if not samples or min(samples[0].size) < 4:
        raise ValueError("No usable frames")
    rows = np.array([evaluate(frame, geom, args, colors, edge) for frame in samples])
    l, r, seam, balance, quiet, black_seam, black_sides = rows.mean(axis=0)
    total = .29 * (l + r) + .25 * seam + .08 * balance + .09 * quiet
    flags = []
    if kind == "thumb":
        flags.append("thumbnail_estimate")
    if item.get("animated") and (kind != "video" or len(samples) < 2):
        flags.append("motion_unchecked")
    if black_sides > .75:
        flags.append("dark_sides")
        # Low-key artwork often works best against nearly black surroundings.
    if black_seam > .75:
        flags.append("dark_seams")
    if np.ptp(rows[:, 2]) > .1:
        flags.append("seam_changes")
    width, height, x, y = geom
    if x < 0 or y < 0 or x + args.size[0] > width or y + args.size[1] > height:
        flags.append("extends_beyond_texture")
    if item.get("tiled"):
        flags.append("tiling_unchecked")
    result = {k: item[k] for k in ("active", "start", "end", "duration", "tiled", "id", "title", "app", "source", "video", "url", "cost",
              "status", "animated", "path", "video_path", "thumb_path") if k in item}
    result["id"] = str(item["id"])
    result.update(score=round(total * 100, 2), sampled=kind, frames=len(samples),
                  size=[width, height], origin=[x, y], flags=flags,
                  metrics={name: round(float(v), 3) for name, v in zip(
                      ("left", "right", "seam", "balance", "quiet"), (l, r, seam, balance, quiet))})
    return result


def contact(path, base, subject_image, ranked, args):
    # Mock only the visibility of each side. The overlay is not a deployable design.
    rows = ranked[:24]
    width, height = 384, 216
    cols = min(len(rows), 3)
    sheet = Image.new("RGB", (cols * (width + 12) + 12, 50 + math.ceil(len(rows) / cols) *
                              (height + 44)), "#10141d")
    pen = ImageDraw.Draw(sheet)
    try:
        big, small = ImageFont.load_default(19), ImageFont.load_default(15)
    except TypeError:  # Pillow before size-aware default fonts
        big = small = ImageFont.load_default()
    pen.text((12, 14), "COLOR STUDY    /    simulated, not live", font=big, fill="#ddf1ff")
    for index, item in enumerate(rows):
        w, h = item["size"]
        ox, oy = item["origin"]
        x, y = 12 + index % cols * (width + 12), 50 + index // cols * (height + 44)
        media = next(p for p, kind in sources(base, item) if kind == item["sampled"])
        if item["sampled"] == "video":
            video = sample_video(media, width)
            next(video)
            image = next(video)
            video.close()
        else:
            image = read_still(media, width)
        frame = Image.new("RGB", (width, height))
        scale = min(width / w, height / h)
        offset = (width - round(w * scale)) // 2
        frame.paste(ImageOps.contain(image, (width, height)), (offset, 0))
        draw = ImageDraw.Draw(frame, "RGBA")
        left = round((w - args.profile_width) * scale / 2) + offset
        draw.rectangle((left, 0, width - left, height), fill=(0, 0, 0, 80))
        a, b = round(scale * ox) + offset, round(scale * oy)
        box = tuple(max(1, round(n * scale)) for n in args.size)
        art = ImageOps.contain(subject_image, box)
        frame.paste(art, (a + (box[0] - art.width) // 2, b), art)
        sheet.paste(frame, (x, y))
        text = "#{:02d}  {:4.1f}".format(index + 1, item["score"])
        pen.text((x, y + height + 6), text, font=big, fill="#88e2f7")
        pen.text((x + 112, y + height + 8),
                 "ID {}   /   {}".format(item["id"], item["sampled"]), font=small, fill="#d8e2f0")
    sheet.save(path, quality=92, subsampling=0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("subject", type=Path)
    p.add_argument("catalog", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--top", type=int, default=12)
    p.add_argument("--motion", choices=("animated", "static"), help="Explicit background requirement only")
    p.add_argument("--focus", type=lambda s: tuple(map(float, s.split(","))), metavar="x0,y0,x1,y1")
    p.add_argument("--origin", type=lambda s: tuple(map(int, s.split(","))), metavar="x,y")
    p.add_argument("--size", type=lambda s: tuple(map(int, s.split(","))), default=(630, 944), metavar="W,H")
    p.add_argument("--profile-width", type=int, default=976)
    args = p.parse_args()
    if args.focus is not None and not (len(args.focus) == 4 and 0 <= args.focus[0] < args.focus[2] <= 1
                                       and 0 <= args.focus[1] < args.focus[3] <= 1):
        p.error("Use normalized --focus x0,y0,x1,y1")
    if (args.origin is not None and len(args.origin) != 2) or len(args.size) != 2 or min(args.size) <= 0:
        p.error("Use --origin x,y and --size W,H")
    if args.top < 1 or args.profile_width < 1:
        p.error("--top and --profile-width must be positive")
    if args.out.exists() and any(args.out.iterdir()):
        p.error("--out must be a fresh or empty directory")
    image, colors, edge = subject(args.subject, args.focus)
    catalog = json.loads(args.catalog.read_text(encoding="utf-8-sig"))
    base = args.catalog.resolve().parent
    scored = []
    errors = []
    counts = dict(listed=0, excluded=0, invalid=0, uncached=0, unreadable=0, video=0, thumb=0, image=0)
    for item in catalog["items"]:
        counts["listed"] += 1
        if not isinstance(item, dict) or not str(item.get("id", "")).isascii() or not str(item["id"]).isdigit():
            counts["invalid"] += 1
            continue
        if args.motion and item.get("animated") != (args.motion == "animated"):
            counts["excluded"] += 1
            continue
        failure = ""
        for file, kind in sources(base, item):
            try:
                result = score(item, file, kind, args, colors, edge)
            except (OSError, ValueError, RuntimeError, ImportError, IndexError,
                    StopIteration, Image.DecompressionBombError) as exc:
                failure = type(exc).__name__
                if len(errors) < 12:
                    errors.append([item["id"], kind, failure])
                continue
            if failure:
                result["flags"].append("fallback")
            scored.append(result)
            counts[kind] += 1
            break
        else:
            counts["unreadable" if failure else "uncached"] += 1
    scored.sort(key=lambda row: (-row["score"], int(row["id"])))
    top = scored[:args.top]
    ids = ",".join(row["id"] for row in top)
    result = {"media_relative_to": "input catalog directory", "coverage": catalog.get("coverage"), "counts": counts, "error_sample": errors,
              "motion": args.motion, "focus": args.focus, "showcase_size": args.size, "profile_width": args.profile_width,
              "top_ids": ids, "top": top}
    args.out.mkdir(parents=True, exist_ok=True)
    if top:
        contact(args.out / "contact.jpg", base, image, top, args)
    (args.out / "ranked.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(counts))
    if not top:
        p.error("No usable cached backgrounds. Check ranked.json, fetch assets, or adjust geometry.")
    print("Top IDs:", ids)


if __name__ == "__main__":
    main()
