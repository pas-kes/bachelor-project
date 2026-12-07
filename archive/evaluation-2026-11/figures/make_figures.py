#!/usr/bin/env python3
"""Draw the figures of the documentation from the CSV files in `data/`.

Every figure is written as SVG (for the Markdown files) and as PNG (for places
that do not show SVG, for example a blog). Run `collect_data.py` first if the
measurements changed.

The colors follow one rule in all figures: A (legacy) is gray, B (split `Id`
in `std::vector<Id>` columns) is orange, C (D1 without the flag) is aqua and
D (split `Id` and split columns) is blue. A ratio below 1 is better than the
baseline, above 1 worse.
"""

import csv
from datetime import date, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"

SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
GRID = "#e4e3df"
COLOR = {"A": "#a3a29b", "B": "#eb6834", "C": "#1baf7a", "D": "#2a78d6"}
BETTER = "#2a78d6"
WORSE = "#e34948"
LABEL = {"A": "A  master, legacy (8 B per entry)",
         "B": "B  master, split Id in std::vector<Id> (16 B)",
         "C": "C  all of D1, flag off (8 B)",
         "D": "D  all of D1, split columns (9 B)"}

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.edgecolor": GRID,
    "axes.labelcolor": TEXT_2,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.titlecolor": TEXT,
    "xtick.color": TEXT_2,
    "ytick.color": TEXT_2,
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "savefig.facecolor": SURFACE,
    "legend.frameon": False,
    "svg.fonttype": "none",
})


def read(name):
    return list(csv.DictReader(open(DATA / name)))


