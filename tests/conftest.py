import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from generators.dxf.assemble import build_sheet  # noqa: E402
from generators.dxf.model import ProjectModel  # noqa: E402

EXAMPLES = sorted((ROOT / "examples").glob("*.json"))


def load_model(path: Path, **patch) -> ProjectModel:
    data = json.loads(path.read_text(encoding="utf-8"))
    for k, v in patch.items():
        data[k] = v
    return ProjectModel.model_validate(data)


@pytest.fixture(scope="session", params=EXAMPLES, ids=lambda p: p.stem)
def built(request, tmp_path_factory):
    """Собранная схема примера + сохранённый DXF."""
    from generators.dxf.emit import write_dxf
    model = load_model(request.param)
    sheet = build_sheet(model, ROOT)
    out = tmp_path_factory.mktemp("out") / "scheme.dxf"
    write_dxf(sheet, ROOT / "library" / "ITP_UGO_library.dxf", out)
    return sheet, out
