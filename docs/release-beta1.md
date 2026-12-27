《蔚蓝档案》总力战与大决战录像的离线技能轴提取、回放和人工复核工具。本版本供玩家测试，自动识别可能误判，请核对待复核事件。

## 下载和启动

在页面下方 Assets 中选择与你电脑对应的 ZIP，完整解压。无需安装 Python、FFmpeg 或 Node.js。请勿下载 Source code 源码包作为播放器。

- **Windows x64** 下载 `StoiclineTimelineReader-V1.6-Beta1-Windows-x64.zip`。保留整个文件夹，双击 `StoiclineTimelineReader.exe`。需要系统具备 WebView2 Runtime。
- **macOS Apple 芯片（M 系列）** 下载 `StoiclineTimelineReader-V1.6-Beta1-macOS-arm64.zip`。双击 `StoiclineTimelineReader.app`，不支持 Intel Mac。

测试版未做商业代码签名，Mac 仅有本地临时签名，未经过 Apple 公证。系统可能拦截启动。如遇拦截，请保留提示并反馈，无需关闭系统安全保护。

## 使用与反馈

1. 点击「选择录像」，推荐 H.264 MP4。点击「开始分析」，等待技能轴生成。
2. 点击事件回放，核对游戏剩余时间、卡槽和实际扣费。可标记取消、误检或补录漏检，再点击「保存复核」。
3. 导出 CSV、Markdown 或 JSON，窗口会显示保存位置。请保留原录像以便继续回放。
4. 如需反馈，先保存复核，再点击「导出测试反馈 ZIP」。默认不含原片，可主动附带当前事件附近的无声片段。程序不会自动上传，请检查截图、片段中的昵称和水印后再分享。反馈时请注明系统版本和复现步骤。

## SHA256

以下校验值对应下载后尚未解压的两个玩家 ZIP，也可下载 SHA256SUMS 文件。
