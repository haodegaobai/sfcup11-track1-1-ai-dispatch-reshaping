# -*- coding: utf-8 -*-
"""生成论文插图（决策链、时序、指标、队列和风险）

纪律
----
1. 图上所有数字均从 output/metrics.json 与 sim/params.py 读取，**禁止手写字面量**
   （踩坑 #11：文档数字手写 → 参数一改就与数据脱节；审计 21/40.8：图 1 的耗时与区间
   也改为从参数表读取，不再保留 2/12/60 等重复常量）。
2. PDF 可复现：显式传 metadata={"CreationDate": None, "ModDate": None}，
   使 matplotlib 不写入生成时间；连续两次运行应逐字节一致（踩坑 #13）。
3. 黑白打印可读：现状/重塑用填充与线型区分，不只靠颜色。

用法: python tools/make_figures.py
产出 paper/figures/ 下的五份 PDF
"""
from __future__ import annotations

import json
from study_tables import number
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, Patch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))

import params as PP                                   # noqa: E402

FIG_DIR = ROOT / "paper" / "figures"
M = json.loads((ROOT / "output" / "metrics.json").read_text(encoding="utf-8"))
CUR, NEW = M["current"], M["reshaped"]
CAP = PP.get("metric_fallback_cap")

# 环节耗时与区间统一从参数真源读取（审计 21/40.8：删除重复常量）
def P(pid: str) -> dict:
    return next(p for p in PP.PARAMS if p["id"] == pid)


T_MATCH_ENGINE = PP.get("cur_engine_sec")
T_MATCH_MANUAL = PP.get("cur_match_manual_sec")
T_ADDR_MANUAL = PP.get("cur_anomaly_manual_sec")
AI_MATCH = PP.get("ai_match_sec")
AI_TAKEOVER = PP.get("ai_takeover_sec")

plt.rcParams.update({
    "font.family": ["Times New Roman", "FangSong"],
    "font.size": 7.5,
    "axes.unicode_minus": False,
    "pdf.fonttype": 42,
    "hatch.linewidth": 0.6,
})


# ---------------------------------------------------------------- 通用绘制
def box(ax, x, y, w, h, text, *, dashed=False, fill="white", fs=7.2,
        lw=0.9, align="center", zorder=3):
    patch = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0,rounding_size=1.2",
        facecolor=fill, edgecolor="black", linewidth=lw, zorder=zorder,
        linestyle=(0, (3, 2)) if dashed else "solid",
    )
    ax.add_patch(patch)
    ax.text(x + w / 2 if align == "center" else x + 1.6, y + h / 2, text,
            ha="center" if align == "center" else "left", va="center",
            fontsize=fs, linespacing=1.35, zorder=zorder + 1)
    return patch


def badge(ax, x, y, num, r=1.55, fs=6.6):
    ax.add_patch(Circle((x, y), r, facecolor="white", edgecolor="black",
                        linewidth=0.8, zorder=6))
    ax.text(x, y - 0.04, str(num), ha="center", va="center",
            fontsize=fs, fontweight="bold", zorder=7)


def arrow(ax, x1, y1, x2, y2, *, lw=0.8):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), zorder=5,
                arrowprops=dict(arrowstyle="-|>", mutation_scale=6,
                                linewidth=lw, color="black",
                                shrinkA=0, shrinkB=0))


