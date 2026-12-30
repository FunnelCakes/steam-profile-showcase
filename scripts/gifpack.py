"""Palette-stable, size-limited GIF encoding for RGB arrays and read-only memmaps."""

import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from PIL import GifImagePlugin, Image
from scipy.spatial import cKDTree


def _quantizer(frames):
    """Learn one palette across the loop. Reserve slot 255 for unchanged pixels."""
    n, h, w, _ = frames.shape
    small = n * h * w <= 750000
    if small:
        sample = frames.reshape(-1, 3)
    else:
        # Uniform, staggered spatial sampling keeps narrow accents in the palette.
        count = min(n, 7)
        step = max(1, math.ceil(math.sqrt(count * h * w / 750000)))
        sample = np.concatenate([
            frames[i * n // count, (i % step) % h::step, ((i * 3) % step) % w::step]
            .reshape(-1, 3) for i in range(count)
        ])
    indexed = Image.fromarray(sample.reshape(-1, 1, 3)).quantize(255, method=0, dither=0)
    palette = np.array(indexed.getpalette(), dtype=float).reshape(-1, 3)
    palette = palette[np.unique(np.asarray(indexed))]
    values = sample[::max(1, len(sample) // 150000)]
    for _ in range(6):
        hits = cKDTree(palette).query(values, workers=2)[1]
        counts = np.bincount(hits, minlength=len(palette))
        for channel in range(3):
            sums = np.bincount(hits, weights=values[:, channel], minlength=len(palette))
            palette[:, channel] = (sums + 4 * palette[:, channel]) / (counts + 4)
    palette = np.unique(palette.round().astype(np.uint8), axis=0)
    tree = cKDTree(palette)
    if small:
        def quantize(rgb):
            return tree.query(rgb, workers=2)[1].astype(np.uint8)
    else:
        # 7 bits/channel plus a fixed dither pattern avoids temporal sparkle.
        lut = np.empty((128, 128, 128), dtype=np.uint8)
        for start in range(0, 128, 8):
            grid = np.mgrid[start:start+8, 0:128, 0:128].reshape(3, -1).T
            lut[start:start+8] = tree.query(grid * 2 + .5, workers=3)[1].reshape(8, 128, 128)
        noise = np.random.default_rng(140).integers(0, 6, (h, w, 1), dtype=np.int16)
        shift = (noise == 0).astype(np.int16) - (noise == 5)

        def quantize(rgb):
            b = np.clip(rgb + shift, 0, 255).astype(np.uint8) >> 1
            return lut[b[..., 0], b[..., 1], b[..., 2]]

    # Avoid a second unbounded video buffer. For large inputs trade CPU for RAM.
    cache = None
    if n * h * w <= 96 * 1024 ** 2:
        cache = np.empty((n, h, w), dtype=np.uint8)
        for i in range(n):
            cache[i] = quantize(frames[i])

    def lookup(i):
        return cache[i] if cache is not None else quantize(frames[i])

    return palette.tobytes().ljust(768, b'\x00'), len(palette), lookup


def _write(stream, frames, durations, palette, lookup, limits, budget):
    n, h, w, _ = frames.shape
    # One warm-up pass lets the delta filter settle across the last/first boundary.
    previous = lookup(0)
    last = frames[0].astype(np.int16)
    for j in range(1 - n, n):
        i = j % n
        codes = lookup(i)
        rgb = frames[i]
        diff = np.abs(last - rgb)
        peak = np.maximum(np.maximum(diff[..., 0], diff[..., 1]), diff[..., 2])
        changed = (peak >= limits) & (codes != previous)
        np.copyto(last, rgb, where=changed[..., None])
        previous = np.where(changed, codes, previous)
        if j < 0:
            continue
        if i == 0:
            tile = Image.frombytes('P', (w, h), previous.tobytes())
            tile.putpalette(palette)
            stream.writelines(GifImagePlugin.getheader(tile, info={'loop': 0, 'optimize': False})[0])
            options = {}
        else:
            # A 1x1 transparent no-op preserves the timing of a repeated frame.
            x, y, r, b = Image.fromarray(changed).getbbox() or (0, 0, 1, 1)
            patch = np.where(changed[y:b, x:r], previous[y:b, x:r], 255).astype(np.uint8)
            tile = Image.frombytes('P', (r - x, b - y), patch.tobytes())
            tile.putpalette(palette)
            options = dict(offset=(x, y), transparency=255)
        stream.writelines(GifImagePlugin.getdata(tile, duration=durations[i], disposal=1, **options))
        if stream.tell() + 1 > budget:
            return i + 1, stream.tell() + 1
    stream.write(b';')
    return n, stream.tell()


def _verify(path, frames, durations):
    n, h, w, _ = frames.shape
    motion, errors, edges = [], [], []
    with Image.open(path) as gif:
        if gif.size != (w, h) or gif.n_frames != n or gif.info.get('loop') != 0:
            raise ValueError('GIF dimensions, frame count or infinite loop failed verification')
        for i in range(n):
            gif.seek(i)
            if gif.info.get('duration') != durations[i]:
                raise ValueError('GIF frame timing failed verification at frame %d' % i)
            rgb = np.array(gif.convert('RGB'), dtype=np.int16)
            if i:
                motion.append(float(np.abs(rgb - previous).mean()))
            else:
                first = rgb
            previous = rgb
            error = np.abs(rgb - frames[i])
            errors.append(float(error.mean()))
            edges.append(float(max(error[0].mean(), error[-1].mean(),
                                   error[:, 0].mean(), error[:, -1].mean())))
    wrap = float(np.abs(previous - first).mean())
    p95 = float(np.percentile(motion or [0], 95))
    return {
        'mae': float(np.mean(errors)),
        'seam': {
            'wrap_mae': wrap, 'step_p95_mae': p95,
            'source_wrap_mae': float(np.abs(frames[-1].astype(np.int16) - frames[0]).mean()),
            'max_border_mae_vs_source': max(edges),
            'inspect_wrap': wrap > max(1.0, p95 * 1.5),
            'unchanged_steps': motion.count(0.0),
            'static_output': not any(motion),
        },
    }


def encode_gif(frames, path, fps, max_bytes=5000000, *, regions=None, threshold=14):
    """Write a verified looping GIF atomically. Return JSON-ready timing and QA.

    frames is uint8 (N,H,W,3). Each optional [x,y,w,h,limit] overrides the RGB
    change threshold locally (last wins). Retries raise the global threshold up
    to 40, preserving region limits, dimensions and frame count. Unchanged frames
    retain their delays via transparent 1x1 patches with disposal=1. loop=0 means
    repeat forever. Border error compares to input RGB, not to a live profile.
    Check seam.static_output and seam.inspect_wrap. Raises ValueError on failure.
    """
    if (not isinstance(frames, np.ndarray) or frames.dtype != np.uint8 or
            frames.ndim != 4 or frames.shape[3] != 3 or min(frames.shape) < 1):
        raise ValueError('expected a nonempty uint8 array shaped (N,H,W,3)')
    n, h, w, _ = frames.shape
    if max(w, h) > 65535:
        raise ValueError('GIF dimensions cannot exceed 65535')
    if (not isinstance(fps, (int, float, np.integer, np.floating)) or
            not 100 / 65535 <= fps <= 50):
        raise ValueError('expected 100/65535 <= fps <= 50 for 20ms minimum GIF delays')
    fps = float(fps)
    durations = [10 * (round((i + 1) * 100 / fps) - round(i * 100 / fps)) for i in range(n)]
    if not isinstance(max_bytes, int) or max_bytes < 1:
        raise ValueError('max_bytes must be a positive integer')
    if not isinstance(threshold, int) or not 0 <= threshold <= 255:
        raise ValueError('threshold must be an integer in [0,255]')
    try:
        path = Path(path)
        regions = [] if regions is None else list(regions)
    except TypeError as exc:
        raise ValueError('expected an output path and an optional list of regions') from exc
    for region in regions:
        if (not isinstance(region, (list, tuple)) or len(region) != 5 or
                not all(isinstance(v, int) for v in region)):
            raise ValueError('expected region [x, y, width, height, limit] in pixels')
        x, y, rw, rh, limit = region
        if not (0 <= x < x + rw <= w and 0 <= y < y + rh <= h and 0 <= limit <= 255):
            raise ValueError('region or its threshold is out of bounds')

    attempts = []
    temp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        palette, colors, lookup = _quantizer(frames)
        with NamedTemporaryFile(dir=path.parent, suffix='.gif', delete=False) as stream:
            temp = Path(stream.name)
            while True:
                stream.seek(0)
                stream.truncate()
                limits = np.full((h, w), threshold, dtype=np.uint8)
                for x, y, rw, rh, limit in regions:
                    limits[y:y+rh, x:x+rw] = limit
                count, size = _write(stream, frames, durations, palette, lookup, limits, max_bytes)
                attempts.append(dict(threshold=threshold, written_frames=count, bytes=size))
                if size <= max_bytes and count == n:
                    break
                if threshold >= 40 or count == 1:
                    raise ValueError('GIF exceeds %d bytes. Adjust motion, regions or budget. %s'
                                     % (max_bytes, attempts))
                threshold = min(40, threshold + max(2, round((n / count - 1) * 10)))
        if temp.stat().st_size != size:
            raise ValueError('GIF file size failed verification')
        metrics = _verify(temp, frames, durations)
        os.replace(temp, path)
        temp = None
    except (OSError, EOFError) as exc:
        raise ValueError('GIF encoding failed: %s' % exc) from exc
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return dict(bytes=size, frames=n, width=w, height=h, loop=0, fps=fps,
                duration_ms=sum(durations), durations_ms=durations,
                achieved_fps=1000 * n / sum(durations), palette_colors=colors,
                threshold=threshold, attempts=attempts, **metrics)
