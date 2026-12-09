#!/usr/bin/env python3
"""
fanbox-sync — detect new / updated pixivFANBOX posts and back up the content
your account can access.  /  FANBOX 更新檢測 + 下載工具

Usage / 用法:
  python fanbox_sync.py u00                  # check once / 檢查一次
  python fanbox_sync.py u00 other_creator    # multiple creators / 多位創作者
  python fanbox_sync.py u00 --full           # scan all posts / 掃描全部貼文
  python fanbox_sync.py u00 --watch 60       # check every 60 min / 每 60 分鐘檢查
  python fanbox_sync.py u00 --lang en        # English output / 英文介面

See README.md / 詳細說明請見 README.zh-TW.md
"""

__version__ = "1.3.0"

import argparse
import json
import locale
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

# Avoid crashes on consoles that can't print some characters (e.g. emoji on Windows)
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except Exception:
        pass

# Prefer curl_cffi (impersonates Chrome, less likely to be blocked by Cloudflare)
try:
    from curl_cffi import requests as http  # type: ignore
    _IMPERSONATE = {"impersonate": "chrome"}
except ImportError:
    try:
        import requests as http  # type: ignore
        _IMPERSONATE = {}
    except ImportError:
        sys.exit("Please install / 請先安裝: pip install -r requirements.txt")

API = "https://api.fanbox.cc"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
REQUEST_DELAY = 1.0      # seconds between API requests — please don't lower this
STATE_FILE = "_state.json"
BROWSERS = ["chrome", "edge", "firefox", "brave", "opera", "vivaldi", "chromium"]
LANGS = ["auto", "zh", "en"]

