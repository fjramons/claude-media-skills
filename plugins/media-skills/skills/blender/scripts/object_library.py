#!/usr/bin/env python3
"""Search free 3D object libraries and fetch only the object that is needed. No account or key.

    object_library.py search WORD [WORD…] [--library NAME] [--limit N]   names and titles are in English
    object_library.py show ID [--preview FILE] [--detail low|medium|high]
    object_library.py get ID FOLDER [--detail low|medium|high] [--max-mb N]     (default limit 200 MB)

ID is LIBRARY:NAME, as `search` prints it. Libraries (references/object-libraries.md):
    polyhaven    furniture, plants, trees, rocks, props           CC0
    simready     kitchen, food, tools, workshop, warehouse        CC-BY 4.0
    amazon       sofas, chairs, tables, lamps, rugs, decoration   CC-BY 4.0
    google       scanned shop products: shoes, toys, packaging    CC-BY 4.0

Nothing is downloaded whole. `search` keeps small lists of names in the user's cache for 30 days; the
first `amazon` search reads about 90 MB of product data to make its list (2 MB).
Last line: RESULT_OK {json} or RESULT_ERROR {json}. Exit: 0 ok, 1 failed or nothing found, 2 usage.
"""
import argparse
import concurrent.futures
import csv
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HF = "https://huggingface.co"
PH = "https://api.polyhaven.com"
FUEL = "https://fuel.gazebosim.org/1.0/GoogleResearch/models"
ABO = "https://amazon-berkeley-objects.s3.amazonaws.com"
SIMREADY = "nvidia/simready-assets"
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "claude-media-skills", "objects")
CREDITS = {
    "polyhaven": "{title}, Poly Haven (https://polyhaven.com/a/{name}), CC0: credit not required",
    "simready": "{title}, NVIDIA SimReady Assets (https://huggingface.co/datasets/nvidia/simready-assets), CC BY 4.0",
    "amazon": "{title}, Amazon Berkeley Objects (https://amazon-berkeley-objects.s3.amazonaws.com/index.html), CC BY 4.0",
    "google": "{title}, Google Scanned Objects (https://app.gazebosim.org/GoogleResearch), CC BY 4.0",
}


class Refused(Exception):
    pass


def finish(ok, code=None, **data):
    print(("RESULT_OK " if ok else "RESULT_ERROR ") + json.dumps(data, ensure_ascii=False), flush=True)
    sys.exit((0 if ok else 1) if code is None else code)


def fetch(url, method="GET"):
    # The tests replace the sites with a local server
    test = os.environ.get("OBJECT_LIBRARY_TEST_SITE")
    if test:
        url = f"{test}/{url.split('://', 1)[1]}"
    return urllib.request.urlopen(urllib.request.Request(url, method=method, headers={"User-Agent": "claude-media-skills"}), timeout=60)


def read(url):
    with fetch(url) as r:
        return r.read()


def pool(function, items, workers=6):
    with concurrent.futures.ThreadPoolExecutor(workers) as p:
        return list(p.map(function, items))


def quote(path):
    return urllib.parse.quote(path)


# --- Lists of names: {name: {"title", "type" (words that say what it is), "cm", "faces", ...}}

def names_polyhaven():
    return {k: {"title": v["name"], "type": " ".join(v.get("categories", []) + v.get("tags", [])),
                "cm": [round(x / 10, 1) for x in v.get("dimensions") or []], "faces": v.get("polycount")}
            for k, v in json.loads(read(f"{PH}/assets?t=models")).items()}


def hf_listing(url):
    items = []
    while url:
        with fetch(url) as r:
            items += json.load(r)
            more = re.search(r'<([^>]+)>;\s*rel="next"', r.headers.get("Link") or "")
        url = more.group(1) if more else None
        if url and not url.startswith(HF + "/"):
            raise ValueError("the next page is on another site")
    return items


