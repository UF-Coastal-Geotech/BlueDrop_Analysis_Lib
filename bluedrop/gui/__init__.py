"""
The BlueDrop desktop app (optional: `pip install bluedrop[gui]`). Start it with `bluedrop gui [FOLDER]` or
`python -m bluedrop.gui [FOLDER]`, where FOLDER is a project's output folder or a data folder.
"""


def main(argv=None):
    try:
        import pyqtgraph  # noqa: F401
        from PySide6 import QtWidgets  # noqa: F401
    except ImportError as err:
        raise SystemExit(f"The BlueDrop app needs PySide6 and pyqtgraph ({err}). "
                         "Install them with: pip install 'bluedrop[gui]'") from err
    from bluedrop.gui.app import main as run
    return run(argv)
