import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[1] / "src" / "bess_core"


def test_engineering_does_not_import_host_adapters():
    names = ("cad", "cad_exports", "cad_geometry", "cad_maintenance", "cad_motion",
             "checks", "mechanical", "models", "repository", "research", "site_rules", "simulations")
    for name in names:
        source = CORE / (name + ".py")
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                module = (node.module or "").removeprefix("bess_core.").split(".")[0]
                imported = {alias.name.split(".")[0] for alias in node.names} if not module else {module}
            elif isinstance(node, ast.Import):
                imported = {alias.name.removeprefix("bess_core.").split(".")[0] for alias in node.names}
            else:
                continue
            assert imported.isdisjoint({"server", "desktop", "rpc"}), source.name
