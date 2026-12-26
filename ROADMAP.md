# Axxplore 功能路线图（ROADMAP）

> 基线：仓库当前版本 `0.1.0`（`core/__init__.py`），双面板核心 + 插件框架已跑通。
> 本文基于仓库实际代码复核了需求清单的 20 项，把「已有」「占位」「待开发」分开，
> 再按"稳定优先、依赖最少、只读优先于写入"的原则给出开发顺序。
> 目标：每一步都能独立发布、独立回滚，不出现"半成品功能"。

---

## 0. 进度记录

| 日期 | 版本 | 进度 |
| --- | --- | --- |
| 2026-12-25 | 0.2.0 | **v0.2 已完成**：F1 快速预览（`preview_tools`）、F2 文本编辑器（`text_editor`）、F3 压缩包预览（`archive_viewer`）、F4 SQLite 查看/编辑（`sqlite_viewer`）全部落地；新增 `core/text_probe.py` 供编辑器与预览共用；`tests/test_v02_plugins.py` 21 项逻辑测试，全部 44 项通过 |
| 2026-12-25 | 0.3.0 | **HEX 编辑 + FTP 已完成**（插入批次，原 F5–F8 顺延到 0.5.0）：`plugins/hex_editor`（自绘网格、单字节覆盖、撤销重做、查找、`.bak` 安全保存、64 MB 只读上限）、`plugins/ftp` 由占位改为可用客户端（`ftplib`、MLSD/LIST 解析、上传下载带进度与取消、新建/重命名/删除、单线程池串行）；新增 `tests/test_hex_ftp.py` 29 项，全部 73 项通过 |
| 2026-12-25 | 0.4.0 | **此电脑磁盘视图 + 管理员提示已完成**（插入批次，原 F5–F8 顺延到 0.5.0）：新增 `core/drive_utils.py`（容量读取、卷标、5% / 15% / 2 GB 告警分级）、`core/runtime_info.py`（管理员检测）、`ui/drives_view.py`（磁盘卡片 + 自绘占用条，告警时条内写“！空间即将用完”）；`FilePanel` 增加「此电脑」模式与导航按钮，左侧启动固定回盘符、右侧恢复上次目录；管理员启动时顶部显示可关闭提示条；`tests/test_drives.py` 22 项，全部 95 项通过 |
| — | 0.5.0 | 下一批：F5 字体信息、F6 EXE 信息、F7 音视频播放、F8 搜索增强 + 系统文件 |

---

## 1. 现状复核（对照 20 项需求）

| # | 需求 | 状态 | 说明 |
| --- | --- | --- | --- |
| 1 | 文本编辑器 | **已完成** | `plugins/text_editor`：行号、编码/换行符切换、查找/跳行、JSON/XML 格式化；默认只读 + `.bak` 备份 |
| 2 | 十六进制查看器 | **已完成** | `plugins/hex_viewer` 1.1.0 分页查看；另有 `plugins/hex_editor` 0.1.0 支持单字节编辑、撤销、查找、`.bak` 备份 |
| 3 | 压缩包预览 | **已完成** | `plugins/archive_viewer`：ZIP/JAR/APK/TAR 列表、过滤、条目预览、安全提取（拦截 `../`、绝对路径、盘符） |
| 4 | SQLite 查看与编辑 | **已完成** | `plugins/sqlite_viewer`：`mode=ro` 只读浏览、分页、SQL 面板；手动切换可编辑并先备份 `.bak` |
| 5 | 字体信息查看 | 未开始 | `fonttools` 已在 requirements 中预留 |
| 6 | 调用系统默认程序打开 | **已完成** | 双击 + 右键"打开方式 → 系统默认程序" |
| 7 | 显示隐藏文件和系统文件 | **部分** | `Ctrl+H` 只判断隐藏属性；系统属性（`FILE_ATTRIBUTE_SYSTEM`）未处理，受保护系统文件也没有风险提示 |
| 8 | 按名称/大小/类型/修改时间排序 | **已完成** | 表头点击 + 排序菜单，升降序，按面板记忆 |
| 9 | 搜索文件 | **部分** | `Ctrl+F` 递归 + 后台线程 + 取消，已支持 `*` `?` 通配；缺正则、大小/日期筛选、内容搜索、结果导出 |
| 10 | 复制/剪切/粘贴/重命名/永久删除 | **已完成** | 含跨盘回退、重名自动改名、中文错误提示、可取消 |
| 11 | FTP / HTTP 远程文件管理 | **部分** | FTP 已完成（`plugins/ftp`：连接、浏览、上传下载、新建/重命名/删除、进度取消）；HTTP 仍为占位，服务端由使用者自建 Flask |
| 12 | EXE 基础信息查看 | 未开始 | `pefile` 已在 requirements 中预留 |
| 13 | 图片预览 | **已完成**（基础版） | `preview_tools` 侧边栏：缩放 / 1:1 / 旋转 / 适应窗口，长边 4096 px 降采样；音视频预览留给 F7 |
| 14 | 音视频播放 | 未开始 | 未引入 `QtMultimedia` |
| 15 | 点 9 图片查看与拉伸预览 | 未开始 | — |
| 16 | 普通 PNG 转点 9 | 未开始 | 只能自动推断，必须允许人工微调 |
| 17 | APK 基础信息查看 | 未开始 | `androguard` 已在 requirements 中预留 |
| 18 | 插件管理面板 | **已完成** | `Ctrl+Shift+P`，启用/禁用/重载/卸载/重新扫描 |
| 19 | 配置自动保存 | **已完成** | `%APPDATA%\Axxplore\config.json`，损坏自动备份回退 |
| 20 | 检查更新 | 未开始 | — |

