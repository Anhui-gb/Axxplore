# Axxplore

Axxplore 是一个使用 **Python 3.12 + PyQt6** 开发的 Windows 桌面双面板文件管理器。
界面为原创深蓝灰现代风格，内置基础文件管理核心，并为远程管理、十六进制查看、SQLite 查看等扩展功能预留了完整的插件系统。

> 当前版本 **0.4.0**：双面板文件管理核心 + 插件框架，8 个插件（十六进制查看与编辑、快速预览、文本编辑器、压缩包预览、SQLite 查看、FTP 远程管理已可用；HTTP 仍为占位）；新增「此电脑」磁盘总览、剩余空间告警、管理员启动提示与左右面板不同启动策略。开发顺序与后续计划见 `ROADMAP.md`。

---

## 1. 功能一览

### 1.1 核心功能

| 功能 | 说明 |
| --- | --- |
| 双面板 | 左右两个独立文件面板，`Tab` 切换活动面板，分隔条可拖动 |
| 面板导航 | 路径栏直接输入跳转、后退、前进、上级目录、主页、刷新；导航条最左侧的「此电脑」按钮随时回到盘符列表 |
| 此电脑（磁盘总览） | 面板停在“未进入任何盘符”状态时，把每个分区列成一张卡片：图标 + 卷标（形如“系统 (C:)”）+ 占用条 + “可用 X / 共 Y”；占用条默认按已用比例填充，剩余不足 15% 变橙、不足 5%（或少于 2 GB）变红并在条内写“！空间即将用完” |
| 左右启动分工 | 左侧面板每次启动都退回「此电脑」盘符列表（不记忆上次目录），右侧面板继续恢复上次打开的文件夹 |
| 管理员提示 | 以管理员身份启动时，窗口顶部出现可关闭的提示条“已使用管理员权限运行 Axxplore，现在可以访问更多系统位置”，同时写入日志与状态栏 |
| 排序 | 点击表头或使用路径栏右侧的排序菜单，按名称 / 大小 / 类型 / 修改时间升序或降序 |
| 搜索 | `Ctrl+F` 在当前面板目录下递归搜索（后台线程），结果以“路径 + 所在目录”列出，可清除搜索返回原目录 |
| 打开 | 双击文件夹进入；双击文件用系统默认程序打开；右键“打开方式”可选择插件注册的打开方式 |
| 文件操作 | 复制、剪切、粘贴、删除、重命名、新建文件夹（全部封装在 `core/file_operations.py`） |
| 跨面板 | `F6` 复制到另一面板、`Shift+F6` 移动到另一面板；也支持从一侧拖拽到另一侧 |
| 多选 | `Ctrl`/`Shift` 多选，`Ctrl+A` 全选，右键菜单与快捷键均作用于选中项 |
| 拖拽 | 面板内拖拽移动（同目录则忽略），跨面板拖拽复制，支持从资源管理器拖入 |
| 删除确认 | 删除前弹出中文确认框，列出将删除的项目名称，可点“永久删除”或“取消”；取消则不做任何修改 |
| 中文错误提示 | 路径不存在、权限不足、文件被占用、磁盘空间不足、名称非法、目标已存在等均给出中文说明 |
| 后台任务与进度 | 复制、移动、搜索、读取目录、删除均在后台线程执行；状态栏显示进度条、当前任务名、取消按钮与剩余空间；点击状态栏“任务”按钮或菜单“工具 → 后台任务…”打开任务列表 |
| 配置记忆 | 窗口大小 / 位置 / 最大化、分隔条位置、每个面板的排序方式与隐藏文件开关；右侧面板还记住上次目录（左侧固定回「此电脑」） |
| 插件管理 | `Ctrl+Shift+P` 打开插件管理：查看状态与错误、启用 / 禁用 / 重新加载 / 卸载、重新扫描 `plugins/` |
| 十六进制查看 | 右键任意文件 →“打开方式 → 十六进制查看器”，或菜单“工具 → 十六进制查看器 → 打开文件…”（见 6.5 节）；分页只读，适合超大文件 |
| 十六进制编辑 | 菜单“工具 → 十六进制编辑器”。单字节覆盖、撤销 / 重做、查找文本或字节、跳到偏移、SHA-256；**默认只读**，`Ctrl+E` 解锁，保存前生成 `.bak`（见 6.6 节） |
| FTP 远程管理 | 菜单“工具 → FTP 远程管理”。连接 → 浏览远程目录 → 上传 / 下载 / 新建 / 重命名 / 删除，传输有进度并可取消；下载默认落到文件面板当前目录（见 6.7 节） |
| 快速预览 | 右侧“预览”侧边栏随选中项显示：图片（缩放 / 1:1 / 旋转）、文本（编码与换行符）、二进制前 256 字节、文件夹摘要、压缩包条目概览；`Ctrl+Space` 显示 / 隐藏 |
| 文本编辑器 | 双击文本文件或右键“用文本编辑器编辑”：行号、编码与换行符切换、查找 / 转到行、JSON 与 XML 格式化；**默认只读**，解锁后才能保存，保存前自动生成 `.bak` |
| 压缩包预览 | 双击 zip / jar / apk / tar / tgz 浏览条目，支持过滤、单条目预览、按所选或全部提取；解压前拦截 `../` 越界路径 |
| SQLite 查看 | 双击 `.db/.sqlite/.sqlite3/.db3`，**只读**浏览表 / 视图 / 索引、分页数据、建表语句，SQL 面板执行查询；需要写入时手动“切换为可编辑”，切换前自动备份 |
| 隐藏文件 | `Ctrl+H` 切换显示隐藏文件（Windows 下识别隐藏属性） |
| 高 DPI | 启动前设置 `HighDpiScaleFactorRoundingPolicy.PassThrough`，随系统缩放 |

### 1.2 快捷键

