# 出问题了怎么查

按阶段找你的症状。每条都是：**现象 → 原因 → 解决**。

---

## 一、装不上 / 跑不起来

| 现象 | 原因 | 解决 |
|---|---|---|
| `'plaingh' 不是内部或外部命令` | 没装成命令 | `cd` 到项目目录用 `python -m plaingh`，或 `pip install -e .` |
| `No module named plaingh` | 不在项目目录，也没装 | `cd D:\pdf\plaingh`，或 `pip install -e D:\pdf\plaingh` |
| `ImportError: cannot import name '__version__' from 'plaingh' (unknown location)` | 仓库文件夹叫 `plaingh`，而你在它的**上一级**运行，Python 把仓库根目录当成了包 | ① 升级到 1.2.1+（已修）；② 或 `cd plaingh` 再运行 |
| `SyntaxError` / `python 3.9` | 版本太老 | 需要 Python ≥ 3.10 |
| `plaingh: command not found`（Linux） | `pip install --user` 后 PATH 没有 | 用 `python -m plaingh`，或把 `~/.local/bin` 加进 PATH |

---

## 二、卡在"正在获取文件列表"

**原因**：首次运行要拉一份 3 MB 的目录树 JSON，走反代大概 10–20 秒。

**解决**：
- 等它跑完（之后有 24 小时缓存，再跑就很快）
- 想跳过缓存重拉：`--no-cache`
- 一直超时：`--api-mirror https://gh-proxy.org/https://api.github.com`

---

## 三、API 报错

| 提示 | 原因 | 解决 |
|---|---|---|
| `连不上 GitHub API` | 直连被墙，且反代也失败 | 加 `--api-mirror https://gh-proxy.org/https://api.github.com` |
| `pass --token` / `rate limit` | 未登录每小时只有 60 次 | `--token ghp_xxx`，或 `set GITHUB_TOKEN=ghp_xxx` |
| `HTTP 404` | 仓库名/分支写错，或私有仓库没权限 | 检查 `owner/repo`；私有仓库必须给 `--token` |

---

## 四、镜像相关

| 提示 | 原因 | 解决 |
|---|---|---|
| `没有任何镜像通过探测` | 网络全断，或全被墙 | `plaingh doctor owner/repo` 看每个镜像；或用 `--mirror` 指定自己的 |
| `指定的镜像 ... 不可用` | `--pin` 的那个探测失败 | 去掉 `--pin`，或换一个 |
| 某个镜像一直 `dead` | 该反代挂了/封了这个仓库 | 不用管，`plaingh` 会自动选别的 |
| 速度只有几十 KB/s | 挑到了慢镜像 | 界面里按 `s` 换一个，或 `--pin` 你测出来最快的 |

---

## 五、下载中

| 现象 | 原因 | 解决 |
|---|---|---|
| 速度只有 1 MB/s | 开了两个进程互相抢 | 只跑一个；或按 `+` 加并发 |
| 界面按 `+` 没反应 | 焦点在文件页/日志页 | 按 `d` 回主面板再按 |
| 提示 `空间不足` | 磁盘放不下 | 换 `-o` 目录，或用 `--include` / `--max-size` 缩小范围 |
| 长时间停在 0% | 大文件在传（单文件不显示百分比） | 按 `f` 看文件列表；或看 `l` 日志 |
| Ctrl+C 后想继续 | 正常 | 原样重跑同一条命令，已下完的会跳过 |

---

## 六、下载结束

| 现象 | 原因 | 解决 |
|---|---|---|
| `N 个文件失败` | 镜像超时、文件被拦、文件名非法 | 看 `DEST/.plaingh/failed.txt`，再 `--retry-failed` |
| 文件名和仓库不一样 | Windows 不允许 `*`、`:`、结尾空格 | 对照 `DEST/.plaingh/renamed.txt`，这是预期行为 |
| `verify` 报 `size` | 文件下到一半 | 重跑 `plaingh get`，会补 |
| `verify` 报 `sha` | 内容被改过或镜像返回了错误页 | 删掉该文件后重跑 |
| 数量对不上 | 仓库在你下载期间更新了 | 重跑即可；或用 `--ref <commit>` 锁定版本 |
| 提示"有 N 个文件是 Git LFS 指针" | 仓库用 LFS 存大文件，raw 地址只能拿到指针 | 清单在 `DEST/.plaingh/lfs.txt`；这些文件需要 `git lfs pull` 或从网页下载 |

---

## 七、attach

见 [attach.md](attach.md) 的"出问题了"一节。最常见的两个：

- `git status` 显示几千个 modified → 行尾问题（`core.autocrlf`）
- 推得很慢 → 推到了空仓库，改成推到 fork

---

## 八、界面

| 现象 | 解决 |
|---|---|
| 想要英文 | `--lang en`，或界面里按 `t` |
| 想看日志 | 按 `l`，或加 `--log D:\x.log` |

---

## 报 bug 时请附上这些

```powershell
python -m plaingh --version
python -m plaingh doctor owner/repo      # 注意：会显示你的路径，介意就删掉
Get-Content DEST\.plaingh\failed.txt -TotalCount 5
```

再加上：

- 操作系统 + Python 版本
- 你敲的**完整命令**
- 完整报错（不要只截最后一行）
- 如果是界面问题，说明终端（Windows Terminal / cmd / iTerm / tmux）和窗口大小
