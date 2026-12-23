"""Build the three-size paper assets from audited main and ablation measurements."""

import json
import os
from pathlib import Path

# Keep plot metadata reproducible and use a non-interactive backend.
os.environ.setdefault("SOURCE_DATE_EPOCH", "0")
os.environ.setdefault("MPLCONFIGDIR", str(Path(".cache/matplotlib").resolve()))
os.environ.setdefault("XDG_CACHE_HOME", str(Path(".cache").resolve()))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import pymupdf
import typst
from PIL import Image

from waci.check_ablations import audit as audit_ablations
from waci.check_main import audit as audit_main
from waci.pilot import MIXES

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MAIN = Path("results/benchmark")
ABLATIONS = Path("results/local-ablations-100k")
METHODS = ("no_index", "naive", "mindexer", "autoindex", "WACI")
NAMES = ("Fixed only", "Naive", "Mindexer", "AutoIndex", "WACI")
WORKLOADS = ("Read-heavy", "Mixed", "Write-heavy")
VARIANTS = ("no-frequency", "no-esr", "no-budget", "no-write-penalty")
MIX_MARKS = (("o", "black"), ("s", "white"), ("^", "0.65"))
WIDTH = 3.5
DPI = 600


def inputs():
    """Never silently reuse a stale summary or mix the two sets of controls."""
    main = audit_main(MAIN / "main")
    ablations = audit_ablations(ABLATIONS)
    for report, path in [(main, MAIN / "main-100k.json"), (ablations, ABLATIONS / "summary.json")]:
        if report != json.loads(path.read_text()):
            raise ValueError(f"Raw data and {path} disagree. Check the audit before plotting.")
    budgets = set()
    for mix in MIXES:
        a, b = main["mixes"][mix], ablations["mixes"][mix]
        if a["plan_sha256"] != b["plan_sha256"] or main["environment"] != ablations["environment"]:
            raise ValueError(f"Different workloads or software in {mix}")
        path = Path(f"results/advisor/100k-{mix}/report.json")
        budgets.add(json.loads(path.read_text())["selection"]["budget_bytes"])
    budget_bytes, = budgets
    studies = [main["mixes"]]
    for size in ("500k", "1000k"):
        report = audit_main(MAIN / "main", size)
        if report != json.loads((MAIN / f"main-{size}.json").read_text()):
            raise ValueError(f"Stale {size} summary")
        if report["environment"] != main["environment"]:
            raise ValueError("Different software across sizes")
        studies.append(report["mixes"])
    return studies, ablations["mixes"], budget_bytes / 1_000_000


def marker(shape, fill):
    return dict(marker=shape, markerfacecolor=fill, markeredgecolor="black",
                markersize=4.8, markeredgewidth=.8, linestyle="none")


def mix_legend(ax):
    handles = [Line2D([], [], **marker(*pair)) for pair in MIX_MARKS]
    ax.figure.legend(handles, WORKLOADS, ncol=3, loc="upper center", borderaxespad=.1,
                     handlelength=1, handletextpad=.4, columnspacing=1.6)


def horizontal(labels, left, height):
    fig, ax = plt.subplots(figsize=(WIDTH, height))
    fig.subplots_adjust(left=left, right=.965, top=.843, bottom=.215)
    ax.set_yticks(range(len(labels)), labels)
    ax.set_ylim(len(labels) - .5, -.5)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0, pad=5)
    ax.grid(axis="x", color=".83", linewidth=.45)
    ax.set_axisbelow(True)
    mix_legend(ax)
    return fig, ax


def latency(main):
    fig, ax = horizontal(NAMES, .226, 2.03)
    ax.set_xscale("log", base=2)
    ax.set_xlim(.235, 18)
    ax.set_xticks([.25, .5, 1, 2, 4, 8, 16], ["0.25", "0.5", "1", "2", "4", "8", "16"])
    ax.set_xlabel("Mean latency per operation (ms, log scale)")
    for row, method in enumerate(METHODS):
        ax.axhline(row, color=".86", lw=.45, zorder=0)
        for mix, mark in zip(MIXES, MIX_MARKS):
            value = main[mix]["methods"][method]["latency_ms"]["mean"]
            ax.plot(value, row, **marker(*mark))
    ax.get_yticklabels()[-1].set_weight("bold")
    return fig


def storage(main, budget):
    # A separate panel for each mix avoids overlapping points at the same size.
    fig, axes = plt.subplots(1, 3, figsize=(WIDTH, 2.33), sharey=True)
    fig.subplots_adjust(left=.165, right=.979, top=.692, bottom=.196, wspace=.15)
    shapes = (("o", "white"), ("s", "white"), ("X", ".3"), ("^", "white"), ("D", "black"))
    for ax, mix, title in zip(axes, MIXES, WORKLOADS):
        ax.set_title(title, pad=4, fontsize=8.5)
        ax.set_xlim(-1.2, 15.7)
        ax.set_xticks([0, 5, 10, 15])
        ax.set_ylim(0, 18)
        ax.set_yticks([0, 4, 8, 12, 16])
        ax.grid(axis="y", color=".84", linewidth=.45)
        ax.axvline(budget, ls=(0, (3, 2)), color=".35", lw=.65)
        for method, mark in zip(METHODS, shapes):
            stats = main[mix]["methods"][method]
            ax.plot(stats["extra_index_mb"]["mean"], stats["speedup_vs_no_index"],
                    **marker(*mark))
    axes[0].set_ylabel("Speedup (×)")
    fig.supxlabel("Extra index storage (MB)", y=.015, fontsize=8.5)
    handles = [Line2D([], [], **marker(*pair)) for pair in shapes]
    fig.legend(handles, NAMES, ncol=3, loc="upper center", handlelength=1,
               borderaxespad=0, columnspacing=1.3, handletextpad=.4)
    return fig


