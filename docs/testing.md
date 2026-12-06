# 怎么测试 plaingh

三层：**自动测试**（32 秒，不需要网络）→ **手动功能测试**（需要网络）→ **验收清单**（发布前逐条勾）。

---

## 1. 自动测试

```powershell
cd D:\pdf\plaingh
python -m unittest discover -s tests -v
```

期望最后三行：

```
Ran 100 tests in ~32s

OK
```

单跑某一组：

```powershell
python -m unittest tests.test_paths -v        # 文件名/长路径/URL 编码
python -m unittest tests.test_verify -v       # git blob sha1
python -m unittest tests.test_mirrors -v      # 镜像模板/策略/控制文件
python -m unittest tests.test_config -v       # plaingh.toml 解析与优先级
python -m unittest tests.test_pool -v         # 下载器（起本地 HTTP 服务）
python -m unittest tests.test_gitmeta -v      # attach（需要 git，否则自动 skip）
python -m unittest tests.test_render -v       # 界面布局（纯函数）
```

单跑一个用例：

```powershell
```

**哪些测试不碰网络**：除 `test_gitmeta`（要 git 二进制）外全部离线；`test_pool` 起的是
`127.0.0.1` 的临时 HTTP 服务；`test_cli` 用子进程跑真实命令。

---

## 2. 手动功能测试（CLI）

### 2.1 不需要网络

```powershell
python -m plaingh                      # 三步上手卡片
python -m plaingh --version            # plaingh 1.2.0
python -m plaingh get --help           # 只显示常用参数
python -m plaingh --help-all           # 全部参数（含 --mirror / --pin / --chunk-*）
python -m plaingh doctor               # 无仓库时的本地自检
python -m plaingh init D:\tmp\plaingh.toml  # 生成配置模板
```

期望：`doctor` 最后是 `0 problem(s)`；`init` 打印 `wrote …`。

### 2.2 需要网络

```powershell
# 最小仓库（1 个文件 13 字节）
python -m plaingh get octocat/Hello-World -o D:\tmp\hw --yes

# 子集 + 确认流程（会问 start? [Y/n]）
python -m plaingh get plainfate/Prolet -o D:\tmp\sub --include "*.md" --limit 10

# 镜像实测
python -m plaingh mirrors plainfate/Prolet
```

期望：`mirrors` 输出每行一个镜像的实测速率与 `range=True/False`。

### 2.3 断点续传

```powershell
python -m plaingh get plainfate/Prolet -o D:\tmp\r1 --include "*.pdf" --limit 30
# 下到一半按 Ctrl+C
python -m plaingh get plainfate/Prolet -o D:\tmp\r1 --include "*.pdf" --limit 30
```

期望：第二次结尾显示 `(N skipped, 0 failed)`，且没有重复下载。

### 2.4 校验

```powershell
python -m plaingh verify plainfate/Prolet -d D:\tmp\r1 --verify sha1
python -m plaingh verify plainfate/Prolet -d D:\tmp\r1 --verify size --limit 5 --json
```

期望：`checked N files, N ok … 0 problems`；`--json` 输出 `{"checked":…,"problems":[]}`。

### 2.5 失败与重试

```powershell
# 故意指定一个死镜像，制造失败
python -m plaingh get plainfate/Prolet -o D:\tmp\fail --include "*.md" --limit 3 `
  --mirror dead=https://127.0.0.1:1/{path} --pin dead --no-probe

# 看失败清单
Get-Content D:\tmp\fail\.plaingh\failed.txt

# 只重试失败项（这次用正常镜像）
python -m plaingh get plainfate/Prolet -o D:\tmp\fail --retry-failed --yes
```

期望：第一次 3 个全失败并写清单；第二次只下那 3 个。

### 2.6 控制文件（运行中改参数）

```powershell
# 一个窗口跑
python -m plaingh get plainfate/Prolet -o D:\tmp\live --include "*.pdf" --limit 200

# 另一个窗口（2 秒内生效，日志里有 control: 行）
Set-Content D:\tmp\live\.plaingh\control "threads 8"
Set-Content D:\tmp\live\.plaingh\control "switch gh-proxy.com"
Set-Content D:\tmp\live\.plaingh\control "pause"
Set-Content D:\tmp\live\.plaingh\control "resume"
```

---

## 3. 手动功能测试（进度与控制文件）

### 3.1 逐行进度

```powershell
python -m plaingh get plainfate/Prolet -o D:\tmp\prog --include "*.pdf" --limit 100
```

期望：先打印目标/文件数/总量/剩余空间，再逐行刷新
`[ 12.3%] 2.40 GiB/19.55 GiB  9.10 MB/s  剩余 31m02s  1032/8378 文件  并发 41  队列 812  失败 0  failover:gh-proxy.org`。

### 3.2 重定向不刷屏

```powershell
python -m plaingh get plainfate/Prolet -o D:\tmp\pipe --include "*.md" --limit 5 --yes > D:\tmp\out.txt
```

期望：`out.txt` 里**没有 `\r`**，进度每 10 秒一行（`Select-String "\r" D:\tmp\out.txt` 应为空）。

### 3.3 运行中调参数（两个窗口）

```powershell
# 窗口 A
python -m plaingh get plainfate/Prolet -o D:\tmp\live --include "*.pdf" --limit 200 --log D:\tmp\live.log

