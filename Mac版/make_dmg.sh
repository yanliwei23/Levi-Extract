#!/bin/bash
# 制作 Levi Extract 的 macOS 可安装 DMG
set -euo pipefail

cd "$(dirname "$0")"

APP="dist/Levi Extract.app"
DMG_NAME="Levi Extract"
DMG_TMP="dmg_build"
DMG_FINAL="${DMG_NAME}-1.1.0-macOS-arm64.dmg"

echo "==> 清理旧文件"
rm -rf "$DMG_TMP" "$DMG_FINAL"
mkdir -p "$DMG_TMP"

echo "==> 复制 .app 到暂存目录"
cp -R "$APP" "$DMG_TMP/"

echo "==> 创建 Applications 快捷方式"
ln -s /Applications "$DMG_TMP/Applications"

echo "==> 生成 DMG（先无压缩，用于设置布局）"
hdiutil create -volname "Levi Extract" -srcfolder "$DMG_TMP" -ov -format UDRW "${DMG_TMP}.dmg" >/dev/null

echo "==> 挂载 DMG 以设置布局"
DEVICE=$(hdiutil attach -readwrite -noverify -noautoopen "${DMG_TMP}.dmg" | egrep '^/dev/' | sed 1q | awk '{print $1}')
echo "    挂载点设备: $DEVICE"

MOUNT="/Volumes/Levi Extract"

echo "==> 设置 Finder 布局"
osascript <<EOF
tell application "Finder"
    tell disk "Levi Extract"
        open
        set current view of container window to icon view
        set toolbar visible of container window to false
        set statusbar visible of container window to false
        set the bounds of container window to {100, 100, 640, 480}
        set theViewOptions to the icon view options of container window
        set arrangement of theViewOptions to not arranged
        set icon size of theViewOptions to 104
        set position of item "Levi Extract.app" of container window to {170, 180}
        set position of item "Applications" of container window to {430, 180}
        close
        open
        update without registering applications
        delay 1
        close
    end tell
end tell
EOF

echo "==> 卸载 DMG"
hdiutil detach "$DEVICE" >/dev/null

echo "==> 转换为压缩只读 DMG"
hdiutil convert "${DMG_TMP}.dmg" -format UDZO -imagekey zlib-level=9 -o "$DMG_FINAL" >/dev/null

echo "==> 清理"
rm -rf "$DMG_TMP" "${DMG_TMP}.dmg"

echo "==> 完成：$(pwd)/$DMG_FINAL"
ls -lh "$DMG_FINAL"
