# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and this project adheres to [Semantic Versioning](https://semver.org/).

## [2.0.0] — 2026-12-06

### Changed
- **项目改名为 `plaingh`**：Python 包、命令、PyPI 发行名统一为 `plaingh`
  （之前包名 `ghdl`、发行名 `ghdl-mirror`）。`ghdl` 与一个知名的 VHDL 仿真器重名，
  搜索和安装都会撞车，改名后不再有这个问题。
  本文档历史条目中的命令名已一并替换为 `plaingh`。
- **许可证改回 Apache-2.0**：`LICENSE` 为 Apache 2.0 全文，`NOTICE` 为对应声明，
  `pyproject.toml` 用 `license = "Apache-2.0"` 并恢复 OSI classifier。
  AIDL-1.0 在 1.6.x 期间试用过，因不是 OSI/SPDX 收录许可、企业合规与发行版打包会受阻，
  现回退到业界最通用的选择。

## [1.6.2] — 2026-12-05

### Changed
- 同步 AIDL-1.0 的修订版：`LICENSE` 增补 `1.9`（substantial part 改为"数量或质量上
  构成实质部分"）与 `1.10`（source form 的定义），并重写了序言中关于 4.6 与专利条款的说明。
- README 的 License 段落改用与 `LICENSE` 附录 A 精确一致的措辞
  （"make available the source of the version you received"、
  "Do not knowingly present…, in whole or in substantial part…"），中文摘要同步。
- `pyproject.toml` 显式声明 `license-files = ["LICENSE", "NOTICE"]`：
  之前只有 `LICENSE` 进了元数据，`NOTICE` 虽在包里却没被声明。

## [1.6.1] — 2026-12-05

### Changed
- `pyproject.toml` 改用 PEP 639 的许可证表达式：`license = "LicenseRef-AIDL-1.0"`。
  构建出的元数据现在是 `License-Expression: LicenseRef-AIDL-1.0` +
  `License-File: LICENSE; NOTICE`，比之前的自由文本更准确（工具的许可识别有了依据）。
- README 的 License 段补三行中文摘要（可为 / 须为 / 不可为），中文读者不用读全文。

### Note
- 打包验证：`python -m build` 与 `twine check` **均无任何警告**，
  sdist 与 wheel 都 PASSED；wheel 里自动带上 `dist-info/licenses/LICENSE` 与 `NOTICE`，
  正好满足许可 4.1「分发时须附完整许可副本与来源声明」。
- wheel 装到干净目录后可正常运行（`plaingh --version`、`plaingh doctor`）。

## [1.6.0] — 2026-12-05

### Changed
- **许可证改为 AIDL-1.0**（AI-Assisted Development License 1.0）：
  任何人都可以免费使用、修改、商业化、用于训练模型，无需申请；
  再分发需保留 `NOTICE` 中的来源声明；以非源码形式分发时需同时提供源码；
  不得声称本项目是独立创作。`LICENSE`、`NOTICE`、`README`、`CONTRIBUTING`、
  `pyproject.toml` 已同步。

## [1.5.2] — 2026-12-05

修 1.5.1 在 Python 3.10 上的回归（CI 三个平台的 py3.10 全红）。

### Fixed
- 3.10 没有 `tomllib`，配置走回退解析器；而 1.5.1 让写出端开始转义 `\` `"`，
  回退解析器却不认识转义，导致写出的文件在 3.10 上读回来是错的。
  现在 `_parse_value` / `_strip_comment` / `_split_list` 都按 TOML 基本字符串处理转义
  （`\"` `\\` `\n` `\r` `\t`），含 `#`、`=`、引号、反斜杠的值都能原样读回。

### Note
- 新增用例：把 `dump()` 的产物交给 `_mini_toml` 解析，确保两条解析路径一致
  （这条用例在任何 Python 版本上都会跑，因此 3.10 的问题不必等到 CI 才发现）。
- 测试 131 → 132。

## [1.5.1] — 2026-12-05

一次针对性的 bug 排查，修了 3 个真问题。

### Fixed
- **分块下载失败会抛 `FileNotFoundError`**：某个分块彻底失败后，拼装阶段去读不存在的
  `.partN`，异常类型既不是 `FetchError`（下载器不会切镜像），信息也毫无意义
  （`No such file or directory`）。现在先检查分块结果，失败时清理临时文件并抛
  `FetchError`，提示 `chunk failed: …`。