**结论**：20 项里 6 项已完成、2 项需补强、2 项占位、10 项待开发。
真正的新增量集中在**预览类**（1/3/13/14/15/17）和**远程类**（11），因此路线图把"预览框架"放在第一步，避免后面五个插件各写一套窗口。

---

## 2. 优先级判定标准

排序时不看功能"酷不酷"，只看四条：

1. **零新增依赖优先**：只用标准库 + PyQt6 的先做（`zipfile`、`sqlite3`、`json`、`ftplib`）。
2. **只读优先于写入**：查看器先上，编辑器/写入类后上。只读功能出错最坏是显示异常，写入功能出错可能毁文件。
3. **能复用的先做**：先做预览框架，后面文本/图片/音视频/点 9 全部挂在同一套侧边栏与窗口管理上。
4. **依赖重、打包影响大的后做**：`QtMultimedia`（+30 MB）、`paramiko`/`androguard`（打包体积与兼容性风险）压到后面。

另外两条硬约束：**不引入需要外部 exe 的功能**（不做 FFmpeg 转码、不调 adb）；**不做 APK 重打包、签名、DEX 修改**（违反稳定性与开源可维护性，见第 8 节）。

---

## 3. 开发顺序总表

| 顺位 | 功能 | 落地方式 | 新增依赖 | 预估 | 风险 |
| --- | --- | --- | --- | --- | --- |
| F1 | 预览框架 + 图片预览 | 新插件 `preview_tools` | 无 | 3 人日 | 低 |
| F2 | 文本编辑器 | 新插件 `text_editor` | 无 | 4 人日 | 低 |
| F3 | 压缩包预览与提取 | 新插件 `archive_viewer` | 无 | 3 人日 | 中（编码/大包） |
| F4 | SQLite 查看与编辑 | 升级 `sqlite_viewer` | 无 | 3 人日 | 中（锁库/误写） |
| F5 | 字体信息查看 | 新插件 `font_viewer` | `fonttools` | 1.5 人日 | 低 |
| F6 | EXE 基础信息 | 新插件 `pe_info` | `pefile`（可降级） | 2 人日 | 低 |
| F7 | 音视频播放 | 升级 `preview_tools` | `PyQt6-QtMultimedia` | 3 人日 | 中（打包） |
| F8 | 搜索增强 + 系统文件显示 | 改 `core` / `ui` | 无 | 2 人日 | 低 |
| F9 | FTP / SFTP 远程管理 | 升级 `ftp` | `paramiko`（仅 SFTP） | 4 人日 | 高（网络、凭据） | **普通 FTP 已完成**（0.3.0），剩 SFTP / FTPS / 断点续传 |
| F10 | HTTP 目录浏览与下载 | 升级 `http` | `requests` | 2 人日 | 中（HTML 解析） |
| F11 | APK 基础信息 | 新插件 `apk_info` | `androguard`（可降级） | 2 人日 | 中（畸形包） |
| F12 | 点 9 查看与拉伸预览 | 新插件 `ninepatch_viewer` | 无 | 2 人日 | 低 |
| F13 | 检查更新 | 新插件 `update_checker` | `requests` | 1.5 人日 | 低 |
| F14 | PNG 转点 9（草案生成） | 新插件 `ninepatch_maker` | 无 | 3 人日 | 高（算法只能近似） |
| U1 | 此电脑磁盘总览（卡片 + 占用条 + 空间告警） | 新增 `ui/drives_view.py`、`core/drive_utils.py`，改 `file_panel.py` | 无 | 1 人日 | 低 | **已完成**（0.4.0） |
| U2 | 管理员启动提示 + 左右面板不同启动策略 | 新增 `core/runtime_info.py`，改 `main_window.py` | 无 | 0.5 人日 | 低 | **已完成**（0.4.0） |