# ---------------------------------------------------------------------------
# i18n
# ---------------------------------------------------------------------------
MESSAGES = {
    # --- CLI help ---
    "desc": {"zh": "FANBOX 更新檢測與下載",
             "en": "Detect new / updated FANBOX posts and download them"},
    "h_creators": {"zh": "創作者 ID 或網址，可多個（例: u00 或 https://www.fanbox.cc/@u00）；"
                         "也可用環境變數 FANBOX_CREATOR=a,b",
                   "en": "One or more creator IDs or URLs (e.g. u00 or https://www.fanbox.cc/@u00); "
                         "or set FANBOX_CREATOR=a,b"},
    "h_out": {"zh": "下載根目錄，每位創作者存在 <根目錄>/fanbox_<ID>（預設: 腳本所在資料夾）",
              "en": "Root download folder; each creator goes in <root>/fanbox_<ID> "
                    "(default: the script's folder)"},
    "h_full": {"zh": "掃描全部貼文，包含舊貼文的更新",
               "en": "Scan every post, including edits to older posts"},
    "h_watch": {"zh": "每 N 分鐘自動檢查一次", "en": "Check again every N minutes"},
    "h_browser": {"zh": "從哪個瀏覽器讀 cookie（預設 chrome；auto=依序嘗試；"
                        "file=用環境變數或 fanbox_cookie.txt）；也可用 FANBOX_BROWSER",
                  "en": "Browser to read the login cookie from (default chrome; auto = try all; "
                        "file = env var or fanbox_cookie.txt); or set FANBOX_BROWSER"},
    "h_cookie_db": {"zh": "指定瀏覽器 cookie 資料庫路徑（用非預設的瀏覽器設定檔時才需要）",
                    "en": "Path to a browser cookie database (only for non-default profiles)"},
    "h_lang": {"zh": "介面語言：auto（依系統）/ zh / en；也可用 FANBOX_LANG",
               "en": "Interface language: auto (system) / zh / en; or set FANBOX_LANG"},
    "err_no_creator": {"zh": "請指定創作者，例如: python fanbox_sync.py u00",
                       "en": "Please specify a creator, e.g.: python fanbox_sync.py u00"},
    # --- cookie ---
    "need_bc3": {"zh": "⚠ 要從瀏覽器讀 cookie，請先安裝: pip install browser-cookie3",
                 "en": "⚠ To read cookies from a browser, install: pip install browser-cookie3"},
    "browser_fail": {"zh": "⚠ 讀取 {name} 的 cookie 失敗: {err}",
                     "en": "⚠ Failed to read cookies from {name}: {err}"},
    "browser_hint": {"zh": "  提示：Windows 上請先完全關閉該瀏覽器再執行；新版 Chrome/Edge 的加密"
                           "可能讓讀取失敗，可改用 Firefox，或手動輸入 cookie（指令列：--browser firefox / --browser file）",
                     "en": "  Tip: on Windows, fully close the browser first. Newer Chrome/Edge "
                           "encryption may block reading; use Firefox or enter the cookie manually "
                           "(CLI: --browser firefox / --browser file)"},
    "browser_ok": {"zh": "已從 {name} 讀取登入 cookie", "en": "Loaded login cookie from {name}"},
    "browser_none": {"zh": "⚠ 在 {name} 裡找不到 FANBOXSESSID，請確認有在這個瀏覽器登入 FANBOX",
                     "en": "⚠ FANBOXSESSID not found in {name}; make sure you're logged in to "
                           "FANBOX in that browser"},
    "browser_encrypted": {"zh": "⚠ 在 {name} 找到 FANBOXSESSID，但無法解密（新版瀏覽器的加密保護）",
                          "en": "⚠ Found FANBOXSESSID in {name} but couldn't decrypt it "
                                "(newer browser encryption)"},
    "fallback_file": {"zh": "改用環境變數 / fanbox_cookie.txt 的 cookie",
                      "en": "Using cookie from environment variable / fanbox_cookie.txt instead"},
    "no_cookie": {"zh": "⚠ 沒有取得 FANBOXSESSID，只能抓到公開內容。",
                  "en": "⚠ No FANBOXSESSID found; only public content can be downloaded."},
    # --- network ---
    "net_err": {"zh": "  連線錯誤 ({err})，重試 {n}/3", "en": "  Connection error ({err}), retry {n}/3"},
    "http_retry": {"zh": "  HTTP {code}，稍後重試 {n}/3", "en": "  HTTP {code}, retrying {n}/3"},
    "http_403": {"zh": "HTTP 403：可能被 Cloudflare 擋下或登入失效。試試 pip install curl_cffi，"
                       "或在瀏覽器重新登入。",
                 "en": "HTTP 403: possibly blocked by Cloudflare or login expired. Try "
                       "pip install curl_cffi, or log in again in your browser."},
    "retry_fail": {"zh": "多次重試失敗: {url}", "en": "Gave up after several retries: {url}"},
    "dl_fail": {"zh": "    下載失敗 {name} ({err})，重試 {n}/3",
                "en": "    Download failed {name} ({err}), retry {n}/3"},
    # --- sync ---
    "checking": {"zh": "檢查 {c} 的貼文…", "en": "Checking posts from {c}…"},
    "restricted": {"zh": "  🔒 無權限（未贊助該方案）: {t} [{fee}円]",
                   "en": "  🔒 No access (tier not supported): {t} [¥{fee}]"},
    "tag_new": {"zh": "新貼文", "en": "New"},
    "tag_upd": {"zh": "更新", "en": "Updated"},
    "done": {"zh": "完成：下載/更新 {n} 篇，無權限 {s} 篇。存放於 {d}",
             "en": "Done: {n} post(s) downloaded/updated, {s} without access. Saved to {d}"},
    "error": {"zh": "錯誤 ({c}): {err}", "en": "Error ({c}): {err}"},
    "pages_built": {"zh": "已產生離線頁面：{d}", "en": "Offline pages built: {d}"},
    "pages_error": {"zh": "⚠ 產生離線頁面失敗: {err}", "en": "⚠ Failed to build offline pages: {err}"},
    "h_rebuild": {"zh": "只用已下載的資料重新產生 HTML 頁面（不連線）",
                  "en": "Rebuild the HTML pages from downloaded data only (no network)"},
    "rebuilt": {"zh": "{c}：重新產生了 {n} 篇貼文的頁面 → {d}",
                "en": "{c}: rebuilt pages for {n} post(s) → {d}"},
    "post_error": {"zh": "  ✗ 貼文 {pid} 處理失敗，先跳過（下次會再試）: {err}",
                   "en": "  ✗ Post {pid} failed, skipping (will retry next run): {err}"},
    "post_fail_count": {"zh": "⚠ 有 {n} 篇貼文失敗，下次執行會重試。",
                        "en": "⚠ {n} post(s) failed and will be retried next run."},
    "wait": {"zh": "{m} 分鐘後再檢查…（Ctrl+C 結束）",
             "en": "Checking again in {m} minute(s)… (Ctrl+C to quit)"},
    # --- post.md ---
    "md_published": {"zh": "發布", "en": "Published"},
    "md_updated": {"zh": "更新", "en": "Updated"},
    "md_fee": {"zh": "方案", "en": "Tier"},
    "md_url": {"zh": "網址", "en": "URL"},
    "md_attachment": {"zh": "附件", "en": "Attachment"},
}

