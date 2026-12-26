# all 分支复审 ｜ d96e2f2

**建议先小修论文，再定稿。** 审批结果提前可见和联合风险推导已修复。52 项测试、210 个指定数值单元格、1,600 行队列和 244 组空间对照均通过。主样本全批节省 615 秒，但 918 单常规任务多耗 226 秒。建议先读报告第 3 节，补上节时来源和分节点数据。新增压力试验详见第 4 节。

[完整报告与逐处改法](论文全面复审报告_d96e2f2.md) · [20 项核对](材料覆盖核对.md) · [本次审计资料包](all分支论文复审证据_d96e2f2.zip) · [原论文](https://github.com/haodegaobai/sfcup11-track1-1-ai-dispatch-reshaping/blob/d96e2f2a7b9ab4211b034710544ff7f5ef891fdd/paper/main.pdf) · [上轮审计](../all分支论文审计_ed5b221/)

审计只向终审结果分支新增本目录，未改动原论文、代码及交付包。ZIP 含本轮报告、证据、脚本和校验清单。SHA256SUMS.txt 对包内除清单自身外的文件逐个校验，不包含 ZIP 自身。重跑产生的换行符、运行时间或系统路径可能不同，请先保留原包。

|主题|原始记录与可复核数据|
|---|---|
|原包重建|[全量日志](完整复跑.txt) · [28 文件哈希](复跑哈希.csv) · [逐格记录](仓库210格明细.csv) · [结果](论文证据复核.txt)|
|论文数字与结论|[联合风险](联合风险142点.csv) · [原校验函数反例](论文校验器反例.csv) · [补充复验](关键表述回归.txt) · [分节点指标](决策节点补表.csv)|
|节时来源|[主样本](主样本收益逐单.csv) · [2000 批对照](全批与常规归因2000行.csv) · [分解结果](匹配收益归因.txt)|
|队列|[上轮对照](上轮独立对照.csv) · [独立重放](队列独立复算1600行.csv) · [复核结果](队列复核结果.txt) · [新增情景](新增情景3200行.csv) · [汇总](新增情景汇总.csv)|
|空间与版面|[逐场景](空间对照244行.csv) · [改址触发条件](空间核算结果.txt) · [排版总览](排版总览.png) · [逐页预览](逐页预览/)|

## 复验方法

原仓库导出固定提交到 source，审计包解压到 audit，另在空目录 rerun 解压 source/delivery/sfcup11-all.zip。三个目录同级。需要完整仓库快照，论文证据脚本会用到独立交付包之外的 reviews/ed5b221/check_cells.py。上轮独立对照.csv 取自终审结果 5def6c9 下的队列对照.csv，字节一致。

本次环境为 Windows、Python 3.14.1、pandas 3.0.2、matplotlib 3.10.8、PyMuPDF 2.2、Tectonic、仿宋与 Times New Roman。字体绝对路径提示已保留在复跑记录中，跨机器重建应重查分页。以下 PowerShell 命令从三个目录的父目录执行。请在审计资料副本中运行，脚本会更新同名数据表。每条命令成功后再继续。

```powershell
Set-Location ./source
# 固定提交 d96e2f2a7b9ab4211b034710544ff7f5ef891fdd
$env:PYTHONUTF8 = '1'
python -m pip install -r requirements.txt
Push-Location ../rerun/sfcup11-all
python tools/package_submission.py --verify
python tools/reproduce.py
python tools/package_submission.py
python tools/package_submission.py --verify
Pop-Location
python ../audit/队列独立重放.py
python ../audit/匹配收益归因.py
python ../audit/空间独立重放.py
python ../audit/论文证据复核.py ../rerun/sfcup11-all
python ../audit/关键表述回归.py
```

请确认论文证据脚本末行显示已比较 28 份日志与结果、18 页 PDF。若输出提示缺少重建目录，则本次跨目录核对未执行。独立复算沿用模型假设，未引入真实站点标签。
