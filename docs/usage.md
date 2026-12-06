# 命令说明

七个命令：`get`（下载）、`verify`（校验）、`list`（看目录）、`mirrors`（测镜像）、
`doctor`（体检）、`attach`（补 git 元数据）、`init`（生成配置）。

所有命令都支持 `--lang zh|en`（默认中文）和 `--help`；`--help-all` 看全部参数。

---

## get —— 下载

```powershell
plaingh get owner/repo                 # 下到 ./<仓库名>
plaingh get owner/repo -o D:\data\x    # 指定目录
plaingh get https://github.com/owner/repo   # 也接受完整链接
plaingh get owner/repo@v1.2.0          # 指定分支/tag/提交
```

### 选文件

| 参数 | 说明 | 例子 |
|---|---|---|
| `--include` | 通配符，**可重复**；不含 `/` 时匹配文件名，含 `/` 时匹配完整路径 | `--include "*.pdf" --include "*.md"` |
| `--exclude` | 同上，用于跳过，可重复 | `--exclude "*.zip" --exclude "*.7z*"` |
| `--min-size` / `--max-size` | 按大小过滤，支持 `10M`、`1.5G`、`500K` | `--max-size 50M` |
| `--limit` | 只处理前 N 个文件（测试用） | `--limit 20` |

### 下载行为

| 参数 | 默认 | 说明 |
|---|---|---|
| `-o, -d, --dest` | `./<仓库名>` | 目标目录 |
| `-j, --threads` | `auto` | 并发数；数字则固定，`auto` 在 8–64 之间自动爬 |
| `--verify` | `size` | 已有文件的判定：`none`（只存在）/`size`（大小一致）/`sha1`（内容一致） |
| `-y, --yes` | 关 | 跳过开始前的确认 |
| `-n, --dry-run` | 关 | 只打印计划 |
| `--retry-failed` | 关 | 只重试 `DEST/.plaingh/failed.txt` 里的文件 |
| `-q, --quiet` | 关 | 不输出进度 |
| `-l, --log FILE` | 无 | 进度同时追加写入文件（5 MiB 轮转） |
| `--order` | `size-asc` | 下载顺序：`size-asc` / `size-desc` / `path` |

### 镜像

| 参数 | 说明 |
|---|---|
| `--mirror NAME=URL` | 添加镜像，可重复；**与内置镜像一起使用**。模板必须含 `{path}` |
| `--no-default-mirrors` | 不使用内置的 5 个镜像，只用 `--mirror` 指定的 |
| `--mirror-strategy` | `failover`（谁快用谁，默认）/ `rotate`（轮流）/ `pin`（只用指定的） |
| `--pin NAME` | 只用这个镜像 |
| `--no-probe` | 跳过探测，直接按配置顺序用（启动更快，但可能踩到死镜像） |
| `--rotate-every BYTES` | 在 `rotate` 策略下，每下这么多字节换一个镜像 |

### 输出

| 参数 | 说明 |
|---|---|
| `--lang zh\|en` | 输出语言（默认中文） |

### 高级

`--token`（或环境变量 `GITHUB_TOKEN`）、`--api-mirror`（API 被墙时指向反代）、
`--cache-dir` / `--no-cache`（目录树缓存，默认 `%TEMP%\plaingh-cache`，24 小时过期）、
`--timeout`、`--retries`、`--chunk-size` / `--chunk-threads`（大文件切块，需镜像支持 Range）、
`--name-policy`（`keep`/`fullwidth`/`skip`/`raise`）、`--control-file`、`--config` / `--no-config`。

### 例子

```powershell
# 只下 PDF，跳过 7z 分卷，10 MB 以上
plaingh get owner/repo --include "*.pdf" --exclude "*.7z*" --min-size 10000000

# 固定 32 并发，静默下载，写日志
plaingh get owner/repo --threads 32 --quiet --log D:\logs\repo.log

# 只用某个镜像，跳过探测
plaingh get owner/repo --mirror gh-proxy.org --pin gh-proxy.org --no-probe

# 上次有 12 个文件失败，只补这些
plaingh get owner/repo --retry-failed
```

---

## verify —— 校验

```powershell
plaingh verify owner/repo -d <目录>                  # 比大小（快）
plaingh verify owner/repo -d <目录> --check sha1     # 比内容（慢，等价 git hash-object）
plaingh verify owner/repo -d <目录> -j 16            # 并行哈希
plaingh verify owner/repo -d <目录> --json           # 机器可读
plaingh verify owner/repo -d <目录> --all            # 校验整个仓库（默认只校验下载时选过的）
```

**只校验你下过的部分**：`plaingh get` 会把本次选择的文件写进 `DEST/.plaingh/selected.txt`，
`verify` 默认只比对这份清单。这样用 `--include` 下了一部分之后，
不会莫名其妙报"几千个文件缺失"。要看整个仓库的完整性，加 `--all`。

输出：

