"""Compatibility build name; produces the single Final Zero Qt application."""
from pathlib import Path
exec(compile((Path(SPECPATH) / "FinalZero.spec").read_text(encoding="utf-8"), "FinalZero.spec", "exec"))
