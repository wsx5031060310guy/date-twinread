# date-twinread 第一版規格（2026-12-11）

## 一句話

把同一個日期字串交給 Python 和 JavaScript 實際在用的解析器各讀一次，分組列出誰讀成哪個時間、當成哪個時區、誰拒絕，並說明差在哪（例如「時鐘時間一樣、時區不一樣」）。

使用者：日期字串在 Python 和 JS 之間傳來傳去的團隊（API 的 JSON、CSV 匯入、表單、資料庫輸出），以及替他們寫程式的 coding agent。最常見的事故是「只有日期的字串差一天」和「CI 設 UTC 時看不出來」。

## 範圍

**做：**
- 指令 `date-twinread STRING [STRING ...]`，選項：
  - `--file PATH`：每行一個字串，`-` 表示 stdin。只去掉行尾的 `\r\n`，不去其他空白；跳過空行。可以和位置參數一起用（位置參數在前）。
  - `--tz NAME`：IANA 時區名稱。只影響顯示：帶時區的結果另外換算成這個時區顯示。預設不換算。
  - `--libs LIST`：逗號分隔，只跑指定的解析器。
  - `--json`
  - `--install-js`：把 Node 函式庫裝到快取資料夾（見下文）。
- 七個解析器，名稱和順序固定（下文稱「標準順序」）：`fromisoformat`、`dateutil`、`pandas`、`Date`、`dayjs`、`luxon`、`date-fns`。
- 輸出要寫上當次各解析器的版本，因為改版就可能改變讀法。

**不做（第一版）：**
- Temporal（Node 24 還沒有）、moment、Java、Go、資料庫的日期解析。
- 指定格式字串的解析（`strptime`、`dayjs(s, format)`），只比各解析器的預設讀法。
- 只有時間、沒有年份這類不完整字串的可重現性：dateutil 會用「今天」補缺的欄位，結果每天不同。README 要寫明。
- MCP server、自動修正字串。

## 套件

- PyPI 名稱 `date-twinread`；匯入名稱 `date_twinread`；指令 `date-twinread`（`pyproject.toml` 已寫好，不要改相依套件和版本）。
- `src/` 版面，Python `>=3.11`。執行期相依只有 `python-dateutil`、`pandas`，其餘只用標準函式庫（時區用 `zoneinfo`）。
- 用 uv 管理：`uv run pytest` 要能直接跑。`uv.lock` 已產生，相依有變才更新。驗收值是用 `[tool.uv] constraint-dependencies` 釘住的版本實測的。
- 版本號只寫在 `pyproject.toml`（`0.1.0`）。`__version__` 用 `importlib.metadata.version("date-twinread")` 讀。
- 檔案：
  - `src/date_twinread/libs.py`：七個解析器的轉接、可用性和版本偵測、`--install-js`。
  - `src/date_twinread/js_runner.js`：Node 端腳本（以 package data 發布，`pyproject.toml` 已設定）。
  - `src/date_twinread/compare.py`：讀法、分組、差異類型、提示、報告資料結構。
  - `src/date_twinread/cli.py`：argparse、文字與 JSON 輸出、結束碼。
  - `src/date_twinread/__init__.py`
- 已備好的檔案（不要改）：
  - `tests/expected.json`：2026-12-11 實測的 25 個字串、七個解析器的讀法。Python 3.11 和 3.13 結果相同。
  - `tests/package.json`、`tests/package-lock.json`：把測試用的 Node 函式庫固定在 dayjs 1.11.23、luxon 3.7.2、date-fns 4.4.0。用 `npm ci --prefix tests --ignore-scripts` 安裝。
  - `.github/workflows/test.yml`、`.github/workflows/publish.yml`、`LICENSE`、`.gitignore`。

## 讀法

每個解析器對每個字串得出一個**讀法**，三種之一，或拒絕：

| 讀法 | 意思 | `value` |
|---|---|---|
| `fixed` | 一個確定的時間點，和機器時區無關 | 換成 UTC 的時間（不帶時區的 ISO 字串，精確到微秒） |
| `local` | 當成機器所在時區的時間，換一台機器時間點就變 | 時鐘時間 |
| `none` | 結果不帶時區（Python 的 naive datetime） | 時鐘時間 |
| 拒絕 | 丟出例外，或回傳無效值 | 無，附 `error`：訊息第一行，最多 200 字。日期字串不是秘密，可以照印 |

比對精確到微秒。

## 解析器

