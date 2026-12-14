# Levi Extract

**TVBox 接口本地包提取器** —— 一键把 TVBox 接口配置（JSON）引用的全部本地资源下载下来，生成可直接导入 TVBox 的离线本地包。

支持 **Windows** 与 **macOS** 双平台。

---

## 软件简介

只需填入一个 TVBox 接口配置（JSON）的链接地址，Levi Extract 就会自动：

1. 下载该配置引用的全部本地资源（jar / 直播源 / 节目单 / 图片 / 静态资源等）；
2. 逐个请求每个站点的接口，保存为 JSON 快照；
3. 把配置中的远程地址改写为本地相对路径；
4. 生成可以直接导入 TVBox 的完整本地包，并可选打包为 ZIP。

---

## 下载安装

| 平台 | 安装包 | 说明 |
|------|--------|------|
| 🪟 Windows | [`Levi Extract.exe`](https://github.com/yanliwei23/Levi-Extract/releases/latest/download/Levi%20Extract.exe) | 单文件绿色版，双击即用，无需安装 |
| 🍎 macOS | [`Levi Extract-1.1.0-macOS-arm64.dmg`](https://github.com/yanliwei23/Levi-Extract/releases/latest/download/Levi%20Extract-1.1.0-macOS-arm64.dmg) | 挂载后把 App 拖入「应用程序」即可 |

> 全部历史版本与安装包请在 [Releases](https://github.com/yanliwei23/Levi-Extract/releases) 页面下载。

### macOS 首次打开提示

macOS 版本未做 Apple 开发者签名，首次打开如系统提示「无法验证开发者」：

1. 右键点击（或按住 Control 点击）App 图标 → 选择「打开」；
2. 在弹出的对话框中再次点击「打开」即可。

---

## 使用方法

1. 启动软件；
2. 在「接口地址」中粘贴配置 JSON 的链接，例如：
   ```
   https://example.com/tvbox/config.json
   ```
   也可以填写本地文件地址：`file:///C:/tvbox/config.json`（Windows）或 `file:///Users/xxx/config.json`（macOS）
3. 选择「输出目录」。留空时：
   - Windows：保存到软件所在目录下的 `output` 文件夹；
   - macOS：保存到 `文稿/Levi Extract/output` 文件夹。
4. 根据需要调整超时、并发数、单文件大小上限；
5. 点击「开始提取」，等待日志显示完成；
6. 提取完成后会生成：
   - 一个以 `配置名+时间戳` 命名的文件夹（完整本地包）
   - 一个同名的 `.zip` 压缩包
   点击「打开输出目录」即可查看。

---

## 输出目录结构

```
<配置名>_<时间>/
├─ config.json          已本地化的配置，可直接导入 TVBox
├─ config.original.json 原始接口配置备份
├─ 提取报告.txt          下载明细、失败项、跳过的在线接口
├─ api/                 每个站点接口返回的 JSON 快照（关键文件）
├─ jar/                 爬虫扩展 JAR 包（spider）
├─ live/                直播源 txt / m3u
├─ epg/                 节目单 xml / gz
├─ image/               壁纸与台标
├─ config/              配置类 json 文件
├─ static/              js / css 静态资源
└─ other/               其他资源
```

---

## 提取规则

- **会下载**：配置中所有以 `.jar / .txt / .m3u / .m3u8 / .json / .xml / .gz / .png / .jpg / .webp / .gif / .js / .css` 等文件后缀结尾的地址（含相对路径，会自动基于接口地址解析）。
- **接口 JSON 快照**：每个站点的 `sites[].api`（以及 `search`）通常没有文件后缀，但返回的正是该接口必需的 JSON 数据。软件会逐个请求并保存到 `api/` 目录，同时把 `config.json` 里的地址改写为 `./api/xxx.json`。只有返回合法 JSON 的响应才会保存。
- **会跳过**：与站点数据无关的其他在线地址（例如解析服务 `jx?url=`），它们会原样保留在生成的 `config.json` 中。
- **MD5 校验**：spider 地址中若带 `;md5;校验值`，下载后会自动校验并记录结果。
- **相对路径**：如 `./jar/spider.jar` 会基于接口地址自动补全。

---

## 仓库结构

```
.
├─ win版/                     # Windows 版
│  ├─ Levi Extract.exe        # 主程序（单文件，双击运行）
│  ├─ app.ico                 # 软件图标
│  ├─ src/main.py             # 图形界面源码
│  ├─ src/extractor.py        # 提取核心源码
│  ├─ Levi Extract.spec       # PyInstaller 打包配置
│  ├─ build_exe.bat           # 重新打包脚本
│  ├─ requirements.txt        # Python 依赖
│  └─ 使用说明.txt
│
└─ Mac版/                     # macOS 版（Apple Silicon / arm64）
   ├─ Levi Extract-1.1.0-macOS-arm64.dmg  # 安装盘
   ├─ src/main.py             # 图形界面源码（Apple UI 风格）
   ├─ src/extractor.py        # 提取核心源码（与 Windows 版一致）
   ├─ Levi Extract.spec       # PyInstaller 打包配置
   ├─ make_dmg.sh             # DMG 制作脚本
   ├─ build_assets/           # 图标资源（.icns）
   └─ 使用说明.txt
```

> 两版共用同一套提取核心逻辑 `extractor.py`，功能完全等价。
> macOS 版界面按 Apple 人机界面指南（HIG）重新设计：原生字体、跟随系统浅色/深色模式、Apple 蓝主按钮、圆角卡片、原生标题栏与 Dock 图标。

---

## 从源码重新打包

### Windows

```bat
:: 安装依赖
pip install -r requirements.txt

:: 打包（生成 exe 到 dist 目录）
build_exe.bat
```

### macOS（Apple Silicon）

```bash
cd "Mac版"
python3 -m venv venv
./venv/bin/python -m pip install "PySide6>=6.8" "requests>=2.31" pyinstaller pillow
export PYINSTALLER_CONFIG_DIR="$(pwd)/.pyinstaller_cache"
./venv/bin/python -m PyInstaller --clean --noconfirm "Levi Extract.spec"
./make_dmg.sh
```

> macOS 版仅支持 Apple Silicon (arm64)。如需 Intel (x86_64) 版本，请在 Intel Mac 或 Rosetta 环境重新打包。

---

## 常见问题

**Q：提示「接口返回的内容不是 JSON 对象或数组」？**
A：请确认链接直接指向 JSON 文件。部分站点需要登录或鉴权参数，请复制浏览器里实际返回 JSON 的完整地址。

**Q：某些文件下载失败？**
A：请检查网络、增加超时时间、降低并发数。失败项会列在「提取报告.txt」中，其余文件不受影响。

**Q：生成的本地包怎么在电视上使用？**
A：把整个文件夹拷贝到电视/U盘，在 TVBox 的「配置地址」中选择文件夹内的 `config.json` 即可。

---

## 系统要求

| 平台 | 要求 |
|------|------|
| Windows | Windows 10 及以上（64 位） |
| macOS | macOS 11.0 及以上，Apple Silicon (arm64) |

---

## 许可证

作者：Levi Extract
