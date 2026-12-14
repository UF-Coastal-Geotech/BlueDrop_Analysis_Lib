"""
Label drop candidates by eye: a window shows one candidate at a time and you say whether it is a drop.

The labels are saved after every click (one CSV row per label, the latest label of a candidate counts), with the
detector's evidence for the candidate, so a rule can later be learned from them.

    python -m tools.label_candidates                         # possible drops of the evaluation folders
    python -m tools.label_candidates --tiers possible rejected --max-per-tier 40
    python -m tools.label_candidates --folders "test_data/.../BD 3 bin files"

Keys: d = drop, n = not a drop, u = unsure, b = back, s = skip, q = quit.

The candidate list is built once (processing the folders, with progress) and cached next to the labels; --rebuild
builds it again (e.g. after a detector change).
"""
import argparse
import csv
import json
import os
import random
import sys
import time
import warnings

import numpy as np
import pandas as pd

import bluedrop as bd
from bluedrop.constants import SAMPLE_RATE_HZ

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LABEL_DIR = os.path.join(REPO_DIR, "test_data", "labels")
FEATURES = ["score", "peak_g", "fall_s", "dip_s", "fall_depth_g", "fall_low_s", "pressure_rate_kpa_s", "noise_g",
            "impact_snr", "fall_snr"]
FIELDS = ["time", "folder", "file", "drop", "peak", "tier"] + FEATURES + ["medium", "label"]
LABELS = {"d": "drop", "n": "not a drop", "u": "unsure"}


def evaluation_folders():
    """The folders of tools/evaluate_detection.py: PRJ-2661 with field logs, the Jaber and Bilici logs, Pea Island."""
    from tools import field_log_check as F
    from tools.detection_survey import expected_drops, prj_2661_surveys
    folders = [s.folder for s in prj_2661_surveys() if expected_drops(s)]
    folders += sorted({e.folder for p in F.PARSERS for e in p() if "James River" not in e.folder})
    folders.append(os.path.join(F.JABER, "Pea Island", "Field measurements", "Raw data", "BD bin files"))
    return folders


def build(folders, tiers, workers, max_per_tier, seed=0):
    """Process the folders and collect the candidates of the wanted tiers."""
    rng = random.Random(seed)
    out = []
    for i, folder in enumerate(folders, start=1):
        t = time.perf_counter()
        unit, date, fit, _ = bd.best_calibration(folder)
        best = f"BD{unit} {date}" + ("" if fit == "fits" else f", calibration {fit}")
        result = bd.Survey(bd.SurveyConfig(data_dir=folder, unit=unit, calibration=date)).process(workers=workers)
        found = {tier: [] for tier in tiers}
        for f in result.files:
            for d in f.drops:
                ev = d.evidence or {}
                if ev.get("tier") in found:
                    w = d.window
                    found[ev["tier"]].append({
                        "folder": os.path.relpath(folder, REPO_DIR), "unit": unit, "calibration": date, "file": f.file,
                        "drop": d.index, "peak": w.peak, "release": w.release, "impulse_start": w.impulse_start,
                        "impulse_end": w.impulse_end, "tier": ev["tier"], "medium": d.medium, "file_status": f.status,
                        **{k: ev.get(k) for k in FEATURES}})
        for tier, items in found.items():
            if max_per_tier and len(items) > max_per_tier:
                items = rng.sample(items, max_per_tier)
            out += items
        counts = ", ".join(f"{len(v)} {k}" for k, v in found.items())
        print(f"{time.strftime('%H:%M:%S')}  [{i}/{len(folders)}] {os.path.relpath(folder, REPO_DIR)[-60:]}: {counts} "
              f"({best}, {time.perf_counter() - t:.0f} s)", flush=True)
    return out


def from_outputs(out_dir, tiers, max_per_tier=0, seed=0):
    """Candidates from saved results (`SurveyResult.save` / `bluedrop.process_tree`), without processing again."""
    rng = random.Random(seed)
    out = []
    for path, _, names in os.walk(out_dir):
        if "drops.csv" not in names or "config.json" not in names:
            continue
        with open(os.path.join(path, "config.json")) as f:
            cfg = json.load(f)
        drops = pd.read_csv(os.path.join(path, "drops.csv"))
        if "tier" not in drops:
            continue
        found = []
        for r in drops[drops["tier"].isin(tiers)].itertuples():
            value = lambda v: None if pd.isna(v) else (int(v) if isinstance(v, (int, np.integer)) else float(v))  # noqa: E731
            found.append({"folder": os.path.relpath(cfg["data_dir"], REPO_DIR) if os.path.isabs(cfg["data_dir"])
                          else cfg["data_dir"], "unit": cfg["unit"], "calibration": cfg["calibration"],
                          "file": r.file, "drop": int(r.drop), "peak": int(r.peak_index),
                          "release": None if pd.isna(r.release_index) else int(r.release_index),
                          "impulse_start": None if pd.isna(r.impulse_start_index) else int(r.impulse_start_index),
                          "impulse_end": None if pd.isna(r.impulse_end_index) else int(r.impulse_end_index),
                          "tier": r.tier, "medium": r.medium, "file_status": r.file_status,
                          "score": value(r.score), "peak_g": value(r.max_decel_g), "fall_s": value(r.fall_time_s),
                          "dip_s": value(r.dip_s), "fall_depth_g": value(r.fall_depth_g), "fall_low_s": value(r.fall_low_s),
                          "pressure_rate_kpa_s": value(r.pressure_rate_before_impact_kpa_s), "noise_g": value(r.noise_g),
                          "impact_snr": value(r.impact_snr), "fall_snr": value(r.fall_snr)})
        if max_per_tier and len(found) > max_per_tier:
            found = rng.sample(found, max_per_tier)
        out += found
    return out