合计约 **36 人日**，按四个版本发布。

---

## 4. 分批计划

### v0.2.0「看得见」— F1 F2 F3 F4（约 2 周）✅ 已完成（2026-12-25）

**这一版的目标是让 Axxplore 从"文件搬运工"变成"文件查看器"。** 四个功能全部是"打开文件看内容"，不碰写入就会很稳。

#### F1 预览框架 + 图片预览（`plugins/preview_tools`）

- 右侧停靠侧边栏（`app.add_sidebar`，默认隐藏，`Ctrl+Space` 或菜单"查看 → 预览"开关）。
- 监听两侧面板的 `selectionChanged`（`FilePanel` 已有该信号），单文件选中 300 ms 防抖后刷新预览。
- 内部分派器：按扩展名交给 `text / image / media / ninepatch / archive / binary` 六种渲染器，后续 F7、F12 直接加分支，不新开窗口。
- 图片：`QImageReader` + `setScaledSize` 解码降采样，`< 1 MB` 原图直读，超大图先缩到 4096 px 再缩放；支持滚轮缩放、`1:1`、适应窗口、旋转、翻页（同目录图片 ↑↓）。
- 明确不支持的格式（HEIC/PSD/RAW）给一行中文说明 + "用系统程序打开"按钮，不要静默失败。

**验收**：选中 50 MB 的 JPG 不卡顿、不爆内存；切换目录不残留上一张图；关闭侧边栏后不再读盘。

#### F2 文本编辑器（`plugins/text_editor`）

- 注册 `txt/md/json/xml/ini/yaml/yml/log/csv/py/js/ts/html/css/bat/ps1/toml` 打开方式，`priority=0`（可设为默认）。
- 编码：先读前 64 KB 试 `utf-8-sig → utf-8 → gb18030 → latin-1`，状态栏显示当前编码，允许手动切换。
- 只读/编辑两态：默认只读（防止误改），点"解锁编辑"才能保存；保存前自动 `.bak` 备份。
- 12 MB 以上提示"文件过大，建议用十六进制查看器"并拒绝以全文模式打开（`QPlainTextEdit` 超过这个量会明显卡）。
- 行号、当前行列、`Ctrl+F` 查找、`Ctrl+G` 跳行、换行符（CRLF/LF）显示与统一、`Tab` 宽度。
- JSON/XML 额外给一个"格式化"按钮（`json.loads` → `json.dumps(indent=2)`；格式化失败给出行列位置，不能吞异常）。

**验收**：GB18030 中文文件不乱码；改完保存后 `git diff` 只差实际改动（换行符不被偷偷转换）；只读文件保存失败给中文原因。

#### F3 压缩包预览（`plugins/archive_viewer`）

- 支持 `zip / jar / apk(仅列目录) / tar / tar.gz / tgz / 7z（检测到 py7zr 才启用，否则提示安装）`。
- `zipfile` 为主，条目列表用 `QTreeWidget`：名称、原始大小、压缩后、修改时间、CRC；支持目录折叠、按名称过滤。
- 双击条目：小于 32 MB 的直接在预览里看文本/图片，大的先提示；右键"提取到…"、"提取到当前面板另一侧"。
- **安全红线**：解压前校验目标路径必须在所选目录内（防 `../` 与绝对路径 zip-slip），文件名做非法字符清洗，加密包提示"不支持加密压缩包"而不是抛栈。
- 大包（> 5 万条目）先只读中央目录并显示前 2000 条 + 搜索框，避免 UI 冻死。

**验收**：含中文文件名（CP936 编码）的 zip 不乱码；`../../evil.txt` 条目被拦截并提示；提取进度可取消。

#### F4 SQLite 查看与编辑（升级 `plugins/sqlite_viewer`）

- 默认**只读**打开：`sqlite3.connect(f"file:{path}?mode=ro", uri=True)`，避免拿到写锁、避免误改。
- 左侧表/视图/索引树，中间分页数据（`LIMIT/OFFSET`，每页 200 行），右侧建表 SQL 与列类型。
- SQL 面板：只读模式下只允许 `SELECT/PRAGMA/EXPLAIN`（用 `sqlite3` 的 `set_authorizer` 或简单关键字白名单拦截写入），执行结果显示成表格、耗时、影响行数。
- 编辑模式需二次确认，写入前自动复制 `xxx.db.bak`（含 `-wal`/`-shm` 说明），并提示"连接期间其他程序可能无法写入"。
- 字段值显示：BLOB 显示为长度 + 前 64 字节十六进制，NULL 与空字符串要区分。

