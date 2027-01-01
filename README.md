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

## Stoic TLReader 开发版

桌面及网页显示名改为 Stoic TLReader。仓库、模块、应用文件名和旧用户数据路径继续使用兼容名称。已发布 Beta 1 不会自动升级。

- 播放时跟随视频位置，高亮当前事件。开启「到达事件暂停」后按空格恢复。拖动、滚动或编辑时避免抢焦点。编辑框内 Enter 保存，空格用于输入。
- CSV 优先看 axis_time 和 axis_time_source。实读保留原读数，推断只显示整秒，原始 game_remaining_time 和视频时间保留用于诊断。不同场次、暂停和遮挡边界不跨越插值。
- skill_cost 优先采用人工修订，否则采用释放前同槽卡面或零费标记。费用待核时查看原片。原有 estimated_actual_cost 为旧费用条估算或人工值。rail_capacity 为槽几何观测，不确定时为空。
- 可选在线导入通过 `python -m pip install -e '.[online]'` 安装，桌面构建已包含依赖。仅导入有权使用的公开录像，不提供账号、付费或 DRM 绕过。在线请求会访问对应视频站点。请勿粘贴不可信的链接和带密钥的代理地址。本地文件分析不需要网络。
- 测试使用 `python -m unittest discover` 和 `node tests/player.cjs`。Node 仅用于开发测试。

### 带侧边填充的录像

分析器会在多帧中检查两侧的低纹理填充和对称边界。卡费优先读取释放前同一槽位的数字，选中时也会向上查找。槽容量根据分隔线、末端及同场附近的观测推断，支持半格。容量、费用条余额和卡面费用各自独立。读数不可靠时，请保留待复核状态并查看原片。

### 手机录屏和小字号倒计时

按视频显示旋转信息对齐播放器、识别和高清截图。对尺寸较小的倒计时，使用原片亮度数据重新查找首位数字，再用相邻读数复核。辅助识别对毫秒位有分歧时只保留秒。未识别到可靠时间时可通过视频时间定位并人工校正。旧分析结果不会自动改变，测试新版请新建分析。