| 快捷键 | 作用 |
| --- | --- |
| `Tab` | 切换活动面板 |
| `F5` | 刷新当前面板 |
| `Ctrl+F` | 在当前面板搜索 |
| `Ctrl+H` | 显示 / 隐藏隐藏文件 |
| `F6` | 把选中项复制到另一面板 |
| `Shift+F6` | 把选中项移动到另一面板 |
| `F2` | 重命名选中项 |
| `Delete` | 删除选中项（先确认） |
| `Ctrl+C` / `Ctrl+X` / `Ctrl+V` | 复制 / 剪切 / 粘贴 |
| `Ctrl+Shift+N` | 新建文件夹 |
| `Ctrl+Shift+C` | 复制选中项的完整路径 |
| `Ctrl+A` | 全选 |
| `Alt+Left` / `Alt+Right` / `Alt+Up` | 后退 / 前进 / 上级目录 |
| `Alt+Home` | 回到「此电脑」磁盘列表 |
| `Ctrl+Shift+P` | 插件管理 |
| `Ctrl+Space` | 显示 / 隐藏右侧预览面板 |
| `Ctrl+Alt+E` | 用文本编辑器打开当前选中文件 |
| `Ctrl+Alt+H` | 用十六进制编辑器打开当前选中文件 |
| `Ctrl+Q` | 退出 |

十六进制编辑器窗口内：`Ctrl+S` 保存、`Ctrl+Shift+S` 另存为、`Ctrl+E` 解锁 / 锁定编辑、`Ctrl+Z` / `Ctrl+Y` 撤销 / 重做、`Ctrl+F` 查找、`F3` / `Shift+F3` 下一个 / 上一个、`Ctrl+G` 跳到偏移。

文本编辑器窗口内：`Ctrl+S` 保存、`Ctrl+Shift+S` 另存为、`Ctrl+E` 解锁 / 锁定编辑、`Ctrl+F` 查找、`Ctrl+G` 转到行、`Ctrl+R` 重新载入。

SQLite 窗口内：`Ctrl+Enter` 执行 SQL 面板里的语句；压缩包窗口支持点击表头按大小 / 时间排序、双击条目预览。

（`Ctrl+C`/`Ctrl+X`/`Ctrl+V`/`Delete`/`F2`/`Ctrl+A` 作用于当前焦点所在的文件列表；光标位于路径栏或搜索框时按输入框行为处理。）

完整列表可在“帮助 → 快捷键一览”查看。

---

## 2. 项目结构

```
axxplore/
├── main.py                     # 程序入口：解析参数、初始化 QApplication、配置、日志、主题、主窗口
├── requirements.txt
├── README.md
├── ui/                         # 内置界面代码
│   ├── __init__.py
│   ├── main_window.py          # 主窗口：菜单、工具栏、状态栏、双面板协调、文件命令、插件宿主 API
│   ├── file_panel.py           # 单侧文件面板：路径栏、导航、搜索、排序、右键菜单、拖拽、文件表格模型；含「此电脑」视图切换
│   ├── drives_view.py          # 「此电脑」磁盘总览：磁盘卡片、占用条、空间告警绘制
│   ├── toolbar.py              # 主工具栏（支持插件按钮）
│   ├── status_bar.py           # 状态栏：面板信息、选中信息、进度条、临时消息、任务列表对话框
│   ├── plugin_dialog.py        # 插件管理对话框
│   ├── icons.py                # 程序绘制的矢量图标（无外部图标依赖）
│   └── styles.py               # 深蓝灰主题：配色常量、QSS 样式表、调色板、高 DPI 字体
├── core/                       # 内置核心逻辑（与界面解耦）
│   ├── __init__.py
│   ├── file_operations.py      # 文件操作：列目录、复制/移动计划与执行、删除、重命名、新建、搜索
│   ├── path_utils.py           # 路径工具：规范化、长路径、校验、唯一命名、自然排序、中文错误描述
│   ├── drive_utils.py          # 磁盘信息：容量读取、卷标 / 文件系统、空间告警分级（5% / 15% / 2 GB）
│   ├── runtime_info.py         # 运行环境检测：是否以管理员 / root 权限启动
│   ├── text_probe.py           # 文本探测：编码识别、二进制判断、换行符处理、备份保存（供编辑器与预览共用）
│   ├── config_manager.py       # 配置管理：config.json 读写、窗口/面板状态、禁用插件记录
│   ├── task_manager.py         # 后台任务管理：线程池、取消、进度信号、任务历史
│   ├── plugin_base.py          # 插件基类 AxxPlugin
│   ├── plugin_manager.py       # 插件加载器：扫描、加载、启停、重载、卸载、错误隔离
│   └── logging_utils.py        # 日志：logs/axxplore.log 轮转
├── plugins/                    # 插件目录（启动时自动扫描）
│   ├── __init__.py
│   ├── ftp/          __init__.py  plugin.py  ftp_io.py  ftp_window.py  # FTP 远程管理（已实现）
│   ├── http/         __init__.py  plugin.py    # HTTP 文件浏览（占位）
│   ├── hex_viewer/   __init__.py  plugin.py  hex_window.py   # 十六进制查看器（分页只读）
│   ├── hex_editor/   __init__.py  plugin.py  hex_io.py  hex_view.py  hex_window.py  # 十六进制编辑器（可改字节）
│   ├── preview_tools/__init__.py  plugin.py  preview_pane.py # 快速预览侧边栏（已实现）
│   ├── text_editor/  __init__.py  plugin.py  editor_window.py # 文本编辑器（已实现）
│   ├── archive_viewer/__init__.py plugin.py  archive_io.py  archive_window.py  # 压缩包预览（已实现）
│   └── sqlite_viewer/__init__.py  plugin.py  db_io.py  db_window.py  # SQLite 查看 / 编辑（已实现）
├── assets/
│   ├── icons/                  # axxplore.svg、check.svg（界面图标由 ui/icons.py 绘制）；可选放 axxplore.ico 作为程序图标
│   └── themes/                 # axxplore_dark.json（主题配色定义）
└── tests/
    ├── test_core.py            # 核心模块单元测试（unittest）
    ├── test_v02_plugins.py     # 文本 / 压缩包 / SQLite 逻辑测试
    ├── test_hex_ftp.py         # 十六进制编辑器与 FTP 逻辑测试
    └── test_drives.py          # 磁盘告警分级、磁盘卡片、面板「此电脑」模式、管理员检测
```

说明：`core/plugin_manager.py`、`core/logging_utils.py`、`ui/plugin_dialog.py`、`ui/icons.py`、`tests/` 是在上述结构基础上为“插件加载器、日志、插件管理界面、矢量图标、单元测试”补充的文件，不改变原有约定。

---

## 3. Windows 安装、运行与打包

要求：Windows 10/11，已安装 **Python 3.12**（安装时勾选 *Add python.exe to PATH*）。