def upgrade_labels(path):
    """Rewrite a labels file written with fewer columns (older FIELDS) with the current columns, keeping its rows."""
    if not os.path.exists(path):
        return
    with open(path) as f:
        rows = list(csv.reader(f))
    if not rows or rows[0] == FIELDS:
        return
    header = rows[0]
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        for r in rows[1:]:
            writer.writerow({k: v for k, v in zip(header, r) if k in FIELDS})


def read_labels(path):
    """{(folder, file, drop): label}, the latest label of each candidate."""
    labels = {}
    if os.path.exists(path):
        with open(path) as f:
            for row in csv.DictReader(f):
                labels[(row["folder"], row["file"], int(row["drop"]))] = row["label"]
    return labels


class Labeler:
    def __init__(self, candidates, labels_path):
        import matplotlib
        matplotlib.use("TkAgg")
        import matplotlib.pyplot as plt
        from matplotlib.widgets import Button
        self.plt = plt
        self.items = candidates
        self.path = labels_path
        self.labels = read_labels(labels_path)
        self.surveys = {}
        # Unlabelled first, in folder and file order
        self.order = sorted(range(len(candidates)), key=lambda i: (self.key(i) in self.labels,
                                                                   candidates[i]["folder"], candidates[i]["file"],
                                                                   candidates[i]["drop"]))
        self.pos = 0
        self.fig = plt.figure(figsize=(15, 9))
        gs = self.fig.add_gridspec(3, 1, height_ratios=[1, 1.2, 0.12], hspace=0.35)
        self.ax_top, self.ax_zoom = self.fig.add_subplot(gs[0]), self.fig.add_subplot(gs[1])
        self.buttons = []
        for j, (text, action) in enumerate([("Drop (d)", "d"), ("Not a drop (n)", "n"), ("Unsure (u)", "u"),
                                             ("Back (b)", "b"), ("Skip (s)", "s")]):
            ax = self.fig.add_axes([0.08 + j * 0.17, 0.02, 0.15, 0.045])
            button = Button(ax, text, color={"d": "#c8eed8", "n": "#f6cfc8", "u": "#f3e8c0"}.get(action, "0.9"))
            button.on_clicked(lambda _event, a=action: self.act(a))
            self.buttons.append(button)
        self.fig.canvas.mpl_connect("key_press_event", lambda e: self.act(e.key))
        self.show()

    def key(self, i):
        c = self.items[i]
        return (c["folder"], c["file"], c["drop"])

    def survey(self, c):
        k = (c["folder"], c["unit"], c["calibration"])
        if k not in self.surveys:
            self.surveys[k] = bd.Survey(bd.SurveyConfig(data_dir=os.path.join(REPO_DIR, c["folder"]), unit=c["unit"],
                                                        calibration=c["calibration"]))
        return self.surveys[k]

    def act(self, action):
        if action in LABELS:
            self.save(LABELS[action])
            self.pos = min(self.pos + 1, len(self.order) - 1)
        elif action == "b":
            self.pos = max(self.pos - 1, 0)
        elif action == "s":
            self.pos = min(self.pos + 1, len(self.order) - 1)
        elif action == "q":
            self.plt.close(self.fig)
            return
        else:
            return
        self.show()

    def save(self, label):
        i = self.order[self.pos]
        c = self.items[i]
        upgrade_labels(self.path)
        new = not os.path.exists(self.path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "a", newline="") as f:
            writer = csv.DictWriter(f, FIELDS, extrasaction="ignore")
            if new:
                writer.writeheader()
            writer.writerow({"time": time.strftime("%Y-%m-%d %H:%M:%S"), **c, "label": label})
        self.labels[self.key(i)] = label

    def show(self):
        i = self.order[self.pos]
        c = self.items[i]
        sv = self.survey(c)
        path = os.path.join(sv.config.data_dir, c["file"])
        _, sensors, accel = sv._load(path)
        tilt = sensors[["55g_x_tilt", "55g_y_tilt"]].to_numpy()
        magnitude = np.sqrt(accel ** 2 + np.sum(tilt ** 2, axis=1))
        pressure = sensors["pore_pressure"].to_numpy()
        t = np.arange(len(accel)) / SAMPLE_RATE_HZ
        peak = c["peak"]
        release = c["release"] if c["release"] is not None else peak - 4 * SAMPLE_RATE_HZ
        spans = [(max(peak - 12 * SAMPLE_RATE_HZ, 0), min(peak + 8 * SAMPLE_RATE_HZ, len(accel))),
                 (max(min(release, peak) - SAMPLE_RATE_HZ, 0), min(peak + int(1.5 * SAMPLE_RATE_HZ), len(accel)))]
        for ax, (lo, hi) in zip((self.ax_top, self.ax_zoom), spans):
            for other in ax.figure.axes:
                if other is not ax and getattr(other, "_twin_of", None) is ax:
                    other.remove()
            ax.clear()
            ax.plot(t[lo:hi], accel[lo:hi], lw=0.7, color="#2a78d6", label="vertical (g)")
            ax.plot(t[lo:hi], magnitude[lo:hi], lw=0.6, color="#8a5cf6", alpha=0.7, label="magnitude incl. tilt (g)")
            ax.axhline(0.6, color="#1baf7a", lw=0.6, ls=":")
            top = max(3.0, min(float(np.nanmax(accel[lo:hi])) * 1.05, 30.0)) if ax is self.ax_top else 3.0
            ax.set_ylim(-0.2, top)
            ax.set_ylabel("g")
            twin = ax.twinx()
            twin._twin_of = ax
            twin.plot(t[lo:hi], pressure[lo:hi], lw=0.9, color="#eb6834")
            twin.set_ylabel("pore pressure (kPa)", color="#eb6834")
            for x, color, style in [(c["release"], "#1baf7a", "-."), (c["impulse_start"], "k", ":"), (peak, "#e34a33", "--")]:
                if x is not None and lo <= x < hi:
                    ax.axvline(x / SAMPLE_RATE_HZ, color=color, lw=1.1, ls=style)
            ax.set_xlabel("time in file (s)")
        self.ax_top.legend(loc="upper left", fontsize=8, frameon=False)
        done = sum(self.key(j) in self.labels for j in range(len(self.items)))
        current = self.labels.get(self.key(i), "not labelled")
        fmt = lambda v: "-" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v))  # noqa: E731
        self.ax_top.set_title(f"[{self.pos + 1}/{len(self.order)}, {done} labelled]  {c['folder'][-55:]}  {c['file']} "
                              f"candidate {c['drop']}  ({c['tier']}, score {fmt(c['score'])})  label: {current}",
                              fontsize=9, loc="left")
        self.ax_zoom.set_title(f"zoom: release (green dash-dot) to impact (black dotted, red = peak).  peak {fmt(c['peak_g'])} g, "
                               f"fall {fmt(c['fall_s'])} s, below 0.6 g for {fmt(c['dip_s'])} s, fell "
                               f"{fmt(c['fall_depth_g'])} g below held level for {fmt(c['fall_low_s'])} s, pressure "
                               f"{fmt(c['pressure_rate_kpa_s'])} kPa/s, noise {fmt(c.get('noise_g'))} g, impact SNR {fmt(c.get('impact_snr'))}, "
                               f"medium {c['medium']}", fontsize=8.5, loc="left")
        self.fig.canvas.draw_idle()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folders", nargs="+", help="Folders to take candidates from (default: the evaluation set)")
    parser.add_argument("--from-outputs", help="Take the candidates from saved results (e.g. a process-tree output "
                                               "directory) instead of processing")
    parser.add_argument("--tiers", nargs="+", default=["possible"], choices=["drop", "possible", "rejected"])
    parser.add_argument("--max-per-tier", type=int, default=0, help="Random sample of at most this many per tier "
                                                                     "and folder (0 = all)")
    parser.add_argument("--labels", default=os.path.join(LABEL_DIR, "candidate_labels.csv"))
    parser.add_argument("--rebuild", action="store_true", help="Build the candidate list again")
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    warnings.simplefilter("ignore")
    tag = "-".join(args.tiers) + (f"-max{args.max_per_tier}" if args.max_per_tier else "") + \
        ("-custom" if args.folders else "-evaluation")
    cache = os.path.join(LABEL_DIR, f"candidates_{tag}.json")
    if args.from_outputs:
        candidates = from_outputs(args.from_outputs, args.tiers, args.max_per_tier)
        print(f"{len(candidates)} candidates from {args.from_outputs}")
    elif os.path.exists(cache) and not args.rebuild:
        with open(cache) as f:
            candidates = json.load(f)
        print(f"{len(candidates)} candidates from {cache}")
    else:
        candidates = build(args.folders or evaluation_folders(), args.tiers, args.workers, args.max_per_tier)
        os.makedirs(LABEL_DIR, exist_ok=True)
        with open(cache, "w") as f:
            json.dump(candidates, f, default=lambda v: v.item() if hasattr(v, "item") else str(v))
        print(f"{len(candidates)} candidates saved to {cache}")
    if not candidates:
        sys.exit("No candidates")
    labeler = Labeler(candidates, args.labels)
    labeler.plt.show()
    print(f"Labels in {args.labels}")


if __name__ == "__main__":
    main()
