import ast
import sys
from pathlib import Path


def test_dependencies_point_inward():
    package = Path("src/sunhive_immich")
    allowed = {
        "domain": set(),
        "ports": {"domain"},
        "application": {"ports", "domain"},
        "adapters": {"ports", "domain", "application"},
    }
    for layer, deps in allowed.items():
        for path in (package / layer).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom):
                    assert node.level == 0, path
                    imports = [node.module]
                elif isinstance(node, ast.Import):
                    imports = [a.name for a in node.names]
                else:
                    continue
                for name in imports:
                    root, *parts = name.split(".")
                    if root == "sunhive_immich":
                        assert parts and parts[0] in deps | {layer}, (path, name)
                        if layer == parts[0] == "adapters":
                            assert path.stem == "immich" and parts[1:] == ["v4_search"], (
                                path,
                                name,
                            )
                    elif layer != "adapters":
                        assert root in sys.stdlib_module_names, (path, name)