# 窗口 B，每条 2 秒内生效，日志里出现 "control: …"
Set-Content D:\tmp\live\.plaingh\control "threads 16"
Set-Content D:\tmp\live\.plaingh\control "switch gh-proxy.com"
Set-Content D:\tmp\live\.plaingh\control "pause"
Set-Content D:\tmp\live\.plaingh\control "resume"
```

### 3.4 Ctrl+C 与续传

```powershell
# 下到一半按 Ctrl+C（退出码 130），然后原样再跑
python -m plaingh get plainfate/Prolet -o D:\tmp\live --include "*.pdf" --limit 200
```

期望：第二次结尾是 `(N 个已存在, 0 个失败)`，且没有重复下载。

---

## 4. 手动测试 attach（git 元数据）

```powershell
# 小仓库端到端
python -m plaingh get octocat/Hello-World -o D:\tmp\hw2 --yes
python -m plaingh attach octocat/Hello-World -d D:\tmp\hw2 `
  --remote https://gh-proxy.org/https://github.com/octocat/Hello-World.git

git -C D:\tmp\hw2 status --short     # 应为空
git -C D:\tmp\hw2 log --oneline -1   # 应显示上游提交

# 改一个文件，确认只显示它
"test" | Add-Content D:\tmp\hw2\README
git -C D:\tmp\hw2 status --short     # 只有 README

# 大仓库（已下好的 19.55 GB）
python -m plaingh attach plainfate/Prolet -d D:\pdf\Prolet `
  --remote https://gh-proxy.org/https://github.com/plainfate/Prolet.git
```

期望：大仓库约 2–3 分钟（本地哈希 19.5 GB，不联网重下），结尾打印
`attached: 8378 files in the index, …`，并提示有 11 个被改名的文件。

**验证"没有重下"**：跑之前记一下目录大小，跑完只应增加几十 MB（元数据 + 索引）。

---

## 5. 异常路径（挑着测，别全做）

| 场景 | 怎么造 | 期望 |
|---|---|---|
| 磁盘不足 | `-o` 到一个只剩几百 MB 的分区 | 打印"not enough space…差多少"，退出码 4，不开始下载 |
| 目录不可写 | `-o C:\Windows\System32\x` | 明确报错，不刷栈 |
| API 被限流 | 不填 token 连跑 `plaingh list` 多次 | 提示 `pass --token` |
| 全镜像不通 | 断网后跑 5 秒 | `no mirror answered the probe` + `next:` 提示 |
| 非法文件名 | 下 `plainfate/Prolet` 里带 `*` 的文件 | 存成全角名，`.plaingh/renamed.txt` 有对照 |
| 中断 | 下载中 Ctrl+C | 退出码 130，`.part` 保留，重跑续传 |

---

## 6. CI 上跑什么（本地等价）

GitHub Actions（`.github/workflows/ci.yml`）会做：

```bash
python -m pip install -e .
python -m unittest discover -s tests -v     # 3 OS × 4 Python
python -m plaingh --version && python -m plaingh --help-all
ruff check plaingh tests                       # 只查错误级规则
python -m build && python -m twine check dist/*
```

本地等价（不需要装 ruff/build 也能跑前两条）：

```powershell
python -m pip install -e D:\pdf\plaingh
python -m unittest discover -s tests -v
```

---

## 7. 发布前验收清单

- [ ] `python -m unittest discover -s tests` → 100 tests OK
- [ ] `plaingh doctor owner/repo` → 0 problems
- [ ] 小仓库 `get` → `verify --verify sha1` 全绿
- [ ] 中断后重跑 → 显示 skipped，不重下
- [ ] 失败清单 → `--retry-failed` 只补失败项
- [ ] 重定向输出（`> out.txt`）时没有 `\r`、每 10 秒一行
- [ ] `attach` 后 `git status` 干净、`git log` 有历史
- [ ] `python -m build` 产物可安装，`plaingh --version` 正常