def names_simready():
    folders = hf_listing(f"{HF}/api/datasets/{SIMREADY}/tree/main?limit=1000")
    return {i["path"]: {"title": re.sub(r"(?<=[a-z])(?=[A-Z])|_", " ", i["path"]), "type": ""}
            for i in folders if i["type"] == "directory"}


def names_google():
    with fetch(f"{FUEL}?per_page=100&page=1") as r:
        first, total = json.load(r), int(r.headers.get("X-Total-Count") or 0)
    pages = [first] + pool(lambda p: json.loads(read(f"{FUEL}?per_page=100&page={p}")), range(2, (total + 99) // 100 + 1))
    return {m["name"]: {"title": m["name"].replace("_", " "), "type": " ".join(m.get("categories", [])),
                        "mb": round(m["filesize"] / 1e6, 1)}
            for page in pages for m in page if m["license_name"].startswith("Creative Commons Attribution 4.0")}


def names_amazon():
    print("First search in amazon: reading about 90 MB of product data to make its list…", file=sys.stderr)
    def table(path):
        return csv.DictReader(io.StringIO(gzip.decompress(read(f"{ABO}/{path}")).decode("utf-8")))
    models = {r["3dmodel_id"]: r for r in table("3dmodels/metadata/3dmodels.csv.gz")}
    def products(digit):
        found = {}
        for line in gzip.decompress(read(f"{ABO}/listings/metadata/listings_{digit}.json.gz")).splitlines():
            if b'"3dmodel_id"' in line:
                p = json.loads(line)
                found[p["3dmodel_id"]] = p
        return found
    chosen = {k: p for part in pool(products, "0123456789abcdef", 4) for k, p in part.items() if k in models}
    wanted = {p.get("main_image_id") for p in chosen.values()}
    pictures = {r["image_id"]: r["path"] for r in table("images/metadata/images.csv.gz") if r["image_id"] in wanted}
    out = {}
    for k, p in chosen.items():
        names = p.get("item_name") or [{"language_tag": "", "value": k}]
        m = models[k]
        out[k] = {"title": next((n["value"] for n in names if n["language_tag"].startswith("en")), names[0]["value"]),
                  "type": (p.get("product_type") or [{"value": ""}])[0]["value"].replace("_", " ").lower(),
                  "cm": [round(100 * float(m[f"extent_{a}"]), 1) for a in "xzy"],      # stored with Y up
                  "faces": int(m["faces"]), "path": m["path"], "picture": pictures.get(p.get("main_image_id"))}
    return out


def names(library):
    path = os.path.join(CACHE, f"{library}.json")
    try:
        if time.time() - os.path.getmtime(path) < 30 * 86400:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    data = NAMES[library]()
    if not data:
        raise ValueError(f"{library} returned an empty list")
    os.makedirs(CACHE, exist_ok=True)
    with open(f"{path}.{os.getpid()}", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(f"{path}.{os.getpid()}", path)
    return data


NAMES = {"polyhaven": names_polyhaven, "simready": names_simready, "amazon": names_amazon, "google": names_google}


def search_names(library, words):
    """Objects that contain every word: whole words first, then words that begin like that."""
    hits = []
    for name, v in names(library).items():
        title, kind = v["title"].lower(), v["type"].lower()
        score = 0
        for w in words:
            whole, start = rf"\b{re.escape(w)}(s|es)?\b", rf"\b{re.escape(w)}"
            found = 2 * bool(re.search(whole, title)) + 2 * bool(re.search(whole, kind))
            found = found or bool(re.search(start, title) or re.search(start, kind))
            if not found:
                break
            score += found
        else:
            hits.append((-score, len(title), name, v))
    return [(n, v) for _, _, n, v in sorted(hits, key=lambda h: h[:3])]


# --- One object: {"title", "files": [(url, path, size or None, (hash, value) or None)], "main", "preview", "cm"}

def plan_polyhaven(name, detail):
    info = names("polyhaven")[name]
    size = {"low": "1k", "medium": "2k", "high": "4k"}[detail]
    sizes = json.loads(read(f"{PH}/files/{quote(name)}"))["gltf"]
    item = (sizes.get(size) or sizes[sorted(sizes, key=lambda s: int(s[:-1]))[-1]])["gltf"]
    main = f"{name}.gltf"
    files = [(item["url"], main, item["size"], ("md5", item["md5"]))]
    files += [(f["url"], path, f["size"], ("md5", f["md5"])) for path, f in item.get("include", {}).items()]
    return {"title": info["title"], "files": files, "main": main, "cm": info["cm"],
            "preview": f"https://cdn.polyhaven.com/asset_img/thumbs/{quote(name)}.png?width=512&height=512"}


def plan_simready(name, detail):
    items = [i for i in hf_listing(f"{HF}/api/datasets/{SIMREADY}/tree/main/{quote(name)}?recursive=true&limit=1000") if i["type"] == "file"]
    url = lambda i: f"{HF}/datasets/{SIMREADY}/resolve/main/{quote(i['path'])}"
    files, main, preview = [], None, None
    for i in items:
        path = i["path"].removeprefix(name + "/")
        if re.fullmatch(r"simready_usd/\.thumbs/[^/]+\.png", path):
            preview = url(i)
        # Textures are repeated in source_assets, next to materials only NVIDIA's programs read
        if (path.startswith("simready_usd/") and "/source_assets/" not in path and "/.thumbs/" not in path) or path.endswith("LICENSE.txt"):
            oid = (i.get("lfs") or {}).get("oid")
            files.append((url(i), path, i["size"], ("sha256", oid) if oid else None))
        if re.fullmatch(r"simready_usd/[^/]+\.usd[acz]?", path):
            main = main or path
    return {"title": names("simready")[name]["title"], "files": files, "main": main, "preview": preview}


def plan_amazon(name, detail):
    info = names("amazon")[name]
    url = f"{ABO}/3dmodels/original/{quote(info['path'])}"
    with fetch(url, "HEAD") as r:
        size = int(r.headers["Content-Length"])
    return {"title": info["title"], "files": [(url, f"{name}.glb", size, None)], "main": f"{name}.glb", "cm": info["cm"],
            "preview": f"{ABO}/images/small/{info['picture']}" if info.get("picture") else None}


def plan_google(name, detail):
    base = f"{FUEL}/{quote(name)}/tip/files"
    info = names("google")[name]
    # The .mtl looks for the texture in its own folder, not where the library keeps it
    files = []
    for url in (f"{base}/meshes/model.obj", f"{base}/meshes/model.mtl", f"{base}/materials/textures/texture.png"):
        with fetch(url) as r:            # it does not answer HEAD
            files.append((url, url.rsplit("/", 1)[1], int(r.headers["Content-Length"]), None))
    return {"title": info["title"], "files": files, "main": "model.obj", "preview": f"{base}/thumbnails/0.jpg"}


PLANS = {"polyhaven": plan_polyhaven, "simready": plan_simready, "amazon": plan_amazon, "google": plan_google}


def plan(identifier, detail):
    library, _, name = identifier.partition(":")
    if library not in PLANS or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", name):
        finish(False, 2, error=f"not an object: {identifier} (use the ID that search prints)")
    if name not in names(library):
        raise Refused(f"{library} has no object called {name}: use search")
    p = PLANS[library](name, detail)
    if not p["main"]:
        raise Refused(f"{identifier} has no model file where it was expected")
    for _, path, _, _ in p["files"]:
        if path.startswith("/") or "\\" in path or ".." in path.split("/"):
            raise ValueError(f"unexpected path: {path}")
    p["mb"] = round(sum(f[2] or 0 for f in p["files"]) / 1e6, 1)
    p["credit"] = CREDITS[library].format(title=p["title"], name=name)
    return p


def save(file, folder):
    url, path, size, check = file
    target = os.path.join(folder, *path.split("/"))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    digest, got = hashlib.new(check[0]) if check else None, 0
    with fetch(url) as r, open(target, "wb") as out:
        size = size or int(r.headers.get("Content-Length") or 0)
        while chunk := r.read(1 << 20):
            got += len(chunk)
            out.write(chunk)
            if digest:
                digest.update(chunk)
    if (size and got != size) or not got or (digest and digest.hexdigest() != check[1]):
        raise ValueError(f"{path} arrived damaged")
    return got


def main():
    parser = argparse.ArgumentParser(prog="object_library.py")
    commands = parser.add_subparsers(dest="command", required=True)
    s = commands.add_parser("search"); s.add_argument("words", nargs="+"); s.add_argument("--library", choices=list(PLANS)); s.add_argument("--limit", type=int, default=8)
    s = commands.add_parser("show"); s.add_argument("id"); s.add_argument("--preview")
    g = commands.add_parser("get"); g.add_argument("id"); g.add_argument("folder"); g.add_argument("--max-mb", type=float, default=200)
    for c in (s, g):
        c.add_argument("--detail", choices=["low", "medium", "high"], default="medium")
    args = parser.parse_args()

    if args.command == "search":
        words = [w.lower() for a in args.words for w in a.split()]
        def one(library):
            try:
                return library, search_names(library, words)
            except (OSError, ValueError, KeyError) as e:       # one library down must not hide the others
                return library, f"{type(e).__name__}: {e}"
        found, down = {}, {}
        for library, hits in pool(one, [args.library] if args.library else list(PLANS)):
            if isinstance(hits, str):
                down[library] = hits
                continue
            found[library] = len(hits)
            for name, v in hits[:args.limit]:
                notes = [v["title"][:90]]
                if v.get("cm"): notes.append("x".join(f"{x:g}" for x in v["cm"]) + " cm")
                if v.get("faces"): notes.append(f"{v['faces']} faces")
                if v.get("mb"): notes.append(f"{v['mb']} MB")
                print(f"{library}:{name} | " + " | ".join(notes))
        finish(any(found.values()), found=found, shown_per_library=args.limit, **({"unavailable": down} if down else {}))

    p = plan(args.id, args.detail)
    if args.command == "show":
        picture = None
        if args.preview and p["preview"]:
            picture = os.path.abspath(args.preview)
            save((p["preview"], os.path.basename(picture), None, None), os.path.dirname(picture))
        finish(True, id=args.id, title=p["title"], download_mb=p["mb"], cm=p.get("cm") or None, preview=picture, credit=p["credit"])

    if p["mb"] > args.max_mb:
        raise Refused(f"{args.id} needs {p['mb']} MB, over the limit of {args.max_mb:g} MB (--max-mb)")
    folder, name = os.path.abspath(args.folder), args.id.partition(":")[2]
    target, partial = os.path.join(folder, name), os.path.join(folder, f".{name}.partial")
    if os.path.exists(target):
        raise Refused(f"{target} already exists")
    shutil.rmtree(partial, ignore_errors=True)
    try:
        got = sum(pool(lambda f: save(f, partial), p["files"]))
        with open(os.path.join(partial, "object.json"), "w", encoding="utf-8") as f:
            json.dump({"id": args.id, "title": p["title"], "main": p["main"], "cm": p.get("cm") or None, "credit": p["credit"]}, f, ensure_ascii=False, indent=1)
        with open(os.path.join(partial, "CREDIT.txt"), "w", encoding="utf-8") as f:
            f.write(p["credit"] + "\n")
        os.rename(partial, target)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    finish(True, folder=target, downloaded_mb=round(got / 1e6, 1), credit=p["credit"])


if __name__ == "__main__":
    try:
        main()
    except Refused as e:
        finish(False, error=str(e))
    except (OSError, ValueError, KeyError, IndexError) as e:      # URLError and HTTPError are OSError
        finish(False, error=f"{type(e).__name__}: {e}")