每個解析器先判斷可不可用：
- 可用：附 `version`。
- `skipped`：附 `reason`。Python 三個中，`fromisoformat` 是標準函式庫一定可用；`dateutil`、`pandas` 是必要相依，只有在 import 失敗時才 skipped。

| 名稱 | 怎麼讀 | 讀法 | 版本 |
|---|---|---|---|
| `fromisoformat` | `datetime.datetime.fromisoformat(s)` | 有 `tzinfo` 是 `fixed`，否則 `none` | `Python 3.13.13`（`platform.python_version()`） |
| `dateutil` | `dateutil.parser.parse(s)`，全部預設參數 | 同上 | `importlib.metadata.version("python-dateutil")` |
| `pandas` | `pandas.to_datetime(s)`，警告全部關掉。`NaT` 算拒絕，訊息 `NaT`。奈秒截斷成微秒（`to_pydatetime(warn=False)`）：實測 `.1234567Z` 會得到 `.123456`，和其他 Python 解析器一致 | 同上 | `importlib.metadata.version("pandas")` |
| `Date` | Node：`new Date(s)`；`getTime()` 是 `NaN` 算拒絕，訊息 `Invalid Date` | 見下方 | `Node 24.23.0`（`process.versions.node`） |
| `dayjs` | Node：`dayjs(s)`，不載入任何外掛；`isValid()` 是 false 算拒絕，訊息 `Invalid Date` | 見下方 | 函式庫的 `package.json` |
| `luxon` | Node：`DateTime.fromISO(s)`；`isValid` 是 false 算拒絕，訊息 `<invalidReason>: <invalidExplanation>` | 見下方 | 同上 |
| `date-fns` | Node：`parseISO(s)`；`getTime()` 是 `NaN` 算拒絕，訊息 `Invalid Date` | 見下方 | 同上 |

### JS 解析器的讀法

JS 的結果一律是時間點，看不出解析器有沒有用到機器時區。所以 Node 端要**在兩個機器時區各跑一次**：環境變數 `TZ=UTC` 和 `TZ=Asia/Kathmandu`（UTC+05:45，沒有夏令時間，不會和整點時差巧合）。

- 兩次都有效、毫秒值相同：`fixed`，`value` 是那個時間點的 UTC 時間。
- 兩次都有效、毫秒值不同：`local`，`value` 是 `TZ=UTC` 那次的時間點換成 UTC 的時鐘時間（在 UTC 機器上，當地時間就是 UTC）。
- 任何一次無效：拒絕，訊息用第一次無效的那次。

實測（`tests/expected.json`）：`new Date('2026-03-08')` 是 `fixed` 2026-03-08 00:00；`dayjs('2026-03-08')` 是 `local` 2026-03-08 00:00；`datetime.fromisoformat('2026-03-08')` 是 `none` 2026-03-08 00:00。

### Node 端

- 每個機器時區開一個 `node js_runner.js` 子行程（不要用 shell），環境變數複製目前的環境再設 `TZ`。從 stdin 傳 JSON：字串清單、要跑的 JS 解析器、搜尋路徑。從 stdout 讀 JSON：每個解析器的版本與路徑（或找不到的原因），以及每個字串的毫秒值或 `error`。
- 找函式庫：`require.resolve(name, {paths: [process.cwd(), 快取資料夾]})`。**目前資料夾優先**，因為使用者專案裡裝的版本才是他們實際在跑的。版本從解析到的檔案往上找，第一個 `name` 等於函式庫名稱的 `package.json`。測試要能把搜尋路徑指到 `tests/`。`Date` 不用找函式庫。
- 找不到 `node`：四個 JS 解析器都 skipped，reason `node not found`。找不到某個函式庫：reason `not installed (run date-twinread --install-js, or run from a project that has it)`。
- 每個子行程逾時 30 秒，任何一個逾時就四個都 skipped，reason `node timed out`。

### `--install-js`

- 快取資料夾：`$XDG_CACHE_HOME/date-twinread/node`，沒設就 `~/.cache/date-twinread/node`。
- 先印出要執行的指令，再執行（不用 shell）：`npm install --prefix <快取資料夾> --ignore-scripts --no-audit --no-fund dayjs@1.11.23 luxon@3.7.2 date-fns@4.4.0`。
- 指令和 npm 的輸出都走 stderr，stdout 只留報告，`--json` 才能直接解析。
- 成功時，沒有給字串就結束碼 0；有給就接著比對。找不到 `npm`、逾時（120 秒）或安裝失敗就結束碼 3。

## 比對

每個字串分開比，只看可用的解析器（skipped 的不算）。