### 3.1 安装

```bat
cd axxplore
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

`requirements.txt` 中 PyQt6 是运行必需；paramiko、requests、flask、pefile、fonttools、androguard、lxml、PyYAML 为后续插件预留，pyinstaller 用于打包。只想先跑核心功能可只装 PyQt6：

```bat
pip install "PyQt6>=6.6"
```

### 3.2 运行

```bat
python main.py
```

命令行参数：

| 参数 | 说明 |
| --- | --- |
| `--config-dir <目录>` | 指定配置目录（默认 `%APPDATA%\Axxplore`，也可用环境变量 `AXXPLORE_CONFIG_DIR`） |
| `--plugins-dir <目录>` | 指定插件目录（默认 `main.py` 同级的 `plugins/`） |
| `--no-plugins` | 本次启动不加载任何插件 |
| `--log-level {DEBUG,INFO,WARNING,ERROR}` | 日志级别，默认 INFO |

示例：`python main.py --config-dir D:\axx_test_cfg --log-level DEBUG`

### 3.3 打包（PyInstaller）

在项目根目录执行（先激活虚拟环境）：

```bat
pyinstaller --noconfirm --clean --windowed --name Axxplore ^
  --icon "assets\icons\axxplore.ico" ^
  --add-data "plugins;plugins" ^
  --add-data "assets;assets" ^
  main.py