def ablation(data):
    labels = ("Frequency", "ESR order", "Budget", "Write penalty")
    fig, ax = horizontal(labels, .262, 2.32)
    ax.set_xlabel("Change in mean latency vs. full WACI (%)")
    ax.set_xlim(-78, 78)
    ax.set_xticks([-60, -30, 0, 30, 60])
    ax.axvline(0, color=".25", lw=.7)
    for i in range(3):
        ax.axhline(i + .5, lw=.45, color=".83")
    for i, variant in enumerate(VARIANTS):
        for mix, mark, offset in zip(MIXES, MIX_MARKS, [-.26, 0, .26]):
            row = data[mix]["methods"]["WACI-" + variant]
            change = row["latency_change_pct_vs_full"]
            ax.hlines(i + offset, 0, change, color=".4", lw=.85)
            ax.plot(change, i + offset, **marker(*mark))
    return fig


def growth(studies):
    # Give each method its own row so close values remain distinguishable.
    fig, axes = plt.subplots(3, 1, figsize=(WIDTH, 4.58), sharex=True)
    fig.subplots_adjust(left=.226, right=.972, top=.885, bottom=.102, hspace=.39)
    handles = [Line2D([], [], **marker(*pair)) for pair in MIX_MARKS]
    fig.legend(handles, ("100k", "500k", "1M"), ncol=3, loc="upper center")
    for ax, mix, title in zip(axes, MIXES, WORKLOADS):
        ax.set_title(title, fontsize=9, pad=3)
        ax.set_xscale("log", base=2)
        ax.set_xlim(.23, 270)
        ax.set_yticks(range(5), NAMES)
        ax.set_ylim(4.55, -.55)
        ax.tick_params(axis="y", length=0, pad=5)
        ax.spines["left"].set_visible(False)
        ax.grid(axis="x", color=".84", linewidth=.45)
        ax.set_axisbelow(True)
        for row, method in enumerate(METHODS):
            vals = [study[mix]["methods"][method]["latency_ms"] for study in studies]
            ax.plot([v["mean"] for v in vals], [row]*3, lw=.65, color=".5")
            for value, mark in zip(vals, MIX_MARKS):
                ax.errorbar(value["mean"], row, xerr=value["sample_sd"],
                            ecolor="black", elinewidth=.8, capsize=2, **marker(*mark))
        ax.get_yticklabels()[-1].set_weight("bold")
    ticks = [.25, 1, 4, 16, 64, 256]
    axes[-1].set_xticks(ticks, [str(x) for x in ticks])
    axes[-1].set_xlabel("Mean latency per operation (ms, log scale)")
    return fig


def export(fig, name):
    for fmt in ("pdf", "svg", "png"):
        fig.savefig(HERE / f"{name}.{fmt}", dpi=DPI, facecolor="white")
    plt.close(fig)


def compile_pdf(name, table=None):
    options = {"sys_inputs": {"table": str(table)}} if table else {}
    source = HERE / ("tables.typ" if table else "results.typ")
    typst.compile(str(source), root=str(ROOT), output=str(HERE / f"{name}.pdf"),
                  timestamp=0, **options)
    with pymupdf.open(HERE / f"{name}.pdf") as doc:
        if len(doc) != (1 if table else 2):
            raise ValueError(f"Unexpected page break in {name}")
        if table:
            doc[0].get_pixmap(dpi=DPI).save(HERE / f"{name}.png")


def check_asset(name):
    with pymupdf.open(HERE / f"{name}.pdf") as doc:
        assert len(doc) == 1 and abs(doc[0].rect.width - WIDTH * 72) < .01
    with Image.open(HERE / f"{name}.png") as im:
        assert im.width == WIDTH * DPI and all(abs(x - DPI) < .1 for x in im.info["dpi"])
        assert im.convert("L").getextrema()[0] < 50


def build():
    studies, local, budget = inputs()
    main = studies[0]
    plt.rcParams.update({"font.family": "DejaVu Serif", "font.size": 8,
                         "axes.labelsize": 8.5, "axes.linewidth": .65,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "xtick.major.size": 2.5, "ytick.major.size": 2.5,
                         "legend.frameon": False, "pdf.fonttype": 42,
                         "svg.hashsalt": "waci-100k", "svg.fonttype": "path"})
    for name, fig in [("fig2-latency", latency(main)), ("fig3-storage", storage(main, budget)),
                      ("fig4-ablation", ablation(local)), ("fig5-growth", growth(studies))]:
        export(fig, name)
        check_asset(name)
    for n, name in enumerate(("table-I-main", "table-II-cost", "table-III-ablation",
                              "table-IV-500k", "table-V-1M", "table-VI-cost"), 1):
        compile_pdf(name, n)
        check_asset(name)
    compile_pdf("results")
    print("Verified 135 main and 45 ablation/control runs. Exported four figures, six tables and the results sheet.")


if __name__ == "__main__":
    build()
