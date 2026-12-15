"""
Command line interface.

    bluedrop process --data-dir DIR --unit 3 --calibration Texas_2018 --out outputs/brazos --workers 8
    bluedrop process --config outputs/brazos/config.json --out outputs/brazos_v2
    bluedrop review outputs/brazos                     # files that need review and why
    bluedrop calibrations 3                            # calibrations available for a unit
    bluedrop identify-calibration DIR [DIR ...]        # which unit and calibration fit data without one
    bluedrop gui [FOLDER]                              # the desktop app (pip install bluedrop[gui])
"""
import argparse
import os
import sys

import pandas as pd


def _progress(done, total, name):
    width = 40
    filled = int(width * done / total)
    sys.stderr.write(f"\r[{'=' * filled}{'-' * (width - filled)}] {done}/{total} {name:<16}")
    if done == total:
        sys.stderr.write("\n")


def cmd_process(args):
    import bluedrop as bd
    if args.config:
        cfg = bd.SurveyConfig.load(args.config)
    else:
        missing = [n for n in ("data_dir", "unit", "calibration") if getattr(args, n) is None]
        if missing:
            sys.exit(f"Either --config or all of --data-dir, --unit and --calibration are needed (missing {missing})")
        cfg = bd.SurveyConfig(data_dir=args.data_dir, unit=args.unit, calibration=args.calibration,
                              tip_type=args.tip_type, tip_date=args.tip_date, drop_type=args.drop_type,
                              k_factors=args.k_factors)
        if args.drag_coeff is not None:
            cfg.drag_coeff = args.drag_coeff
    result = bd.Survey(cfg).process(workers=args.workers, progress=None if args.quiet else _progress,
                                    reuse=args.reuse, redetect=args.redetect)
    result.save(args.out)
    counts = result.files_table()["status"].value_counts()
    print(f"{len(result.files)} files: " + ", ".join(f"{n} {s}" for s, n in counts.items()))
    if args.reuse and not args.redetect:
        sources = result.files_table()["detection"].value_counts()
        print("drop windows: " + ", ".join(f"{n} {s}" for s, n in sources.items()))
    print(f"{int(result.drops_table()['processed'].sum()) if len(result.drops_table()) else 0} drops processed")
    print(f"Results written to {args.out}")


def cmd_process_tree(args):
    import bluedrop as bd
    if (args.unit is None) != (args.calibration is None):
        sys.exit("--unit and --calibration go together")
    summary = bd.process_tree(args.root, args.out, unit=args.unit, calibration=args.calibration,
                              workers=args.workers, redo=args.redo, progress=lambda line: print(line, flush=True))
    failed = summary["error"].notna().sum() if "error" in summary else 0
    print(f"{len(summary)} folders in {os.path.join(args.out, 'summary.csv')}" + (f", {failed} failed" if failed else ""))


def cmd_review(args):
    files = pd.read_csv(os.path.join(args.output_dir, "files.csv"))
    review = files[files["status"] == "needs_review"]
    if review.empty:
        print("No files need review")
        return
    with pd.option_context("display.max_colwidth", 120, "display.width", 200):
        print(review[["file", "drops", "processed_drops", "reasons"]].to_string(index=False))
    print(f"\n{len(review)} of {len(files)} files need review")


def cmd_calibrations(args):
    from bluedrop.io.calibration import DEFAULT_CALIBRATION_FILE
    sheet = pd.read_excel(args.file or DEFAULT_CALIBRATION_FILE, sheet_name=f"bluedrop_{args.unit}")
    print("\n".join(c[: -len("_offset")] for c in sheet.columns if c.endswith("_offset")))


def cmd_identify(args):
    from bluedrop.io import identify_calibration
    with pd.option_context("display.width", 200, "display.precision", 3):
        for folder in args.folders:
            print(f"== {folder}")
            try:
                table = identify_calibration(folder)
                best = table.iloc[0]
                print(f"best: {table.index[0]} - {best['verdict']} (score {best['badness']:.2f}"
                      + (f"; off: {best['sensors_off']})" if best["sensors_off"] else ")"))
                print(table.head(args.top).to_string())
            except ValueError as err:
                print(err)


def cmd_gui(args):
    from bluedrop.gui import main as gui_main
    sys.exit(gui_main([args.folder] if args.folder else []))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="bluedrop", description="BlueDrop PFFP data processing")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("process", help="Process a survey folder and save the results")
    p.add_argument("--config", help="Saved config.json; replaces the survey options below")
    p.add_argument("--data-dir")
    p.add_argument("--unit", type=int)
    p.add_argument("--calibration")
    p.add_argument("--tip-type", default="cone")
    p.add_argument("--tip-date", default="April_2024")
    p.add_argument("--drop-type", default="auto", choices=["auto", "water", "air"],
                   help="Buoyancy and drag: auto uses the medium detected from each fall")
    p.add_argument("--k-factors", type=float, nargs="+", default=[0.5])
    p.add_argument("--drag-coeff", type=float, default=None,
                   help="Drag coefficient of the probe, default 0.33 (plus the rope term in water)")
    p.add_argument("--out", required=True, help="Output folder")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--quiet", action="store_true", help="No progress bar")
    p.add_argument("--reuse", help="Output folder of an earlier run: reuse its drop windows (detections.json), only "
                                   "new or changed files are detected")
    p.add_argument("--redetect", action="store_true", help="With --reuse: detect every file again")
    p.set_defaults(func=cmd_process)

    p = sub.add_parser("process-tree", help="Process every survey folder under a directory, resumable")
    p.add_argument("root", help="Directory searched for folders with .bin files")
    p.add_argument("--out", required=True, help="Output directory: one results folder per survey + summary.csv")
    p.add_argument("--unit", type=int, help="With --calibration: use this calibration for every folder")
    p.add_argument("--calibration")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--redo", action="store_true", help="Process folders already in the summary again")
    p.set_defaults(func=cmd_process_tree)

    p = sub.add_parser("review", help="List the files of a processed survey that need review")
    p.add_argument("output_dir")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("gui", help="Open the desktop app (needs pip install bluedrop[gui])")
    p.add_argument("folder", nargs="?", help="A project's output folder to open, or a data folder to set up")
    p.set_defaults(func=cmd_gui)

    p = sub.add_parser("calibrations", help="List the calibrations of a BlueDrop unit")
    p.add_argument("unit", type=int)
    p.add_argument("--file", help="Calibration spreadsheet, defaults to the one in the repository")
    p.set_defaults(func=cmd_calibrations)

    p = sub.add_parser("identify-calibration", help="Find the unit and calibration that fit raw files")
    p.add_argument("folders", nargs="+")
    p.add_argument("--top", type=int, default=3)
    p.set_defaults(func=cmd_identify)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