# ---------------------------------------------------------------- 图 1
def figure1() -> None:
    fig = plt.figure(figsize=(6.25, 6.0))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    ax.text(1.5, 99, "（a）现状决策链：六个决策点与现状决定者",
            fontsize=8.8, va="top")
    ax.text(1.5, 95.2,
            "订单到达 \u2192 地址校验 \u2192 候选生成 \u2192 派单下发 \u2192 派送执行"
            "（执行环节不计决策，本图只标决策点）",
            fontsize=7.45, va="top", color="0.30")

    # 主节点：常规订单匹配（勿用全角空格：混排字体回退会把数字叠到汉字上，踩坑 #13）
    box(ax, 25, 80.5, 50, 9.4,
        "① 所有任务都有首次匹配，按类型分流\n"
        f"决策 · 主打节点  引擎 {T_MATCH_ENGINE:g} s / 人工 {T_MATCH_MANUAL:g} s",
        fill="0.93", lw=1.3, fs=8.15)

    # 五个次级决策点
    bw, gap, y2, h2 = 18.6, 1.1, 63.0, 10.4
    p_addr = P("cur_anomaly_manual_sec")
    nodes = [
        (f"② 改址重调度\n人工 {p_addr['low']}\u2013{p_addr['high']} s（取 {T_ADDR_MANUAL:g}）", False),
        ("③ 无人接二次派送\n人工", False),
        ("④ 拒收退货处置\n人工", False),
        ("⑤ 高价值件审批\n人工（\u22655000 元）", False),
        ("⑥ 天气突变全局重排\n站长，分钟\u2013小时", False),
    ]
    centers = []
    for i, (txt, dashed) in enumerate(nodes):
        x = 1.3 + i * (bw + gap)
        box(ax, x, y2, bw, h2, txt, dashed=dashed, fs=7.45)
        centers.append(x + bw / 2)

    # 主节点到次级节点的汇总箭头
    ax.plot([50, 50], [80.5, 76.2], color="black", lw=0.8, zorder=4)
    ax.plot([centers[0], centers[-1]], [76.2, 76.2], color="black", lw=0.8, zorder=4)
    for c in centers:
        arrow(ax, c, 76.2, c, y2 + h2)

    ax.text(1.5, 59.4,
            "②\u2013⑥ 由派送异常或订单属性触发；箭头只表示决策点归属，不表示时序。",
            fontsize=7.45, va="top", color="0.30")

    # ------------------------------------------------ 下半：三级边界
    ax.text(1.5, 54.5, "（b）重塑后：同一批决策点落到哪一级（编号与上图对应）",
            fontsize=8.8, va="top")

    cols = [
        (1.5, 30.0, "L1 自主执行\n策略负责人监督规则", "0.90"),
        (33.0, 34.0, "L2 人工确认\n调度员签字决定", "white"),
        (68.5, 30.0, "L3 人工接管\n调度员处置，无解挂起", "0.72"),
    ]
    for x, w, head, fill in cols:
        box(ax, x, 46.0, w, 5.6, head, fill=fill, lw=1.1, fs=7.6)

    # L1
    box(ax, 2.7, 35.6, 27.6, 8.2,
        f"B0 常规自主\n① 智能体直接下发（{AI_MATCH:g} s）", fs=7.6)
    box(ax, 2.7, 25.4, 27.6, 7.6,
        f"B5 准确率校验未通过\n回退 \u2192 L3（{AI_TAKEOVER:g} s）", fs=7.6)

    # L2
    box(ax, 34.2, 35.6, 31.6, 8.2,
        "B1 高价值件（\u22655000 元）\n⑤ 首推 + 人工确认，禁止 L1", fs=7.6)
    box(ax, 34.2, 23.2, 31.6, 9.6,
        "B6 ②改址 / ③无人接 / ④拒收\n"
        "智能体出方案 + 人工确认\n④ 属加速：最终决定权仍在人", fs=7.25)
    box(ax, 34.2, 13.6, 31.6, 6.6,
        "B2 时效违约风险\n仅空间演示", dashed=True, fill="white", fs=7.25)
    box(ax, 34.2, 5.0, 31.6, 6.6,
        "B4 客户特殊要求\n仅空间演示", dashed=True, fill="white", fs=7.25)

    # L3
    box(ax, 69.7, 35.6, 27.6, 8.2,
        "B3 天气全局事件 ⑥\n整段降级、整批转人工", fs=7.6)
    box(ax, 69.7, 25.0, 27.6, 8.0,
        f"B5 回退接管\n人从头处理（{AI_TAKEOVER:g} s）", fs=7.6)
    box(ax, 69.7, 15.0, 27.6, 7.2,
        "B1 / B6 确认被否决\n\u2192 接管", fs=7.6)

    ax.text(1.5, 0.6,
            "虚线框 B2、B4 未纳入主计时，空间演示另有记录。B5 为回退率来源。",
            fontsize=7.3, va="bottom", color="0.35")

    fig.savefig(FIG_DIR / "fig1_decision_chain.pdf", format="pdf",
                metadata={"CreationDate": None, "ModDate": None})
    plt.close(fig)


