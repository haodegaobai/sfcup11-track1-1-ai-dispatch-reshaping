# 2026-12-16 工程复审与论文

审计对象为 [c2388a8](https://github.com/haodegaobai/sfcup11-track1-1-ai-dispatch-reshaping/tree/c2388a89351b6d92cbd8934579fb4ddd762b54a8)。[工程复审报告](工程复审报告.md)中的发现按该版本记录。[论文 PDF](顺丰末端收派调度论文.pdf)和[可编辑稿](paper/paper.typ)对应同一次实验。仓库后续整改及当前口径见[踩坑日志第 14 项](../../docs/踩坑日志.md)。

复审脚本在 90% 准确率档使用决策种子 20261127 至 20262126，得到 486/1000 次超限。整改版 `tools/sensitivity.py` 使用种子 0 至 999，并报告 489/1000。对照结果时应同时注明代码版本与种子集合。

从仓库根目录运行以下命令可生成包含论文和全部复现实验材料的 ZIP。脚本从本地 Git 历史读取受审版本，在临时目录运行，输出文件写入当前目录。浅克隆若缺少该提交，可先运行 `git fetch --unshallow origin`。

```sh
python -m pip install -r reviews/2026-12-16/requirements.txt
python reviews/2026-12-16/build_bundle.py
```

ZIP 解压后的步骤见[复现说明](复现说明.md)。单独运行本地指派演示只需要 Python 标准库。

```sh
python reviews/2026-12-16/dispatch_demo.py --decision reject --takeover R3
```