**验收**：打开被其他程序占用的库给出"数据库被锁定"中文提示；写入模式保存后 `.bak` 存在；执行 `DROP TABLE` 在只读模式被拒绝。

---

### v0.3.0「能改能连」— HEX 编辑 + FTP（插入批次，已完成 2026-12-25）

> 用户需求插入：先做「十六进制可编辑」和「普通 FTP」，原 F5–F8 顺延为 v0.5.0。

#### H1 十六进制编辑器（新插件 `plugins/hex_editor`）

- `hex_io.py`：只读句柄 + `edits` 字典叠加修改，撤销/重做栈（上限 5 万条），保存时先 `.bak` 再写 `.axnew` 最后 `os.replace`；Windows 下替换前关闭自身句柄。
- `hex_view.py`：`QAbstractScrollArea` 自绘，只渲染可见行；鼠标点选、方向键 / Home / End / 翻页；高半字节→低半字节两步输入；修改字节用警示色。
- `hex_window.py`：保存 / 另存为 / 撤销 / 重做 / 编辑模式 / 跳转 / 查找（文本或十六进制）/ SHA-256；`.exe/.dll` 保存前额外警告。
- 上限 64 MB（超出只读）；不做插入 / 删除字节。

#### N1 普通 FTP 客户端（升级 `plugins/ftp`）

- `ftp_io.py`：`ftplib` 连接（UTF-8 失败自动回退 GBK）、`MLSD` 优先 / `LIST` 兜底（Unix + DOS 两种格式）、下载写 `.part` 后改名、上传带进度、取消抛 `FtpCancelled`、错误信息中文化。
- `ftp_window.py`：连接表单、远程列表（可排序、双击进入 / 下载）、上传 / 新建 / 重命名 / 删除、进度条与取消；所有网络操作进单线程 `QThreadPool` 串行执行。
- 密码不落盘；下载默认落到活动面板目录，重名自动加序号。

**验收**：见 README 4.2 第 18–20 步；`tests/test_hex_ftp.py` 29 项通过。

---

### v0.4.0「看得全」— U1 此电脑磁盘视图 + U2 管理员提示（插入批次，已完成 2026-12-25）

> 用户需求插入：面板停在“未选择盘符”时列出所有分区卡片并显示剩余空间（快满变红 + “空间即将用完”）、管理员启动时提示可访问更多、左面板启动固定回盘符而右面板恢复上次目录。原 F5–F8 顺延为 v0.5.0。

#### U1 此电脑磁盘总览（`core/drive_utils.py` + `ui/drives_view.py` + `FilePanel` 模式）

- `core/drive_utils.py`：`DriveInfo`（路径、卷标、文件系统、总量、可用）、`read_drive_info` / `list_drive_info`（`shutil.disk_usage`，Windows 用 `GetVolumeInformationW` / `GetDriveTypeW` 补卷标与类型）、`drive_level`（剩余 < 5% 或 < 2 GB → critical，< 15% → warning）、`percentage`。
- `ui/drives_view.py`：`DriveCard`（图标 + “卷标 (盘符)” + 自绘 `UsageBar` + “可用 X / 共 Y”）与 `DrivesView`（卡片网格，按宽度自动 1～N 列，标题栏显示磁盘数量）；条内平时显示“剩余 N%”，critical 时整条变红并写“！空间即将用完”，容量文字转红加粗。
- `FilePanel`：新增 `_mode ∈ {files, drives}` 与 `QStackedWidget`；`show_drives()` / `_enter_files_mode()`；导航条最左侧新增「此电脑」按钮；drives 模式下禁上级与排序、搜索给出中文提示、`selected_entries()` 返回空、`drop_target()` 返回 None；`set_path()` 自动切回文件模式。
- 主窗口：`查看 → 此电脑（磁盘列表）` + `Alt+Home`；粘贴 / 新建文件夹 / 跨面板操作的落点若是 drives 面板则提示“请先进入一个磁盘”。

#### U2 管理员提示（`core/runtime_info.py` + `MainWindow`）

- `is_running_as_admin()`：Windows 用 `shell32.IsUserAnAdmin`，类 Unix 用 `os.geteuid()==0`，探测失败按普通权限处理。
- 管理员启动时在工具栏下方插入 34 px 提示条“已使用管理员权限运行 Axxplore，现在可以访问更多系统位置”，右侧 ✕ 可关闭；同时 `logger.info` 与状态栏各提示一次，不写入配置。

#### U3 启动布局分工

