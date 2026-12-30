"""Read public Steam Points Shop profile background metadata and selected media."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler

API = "https://api.steampowered.com/ILoyaltyRewardsService/QueryRewardItems/v1/"
SHOP = "https://store.steampowered.com/points/shop"
POSTER = "https://community.fastly.steamstatic.com/economy/profilebackground/items/"
MOVIE = "https://shared.fastly.steamstatic.com/community_assets/images/items/"
SCHEMA = "steam-profile-backgrounds-v1"
KINDS = {"thumb": ("thumb", 24, 150, 4), "image": ("source", 4, 12, 16),
         "video": ("video", 1, 3, 64)}  # key, default batch, max batch, max MiB each


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def get(url, max_mib):
    # Only fixed public endpoints. No account, cookie jar or authentication.
    for attempt in range(2):
        try:
            with build_opener(NoRedirect).open(url, timeout=35) as response:
                limit = max_mib * 1024 * 1024
                data = response.read(limit + 1)
                if not data or len(data) > limit:
                    raise ValueError("empty or oversized response")
                return data
        except OSError as exc:
            if attempt or (isinstance(exc, HTTPError) and exc.code < 500):
                raise
            time.sleep(1)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.close()
            temp.replace(path)
        finally:
            f.close()
            if temp.exists():
                temp.unlink()


def write_db(path, db):
    save(path, json.dumps(db, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def load_db(path):
    db = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(db, dict) or db.get("schema") != SCHEMA:
        raise ValueError("choose a new .json path for this catalog")
    return db


def row(d):
    if d["community_item_class"] != 3:
        raise ValueError("unexpected Steam item class")
    app, pk = str(int(d["appid"])), str(int(d["defid"]))
    info = d.get("community_item_data") or {}
    image = info.get("item_image_large")
    movie = info.get("item_movie_webm") or info.get("item_movie_mp4")
    source = POSTER + app + "/" + image if image else ""
    return {
        "id": pk, "app": app, "title": info.get("item_title") or info.get("item_name") or pk,
        "name": info.get("item_name", ""), "description": info.get("item_description", ""),
        "source": source, "thumb": source + "?size=320x180" if image else "",
        "video": MOVIE + app + "/" + movie if movie else "",
        "animated": bool(movie or info.get("animated")), "tiled": bool(info.get("tiled")),
        "cost": int(d["point_cost"]) if d.get("point_cost") is not None else None,
        "active": d.get("active"), "start": d.get("timestamp_available", 0),
        "end": d.get("timestamp_available_end", 0), "duration": d.get("usable_duration", 0),
        "status": "unknown", "url": f"{SHOP}/app/{app}/reward/{pk}",
    }


def scan(args):
    old = load_db(args.file) if args.file.exists() else None
    if args.reset or old is None:
        query = {"community_item_classes": [3], "language": args.language or "schinese",
                 "count": args.page_size or 1000}
        if args.search:
            query["search_term"] = args.search
        db = {"schema": SCHEMA, "query": query, "items": [],
              "coverage": {"scope": "search" if args.search else "catalog",
                           "pages": 0, "cursor": "*", "complete": False}}
    else:
        db = old
        query = db["query"]
        for name, value in (("search_term", args.search), ("language", args.language),
                            ("count", args.page_size)):
            if value is not None and value != query.get(name):
                raise ValueError("query differs from cache, use another file or --reset")
    meta = db["coverage"]
    seen = {item["id"] for item in db["items"]}
    if meta["complete"]:
        print(json.dumps(meta))
        return
    for page in range(args.pages or sys.maxsize):
        request = dict(query, cursor=meta["cursor"])
        url = API + "?" + urlencode({"input_json": json.dumps(request)})
        result = json.loads(get(url, 12))["response"]
        total = int(result["total_count"])
        entries = [row(d) for d in result.get("definitions", [])]
        if len(entries) != result["count"]:
            raise ValueError("Steam page count mismatch, previous checkpoint retained")
        if total != meta.get("total", total):
            raise ValueError("catalog changed during scan, rescan with --reset")
        for item in entries:
            if item["id"] not in seen:
                seen.add(item["id"])
                db["items"].append(item)
        cursor = result.get("next_cursor")
        if len(seen) > total or (len(seen) < total and
                (not cursor or cursor == meta["cursor"] or not entries or len(seen) == meta.get("unique"))):
            raise ValueError("inconsistent Steam cursor, previous checkpoint retained, try --reset")
        meta.update(pages=meta["pages"] + 1, unique=len(seen), total=total,
                    cursor=cursor, complete=len(seen) == total,
                    updated=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        write_db(args.file, db)
        print(json.dumps(meta), flush=True)
        if meta["complete"]:
            break
        if not args.pages or page + 1 < args.pages:
            time.sleep(0.5)


def destination(folder, item, kind):
    is_video = kind == "video"
    base = MOVIE if is_video else POSTER
    media = item[KINDS[kind][0]]
    ext = "(?:mp4|webm)" if is_video else "(?:jpg|jpeg|png|webp)"
    suffix = r"\?size=320x180" if kind == "thumb" else ""
    match = re.fullmatch(re.escape(base) + r"([0-9]+)/([A-Za-z0-9_-]{1,100}\." + ext + ")" + suffix, media)
    if not match or match[1] != item["app"] or not re.fullmatch("[0-9]+", item["id"]):
        raise ValueError("unrecognized Steam media URL or ID")
    path = folder / "assets" / (item["id"] + "-" + kind + "-" + match[2])
    path.resolve().relative_to(folder.resolve())
    return path


def asset(folder, item, kind):
    key, _, _, max_mib = KINDS[kind]
    path = destination(folder, item, kind)
    cached = path.is_file()
    data = path.read_bytes() if cached else get(item[key], max_mib)
    rel = path.relative_to(folder).as_posix()
    updates = {kind + "_path": rel}
    if kind == "video":
        if not (data.startswith(b"\x1aE\xdf\xa3") or data[4:8] == b"ftyp"):
            raise ValueError("invalid video header")
    else:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            if kind == "image":
                updates.update(path=rel, width=im.width, height=im.height)
            elif not item.get("image_path") or not destination(folder, item, "image").is_file():
                updates["path"] = rel
    if not cached:
        save(path, data)
    return updates


def fetch(args):
    db = load_db(args.file)
    folder, kind = args.file.parent, args.kind
    key, batch, cap, _ = KINDS[kind]
    rows = [i for i in db["items"] if i.get(key)]
    if args.motion:
        rows = [i for i in rows if i["animated"] == (args.motion == "animated")]
    if args.match:
        terms = [t.casefold() for t in args.match]
        rows = [i for i in rows if any(t in " ".join((i["title"], i["name"],
                i["description"])).casefold() for t in terms)]
    if args.ids:
        ids = list(dict.fromkeys(x.strip() for x in args.ids.split(",")))
        indexed = {i["id"]: i for i in rows}
        missing = [x for x in ids if x not in indexed]
        if missing:
            raise ValueError("missing IDs or media for selected filters: " + ",".join(missing))
        rows = [indexed[x] for x in ids]
        if len(rows) > (args.limit or cap):
            raise ValueError("too many IDs for batch, split into smaller batches")
    else:
        rows = [i for i in rows if not i.get(kind + "_path") or
                not destination(folder, i, kind).is_file()]
        count = min(len(rows), args.limit or batch)
        # Sample across the catalog instead of only the newest releases.
        rows = [rows[(2 * j + 1) * len(rows) // (2 * count)] for j in range(count)]
    failures = 0
    with ThreadPoolExecutor(max_workers=3 if kind != "video" else 1) as pool:
        for start in range(0, len(rows), 12):
            group = rows[start:start + 12]
            jobs = [(i, pool.submit(asset, folder, i, kind)) for i in group]
            limited = False
            for item, job in jobs:
                try:
                    item.update(job.result())
                    print(item["id"], item[kind + "_path"], flush=True)
                except (ValueError, OSError) as exc:
                    failures += 1
                    limited |= isinstance(exc, HTTPError) and exc.code in (403, 429)
                    print(item["id"], str(exc), file=sys.stderr)
            write_db(args.file, db)
            if limited:
                break
    print(json.dumps({"coverage": db["coverage"], "kind": kind, "selected": len(rows),
                      "cached": sum(bool(r.get(kind + "_path")) for r in db["items"]),
                      "failures": failures}))
    if failures:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    s = commands.add_parser("scan", help="start or resume a public catalog scan")
    s.add_argument("file", type=Path)
    s.add_argument("--pages", type=int, help="additional pages, default all remaining")
    s.add_argument("--page-size", type=int, help="1-1000, default 1000")
    s.add_argument("--language", help="Steam language, default schinese")
    s.add_argument("--search", help="optional narrower Steam search, use a separate file")
    s.add_argument("--reset", action="store_true", help="replace metadata after a successful first page")
    f = commands.add_parser("fetch", help="cache selected media or sample uncached results")
    f.add_argument("file", type=Path)
    f.add_argument("--kind", choices=KINDS, default="thumb")
    f.add_argument("--ids", help="comma-separated reward definition IDs")
    f.add_argument("--limit", type=int)
    f.add_argument("--motion", choices=("static", "animated"))
    f.add_argument("--match", action="append", help="local literal substring, repeat for OR")
    args = parser.parse_args()
    if args.file.suffix.lower() != ".json":
        parser.error("catalog filename must end in .json")
    if args.command == "scan":
        if (args.pages is not None and args.pages < 1) or (
                args.page_size is not None and not 1 <= args.page_size <= 1000):
            parser.error("pages must be positive and page size must be 1-1000")
        scan(args)
    else:
        cap = KINDS[args.kind][2]
        if args.limit is not None and not 1 <= args.limit <= cap:
            parser.error(f"limit for {args.kind} must be 1-{cap}")
        fetch(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, ImportError) as error:
        sys.exit("catalog: " + str(error))
