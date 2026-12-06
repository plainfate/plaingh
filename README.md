# plaingh

**给"下不动 GitHub"的人用的并行下载器。**

GitHub 直连不通时，大家会走公益反代（gh-proxy 之类）。但反代对**每条连接**限速到约 0.1 MB/s，
所以 `git clone` 一个 19.5 GB 的仓库要 50 小时。`plaingh` 换个思路：**把仓库当成几千个独立文件并行拉**，
同样的仓库 42 分钟下完，断了能续，下完还能校验。

- 只用 Python 标准库，**零第三方依赖**，Python ≥ 3.10
- PyPI 发行名是 **`plaingh`**（`plaingh` 这个名字已被一个 VHDL 仿真器占用），
  命令仍然是 `plaingh`
- **默认中文**（`--lang en` 切英文）
- 下载、校验、补 git 元数据，三条命令搞定

---

> **第一次用？** 看 [保姆级完整教程](docs/getting-started.md)——从装 Python 开始，14 个命令逐个演示，每步都告诉你该看到什么。

## 30 秒上手

```powershell
# 1) 先体检：网络、镜像、磁盘、git 都会检查，并告诉你哪里该修
python -m plaingh doctor owner/repo

# 2) 下载到 ./<仓库名>（会先问你一次，显示文件数和剩余空间）
python -m plaingh get owner/repo

# 3) 校验（size 秒级；sha1 会重读全文，等价于 git 的对象校验）
python -m plaingh verify owner/repo -d <仓库名> --verify sha1
```

> 想装成 `plaingh` 命令：`pip install -e .`（在项目目录里执行）。

## 常用场景

| 我想…… | 命令 |
|---|---|
| 先看看仓库里有什么 | `plaingh list owner/repo --include "*.md"` |
| 只下 PDF | `plaingh get owner/repo --include "*.pdf"` |
| 跳过压缩包 | `plaingh get owner/repo --exclude "*.7z*,*.zip"` |
| 只下大文件 | `plaingh get owner/repo --min-size 10000000` |
| 先看计划不下 | `plaingh get owner/repo --dry-run` |
| 断点续传 | 原样再跑一次，已下完的自动跳过 |
| 只下小于 50 MB 的文件 | `plaingh get owner/repo --max-size 50M` |
| 只要 PDF 和 Markdown | `plaingh get owner/repo --include '*.pdf' --include '*.md'` |
| 只重试上次失败的 | `plaingh get owner/repo --retry-failed` |
| 看哪个镜像快 | `plaingh mirrors owner/repo` |
| 加自己的镜像 | `plaingh mirrors owner/repo --add "mine=https://host/{path}" --save` |
| 只用自己给的镜像 | `plaingh get owner/repo --mirror "mine=https://host/{path}" --no-default-mirrors` |
| 改完想推回 GitHub | `plaingh attach owner/repo -d <仓库名>` |
| 生成配置文件 | `plaingh init` |

## 命令一览

| 命令 | 作用 |
|---|---|
| `plaingh get owner/repo` | 下载（并行、可续） |
| `plaingh status` | 看目录里已下了什么、还差多少（不联网） |
| `plaingh resume` | 续传上一次下载，不用重敲参数 |
| `plaingh sync owner/repo` | 只下新增/变更的文件（维护镜像用） |
| `plaingh verify owner/repo` | 校验文件完整性（大小或 sha1） |
| `plaingh manifest owner/repo` | 生成/比对文件清单 |
| `plaingh list owner/repo` | 只看目录，不下载 |
| `plaingh repos owner` | 列出某人的仓库，下之前先看大小 |
| `plaingh mirrors owner/repo` | 实测每个镜像的速度 |
| `plaingh doctor owner/repo` | 体检：网络、镜像、磁盘、配置 |
| `plaingh attach owner/repo` | 给下载好的目录补 git 元数据 |
| `plaingh clean` | 清理 `.part` 残留和过期状态 |
| `plaingh config` | 读写 `plaingh.toml` |
| `plaingh init` | 生成配置文件 |

完整说明见 [docs/usage.md](docs/usage.md)。

## 下载时看到什么

默认是**逐行刷新的进度**（每 2 秒一行，重定向到文件时每 10 秒一行）：

