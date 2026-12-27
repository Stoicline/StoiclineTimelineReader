2026-12-27 10:51:56 +0800 更名后 101 项单元测试通过。未重新构建发行包。

2026-12-27 北京时间。Windows Actions #5 修正缩进后抓取栈，run-1 超时前主线程在 NumPy multiarray 原生模块加载，监控线程在标准输入阻塞读，未到 CLI main。#6 改用独立进程句柄，Windows 标准输入设为 DEVNULL，stderr 使用重复句柄，恢复 windowed。101 测试与全部冒烟用例通过，上传因路径含 .. 失败。#7 改用工作区内 release 目录。Mac ARM64 101 项通过，源码 Worker 验证无效输入、正常分析和父管道 EOF 退出码 130。没有变更识别代码。诊断定位到并发标准输入读取与扩展加载，未获取原生锁级调用栈。

2026-12-27 15:20 北京时间。[Actions #7](https://github.com/Stoicline/StoiclineTimelineReader/actions/runs/52074171164) 成功。Windows 101 项通过，run-1 正常拒绝无效输入、run-2 取消、run-3 正常分析。235 字符路径，6 秒合成视频 2 条事件与源码一致。耗时 0.775 秒，工作进程峰值 100118528 字节。内层 StoiclineTimelineReader-V1.6-Beta1-Windows-x64.zip SHA256 为 1f44dde05e999f56f3ab5341580293c9a45e2f0765b8b8af6db2ced7a783c099。上传成功，Actions 保留 7 天。
本地回读验证外层和内层 SHA256、ZIP 完整性、AMD64 GUI 可执行文件、网页与四份模板。校验清单在本地转换为 LF 换行，发行 ZIP 未改动。
2026-12-27 15:49 北京时间。首轮 lipo 参数顺序错误，修正后 Actions 52076583967 通过。macOS ARM64 101 项及打包冒烟均通过。复用已校验的 Windows #7，发布后下载两包复算 SHA256 一致。未实测外部玩家设备上的签名拦截和界面。
2026-12-27 开发版第一轮。106 项单测通过，Node 播放器测试通过。浏览器验证自动暂停、空格及 Enter，修复高亮与编辑器错位。隔离 MP4 服务验证下载、自动分析和自动清理。未上传用户反馈。
