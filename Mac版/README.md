# Levi Extract (macOS)

TVBox 接口本地包提取器 —— macOS 版。

将 Windows 版（PySide6 + requests）移植到 macOS，并重新设计为符合
Apple 人机界面指南（HIG）的界面：原生字体、跟随系统浅色/深色模式、
Apple 蓝 (#007aff) 主按钮、圆角卡片、原生标题栏与 Dock 图标。

## 文件清单

| 文件/目录 | 说明 |
|-----------|------|
| `Levi Extract-1.1.0-macOS-arm64.dmg` | **可直接安装的 DMG 安装盘**（最终交付物）|
| `dist/Levi Extract.app` | 打包好的 macOS 应用（DMG 的来源）|
| `src/main.py` | macOS 图形界面源码（Apple UI 风格）|
| `src/extractor.py` | 提取核心逻辑（与 Windows 版一致）|
| `Levi Extract.spec` | PyInstaller 打包配置 |
| `make_dmg.sh` | DMG 制作脚本 |
| `build_assets/` | 图标资源（由 win 版 app.ico 转换的 .icns）|
| `使用说明.txt` | 用户使用说明 |

## 重新打包

```bash
cd "Mac版"
python3 -m venv venv
./venv/bin/python -m pip install "PySide6>=6.8" "requests>=2.31" pyinstaller pillow
export PYINSTALLER_CONFIG_DIR="$(pwd)/.pyinstaller_cache"
./venv/bin/python -m PyInstaller --clean --noconfirm "Levi Extract.spec"
./make_dmg.sh
```

## 说明

- 仅支持 Apple Silicon (arm64)。如需 Intel (x86_64) 版本需在
  Intel Mac 或 Rosetta 环境重新打包。
- 应用未做 Apple 开发者签名/公证，首次打开需右键 → 打开绕过
  Gatekeeper（详见 `使用说明.txt`）。
- 提取核心 `extractor.py` 与 Windows 版完全一致，功能等价。