```
只校验上次下载选择过的 10 个文件（--all 校验整个仓库）
已检查 10 个文件：10 个正常（58.8 KiB），0 个有问题，用时 0.0 秒
```

有问题时会逐条列出：

```
  缺失        D 政治经济学/1-50.docx (87.6 KiB)
```

`--json` 输出：

```json
{"checked": 10, "ok": 10, "problems": []}
```

`state` 取值：`missing`（缺失）、`size`（大小不符）、`sha`（内容不符）。

## list —— 看目录（不下载）

```powershell
plaingh list owner/repo                       # 路径 + 大小
plaingh list owner/repo --include "*.md"      # 只看 markdown
plaingh list owner/repo --json                # path/size/sha
```

---

## mirrors —— 测镜像 / 加镜像

```powershell
plaingh mirrors                    # 列出内置镜像
plaingh mirrors owner/repo         # 用真实文件实测每个镜像
plaingh mirrors owner/repo --json  # 机器可读
```

输出：

```
用 A5 张春桥/…报告.pdf（575.2 KiB）探测：

gh-proxy.org       正常           149.4 KB/s  分块=True
gh-proxy.com       正常           122.1 KB/s  分块=True
ghm.078465.xyz     正常           101.1 KB/s  分块=True
direct             不可用           0.0 KB/s  分块=False
jsdelivr           不可用           0.0 KB/s  分块=False HTTP 403

策略=failover 镜像数=5
```

`分块=True` 表示该镜像支持 `Range`，可以用 `--chunk-size` 把一个文件切块并行。

### 怎么加自己的镜像

镜像就是一个 URL 模板，必须含 `{path}`，可选 `{owner}` `{repo}` `{ref}`。

**① 测完顺手存下来（推荐）**

```powershell
plaingh mirrors owner/repo --add "mine=https://你的站点/{owner}/{repo}/{ref}/{path}" --save
```

```
mine               正常            47.7 KB/s  分块=True
策略=failover 镜像数=6
已写入 mine=https://... → D:\plaingh.toml
```

会先用真实文件测速，通过后写进配置文件，以后所有命令自动带上。

**② 永久写进配置文件**

```toml
mirrors = [
  "gh-proxy.org",
  "mine=https://你的站点/https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}",
]
```

**③ 只对这一次命令生效**

```powershell
plaingh get owner/repo --mirror "mine=https://你的站点/{path}"

# 只用自己给的，不用内置的
plaingh get owner/repo --mirror "mine=https://你的站点/{path}" --no-default-mirrors
```

> `--mirror` 是**追加**：内置的 5 个镜像仍然参与调度。
> 只想用自己指定的，加 `--no-default-mirrors`。

### 模板怎么填

| 你手里的站点 | 填这个 |
|---|---|
| `https://gh-proxy.org` | `https://gh-proxy.org/https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}` |
| 自建 Cloudflare Worker | `https://my-worker.workers.dev/https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}` |
| 只代理文件路径的服务 | `https://my.host/{path}` |
| jsDelivr 风格 | `https://cdn.jsdelivr.net/gh/{owner}/{repo}@{ref}/{path}` |

### 常见错误

| 提示 | 原因 |
|---|---|
| `mirror template must contain {path}` | 模板少了 `{path}` |
| `不可用 … HTTP 404` | 模板拼错，站点不认这个路径格式（用浏览器打开那条 URL 看看） |
| 加了镜像速度没变 | `--pin` 指向了别的镜像，或那个镜像本来就慢（看 `plaingh mirrors` 的实测值） |

## doctor —— 体检

```powershell
plaingh doctor                 # 只查本地：Python、git、配置、磁盘
plaingh doctor owner/repo      # 再加上 API 端点与每个镜像的实测
```

每项都会给"下一步"。退出码：`0` 没问题，`1` 有 FAIL 项。

---

## attach —— 补 git 元数据

```powershell
plaingh attach owner/repo -d <目录>
plaingh attach owner/repo -d <目录> --remote https://gh-proxy.org/https://github.com/owner/repo.git
plaingh attach owner/repo -d <目录> --force --yes    # 替换已有的 .git，不确认
```

完成后 `git status` 干净、`git log` 有完整历史。原理与注意事项见 [attach.md](attach.md)。

---

## init —— 生成配置

```powershell
plaingh init                 # 写 ./plaingh.toml
plaingh init D:\cfg\x.toml   # 指定路径
plaingh init --force         # 覆盖
```

优先级：**命令行 > `plaingh.toml` > 内置默认**。配置文件位置：当前目录的 `plaingh.toml`，
或用户目录（Windows `%APPDATA%\plaingh\plaingh.toml`，Linux/macOS `~/.config/plaingh/plaingh.toml`）。

---

## status —— 查看目录里已下了什么

```powershell
plaingh status                      # 当前目录
plaingh status -d D:\Prolet        # 指定目录
plaingh status -d D:\Prolet --json # 机器可读
```