- `_restore_state()`：`panels[0]` 一律 `show_drives()`（不读上次路径），`panels[1]` 继续恢复上次目录（不存在则回退 `default_start_path()`）。

**验收**：见 README 4.2 第 21–23 步；`tests/test_drives.py` 22 项通过（95 项全绿）。

---

### v0.5.0「看得懂」— F5 F6 F7 F8（约 1.5 周）

#### F5 字体信息（`plugins/font_viewer`）

- 支持 `ttf/otf/ttc/woff/woff2`；用 `fonttools.ttLib.TTFont` 读 `name` 表（中英文族名、版本、版权）、`head`（unitsPerEm、创建时间）、`OS/2`（字重、是否等宽）、字形数量、支持的字符范围（给"含中文/含 Emoji"结论）。
- 预览区用 `QFontDatabase.addApplicationFont` 加载后渲染样张（中英数字混排 + 字号梯度），加载失败给"字体文件损坏或不受支持"。
- `ttc` 要遍历 `fontNumber`，允许多字体切换。

#### F6 EXE 基础信息（`plugins/pe_info`）

- `pefile` 惰性导入；没装时降级为手写解析（`e_lfanew` → `IMAGE_NT_HEADERS`：Machine、NumberOfSections、TimeDateStamp、Subsystem、Characteristics），核心字段不依赖第三方。
- 展示：架构（x86/x64/ARM64）、类型（EXE/DLL/SYS）、子系统（GUI/Console）、编译时间、节表（名称/虚拟地址/原始大小/权限位）、导入 DLL 列表与函数数、是否 .NET（CLR 目录）、是否含数字签名（`WinVerifyTrust` 用 ctypes 调，失败就写"未知"）。
- 只读展示，不做反编译、不做图标提取以外的解析。
- 加一条安全提示：**"这是 PE 解析结果展示，不构成安全性判断"**。

#### F7 音视频播放（并入 `preview_tools`）

- 依赖 `pip install PyQt6-QtMultimedia`（约 30 MB）；启动时 `try: from PyQt6.QtMultimedia import QMediaPlayer` ，失败就降级为"文件信息 + 用系统播放器打开"。
- 音频：播放/暂停、进度条、音量、时长、码率/采样率（用 `QMediaPlayer.durationChanged` + `ffprobe` 不可用时不猜）。
- 视频：小窗预览 + 双击全屏；不支持编码（如 HEVC 缺解码器）时明确提示缺少解码器，不无限转圈。
- 打包注意：PyInstaller 会自动带上 Qt 的多媒体插件，但 `--windowed` 下若报 "no QtMultimedia backends"，需要在 spec 里加 `--collect-plugins`（或用官方 hook），README 的打包章节要同步补一行。

#### F8 搜索增强 + 系统文件显示（改核心，不新增插件）

- `list_directory(show_hidden, show_system=False)`：用 `os.stat_result.st_file_attributes` 判断 `FILE_ATTRIBUTE_SYSTEM(0x4)`，`FileEntry` 增加 `is_system` 字段；系统文件用不同图标并在状态栏标注。
- 首次开启"显示系统文件"时弹一次风险说明（系统目录内容勿随意删除）。
- 搜索引擎升级：正则开关（`re`，非法正则给中文错误）、按大小（`> 10MB`）、按修改时间（近 7 天）、只搜文件夹、内容搜索（限 `< 2 MB` 文本，逐行匹配，命中的文件显示首个命中行号）。
- 结果列表加"导出为 CSV"，列：路径、大小、修改时间、匹配原因。
- 搜索历史（最近 10 条，存 `config.json`），`Esc` 清空。

---

### v0.6.0「连得上」— F9 F10 F11 F12（约 2 周）

远程与移动端格式放这一版，是因为它们引入网络与第三方解析，出问题面更大；前面三版把本地体验打磨稳了再动。

#### F9 FTP / SFTP（升级 `plugins/ftp`）

- FTP 用标准库 `ftplib`；SFTP 才需要 `paramiko`（惰性导入，未安装时 SFTP 选项置灰并提示安装命令）。
- 连接对话框：主机、端口、协议、用户名、密码/密钥、被动模式、编码（`utf-8` / `gb18030` 可选，解决中文乱码）、超时。
- 服务器列表存 `%APPDATA%\Axxplore\servers.json`，**密码不明文落盘**：Windows 下用 DPAPI（`ctypes` 调 `CryptProtectData`），失败则不保存密码，只留用户名。
- 远程面板复用现有文件表格：列目录、上传、下载、新建目录、重命名、删除（删除前确认）、断点续传（`REST`）可选。
- 所有网络调用走 `app.add_task` 后台线程 + 可取消，主线程不阻塞；超时/断线给中文提示并保持面板可重连。
- 明确不做：FXP（服务器之间直传）、隐式 FTPS 之外的证书细节。