1. **分組**：讀法相同（`zone` 和 `value` 都相同；拒絕的一律算同一種，不管訊息）的解析器分成一組。只有一組就是 `same`，否則是 `differ`。
2. **組的順序**：成員多的在前；一樣多時，比較各組在標準順序裡最前面的成員，較前的排前面。第一組叫 `A`，之後依序是 `B`、`C`……
3. **差異類型**：A 組沒有類型（`null`）。其他組各自跟 A 組比，**依序**檢查以下規則，第一條成立就停。`a` 是 A 組的讀法，`x` 是這組的讀法；「毫秒相同」是兩邊的 `value` 都把微秒捨去到毫秒（`microsecond // 1000 * 1000`）後相同：

| 類型 | 條件 | 說明文字（文字輸出用） |
|---|---|---|
| `rejects` | x 是拒絕 | rejects it |
| `accepts` | a 是拒絕 | accepts it where A rejects |
| `precision` | 兩邊 `zone` 相同，毫秒相同 | same time, but only to the millisecond |
| `zone_assumption` | 兩邊 `zone` 不同，毫秒相同 | same clock time, different time zone |
| `different_time` | 以上都不成立 | reads a different date or time |

4. **提示**：只在 `differ` 時附上，只看字串字面，依下表順序：

| 代碼 | 條件 | 說明文字 |
|---|---|---|
| `date_only` | 整個字串符合 `^\d{4}-\d{2}-\d{2}$` | date only: some parsers read it as UTC midnight, others as local midnight or with no time zone |
| `no_offset` | 含時間（`\d{1,2}:\d{2}`），而且結尾不是 `Z`／`z`、`[+-]\d{2}(:?\d{2})?`、` UTC`、` GMT`（後兩個不分大小寫） | no UTC offset: each parser picks UTC, the machine's time zone, or none |
| `nonexistent_date` | 開頭符合 `^(\d{4})-(\d{2})-(\d{2})`，但這個年月日不存在（月份不在 1～12，或日超過該月天數） | this date does not exist: some parsers roll it over into another date instead of rejecting it |
| `hour_24` | 含 `T24:` 或 ` 24:` | 24:00 is the end of the day in ISO 8601: some parsers read it as the next midnight, others reject it |
| `sub_millisecond` | 符合 `:\d{2}[.,]\d{4,}` | more than 3 fractional digits: JavaScript keeps milliseconds only |
| `slash_date` | 開頭符合 `^\d{1,2}/\d{1,2}/\d{2,4}` | slash dates are ambiguous: month/day in the US, day/month in most other places |

## 結束碼

| 碼 | 意思 |
|---|---|
| 0 | 至少 2 個解析器可用，每個字串都是 `same`（全部拒絕也算一致） |
| 1 | 至少 2 個解析器可用，有字串是 `differ` |
| 2 | 可用的解析器少於 2 個，無法比對 |
| 3 | 參數錯誤：沒有字串（而且沒有 `--install-js`）、`--file` 讀不到、時區不存在、`--libs` 有不認得的名稱、`--install-js` 失敗。argparse 的錯誤也要回 3，不是 2 |

## 輸出

### 文字（預設）

`date-twinread 2026-03-08`（所有解析器都可用時）：

```
date-twinread 0.1.0
read by: fromisoformat (Python 3.13.13), dateutil 4.0.0, pandas 3.1.2, Date (Node 24.23.0), dayjs 1.11.23, luxon 3.7.2, date-fns 4.4.0
skipped: none

DIFF  2026-03-08  3 different readings
  A  fromisoformat, dateutil, pandas
     Sun 2026-03-08 00:00, no time zone
  B  dayjs, luxon, date-fns  -- same clock time, different time zone
     Sun 2026-03-08 00:00, machine local time
  C  Date  -- same clock time, different time zone
     Sun 2026-03-08 00:00 UTC
  note: date only: some parsers read it as UTC midnight, others as local midnight or with no time zone

1 of 1 inputs read differently.
```

加 `--tz America/New_York` 時，第一行變成 `date-twinread 0.1.0  UTC times also shown in America/New_York`，C 組那行變成：

```
     Sun 2026-03-08 00:00 UTC = Sat 2026-03-07 19:00-05:00 America/New_York
```

