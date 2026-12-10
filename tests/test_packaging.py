"""The built distributions ship the PEP 561 marker so consumers get types."""

import os
import subprocess
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _build(out: Path) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(
        ["uv", "build", "--out-dir", str(out), str(ROOT)],
        check=True,
        capture_output=True,
        env=env,
    )


def test_wheel_and_sdist_include_py_typed(tmp_path: Path) -> None:
    _build(tmp_path)
    (wheel,) = tmp_path.glob("*.whl")
    (sdist,) = tmp_path.glob("*.tar.gz")

    with zipfile.ZipFile(wheel) as zf:
        assert "channel_format/py.typed" in zf.namelist()
    with tarfile.open(sdist) as tf:
        names = tf.getnames()
    assert any(n.endswith("/src/channel_format/py.typed") for n in names)