#### F10 HTTP（升级 `plugins/http`）

- `requests` + 标准库 `html.parser` 解析目录索引（Apache/Nginx 的 `Index of /` 两种常见格式），不引 `bs4`。
- 支持手动粘贴 URL、当前面板路径直接上传为 URL、下载到当前面板目录（断点续传用 `Range`）、显示 Content-Length 与 Last-Modified。
- 服务器不支持目录索引时提示"该地址未提供目录列表"，允许直接下载单个 URL。
- 不做内置上传服务（flask 那个预留依赖从 requirements 里删掉，减少误装）。

#### F11 APK 基础信息（`plugins/apk_info`）

- 只用 `zipfile` + `androguard.core.axml`（惰性）读二进制 `AndroidManifest.xml`：包名、版本名/版本号、minSdk/targetSdk、权限清单、启动 Activity、应用名、图标预览、是否 debuggable、签名方案（v1/v2/v3，从 zip 条目与 APK Signing Block 判断）。
- `classes*.dex` 只统计数量和总大小，**不解析、不反编译、不修改**。
- 畸形/加固包解析失败时给"无法解析清单（可能已加固或损坏）"，不抛异常；单文件超 2 GB 或条目数 > 20 万时拒绝并提示。

#### F12 点 9 查看与拉伸预览（`plugins/ninepatch_viewer`）

- 格式解析：读 1 px 边框像素，上/左黑线 = 可拉伸区，下/右黑线 = 内容区（padding）。
- 展示：原始图 + 拉伸区/内容区高亮叠加 + 三个尺寸（小/中/大）的实时拉伸效果对比，横向与纵向分别演示（只横拉 / 只纵拉 / 双向），这才是点 9 最容易出错的地方。
- 校验提示：缺少黑线、黑线不连续、内容区越界、边框非 1 px 时列出具体问题。

---

### v0.7.0「能维护」— F13 F14（约 1 周）

#### F13 检查更新（`plugins/update_checker`）

- 仓库地址从 README 的"开源地址"读取（不写死在代码里，避免换仓库要改代码）。
- 走 GitHub Releases API 取最新 tag 与 changelog，语义化版本比较；无网络/超时/限流（403）都给可读提示，不弹栈。
- 交互：显示"当前 0.6.0 → 最新 0.7.0"+ 更新说明 + "打开下载页"按钮；**不自动下载、不自动替换 exe**（运行中被占用，静默替换风险高）。
- 每日最多自动检查一次（存 `config.json` 的 `last_update_check`），可在设置里关掉。

#### F14 PNG 转点 9（`plugins/ninepatch_maker`，生成草案）

- 自动推断：分析图像四周 1–3 px 的纯色/近纯色边缘，找出"可安全拉伸"的连续区段，生成黑线草案。
- 必须给人工微调：拖动上下左右四条黑线、实时预览拉伸结果、显示"当前 padding 与拉伸区"。
- 输出 `xxx.9.png`，遵循规范：**图像四周各扩 1 px 透明边框**，黑线画在边框内。这一步最容易做错（画在图像本身上），要写测试。
- 明确说明：自动结果只是草案，圆形/圆角/带阴影的按钮大概率需要手工改；不做批量转换。

---

## 5. 宿主侧（`core/` `ui/`）需要先补的东西

这些是插件做不了、必须改主程序的部分，建议随 v0.2 一起改完，否则每个插件都要绕：

1. **`add_sidebar` 增强**：支持指定默认隐藏 + 记住宽度（现在只能停靠，宽度不持久）。
2. **`FileEntry.is_system` + `list_directory(show_system=…)`**：F8 依赖。
3. **预览刷新钩子**：`MainWindow` 暴露 `on_selection_changed(callback)`，内部转接两个面板的 `selectionChanged`，插件不必自己遍历 `app.panels` 并处理面板重建。
4. **窗口单例注册表** `core/window_registry.py`：同一路径只开一个窗口，插件卸载时统一关闭（十六进制查看器已有类似逻辑，抽出来复用）。
5. **打开方式"设为默认"**：插件管理里给每个扩展名选默认处理器，写进 `config.json`，取代现在"改源码 priority"的做法。
6. **状态栏"只读/可编辑"标识**：写入类插件打开文件时统一提示。
7. **`requirements.txt` 分组**：核心依赖 / 可选依赖分开注释，`flask` 删除，新增 `PyQt6-QtMultimedia`（可选）。

---

## 6. 统一插件约定（所有新功能都按这个写）

