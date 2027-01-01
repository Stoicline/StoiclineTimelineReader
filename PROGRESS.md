当前工作目录为 StoiclineTimelineReader。桌面和命令行共用本地识别引擎。

Windows x64 Beta 1 发行构建通过。构建提交 70b87c40ac7bf89a9e081c401d94b341a16ebd4c，Actions #7。产物含发行 ZIP 与 SHA256SUMS。完整解压后启动 StoiclineTimelineReader.exe，需要系统 WebView2。尚未做 Windows 图形界面人工验收。
2026-12-27 [V1.6 Beta 1 预发布](https://github.com/Stoicline/StoiclineTimelineReader/releases/tag/v1.6.0-beta.1) 已发布，附 Windows x64、macOS ARM64 玩家包和 SHA256SUMS。
开发分支 tlreader-dev。首次七片回归 258 条记录的时间、场次、槽位和状态与原版一致，确认 194 条中 99 条读到技能费用。继续跟踪费用覆盖率和线上视频导入。
开发构建已下载至 ../tl/builds，七片最终回归和本地网络夹具验证完成。尚未验证公网 B站下载与跨机 GUI。

2027-01-01 已完成卡费、槽容量和侧边填充适配的源码修改。111 项 Python 测试通过，播放器测试正常退出。七片明细见 docs/layout-regression.md。未重新打包桌面版。
2027-01-01 原片已复测。加入显示矩阵转正及双侧边缘复核，完整输出见 ../tl/layout/stable，尚未重新打包。
2027-01-01 小字号时钟修正，七片回归无事件退化。详见 docs/clock-followup.md。