- **分块临时文件泄漏**：失败的 `.partN` 会永久留在下载目录里，`plaingh clean` 也清不掉
  （它只匹配 `.part`）。现在失败即清理，`clean` 同时匹配 `.part` 与 `.partN`。
- **`plaingh config` 写出的 TOML 不转义反斜杠**：镜像模板里带 `\` 时，写出的文件
  无法再被解析（`Unescaped '\' in a string`）。现在统一转义 `\` `"` `\n` `\r` `\t`。
- **`plaingh sync --delete` 的统计与实际不符**：JSON 里 `removed` 报告的是"候选数"，
  即使没删也照样显示；而且在 `--json` 下还会去读 stdin 等待确认，非交互时静默跳过。
  现在删除先执行、统计按实际结果输出，`--json` 没有 `--yes` 时绝不删文件。

### Note
- 测试 126 → 131（新增 `tests/test_fetch.py` 分块与失败清理用例、TOML 写回用例）。
- 顺带核对：CLI 边界用例 30 项（参数错误、空目录、坏配置、不存在的仓库等）全部符合预期。

## [1.5.0] — 2026-12-05

### Changed
- **自定义镜像与内置镜像共存**：`--mirror` / 配置里的 `mirrors` 现在是**追加**，
  内置的 5 个照样参与调度。想只用自己指定的，加 `--no-default-mirrors`
  （配置文件里是 `disable_defaults = true`）。
  1.4.x 的行为是"用了 `--mirror` 就顶掉内置"，那是个设计失误。

### Added
- **Git LFS 指针检测**：下载完成后检查 ≤1 KiB 的文件头，识别
  `version https://git-lfs…`，把清单写进 `DEST/.plaingh/lfs.txt` 并在结尾提示；
  `plaingh status` 增加"LFS 指针"一行。之前这类文件会被当成正常内容（大小确实对得上）。
- **CI 增加真实下载冒烟测试**：每次 push 都在 GitHub 的机器上下一次
  `octocat/Hello-World`（`--pin direct`，不依赖第三方反代），再跑 `verify` 与 `status`。
- `plaingh doctor`：内置镜像有 3 个以上不可用时，提示用 `--add … --save` 补充。
- PyPI 发行名改为 **`plaingh`**（`plaingh` 已被 VHDL 仿真器占用），命令仍是 `plaingh`；
  `pyproject.toml` 增加 Homepage / Issues / Changelog 链接。

### Note
- 测试 118 → 126（新增镜像共存与 LFS 检测用例）。

## [1.4.2] — 2026-12-05

### Added
- **`plaingh mirrors --add NAME=URL --save`**：追加一个镜像、当场用真实文件测速，
  通过后写进 `plaingh.toml`。之前要加镜像只能手改配置文件或整段替换内置列表。
- `--add` 是**追加**（内置镜像仍然有效），而 `--mirror` 是**替换**，
  帮助文本里写清了这个区别。

### Fixed
- 配置文件不是 UTF-8 时直接报 `invalid TOML`。现在读文件先按 UTF-8（容忍 BOM），
  失败再按 GBK 重试——覆盖 PowerShell 的 `Out-File -Encoding utf8`（带 BOM）、
  `Out-File`/`>`（UTF-16LE）以及记事本"ANSI"另存（中文系统为 GBK）这几种情况。
- `plaingh config set mirrors ...` 与 `add_mirror_spec` 在目标文件不存在时抛错；
  现在会新建文件。
- 写入前校验每个镜像模板，`--save` 不会把 `{path}` 缺失的错误模板存进配置。

### Note
- 测试 110 → 116（新增 BOM/GBK 读取与 `add_mirror_spec` 用例）。

## [1.4.1] — 2026-12-05

### Documentation
- `docs/getting-started.md` 重写为**保姆级完整教程**（23 节）：从装 Python 开始，
  14 个子命令逐个演示，每步都给出"应该看到什么"，并附报错对照表、参数速查、
  一天的真实用法和验收清单。
- README 的命令一览与文档索引同步更新；示例输出改为实际运行结果。

### Fixed
- `plaingh config set` 生成的 `plaingh.toml` 头部注释含全角破折号，
  在非 UTF-8 编辑器里会显示成乱码；改为 ASCII 连字符。

## [1.4.0] — 2026-12-05

新增 7 个子命令，覆盖"下完之后"的日常操作。