LANG = "en"


def detect_lang() -> str:
    """Pick the language: --lang > FANBOX_LANG > system locale."""
    choice = None
    for i, a in enumerate(sys.argv):
        if a == "--lang" and i + 1 < len(sys.argv):
            choice = sys.argv[i + 1]
        elif a.startswith("--lang="):
            choice = a.split("=", 1)[1]
    choice = (choice or os.environ.get("FANBOX_LANG", "auto")).lower()
    if choice in ("zh", "en"):
        return choice
    candidates = [os.environ.get(k, "") for k in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE")]
    try:
        candidates.append(locale.getlocale()[0] or "")
    except Exception:
        pass
    for c in candidates:
        c = c.lower()
        if c.startswith("zh") or "chinese" in c:
            return "zh"
    return "en"


def T(key: str, **kw) -> str:
    msg = MESSAGES[key].get(LANG) or MESSAGES[key]["en"]
    return msg.format(**kw) if kw else msg


LOG_HANDLER = None  # GUI can set this to receive log lines instead of print


def set_lang(lang: str) -> None:
    global LANG
    LANG = lang if lang in ("zh", "en") else detect_lang()


class Stopped(Exception):
    """Raised when the user asks to stop (GUI)."""


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    if LOG_HANDLER:
        LOG_HANDLER(line)
    else:
        print(line, flush=True)


def safe_name(name: str, max_len: int = 80) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", name).strip(" .")
    return (name or "untitled")[:max_len]


# ---------------------------------------------------------------------------
# Cookies
# ---------------------------------------------------------------------------
def cookie_from_browser(browser: str, cookie_db: str = None) -> str:
    """Read FANBOXSESSID from a browser. Nothing is written to disk."""
    try:
        import browser_cookie3  # type: ignore
    except ImportError:
        log(T("need_bc3"))
        return ""
    candidates = BROWSERS if browser == "auto" else [browser]
    for name in candidates:
        loader = getattr(browser_cookie3, name, None)
        if loader is None:
            continue
        try:
            kwargs = {"domain_name": "fanbox.cc"}
            if cookie_db:
                kwargs["cookie_file"] = cookie_db
            jar = loader(**kwargs)
        except Exception as e:
            if browser != "auto":
                log(T("browser_fail", name=name, err=e))
                if name in ("chrome", "edge", "brave"):
                    log(T("browser_hint"))
            continue
        found_empty = False
        for c in jar:
            if c.name == "FANBOXSESSID":
                if c.value:
                    log(T("browser_ok", name=name))
                    return c.value
                found_empty = True  # cookie exists but couldn't be decrypted
        if browser != "auto":
            if found_empty:
                log(T("browser_encrypted", name=name))
            else:
                log(T("browser_none", name=name))
            if name in ("chrome", "edge", "brave", "opera", "vivaldi", "chromium"):
                log(T("browser_hint"))
    return ""


def cookie_from_file(script_dir: Path) -> str:
    val = os.environ.get("FANBOX_SESSID", "").strip()
    if not val:
        f = script_dir / "fanbox_cookie.txt"
        if f.exists():
            val = f.read_text(encoding="utf-8").strip()
    if val.startswith("FANBOXSESSID="):
        val = val.split("=", 1)[1]
    return val


def load_cookie(script_dir: Path, browser: str, cookie_db: str = None) -> str:
    if browser == "file":
        return cookie_from_file(script_dir)
    val = cookie_from_browser(browser, cookie_db)
    if not val:
        val = cookie_from_file(script_dir)  # fallback when the browser can't be read
        if val:
            log(T("fallback_file"))
    return val


# ---------------------------------------------------------------------------
# FANBOX API
# ---------------------------------------------------------------------------
class Fanbox:
    def __init__(self, sessid: str):
        self.s = http.Session()
        self.s.headers.update({
            "User-Agent": UA,
            "Origin": "https://www.fanbox.cc",
            "Referer": "https://www.fanbox.cc/",
            "Accept": "application/json, text/plain, */*",
        })
        if sessid:
            self.s.cookies.set("FANBOXSESSID", sessid, domain=".fanbox.cc")

    def api(self, url: str, params=None):
        for attempt in range(3):
            time.sleep(REQUEST_DELAY)
            try:
                r = self.s.get(url, params=params, timeout=30, **_IMPERSONATE)
            except Exception as e:
                log(T("net_err", err=e, n=attempt + 1))
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 200:
                return r.json()["body"]
            if r.status_code in (429, 500, 502, 503, 504):
                log(T("http_retry", code=r.status_code, n=attempt + 1))
                time.sleep(10 * (attempt + 1))
                continue
            if r.status_code == 403:
                raise RuntimeError(T("http_403"))
            raise RuntimeError(f"HTTP {r.status_code}: {url}")
        raise RuntimeError(T("retry_fail", url=url))

    def page_urls(self, creator: str):
        body = self.api(f"{API}/post.paginateCreator", {"creatorId": creator})
        # API has returned both a plain list and {"pageUrls": [...]}
        if isinstance(body, dict):
            body = body.get("pageUrls") or body.get("items") or []
        return [u for u in body if isinstance(u, str) and u.startswith("http")]

    def list_page(self, url: str):
        body = self.api(url)
        # API has returned both a plain list and {"items": [...]}
        if isinstance(body, dict):
            body = body.get("items") or body.get("posts") or []
        return [p for p in body if isinstance(p, dict) and "id" in p]

    def post_info(self, post_id: str):
        body = self.api(f"{API}/post.info", {"postId": post_id})
        if isinstance(body, dict) and "id" not in body and isinstance(body.get("post"), dict):
            body = body["post"]  # tolerate a wrapped response
        return body if isinstance(body, dict) else {}

    def download(self, url: str, dest: Path) -> bool:
        if dest.exists() and dest.stat().st_size > 0:
            return True
        tmp = dest.with_suffix(dest.suffix + ".part")
        for attempt in range(3):
            try:
                r = self.s.get(url, timeout=120, stream=True, **_IMPERSONATE)
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}")
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1 << 16):
                        if chunk:
                            f.write(chunk)
                tmp.replace(dest)
                return True
            except Exception as e:
                log(T("dl_fail", name=dest.name, err=e, n=attempt + 1))
                time.sleep(5 * (attempt + 1))
        if tmp.exists():
            tmp.unlink()
        return False