```
plugins/<id>/
├── __init__.py        # 空或版本号
├── plugin.py          # AxxPlugin 子类，只做注册与生命周期
├── window.py          # 界面（可选，超过 300 行就拆）
├── widgets.py         # 自绘控件（点 9 高亮、预览、行号编辑器）
└── assets/            # 插件自己的图标（可选）
```

- **依赖一律惰性导入**：`def _load_pefile(): try: import pefile except ImportError: ...`，未安装时禁用入口并提示 `pip install pefile`，绝不让插件"加载失败"。
- **异常不跨线程**：后台任务里的异常 `try/except` 后 `logger.exception` + `app.notify(中文说明, "error")`。
- **写操作三件套**：确认对话框 → 自动备份 → 失败回滚/说明。只读功能不落任何临时文件。
- **大文件阈值统一**：文本 12 MB / 图片 4096 px 降采样 / 压缩包条目 5 万 / APK 2 GB，全部写成模块级常量，便于调。
- **中文错误文案**：复用 `core/path_utils.py` 里已有的错误映射，不要新造一套。
- **测试**：每个插件加 `tests/test_plugin_<id>.py`，`QT_QPA_PLATFORM=offscreen` 跑；纯逻辑（编码探测、点 9 解析、PE 字段、zip-slip 拦截）必须与界面解耦，可无 GUI 测。
- **发布同步**：`README.md` 的功能表 + 结构树 + 测试小节 + `requirements.txt` 一起改，版本号改 `core/__init__.py`。

---

## 7. 第一批插件骨架

> 只是可运行的起点，接口按现存宿主 API 写；真正落地时按第 6 节补错误处理和测试。

### 7.1 `plugins/preview_tools/plugin.py`（预览框架）

```python
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

from core.plugin_base import AxxPlugin


class PreviewPane(QWidget):
    """预览侧边栏：只负责分派，具体渲染交给 render_* 函数。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.label = QLabel("选中一个文件查看预览", self)
        self.label.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addWidget(self.label)
        self._pending: Path | None = None

    def show_path(self, path: Path) -> None:
        self._pending = path
        # 防抖：方向键快速移动选区时不要连续解码
        QTimer.singleShot(300, lambda: self._render(self._pending))

    def _render(self, path: Path | None) -> None:
        if path is None or not path.exists() or path.is_dir():
            self.label.setText("选中一个文件查看预览")
            return
        self.label.setText(f"{path.name}\n{path.stat().st_size} 字节")
        # TODO: 按后缀分派到 text / image / media / ninepatch 渲染器


class PreviewToolsPlugin(AxxPlugin):
    id = "preview_tools"
    name = "快速预览"
    version = "0.1.0"
    author = "Axxplore"
    description = "在右侧侧边栏预览文本、图片、音视频与点 9 图片。"

    def register(self, app):
        self.app = app
        self.pane = PreviewPane()
        app.add_sidebar("预览", self.pane, side="right")
        app.add_menu("查看/预览面板", self._toggle, shortcut="Ctrl+Space")
        for panel in app.panels:
            panel.selectionChanged.connect(self._on_selection)

    def _on_selection(self) -> None:
        paths = self.app.get_selected_paths()
        self.pane.show_path(paths[0] if len(paths) == 1 else None)

    def _toggle(self) -> None:
        dock = self.pane.parentWidget()
        if dock is not None:
            dock.setVisible(not dock.isVisible())
```

### 7.2 `plugins/text_editor/plugin.py`（编码探测 + 只读默认）

```python
from pathlib import Path

from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import QMainWindow, QPlainTextEdit

from core.plugin_base import AxxPlugin

MAX_TEXT_BYTES = 12 * 1024 * 1024
ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "latin-1")


def read_text(path: Path) -> tuple[str, str]:
    """返回 (文本, 实际编码)。超大文件由调用方先行拦截。"""
    raw = path.read_bytes()
    for enc in ENCODINGS:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1"


class TextEditorWindow(QMainWindow):
    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.text = QPlainTextEdit(self)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.text.setReadOnly(True)  # 默认只读，避免误改
        self.setCentralWidget(self.text)
        text, self.encoding = read_text(path)
        self.text.setPlainText(text)
        self.setWindowTitle(f"{path.name} — 文本编辑器（只读）")
        self.resize(900, 640)


class TextEditorPlugin(AxxPlugin):
    id = "text_editor"
    name = "文本编辑器"
    version = "0.1.0"
    author = "Axxplore"
    description = "查看与编辑 TXT/JSON/XML/INI/YAML 等文本文件。"

    EXTS = ["txt", "md", "json", "xml", "ini", "yaml", "yml", "log",
            "csv", "py", "js", "html", "css", "bat", "ps1", "toml"]

    def register(self, app):
        self.app = app
        self._windows = {}
        app.add_file_handler(self.EXTS, self.open_file, name="文本编辑器",
                             description="查看并编辑文本文件", priority=0)

    def open_file(self, path: Path) -> None:
        path = Path(path)
        if path.stat().st_size > MAX_TEXT_BYTES:
            self.app.notify("文件超过 12 MB，建议用十六进制查看器打开。", "warning")
            return
        win = self._windows.get(str(path))
        if win is None:
            win = TextEditorWindow(path)
            self._windows[str(path)] = win
        win.show()
        win.raise_()

    def on_unload(self) -> None:
        for win in self._windows.values():
            win.close()
        self._windows.clear()
```