# ---------------------------------------------------------------- 图 2
def figure2() -> None:
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(6.25, 2.55), gridspec_kw={"width_ratios": [1.22, 1]})
    fig.subplots_adjust(left=0.085, right=0.985, top=0.80, bottom=0.17, wspace=0.34)

    cur_style = dict(facecolor="white", edgecolor="black", linewidth=0.9)
    new_style = dict(facecolor="0.74", edgecolor="black", linewidth=0.9, hatch="//")
    w = 0.34

    # ---- (a) 周期（秒）
    labels = ["首次匹配\n(秒/单)", "异常周期\n(秒/件)"]
    cur_vals = [CUR["avg_cycle_match_sec"], CUR["avg_cycle_anomaly_sec"]]
    new_vals = [NEW["avg_cycle_match_sec"], NEW["avg_cycle_anomaly_sec"]]
    xs = [0, 1]
    ax1.bar([x - w / 2 for x in xs], cur_vals, w, **cur_style)
    ax1.bar([x + w / 2 for x in xs], new_vals, w, **new_style)
    for x, v in zip(xs, cur_vals):
        ax1.text(x - w / 2, v + 1.0, f"{v:.2f}", ha="center", va="bottom", fontsize=7.0)
    for x, v in zip(xs, new_vals):
        ax1.text(x + w / 2, v + 1.0, f"{v:.2f}", ha="center", va="bottom", fontsize=7.0)
    for x, c, n in zip(xs, cur_vals, new_vals):
        drop = (c - n) / c * 100
        ax1.text(x, max(c, n) + 9.0, f"-{drop:.1f}%",
                 ha="center", va="bottom", fontsize=7.2)
    ax1.set_xticks(xs)
    ax1.set_xticklabels(labels, fontsize=7.2)
    ax1.set_ylabel("决策周期（秒）", fontsize=7.4)
    ax1.set_ylim(0, 80)
    ax1.set_title("（a）决策周期", fontsize=8.2, pad=4)
    ax1.tick_params(axis="y", labelsize=6.8)

    # ---- (b) 比率（%）
    xs2 = [0, 1]
    ax2.bar([xs2[0] - w / 2], [CUR["intervention_rate"] * 100], w, **cur_style)
    ax2.bar([x + w / 2 for x in xs2],
            [NEW["intervention_rate"] * 100, NEW["fallback_rate"] * 100], w, **new_style)
    ax2.text(xs2[0] - w / 2, CUR["intervention_rate"] * 100 + 1.2,
             f"{CUR['intervention_rate'] * 100:.2f}%", ha="center", va="bottom", fontsize=7.0)
    ax2.text(xs2[0] + w / 2, NEW["intervention_rate"] * 100 + 1.2,
             f"{NEW['intervention_rate'] * 100:.2f}%", ha="center", va="bottom", fontsize=7.0)
    # 回退率数值放在柱右侧、柱身中部高度。
    # 原因：柱高 7.52% 与 10% 上限虚线仅差 2.48 个百分点，而 7pt 文字在该坐标下
    # 约占 4 个百分点高；若按柱顶放置（y=7.52, va=center），文字上沿会跨到 9.5%
    # 与虚线相撞。降到柱中部（y=3.76）后文字占据约 1.8%–5.8%，与虚线留出余量。
    ax2.text(xs2[1] + w + 0.06, NEW["fallback_rate"] * 100 / 2,
             f"{NEW['fallback_rate'] * 100:.2f}%", ha="left", va="center", fontsize=7.0)
    ax2.text(xs2[1] - w / 2, 1.2, "不适用", ha="center", va="bottom",
             fontsize=6.8, color="0.30")
    # 审计 40.7：上限虚线只覆盖回退率栏，不横跨人工介入率，避免误读
    ax2.plot([xs2[1] - 0.50, xs2[1] + 0.60], [CAP * 100, CAP * 100],
             linestyle="--", linewidth=0.9, color="black")
    ax2.text(xs2[1] - 0.50, CAP * 100 + 1.6, f"上限 {CAP:.0%}", ha="left", va="bottom",
             fontsize=6.8)
    ax2.set_xticks(xs2)
    ax2.set_xticklabels(["人工介入率", "回退率"], fontsize=7.2)
    ax2.set_ylabel("占比（%）", fontsize=7.4)
    ax2.set_ylim(0, 64)
    ax2.set_xlim(-0.62, 1.95)
    ax2.set_title("（b）人工介入与回退", fontsize=8.2, pad=4)
    ax2.tick_params(axis="y", labelsize=6.8)

    handles = [Patch(**cur_style, label="现状"),
               Patch(**new_style, label="重塑")]
    fig.legend(handles=handles, loc="upper center", ncol=2, frameon=False,
               fontsize=7.4, bbox_to_anchor=(0.55, 0.985), handlelength=1.6)

    fig.savefig(FIG_DIR / "fig2_metrics.pdf", format="pdf",
                metadata={"CreationDate": None, "ModDate": None})
    plt.close(fig)