```
正在获取文件列表（约需几秒）…
Prolet@master  8378 个文件，19.55 GiB  （策略=failover 镜像数=5）

  目标目录  D:\Prolet
  文件数    8378
  总大小    19.55 GiB
  剩余空间  470.7 GiB
正在并行探测 5 个镜像…
  gh-proxy.org        149.3 KB/s
  ...
[ 42.7%] 8.35 GiB/19.55 GiB    9.10 MB/s  剩余 21m04s   3421/8378 文件  并发 64  队列 812  失败 0  failover:gh-proxy.org
```

跑的过程中可以在**另一个窗口**调整参数（2 秒内生效）：

```powershell
Set-Content D:\Prolet\.plaingh\control "threads 32"     # 改并发
Set-Content D:\Prolet\.plaingh\control "switch gh-proxy.com"  # 换镜像
Set-Content D:\Prolet\.plaingh\control "pause"          # 暂停
```

## 镜像：默认不用管

`plaingh` 启动时会**并行探测**内置镜像（gh-proxy.org、gh-proxy.com、ghm.078465.xyz、direct、jsdelivr），
只挑最快的那个用，失败才换。你只需要在两种情况下动手：

```powershell
# 加一个自己的（模板必须含 {path}）
python -m plaingh get owner/repo --mirror "mine=https://my.host/{owner}/{repo}/{ref}/{path}"

# 只用某一个 / 轮流用
python -m plaingh get owner/repo --pin gh-proxy.org
python -m plaingh get owner/repo --mirror-strategy rotate
```

想固定下来就写进 `plaingh.toml`（`plaingh init` 生成）：

```toml
mirrors = ["gh-proxy.org", "mine=https://my.host/{owner}/{repo}/{ref}/{path}"]
mirror_strategy = "failover"
threads = "auto"
```

## 下载完想推回 GitHub？

`plaingh` 默认只下**工作树**（没有 `.git`），这样最快。要能 `commit`/`push`，补一层元数据即可——
只拉几十 MB 的提交信息，**不会重下文件内容**：

```powershell
python -m plaingh attach owner/repo -d <仓库名>
cd <仓库名>
git status          # 干净
git log --oneline   # 完整历史
```

细节和坑（行尾、非法文件名、推到空仓库的代价）见 [docs/attach.md](docs/attach.md)。

## 常见问题

| 现象 | 原因 / 解决 |
|---|---|
| `No module named plaingh` | 不在项目目录：`cd` 进去，或 `pip install -e .` |
| 卡在"正在获取文件列表" | 首次要拉 3 MB 的目录树；之后有缓存（24 小时） |
| 提示 `pass --token` | 未登录的 GitHub API 每小时 60 次；`--token` 或 `set GITHUB_TOKEN=...` |
| 速度只有 1 MB/s | 可能开了两个进程互抢；只跑一个，或按 `+` 加并发 |
| 文件名和仓库不一样 | Windows 不允许 `*`、`:`、结尾空格；对照 `DEST/.plaingh/renamed.txt` |
| 下载有失败 | 看 `DEST/.plaingh/failed.txt`，然后 `--retry-failed` |

更多见 [docs/troubleshooting.md](docs/troubleshooting.md)。

## 文档

| 文档 | 内容 |
|---|---|
| [docs/getting-started.md](docs/getting-started.md) | **保姆级完整教程**：安装 → 下载 → 续传 → 校验 → 同步 → attach，含报错对照表 |
| [docs/usage.md](docs/usage.md) | 完整命令与参数说明 |
| [docs/attach.md](docs/attach.md) | 给下载好的树补 git 元数据 |
| [docs/testing.md](docs/testing.md) | 怎么测（自动 / 手动 / 验收清单） |
| [docs/troubleshooting.md](docs/troubleshooting.md) | 按症状排查 |
| [docs/goals.md](docs/goals.md) | 目标与验收标准 |

## 为什么不是 `git clone`

| 实测 | 结果 |
|---|---|
| 反代单连接限速 | 0.10–0.26 MB/s |
| `git clone --depth 1` 这个仓库 | 7 分钟收到 **0 字节**（服务端打包 + 代理缓冲） |
| 64 条并行连接 | 6.9 → 15.5 MB/s |
| 160 条（两个进程） | 崩到 0.3–1 MB/s（互相踩踏） |

所以：**并行粒度放在文件上**，并发数用测速爬到拐点，而不是死给一个数字。

## 开发

```powershell
python -m unittest discover -s tests -v     # 105 个测试，不需要联网
```

目录说明见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## License

Apache-2.0，见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