### Added
- **`plaingh status`**：查看目录里已下多少、还差多少、失败几个；不联网
  （有 `manifest.json` 按它比对，否则按 `selected.txt` 检查存在性）。
- **`plaingh resume`**：读取 `DEST/.plaingh/run.json` 原样续传，不用重敲参数。
  `get` 现在会在开始前写这份记录。
- **`plaingh sync`**：增量更新，只下新增/变更的文件；默认按大小判断，
  `--check sha1` 按内容判断；`--delete` 删除仓库里已不存在的本地文件；
  `-n` 只看计划；结束后刷新 manifest。
- **`plaingh clean`**：清理 `*.part` 残留，`--state` 连状态文件、`--cache` 连目录树缓存。
- **`plaingh repos OWNER`**：列出用户/组织的仓库（名称、大小、默认分支、更新时间），
  支持 `--sort`、`--limit`、`--json`。
- **`plaingh config`**：`show / get / set / unset / path`，直接编辑 `plaingh.toml`，
  写入前会校验键名与取值。
- **`plaingh manifest`**：生成 `DEST/.plaingh/manifest.json`（path/size/sha1），
  `--check` 比对新增/移除/变更，`-o` 写到别处。
- 上述命令都支持 `--json`。

### Changed
- `get` 的下载流程抽成公共函数，`sync` 与 `resume` 复用同一套镜像探测与统计。
- `plaingh --help` 增加"命令一览"，README 同步。

### Note
- 测试 90 → 110（新增 `tests/test_state.py` 与 10 个离线命令用例）。

## [1.3.0] — 2026-12-05

命令行体验优化，向后兼容（旧写法仍然可用）。

### Added
- **短选项**：`-j`（并发）、`-y`（跳过确认）、`-n`（只看计划）、`-q`（静默）、
  `-l`（日志文件）、`-T`（token）、`-d`（get 的目标目录，与 `-o` 等价）。
- **`--include` / `--exclude` 可重复**：`--include '*.pdf' --include '*.md'`，
  原来的逗号写法继续有效。
- **人类可读的大小**：`--min-size 1M`、`--max-size 50M`、`--chunk-size 8M`、
  `--rotate-every 200M`，也接受 `1.5G`、`500K`、`2GiB`。
- **`verify --check size|sha1`**（`--mode` 亦可），取代含义含糊的 `--verify`；
  旧写法仍被接受但不显示在帮助里。
- **`verify` 默认只校验下载时选过的文件**（读 `DEST/.plaingh/selected.txt`），
  新增 `--all` 校验整个仓库。这样部分下载后不会再报一堆"缺失"。
- **`doctor --json`**：机器可读的体检结果。
- **每个子命令都支持 `--version`**（之前只有 `plaingh --version`）。
- `get` / `verify` 的 `--help` 末尾增加可直接复制的示例。

### Changed
- `--token` 与 `--api-mirror` 从"高级参数"移到常规帮助里（国内用户几乎一定会用到）。
- `--help` 的示例使用 RawDescriptionHelpFormatter，分行显示而不是挤成一段。

### Note
- 测试 75 → 90（新增 15 个参数解析用例）。

## [1.2.3] — 2026-12-05

### Removed
- **全屏界面（TUI）整体移除**：`plaingh/tui/`、`plaingh/job.py`、`tests/test_tui.py`、
  `tests/test_render.py`、`docs/tui.md`、`docs/tui-design.md` 全部删除。
  在 Windows 上键盘响应不可靠（下载结束后按键被吞、`esc` 误取消），
  维护成本高于收益，交互改为**逐行进度**这一条路径，跨平台行为完全一致。
- 相关参数与配置项一并删除：`--tui`、`--no-tui`、`--tui-exit-after`、`tui = true`。
- 为 TUI 服务的内部结构（逐文件状态表、单文件重试、`Job` 快照）同时清理。

### Changed
- 下载开始前的那行提示改为"Ctrl+C 可中断，重跑会续传"，不再提按键。
- 运行中调整参数仍可用 `DEST/.plaingh/control`：`threads N`、`switch NAME`、
  `strategy rotate`、`pause`、`resume`。

### Note
- 测试数量从 127 降到 75（删除 52 个界面相关用例）。

## [1.2.2] — 2026-12-05

修 CI 上暴露的两个跨平台问题（本地跑不出来，因为本地只有 Python 3.14 + 中文控制台）。

