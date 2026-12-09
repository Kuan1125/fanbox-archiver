# fanbox-sync

**English** | [繁體中文](README.zh-TW.md)

Automatically detect new and updated posts from [pixivFANBOX](https://www.fanbox.cc/) creators, and back up the content **your account already has access to** onto your computer.

- Detects new posts, and older posts the creator has edited since you last downloaded them
- Downloads cover images, images and attachments, and saves the post text as Markdown (images inline, in the original order) plus the raw JSON
- Uses your browser's login session directly: no manual cookie copying, and the cookie is never written to a file
- Builds **offline web pages** laid out like the posts on FANBOX, plus a searchable list of all posts
- Supports multiple creators, scheduled checks, and resuming after interruptions

> ⚠️ This tool can only download content your account can already view (public posts, or tiers you currently support).
> Downloaded content is for personal backup and viewing only. Do not repost, share or redistribute it, and follow the FANBOX Terms of Use and each creator's rules.

## Installation

Requires Python 3.8 or later.

```bash
git clone https://github.com/<your-name>/fanbox-sync.git
cd fanbox-sync
pip install -r requirements.txt
```

## Desktop app (GUI)

Prefer not to use the command line? Open the small window app:

- **Windows:** double-click `start_gui.bat`
- **Any OS:** `python fanbox_gui.py`

In the window you can:

- Enter one or more creators (IDs or URLs)
- Pick the download folder
- Choose where the login comes from: Chrome / Edge / Firefox / … or **enter your `FANBOXSESSID` manually** (hidden by default, with an optional "Remember" box)
- Turn on full scan, set an auto-check interval, and switch between 繁體中文 / English
- Start / stop, open the download folder, **view the backup pages**, rebuild pages, and watch the live log

Your choices are saved to `settings.json` (the cookie is never stored there; it is only saved to `fanbox_cookie.txt` if you tick "Remember").

> On Linux, install tkinter first if needed: `sudo apt install python3-tk`

## Command line usage

Log in to FANBOX in your browser first, then:

```bash
# Check once and download new content (the creator ID is the part after @ in the URL)
python fanbox_sync.py u00

# You can also paste a URL, or give several creators at once
python fanbox_sync.py https://www.fanbox.cc/@u00 another_creator

# First run, or to pick up edits to older posts
python fanbox_sync.py u00 --full

# Keep running and check every 60 minutes
python fanbox_sync.py u00 --watch 60

# Choose where to save
python fanbox_sync.py u00 -o D:/fanbox
```

### Options

| Option | Description |
|---|---|
| `creators` | One or more creator IDs or URLs. Can also be set with the environment variable `FANBOX_CREATOR=a,b` |
| `-o, --out` | Root download folder; each creator is saved in `<root>/fanbox_<ID>` (default: the script's folder) |
| `--full` | Scan every post. By default, scanning stops at the first page where everything is already downloaded |
| `--watch N` | Check again every N minutes |
| `--browser` | Which browser to read the login from (see below). Default `chrome`; change it with the environment variable `FANBOX_BROWSER` |
| `--cookie-db` | Path to a browser's cookie database (only needed for a non-default browser profile) |
| `--lang` | Interface language: `auto` (follow system, default) / `zh` (Traditional Chinese) / `en`. Can also be set with `FANBOX_LANG` |
| `--rebuild-pages` | Rebuild the HTML pages from already-downloaded data (no network) |
| `--version` | Show the version |

### Login source (`--browser`)

| Value | Description |
|---|---|
| `chrome` (default) / `edge` / `firefox` / `brave` / `opera` / `vivaldi` / `chromium` | Read the FANBOX login cookie from that browser |
| `auto` | Try every browser in turn |
| `file` | Use the environment variable `FANBOX_SESSID`, or `fanbox_cookie.txt` next to the script |

If the browser can't be read, the script falls back to `FANBOX_SESSID` / `fanbox_cookie.txt`.

**Can't read from Chrome / Edge?** Recent Chromium-based browsers on Windows use stronger cookie encryption, and may lock the cookie file while running. Try:

1. Fully close the browser, then run the script again
2. Log in to FANBOX in Firefox and use `--browser firefox` (most reliable)
3. Use `--browser file`: in DevTools → Application → Cookies → `https://www.fanbox.cc`, copy the value of `FANBOXSESSID` and save it as `fanbox_cookie.txt`

## Output

```
fanbox_u00/
├── index.html                          # List of all posts — open this in your browser
├── _state.json                         # Download record (used to spot new / updated posts)
└── 2026-12-01_1234567_Post title/
    ├── post.html                       # Offline page, laid out like the post on FANBOX
    ├── post.md                         # Post text, images inline in original order
    ├── post.json                       # Raw API data
    ├── 000_cover.jpeg
    ├── 001_xxxxxxxx.png
    └── 002_attachment.zip
```

- Posts you can't access are shown with 🔒 and skipped; if you start supporting that tier, the next run downloads them automatically
- If you stop supporting a creator, files you've already downloaded are not deleted
- If **every** post suddenly shows 🔒, your login has most likely expired. Log in again in your browser

## Offline pages

After every run, `index.html` in each creator's folder is updated. Open it in any browser to browse your backup: a searchable grid of posts (locked posts are shown greyed out and link to FANBOX), and for each post a page with the cover, title, date, plan, tags, text formatting, images, attachments and video embeds, plus newer / older navigation. Pages work offline; only video embeds need internet.

Already downloaded posts with an older version? Run `python fanbox_sync.py u00 --rebuild-pages` (or the GUI's "Rebuild pages" button) to generate pages for them without downloading anything.

## Scheduling

Besides `--watch`, you can let your system's scheduler run it:

**Windows (Task Scheduler):** Create Basic Task → Action "Start a program" → Program `python`, arguments `fanbox_sync.py u00`, "Start in" set to the project folder.

**macOS / Linux (cron):**

```cron
0 * * * * cd /path/to/fanbox-sync && /usr/bin/python3 fanbox_sync.py u00 >> sync.log 2>&1
```

## Security

- The login cookie is equivalent to your logged-in account. It is only sent to `fanbox.cc`
- `.gitignore` already excludes `fanbox_cookie.txt` and downloaded content. Never upload them anywhere
- If you think your cookie has leaked, log out of all devices in your pixiv account settings to invalidate it
- Requests are spaced 1 second apart. Please don't lower this, to avoid putting load on the server

## Disclaimer

This project is not affiliated with pixiv or FANBOX. It uses an unofficial API and may break when the site changes. You are solely responsible for how you use this tool.

## License

[MIT](LICENSE)