def style(ax, grid_axis="x"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(GRID)
    ax.spines["bottom"].set_color(GRID)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def header(fig, title, text):
    """Title and subtitle at the top left of the figure, above the axes."""
    height = fig.get_size_inches()[1]
    fig.subplots_adjust(top=1 - 0.8 / height)
    fig._header = [
        fig.text(0.012, 1 - 0.12 / height, title, color=TEXT, fontsize=12.5,
                 fontweight="bold", ha="left", va="top"),
        fig.text(0.012, 1 - 0.42 / height, text, color=TEXT_2, fontsize=9.5,
                 ha="left", va="top")]


def save(fig, name):
    # Align the header with the leftmost tick label, which can lie left of
    # the figure origin.
    renderer = fig.canvas.get_renderer()
    left = min(ax.get_tightbbox(renderer).x0 for ax in fig.axes)
    for text in getattr(fig, "_header", []):
        text.set_x(left / fig.bbox.width)
    for ext in ("svg", "png"):
        fig.savefig(HERE / f"{name}.{ext}", dpi=200, bbox_inches="tight",
                    pad_inches=0.15)
    plt.close(fig)
    print(name)


def reference_line(ax, value=1.0, vertical=True):
    if vertical:
        ax.axvline(value, color=TEXT_2, linewidth=1)
    else:
        ax.axhline(value, color=TEXT_2, linewidth=1)


def fig_id_layouts():
    """The three ways an `Id` is stored."""
    fig, ax = plt.subplots(figsize=(9.2, 4.6))
    ax.set_xlim(0, 17.6)
    ax.set_ylim(0, 10)
    ax.axis("off")
    byte = 1.0

    def box(x, y, w, text, color, alpha=1.0, hatch=None, text_color="white"):
        ax.add_patch(Rectangle((x, y), w, 0.9, facecolor=color, alpha=alpha,
                               edgecolor=SURFACE, linewidth=2, hatch=hatch))
        ax.text(x + w / 2, y + 0.45, text, ha="center", va="center",
                fontsize=8.5, color=text_color)

    def title(y, text, note):
        ax.text(0, y + 1.25, text, fontsize=10.5, fontweight="bold", color=TEXT)
        ax.text(0, y + 1.05, note, fontsize=8.5, color=TEXT_2, va="top")

    # Legacy: one 64-bit word.
    y = 7.6
    title(y, "Legacy Id (FoldedValueId): one 64-bit word, 8 bytes",
          "4 bits datatype and 60 bits payload folded into one uint64_t")
    box(0, y - 0.6, 0.5 * byte, "4", COLOR["B"])
    box(0.5, y - 0.6, 7.5 * byte, "payload, 60 bits", COLOR["A"], text_color=TEXT)

    # Split Id: payload, datatype, padding.
    y = 4.5
    title(y, "Split Id (SplitLayoutId) as a value: 16 bytes",
          "full 64-bit payload and a datatype byte, plus 7 bytes padding")
    box(0, y - 0.6, 8 * byte, "payload, 64 bits", COLOR["D"])
    box(8, y - 0.6, 1 * byte, "type", COLOR["B"])
    box(9, y - 0.6, 7 * byte, "padding, 7 bytes", GRID, text_color=TEXT_2)

    # Split columns: two arrays.
    y = 1.4
    title(y, "Split columns in an IdTable (D1): two arrays, 9 bytes per entry",
          "IdColumnVector stores all payloads and all datatypes of a column apart")
    for i in range(3):
        box(i * 2.6, y - 0.6, 2.6, f"payload[{i}]", COLOR["D"])
    ax.text(7.95, y - 0.15, "...", fontsize=12, color=TEXT_2, va="center")
    for i in range(3):
        box(9.0 + i * 1.0, y - 0.6, 1.0, f"t[{i}]", COLOR["B"])
    ax.text(12.2, y - 0.15, "...", fontsize=12, color=TEXT_2, va="center")

    # Scale.
    for x0, label in [(0, "0"), (8, "8"), (16, "16 bytes")]:
        ax.text(x0, 9.75, label, fontsize=8, color=TEXT_2, ha="center")
        ax.plot([x0, x0], [9.45, 9.65], color=TEXT_2, linewidth=0.8)
    ax.plot([0, 16], [9.55, 9.55], color=GRID, linewidth=0.8)
    save(fig, "fig01_id_layouts")


def fig_pr_timeline():
    """All pull requests from opening to merge, grouped by phase."""
    prs = read("prs.csv")
    groups = [("A", "A  prep on master"), ("B", "B  the new Id"),
              ("C", "C  code independent of the Id"),
              ("D", "D  integration (flag, CI, D1)"), ("X", "other")]
    today = date(2026, 11, 21)
    fig, ax = plt.subplots(figsize=(9.2, 8.2))
    style(ax)
    y = 0
    ticks, labels, group_pos = [], [], []
    for key, name in groups:
        members = sorted((p for p in prs if p["group"] == key),
                         key=lambda p: (p["opened"], int(p["number"])))
        group_pos.append((y, name))
        y -= 0.9
        for p in members:
            start = date.fromisoformat(p["opened"])
            if p["state"] == "merged":
                end, color, fill = date.fromisoformat(p["merged"]), COLOR["D"], True
            elif p["state"] == "open":
                end, color, fill = today, COLOR["B"], False
            else:
                end, color, fill = start + timedelta(days=1), COLOR["A"], True
            ax.plot([start, end], [y, y], color=color, linewidth=2.2,
                    solid_capstyle="round")
            ax.plot([end], [y], "o", markersize=6, color=color,
                    markerfacecolor=color if fill else SURFACE,
                    markeredgewidth=1.6)
            ticks.append(y)
            labels.append(f"#{p['number']}  {p['phase']}  {p['short_title']}")
            y -= 1
        y -= 0.6
    for gy, name in group_pos:
        ax.text(date(2026, 9, 22), gy, name, fontsize=9.5, fontweight="bold",
                color=TEXT, va="center")
    ax.set_yticks(ticks)
    ax.set_yticklabels(labels, fontsize=7.4)
    ax.set_ylim(y + 0.4, 0.8)
    ax.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=0))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m."))
    ax.set_xlim(date(2026, 9, 21), date(2026, 11, 24))
    ax.spines["left"].set_visible(False)
    handles = [plt.Line2D([], [], color=COLOR["D"], marker="o", linewidth=2.2,
                          label="merged (line from opening to merge)"),
               plt.Line2D([], [], color=COLOR["B"], marker="o",
                          markerfacecolor=SURFACE, linewidth=2.2,
                          label="open on 21.11."),
               plt.Line2D([], [], color=COLOR["A"], marker="o", linewidth=2.2,
                          label="closed without merge")]
    ax.legend(handles=handles, loc="upper right", fontsize=8.5)
    merged = sum(p["state"] == "merged" for p in prs)
    still_open = sum(p["state"] == "open" for p in prs)
    header(fig, "My pull requests in ad-freiburg/qlever",
           f"{len(prs)} PRs from 23.09. to 21.11.2026: {merged} merged, "
           f"{still_open} open, {len(prs) - merged - still_open} closed and "
           "replaced")
    save(fig, "fig02_pr_timeline")


def grouped_hbar(ax, names, series, colors, labels, fmt="{:.2f}", ref=1.0):
    n = len(series)
    height = 0.8 / n
    for i, (values, color, label) in enumerate(zip(series, colors, labels)):
        ys = [k + (i - (n - 1) / 2) * height for k in range(len(names))]
        ax.barh(ys, [v - ref for v in values], left=ref, height=height * 0.86,
                color=color, label=label)
        for yy, v in zip(ys, values):
            ax.text(v + (0.01 if v >= ref else -0.01), yy, fmt.format(v + 1e-9),
                    va="center", ha="left" if v >= ref else "right",
                    fontsize=8, color=TEXT_2)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names)
    ax.invert_yaxis()
    reference_line(ax, ref)


