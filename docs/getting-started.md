# plaingh 保姆级完整教程

> 这份文档假设你：**没装过 Python、没开过命令行、不知道什么是"镜像"**。
> 每一步都告诉你"该看到什么"，看到了就往下走。
>
> 全部命令在 **Windows PowerShell** 里演示；macOS / Linux 的差别只有安装那一步，
> 第 1 节末尾单独说明。
>
> 对应版本：**plaingh 1.4.1**

---

## 目录

- [0. 这东西是干什么的](#0-这东西是干什么的)
- [1. 装 Python](#1-装-python)
- [2. 把 plaingh 放到电脑上](#2-把-plaingh-放到电脑上)
- [3. 装成命令并验证](#3-装成命令并验证)
- [4. 第一步：体检](#4-第一步体检)
- [5. 下载第一个仓库（练手）](#5-下载第一个仓库练手)
- [6. 下载大仓库](#6-下载大仓库)
- [7. 看懂下载时的输出](#7-看懂下载时的输出)
- [8. 下载中想改参数](#8-下载中想改参数)
- [9. 中断了怎么继续](#9-中断了怎么继续)
- [10. 随时查看下到哪了](#10-随时查看下到哪了)
- [11. 检查文件对不对](#11-检查文件对不对)
- [12. 定期更新（增量同步）](#12-定期更新增量同步)
- [13. 生成文件清单](#13-生成文件清单)
- [14. 清理垃圾](#14-清理垃圾)
- [15. 镜像：为什么需要、怎么选、怎么加](#15-镜像为什么需要怎么选怎么加)
- [16. 配置文件](#16-配置文件)
- [17. 找仓库、看目录、只看计划](#17-找仓库看目录只看计划)
- [18. 想改完推回 GitHub](#18-想改完推回-github)
- [19. 常用参数速查](#19-常用参数速查)
- [20. 报错对照表](#20-报错对照表)
- [21. 名词解释](#21-名词解释)
- [22. 一天的真实用法](#22-一天的真实用法)
- [23. 验收清单](#23-验收清单)

---

## 0. 这东西是干什么的

**一句话**：把 GitHub 上的一个仓库，完整地下到你电脑里。

听起来很简单，但国内下大仓库经常卡住，原因是：

| 情况 | 后果 |
|---|---|
| GitHub 直连不稳定 | `git clone` 卡在 0%，等半天没反应 |
| 用公益反代（gh-proxy 之类） | 能连上，但**每条连接被限速到 0.1 MB/s** |
| 仓库很大（比如 19 GB） | 单线程要下 50 小时 |

`plaingh` 的办法是：**把一个仓库拆成几千个文件，同时开几十条连接去下**。
同样的 19 GB，实测 42 分钟下完，而且断了能续、下完能校验。

**它不做的事**（很重要）：

- 不是 `git clone`，默认**不包含 `.git` 历史**（想要历史见第 18 节）
- 不会修改 GitHub 上的任何东西
- 不会自动解压压缩包

---

## 1. 装 Python

### Windows

1. 浏览器打开 <https://www.python.org/downloads/>
2. 点黄色大按钮 **Download Python 3.x.x**
3. 双击下载好的安装包
4. ⚠️ **最关键的一步**：安装窗口最下面有个勾选框
   **`Add python.exe to PATH`** —— **一定要勾上**，然后点 `Install Now`
5. 装完点 `Close`

**验证**：按 `Win + R`，输入 `powershell`，回车。在黑窗口里输入：

```powershell
python --version
```

✅ 看到 `Python 3.12.4` 这类输出 → 成功，继续。
❌ 看到 `无法将"python"项识别为 cmdlet...` → 回到第 4 步重装，记得勾 PATH；
或者**关掉窗口重开**（PATH 要新窗口才生效）。

### macOS / Linux

```bash
# macOS（有 Homebrew 的话）
brew install python

# Ubuntu / Debian
sudo apt install python3 python3-pip

# 验证
python3 --version
```

> macOS / Linux 上把后文所有 `python` 换成 `python3` 即可。

---

## 2. 把 plaingh 放到电脑上

**方法 A（推荐，电脑上已装 git）**

```powershell
cd D:\
git clone https://github.com/plainfate/plaingh.git
```

✅ 出现 `Cloning into 'plaingh'...` 然后结束，`D:\plaingh` 里有 `README.md`、`plaingh` 文件夹等。

**方法 B（没有 git，用浏览器）**

1. 打开 <https://github.com/plainfate/plaingh>
2. 绿色按钮 **Code** → **Download ZIP**
3. 右键压缩包 → **全部解压缩** → 解压到 `D:\`，得到 `D:\plaingh-main`
4. 把文件夹改名为 `plaingh`

> 不确定有没有 git？敲 `git --version`。有版本号就用方法 A，报"无法识别"就用方法 B。

---

## 3. 装成命令并验证

```powershell
cd D:\plaingh
python -m pip install -e .
```

✅ 最后几行是 `Successfully installed plaingh-1.4.0`

**验证**：

```powershell
plaingh --version
```

✅ `plaingh 1.4.0`

❌ `plaingh : 无法将"plaingh"项识别为...` → 两种办法：
- 用 `python -m plaingh` 代替所有 `plaingh`（完全等价）
- 或把 Python 的 Scripts 目录加进 PATH（`python -m site --user-base` 能看到位置）

**顺便看看它会什么**：直接敲 `plaingh`（不带任何参数）：

```
plaingh 1.4.0 —— 面向限速镜像的 GitHub 仓库并行下载器

  三步上手：

    1.  plaingh doctor                       检查网络、镜像和磁盘
    2.  plaingh get owner/repo               下载到 ./<仓库名>
    3.  plaingh verify owner/repo -d <目录>   逐文件校验
```

---

## 4. 第一步：体检

```powershell
plaingh doctor
```

输出（不指定仓库时只查本地）：

```
正常   Python 3.14.6
正常   git：D:\git\Git\cmd\git.EXE
注意   配置：未找到（可选）
     下一步：可选 —— `plaingh init` 会生成模板
正常   磁盘：470.6 GiB 可用（D:\pdf\plaingh）

（未指定仓库 —— 跳过 API 与镜像检查）
     提示：plaingh doctor owner/repo

0 个问题
```

**怎么读**：

| 标签 | 意思 |
|---|---|
| `正常` | 没问题 |
| `注意` | 不影响使用（比如没配置文件） |
| `失败` | 有问题，下面一行会写"下一步" |

只要最后是 **`0 个问题`**，就能继续。

想连网络一起检查（会多花 10 秒左右）：

```powershell
plaingh doctor plainfate/Prolet
```

它会额外检查 3 个 API 端点和 5 个镜像，每个都给出实测速度。

---

## 5. 下载第一个仓库（练手）

先拿一个只有 1 个文件的小仓库，确认流程能跑通：

```powershell
cd D:\
plaingh get octocat/Hello-World -o D:\test-hw -y
```

✅ 完整输出：

```
正在获取文件列表（约需几秒）…
Hello-World@master  1 个文件，13 B  （策略=failover 镜像数=5）

  目标目录  D:\test-hw
  文件数    1
  总大小    13 B
  剩余空间  470.7 GiB
正在并行探测 5 个镜像…
  gh-proxy.org        149.3 KB/s
  gh-proxy.com        122.1 KB/s
  ...
开始下载…（Ctrl+C 可中断，重跑同一条命令会续传）
[100.0%] 13 B/13 B    0.00 MB/s  剩余 0s      1/1 文件  并发 8  队列 0  失败 0  failover:gh-proxy.org

镜像                文件        流量
gh-proxy.org           1         0.0 MiB

1/1 个文件（0 个已存在，0 个失败），13 B/13 B，用时 2s（0.00 MB/s）
位置: D:\test-hw
```

**去确认**：打开资源管理器，`D:\test-hw` 里应该有一个叫 `README` 的文件。

**参数说明**：

| 参数 | 意思 |
|---|---|
| `-o D:\test-hw` | 下载到哪个目录（也可以写 `-d`） |
| `-y` | 别问我，直接开始（不加会先列计划问 `开始下载？[Y/n]`） |

---

## 6. 下载大仓库

现在来真的。这个仓库有 8378 个文件、19.55 GB：

```powershell
plaingh get plainfate/Prolet -o D:\Prolet
```

它会先给你看计划：

```
  目标目录  D:\Prolet
  文件数    8378
  总大小    19.55 GiB
  剩余空间  470.7 GiB

  开始下载？[Y/n]
```

**先看"剩余空间"够不够**——不够它会直接拒绝并告诉你差多少，不会下到一半失败。
够了就敲 `Y` 回车。

然后就开始逐行刷新进度了（见下一节）。**不用按任何键，它自己会下完。**

> 如果不想每次都确认：加 `-y`。

---

## 7. 看懂下载时的输出

```
[ 42.7%] 8.35 GiB/19.55 GiB    9.10 MB/s  剩余 21m04s   3421/8378 文件  并发 64  队列 812  失败 0  failover:gh-proxy.org
```

从左到右：

| 字段 | 含义 | 什么时候该担心 |
|---|---|---|
| `42.7%` | 已完成比例 | — |
| `8.35 GiB/19.55 GiB` | 已下 / 总量 | — |
| `9.10 MB/s` | 当前速度 | 长期低于 1 MB/s → 见第 15 节换镜像 |
| `剩余 21m04s` | 预计还要多久 | 数字乱跳是正常的 |
| `3421/8378 文件` | 已完成 / 总文件数 | — |
| `并发 64` | 同时开几条连接 | 可以随时改（第 8 节） |
| `队列 812` | 还有多少文件在排队 | — |
| `失败 0` | 失败几个 | 大于 0 见第 20 节 |
| `failover:gh-proxy.org` | 当前用哪个镜像、什么策略 | — |

**注意**：如果输出被重定向到文件（`> out.txt`），进度会变成**每 10 秒一行**，
不会刷屏，也不会出现 `\r` 之类的乱码。

---

## 8. 下载中想改参数

**再开一个 PowerShell 窗口**（不要关掉正在下载的那个），然后往"控制文件"里写一行：

```powershell
Set-Content D:\Prolet\.plaingh\control "threads 32"
```

**2 秒内生效**，下载窗口的 `并发` 会变成 32。

能写的命令：

| 写这行 | 效果 |
|---|---|
| `threads 32` | 并发改成 32（可以随时加减，1–64） |
| `switch gh-proxy.com` | 换成这个镜像（并固定用它） |
| `strategy rotate` | 让所有可用镜像轮流分担 |
| `strategy failover` | 回到"谁快用谁" |
| `pause` | 暂停（正在传的文件会传完） |
| `resume` | 继续 |

每行执行一次后文件会被清空，所以不会重复触发。

**并发调多少合适**：国内反代一般 32–64 最划算，再多反而变慢。
`--threads auto`（默认）会自动爬到合适值。

---

## 9. 中断了怎么继续

随时可以按 `Ctrl + C`，或者直接关掉窗口。已经下完的文件不会丢。

**继续的方式有三种**，任选一种：

```powershell
# ① 最省事：在原目录里直接 resume（参数都记着）
cd D:\Prolet
plaingh resume

# ② 或者指定目录
plaingh resume -d D:\Prolet

# ③ 或者把原来的命令再敲一遍（效果一样）
plaingh get plainfate/Prolet -o D:\Prolet
```

三种都会自动跳过已下完的文件，最后一行会显示：

```
8378/8378 个文件（8378 个已存在，0 个失败），19.5 GiB/19.5 GiB，用时 2s（0.00 MB/s）
```

> 只有"正在传的那一个文件"会重下，其余都不动。

---

## 10. 随时查看下到哪了

```powershell
cd D:\Prolet
plaingh status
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

**这个命令不联网**，所以秒回，网络不好时也能用。
想给脚本用：`plaingh status --json`。

---

## 11. 检查文件对不对

```powershell
plaingh verify plainfate/Prolet -d D:\Prolet
```

✅ 好的样子：

```
已检查 8378 个文件：8378 个正常（19.5 GiB），0 个有问题，用时 3.2 秒
```

想更严格（把每个文件内容都算一遍哈希，慢一些但更可信）：

```powershell
plaingh verify plainfate/Prolet -d D:\Prolet --check sha1
```

**只校验你下过的部分**：如果你当初是用 `--include` 下了一部分，
`verify` 默认只比对那批文件（记录在 `D:\Prolet\.plaingh\selected.txt`），
不会报"几千个文件缺失"。要看整个仓库加 `--all`。

有问题时会逐条列出：

```
  缺失        D 政治经济学/1-50.docx (87.6 KiB)
```

**修法**：`plaingh resume` 或重跑一次 `get`，只会补坏掉的那几个。

---

## 12. 定期更新（增量同步）

仓库会更新。你不需要重新下一次 19 GB，用 `sync`：

```powershell
plaingh sync plainfate/Prolet -d D:\Prolet -n     # 先看要下什么
```

```
同步 plainfate/Prolet @ master
  新增 3，变更 1，未变 8374，仓库已无 0
  需要下载 2.4 MiB
```

> 具体数字取决于仓库这段时间改了什么；全部同步过之后会显示
> `新增 0，变更 0` 和 `已经是最新，无需下载`。

确认没问题就去掉 `-n` 真跑：

```powershell
plaingh sync plainfate/Prolet -d D:\Prolet
```

| 参数 | 作用 |
|---|---|
| `-n` | 只看计划，不下载 |
| `--check sha1` | 按内容判断是否变了（默认按大小，快） |
| `--delete` | 顺便删掉仓库里已经不存在的本地文件 |
| `-y` | 不确认直接开始 |

---

## 13. 生成文件清单

清单是一份 JSON，记录每个文件的**路径、大小、sha1**，可以用来核对和审计：

```powershell
plaingh manifest plainfate/Prolet -d D:\Prolet
```

```
已写入清单：8378 个文件，19.5 GiB → D:\Prolet\.plaingh\manifest.json
```

**比对变化**（仓库更新后想知道动了哪些文件）：

```powershell
plaingh manifest plainfate/Prolet -d D:\Prolet --check
```

```
plainfate/Prolet：新增 3，移除 1，变更 12，未变 8362
```

有差异时退出码是 1，方便脚本判断。

---

## 14. 清理垃圾

下载中断会留下 `*.part` 临时文件；状态文件也可能过期：

```powershell
plaingh clean -d D:\Prolet
```

```
清理 D:\Prolet
  残留的 .part 文件：2 个（12.4 MiB）
确认删除？[Y/n]
```

| 参数 | 作用 |
|---|---|
| `--state` | 连 `.plaingh/run.json`、清单、失败记录一起清（下次就没法 `resume` 了） |
| `--cache` | 顺便清目录树缓存 |
| `-y` | 不确认直接删 |
| `--json` | 机器可读 |

---

## 15. 镜像：为什么需要、怎么选、怎么加

### 是什么

"镜像"在这里指**帮你访问 GitHub 的中转站**（公益反代）。`plaingh` 内置了 5 个：

```powershell
plaingh mirrors
```

```
内置镜像：
gh-proxy.org     https://gh-proxy.org/https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}
gh-proxy.com     ...
ghm.078465.xyz   ...
direct           https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}
jsdelivr         https://cdn.jsdelivr.net/gh/{owner}/{repo}@{ref}/{path}
```

### 测一下哪个快

```powershell
plaingh mirrors plainfate/Prolet
```

```
用 A5 张春桥/…报告.pdf（575.2 KiB）探测：

gh-proxy.org       正常           149.4 KB/s  分块=True
gh-proxy.com       正常           122.1 KB/s  分块=True
ghm.078465.xyz     正常           101.1 KB/s  分块=True
direct             不可用           0.0 KB/s  分块=False
jsdelivr           不可用           0.0 KB/s  分块=False HTTP 403
```

`不可用` 不用管——`plaingh` 会自动跳过它。

### 加自己的镜像

镜像就是一个网址模板，**必须含 `{path}`**，还可以用 `{owner}` `{repo}` `{ref}`。

**最省事：测完顺手存下来**

```powershell
plaingh mirrors owner/repo --add "mine=https://你的站点/{owner}/{repo}/{ref}/{path}" --save
```

```
mine               正常            47.7 KB/s  分块=True
已写入 mine=https://... → D:\plaingh.toml
```

**只对这一次生效**

```powershell
plaingh get owner/repo --mirror "mine=https://你的站点/{path}"
```

> `--mirror` 是**追加**：内置的 5 个镜像照样参与调度。
> 只想用自己指定的，加 `--no-default-mirrors`。

**永久写进配置文件**（`plaingh init` 生成的那个 `plaingh.toml`）

```toml
mirrors = [
  "gh-proxy.org",
  "mine=https://你的站点/https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}",
]
```

**模板怎么填**：大部分 gh-proxy 类站点的规则是"把 GitHub 的 raw 地址整个贴在站点后面"：

| 站点 | 模板 |
|---|---|
| `https://gh-proxy.org` | `https://gh-proxy.org/https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}` |
| 自建 Worker | `https://my-worker.workers.dev/https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}` |
| 只代理文件路径 | `https://my.host/{path}` |

**报错对照**：

| 提示 | 原因 |
|---|---|
| `mirror template must contain {path}` | 模板少了 `{path}` |
| `不可用 … HTTP 404` | 模板拼错了，浏览器打开那条 URL 试一下 |

| 参数 | 作用 |
|---|---|
| `--add NAME=URL` | 在 `plaingh mirrors` 上**追加**一个镜像来测速（内置的仍在） |
| `--save` | 把 `--add` 的镜像写进配置文件 |
| `--mirror NAME=URL` | 给 `plaingh get` 用：添加镜像，可重复，与内置一起用 |
| `--no-default-mirrors` | 只用 `--mirror` 指定的，不用内置的 |
| `--pin NAME` | 只用这个（等价于 `--mirror-strategy pin`） |
| `--mirror-strategy` | `failover`（谁快用谁，默认）/ `rotate`（轮流）/ `pin` |
| `--no-probe` | 跳过测速，直接按配置顺序用（启动更快） |

---

## 16. 配置文件

不想每次敲一长串参数，写进配置文件：

```powershell
cd D:\
plaingh init
```

生成 `D:\plaingh.toml`，内容大致是：

```toml
mirrors = ["gh-proxy.org", "gh-proxy.com"]
mirror_strategy = "failover"
threads = "auto"
verify = "size"
order = "size-asc"
name_policy = "fullwidth"
```

之后在这个目录里跑 `plaingh get owner/repo` 就自动用这些设置。
**优先级：命令行 > 配置文件 > 内置默认**。

也可以直接用命令改：

```powershell
plaingh config show                  # 看当前生效的设置（含来源）
plaingh config get threads           # 读一个键
plaingh config set threads 32        # 改一个键
plaingh config unset threads         # 删掉，回到默认
plaingh config path                  # 配置文件在哪
```

> 没有指定文件时，`config set` 会写到用户目录：
> Windows 是 `%APPDATA%\plaingh\plaingh.toml`，macOS/Linux 是 `~/.config/plaingh/plaingh.toml`。
> 想写到别处用 `--file D:\my.toml`。

---

## 17. 找仓库、看目录、只看计划

### 看某个人都有什么仓库（含大小，避免误下 26 GB）

```powershell
plaingh repos plainfate --limit 5
```

```
plainfate 有 5 个仓库：
仓库           大小       默认分支  更新于
-------------  ---------  --------  ----------
plaingh           157.0 KiB  main      2026-12-05
Prolet         26.7 GiB   master    2026-11-14
...
```

### 只看目录，不下载

```powershell
plaingh list plainfate/Prolet --include "*.pdf"
```

```
     52368  A 马列毛主义/…pdf
     ...
1445 files, 10.8 GiB
```

### 只看下载计划，不真下

```powershell
plaingh get plainfate/Prolet -o D:\Prolet -n
```

`-n` 会把要下的文件逐条列出来，然后退出。

---

## 18. 想改完推回 GitHub

`plaingh` 默认只下文件、没有 `.git`（所以快）。想 `commit` / `push`，补一层元数据：

```powershell
plaingh attach plainfate/Prolet -d D:\Prolet `
  --remote https://gh-proxy.org/https://github.com/plainfate/Prolet.git
```

```
正在从 https://gh-proxy.org/... 获取 git 元数据
cloning metadata only (no file contents)…
rebuilding the index from HEAD (no downloads)…
hashing 8378 local files — this can take minutes for a large tree…
attached: 8378 files in the index, 0 modified, 0 deleted, 0 untracked
next: git checkout -b my-edits && git add -A && git commit
```

**约 2–3 分钟**（本地哈希 19.5 GB，不联网重下）。完成后：

```powershell
cd D:\Prolet
git status            # 应该是空的
git log --oneline     # 能看到完整历史

git checkout -b my-edits
# 改文件
git add -A && git commit -m "我的改动"
git remote set-url origin https://github.com/你的账号/Prolet.git
git push -u origin my-edits
```

**三个坑**（详见 [attach.md](attach.md)）：

1. 行尾被转成 CRLF → `attach` 已自动设 `core.autocrlf=false`
2. Windows 非法文件名 → 存成全角名，`git status` 会显示 deleted+untracked，`git add -A` 后归一
3. **推到空仓库会很慢**（要重传全部文件）→ 推到原仓库或它的 fork 最快

---

## 19. 常用参数速查

### 选文件

| 参数 | 例子 | 说明 |
|---|---|---|
| `--include` | `--include '*.pdf' --include '*.md'` | 可重复；不含 `/` 匹配文件名，含 `/` 匹配全路径 |
| `--exclude` | `--exclude '*.zip'` | 可重复 |
| `--min-size` / `--max-size` | `--max-size 50M` | 支持 `500K`、`1.5G`、`2GiB` |
| `--limit` | `--limit 20` | 只处理前 N 个（测试用） |

### 下载行为

| 参数 | 默认 | 说明 |
|---|---|---|
| `-o, -d, --dest` | `./<仓库名>` | 目标目录 |
| `-j, --threads` | `auto` | 并发；数字固定，`auto` 自动爬 |
| `--verify` | `size` | 已有文件判定：`none`/`size`/`sha1` |
| `-y, --yes` | 关 | 跳过确认 |
| `-n, --dry-run` | 关 | 只看计划 |
| `-q, --quiet` | 关 | 不输出进度 |
| `-l, --log FILE` | 无 | 进度同时写文件（5 MiB 轮转） |
| `--retry-failed` | 关 | 只重试上次失败的 |
| `--order` | `size-asc` | `size-asc`/`size-desc`/`path` |
| `--ref` | 默认分支 | 分支/tag/提交 |

### 其它

| 命令 | 常用参数 |
|---|---|
| `plaingh status` | `-d DIR`、`--json` |
| `plaingh resume` | `-d DIR`、`--json`、`-n` |
| `plaingh sync` | `-d DIR`、`-n`、`--check sha1`、`--delete` |
| `plaingh verify` | `-d DIR`、`--check sha1`、`--all`、`-j`、`--json` |
| `plaingh manifest` | `-d DIR`、`--check`、`-o FILE`、`--json` |
| `plaingh clean` | `-d DIR`、`--state`、`--cache`、`-y` |
| `plaingh repos` | `--limit`、`--sort`、`--json` |
| `plaingh config` | `show`/`get`/`set`/`unset`/`path`、`--file` |
| 所有命令 | `--lang en` 切英文、`--help` 看帮助、`--version` 看版本 |

---

## 20. 报错对照表

| 屏幕上看到 | 什么意思 | 怎么办 |
|---|---|---|
| `python : 无法将"python"项识别为...` | 没装 Python 或没勾 PATH | 重装，勾 `Add python.exe to PATH`，**重开**窗口 |
| `plaingh : 无法将"plaingh"项识别为...` | 没装成命令 | 用 `python -m plaingh ...`，或把 Scripts 目录加进 PATH |
| `No module named plaingh` | 没在项目目录，也没安装 | `cd D:\plaingh`，或重新 `pip install -e .` |
| `ImportError: cannot import name '__version__'` | 在仓库**上一级**运行，Python 把仓库目录当成了包 | 升级到 1.2.1+，或 `cd plaingh` 再运行 |
| `找不到路径` | `cd` 写错了 | `dir` 看看真实名字；路径有空格要加引号 |
| `连不上 GitHub API` | 网络/反代不通 | 加 `--api-mirror https://gh-proxy.org/https://api.github.com` |
| `pass --token` / `rate limit` | 匿名调用额度用完了（60 次/小时） | 等一小时，或用 `-T ghp_xxx` |
| `没有任何镜像通过探测` | 所有镜像都不通 | 换网络（手机热点），或用 `--mirror` 指定自己的 |
| `指定的镜像 ... 不可用` | `--pin` 的那个探测失败 | 去掉 `--pin` |
| `空间不足：需要 X，目标盘只剩 Y` | 磁盘放不下 | 换 `-o` 到别的盘，或 `--include` / `--max-size` 缩小范围 |
| `N 个文件失败` | 个别文件超时/被拦 | 看 `DEST\.plaingh\failed.txt`，然后 `plaingh get ... --retry-failed` |
| `status` 说"这里没有下载记录" | 目录不是 plaingh 下的 | 确认 `-d` 指向下载目录，或先 `get` 一次 |
| `resume` 说"找不到可续传的记录" | 没跑过 `get`，或清过状态 | 用 `get` 重新开始一次 |
| 文件名和仓库里不一样（`＊`、`？`） | Windows 不允许这些字符 | 正常现象，对照 `DEST\.plaingh\renamed.txt` |
| 中文显示成乱码 | 终端编码不是 UTF-8 | 先敲 `chcp 65001` |
| 速度只有 1 MB/s | 可能开了两个窗口同时下 | 只留一个；或 `threads 32` 调并发 |
| `attach` 报 `already has .git` | 目录里已有 `.git` | 加 `--force` |
| `git status` 显示几千个 modified | 行尾被转换了 | `git config core.autocrlf false` 后 `git rm --cached -r . && git reset --hard` |

---

## 21. 名词解释

| 词 | 意思 |
|---|---|
| **反代 / 镜像** | 别人搭的中转站，帮你访问 GitHub |
| **并发** | 同时开几条连接下载。1 条被限速 0.1 MB/s，64 条能到 8 MB/s |
| **断点续传** | 中断后再跑，已下完的文件不重下 |
| **校验（size / sha1）** | 检查文件大小 / 内容是否和 GitHub 一致 |
| **工作树** | 仓库里的那些文件本身，不含 `.git` 历史 |
| **增量同步** | 只下新增和变化的文件，而不是全部重下 |
| **清单（manifest）** | 记录每个文件路径/大小/sha1 的 JSON |
| **token** | 你在 GitHub 生成的"临时密码"，用来提高 API 额度 |

---

## 22. 一天的真实用法

**场景：我想把一个大仓库搬下来，之后定期更新，偶尔改点东西推回去。**

```powershell
# 早上：看看这人有啥、多大
plaingh repos someuser --limit 20

# 体检，确认网络和镜像都行
plaingh doctor someuser/bigrepo

# 开始下（后台跑着，干别的去）
plaingh get someuser/bigrepo -o D:\bigrepo -y -l D:\bigrepo.log

# 中午：看一眼进度（不联网，秒回）
plaingh status -d D:\bigrepo

# 觉得慢，调并发
Set-Content D:\bigrepo\.plaingh\control "threads 48"

# 下午：下完了，校验一遍
plaingh verify someuser/bigrepo -d D:\bigrepo --check sha1

# 一周后：仓库更新了，增量同步
plaingh sync someuser/bigrepo -d D:\bigrepo -n     # 先看
plaingh sync someuser/bigrepo -d D:\bigrepo        # 再下

# 想改东西并推回去
plaingh attach someuser/bigrepo -d D:\bigrepo
cd D:\bigrepo; git status

# 清理临时文件
plaingh clean -d D:\bigrepo
```

---

## 23. 验收清单

照着走完，这些都应该成立：

- [ ] `python --version` 有版本号
- [ ] `plaingh --version` 显示 `plaingh 1.4.1`
- [ ] `plaingh doctor` 最后是 `0 个问题`
- [ ] `plaingh repos plainfate --limit 5` 能列出仓库和大小
- [ ] 小仓库下载成功，`D:\test-hw\README` 存在
- [ ] `plaingh status -d D:\test-hw` 显示"已下 1，缺失 0"
- [ ] 大仓库能看到逐行进度，`Ctrl+C` 后 `plaingh resume` 能接着下
- [ ] `plaingh verify ... -d ...` 显示 0 个有问题
- [ ] `plaingh manifest ... -d ...` 生成清单，`--check` 显示 0 变化
- [ ] `plaingh sync ... -n` 在已同步的情况下显示"新增 0，变更 0"
- [ ] `plaingh clean -d ...` 能清掉 `.part`
- [ ] `plaingh config show` 能看到当前设置
- [ ] `plaingh attach` 后 `git status` 干净、`git log` 有历史

任何一步不对，把**命令和屏幕上的红字**贴出来，就能定位。