```

生成结果在 `dist\Axxplore\Axxplore.exe`（`--windowed` 为目录模式，便于外部查看/增删插件）。`--name` 决定产物名，想要小写的 `axxplore.exe` 就写 `--name axxplore`。另外，程序会自动把 `assets\icons\axxplore.ico` 用作窗口标题栏 / 任务栏图标，没有该文件时回退为 `ui/icons.py` 绘制的内置矢量图标。要点：

- **不需要 `--collect-submodules PyQt6`**。PyInstaller 自带 PyQt6 的 hook，会自动收集代码真正用到的模块（本项目只用到 QtCore / QtGui / QtWidgets）。加上这个参数会把 QtWebEngine、QtQuick3D、QtMultimedia、QtSql 等全部打包进去，体积和打包时间都会暴涨。如果在命令行里保留它，日志里能看到 `Analyzing hidden import 'PyQt6.QtWebEngineCore'` 之类的输出，那就是多余的。
- **`--icon` 指定的文件必须真实存在**，否则打包在最后一步（`Copying icon to EXE`）报
  `FileNotFoundError: Icon input file ...\assets/icons/axxplore.ico not found`。
  打包前先在 cmd 里确认：`dir assets\icons` 应能看到 `axxplore.ico`。常见坑：
  - Windows 资源管理器默认隐藏扩展名，文件其实叫 `axxplore.ico.png` 或 `axxplore.ico.ico`——在“查看”里勾选“文件扩展名”再改名；
  - 图标放在了项目根目录或桌面，没有放进 `assets\icons\`；
  - 用 Pillow 重新生成一份标准 ico 最省事：
    `python -c "from PIL import Image; Image.open('图标.png').save('assets/icons/axxplore.ico', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"`（需 `pip install pillow`）。
  - 如果暂时不想管图标，去掉 `--icon` 这一行即可打包（exe 用 PyInstaller 默认图标），程序内窗口图标仍是内置矢量图标。
- `plugins` 是**运行期扫描的目录**，不是被 import 的 Python 包，所以必须用 `--add-data` 把它一起复制进去。
- 打包后程序从 `sys._MEIPASS\plugins` 扫描插件，配置与日志仍写入 `%APPDATA%\Axxplore`（不写程序目录，避免只读安装目录问题）。
- 第三方插件可在打包**之后**直接复制到 `dist\Axxplore\_internal\plugins\`（PyInstaller 6 的 `--add-data` 落点），或用 `--plugins-dir <目录>` 指向外部插件目录，无需重新打包。
- 单文件版：把 `--windowed` 换成 `--onefile`（其余参数不变），产物是单个 `dist\Axxplore.exe`；启动时会先解压到临时目录，速度较慢，也不便在外面增删插件，建议先用目录模式。
- 第一次运行会在项目根目录生成 `axxplore.spec`，之后想复用参数可以直接运行 `pyinstaller axxplore.spec`（改过 `--icon` 路径时要同步改 spec 里的 `icon=` 一行，或干脆重新执行上面的完整命令）。

---

## 4. 如何测试

### 4.1 自动化测试（已在本项目验证通过）

```bat
python -m unittest discover -s tests -v
```

覆盖 `core/`：路径工具、复制/移动计划与执行（含跨盘回退、重名处理）、删除、重命名、新建、搜索、配置读写与损坏恢复、任务管理器取消、插件加载器（导入失败、缺少属性、重复 id 等隔离）。十六进制查看器插件另有独立界面测试 44 项（格式对齐、翻页、跳转、页大小切换、空文件、稀疏大文件、文件被删提示、不劫持双击等）。

`tests/test_v02_plugins.py` 另有 21 项**不依赖 Qt** 的逻辑测试，覆盖 v0.2 新增功能：编码识别（UTF-8 / GB18030 / BOM）、二进制判断、换行符 CRLF↔LF 往返、备份保存、超大文件拦截；压缩包 `../` 越界拦截、绝对路径与盘符拦截、非法字符清洗、旧压缩包 CP437→GBK 文件名修复、解压结果校验；SQLite 只读模式下写入被拒、分页读取、在线备份、切换写入模式后写库生效。

`tests/test_hex_ftp.py` 另有 29 项逻辑测试，覆盖 v0.3：十六进制文档的读取叠加、单字节覆盖与非法值、撤销 / 重做 / 放弃、`.bak` 备份保存、另存为不动原文件、64 MB 只读上限、SHA-256 随修改变化；跨 1 MiB 分块边界的查找、回绕查找、查找包含未保存修改、忽略大小写文本查找、十六进制模式解析；FTP 的 Unix / DOS `LIST` 行解析、`MLSD` 事实解析、下载上传回调与取消（取消后不留 `.part`）、未连接时的报错、错误信息中文化、远程路径拼接。

`tests/test_drives.py` 另有 22 项测试，覆盖 v0.4：空间告警分级（5% / 15% / 2 GB 三个边界）、可用百分比、卡片文案与“空间即将用完”文字、读取不存在的分区、真实分区列表；`DrivesView` 卡片数量与配色；`FilePanel` 的「此电脑」模式切换（进入 / 离开、导航按钮与排序控件状态、搜索被拒绝、刷新仍在盘符视图）；管理员权限检测返回布尔值。

全部 **95 项**可通过（`Ran 95 tests ... OK`）。

### 4.2 手工功能验收

建议先准备测试目录：`D:\axx_test\`，内含若干中文名文件夹、带空格文件名、一个 1 GB 以上大文件（如用 `fsutil file createnew D:\axx_test\big.bin 1610612736`），以及只读文件夹。

1. **双面板与导航**：`python main.py` 启动。左面板此时是「此电脑」，点一张磁盘卡片或用路径栏输入 `D:\axx_test` 回车进入；右面板用“上级 / 后退 / 前进 / 刷新”和双击文件夹进入；按 `Tab` 观察活动面板高亮切换；拖动中间分隔条调整宽度。
2. **复制与粘贴**：左面板 `Ctrl` 多选文件 → `Ctrl+C` → 点击右面板空白处按 `Ctrl+V`。状态栏出现进度条与“复制 N 个项目”，文件完成后出现在右面板；同名文件会提示并自动生成“xxx (1).txt”式的新名称。
3. **跨面板复制 / 移动**：左面板选中文件夹按 `F6`（复制到右侧），或 `Shift+F6`（移动到右侧）；右侧出现相同内容，移动后左侧原项消失。
4. **鼠标拖拽**：从左面板拖到右面板为复制；同一面板内拖到子文件夹为移动；同目录拖放会被忽略。
5. **重命名**：选中文件按 `F2`（或右键 → 重命名），输入非法名称（如 `a<b.txt`）应提示“名称不能包含下列任何字符…”。
6. **新建文件夹**：`Ctrl+Shift+N`；输入已存在的名称应提示“同一位置已存在名为 … 的项目”。
7. **删除**：选中项目按 `Delete`，在确认框点“永久删除”或“取消”；选择取消后文件保留；删除只读或被占用的文件应出现中文错误（权限不足 / 文件正在被使用），部分失败时会列出未能删除的项目。
8. **搜索**：`Ctrl+F`，输入关键字回车，顶部出现“搜索：… 共找到 N 项，已扫描 M 项”横幅，并列出结果（在后台线程执行，搜索大目录时界面仍可操作）；点“清除搜索”返回原目录。
9. **排序**：点击表头“名称 / 大小 / 类型 / 修改时间”切换升序降序；关闭再打开程序，排序方式应被记住。
10. **进度条与取消**：在左面板选 1 GB 文件，`F6` 复制到右面板，状态栏进度条滚动、界面可正常操作；点状态栏“取消”，或点击状态栏“任务”按钮（菜单“工具 → 后台任务…”）在任务列表中取消，状态栏显示“已取消：…”，目标目录不残留半截文件。任务列表可查看全部运行中任务并逐个或全部取消。
11. **配置保存**：关闭窗口后检查 `%APPDATA%\Axxplore\config.json`，其中 `window`（宽高、位置、最大化、splitter）、`panels[0]` / `panels[1]`（path、sort_by、sort_desc、show_hidden）应已更新；重新启动，窗口大小、分隔条位置、两侧排序方式恢复，**左侧回到「此电脑」盘符列表、右侧回到上次目录**（详见第 22 步）。
12. **十六进制查看**：右键任意文件 →“打开方式 → 十六进制查看器”，窗口应显示偏移 / 十六进制 / 字符三列；点“下一页”、输入偏移 `1A2B` 回车跳转、切换“每页”大小；再用菜单“工具 → 十六进制查看器 → 打开文件…”打开一个大文件（如第 2 步造的 1 GB 文件），确认瞬间打开且翻页流畅；关闭窗口后再双击该 `.exe`，仍应由系统默认方式打开而不是进十六进制。
13. **插件与快速预览**：启动后状态栏显示“插件 7/7”；`Ctrl+Shift+P` 打开插件管理，可见 7 个插件已启用，菜单“工具”下有对应入口；在对话框里禁用某插件，其菜单 / 工具栏项 / 打开方式立即消失，重启后仍保持禁用；点“重新加载”“卸载并删除文件夹”“重新扫描”验证对应行为。选中一张图片看右侧预览是否显示（滚轮 + `Ctrl` 缩放、双击在 1:1 / 适应之间切换），按 `Ctrl+Space` 可隐藏 / 显示预览面板。
14. **文本编辑器**：双击 `D:\axx_test\` 里的 GB18030 中文 `.txt`，标题栏应显示“文本编辑器（只读）”、状态栏编码为 GB18030；点“只读”按钮（或 `Ctrl+E`）变成“可编辑”，改几个字按 `Ctrl+S`，同目录应生成 `xxx.txt.bak`，用记事本打开确认内容与换行符正确（原来 CRLF 仍是 CRLF）；再试 `Ctrl+F` 查找、`Ctrl+G` 转到行、对 `.json` 点“工具 → 格式化 JSON”（故意写错一个逗号，应提示第几行第几列）。
15. **压缩包预览**：双击一个含中文文件名的 `.zip`，列表应显示中文不乱码，点表头可按大小 / 修改时间排序，用过滤框输入 `png` 只剩图片条目；双击小文本条目能预览；点“全部提取到…”，选一个空目录，完成后状态栏提示文件数与大小，且目标目录里没有压缩包外的文件（含 `../` 越界条目会被跳过并列在提示框里）。
16. **SQLite**：双击任意 `.db`，左树列出表 / 视图 / 索引，点表名看分页数据（`NULL` 灰色、`BLOB` 显示长度与前 16 字节），翻页与“每页”切换正常；在 SQL 页执行 `DELETE FROM 表名` 应提示“只读模式…”且数据没变；再执行 `SELECT * FROM 表名 LIMIT 10` 能出结果；点“只读”按钮切换为“可编辑”，确认后同目录出现 `.bak`，此时 `UPDATE` 生效并提示影响行数。
17. **插件冲突检查**：确认双击 `.exe` 仍由系统打开（没有插件以 `priority>=0` 抢它）；双击 `.txt` 进内置编辑器、双击 `.zip` 进压缩包预览、双击 `.db` 进 SQLite 查看器；若想恢复系统默认，右键 →“打开方式 → 系统默认程序”。
18. **十六进制编辑**：右键一个**复制出来**的测试文件（如 `copy.bin`）→“插件 → 用十六进制编辑器打开”，窗口显示偏移 / 十六进制 / 字符三列；点一个字节，按 `Ctrl+E` 解锁，输入 `41`，该字节应变成 `41` 并以警示色显示、标题栏出现 `*`；按 `Ctrl+Z` 撤销、`Ctrl+Y` 重做；`Ctrl+F` 选“十六进制”输入 `41` 回车应跳到该偏移；`Ctrl+S` 确认后原文件被改写、同目录出现 `copy.bin.bak`（内容为修改前）；再试 `Ctrl+G` 跳转和 `SHA-256` 按钮；打开一个 100 MB 的文件，确认“编辑模式”按钮变灰。
19. **FTP**：菜单“工具 → FTP 远程管理”，填写一个可用的 FTP 地址/端口/账号 →“连接”，左侧应出现远程目录（中文文件名不乱码，状态栏显示编码）；双击文件夹进入、点“上级”返回；选中一个文件 →“下载到当前目录”，文件应出现在当前活动面板的目录里，进度条走完；同名再下一次应生成 `xxx (1).ext`；“上传文件…”选一个本地小文件，刷新后应出现在远程列表；“新建文件夹”“重命名”“删除”各试一次（删除会先确认）。传输大文件时点“取消”，本地不应留下 `.part`。
20. **插件计数与状态**：状态栏应显示“插件 8/8”；在插件管理里禁用 `hex_editor` 与 `ftp`，对应菜单、工具栏按钮、打开方式与右键项应立即消失，启用后恢复；`Ctrl+Alt+H` 在选中单个文件时应打开十六进制编辑器。
21. **此电脑与磁盘卡片**：启动后左面板应直接显示「此电脑」：每个分区一张卡片（图标、卷标与盘符、占用条、“可用 X / 共 Y”）。点卡片进入该盘；点导航条最左侧的「此电脑」按钮或按 `Alt+Home` 可回到盘符列表。把某个盘塞到只剩几 GB 或低于 5%，点刷新，占用条应变红并在条内显示“！空间即将用完”。
22. **左右启动策略**：左面板进入 `D:\axx_test`、右面板进入另一个目录后关闭程序；重新启动时左面板回到「此电脑」盘符列表、右面板仍在关闭前的目录。
23. **管理员提示**：关闭程序，右键 `python.exe` / 打包后的 `Axxplore.exe` →“以管理员身份运行”，窗口顶部应出现“已使用管理员权限运行 Axxplore，现在可以访问更多系统位置”，点右侧 ✕ 可关闭，状态栏同时闪一次提示；普通方式启动不应出现提示条。

---

## 5. 配置与日志

- 配置目录：`%APPDATA%\Axxplore`（Linux 为 `~/.config/axxplore`），可被 `--config-dir` 或环境变量 `AXXPLORE_CONFIG_DIR` 覆盖。
- `config.json` 主要字段：

```json
{
  "version": 1,
  "window": {"width": 1280, "height": 820, "x": null, "y": null, "maximized": false, "splitter": [0, 0]},
  "panels": [
    {"path": "C:\\Users\\...", "sort_by": "name", "sort_desc": false, "show_hidden": false},
    {"path": "C:\\Users\\...", "sort_by": "name", "sort_desc": false, "show_hidden": false}
  ],
  "active_panel": 0,
  "plugins": {"disabled": []},
  "recent_paths": []
}
```

  若 `config.json` 损坏，会自动备份为 `config.json.bak` 并回退默认配置，不会导致启动失败。
- 日志：`<配置目录>\logs\axxplore.log`（1 MiB × 3 轮转）。插件加载失败等错误会同时写入日志与插件管理界面。

---

## 6. 插件系统

### 6.1 加载机制

- 程序启动调用 `PluginManager.scan()` 扫描 `plugins/` 下的每个**子目录**；
- 每个插件目录必须包含 `__init__.py` 和 `plugin.py`（前者可为空；支持相对导入，可存放自己的界面、配置、图标、资源）；
- 加载器按文件路径以独立命名空间包加载 `<目录>/__init__.py` 与 `<目录>/plugin.py`（不要求 `plugins` 是项目内的包，第三方目录放到任意 `--plugins-dir` 也可用），再自动发现 `plugin.py` 中继承自 `AxxPlugin` 的具体类，校验必填属性后实例化并调用 `register(app)`；
- 任何插件在导入、校验、实例化或 `register(app)` 阶段抛出异常，都只会让该插件标记为“加载失败”，错误文字显示在插件管理界面并写入日志，**不影响其他插件和主程序**；
- 目录缺少必要文件显示为“结构不完整”；
- 插件 `id` 必须全局唯一且匹配 `^[A-Za-z0-9_\-]+$`，重复 id 会拒绝加载并报错；
- 启用 / 禁用 / 重新加载 / 卸载：禁用与卸载时会撤销该插件注册的全部菜单、工具栏按钮、打开方式、侧边栏、快捷键、上下文菜单与任务，并调用 `on_unload()`；禁用状态写入 `config.json` 的 `plugins.disabled`，重启后保持；“重新扫描”可发现运行期间新复制进来的插件目录（热加载）。

### 6.2 插件接口（`core/plugin_base.py`）

```python
from core.plugin_base import AxxPlugin

