# 给下载好的仓库补 git 元数据（`plaingh attach`）

## 为什么需要它

`plaingh get` 只下载**工作树**（文件本身），这样最快，也没有 `.git`。
但这也意味着：不能 `git log`、不能 `git diff`、更不能 `git push`。

`attach` 解决的就是这件事：**补上提交历史，但不重下文件内容**。

## 怎么用

```powershell
python -m plaingh attach owner/repo -d <目录>
```

如果仓库有代理需求（GitHub 直连不通），指定元数据来源：

```powershell
python -m plaingh attach owner/repo -d <目录> `
  --remote https://gh-proxy.org/https://github.com/owner/repo.git
```

完成后的样子：

```
正在从 https://gh-proxy.org/https://github.com/owner/repo.git 获取 git 元数据
cloning metadata only (no file contents)…
rebuilding the index from HEAD (no downloads)…
hashing 8378 local files — this can take minutes for a large tree…
attached: 8378 files in the index, 0 modified, 0 deleted, 0 untracked
next: git checkout -b my-edits && git add -A && git commit
```

然后：

```powershell
cd <目录>
git status          # 干净
git log --oneline   # 完整历史
git checkout -b my-edits
# 改文件
git add -A && git commit -m "我的改动"
git remote set-url origin https://github.com/你的账号/repo.git
git push -u origin my-edits
```

## 它到底做了什么

1. `git clone --filter=blob:none --no-checkout` —— 只拉提交和目录树，**不拉任何文件内容**（几十 MB）
2. 把 `.git` 搬进你已下载的目录
3. 写 `core.autocrlf=false`、`core.eol=lf`、`core.fileMode=false`、`core.protectNTFS=false`
4. `git read-tree HEAD` —— 用 HEAD 的目录树填充索引，**不动磁盘上的文件**
5. `git update-index --refresh` —— 本地计算每个文件的 SHA-1 与索引比对（**不联网**）

所以整个过程只有第 1 步走网络，且只有元数据。

## 三个必须知道的坑

### 1. 行尾（`core.autocrlf`）

Git for Windows 默认会把文本文件在检出时转成 CRLF。而 `plaingh` 写的是仓库里的原始字节（LF）。
如果 `autocrlf` 是 `true`，刷新索引时会把**所有文本文件**判成"已修改"。

`attach` 会强制设成 `false`，但如果看到"几千个文件 modified"，先查：

```powershell
git config --get core.autocrlf   # 应该是 false
```

### 2. Windows 非法文件名

仓库里可能有权 Windows 存不下的名字（`*`、`:`、结尾空格）。`plaingh` 会把它们存成全角形式，
并记录在 `.plaingh/renamed.txt`。

`git status` 里这些文件会显示成 `deleted` + `untracked`（因为路径对不上），这是**正常现象**，
`git add -A` 之后会归一化。`attach` 的摘要里会提示有多少个。

### 3. 推到空仓库会很慢

`--filter=blob:none` 的省流量前提是**远端已经有那些文件**。所以：

- 推到**原仓库或它的 fork**（GitHub 上点 Fork 即可）→ 只上传你改的
- 推到**全新的空仓库** → git 必须把所有对象都发过去，等于再传一遍 19.5 GB

## 耗时参考

| 仓库 | 元数据大小 | 耗时 |
|---|---|---|
| 1 个文件的小仓库 | < 1 MB | 2 秒 |
| 8378 文件 / 19.55 GB | 几十 MB | 约 2–3 分钟（几乎全是本地哈希 19.5 GB） |

## 参数

| 参数 | 说明 |
|---|---|
| `-d, --dest` | 目录（默认 `./<仓库名>`） |
| `--remote` | 元数据来源，默认 `https://github.com/owner/repo.git` |
| `--force` | 替换已有的 `.git`（会先问一次） |
| `--yes` | 不询问 |
| `--quiet` | 不打印过程 |

## 出问题了

| 现象 | 原因 | 解决 |
|---|---|---|
| `already has .git` | 目录里已有 `.git` | 加 `--force` |
| `invalid path '...'` | 老版本 git 不接受 Windows 非法名 | 升级 git；新版本已自动设 `core.protectNTFS=false` |
| `hashing ...` 卡很久 | 在本地哈希大文件 | 正常，19.5 GB 约 2–3 分钟 |
| `git status` 显示几千个 modified | 行尾不对 | 见上面第 1 条 |
| `push` 卡住/极慢 | 推到了空仓库 | 改为推到 fork |