# ---------------------------------------------------------------------------
# Saving posts
# ---------------------------------------------------------------------------
def _url_name(url: str) -> str:
    """Last path segment of a URL, without query string."""
    return (url or "").split("?")[0].rstrip("/").rsplit("/", 1)[-1] or "file"


def _image(im: dict):
    url = im.get("originalUrl") or im.get("url") or im.get("thumbnailUrl")
    if not url:
        return None, None
    ext = im.get("extension") or _url_name(url).rsplit(".", 1)[-1]
    name = f"{im['id']}.{ext}" if im.get("id") else _url_name(url)
    return url, name


def _file(fi: dict):
    url = fi.get("url")
    if not url:
        return None, None
    if fi.get("name"):
        name = f"{fi['name']}.{fi['extension']}" if fi.get("extension") else fi["name"]
    else:
        name = _url_name(url)
    return url, name


def collect_blocks(post: dict):
    """Turn a post into structured blocks.
    Returns (blocks, assets, cover_filename). assets = [(url, filename), ...]
    Filenames are deterministic, so pages can be rebuilt later from post.json alone."""
    body = post.get("body") or {}
    ptype = post.get("type")
    blocks, assets = [], []
    n = 0
    cover = None

    def add(url, name):
        nonlocal n
        n += 1
        fname = f"{n:03d}_{safe_name(name)}"
        assets.append((url, fname))
        return fname

    if post.get("coverImageUrl"):
        ext = _url_name(post["coverImageUrl"]).rsplit(".", 1)[-1] or "jpg"
        cover = f"000_cover.{ext}"
        assets.append((post["coverImageUrl"], cover))

    def add_image(im):
        url, name = _image(im)
        if url:
            blocks.append({"k": "img", "file": add(url, name)})

    def add_file(fi):
        url, name = _file(fi)
        if url:
            blocks.append({"k": "file", "file": add(url, name), "name": name, "size": fi.get("size")})

    if ptype == "article":
        imgs, files = body.get("imageMap") or {}, body.get("fileMap") or {}
        embeds, url_embeds = body.get("embedMap") or {}, body.get("urlEmbedMap") or {}
        for b in body.get("blocks") or []:
            t = b.get("type")
            if t == "p":
                blocks.append({"k": "p", "text": b.get("text", ""),
                               "styles": b.get("styles"), "links": b.get("links")})
            elif t == "header":
                blocks.append({"k": "h", "text": b.get("text", "")})
            elif t == "image" and b.get("imageId") in imgs:
                add_image(imgs[b["imageId"]])
            elif t == "file" and b.get("fileId") in files:
                add_file(files[b["fileId"]])
            elif t == "embed" and b.get("embedId") in embeds:
                e = embeds[b["embedId"]]
                blocks.append({"k": "embed", "provider": e.get("serviceProvider"),
                               "cid": e.get("contentId") or e.get("id")})
            elif t == "url_embed" and b.get("urlEmbedId") in url_embeds:
                ue = url_embeds[b["urlEmbedId"]]
                info = ue.get("postInfo") or {}
                url = ue.get("url")
                if not url and info.get("id"):
                    url = f"https://www.fanbox.cc/@{info.get('creatorId')}/posts/{info['id']}"
                if not url and ue.get("html"):
                    m = re.search(r'src="([^"]+)"', ue["html"])
                    url = m.group(1) if m else None
                if url:
                    blocks.append({"k": "link", "url": url, "host": ue.get("host"),
                                   "title": info.get("title")})
    else:
        # FANBOX shows images / files / video first, then the text
        for im in body.get("images") or []:
            add_image(im)
        for fi in body.get("files") or []:
            add_file(fi)
        if body.get("video"):
            v = body["video"]
            blocks.append({"k": "embed", "provider": v.get("serviceProvider"), "cid": v.get("videoId")})
        if body.get("text"):
            blocks.append({"k": "text", "text": body["text"]})

    return blocks, assets, cover