class MyPlugin(AxxPlugin):
    id = "my_plugin"          # 必填，唯一，^[A-Za-z0-9_\-]+$
    name = "我的插件"          # 必填，显示名称
    version = "1.0.0"         # 必填
    author = "作者"           # 必填
    description = "插件说明"   # 必填
    icon = None               # 可选：图标名（ui/icons.py）或 QIcon

    def register(self, app): ...   # 必填：向主程序注册功能
    def on_loaded(self): ...       # 可选：加载完成后
    def on_unload(self): ...       # 可选：禁用 / 重载 / 卸载 / 退出时释放资源
```

`register(app)` 中可用的宿主 API（`app` 即 `MainWindow`）：

| API | 作用 |
| --- | --- |
| `app.add_menu(path, text, callback, *, shortcut=None, tooltip=None, icon=None)` | 注册顶部菜单项，`path` 形如 `"工具/我的插件/功能"`；子菜单不存在会自动创建，顶级菜单不存在时插在“帮助”之前；返回 `QAction` |
| `app.add_tool(text, callback, *, tooltip=None, icon=None, shortcut=None)` | 在顶部工具栏添加按钮（`短路` 可选） |
| `app.add_file_handler(extensions, callback, *, name, description="", priority=0)` | 注册文件打开方式，`extensions` 可为 `"db"`、`["db", ".sqlite"]` 或 `"*"`；`callback(path)`；`priority` 越大越优先，负值表示让位给系统默认；返回 `handler_id` |
| `app.add_sidebar(name, widget_or_factory, *, side="right") -> QDockWidget` | 停靠侧边栏面板（`side`: `"left"` / `"right"`），同时在“查看”菜单添加显示开关 |
| `app.add_shortcut(key, callback, *, description=None)` | 注册快捷键，如 `app.add_shortcut("Ctrl+Alt+H", self.open_panel)` |
| `app.add_task(title, fn, *, cancellable=True)` | 提交后台任务，`fn(progress, cancel_event)` 在工作线程执行；返回 `task_id`，并自动出现在任务列表中 |
| `app.add_context_action(text, callback, *, predicate=None, group="插件")` | 向文件面板右键菜单添加菜单项，`callback(entries)`，`predicate(entries) -> bool` 决定是否显示 |
| `app.notify(message, level="info")` | 在状态栏显示临时消息（`level`: `"info"` / `"success"` / `"warning"` / `"error"`） |

通过 `app` 获取宿主对象：

| 成员 | 说明 |
| --- | --- |
| `app.get_active_panel()` / `app.get_panel(i)` | 当前活动面板 / 指定面板（`i` 为 0 或 1），面板有 `current_path`、`selected_paths()`、`selected_entries()`、`set_path()`、`refresh()` 等 |
| `app.get_inactive_panel()` | 另一侧面板 |
| `app.get_active_path()` | 当前路径（`Path`） |
| `app.get_selected_paths()` | 当前面板选中项路径列表 |
| `app.config` | 配置管理器 `ConfigManager`（`get/set/data/save/load`、`is_plugin_disabled` 等） |
| `app.tasks` | 任务管理器 `TaskManager`（`submit/cancel/all_tasks/active_tasks`） |
| `app.logger` | 日志对象（Python `logging.Logger`，名为 `axxplore`；插件自身还有 `self.logger`，名为 `axxplore.plugin.<id>`） |
| `app.plugins` | 插件管理器 |
| `app.panels` | 两个文件面板的列表 |

插件卸载 / 禁用时，上述所有注册项会由主程序自动撤销，插件只需在 `on_unload()` 中释放自己打开的文件、连接或窗口。

### 6.3 新增一个插件

1. 在 `plugins/` 下新建目录，例如 `plugins/hello/`；
2. 创建空文件 `plugins/hello/__init__.py`；
3. 创建 `plugins/hello/plugin.py`：

```python
from core.plugin_base import AxxPlugin