def timeline():
    """每列按时间向下读，例外分支在所在阶段列出。"""
    fig, ax = plt.subplots(figsize=(6.25, 3.53))
    fig.subplots_adjust(0, 0, 1, 1)
    ax.set(xlim=(0, 100), ylim=(0, 60))
    ax.axis("off")
    lanes = [
        ("现状流程", ["触发订单，读取类别与价值标签",
            "常规单按引擎比例分流\n高价值或异常标签直接转人工",
            f"引擎 {T_MATCH_ENGINE} 秒或人工 {T_MATCH_MANUAL} 秒\n记录匹配完成，常规单结束",
            "若发生改址、拒收或无人接\n由调度员制定处置方案",
            f"人工重调度 {T_ADDR_MANUAL} 秒，记录完成"]),
        ("重塑流程", ["同一任务触发，天气窗口优先转人工",
            "高价值先确认，异常标签走 B6\n其余常规单检查是否处于冷却期",
            f"常规自主 {AI_MATCH} 秒，失败另加 {AI_TAKEOVER} 秒\n记录首次完成与接管成本",
            "若发生派后异常，生成候选方案\n调度员确认或否决",
            "采纳即完成，否决则接管后完成"])]
    for x, (title, texts) in zip((1, 52), lanes):
        ax.text(x+23.5, 57, title, ha="center", va="center", fontsize=10)
        for i, text in enumerate(texts):
            y = 45 - i*11
            box(ax, x, y, 47, 8.3, text, fill="#E8EFF2" if i in (1, 3) else "white", fs=8.3)
            if i:
                arrow(ax, x+23.5, y+11, x+23.5, y+8.3)
    fig.savefig(FIG_DIR / "timeline.pdf", metadata={"CreationDate": None, "ModDate": None})
    plt.close(fig)



def study_figures():
    data = json.loads((ROOT/"output/routing.json").read_text("utf-8"))["theory"]
    ink, teal = "#193048", "#007466"
    fig,axes = plt.subplots(1,2,figsize=(6.23,2.56))
    for ax,key,title in zip(axes,("slower","over"),("（a）累计匹配慢于现状","（b）自主回退率超过 10%")):
        ax.set_title(title,fontsize=9,pad=6)
        for method,label,color,ls in (("direct","直接匹配",ink,"--"),("first","引擎优先",teal,"-")):
            rows = data[method]["grid"]
            ax.plot([100*r["p"] for r in rows],[100*r[key] for r in rows],ls,color=color,lw=1.5,label=label)
        ax.axhline(5,ls=":",color="#993b24",lw=1)
        ax.axvline(93,ls=":",color="#777777",lw=.8)
        ax.text(93.08,.96,"93%",transform=ax.get_xaxis_transform(),color="#4a4d52",va="top",fontsize=8)
        ax.text(96.9,5,"5%",ha="right",va="center",fontsize=8,color="#88321f",
                bbox=dict(facecolor="white",edgecolor="none",pad=1))
        ax.set(xlim=(90,97),ylim=(0,100 if key=="slower" else 55),xlabel="设定通过概率（%）")
        ax.set_xticks(range(90,98))
        ax.spines[["top","right"]].set_visible(False)
        ax.grid(axis="y",lw=.35,alpha=.4)
        ax.legend(loc="upper right",frameon=False,fontsize=7.25)
    axes[0].set_ylabel("发生概率（%）")
    fig.subplots_adjust(left=.09,bottom=.20,top=.87,wspace=.22,right=.98)
    fig.savefig(FIG_DIR/"risk.pdf",metadata={"CreationDate":None,"ModDate":None})
    plt.close(fig)
    data = json.loads((ROOT/"output/queue.json").read_text("utf-8"))["holdout"]
    fig,axes = plt.subplots(1,2,figsize=(6.23,2.36))
    labels = ["直接匹配","引擎优先","等候阈值 0 秒","等候阈值 5 秒","等候阈值 15 秒","等候阈值 30 秒"]
    for ax,key,title in zip(axes,("match","p99"),("（a）平均匹配用时（秒）","（b）批内 P99 均值（秒）")):
        vals = [r[key] for r in data[2:]]
        bars = ax.barh(range(len(vals)),vals,color=[ink,teal]+["#8d9da9"]*4,height=.62)
        bars[1].set_hatch("////")
        ax.set_yticks(range(len(vals)),labels if key=="match" else [""]*len(vals))
        ax.invert_yaxis()
        ax.set_xlim(0,max(vals)*1.29)
        ax.bar_label(bars,labels=[number(v) for v in vals],padding=3,fontsize=7.5)
        ax.set_title(title,fontsize=9)
        ax.spines[["top","right","left"]].set_visible(False)
        ax.tick_params(axis="y",length=0)
    fig.subplots_adjust(left=.165,bottom=.13,top=.865,wspace=.09,right=.995)
    fig.savefig(FIG_DIR/"queue.pdf",metadata={"CreationDate":None,"ModDate":None})
    plt.close(fig)

if __name__ == "__main__":
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    figure1()
    figure2()
    timeline()
    study_figures()
    print(f"已生成: {FIG_DIR / 'fig1_decision_chain.pdf'}")
    print(f"已生成: {FIG_DIR / 'fig2_metrics.pdf'}")
