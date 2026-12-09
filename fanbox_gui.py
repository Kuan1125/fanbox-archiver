#!/usr/bin/env python3
"""
fanbox-sync GUI — a small window for fanbox_sync.py
Run:  python fanbox_gui.py   (or double-click start_gui.bat on Windows)
"""

import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText
except ImportError:
    sys.exit("tkinter is not available. On Linux: sudo apt install python3-tk")

import fanbox_sync as core

APP_DIR = Path(__file__).resolve().parent
SETTINGS_FILE = APP_DIR / "settings.json"
COOKIE_FILE = APP_DIR / "fanbox_cookie.txt"

# login sources shown in the dropdown: (value, zh label, en label)
SOURCES = [
    ("chrome", "Chrome", "Chrome"),
    ("edge", "Edge", "Edge"),
    ("firefox", "Firefox（最穩定）", "Firefox (most reliable)"),
    ("brave", "Brave", "Brave"),
    ("opera", "Opera", "Opera"),
    ("vivaldi", "Vivaldi", "Vivaldi"),
    ("chromium", "Chromium", "Chromium"),
    ("auto", "自動（依序嘗試所有瀏覽器）", "Auto (try every browser)"),
    ("manual", "手動輸入 cookie 值", "Enter cookie value manually"),
]
LANG_CHOICES = [("auto", "自動 / Auto"), ("zh", "繁體中文"), ("en", "English")]

