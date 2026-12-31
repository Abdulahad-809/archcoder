# Build with:  pyinstaller packaging/archcoder.spec
# One file, no console window. UPX is off because compressed programs often trigger antivirus warnings.
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis([str(root / "packaging" / "launcher.py")], pathex=[str(root)],
             datas=[(str(root / "packaging" / "icon.png"), "packaging"),
                    (str(root / "archcoder" / "resources"), "archcoder/resources")],
             excludes=["unittest", "pydoc", "test", "setuptools", "pip"])
exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, [], name="ArchCoder", console=False, upx=False,
          icon=str(root / "packaging" / "icon.ico"), version=str(root / "packaging" / "version.txt"))
