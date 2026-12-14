"""
Survey settings. A `SurveyConfig` is built in code and saved as JSON next to the results so a survey can be
reprocessed exactly the same way.

    cfg = SurveyConfig(data_dir="...", unit=3, calibration="Texas_2018")
    cfg.set_drop_type("air", files=["bLog04FC"])
    cfg.save("outputs/brazos/config.json")
    cfg = SurveyConfig.load("outputs/brazos/config.json")
"""
from dataclasses import asdict, dataclass, field, fields
import json
import os

from bluedrop.detection.falls import FallDetectionConfig
from bluedrop.detection.legacy import LegacyDetectionConfig
from bluedrop.detection.phases import PhaseDetectionConfig
from bluedrop.io.calibration import DEFAULT_CALIBRATION_FILE
from bluedrop.io.tips import DEFAULT_TIP_FILE

CONFIG_VERSION = 1
DROP_TYPES = ("water", "air")
SURVEY_DROP_TYPES = ("auto",) + DROP_TYPES

# Drag of the BlueDrop (cone tip) and of its rope in water, from the ODE fit of the fall to the accelerometer record
# of 80 Mouth_1 and PRJ-2661 BlueDrop 3 drops (BlueDrop_Learned_Parameters, drag study, model M3):
# 1/2 rho A (DRAG_COEFF + ROPE_DRAG_PER_M * z) v^2 with z the rope paid out in water (the distance fallen in water).
# Without the rope term the same fit gives 0.38 (DRAG_COEFF_WITHOUT_ROPE), which contains the rope's average effect.
DRAG_COEFF = 0.33
ROPE_DRAG_PER_M = 0.017
DRAG_COEFF_WITHOUT_ROPE = 0.38


def file_key(name):
    """File name with .bin added if missing, so "bLog04FC" and "bLog04FC.bin" refer to the same file."""
    name = os.path.basename(name)
    return name if name.lower().endswith(".bin") else name + ".bin"


@dataclass
class DropTypeOverride:
    """Force the drop type of a whole file (drop=None) or of one drop in it."""
    drop_type: str
    file: str
    drop: int = None


@dataclass
class ManualDrop:
    """
    A drop picked by hand. Indices are samples from the start of the file. When a file has manual drops they
    replace the detected drops of that file.
    """
    file: str
    release: int
    impulse_start: int
    impulse_end: int


DECISIONS = ("drop", "not a drop")


@dataclass
class DropDecision:
    """
    A reviewer's decision on a drop candidate, matched to the candidate of `file` whose peak is within 0.5 s of
    `peak` (sample from the start of the file). "drop" accepts it (with release, impulse_start and impulse_end its
    window is replaced, e.g. picked by hand); "not a drop" rejects it. A "drop" with a window and no candidate
    near `peak` adds a drop the detector missed. Unlike manual drops, decisions leave the file's other drops alone.
    """
    file: str
    peak: int
    decision: str
    release: int = None
    impulse_start: int = None
    impulse_end: int = None
    note: str = ""


@dataclass
class ReviewedFile:
    """A file whose remaining review reasons were looked at and accepted (it leaves the review list)."""
    file: str
    note: str = ""