def fig_memory():
    rows = read("memory_ratios.csv")
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    style(ax)
    names = [r["what"] for r in rows]
    grouped_hbar(ax, names, [[float(r["B/A"]) for r in rows],
                             [float(r["D/A"]) for r in rows]],
                 [COLOR["B"], COLOR["D"]], [LABEL["B"], LABEL["D"]])
    ax.set_xlim(0.95, 2.12)
    ax.set_xlabel("memory relative to A (legacy layout), 1.0 = same as today")
    ax.legend(loc="lower right", fontsize=8.5)
    header(fig, "Memory: split columns stay close to the legacy layout",
           "Peak RSS of qlever-server and qlever-index, end-to-end runs "
             "of 2026-11-20, medians")
    save(fig, "fig03_memory")


def fig_query_time():
    rows = read("end_to_end.csv")
    datasets = ["scientists", "Olympics", "DBLP part"]
    info = {"scientists": "370k triples", "Olympics": "1.8M triples",
            "DBLP part": "116M triples"}
    value = {(r["dataset"], r["build"]): float(r["compute_geomean"]) for r in rows}
    count = {(r["dataset"], r["build"]): r["queries"] for r in rows}
    fig, ax = plt.subplots(figsize=(9.2, 4.3))
    style(ax, grid_axis="y")
    width = 0.24
    for i, key in enumerate("BCD"):
        xs = [k + (i - 1) * width for k in range(len(datasets))]
        vals = [value[(d, key)] for d in datasets]
        ax.bar(xs, [v - 1 for v in vals], bottom=1, width=width * 0.88,
               color=COLOR[key], label=LABEL[key])
        for x, v in zip(xs, vals):
            ax.text(x, v + (0.004 if v >= 1 else -0.004), f"{v:.2f}",
                    ha="center", va="bottom" if v >= 1 else "top", fontsize=8.5,
                    color=TEXT_2)
    ax.set_xticks(range(len(datasets)))
    ax.set_xticklabels([f"{d}\n{info[d]}, {count[(d, 'D')]} queries"
                        for d in datasets])
    reference_line(ax, vertical=False)
    ax.set_ylim(0.95, 1.25)
    ax.set_ylabel("server time relative to A")
    ax.legend(loc="upper left", fontsize=8.5)
    header(fig, "Query time: the split layout costs 11 to 21 %",
           "Geometric mean of computeResult per query, cache cleared "
             "before every query, queries with at least 1 ms")
    save(fig, "fig04_query_time")


def fig_micro():
    rows = sorted(read("micro_layout_geomean.csv"), key=lambda r: float(r["D/B"]))
    fig, ax = plt.subplots(figsize=(9.2, 5.6))
    style(ax)
    names = [r["benchmark"] for r in rows]
    vals = [float(r["D/B"]) for r in rows]
    for k, v in enumerate(vals):
        ax.barh(k, v - 1, left=1, height=0.62,
                color=BETTER if v < 0.95 else WORSE if v > 1.05 else COLOR["A"])
        ax.text(v + (0.02 if v >= 1 else -0.02), k, f"{v:.2f}", va="center",
                ha="left" if v >= 1 else "right", fontsize=8.5, color=TEXT_2)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names)
    ax.invert_yaxis()
    reference_line(ax)
    ax.set_xlim(0.45, 2.15)
    ax.set_xlabel("time of D relative to B (same split Id, only the columns "
                  "differ), below 1 = split columns faster")
    handles = [Rectangle((0, 0), 1, 1, color=BETTER, label="faster with split columns"),
               Rectangle((0, 0), 1, 1, color=COLOR["A"], label="within 5 %"),
               Rectangle((0, 0), 1, 1, color=WORSE, label="slower with split columns")]
    ax.legend(handles=handles, loc="upper right", fontsize=8.5)
    header(fig, "What the split columns change: 16 micro benchmarks",
           "Geometric mean over the measurements of each benchmark, "
             "median of 15 rounds, 2026-11-20")
    save(fig, "fig05_micro_split_columns")


