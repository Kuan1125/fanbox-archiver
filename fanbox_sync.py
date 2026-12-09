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

__version__ = "1.1.0"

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
                           "可能讓讀取失敗，可改用 --browser firefox 或 --browser file",
                     "en": "  Tip: on Windows, fully close the browser first. Newer Chrome/Edge "
                           "encryption may block reading; try --browser firefox or --browser file"},
    "browser_ok": {"zh": "已從 {name} 讀取登入 cookie", "en": "Loaded login cookie from {name}"},
    "browser_none": {"zh": "⚠ 在 {name} 裡找不到 FANBOXSESSID，請確認有在這個瀏覽器登入 FANBOX",
                     "en": "⚠ FANBOXSESSID not found in {name}; make sure you're logged in to "
                           "FANBOX in that browser"},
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


def log(msg: str) -> None:
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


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
        for c in jar:
            if c.name == "FANBOXSESSID" and c.value:
                log(T("browser_ok", name=name))
                return c.value
        if browser != "auto":
            log(T("browser_none", name=name))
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
        for attempt in range(4):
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
        return self.api(f"{API}/post.paginateCreator", {"creatorId": creator})

    def list_page(self, url: str):
        body = self.api(url)
        # newer API returns a list, older one returns {"items": [...]}
        return body if isinstance(body, list) else body.get("items", [])

    def post_info(self, post_id: str):
        return self.api(f"{API}/post.info", {"postId": post_id})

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
def collect_assets(post: dict):
    """Return (markdown text, [(url, filename), ...])"""
    body = post.get("body") or {}
    ptype = post.get("type")
    md, assets = [], []
    n = 0
    att = T("md_attachment")

    def add(url, name):
        nonlocal n
        n += 1
        fname = f"{n:03d}_{safe_name(name)}"
        assets.append((url, fname))
        return fname

    if post.get("coverImageUrl"):
        ext = post["coverImageUrl"].rsplit(".", 1)[-1].split("?")[0]
        assets.append((post["coverImageUrl"], f"000_cover.{ext}"))

    if ptype == "article":
        imgs, files = body.get("imageMap", {}), body.get("fileMap", {})
        embeds, url_embeds = body.get("embedMap", {}), body.get("urlEmbedMap", {})
        for b in body.get("blocks", []):
            t = b.get("type")
            if t == "p":
                md.append(b.get("text", ""))
            elif t == "header":
                md.append(f"## {b.get('text', '')}")
            elif t == "image" and b.get("imageId") in imgs:
                im = imgs[b["imageId"]]
                fn = add(im["originalUrl"], f"{im['id']}.{im['extension']}")
                md.append(f"![]({fn})")
            elif t == "file" and b.get("fileId") in files:
                fi = files[b["fileId"]]
                fn = add(fi["url"], f"{fi['name']}.{fi['extension']}")
                md.append(f"[{att}: {fn}]({fn})")
            elif t == "embed" and b.get("embedId") in embeds:
                md.append(f"[embed] {json.dumps(embeds[b['embedId']], ensure_ascii=False)}")
            elif t == "url_embed" and b.get("urlEmbedId") in url_embeds:
                ue = url_embeds[b["urlEmbedId"]]
                md.append(f"[link] {ue.get('url') or ue.get('html', '')}")
    else:
        if body.get("text"):
            md.append(body["text"])
        for im in body.get("images", []) or []:
            fn = add(im["originalUrl"], f"{im['id']}.{im['extension']}")
            md.append(f"![]({fn})")
        for fi in body.get("files", []) or []:
            fn = add(fi["url"], f"{fi['name']}.{fi['extension']}")
            md.append(f"[{att}: {fn}]({fn})")
        if body.get("video"):
            v = body["video"]
            md.append(f"[video] {v.get('serviceProvider')}: {v.get('videoId')}")

    return "\n\n".join(md), assets


def save_post(fb: Fanbox, post: dict, out_dir: Path) -> bool:
    date = (post.get("publishedDatetime") or "")[:10]
    folder = out_dir / f"{date}_{post['id']}_{safe_name(post.get('title', ''), 50)}"
    folder.mkdir(parents=True, exist_ok=True)

    text, assets = collect_assets(post)
    header = (f"# {post.get('title', '')}\n\n"
              f"- {T('md_published')}: {post.get('publishedDatetime')}\n"
              f"- {T('md_updated')}: {post.get('updatedDatetime')}\n"
              f"- {T('md_fee')}: ¥{post.get('feeRequired')}\n"
              f"- {T('md_url')}: https://www.fanbox.cc/@{post.get('creatorId')}/posts/{post['id']}\n\n")
    (folder / "post.md").write_text(header + text, encoding="utf-8")
    (folder / "post.json").write_text(json.dumps(post, ensure_ascii=False, indent=2),
                                      encoding="utf-8")

    ok = True
    for url, fname in assets:
        if fb.download(url, folder / fname):
            log(f"    ✓ {fname}")
        else:
            ok = False
    return ok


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


def sync(fb: Fanbox, creator: str, out_dir: Path, full: bool) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    state_path = out_dir / STATE_FILE
    state = load_state(state_path)
    new_count = skipped = 0

    log(T("checking", c=creator))
    for page_url in fb.page_urls(creator):
        items = fb.list_page(page_url)
        page_all_known = True
        for item in items:
            pid, upd = str(item["id"]), item.get("updatedDatetime")
            rec = state.get(pid)
            if rec and rec.get("updated") == upd and rec.get("complete"):
                continue
            page_all_known = False

            if item.get("isRestricted"):
                if not rec or rec.get("updated") != upd:
                    log(T("restricted", t=item.get("title"), fee=item.get("feeRequired")))
                    state[pid] = {"title": item.get("title"), "updated": upd,
                                  "restricted": True, "complete": False}
                    save_state(state_path, state)
                skipped += 1
                continue

            tag = T("tag_upd") if rec else T("tag_new")
            log(f"  ▶ {tag}: {item.get('title')} ({pid})")
            post = fb.post_info(pid)
            ok = save_post(fb, post, out_dir)
            state[pid] = {"title": post.get("title"), "updated": post.get("updatedDatetime"),
                          "complete": ok, "saved_at": datetime.now().isoformat(timespec="seconds")}
            save_state(state_path, state)
            new_count += 1

        if page_all_known and not full:
            break  # everything on this page is already saved; older pages can be skipped

    log(T("done", n=new_count, s=skipped, d=out_dir.resolve()))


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
    ap.add_argument("--version", action="version", version=f"fanbox-sync {__version__}")
    args = ap.parse_args()

    raw = args.creators or os.environ.get("FANBOX_CREATOR", "").split(",")
    creators = [parse_creator(c) for c in raw if c.strip()]
    if not creators:
        ap.error(T("err_no_creator"))
    base_dir = Path(args.out) if args.out else script_dir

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
                log(T("error", c=creator, err=e))
                failed = True
        if not args.watch:
            sys.exit(1 if failed else 0)
        log(T("wait", m=f"{args.watch:g}"))
        time.sleep(args.watch * 60)


if __name__ == "__main__":
    main()
