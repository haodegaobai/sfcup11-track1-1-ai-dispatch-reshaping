# 顺丰杯赛题 1.1　末端收派调度中的人机决策边界

[论文 PDF（11 页）](paper/main.pdf) · [LaTeX 源码](paper/main.tex) · [五指标及日志位置](docs/五指标表.md) · [整改与复现记录](docs/修复与复现.md) · [交付核对](docs/提交清单.md)

## 主要发现

固定同一批 1,000 个合成任务。常规单允许智能体直接下发，调度员保留高价值审批、异常确认和失败接管。93% 为模拟输入。所有周期为无排队处理时间，未使用真实订单训练或评测。

|指标|现状模拟|重塑原型|
|---|---:|---:|
|首次匹配，秒/单|7.310|1.520|
|计入回退的累计匹配，秒/单|7.310|6.695|
|累计匹配 P95，秒|12.0|76.5|
|异常周期均值 / P95，秒|60.00 / 60.0|27.75 / 91.5|
|人工介入|531/1000|151/1000|
|回退|不适用|69/918，7.52%|

主种子首次匹配缩短 79.2%，计回退后缩短 8.4%，尾部处理时间增加。10% 是团队容忍上限。若派后异常标签延迟可见，主种子累计匹配由现状 6.930 秒变为重塑 7.220 秒。固定样本更换 1,000 个决策种子，较慢次数由 47 增至 384，延迟组重塑均值仍为 6.771 秒。结果随信息条件与随机序列变化。

## 运行

在项目根目录执行。主表仅依赖 pandas。完整流程在 Windows、Python 3.12 下复验，使用仿宋和 Times New Roman。排版需要 Tectonic 或 XeLaTeX，初次编译可能下载宏包。

~~~bash
python -m pip install -r requirements.txt
python tools/reproduce.py
~~~

已有 PDF 时可用 python tools/reproduce.py --skip-paper 跳过制图和编译。只复算主表用 python tools/run_all.py。生成交付压缩包用 python tools/package_submission.py。独立复现包中同样提供这些命令。

## 核对顺序

1. [项目导读](docs/项目导读.md)和[参数依据](docs/参数取值决策表.md)解释输入和范围。
2. [决策链](docs/决策链现状.md)、[判定表](docs/重塑判定表.md)、[三级边界](docs/边界规则表.md)区分主模拟和独立演示。
3. [日志字段](docs/日志字段规范_v2.md)、[敏感性分析](docs/敏感性分析.md)及 output/ 中的 JSON 可与 logs/ 逐单核对。
4. 改址演示命令为 python reviews/2026-12-16/dispatch_demo.py --decision reject --takeover R3。独立千单空间演示用 python prototype/dispatch_replay.py。

## 版本说明

本版由 9b511ec 与 2061fe7 合并修订。以同一提交的 paper/main.pdf、源码、日志和 delivery/sfcup11-all.zip 为准。仓库中 docs/踩坑日志.md 第 1–16 条记录历史，旧验收 Word、reviews/ 下的历史论文及三审包对应各自的旧提交。历史发布标签 paper-20261217 与本稿无关。独立复现包仅保留本次运行所需材料。

[官方题面及参数附件](https://sfcup.szu.edu.cn/info/1019/2131.htm) · [官方问答](https://sfcup.szu.edu.cn/csrk/cjwt.htm)

仓库不随本版新增官方原始工作簿、赛题附件或账号信息。竞赛提交资格、作者信息及资料授权以队伍和主办方核实结果为准。