def blocks_to_markdown(post: dict, pid: str, blocks, cover) -> str:
    att = T("md_attachment")
    lines = [f"# {post.get('title') or ''}", "",
             f"- {T('md_published')}: {post.get('publishedDatetime')}",
             f"- {T('md_updated')}: {post.get('updatedDatetime')}",
             f"- {T('md_fee')}: ¥{post.get('feeRequired')}",
             f"- {T('md_url')}: https://www.fanbox.cc/@{post.get('creatorId')}/posts/{pid}", ""]
    if cover:
        lines += [f"![]({cover})", ""]
    for b in blocks:
        k = b["k"]
        if k in ("p", "text"):
            lines.append(b.get("text") or "")
        elif k == "h":
            lines.append(f"## {b.get('text')}")
        elif k == "img":
            lines.append(f"![]({b['file']})")
        elif k == "file":
            lines.append(f"[{att}: {b['file']}]({b['file']})")
        elif k == "embed":
            lines.append(f"[{b.get('provider')}] {b.get('cid')}")
        elif k == "link":
            lines.append(f"[link] {b.get('url')}")
        lines.append("")
    return "\n".join(lines)


def save_post(fb: Fanbox, post: dict, out_dir: Path, pid: str) -> bool:
    date = (post.get("publishedDatetime") or "")[:10]
    # reuse an existing folder for this post (title may have changed)
    existing = [d for d in out_dir.glob(f"*_{pid}_*") if d.is_dir()]
    folder = existing[0] if existing else \
        out_dir / f"{date}_{pid}_{safe_name(post.get('title') or '', 50)}"
    folder.mkdir(parents=True, exist_ok=True)
    # save raw data first, so there's something to inspect even if parsing fails
    (folder / "post.json").write_text(json.dumps(post, ensure_ascii=False, indent=2),
                                      encoding="utf-8")

    blocks, assets, cover = collect_blocks(post)
    (folder / "post.md").write_text(blocks_to_markdown(post, pid, blocks, cover), encoding="utf-8")

    ok = True
    for url, fname in assets:
        if fb.download(url, folder / fname):
            log(f"    ✓ {fname}")
        else:
            ok = False
    return ok


