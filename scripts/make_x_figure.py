
#!/usr/bin/env python3
"""Simple public-facing China vs US figures for social media (1600 x 900).

Usage: python scripts/make_x_figure.py
Chinese text needs a CJK font, such as Noto Sans CJK SC.
"""
from pathlib import Path
import os
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[1]
res = pd.read_csv(ROOT / "results" / "index_china_us_ratio.csv").set_index("weighting")
country = pd.read_csv(ROOT / "results" / "index_country.csv").set_index("code")
groups = [
    (float(country.loc["CN", "site_rate"]), float(country.loc["US", "site_rate"])),
    (float(res.loc["cites", "china_rate"]), float(res.loc["cites", "us_rate"])),
]

regular = ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
bold = ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"]

def font(paths, weight):
    custom = os.environ.get("CJK_FONT")
    for p in ([custom] if custom else []) + paths:
        if Path(p).exists():
            return font_manager.FontProperties(fname=p)
    return font_manager.FontProperties(family="Noto Sans CJK SC", weight=weight)

F = font(regular, "normal")
B = font(bold, "bold")

CN_COLOR = "#C2413B"
US_COLOR = "#2F6DB5"
BG = "#FFFFFF"
INK = "#17202A"
MUTED = "#4B5563"

TEXT = {
 "zh": dict(
   title="每 1 万篇医学论文里，有多少篇被查出数据疑似用随机数生成？",
   sub="考虑论文被引用次数后，差距缩小，但中国仍是美国的 4 倍多",
   cn="中国", us="美国",
   labels=["按论文篇数", "按引用数加权"],
   notes=["每篇论文算一篇", "被引用越多，所占分量越大"],
   ratio=["中国是美国的 5.6 倍", "中国是美国的 4.3 倍"],
   source="来源：Metascience Observatory RNG findings，563 篇论文；OpenAlex 引用数据，2026-12-31",
 ),
 "en": dict(
   title="Per 10,000 papers, how many were flagged for\nsuspected randomly generated data?",
   sub="Accounting for citations narrows the gap, but China's rate is still more than 4 times that of the US",
   cn="China", us="United States",
   labels=["Counting each paper", "Weighted by citations"],
   notes=["Every paper counts the same", "More-cited papers count more"],
   ratio=["China: 5.6× the US", "China: 4.3× the US"],
   source="Source: Metascience Observatory RNG findings (563 papers); OpenAlex citations, 2026-12-31",
 ),
}

for lang, t in TEXT.items():
    fig = plt.figure(figsize=(16, 9), dpi=100, facecolor=BG)
    def text(x, y, s, size, color=INK, strong=False, ha="left", va="center"):
        return fig.text(x, y, s, fontproperties=B if strong else F, fontsize=size * 0.72,
                        color=color, ha=ha, va=va, linespacing=1.18)

    if lang == "zh":
        text(0.055, 0.915, t["title"], 46, strong=True)
        text(0.055, 0.837, t["sub"], 30, MUTED)
    else:
        text(0.055, 0.905, "Per 10,000 papers, how many were flagged", 46, strong=True)
        text(0.055, 0.845, "for suspected randomly generated data?", 46, strong=True)
        text(0.055, 0.777, t["sub"], 27, MUTED)

    legend_y = 0.765 if lang == "zh" else 0.718
    handles = [Patch(facecolor=CN_COLOR, label=t["cn"]), Patch(facecolor=US_COLOR, label=t["us"])]
    legend_font = font_manager.FontProperties(fname=F.get_file(), size=28 * 0.72) if Path(F.get_file() or "").exists() else F
    fig.legend(handles=handles, loc="center left", bbox_to_anchor=(0.05, legend_y), ncol=2,
               frameon=False, prop=legend_font, labelcolor=INK, handlelength=1.1, columnspacing=1.8)

    top = 0.735 if lang == "zh" else 0.69
    ax = fig.add_axes([0.055, 0.295, 0.89, top - 0.295])
    ax.set_xlim(-0.5, 1.5)
    ax.set_ylim(0, 1.98)
    ax.axis("off")
    ax.axhline(0, color="#9CA3AF", lw=1.5)

    width = 0.23
    for i, (cn, us) in enumerate(groups):
        for sign, value, color in [(-1, cn, CN_COLOR), (1, us, US_COLOR)]:
            x = i + sign * (width / 2 + 0.015)
            ax.bar(x, value, width=width, color=color, zorder=3)
            ax.text(x, value + 0.06, f"{value:.2f}", ha="center", va="bottom",
                    fontproperties=B, fontsize=40 * 0.72, color=INK)
        center = 0.055 + 0.89 * (i + 0.5) / 2
        text(center, 0.253, t["labels"][i], 35, strong=True, ha="center")
        text(center, 0.205, t["ratio"][i], 30, INK, strong=True, ha="center")
        text(center, 0.162, t["notes"][i], 23, MUTED, ha="center")

    fig.add_artist(plt.Line2D([0.055, 0.945], [0.128, 0.128], transform=fig.transFigure,
                              color="#E5E7EB", lw=1.5))
    text(0.055, 0.087, t["source"], 21, MUTED)
    text(0.055, 0.044, "github.com/xshi19/citation-weighted-rng", 21, MUTED)
    out = ROOT / "figures" / f"x_simple_{lang}.png"
    fig.savefig(out, dpi=100, facecolor=BG)
    plt.close(fig)
    print(out)
