"""Draw the recovery sensitivity using only the archived simulation output."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

here = Path(__file__).resolve().parent
data = json.loads((here.parent/"upstream/output/metrics.json").read_text(encoding="utf8"))
base = data["current"]["avg_cycle_match_sec"]
first = data["reshaped"]["avg_cycle_match_sec"]
counts = data["reshaped"]["counts"]
n = counts["match_tasks"]
attempts = counts["autonomous_tasks"]
cost = data["reshaped"]["fallback_extra_sec"]/counts["fallback_tasks"]
threshold = (base-first)*n/(cost*attempts)
observed = counts["fallback_tasks"]/attempts

plt.rcParams.update({"font.family":"FangSong","font.size":10,"svg.hashsalt":"sfcup11"})
fig,ax=plt.subplots(figsize=(6,1.9),layout="constrained")
x=[0,.12]
recover=lambda rate: first+attempts*cost*rate/n
ax.plot(x,[recover(rate) for rate in x],color="#154955",lw=2,label="重塑匹配（含立即接管）")
ax.axhline(base,color="#4c5358",ls="--",label="现状匹配均值")
ax.plot(observed,recover(observed),"o",color="#154955")
ax.annotate("基准样本 7.52%",(observed,recover(observed)),xytext=(-80,-21),textcoords="offset points",
            arrowprops={"arrowstyle":"-","color":"#154955"})
ax.plot(threshold,base,"s",ms=4,color="#303030")
ax.annotate("持平 8.41%",(threshold,base),xytext=(2,10),textcoords="offset points")
ax.set(xlim=(0,.12),ylim=(0,11),ylabel="秒／单",xlabel="普通自主任务的回退率")
ax.xaxis.set_major_formatter(PercentFormatter(1,decimals=0))
ax.legend(loc="upper left",frameon=False,fontsize=8)
ax.spines[["top","right"]].set_visible(False)
fig.savefig(here/"recovery.svg",metadata={"Date":None})