def fig_dblp_queries():
    rows = [r for r in read("dblp_per_query.csv") if r["D/A"]]
    rows.sort(key=lambda r: float(r["D/A"]))
    fig, ax = plt.subplots(figsize=(9.2, 10.5))
    style(ax)
    ys = range(len(rows))
    for y, r in zip(ys, rows):
        d = float(r["D/A"])
        b = float(r["B/A"]) if r["B/A"] else None
        if b is not None:
            ax.plot([min(b, d), max(b, d)], [y, y], color=GRID, linewidth=2)
        # D first and bigger, so that B stays visible where both are equal.
        ax.plot(d, y, "o", color=COLOR["D"], markersize=8,
                markeredgecolor=SURFACE, markeredgewidth=1.5)
        if b is not None:
            ax.plot(b, y, "o", color=COLOR["B"], markersize=5,
                    markeredgecolor=SURFACE, markeredgewidth=1)
    ax.set_yticks(list(ys))
    ax.set_yticklabels([f"{r['query']}  ({float(r['A_ms']):.0f} ms)" for r in rows],
                       fontsize=7.4)
    reference_line(ax)
    ax.set_xlim(0.3, 1.75)
    ax.set_ylim(-0.8, len(rows) - 0.2)
    ax.set_xlabel("server time relative to A, in brackets the time of A")
    handles = [plt.Line2D([], [], color=COLOR["B"], marker="o", linewidth=0,
                          label=LABEL["B"]),
               plt.Line2D([], [], color=COLOR["D"], marker="o", linewidth=0,
                          label=LABEL["D"])]
    ax.legend(handles=handles, loc="lower right", fontsize=8.5)
    header(fig, "DBLP part: server time per query",
           "47 queries with at least 1 ms, median of 5 rounds x 3 "
             "repetitions, whole ms, query 14 fails in B (out of memory)")
    save(fig, "fig06_dblp_queries")


def fig_operations():
    rows = [r for r in read("dblp_operations.csv")
            if abs(float(r["D_minus_A_ms_50q"])) >= 25]
    fig, ax = plt.subplots(figsize=(9.2, 4.4))
    style(ax)
    names = [r["operation"] for r in rows]
    vals = [float(r["D_minus_A_ms_50q"]) for r in rows]
    shares = [float(r["share_of_difference"]) for r in rows]
    for k, (v, s) in enumerate(zip(vals, shares)):
        ax.barh(k, v, height=0.62, color=WORSE if v > 0 else BETTER)
        ax.text(v + (15 if v >= 0 else -15), k, f"{v:+.0f} ms ({s:+.0%})",
                va="center", ha="left" if v >= 0 else "right", fontsize=8.5,
                color=TEXT_2)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names)
    ax.invert_yaxis()
    ax.axvline(0, color=TEXT_2, linewidth=1)
    ax.set_xlim(-1050, 1450)
    ax.set_xlabel("time of D minus time of A, summed over the 50 DBLP queries")
    header(fig, "Where the extra time of the split layout goes",
           "Time per operation from QLever's runtime information, "
             "median of 5 runs, total difference 2420 ms")
    save(fig, "fig07_operations")


def fig_index_build():
    phases = read("index_build_phases.csv")
    memory = read("index_build_memory.csv")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.6),
                                   gridspec_kw={"wspace": 0.08})
    for ax in (ax1, ax2):
        style(ax)
    names = [r["phase"] for r in phases]
    n = 3
    height = 0.8 / n
    for i, key in enumerate("ABD"):
        ys = [k + (i - 1) * height for k in range(len(names))]
        vals = [float(r[f"{key}_s"]) for r in phases]
        ax1.barh(ys, vals, height=height * 0.86, color=COLOR[key],
                 label=LABEL[key].split("(")[0].strip())
    ax1.set_yticks(range(len(names)))
    ax1.set_yticklabels(names)
    ax1.invert_yaxis()
    ax1.set_xlabel("seconds (median of 3 builds)")
    ax1.set_title("Time per phase")
    fig.legend(loc="lower center", ncol=3, fontsize=8.5,
               bbox_to_anchor=(0.5, -0.07))
    height = 0.8 / 2
    for i, key in enumerate("AD"):
        ys = [k + (i - 0.5) * height for k in range(len(names))]
        vals = [float(r[f"{key}_GB"]) for r in memory]
        ax2.barh(ys, vals, height=height * 0.86, color=COLOR[key])
    ax2.set_yticks(range(len(names)))
    ax2.set_yticklabels([])
    ax2.invert_yaxis()
    ax2.set_xlabel("peak physical footprint in GB (one traced build)")
    ax2.set_title("Memory per phase (A and D)")
    header(fig, "Index build of the DBLP part: the cost is in the phases "
           "that sort Ids",
           "Total A 40.3 s, B 49.4 s, D 48.5 s. The peak memory of D is in the "
           "parsing (parser batches of std::array<Id, 4>)")
    fig.subplots_adjust(top=1 - 1.15 / fig.get_size_inches()[1])
    save(fig, "fig08_index_build")


def main():
    fig_id_layouts()
    fig_pr_timeline()
    fig_memory()
    fig_query_time()
    fig_micro()
    fig_dblp_queries()
    fig_operations()
    fig_index_build()


if __name__ == "__main__":
    main()