### 7.3 `plugins/archive_viewer/plugin.py`（zip-slip 拦截）

```python
import zipfile
from pathlib import Path

from PyQt6.QtWidgets import QMainWindow, QTreeWidget, QTreeWidgetItem

from core.plugin_base import AxxPlugin


def safe_member_path(root: Path, member: str) -> Path:
    """把压缩包条目解析成 root 下的绝对路径，越界直接拒绝。"""
    target = (root / member).resolve()
    if root.resolve() not in target.parents and target != root.resolve():
        raise ValueError(f"条目路径越界，已拦截：{member}")
    return target


class ArchiveWindow(QMainWindow):
    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["名称", "大小", "压缩后", "修改时间"])
        self.setCentralWidget(self.tree)
        self.setWindowTitle(f"{path.name} — 压缩包预览")
        self.resize(820, 600)
        try:
            with zipfile.ZipFile(path) as zf:
                for info in zf.infolist()[:5000]:
                    QTreeWidgetItem(self.tree, [
                        info.filename, str(info.file_size),
                        str(info.compress_size),
                        "%04d-%02d-%02d %02d:%02d" % info.date_time,
                    ])
        except zipfile.BadZipFile:
            QTreeWidgetItem(self.tree, ["无法读取：不是有效的压缩包"])


class ArchiveViewerPlugin(AxxPlugin):
    id = "archive_viewer"
    name = "压缩包预览"
    version = "0.1.0"
    author = "Axxplore"
    description = "浏览 ZIP/JAR/TAR 内容并提取其中的文件。"

    def register(self, app):
        self.app = app
        self._windows = {}
        app.add_file_handler(["zip", "jar", "tar", "gz", "tgz"], self.open_file,
                             name="压缩包预览", description="浏览压缩包内容", priority=0)

    def open_file(self, path: Path) -> None:
        win = ArchiveWindow(Path(path))
        self._windows[str(path)] = win
        win.show()
```

---

## 8. 明确不做（以及为什么）

| 功能 | 结论 | 原因 |
| --- | --- | --- |
| APK 重打包 / 签名 | 不做 | 需要 apktool、zipalign、keystore 等外部工具链；签名错误会让安装包直接不可用，属于"高风险 + 强依赖"，不适合放在文件管理器里 |
| DEX 修改 / DEX 转 Java | 不做 | `androguard` 只能读，改 DEX 要重写指令与校验和；社区工具（jadx、baksmali）成熟且专业，重复造轮子只会带来崩溃 |
| FFmpeg 转码 / 音视频格式转换 | 不做 | 需要分发 ffmpeg.exe（几十 MB 且许可复杂），只做播放与信息展示 |
| 静默自动更新（自替换 exe） | 不做 | 运行中的 exe 被占用，替换失败会留下半个文件；只做"检查 + 跳转下载" |
| 批量重命名 / 重复文件查找 | 暂缓 | 有价值但不在本轮范围，等 v0.6 再评估 |
| 回收站删除 | 可选 | 与现有"永久删除"并存需要额外的失败回退设计，建议单独一版做 |

---

## 9. 每个版本的发布检查表

1. `python -m unittest discover -s tests -v` 全绿，新插件有独立测试文件。
2. 在 Windows 实机跑一遍：盘符枚举、中文路径、长路径（`\\?\`）、只读文件、被占用文件、隐藏/系统文件。
3. `python main.py --no-plugins` 能启动（核心不被插件拖死）。
4. 逐个禁用/重载/卸载新插件，主程序不崩、菜单项干净消失。
5. 打包目录模式跑一次 `dist\Axxplore\Axxplore.exe`，确认 `_internal\plugins` 内新插件齐全、图标正常。
6. 同步 `README.md`（功能表、结构树、测试清单、依赖说明）与 `core/__init__.py` 版本号。
7. 危险操作（删除、写库、解压覆盖、保存）逐条手测"取消"路径。
