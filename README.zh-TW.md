# fanbox-sync

[English](README.md) | **繁體中文**

自動檢查 [pixivFANBOX](https://www.fanbox.cc/) 創作者的新貼文與更新，並把你**有權限觀看**的內容備份到本地。

- 偵測新貼文，以及舊貼文被作者修改後的更新
- 下載封面、圖片、附件，文章內容存成 Markdown（圖片依原文順序插入）＋原始 JSON
- 直接使用瀏覽器的登入狀態，不用手動複製 cookie、不會把 cookie 寫進檔案
- 產生**離線網頁**：排版跟 FANBOX 上的貼文一樣，還有可搜尋的全部貼文目錄
- 支援多位創作者、定時檢查、中斷後續傳

> ⚠️ 本工具只能下載你的帳號本來就看得到的內容（公開貼文、或你正在贊助的方案）。
> 下載的內容僅供個人備份與觀看，請勿轉載、分享或再散布，並遵守 FANBOX 的使用條款與創作者的規定。

## 安裝

需要 Python 3.8 以上。

```bash
git clone https://github.com/<your-name>/fanbox-sync.git
cd fanbox-sync
pip install -r requirements.txt
```

## 視窗版（GUI）

不想打指令的話，可以用小視窗程式：

- **Windows：** 雙擊 `start_gui.bat`
- **所有系統：** `python fanbox_gui.py`

在視窗裡可以：

- 輸入一位或多位創作者（ID 或網址）
- 選擇下載位置
- 選擇登入來源：Chrome / Edge / Firefox / … 或**手動輸入 `FANBOXSESSID`**（預設隱藏，可勾選「記住」）
- 開啟完整掃描、設定自動檢查間隔、切換繁體中文 / English
- 開始 / 停止、開啟下載資料夾、**瀏覽備份頁面**、重新產生頁面、即時查看執行紀錄

設定會存在 `settings.json`（cookie 不會存進去；只有勾選「記住」時才會存到 `fanbox_cookie.txt`）。

> Linux 若沒有 tkinter，請先安裝：`sudo apt install python3-tk`

## 指令列用法

先在瀏覽器登入 FANBOX，然後：

```bash
# 檢查一次並下載新內容（創作者 ID 就是網址 @ 後面那段）
python fanbox_sync.py u00

# 也可以直接貼網址、或一次指定多位
python fanbox_sync.py https://www.fanbox.cc/@u00 another_creator

# 第一次執行，或想補抓舊貼文的修改
python fanbox_sync.py u00 --full

# 持續執行，每 60 分鐘檢查一次
python fanbox_sync.py u00 --watch 60

# 指定下載位置
python fanbox_sync.py u00 -o D:/fanbox
```

### 參數

| 參數 | 說明 |
|---|---|
| `creators` | 創作者 ID 或網址，可多個。也可用環境變數 `FANBOX_CREATOR=a,b` |
| `-o, --out` | 下載根目錄，每位創作者存在 `<根目錄>/fanbox_<ID>`（預設：腳本所在資料夾） |
| `--full` | 掃描全部貼文。預設遇到整頁都已下載過就停止 |
| `--watch N` | 每 N 分鐘自動檢查一次 |
| `--browser` | 從哪個瀏覽器讀登入狀態，見下方。預設 `chrome`，可用環境變數 `FANBOX_BROWSER` 修改 |
| `--cookie-db` | 指定瀏覽器的 cookie 資料庫路徑（使用非預設的瀏覽器設定檔時） |
| `--lang` | 介面語言：`auto`（跟隨系統，預設）/ `zh`（繁體中文）/ `en`（英文）。也可用環境變數 `FANBOX_LANG` |
| `--rebuild-pages` | 只用已下載的資料重新產生 HTML 頁面（不連線） |
| `--version` | 顯示版本 |

### 登入方式（`--browser`）

| 值 | 說明 |
|---|---|
| `chrome`（預設）/ `edge` / `firefox` / `brave` / `opera` / `vivaldi` / `chromium` | 從該瀏覽器讀取 FANBOX 登入 cookie |
| `auto` | 依序嘗試所有瀏覽器 |
| `file` | 使用環境變數 `FANBOX_SESSID`，或腳本旁邊的 `fanbox_cookie.txt` |

讀不到瀏覽器時，會自動改用 `FANBOX_SESSID` / `fanbox_cookie.txt`。

**Chrome / Edge 讀取失敗？** Windows 上的新版 Chrome 系瀏覽器加強了 cookie 加密，執行中也可能鎖住 cookie 檔案。可以：

1. 完全關閉瀏覽器後再執行
2. 改在 Firefox 登入 FANBOX，使用 `--browser firefox`（最穩定）
3. 使用 `--browser file`：在開發者工具 → Application → Cookies → `https://www.fanbox.cc` 複製 `FANBOXSESSID` 的值，存成 `fanbox_cookie.txt`

## 下載結果

```
fanbox_u00/
├── index.html                          # 全部貼文目錄，用瀏覽器打開這個
├── _state.json                         # 下載紀錄（用來判斷新貼文 / 更新）
└── 2026-12-01_1234567_貼文標題/
    ├── post.html                       # 離線網頁，排版跟 FANBOX 上的貼文一樣
    ├── post.md                         # 文字內容，圖片依原文順序插入
    ├── post.json                       # API 原始資料
    ├── 000_cover.jpeg
    ├── 001_xxxxxxxx.png
    └── 002_附件名稱.zip
```

- 沒有權限的貼文會顯示 🔒 並跳過，之後開始贊助時再執行就會自動補抓
- 取消贊助後，已下載的檔案不會被刪除
- 若某次執行時**所有貼文都變成 🔒**，通常是登入過期，請在瀏覽器重新登入

## 離線網頁

每次執行後，各創作者資料夾裡的 `index.html` 都會更新。用瀏覽器打開就能瀏覽備份：可搜尋的貼文列表（沒權限的貼文會變灰，點了會連到 FANBOX），點進去每篇都有封面、標題、日期、方案、標籤、文字格式、圖片、附件、影片，還有上一篇／下一篇。頁面可以離線看，只有影片需要網路。

之前用舊版下載過的貼文，可以執行 `python fanbox_sync.py u00 --rebuild-pages`（或按視窗版的「重新產生頁面」），不用重新下載就能產生頁面。

## 定時執行

除了 `--watch`，也可以交給系統排程：

**Windows（工作排程器）**：新增基本工作 → 動作「啟動程式」→ 程式填 `python`，引數填 `fanbox_sync.py u00`，開始位置填專案資料夾。

**macOS / Linux（cron）**：

```cron
0 * * * * cd /path/to/fanbox-sync && /usr/bin/python3 fanbox_sync.py u00 >> sync.log 2>&1
```

## 安全性

- 登入 cookie 等同你的帳號登入狀態，只會傳送到 `fanbox.cc`
- `.gitignore` 已排除 `fanbox_cookie.txt` 與下載內容，請勿把它們上傳到任何地方
- 若懷疑 cookie 外洩，到 pixiv 帳號設定登出所有裝置即可使其失效
- 每次 API 請求間隔 1 秒，請勿調低以免對伺服器造成負擔

## 免責聲明

本專案與 pixiv / FANBOX 無任何關聯，使用非公開 API，可能隨網站改版失效。使用本工具所產生的任何後果由使用者自行負責。

## License

[MIT](LICENSE)