@dataclass
class SurveyConfig:
    """
    Everything needed to process a survey folder.

    Attributes
    ----------
    data_dir : str
        Folder with the raw .bin files.
    unit : int
        BlueDrop unit id (sheet `bluedrop_<unit>` of the calibration and tip spreadsheets).
    calibration : str
        Calibration name, e.g. "Texas_2018".
    name : str
        Survey name, defaults to the folder name.
    tip_type, tip_date : str
        Tip column `<tip_type>_<tip_date>` of the tip spreadsheet.
    drop_type : {"auto", "water", "air"}
        Drop type (buoyancy and drag) for drops without an override. "auto" uses the medium detected from the
        fall: "air" for falls through air only, "water" for falls in water and falls released above the water.
    accelerometers : list of str
        Accelerometers used for the stitched acceleration.
    check_sensors : bool
        Before processing, check the accelerometers against the calibration on the survey's files
        (`bluedrop.io.identify.check_sensors`) and leave out the ones that don't agree with it, with a warning.
    area_types : list of str
        Contact areas to calculate bearing capacity for ("mantle", "projected").
    strain_rate_correction : str
        "log", "Brilli", "invHyperSin" or "powerLaw".
    k_factors : list of float
        Strain rate factors to calculate q_sbc for.
    ref_velocity : float
        Reference velocity of the strain rate correction (m/s).
    drag_coeff : float
        Drag coefficient of the probe, based on the frontal area pi * base_radius^2 (DRAG_COEFF, 0.33).
    rope_drag_per_m : float
        Rope drag in water, added to the drag coefficient per metre of rope paid out (ROPE_DRAG_PER_M, 0.017 /m;
        the rope length is the distance fallen in water). It varies between operators (0-0.02 /m). Set it to 0 with
        drag_coeff = DRAG_COEFF_WITHOUT_ROPE (0.38) for the drag of earlier versions, which contains the rope's
        average effect; don't add the rope term to 0.38, that counts the rope twice.
    rho_water, rho_air : float
        Fluid densities (kg/m^3).
    pressure_cp, pressure_lag_s : float
        Pore pressure correction while falling through water: Bernoulli pressure coefficient at the filter and
        filter response time (s). Defaults fitted on the PRJ-2661 river drops (-0.4, 0.075 s).
    min_pressure_response : float
        When the median pressure response of a survey's falls through water is lower, its corrected and excess
        pore pressure are left out (`SurveyResult.check_pressure`). None turns the check off.
    max_integration_residual : float
        Drops whose integrated velocity at the first still moment after the impact is larger than this (m/s) are
        processed but their file is marked for review (integration drift).
    recursive : bool
        Also process .bin files in subfolders.
    files : list of str
        Only use these files (names) from the folder. All .bin files when empty. Recordings, and so the context
        of drops crossing file boundaries, are found among these files only.
    detection : FallDetectionConfig or LegacyDetectionConfig
        Drop detector and its thresholds: `FallDetectionConfig` (default, `detection.falls`) or
        `LegacyDetectionConfig` (the original algorithm, for comparisons).
    drop_type_overrides : list of DropTypeOverride
    drop_decisions : list of DropDecision
        Review decisions per candidate (`decide`), applied every time the file is processed.
    reviewed_files : list of ReviewedFile
        Files whose remaining review reasons were accepted (`mark_reviewed`).
    manual_drops : list of ManualDrop
    """
    data_dir: str
    unit: int
    calibration: str
    name: str = ""
    tip_type: str = "cone"
    tip_date: str = "April_2024"
    drop_type: str = "auto"
    accelerometers: list = field(default_factory=lambda: ["2g_accel", "18g_accel", "50g_accel", "250g_accel"])
    check_sensors: bool = True
    area_types: list = field(default_factory=lambda: ["mantle", "projected"])
    strain_rate_correction: str = "log"
    k_factors: list = field(default_factory=lambda: [0.5])
    ref_velocity: float = 0.02
    drag_coeff: float = DRAG_COEFF
    rope_drag_per_m: float = ROPE_DRAG_PER_M
    rho_water: float = 1020.0
    rho_air: float = 1.293
    max_integration_residual: float = 0.5
    pressure_cp: float = -0.4
    pressure_lag_s: float = 0.075
    min_pressure_response: float = 0.5
    recursive: bool = False
    files: list = field(default_factory=list)
    calibration_file: str = DEFAULT_CALIBRATION_FILE
    tip_file: str = DEFAULT_TIP_FILE
    detection: object = field(default_factory=FallDetectionConfig)
    drop_type_overrides: list = field(default_factory=list)
    manual_drops: list = field(default_factory=list)
    drop_decisions: list = field(default_factory=list)
    reviewed_files: list = field(default_factory=list)

    def __post_init__(self):
        if not self.name:
            self.name = os.path.basename(os.path.normpath(self.data_dir))
        if self.drop_type not in SURVEY_DROP_TYPES:
            raise ValueError(f"drop_type must be one of {SURVEY_DROP_TYPES}")

    # ---------- Overrides and manual drops ----------

    def set_drop_type(self, drop_type, files=None, file=None, drop=None):
        """
        Set the drop type of the whole survey, of some files, or of one drop.

        cfg.set_drop_type("air")                              # whole survey
        cfg.set_drop_type("water", files=["bLog04FC"])         # files
        cfg.set_drop_type("air", file="bLog0595", drop=2)     # one drop
        cfg.set_drop_type("auto", files=["bLog04FC"])          # back to the detected medium
        """
        if drop_type not in SURVEY_DROP_TYPES:
            raise ValueError(f"drop_type must be one of {SURVEY_DROP_TYPES}")
        if files is None and file is None:
            self.drop_type = drop_type
            return
        targets = [file] if file is not None else list(files)
        for name in targets:
            key = file_key(name)
            # Replace an existing override for the same target
            self.drop_type_overrides = [o for o in self.drop_type_overrides if (o.file, o.drop) != (key, drop)]
            self.drop_type_overrides.append(DropTypeOverride(drop_type, key, drop))

    def drop_type_for(self, file, drop, medium=None):
        """
        Drop type ("water" or "air") and where it came from ("drop override", "file override", "survey",
        "detected", or "default" when the type is "auto" and the medium wasn't detected). `medium` is the
        detected medium of the drop (`DropResult.medium`).
        """
        key = file_key(file)
        found = None
        for o in self.drop_type_overrides:
            if o.file == key and o.drop == drop:
                found = o.drop_type, "drop override"
                break
        else:
            for o in self.drop_type_overrides:
                if o.file == key and o.drop is None:
                    found = o.drop_type, "file override"
                    break
        drop_type, source = found or (self.drop_type, "survey")
        if drop_type != "auto":
            return drop_type, source
        if medium is None:
            return "water", "default"
        return ("air" if medium == "air" else "water"), "detected"

    def decide(self, file, peak, decision, release=None, impulse_start=None, impulse_end=None, note=""):
        """
        Record a review decision on the candidate of `file` at `peak` (sample from the file start), replacing an
        earlier decision on the same candidate:

            cfg.decide("bLog0054", 71902, "drop")                       # accept the detected window
            cfg.decide("bLog0054", 71902, "drop", 71162, 71768, 72011)  # with a window picked by hand
            cfg.decide("bLog0054", 25734, "not a drop")
        """
        if decision not in DECISIONS:
            raise ValueError(f"decision must be one of {DECISIONS}")
        window = [release, impulse_start, impulse_end]
        if any(v is not None for v in window) and any(v is None for v in window):
            raise ValueError("Give release, impulse_start and impulse_end together")
        if release is not None and not release < impulse_start < impulse_end:
            raise ValueError("Expected release < impulse_start < impulse_end")
        self.undecide(file, peak)
        to_int = lambda v: None if v is None else int(v)  # noqa: E731
        self.drop_decisions.append(DropDecision(file_key(file), int(peak), decision, to_int(release),
                                                to_int(impulse_start), to_int(impulse_end), note))

    def undecide(self, file, peak, tolerance=1000):
        """Remove the decision on the candidate of `file` at `peak` (within `tolerance` samples)."""
        key = file_key(file)
        self.drop_decisions = [d for d in self.drop_decisions
                               if not (d.file == key and abs(d.peak - int(peak)) <= tolerance)]

    def decisions_for(self, file):
        key = file_key(file)
        return [d for d in self.drop_decisions if d.file == key]

    def mark_reviewed(self, file, note=""):
        """Accept the remaining review reasons of `file` (e.g. a pressure rise without an impact)."""
        self.unmark_reviewed(file)
        self.reviewed_files.append(ReviewedFile(file_key(file), note))

    def unmark_reviewed(self, file):
        key = file_key(file)
        self.reviewed_files = [r for r in self.reviewed_files if r.file != key]

    def reviewed_note(self, file):
        """The note of a file marked as reviewed, None when it isn't."""
        key = file_key(file)
        return next((r.note for r in self.reviewed_files if r.file == key), None)

    def add_manual_drop(self, file, release, impulse_start, impulse_end):
        """Add a hand picked drop (sample indices from the start of the file)."""
        if not release < impulse_start < impulse_end:
            raise ValueError("Indices must satisfy release < impulse_start < impulse_end")
        self.manual_drops.append(ManualDrop(file_key(file), int(release), int(impulse_start), int(impulse_end)))

    def manual_drops_for(self, file):
        key = file_key(file)
        return [m for m in self.manual_drops if m.file == key]

    def clear_manual_drops(self, file):
        key = file_key(file)
        self.manual_drops = [m for m in self.manual_drops if m.file != key]

    # ---------- Saving and loading ----------

    def detection_dict(self):
        """The detection settings as saved: {"method": "falls" or "legacy", **thresholds}."""
        method = "legacy" if isinstance(self.detection, LegacyDetectionConfig) else "falls"
        return json.loads(json.dumps({"method": method, **asdict(self.detection)}))

    def to_dict(self):
        from bluedrop import __version__
        data = asdict(self)
        data["detection"] = self.detection_dict()
        data["config_version"] = CONFIG_VERSION
        # The library version that wrote the config, so results can be traced to the code that made them
        data["bluedrop_version"] = __version__
        return data

    @classmethod
    def from_dict(cls, data):
        data = dict(data)
        version = data.pop("config_version", CONFIG_VERSION)
        data.pop("bluedrop_version", None)
        if version > CONFIG_VERSION:
            raise ValueError(f"Config version {version} is newer than this library supports ({CONFIG_VERSION})")
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"Unknown config keys: {sorted(unknown)}")
        detection = dict(data.pop("detection", {}))
        # Configs saved before the fall detector have no "method" and are legacy settings
        method = detection.pop("method", "legacy" if detection else "falls")
        data["detection"] = _detection_from_dict(method, detection)
        data["drop_type_overrides"] = [DropTypeOverride(**o) for o in data.get("drop_type_overrides", [])]
        data["manual_drops"] = [ManualDrop(**m) for m in data.get("manual_drops", [])]
        data["drop_decisions"] = [DropDecision(**d) for d in data.get("drop_decisions", [])]
        data["reviewed_files"] = [ReviewedFile(**r) for r in data.get("reviewed_files", [])]
        return cls(**data)

    def save(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load(cls, path):
        with open(path) as f:
            return cls.from_dict(json.load(f))


def _tuples(data, keys):
    return {k: tuple(v) if k in keys and isinstance(v, list) else v for k, v in data.items()}


def _detection_from_dict(method, data):
    if method == "legacy":
        cls, tuple_keys = LegacyDetectionConfig, ("start_accel_lim_g", "release_bounds_g")
    elif method == "falls":
        cls, tuple_keys = FallDetectionConfig, ()
    else:
        raise ValueError(f"Unknown detection method {method!r}")
    unknown = set(data) - {f.name for f in fields(cls)}
    if unknown:
        raise ValueError(f"Unknown detection keys: {sorted(unknown)}")
    data = _tuples(data, tuple_keys)
    if method == "falls" and "phases" in data:
        phase = dict(data["phases"])
        unknown = set(phase) - {f.name for f in fields(PhaseDetectionConfig)}
        if unknown:
            raise ValueError(f"Unknown phase detection keys: {sorted(unknown)}")
        data["phases"] = PhaseDetectionConfig(**_tuples(phase, ("baseline_window_s", "held_band_g")))
    return cls(**data)