```
  仓库      plainfate/Prolet
  目录      D:\Prolet
  文件      8378 个：已下 8376，缺失 2，大小不符 0
  体积      已下 19.5 GiB，待补 23.4 MiB
  失败      0
  磁盘      19.5 GiB / 8390
  上次运行  2026-12-05 11:20:00
```

**不联网**：有 `manifest.json` 就按它比对，没有就按 `selected.txt` 检查文件在不在。
`体积` 一栏在没有清单时显示 `—`。

---

## resume —— 续传上一次下载

```powershell
plaingh resume                      # 在下载目录里执行
plaingh resume -d D:\Prolet        # 或者指定目录
plaingh resume -d D:\Prolet --json # 只看记录了什么
```

`get` 会把本次的仓库、分支、过滤条件、并发等写进 `DEST/.plaingh/run.json`，
`resume` 读出来原样再跑一次，所以不用重新敲长命令。找不到记录时退出码 2。

---

## sync —— 只下新增/变更的文件

```powershell
plaingh sync owner/repo -d D:\mirror            # 增量更新
plaingh sync owner/repo -d D:\mirror -n         # 只看计划
plaingh sync owner/repo -d D:\mirror --check sha1   # 按内容判断（慢但准）
plaingh sync owner/repo -d D:\mirror --delete   # 同时删除仓库里已没有的文件
```

```
同步 plainfate/plaingh @ main
  新增 26，变更 3，未变 7，仓库已无 0
  需要下载 197.8 KiB
```

默认按**大小**判断是否变化（秒级）；`--check sha1` 会读全部本地文件算哈希。
同步结束后会刷新 `DEST/.plaingh/manifest.json`。

---

## clean —— 清理残留

```powershell
plaingh clean -d D:\Prolet             # 只清 *.part
plaingh clean -d D:\Prolet --state     # 连状态文件一起清
plaingh clean -d D:\Prolet --cache     # 顺便清目录树缓存
plaingh clean -d D:\Prolet -y --json
```

默认会先问一次；`-y` 直接执行。清理前会告诉你将释放多少空间。

---

## repos —— 列出某人的仓库

```powershell
plaingh repos plainfate --limit 10
plaingh repos plainfate --sort pushed --json
```

```
plainfate 有 5 个仓库：
仓库           大小       默认分支  更新于
-------------  ---------  --------  ----------
plaingh           157.0 KiB  main      2026-12-05
Prolet         26.7 GiB   master    2026-11-14
```

下之前先看看有多大，避免一上来就下 26 GiB。

---

## config —— 读写配置

```powershell
plaingh config show                     # 当前生效的设置（含来源）
plaingh config get threads              # 读一个键
plaingh config set threads 16           # 写一个键（没有文件会创建）
plaingh config unset threads            # 删掉，回到默认
plaingh config path                     # 配置文件会在哪
plaingh config show --file D:\my.toml  # 指定文件
```

---

## manifest —— 文件清单

```powershell
plaingh manifest owner/repo -d D:\Prolet          # 写入 DEST/.plaingh/manifest.json
plaingh manifest owner/repo -d D:\Prolet -o m.json  # 写到别处
plaingh manifest owner/repo -d D:\Prolet --check  # 和上次的清单比差异
plaingh manifest owner/repo -d D:\Prolet --json   # 输出整份清单
```

清单含 `path / size / sha1`，可用于核对、审计，或作为 `status` 的比对基准。
`--check` 会列出新增/移除/变更的文件，有差异时退出码为 1。

---

## 退出码

| 码 | 含义 |
|---|---|
| `0` | 成功 |
| `1` | 有文件失败（或校验发现问题、doctor 有 FAIL） |
| `2` | 参数/配置错误，或仓库不存在 |
| `3` | 没有可用镜像 |
| `4` | 磁盘空间不足 |
| `130` | 被 Ctrl+C 中断（`.part` 保留，重跑可续） |

---

## 目录里会多出什么

```
DEST/
├── …                    下载的文件（保持仓库原结构）
└── .plaingh/
    ├── failed.txt       失败清单：路径<TAB>原因
    ├── renamed.txt      被改名的文件对照（Windows）
    ├── selected.txt     本次选择的文件清单（verify 默认按它校验）
    └── control          运行中写命令的小文件
```

`.plaingh/` 会被 `attach` 自动加进 `.git/info/exclude`，不会出现在 `git status` 里。

### 运行中改参数

下载时在另一个窗口写这个文件，2 秒内生效：

```powershell
Set-Content DEST\.plaingh\control "switch gh-proxy.com"   # 换镜像
Set-Content DEST\.plaingh\control "strategy rotate"       # 轮流用
Set-Content DEST\.plaingh\control "threads 16"            # 改并发
Set-Content DEST\.plaingh\control "pause"                 # 暂停
Set-Content DEST\.plaingh\control "resume"                # 继续
```

每行执行一次后文件会被清空，所以不会重复触发。
