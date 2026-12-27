# StoiclineTimelineReader

[下载 V1.6 Beta 1 玩家版和校验值](https://github.com/Stoicline/StoiclineTimelineReader/releases/tag/v1.6.0-beta.1) · Windows x64 与 macOS ARM64
《蔚蓝档案》总力战和大决战录像的离线技能轴提取与人工复核工具。当前为 V1.6 Beta 1 开发源码。

从本地录像识别技能释放、卡槽、游戏倒计时与费用，支持视频回放、手动修正、补录、撤销、导出 CSV、Markdown 和 JSON。估计扣费与卡牌标价分开记录。自动识别可能漏检或误判，请核对待复核事件。

## 从源码运行

使用 Python 3.11 或更高版本，建议在独立虚拟环境中运行。

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python review.py
```

Windows PowerShell 将激活命令替换为 `.\.venv\Scripts\Activate.ps1`。桌面开发版需另装 `python -m pip install -r packaging/requirements.txt`，然后执行 `python desktop.py`。

```sh
stoiclinetimelinereader analyze raid.mp4 --output results
python -m unittest discover
```

[玩家说明](packaging/玩家说明.txt) · [桌面构建与反馈格式](docs/beta1.md)

仅在本机分析，不调用在线 AI。反馈包由玩家自行导出，不会自动发送。分享前请检查截图或自选片段中的个人信息。此仓库不包含开发录像和私人复核记录。
