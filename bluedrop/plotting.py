"""
Plots of files, drops and bearing capacity. Functions return the figure and never call show(), so they work the
same in notebooks, scripts and a GUI.

    sensors = survey.load_signals("bLog0595")
    fig = plot_file(sensors, result.file("bLog0595").drops)                    # matplotlib
    fig = plot_file(sensors, result.file("bLog0595").drops, interactive=True)  # plotly, hover shows sample indices
    fig = plot_drop(result.drop("bLog0595", 1))
    fig = plot_bearing(result.drop("bLog0595", 1), "mantle")
"""
import matplotlib.pyplot as plt
import numpy as np

from bluedrop.general_functions.global_constants import GRAVITY_CONST, SAMPLE_RATE_HZ

# Categorical colors, assigned in this order
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300"]
INK, MUTED, GRID = "#1f1f1e", "#6b6a63", "#e6e5df"
ACCELEROMETERS = ["2g_accel", "18g_accel", "50g_accel", "200g_accel", "250g_accel"]
TILTS = ["55g_x_tilt", "55g_y_tilt"]
WINDOW_MARKS = [("release", "release", "--"), ("impulse_start", "impact start", "-"), ("impulse_end", "impact end", ":")]


def _style(ax):
    ax.grid(color=GRID, lw=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def plot_file(sensors, drops=(), interactive=False, x="sample", accelerometers=ACCELEROMETERS):
    """
    Accelerometers, pore pressure and tilt of one file, with the release and impact of each drop marked.

    Parameters
    ----------
    sensors : pandas.DataFrame
        From `Survey.load_signals` (Time in s and one column per sensor).
    drops : list of DropResult, optional
    interactive : bool, optional
        Plotly figure instead of matplotlib. Hovering shows the sample index, which is what
        `SurveyConfig.add_manual_drop` takes.
    x : {"sample", "time"}, optional
        Horizontal axis: sample index from the file start or time in s.
    """
    xs = np.arange(len(sensors)) if x == "sample" else sensors["Time"].to_numpy()
    xlabel = "sample" if x == "sample" else "time (s)"
    to_x = (lambda i: i) if x == "sample" else (lambda i: i / SAMPLE_RATE_HZ)
    panels = [("Acceleration (g)", accelerometers), ("Pore pressure (kPa)", ["pore_pressure"]), ("Tilt (g)", TILTS)]

    if interactive:
        import plotly.graph_objects as go
        from plotly.subplots import make_subplots
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.04)
        for row, (label, cols) in enumerate(panels, start=1):
            for j, col in enumerate(cols):
                fig.add_trace(go.Scattergl(x=xs, y=sensors[col], mode="lines", name=col,
                                           line=dict(width=1, color=COLORS[j % len(COLORS)])), row=row, col=1)
            fig.update_yaxes(title_text=label, row=row, col=1)
        for drop in drops:
            for attr, name, dash in WINDOW_MARKS:
                i = getattr(drop.window, attr)
                if i is not None:
                    fig.add_vline(x=to_x(i), line=dict(color=MUTED, width=1, dash="dash" if dash == "--" else "solid"),
                                  annotation_text=f"drop {drop.index} {name}" if attr == "impulse_start" else None)
        fig.update_xaxes(title_text=xlabel, row=3, col=1)
        fig.update_layout(height=750, hovermode="x unified", margin=dict(l=60, r=20, t=30, b=40))
        return fig

    fig, axs = plt.subplots(3, 1, figsize=(12, 8), sharex=True)
    for ax, (label, cols) in zip(axs, panels):
        for j, col in enumerate(cols):
            ax.plot(xs, sensors[col], lw=1, color=COLORS[j % len(COLORS)], label=col)
        ax.set_ylabel(label)
        _style(ax)
        if len(cols) > 1:
            ax.legend(frameon=False, fontsize=8, loc="upper right")
    for drop in drops:
        for attr, name, style in WINDOW_MARKS:
            i = getattr(drop.window, attr)
            if i is not None:
                for ax in axs:
                    ax.axvline(to_x(i), color=MUTED, lw=1, ls=style)
        if drop.window.impulse_start is not None:
            axs[0].annotate(f"drop {drop.index}", (to_x(drop.window.impulse_start), 1), xycoords=("data", "axes fraction"),
                            fontsize=8, color=INK, ha="right", va="top")
    axs[-1].set_xlabel(xlabel)
    fig.tight_layout()
    return fig


def plot_drop(drop):
    """
    One processed drop: deceleration and velocity against time from release, and deceleration and velocity
    against penetration depth.
    """
    if not drop.processed:
        raise ValueError(f"Drop {drop.index} of {drop.file} wasn't processed: {drop.window.problems}")
    rel, imp = drop.release, drop.impulse
    t0 = rel["Time"].iloc[0]
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.5))

    ax = axs[0]
    ax.plot(rel["Time"] - t0, rel["accel"] / GRAVITY_CONST + 1, color=COLORS[0], lw=1.5, label="reading (g)")
    ax.plot(rel["Time"] - t0, -rel["velocity"], color=COLORS[1], lw=1.5, label="velocity (m/s)")
    ax.axvline(imp["Time"].iloc[0] - t0, color=MUTED, lw=1, ls="--")
    ax.set_xlabel("time from release (s)")
    ax.set_title(f"{drop.file} drop {drop.index}: release to end", loc="left", fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    _style(ax)

    ax = axs[1]
    depth_cm = imp["displacement"] * 100
    ax.plot(imp["accel"] / GRAVITY_CONST + 1, depth_cm, color=COLORS[0], lw=1.5, label="deceleration (g)")
    ax.plot(imp["velocity"], depth_cm, color=COLORS[1], lw=1.5, label="velocity (m/s)")
    ax.invert_yaxis()
    ax.set_ylabel("penetration depth (cm)")
    ax.set_title("impact", loc="left", fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    _style(ax)
    fig.tight_layout()
    return fig


def plot_bearing(drop, area_type="mantle", columns=None, log_x=False):
    """
    q_dyn and q_sbc (kPa) against penetration depth for one drop and area type. `columns` picks the bearing
    columns, all of them by default.
    """
    table = drop.bearing[area_type]
    columns = columns or [c for c in table.columns if c.startswith(("qDyn", "qsbc"))]
    depth_cm = drop.impulse["displacement"] * 100
    fig, ax = plt.subplots(figsize=(5.5, 6))
    for j, col in enumerate(columns):
        ax.plot(table[col] / 1e3, depth_cm, color=COLORS[j % len(COLORS)], lw=1.5, label=col)
    ax.invert_yaxis()
    if log_x:
        ax.set_xscale("log")
    ax.set_xlabel("bearing capacity (kPa)")
    ax.set_ylabel("penetration depth (cm)")
    ax.set_title(f"{drop.file} drop {drop.index} ({area_type})", loc="left", fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    _style(ax)
    fig.tight_layout()
    return fig