- 時間格式：`%a %Y-%m-%d %H:%M`；秒或微秒不是 0 時加 `:%S`；微秒不是 0 時再加 `.` 和 6 位數微秒，去掉結尾的 0（`.123`、`.123456`）。
- 讀法的寫法：`fixed` 是 `<時間> UTC`，有 `--tz` 時加 ` = <換成 --tz 的時間><時差 +HH:MM> <--tz 名稱>`；`local` 是 `<時間>, machine local time`；`none` 是 `<時間>, no time zone`。
- 拒絕的組不印讀法，改成每個解析器一行：`     <名稱>: <error>`。
- 全部拒絕的 `same`：`SAME  <字串>` 下一行印 `     rejected by every parser`。其他 `same`：下一行印讀法。
- `skipped:` 那行格式是 `名稱 (reason)`，用逗號分隔；沒有就印 `none`。
- 字串在 `DIFF`／`SAME` 後原樣印出。

### JSON（`--json`）

```json
{
  "tool": "date-twinread", "version": "0.1.0", "tz": null,
  "libraries": [{"name": "fromisoformat", "status": "ok", "version": "Python 3.13.13", "reason": null}],
  "inputs": [{
    "input": "2026-03-08", "status": "differ",
    "notes": [{"code": "date_only", "text": "..."}],
    "groups": [{
      "label": "C", "libraries": ["Date"],
      "kind": "zone_assumption", "kind_text": "same clock time, different time zone",
      "reading": {"zone": "fixed", "value": "2026-03-08T00:00:00+00:00", "in_tz": null},
      "errors": {}
    }]
  }],
  "summary": {"inputs": 1, "differ": 1}
}
```

- `libraries` 照標準順序，`status` 是 `ok` 或 `skipped`。
- `value`：`fixed` 是 UTC 的 ISO 8601（含 `+00:00`）；`local`、`none` 是不帶時區的 ISO 8601。`in_tz`：只有 `fixed` 而且有 `--tz` 時才有值（換成 `--tz` 的 ISO 8601，含時差），否則 `null`。
- 拒絕的組 `reading` 是 `null`，`errors` 是 `{名稱: 訊息}`；其他組 `errors` 是 `{}`。A 組的 `kind`、`kind_text` 是 `null`。

## 測試

- `tests/test_libs.py`：`expected.json` 的每個案例，每個解析器都跑一次，比對 `zone` 和 `value`（解析成 datetime 再比），或「拒絕」。Node 函式庫從 `tests/` 找，找不到 `node` 或函式庫時 skip 並寫原因；**環境變數 `CI` 有設時，skip 改成 fail**（CI 上每個函式庫都裝了，skip 代表搜尋路徑壞了）。
- `tests/test_compare.py`：用合成資料測分組、組的順序、每一種差異類型、每一種提示。
- `tests/test_cli.py`：結束碼 0、1、2、3；`2026-03-08` 的文字輸出（`read by:` 那行除外）逐字比對，有和沒有 `--tz America/New_York` 各一次；JSON 結構；`--file -` 從 stdin 讀；`--libs` 名稱錯誤、時區錯誤、`--file` 不存在都回 3；`--install-js` 失敗時 stdout 是空的。
- CI 和發布的 workflow 已備好（見上），測試要能在那個環境全部通過、沒有 skip。

## Agent skill

`skills/date-twinread/SKILL.md`（英文），frontmatter 有 `name` 和 `description`。內容：
- 什麼時候用：日期字串在 Python 和 JS 之間傳遞（API 的 JSON、CSV 匯入、表單、資料庫的文字輸出）；只有日期的字串；沒有時差的時間；使用者輸入的日期；帶微秒的時間戳要給 JS 用；「在我的機器上是對的，使用者那邊差一天」。
- 怎麼跑：`uvx date-twinread '<string>' --tz <使用者的時區>`，要比 JS 解析器先跑一次 `uvx date-twinread --install-js`，或在已經裝了那些函式庫的專案資料夾裡執行。多個字串用 `--file`。
- 怎麼讀結果和結束碼。
- 修正原則：時間點一律帶時差送（`Z` 或 `+08:00`）；只有日期的值就當日期處理，兩端都不要經過 `new Date()`；兩端都拒絕不存在的日期；不要依賴機器時區；要給 JS 用的時間最多 3 位小數。

## README

英文。開頭一句話說明，接著用實際執行的輸出示範 `2026-03-08 --tz America/New_York`、`2026-02-30`、`2026-067` 三個例子（**輸出要貼實際跑出來的，不可以手寫**），再寫安裝、選項、結束碼、`--install-js`、`Date` 和 JS 讀法怎麼判斷（兩個機器時區各跑一次）、不支援的東西和原因、版本會影響結果。
