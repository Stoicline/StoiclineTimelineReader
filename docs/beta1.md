# StoiclineTimelineReader V1.6 Beta 1 桌面测试版

玩家请看 packaging/玩家说明.txt。Mac 发行包解压后直接打开 StoiclineTimelineReader.app。构建源码包供开发者使用，不含 Windows EXE。

## 构建

开发机需要联网安装构建依赖。应用在运行时使用本机 WebView、随机回环端口和独立工作进程。识别、复核及导出均在本机处理。应用使用目录式 PyInstaller，内置 PyAV、OpenCV、NumPy、网页和四套 NPZ 资源。无需额外安装 FFmpeg 命令、Node 或 Python。

Windows 请在原生 x64 机器上安装 Python 3.13 x64 及 py 启动器，使用已有 Edge WebView2 Runtime 的系统。在 D 盘短路径或桌面解压源码，在项目根目录通过新 PowerShell 进程执行以下命令。

    powershell -NoProfile -File .\packaging\build-windows.ps1

脚本在源码旁的独立 StoicBuild 时间戳目录安装隔离环境、跑单测、构建、运行合成视频一致性和取消测试，压缩整个 dist/StoiclineTimelineReader，输出 SHA-256。成功后清理本次构建环境。失败时保留现场。已通过 Windows x64 Actions 构建和冒烟测试，须另验 WebView2、超长路径、中文选片和导出，不能把源码包作为 Windows 玩家版。

macOS Apple 芯片使用本机 ARM64 Python 3.14，从根目录执行下列命令。中间产物放在未同步的临时目录，防止文件同步系统添加的扩展属性妨碍签名。

    export STOIC_DIST="$(mktemp -d /private/tmp/StoiclineTimelineReader-build.XXXXXXXX)"
    python3 -m venv "$STOIC_DIST/env"
    source "$STOIC_DIST/env/bin/activate"
    python -m pip install --no-cache-dir -r packaging/requirements.txt
    python -m unittest discover
    python packaging/build.py
    bash packaging/release-mac.sh
    python packaging/smoke.py "$STOIC_DIST/dist/StoiclineTimelineReader.app/Contents/MacOS/StoiclineTimelineReader"

构建完成后从 STOIC_DIST 保存 ZIP 和校验值。可给 smoke.py 追加一条本地视频路径。Mac 使用临时签名，尚无 Developer ID 和公证，其他机器下载后可能被拦截。正式公开分发前还需复核第三方许可、签名和公证。

## 数据与反馈

Mac 记录在 ~/Library/Application Support/StoiclineTimelineReader，导出在 ~/Downloads/StoiclineTimelineReader。Windows 使用 LocalAppData 下的 StoiclineTimelineReader，若在 C 盘则优先使用桌面的 StoiclineTimelineReaderData/StoiclineTimelineReader，导出到其中的 Exports。应用保留原片路径以便回放，清理缓存仅清理未完成分析。导出使用独立时间戳文件名，避免系统保存对话框等待导致导出卡住。

反馈 ZIP 的 manifest.json 包含版本、机器架构、视频参数、性能及证据索引。predictions.json 和 reviewed.json 分别保存筛选字段后的原始与修订事件，changes.json 按序记录补录、修改和删除，progress.json 仅保留数字进度。按 event_id 追踪修订，人工补录可提示 FN，排除误检可提示 FP，修改时间或槽位需重新做严格一对一匹配。未复核部分不能计为 TP。只有用户完整复核并确认范围后才可统计相应范围的反馈指标。反馈不可充当独立验收标注。

默认不收原片、绝对路径、自由备注或音频。截图取右下 HUD，最多 32 张。用户主动勾选才导出所选事件附近最多约 4 秒的无声画面。分享前请自行检查截图及视频上的个人信息。没有自动上传。