### Fixed
- **Python 3.10 无法读取配置文件**：3.10 没有 `tomllib`，回退解析器不支持
  **跨行数组**，而 `plaingh init` 生成的模板正是跨行写法。现在回退解析器会合并续行，
  并正确处理行内注释与含 `#` 的字符串。
- **Windows 上输出中文崩溃**：输出被重定向时 Windows 用本地编码（cp1252/GBK），
  打印中文帮助会抛 `UnicodeEncodeError` 并以退出码 1 结束。现在启动时把
  stdout/stderr 重设为 UTF-8（`errors="replace"`），非 UTF-8 控制台不再中断。

- **TUI 键盘大量失灵**：下载结束后（小仓库几秒就结束）界面进入"等待退出"分支，
  该分支只认 `q`/`enter`/`esc`/`?`，于是 `s`（镜像）、`t`（语言）、`f`（文件）、
  `l`（日志）全部无反应。现在按键分层处理：全局键在任何页面、任何状态下都生效。
- **`esc` 在主面板会取消下载**：误按即中断。现在 `esc` 只做"返回上一级"，永不取消。
- 文件列表/日志/详情页里 `d`、`t`、`?`、`+`/`-` 无法使用（被页面分支拦截）——已修。
- 完成后按 `p` 会提示"已暂停"但实际没暂停——现在会说明"当前没有在下载"。
- 完成后按 `r` 重试失败项，界面不再刷新——现在会继续显示进度。
- 状态提示永久停留——现在 6 秒后自动消失。
- 按键响应有最多 0.5 秒延迟——现在主循环每 30 ms 探测一次键盘。
- 批量重试不会重置文件状态，列表仍显示"失败"——已修。

### Added
- `tests/test_cli.py`：7 个端到端用例（子进程），覆盖 `--version`、裸跑、`--help`、
  `--help-all`、**cp1252 控制台下输出中文**、`--lang en`、`init` 生成的配置能被读回。
- `tests/test_tui.py` 增加 11 个按键路由回归用例（完成后的导航、`esc` 安全性、
  跨页面全局键、`p` 在结束时的行为等），总计 127 个测试。

## [1.2.1] — 2026-12-05

### Fixed
- 仓库文件夹与包同名时（例如克隆到 `D:\t3\plaingh` 并在 `D:\t3` 里运行），
  Python 会把仓库根目录当成命名空间包，导致
  `ImportError: cannot import name '__version__' from 'plaingh'`。
  版本号现在放在 `plaingh/_version.py`，不再依赖 `__init__.py` 被执行。
- `python -m plaingh` 无法导入时不再抛裸 traceback，而是给出中文提示和两种解决办法。

## [1.2.0] — 2026-12-04

首个公开版本：并行下载、断点续传、全屏界面、git 元数据挂载、Apache-2.0 发布工程。

### Added

**下载**
- `plaingh get` 在开始前显示文件数/总量/目标目录/剩余空间，空间不足直接拒绝（`--yes` 跳过确认）。
- 默认目标目录改为 `./<仓库名>`，不再往当前目录倾倒。
- `--retry-failed` 只重试 `DEST/.plaingh/failed.txt` 里记录的文件。
- 结束时打印人类可读的总结与最终位置。
- `--name-policy keep`（POSIX 上保持文件名原样）。

**镜像**
- 镜像探测改为并行，逐行输出结果；6 秒快速探测，全挂才用 12 秒重试
  （40 文件的实测从 75 秒降到 23 秒）。
- `--mirror` / `--mirror-strategy` / `--pin` 重新出现在 `plaingh get --help` 里
  （此前被误标为"高级"而隐藏，看起来像不支持加镜像）。
- 运行中可改参数：控制文件支持 `switch` / `strategy` / `threads` / `pause` / `resume`。

**全屏界面（TUI）**
- 主面板：总进度、速率曲线、镜像表、事件流。
- 文件列表（`f`）：虚拟滚动、`/` 搜索、`F`/`D`/`A` 过滤、`o` 排序、`enter` 详情、`r` 单文件重试。
- 日志页（`l`）：2000 行缓冲，支持翻页与跳转。
- 镜像选择器（`s`）：列表选择，`a` 可现场新增镜像（输入 `名字=模板` 后立即实测）。
- `+` / `-` 实时增减并发，`0` 回到 8；线程池固定 64，只调活跃数。
- 窗口缩放自动重排；`--tui-exit-after SECONDS` 完成后自动离开。
- 中英文切换并记住选择（`state.json`）；`--lang` / `PLAINGH_LANG` 控制默认语言。
- `Job` 控制层（`plaingh/job.py`）：暂停 / 继续 / 取消 / 重试 / 切镜像 + 线程安全快照。
- 事件回调 `Downloader(on_event=...)`：`file_done` / `file_failed` / `done`。

