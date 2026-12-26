"""Executable architecture boundaries, including imports inside functions."""

import ast
import re
import sys
from graphlib import TopologicalSorter
from pathlib import Path

from sunhive_immich.application.registry import DIAGNOSTIC, NAMES

PACKAGE = Path("src/sunhive_immich")
ALLOWED = {
    "domain": set(),
    "ports": {"domain"},
    "application": {"ports", "domain"},
    "adapters": {"ports", "domain", "application"},
}
# Explicit internal implementation edges. No other adapter may wire providers.
INTERNAL = {
    "account_secrets": {"credentials"},
    "url_import": {"public_https", "restricted"},
    "cimd": {"public_https", "restricted"},
    "immich": {"v4_search", "v4.http"},
    "archive": {"database.sqlite.archive"},
    "database.sqlite.archive": {"database.sqlite._schema", "database.sqlite._location"},
    "mcp_server": {"mcp.schemas"},
    "curation": {"mcp.schemas"},
    "workbench": {"mcp.schemas", "mcp.staging"},
    "mcp.staging": {"mcp.schemas"},
    "transfer_tools": {"mcp.staging", "mcp.schemas"},
    "insights_tools": {"mcp.schemas"},
    "v4.api": {"v4.http"},
    "v4.transfers": {"v4.api"},
    "v4.metadata": {"v4.api", "v4.metadata_groups"},
    "v4.metadata_groups": {"v4.api"},
    "v4.collections": {"v4.api", "v4.catalog", "v4.events"},
    "v4.catalog": {"v4.api", "v4_search"},
    "v4.events": {"v4.catalog"},
    "database.sqlite.staging": {"database.sqlite._location"},
    "database.sqlite.link_receipts": {"database.sqlite._location"},
    "database.sqlite.version_lineage": {"database.sqlite._location"},
    "oauth_http": {"cimd", "remote_http"},
    "database.sqlite.oauth": {"database.sqlite._location"},
    "database.sqlite.accounts": {"database.sqlite._location"},
    "v4.reports": {"v4.api", "v4_search"},
    "report_tools": {"mcp.schemas"},
}
SQL = re.compile(
    r"\b(?:select\s+.+?\s+from|insert\s+(?:or\s+replace\s+)?into|update\s+\w+\s+set|delete\s+from|create\s+(?:table|index)|pragma\s+\w+|begin\s+immediate)\b",
    re.I | re.S,
)


def modules():
    return {
        ".".join(p.relative_to("src").with_suffix("").parts): ast.parse(
            p.read_text(), filename=str(p)
        )
        for p in PACKAGE.rglob("*.py")
    }


def imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module
            yield node.module
            for item in node.names:
                yield f"{node.module}.{item.name}"
        elif isinstance(node, ast.Import):
            yield from (item.name for item in node.names)


def test_dependencies_point_inward():
    files = modules()
    edges = {}
    for module, tree in files.items():
        layer = module.split(".")[1]
        edges[module] = set()
        for name in imports(tree):
            root, *parts = name.split(".")
            if root in {"sqlite3", "sqlalchemy", "psycopg", "aiosqlite"}:
                assert module.startswith("sunhive_immich.adapters.database."), module
            if root != "sunhive_immich":
                if layer in {"application", "domain", "ports"}:
                    assert root in sys.stdlib_module_names, (module, name)
                continue
            if name in files:
                edges[module].add(name)
            if layer in ALLOWED:
                assert parts and parts[0] in ALLOWED[layer] | {layer}, (module, name)
                if parts[0] == layer == "adapters":
                    owner = module.removeprefix("sunhive_immich.adapters.")
                    target = ".".join(parts[1:])
                    assert any(
                        target == t or target.startswith(t + ".")
                        for t in INTERNAL.get(owner, set())
                    ), (owner, target)
            else:
                assert layer in {"bootstrap", "__init__"}, module
    assert set(TopologicalSorter(edges).static_order()) == set(files)


def test_provider_details_are_confined():
    for module, tree in modules().items():
        if module.startswith("sunhive_immich.adapters.database."):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not SQL.search(node.value), (module, node.lineno)
                if module.split(".")[1] in {"application", "domain", "ports"}:
                    assert node.value not in {
                        "exifInfo",
                        "isFavorite",
                        "isArchived",
                        "isTrashed",
                        "originalPath",
                        "fileCreatedAt",
                        "ownerId",
                    }, (module, node.value)
            if module.endswith(
                (
                    ".bootstrap",
                    ".application.organization",
                    ".domain.organization",
                    ".ports.organization",
                    ".adapters.workbench",
                )
            ):
                assert not (isinstance(node, ast.Name) and node.id == "Any"), module


def test_tool_names_and_registry_match():
    names = set()
    for module, tree in modules().items():
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for deco in node.decorator_list:
                if not (
                    isinstance(deco, ast.Call)
                    and isinstance(deco.func, ast.Attribute)
                    and deco.func.attr == "tool"
                ):
                    continue
                assert not deco.args and all(k.arg != "name" for k in deco.keywords), module
                assert re.fullmatch(r"[a-z]+(?:_[a-z][a-z0-9]*)+", node.name)
                assert node.name not in names, node.name
                names.add(node.name)
    assert NAMES | {DIAGNOSTIC} <= names


def test_ci_runner_and_release_policy():
    for workflow in Path(".github/workflows").glob("*.yml"):
        text = workflow.read_text()
        labels = re.findall(r"^\s*runs-on:\s*(.+)$", text, re.M)
        assert labels and all(
            re.fullmatch("blacksmith-[0-9]+vcpu-ubuntu-[0-9]+", label) for label in labels
        )
        assert "pull_request" not in text
        assert "types: [published]" in text
        if "  push:" in text:
            assert "branches: ['checks/workbench/*']" in text