UI = {
    "title": {"zh": "FANBOX 同步工具", "en": "FANBOX Sync"},
    "creators": {"zh": "創作者", "en": "Creators"},
    "creators_hint": {"zh": "ID 或網址，多位用空白或逗號分隔（例：u00）",
                      "en": "IDs or URLs, separated by spaces or commas (e.g. u00)"},
    "folder": {"zh": "下載位置", "en": "Download folder"},
    "browse": {"zh": "瀏覽…", "en": "Browse…"},
    "source": {"zh": "登入來源", "en": "Login from"},
    "cookie": {"zh": "FANBOXSESSID", "en": "FANBOXSESSID"},
    "show": {"zh": "顯示", "en": "Show"},
    "remember": {"zh": "記住（存到 fanbox_cookie.txt）", "en": "Remember (save to fanbox_cookie.txt)"},
    "cookie_help": {"zh": "取得方式：在瀏覽器的 FANBOX 頁面按 F12 → Application → Cookies → "
                          "https://www.fanbox.cc → 複製 FANBOXSESSID 的值",
                    "en": "How to get it: on a FANBOX page press F12 → Application → Cookies → "
                          "https://www.fanbox.cc → copy the value of FANBOXSESSID"},
    "browser_help": {"zh": "會讀取你在該瀏覽器的登入狀態，不會存檔。Chrome/Edge 讀不到時，"
                           "請關閉瀏覽器再試，或改用 Firefox / 手動輸入。",
                     "en": "Reads your login from that browser; nothing is saved. If Chrome/Edge "
                           "fails, close the browser and retry, or use Firefox / manual entry."},
    "options": {"zh": "選項", "en": "Options"},
    "full": {"zh": "完整掃描（包含舊貼文的更新）", "en": "Full scan (include edits to older posts)"},
    "watch": {"zh": "自動檢查間隔（分鐘，0 = 只跑一次）", "en": "Auto-check every (minutes, 0 = once)"},
    "language": {"zh": "語言", "en": "Language"},
    "start": {"zh": "▶ 開始", "en": "▶ Start"},
    "stop": {"zh": "■ 停止", "en": "■ Stop"},
    "open": {"zh": "開啟下載資料夾", "en": "Open download folder"},
    "view": {"zh": "瀏覽備份頁面", "en": "View backup pages"},
    "rebuild": {"zh": "重新產生頁面", "en": "Rebuild pages"},
    "no_index": {"zh": "還沒有頁面，請先執行一次「開始」。",
                 "en": "No pages yet — run Start once first."},
    "log": {"zh": "執行紀錄", "en": "Log"},
    "idle": {"zh": "待機中", "en": "Idle"},
    "running": {"zh": "執行中…", "en": "Running…"},
    "waiting": {"zh": "等待下次檢查", "en": "Waiting for next check"},
    "stopping": {"zh": "停止中…（等目前的檔案下載完）", "en": "Stopping… (finishing current file)"},
    "stopped": {"zh": "已停止", "en": "Stopped"},
    "finished": {"zh": "完成", "en": "Finished"},
    "err_creator": {"zh": "請輸入至少一位創作者。", "en": "Please enter at least one creator."},
    "err_cookie": {"zh": "請輸入 FANBOXSESSID，或改選瀏覽器。",
                   "en": "Please enter FANBOXSESSID, or choose a browser."},
    "warn_remember": {"zh": "cookie 會以純文字存在 fanbox_cookie.txt。\n"
                            "它等同你的登入狀態，請勿分享或上傳這個檔案。\n\n要繼續嗎？",
                      "en": "The cookie will be stored as plain text in fanbox_cookie.txt.\n"
                            "It is equivalent to your login — never share or upload that file.\n\n"
                            "Continue?"},
    "forgot": {"zh": "已刪除 fanbox_cookie.txt", "en": "Deleted fanbox_cookie.txt"},
    "using_manual": {"zh": "使用手動輸入的 cookie", "en": "Using manually entered cookie"},
}


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(data: dict) -> None:
    try:
        SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.settings = load_settings()
        self.lang_choice = self.settings.get("lang", "auto")
        core.set_lang(self.lang_choice)

        self.log_queue: "queue.Queue" = queue.Queue()  # log lines + UI events
        self.stop_event = threading.Event()
        self.worker = None
        self.labels = {}  # key -> widget, for retranslation

        core.LOG_HANDLER = self.log_queue.put

        self._build()
        self._load_into_widgets()
        self._retranslate()
        self._on_source_change()
        self.root.after(100, self._drain_log)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ----- helpers -------------------------------------------------------
    def t(self, key: str) -> str:
        return UI[key].get(core.LANG) or UI[key]["en"]

    def _label(self, parent, key, **grid):
        w = ttk.Label(parent)
        w.grid(**grid)
        self.labels[key] = w
        return w

    # ----- layout --------------------------------------------------------
    def _build(self):
        r = self.root
        r.minsize(640, 560)
        r.columnconfigure(0, weight=1)
        r.rowconfigure(1, weight=1)

        top = ttk.Frame(r, padding=12)
        top.grid(row=0, column=0, sticky="nsew")
        top.columnconfigure(1, weight=1)

        # creators
        self._label(top, "creators", row=0, column=0, sticky="w", pady=(0, 2))
        self.creators_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.creators_var).grid(row=0, column=1, columnspan=2,
                                                            sticky="ew", pady=(0, 2))
        self.creators_hint = ttk.Label(top, foreground="gray")
        self.creators_hint.grid(row=1, column=1, columnspan=2, sticky="w", pady=(0, 8))

        # folder
        self._label(top, "folder", row=2, column=0, sticky="w")
        self.folder_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.folder_var).grid(row=2, column=1, sticky="ew")
        self.browse_btn = ttk.Button(top, command=self._browse)
        self.browse_btn.grid(row=2, column=2, padx=(6, 0))

        # login source
        self._label(top, "source", row=3, column=0, sticky="w", pady=(10, 0))
        self.source_var = tk.StringVar()
        self.source_box = ttk.Combobox(top, textvariable=self.source_var, state="readonly")
        self.source_box.grid(row=3, column=1, columnspan=2, sticky="ew", pady=(10, 0))
        self.source_box.bind("<<ComboboxSelected>>", lambda e: self._on_source_change())

        self.source_help = ttk.Label(top, foreground="gray", wraplength=520, justify="left")
        self.source_help.grid(row=4, column=1, columnspan=2, sticky="w", pady=(2, 0))

        # manual cookie frame
        self.cookie_frame = ttk.Frame(top)
        self.cookie_frame.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        self.cookie_frame.columnconfigure(1, weight=1)
        self._label(self.cookie_frame, "cookie", row=0, column=0, sticky="w", padx=(0, 8))
        self.cookie_var = tk.StringVar()
        self.cookie_entry = ttk.Entry(self.cookie_frame, textvariable=self.cookie_var, show="•")
        self.cookie_entry.grid(row=0, column=1, sticky="ew")
        self.show_var = tk.BooleanVar(value=False)
        self.show_chk = ttk.Checkbutton(self.cookie_frame, variable=self.show_var,
                                        command=self._toggle_show)
        self.show_chk.grid(row=0, column=2, padx=(6, 0))
        self.remember_var = tk.BooleanVar(value=False)
        self.remember_chk = ttk.Checkbutton(self.cookie_frame, variable=self.remember_var,
                                            command=self._on_remember)
        self.remember_chk.grid(row=1, column=1, sticky="w", pady=(2, 0))

        # options
        self.opt_frame = ttk.LabelFrame(top, padding=8)
        self.opt_frame.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        self.full_var = tk.BooleanVar(value=False)
        self.full_chk = ttk.Checkbutton(self.opt_frame, variable=self.full_var)
        self.full_chk.grid(row=0, column=0, columnspan=2, sticky="w")
        self._label(self.opt_frame, "watch", row=1, column=0, sticky="w", pady=(6, 0))
        self.watch_var = tk.StringVar(value="0")
        ttk.Spinbox(self.opt_frame, from_=0, to=1440, increment=10, width=6,
                    textvariable=self.watch_var).grid(row=1, column=1, sticky="w",
                                                      padx=(8, 0), pady=(6, 0))
        self._label(self.opt_frame, "language", row=2, column=0, sticky="w", pady=(6, 0))
        self.lang_var = tk.StringVar()
        self.lang_box = ttk.Combobox(self.opt_frame, textvariable=self.lang_var, state="readonly",
                                     values=[lbl for _, lbl in LANG_CHOICES], width=14)
        self.lang_box.grid(row=2, column=1, sticky="w", padx=(8, 0), pady=(6, 0))
        self.lang_box.bind("<<ComboboxSelected>>", lambda e: self._on_lang_change())

        # buttons
        btns = ttk.Frame(top)
        btns.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        self.start_btn = ttk.Button(btns, command=self._start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(btns, command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        self.open_btn = ttk.Button(btns, command=self._open_folder)
        self.open_btn.pack(side="left")
        self.view_btn = ttk.Button(btns, command=self._view_pages)
        self.view_btn.pack(side="left", padx=(6, 0))
        self.rebuild_btn = ttk.Button(btns, command=self._rebuild)
        self.rebuild_btn.pack(side="left", padx=(6, 0))
        self.status = ttk.Label(btns, foreground="gray")
        self.status.pack(side="right")

        # log
        self.log_frame = ttk.LabelFrame(r, padding=6)
        self.log_frame.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
        self.log_frame.columnconfigure(0, weight=1)
        self.log_frame.rowconfigure(0, weight=1)
        self.log_box = ScrolledText(self.log_frame, height=12, state="disabled", wrap="word")
        self.log_box.grid(row=0, column=0, sticky="nsew")

        self.status_key = "idle"

    def _retranslate(self):
        self.root.title(f"{self.t('title')} {core.__version__}")
        for key, w in self.labels.items():
            w.configure(text=self.t(key))
        self.creators_hint.configure(text=self.t("creators_hint"))
        self.browse_btn.configure(text=self.t("browse"))
        self.show_chk.configure(text=self.t("show"))
        self.remember_chk.configure(text=self.t("remember"))
        self.opt_frame.configure(text=self.t("options"))
        self.full_chk.configure(text=self.t("full"))
        self.start_btn.configure(text=self.t("start"))
        self.stop_btn.configure(text=self.t("stop"))
        self.open_btn.configure(text=self.t("open"))
        self.view_btn.configure(text=self.t("view"))
        self.rebuild_btn.configure(text=self.t("rebuild"))
        self.log_frame.configure(text=self.t("log"))
        self.status.configure(text=self.t(self.status_key))

        idx = 1 if core.LANG == "zh" else 2
        current = self._source_value()
        self.source_box.configure(values=[s[idx] for s in SOURCES])
        self._set_source(current)
        self._on_source_change()

    # ----- settings ------------------------------------------------------
    def _load_into_widgets(self):
        s = self.settings
        self.creators_var.set(s.get("creators", ""))
        self.folder_var.set(s.get("folder", str(APP_DIR)))
        self._set_source(s.get("source", "chrome"))
        self.full_var.set(bool(s.get("full", False)))
        self.watch_var.set(str(s.get("watch", 0)))
        self.lang_var.set(dict(LANG_CHOICES).get(self.lang_choice, LANG_CHOICES[0][1]))
        # pre-fill a remembered cookie
        if COOKIE_FILE.exists():
            try:
                self.cookie_var.set(COOKIE_FILE.read_text(encoding="utf-8").strip())
                self.remember_var.set(True)
            except Exception:
                pass

    def _collect_settings(self) -> dict:
        return {
            "creators": self.creators_var.get().strip(),
            "folder": self.folder_var.get().strip(),
            "source": self._source_value(),
            "full": self.full_var.get(),
            "watch": self._watch_minutes(),
            "lang": self.lang_choice,
        }  # never includes the cookie

    def _source_value(self) -> str:
        label = self.source_var.get()
        for value, zh, en in SOURCES:
            if label in (zh, en):
                return value
        return "chrome"

    def _set_source(self, value: str):
        idx = 1 if core.LANG == "zh" else 2
        for s in SOURCES:
            if s[0] == value:
                self.source_var.set(s[idx])
                return
        self.source_var.set(SOURCES[0][idx])

    def _watch_minutes(self) -> float:
        try:
            return max(0.0, float(self.watch_var.get()))
        except ValueError:
            return 0.0

    # ----- events --------------------------------------------------------
    def _browse(self):
        d = filedialog.askdirectory(initialdir=self.folder_var.get() or str(APP_DIR))
        if d:
            self.folder_var.set(d)

    def _on_source_change(self):
        manual = self._source_value() == "manual"
        if manual:
            self.cookie_frame.grid()
            self.source_help.configure(text=self.t("cookie_help"))
        else:
            self.cookie_frame.grid_remove()
            self.source_help.configure(text=self.t("browser_help"))

    def _toggle_show(self):
        self.cookie_entry.configure(show="" if self.show_var.get() else "•")

    def _on_remember(self):
        if self.remember_var.get():
            if not messagebox.askyesno(self.t("title"), self.t("warn_remember")):
                self.remember_var.set(False)
        elif COOKIE_FILE.exists():
            try:
                COOKIE_FILE.unlink()
                core.log(self.t("forgot"))
            except Exception:
                pass

    def _on_lang_change(self):
        label = self.lang_var.get()
        self.lang_choice = next((v for v, lbl in LANG_CHOICES if lbl == label), "auto")
        core.set_lang(self.lang_choice)
        self._retranslate()
        save_settings(self._collect_settings())

    def _open_folder(self):
        folder = Path(self.folder_var.get() or APP_DIR)
        folder.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(folder)])
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        except Exception as e:
            messagebox.showerror(self.t("title"), str(e))

    def _creators(self):
        import re
        return [core.parse_creator(c) for c in re.split(r"[\s,，]+", self.creators_var.get())
                if c.strip()]

    def _view_pages(self):
        import webbrowser
        base = Path(self.folder_var.get().strip() or APP_DIR)
        for c in self._creators():
            index = base / f"fanbox_{c}" / "index.html"
            if index.exists():
                webbrowser.open(index.resolve().as_uri())
                return
        messagebox.showinfo(self.t("title"), self.t("no_index"))

    def _rebuild(self):
        creators = self._creators()
        if not creators:
            messagebox.showwarning(self.t("title"), self.t("err_creator"))
            return
        base = Path(self.folder_var.get().strip() or APP_DIR)

        def work():
            for c in creators:
                d = base / f"fanbox_{c}"
                try:
                    n = core.build_site(d, c)
                    core.log(core.T("rebuilt", c=c, n=n, d=(d / "index.html").resolve()))
                except Exception as e:
                    core.log(core.T("pages_error", err=f"{type(e).__name__}: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _set_status(self, key: str):
        self.status_key = key
        self.status.configure(text=self.t(key))

    # ----- running -------------------------------------------------------
    def _start(self):
        creators = self._creators()
        if not creators:
            messagebox.showwarning(self.t("title"), self.t("err_creator"))
            return
        source = self._source_value()
        manual_cookie = self.cookie_var.get().strip()
        if manual_cookie.startswith("FANBOXSESSID="):
            manual_cookie = manual_cookie.split("=", 1)[1]
        if source == "manual" and not manual_cookie:
            messagebox.showwarning(self.t("title"), self.t("err_cookie"))
            return
        if source == "manual" and self.remember_var.get():
            try:
                COOKIE_FILE.write_text(manual_cookie, encoding="utf-8")
            except Exception as e:
                messagebox.showerror(self.t("title"), str(e))

        save_settings(self._collect_settings())
        base_dir = Path(self.folder_var.get().strip() or APP_DIR)
        self.stop_event.clear()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._set_status("running")
        self.worker = threading.Thread(
            target=self._run,
            args=(creators, base_dir, source, manual_cookie, self.full_var.get(),
                  self._watch_minutes()),
            daemon=True)
        self.worker.start()

    def _run(self, creators, base_dir, source, manual_cookie, full, watch):
        try:
            while not self.stop_event.is_set():
                self.log_queue.put(("status", "running"))
                if source == "manual":
                    core.log(self.t("using_manual"))
                    sessid = manual_cookie
                else:
                    sessid = core.load_cookie(APP_DIR, source)
                if not sessid:
                    core.log(core.T("no_cookie"))
                fb = core.Fanbox(sessid)
                for creator in creators:
                    try:
                        core.sync(fb, creator, base_dir / f"fanbox_{creator}", full, self.stop_event)
                    except core.Stopped:
                        raise
                    except Exception as e:
                        core.log(core.T("error", c=creator, err=f"{type(e).__name__}: {e}"))
                if not watch:
                    break
                core.log(core.T("wait", m=f"{watch:g}"))
                self.log_queue.put(("status", "waiting"))
                if self.stop_event.wait(watch * 60):
                    break
            final = "stopped" if self.stop_event.is_set() else "finished"
        except core.Stopped:
            final = "stopped"
        except Exception as e:
            core.log(f"Error: {e}")
            final = "stopped"
        self.log_queue.put(("done", final))

    def _stop(self):
        self.stop_event.set()
        self.stop_btn.configure(state="disabled")
        self._set_status("stopping")

    def _done(self, status_key: str):
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self._set_status(status_key)

    def _drain_log(self):
        lines = []
        try:
            while True:
                item = self.log_queue.get_nowait()
                if isinstance(item, tuple):  # UI event from the worker thread
                    kind, value = item
                    if kind == "status":
                        self._set_status(value)
                    elif kind == "done":
                        self._done(value)
                else:
                    lines.append(item)
        except queue.Empty:
            pass
        if lines:
            self.log_box.configure(state="normal")
            self.log_box.insert("end", "\n".join(lines) + "\n")
            # keep the log from growing forever
            if int(self.log_box.index("end-1c").split(".")[0]) > 5000:
                self.log_box.delete("1.0", "1000.0")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        self.root.after(200, self._drain_log)

    def _on_close(self):
        save_settings(self._collect_settings())
        self.stop_event.set()
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista" if sys.platform.startswith("win") else "clam")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