# ---------------------------------------------------------------------------
# Offline pages
# ---------------------------------------------------------------------------
def build_site(out_dir: Path, creator: str = None) -> int:
    """(Re)build post.html for every downloaded post, plus index.html.
    Works offline from post.json files. Returns number of post pages written."""
    import fanbox_html as H

    out_dir = Path(out_dir)
    if not out_dir.is_dir():
        return 0
    creator = creator or out_dir.name.replace("fanbox_", "", 1)
    state = load_state(out_dir / STATE_FILE)

    posts = []  # (sort_key, pid, folder, post)
    for d in out_dir.iterdir():
        pj = d / "post.json"
        if not (d.is_dir() and pj.exists()):
            continue
        try:
            post = json.loads(pj.read_text(encoding="utf-8"))
        except Exception:
            continue
        parts = d.name.split("_", 2)
        pid = str(post.get("id") or (parts[1] if len(parts) > 1 else d.name))
        posts.append((post.get("publishedDatetime") or d.name, pid, d, post))
    posts.sort(key=lambda x: x[0], reverse=True)

    creator_name = creator
    for _, _, _, post in posts:
        name = (post.get("user") or {}).get("name")
        if name:
            creator_name = name
            break

    items = []
    have = {pid for _, pid, _, _ in posts}
    for i, (key, pid, folder, post) in enumerate(posts):
        blocks, _, cover = collect_blocks(post)
        newer = posts[i - 1] if i > 0 else None
        older = posts[i + 1] if i + 1 < len(posts) else None

        def nav(x):
            if not x:
                return None
            return (f"../{quote_path(x[2].name)}/post.html", x[3].get("title") or x[1])

        page = H.render_post(post, pid, blocks, cover, folder, LANG, creator_name, nav(newer), nav(older))
        (folder / "post.html").write_text(page, encoding="utf-8")

        thumb = cover if cover and (folder / cover).exists() else next(
            (b["file"] for b in blocks if b["k"] == "img" and (folder / b["file"]).exists()), None)
        items.append({"href": f"{quote_path(folder.name)}/post.html",
                      "title": post.get("title") or pid,
                      "date": H.fmt_date(post.get("publishedDatetime"))[:10],
                      "sort": key, "fee": post.get("feeRequired"), "tags": post.get("tags"),
                      "thumb": f"{quote_path(folder.name)}/{quote_path(thumb)}" if thumb else None})

    # posts we couldn't access: show as locked cards linking to FANBOX
    for pid, rec in state.items():
        if rec.get("restricted") and pid not in have:
            items.append({"href": f"https://www.fanbox.cc/@{creator}/posts/{pid}",
                          "title": rec.get("title") or pid,
                          "date": (rec.get("published") or "")[:10],
                          "sort": rec.get("published") or "", "fee": rec.get("fee"),
                          "tags": [], "thumb": None, "locked": True})
    items.sort(key=lambda x: x["sort"], reverse=True)

    (out_dir / "index.html").write_text(H.render_index(creator, creator_name, items, LANG),
                                        encoding="utf-8")
    return len(posts)


def quote_path(name: str) -> str:
    from urllib.parse import quote
    return quote(name)


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------
def parse_creator(s: str) -> str:
    """Accepts u00, @u00, https://www.fanbox.cc/@u00, https://u00.fanbox.cc/ ..."""
    s = s.strip()
    m = re.search(r"fanbox\.cc/@([\w-]+)", s) or re.search(r"https?://([\w-]+)\.fanbox\.cc", s)
    if m and m.group(1) != "www":
        return m.group(1)
    return s.lstrip("@").strip("/")