**git 元数据**
- `plaingh attach`：用 `--filter=blob:none` 只拉元数据，再 `read-tree` + `update-index --refresh`
  把已有文件接回索引，**不重写文件、不重下内容**；支持 `--remote`、`--force`、`--yes`。

**工具与发布**
- `plaingh doctor`：检查 Python、git、配置、磁盘、API 端点与每个镜像，每项带"下一步"。
- `plaingh verify --json`：机器可读结果。
- `plaingh --help-all`：显示高级参数；`plaingh` 裸跑打印三步上手。
- 每轮结束打印镜像用量表。
- Apache-2.0 `LICENSE` + `NOTICE`、`.gitignore`、`CONTRIBUTING.md`、
  GitHub Actions CI（3 系统 × 4 个 Python 版本 + ruff + build）。

### Changed

- **默认中文**：命令行提示、`--help`、进度、错误和全屏界面都是中文；
  英文通过 `--lang en` 或 `PLAINGH_LANG=en` 开启，参数名保持英文。
- 树缓存 24 小时后过期，不再无限增长。
- `--log` 达到 5 MiB 自动轮转。
- `attach` 会先打印"要哈希 N 个文件"，不再静默几分钟。
- 错误信息统一带一行"下一步做什么"。

### Fixed

- `name_policy` 在所有平台都默认 `fullwidth`，把 POSIX 上完全合法的文件名也改掉了；
  现在按平台区分（Windows 改写，其他保持原样）。
- `verify` 忽略 `--limit`，且单线程哈希；现在支持 `--limit` 与 `--threads` 线程池。
- 进度输出往管道/CI 日志里写 `\r`；非 TTY 现在每 10 秒一行。
- 续传已完成目录时速率虚高：跳过的字节不再计入"已传输"。
- 工具文件（失败清单、改名对照、控制文件）污染下载目录；现在统一放在 `DEST/.plaingh/`。
- 被墙的 API 端点要等 60 秒才回落；现在多端点竞速，8 秒预算。
- 取消下载没有中断 socket；现在按块检查并立即断开。
- `attach` 的元数据克隆跨盘移动 `.git` 会失败（git 对象只读）；临时目录现在放在目标盘。
- 含 Windows 非法文件名的仓库完全无法 `attach`（`invalid path`）；现在设置 `core.protectNTFS=false`。
- TUI 底栏最后一个按键提示被截断；改为按宽度自动取舍。
- 未指定 `--log` 时日志页是空的；内存环形缓冲现在始终记录。
- `--threads N` 无法在运行时调大（线程池只开了 N 条）；现在固定 64 条、只调活跃数。
- `requeue_failed` 是 O(n²)；改为集合查找。
- `--rotate-every` 在 `failover` 策略下也会乱转；现在只在 `rotate` 下生效。
- `--retry-failed` 读取失败清单时不认 UTF-8 BOM。
- 40 列终端下帮助文字被截断；现在按显示宽度换行。

## [1.1.0] — 2026-12-03

### Added
- Mirror specs: built-in names, `NAME=URL` templates, bare templates.
- `--mirror-strategy failover|rotate|pin`, `--pin`, `--rotate-every`.
- Live mirror switching through `DEST/.plaingh/control`
  (`switch NAME`, `strategy NAME`).
- `plaingh.toml` configuration file, `plaingh init`, `--config` / `--no-config`.
- Mirror probing with a representative sample, Range detection, per-mirror
  health scoring and automatic disabling after repeated failures.
- Chunked downloads for Range-capable mirrors (`--chunk-size`).
- `verify --verify sha1` using git's blob object format.

## [1.0.0] — 2026-12-03

### Added
- `plaingh get|list|verify|mirrors`: parallel, resumable download of a GitHub
  repository tree through throttled mirrors.
- Adaptive concurrency (`--threads auto`), atomic `.part` → rename writes,
  size/sha1 resume checks, Windows-safe names, long-path support.