class HelloPlugin(AxxPlugin):
    id = "hello"
    name = "你好插件"
    version = "1.0.0"
    author = "你的名字"
    description = "演示如何通过插件 API 注册菜单、工具栏与右键动作。"

    def register(self, app):
        app.add_menu("工具/你好插件", "问候一下", self.say_hello, tooltip="在状态栏打个招呼")
        app.add_tool("你好", self.say_hello, tooltip="你好插件")
        app.add_shortcut("Ctrl+Alt+H", self.say_hello, description="你好插件：问候")
        app.add_context_action("用你好插件处理", self.handle_entries, predicate=lambda es: any(not e.is_dir for e in es))

    def say_hello(self):
        path = self.app.get_active_path()
        self.app.notify(f"你好，当前目录：{path}", "success")
        self.logger.info("你好插件被调用：%s", path)

    def handle_entries(self, entries):
        self.app.notify(f"选中了 {len(entries)} 个项目", "info")
```

4. 无需修改主程序：重启，或在插件管理（`Ctrl+Shift+P`）中点击“重新扫描”，插件即出现并启用；若该插件存放于项目外目录，可用 `python main.py --plugins-dir D:\my_plugins` 加载。
5. 若 `plugin.py` 有语法错误、缺少必填属性或在 `register` 中抛异常，插件管理界面会显示“加载失败”及中文错误原因，日志中也有记录，主程序继续运行。

### 6.4 现有插件

| 目录 | id | 名称 | 状态与能力 |
| --- | --- | --- | --- |
| `plugins/ftp` | `ftp` | FTP 远程管理 | **已实现**：标准库 `ftplib` 连接（UTF-8 / GBK 自动回退）、MLSD / LIST 目录解析、上传下载（进度 + 取消）、新建 / 重命名 / 删除；网络操作在单线程池串行执行 |
| `plugins/http` | `http` | HTTP 文件浏览 | 占位：HTTP 服务端由使用者自行用 Flask 搭建，本插件的客户端部分尚未接入 |
| `plugins/hex_viewer` | `hex_viewer` | 十六进制查看器 | **已实现**：分页十六进制视图、翻页、按偏移跳转、每页大小切换、多窗口；注册为所有文件的“打开方式”备选与右键菜单动作 |
| `plugins/hex_editor` | `hex_editor` | 十六进制编辑器 | **已实现**：自绘网格、单字节覆盖、撤销 / 重做、查找（文本 / 十六进制）、跳转、SHA-256；只读优先，保存前生成 `.bak`，>64 MB 只读 |
| `plugins/preview_tools` | `preview_tools` | 快速预览 | **已实现**：右侧侧边栏，图片缩放 / 1:1 / 旋转、文本（编码与换行符）、二进制前 256 字节、文件夹摘要、压缩包条目概览；`Ctrl+Space` 开关 |
| `plugins/text_editor` | `text_editor` | 文本编辑器 | **已实现**：行号、编码与换行符切换、查找 / 转到行、JSON / XML 格式化；默认只读，保存前备份 |
| `plugins/archive_viewer` | `archive_viewer` | 压缩包预览 | **已实现**：ZIP / JAR / APK / TAR 列表、过滤、条目预览、所选或全部提取（拦截 `../` 与绝对路径），提取走后台任务 |
| `plugins/sqlite_viewer` | `sqlite_viewer` | SQLite 查看器 | **已实现**：只读浏览对象树 / 分页数据 / 建表语句、SQL 面板查询；手动切换可编辑（先备份 `.bak`）后执行写入 |

除 `http` 这个占位插件外，其余插件均为可用状态，且只依赖标准库（`zipfile`、`tarfile`、`sqlite3`、`ftplib`、`hashlib`）与 PyQt6，不需要额外安装任何第三方包。

### 6.5 十六进制查看器的用法

三种打开方式（查看器为模态无关的独立窗口，可同时开多个；重复打开同一文件会复用已有窗口）：

1. **右键文件 →“打开方式 → 十六进制查看器”**：任意扩展名的文件都有这一项（另一个选项“系统默认程序”仍按系统关联打开）。
2. **右键文件 →“插件 → 用十六进制查看器打开”**：只选中一个文件时显示，一步直达。
3. **菜单“工具 → 十六进制查看器 → 打开文件…”**（或工具栏“十六进制”按钮）：弹出文件选择框，起始目录为当前面板目录。

查看器界面：

- 每行 16 字节：左侧 8 位十六进制偏移，中间十六进制字节（第 8 字节后多一个空格），右侧字符列（不可打印字符显示为 `.`）；
- 顶部按钮：`首页`、`上一页`、`下一页`、`末页`（也可用 `PageUp` / `PageDown` 翻页、`Alt+Home` / `Alt+End` 跳首末页）；
- `跳到偏移` 输入十六进制偏移（如 `1A2B` 或 `0x1A2B`）后回车或点“跳转”，跳到包含该偏移的页；输入非法给出提示，超出文件大小时提示并跳到末页；
- `每页` 下拉可选 512 B / 1 KiB / 2 KiB / 4 KiB / 8 KiB（默认 4 KiB，即 256 行）；
- `打开其它文件…` 可在当前窗口换一个文件；路径栏显示文件大小与字节数；底部状态栏显示页码、页起始偏移与每页大小；
- 查看器按页 `seek + read`，不会把整个文件读入内存，打开几 GB 的文件同样很快；文件在查看期间被删除或无权读取时会弹出中文提示并关闭窗口。

说明：该打开方式的 `priority=-10`，因此它**只作为备选**出现在“打开方式”菜单里，不会劫持双击（双击 `.exe/.bin/.dll` 仍由系统默认程序打开）。如果希望某个扩展名默认用十六进制打开，把 `plugins/hex_viewer/plugin.py` 里的 `priority=-10` 改成 `0` 即可（之后重启，或在插件管理里“重新加载”）。

### 6.6 十六进制编辑器（可改字节）

与“十六进制查看器”并存：查看器按页只读、适合几个 GB 的文件；编辑器按需读取可见行，可以真正改字节。

打开方式：

1. 菜单“工具 → 十六进制编辑器 → 打开文件…”；
2. 工具栏“HEX 编辑”按钮；
3. 右键文件 →“插件 → 用十六进制编辑器打开”（只选中一个文件时出现）；
4. 右键文件 →“打开方式 → 十六进制编辑器”；
5. `Ctrl+Alt+H`（对当前选中的单个文件）。

界面与操作：

- 每行 16 字节，左侧偏移、中间十六进制、右侧 ASCII；点击或方向键移动光标，`Home` / `End` 行首行尾，`PageUp` / `PageDown` 翻页。
- 默认**只读**，按 `Ctrl+E`（或点“编辑模式”）解锁；解锁后直接输入十六进制数字覆盖当前字节：先输高半字节（光标处显示 `A_`），再输低半字节即完成，光标自动前进。
- 修改过的字节以警示色显示，标题栏出现 `*`，底部状态栏显示“修改 N 处”。
- `Ctrl+Z` / `Ctrl+Y` 撤销 / 重做（撤销栈上限 5 万条）；想整体放弃修改，直接关闭窗口并在提示里选“放弃”，或保存前用“另存为”保留副本。
- 保存（`Ctrl+S`）：先在同目录生成 `原文件名.bak`，再把结果写入 `原文件名.axnew`，最后原子替换原文件；保存前弹确认框，`.exe/.dll/.sys` 等可执行文件会额外提醒风险。
- `另存为…`（`Ctrl+Shift+S`）：把当前内容写到新文件，原文件保持不变，之后编辑目标切换为新文件。
- 查找（`Ctrl+F`）：模式可选“文本”或“十六进制”（`48 65 6C`、`0x48 0x65`、`48656C` 均可），文本模式可选区分大小写，`F3` / `Shift+F3` 下一个 / 上一个，到末尾自动回绕并提示。
- 跳转（`Ctrl+G`）：输入十六进制偏移，超出文件大小时跳到末尾并提示。
- `SHA-256` 按钮：计算当前内容（含未保存修改）的指纹，便于核对。
- 单文件上限 **64 MB**，超过后只能查看、不能进入编辑模式。

限制：只支持“覆盖单字节”，**不做插入 / 删除字节**（会改变文件长度，容易破坏 exe、图片、数据库）；没有多字节选择与批量替换。

### 6.7 FTP 远程管理

菜单“工具 → FTP 远程管理 → 打开 FTP 面板…”，或工具栏“FTP”按钮。

- 顶部填写主机（域名或 IP）、端口（默认 21）、用户名、密码后点“连接”。匿名服务器可只填主机。
- 登录成功后列出当前目录，“名称 / 大小 / 修改时间”可点表头排序；双击文件夹进入，双击文件直接下载；路径栏输入路径回车即跳转，“上级”“刷新”随时可用。
- **下载**：选中若干远程文件 →“下载到当前目录”，文件落到文件面板**当前活动面板**所在目录；同名文件自动改名为 `xxx (1).ext`，不会覆盖。下载先写 `.part`，完成后再改名。
- **上传**：“上传文件…”选择本地文件，上传到当前远程目录。
- **新建文件夹 / 重命名 / 删除**：删除前弹出确认框并列出名称；删除文件夹要求远程目录为空（FTP 语义）。
- 传输时底部出现进度条与“取消”按钮；取消后不留残缺文件（本地 `.part` 会被删除，远程上传可能留下不完整文件，需手动清理）。
- 文件名编码：优先 UTF-8，服务器不支持时自动改用 GBK（状态栏显示实际编码）。
- 所有网络操作都在**单线程池**里串行执行，连接慢或传输大文件时界面不会卡住；密码只保存在本次会话内存中，不写入配置文件。

限制：仅普通 FTP（不支持 FTPS / SFTP），不支持断点续传、被动 / 主动模式切换（默认被动）、不支持一次性下载整个目录树。

### 6.8 「此电脑」磁盘总览与管理员提示

**进入方式**：左面板启动即为「此电脑」；任意面板点导航条最左侧的磁盘按钮、按 `Alt+Home`，或菜单“查看 → 此电脑（磁盘列表）”。

- 每个分区一张卡片：左侧为磁盘图标，标题是“卷标 (盘符)”，右上角显示文件系统与空闲百分比；下方占用条按已用比例填充，再下面是“可用 X / 共 Y”。
- 颜色分级（`core/drive_utils.py`）：剩余 ≥ 15% 为蓝色；不足 15% 变橙色并提示“空间偏紧”；不足 5% **或** 不足 2 GB 变红，条内直接写“！空间即将用完”，容量文字也转为红色加粗。
- 点击卡片即进入对应分区，卡片会随窗口宽度自动排成 1～N 列；`F5` 或工具栏刷新会重新读取容量。
- 「此电脑」视图里没有“当前文件夹”，因此粘贴、新建文件夹、跨面板复制 / 移动会提示“请先进入一个磁盘”；搜索会提示不支持。
- 启动策略：左侧面板每次启动固定回到「此电脑」，右侧面板恢复上次目录（目录已不存在则回退到默认起始目录）。左侧所以不再记忆浏览路径。

**管理员提示**：`core/runtime_info.py` 用 `IsUserAnAdmin`（Windows）或 `geteuid()==0`（类 Unix）判断；命中时在主窗口顶部插入一条可关闭的提示条，并写一条日志、状态栏提示一次。提示条不写入配置文件，下次启动重新判断。

---

## 7. 后续扩展方向（未在本阶段实现）

- HTTP 客户端（配合自建的 Flask 服务端）、SFTP（paramiko）、FTPS、断点续传
- 字体信息查看（fonttools）
- EXE / PE 基础信息，APK 基础信息（只读解析，不做重打包与 DEX 修改）
- 音频、视频播放（需 PyQt6-QtMultimedia）
- 点 9 图片查看与拉伸预览、PNG 转点 9（草案生成）
- 检查更新（GitHub Releases）
- 文件对比、批量重命名、重复文件查找、目录同步
- 十六进制编辑的插入 / 删除字节、多字节选择与批量替换

v0.2 落地了「快速预览、文本编辑、压缩包预览、SQLite 查看」，v0.3 落地了「十六进制编辑、FTP 客户端」，v0.4 落地了「此电脑磁盘总览、空间告警、管理员提示、左右面板不同启动策略」，对应实现分别在 `plugins/` 与 `core/`、`ui/` 下，开发顺序与后续批次见根目录 `ROADMAP.md`。

本阶段**不包含** APK 反编译、签名、DEX 转 Java、FFmpeg 转码等需要外部工具的功能；基础文件操作全部由 Python 标准库（`pathlib`、`shutil`、`os`）完成，不调用外部程序。

---

## 8. 已知限制与说明

- 本项目在 Linux 沙箱中以 offscreen 模式完成了核心单元测试（23 项）、界面端到端测试（29 项）、插件系统测试（31 项）与错误提示/拖放测试（11 项）；**Windows 实机上的盘符枚举、`%APPDATA%` 路径、`\\?\` 长路径、隐藏属性、文件占用（winerror 32/33）提示等代码路径为按 Windows 语义编写，尚未在真实 Windows 上逐项实测**，如遇问题请反馈日志。
- v0.2 的四个新插件、v0.3 的十六进制编辑器与 FTP 面板、v0.4 的磁盘总览与管理员提示已在 Windows 上以 offscreen 方式做过冒烟验证（离屏启动主窗口、打开 GB18030 文本并保存、加载 PNG 预览、解包含 `../` 条目的 zip、只读拦截 SQLite 写入后再切换可编辑写入、HEX 窗口渲染与字节覆盖、FTP 窗口渲染与列表填充、左面板启动即「此电脑」/右面板恢复上次目录、磁盘卡片与红色告警条渲染、管理员提示条位置与关闭），但**真实鼠标交互与高 DPI 下的界面细节仍建议手工过一遍**（见 4.2 第 13–23 步）。
- 十六进制编辑器单文件上限 64 MB（超出只读）；只做单字节覆盖，不支持插入 / 删除字节。修改二进制文件（尤其 exe / dll / 图片 / 数据库）可能导致文件不可用，请先改副本。
- FTP 仅支持普通 FTP，密码不写入配置文件；上传中断时远程可能留下不完整文件。
- 文本编辑器默认只读、单文件上限 12 MB；超过请用十六进制查看器。图片预览解码上限 4096 px 长边、文件上限 256 MB。
- 压缩包提取走后台任务，可取消；不支持加密压缩包与 7z（7z 需要额外安装 py7zr，本版未接入）。
- SQLite 默认 `mode=ro` 只读打开；写入模式会锁定文件，其他程序同时写入时会提示“数据库被其他程序占用”。
- 本阶段的删除为**永久删除**（确认框会明确提示“删除后无法从回收站恢复”），不经过回收站；删除在后台线程执行并可取消，删除失败的项目会逐条给出中文原因。后续版本可再增加“移入回收站”选项。
- 复制/移动采用后台线程分块（1 MiB）读写，取消在块边界生效；跨盘移动会先复制再删除源，空间不足时会给出中文提示并回滚已复制的目标。
- 磁盘卡片通过 `shutil.disk_usage` 读取容量，网络驱动器或已断开的映射盘可能读取较慢或显示“无法读取容量”；卷标与文件系统只在 Windows 上读取，其他平台用“磁盘”占位。
- 空间告警阈值固定为剩余 5% / 15% 或 2 GB，暂不提供自定义；卡片不做实时监控，需要手动刷新（`F5`）。
- 「此电脑」视图不是文件列表，不能直接在其上粘贴、新建文件夹或作为跨面板操作的目标；需要先进入一个磁盘。
- 管理员提示只根据启动权限判断，不做任何提权动作；以管理员运行时删除系统目录仍可能被系统拒绝，错误会照常提示。
- 搜索为实时递归遍历，不建立索引；超大目录建议缩小搜索范围。