def load_state(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_state(path: Path, state: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def sync(fb: Fanbox, creator: str, out_dir: Path, full: bool, stop_event=None) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    state_path = out_dir / STATE_FILE
    state = load_state(state_path)
    counts = {"new": 0, "skipped": 0, "failed": 0}

    def check_stop():
        if stop_event is not None and stop_event.is_set():
            raise Stopped()

    log(T("checking", c=creator))
    try:
        _sync_pages(fb, creator, out_dir, full, state, state_path, check_stop, counts)
    finally:
        try:
            build_site(out_dir, creator)
            log(T("pages_built", d=(out_dir / "index.html").resolve()))
        except Exception as e:
            log(T("pages_error", err=f"{type(e).__name__}: {e}"))
    new_count, skipped, failed_posts = counts["new"], counts["skipped"], counts["failed"]

    log(T("done", n=new_count, s=skipped, d=out_dir.resolve()))
    if failed_posts:
        log(T("post_fail_count", n=failed_posts))


def _sync_pages(fb, creator, out_dir, full, state, state_path, check_stop, counts):
    for page_url in fb.page_urls(creator):
        check_stop()
        items = fb.list_page(page_url)
        page_all_known = True
        for item in items:
            check_stop()
            pid, upd = str(item["id"]), item.get("updatedDatetime")
            rec = state.get(pid)
            if rec and rec.get("updated") == upd and (
                    rec.get("complete") or (rec.get("restricted") and item.get("isRestricted"))):
                continue  # already saved, or still locked and unchanged
            page_all_known = False

            if item.get("isRestricted"):
                if not rec or rec.get("updated") != upd:
                    log(T("restricted", t=item.get("title"), fee=item.get("feeRequired")))
                    state[pid] = {"title": item.get("title"), "updated": upd,
                                  "published": item.get("publishedDatetime"),
                                  "fee": item.get("feeRequired"),
                                  "restricted": True, "complete": False}
                    save_state(state_path, state)
                counts["skipped"] += 1
                continue

            tag = T("tag_upd") if rec else T("tag_new")
            log(f"  ▶ {tag}: {item.get('title')} ({pid})")
            try:
                post = fb.post_info(pid)
                ok = save_post(fb, post, out_dir, pid)
            except Stopped:
                raise
            except Exception as e:
                log(T("post_error", pid=pid, err=f"{type(e).__name__}: {e}"))
                counts["failed"] += 1
                continue  # not marked complete -> retried next run
            state[pid] = {"title": post.get("title"), "updated": post.get("updatedDatetime") or upd,
                          "complete": ok, "saved_at": datetime.now().isoformat(timespec="seconds")}
            save_state(state_path, state)
            counts["new"] += 1

        if page_all_known and not full:
            break  # everything on this page is already saved; older pages can be skipped


def main():
    global LANG
    LANG = detect_lang()
    script_dir = Path(__file__).resolve().parent

    ap = argparse.ArgumentParser(description=T("desc"))
    ap.add_argument("creators", nargs="*", help=T("h_creators"))
    ap.add_argument("-o", "--out", default=None, help=T("h_out"))
    ap.add_argument("--full", action="store_true", help=T("h_full"))
    ap.add_argument("--watch", type=float, default=0, help=T("h_watch"))
    ap.add_argument("--browser", default=os.environ.get("FANBOX_BROWSER", "chrome"),
                    choices=BROWSERS + ["auto", "file"], help=T("h_browser"))
    ap.add_argument("--cookie-db", default=None, help=T("h_cookie_db"))
    ap.add_argument("--lang", default=os.environ.get("FANBOX_LANG", "auto"),
                    choices=LANGS, help=T("h_lang"))
    ap.add_argument("--rebuild-pages", action="store_true", help=T("h_rebuild"))
    ap.add_argument("--version", action="version", version=f"fanbox-sync {__version__}")
    args = ap.parse_args()

    raw = args.creators or os.environ.get("FANBOX_CREATOR", "").split(",")
    creators = [parse_creator(c) for c in raw if c.strip()]
    if not creators:
        ap.error(T("err_no_creator"))
    base_dir = Path(args.out) if args.out else script_dir

    if args.rebuild_pages:
        for c in creators:
            d = base_dir / f"fanbox_{c}"
            n = build_site(d, c)
            log(T("rebuilt", c=c, n=n, d=(d / "index.html").resolve()))
        return

    while True:
        # re-read every round so a fresh browser login is picked up automatically
        sessid = load_cookie(script_dir, args.browser, args.cookie_db)
        if not sessid:
            log(T("no_cookie"))
        fb = Fanbox(sessid)
        failed = False
        for creator in creators:
            try:
                sync(fb, creator, base_dir / f"fanbox_{creator}", args.full)
            except Exception as e:
                log(T("error", c=creator, err=f"{type(e).__name__}: {e}"))
                failed = True
        if not args.watch:
            sys.exit(1 if failed else 0)
        log(T("wait", m=f"{args.watch:g}"))
        time.sleep(args.watch * 60)


if __name__ == "__main__":
    main()
