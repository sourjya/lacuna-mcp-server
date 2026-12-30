"""`lacuna scan` must run when the MCP SDK cannot be imported.

The scan CLI is a deterministic, model-free gate. It used to import
`mcp.server.fastmcp` through every tool module, so an install that resolved
an incompatible MCP SDK (2.x removed `mcp.server.fastmcp`) broke the gate
with exit 2. This test runs the CLI in a subprocess with every `mcp` import
blocked and checks that the scan still completes.
"""

import json
import subprocess
import sys
from pathlib import Path

# Runs inside the child interpreter: refuse any `mcp` import, then call the CLI.
_CHILD = """
import importlib.abc, sys

class _BlockMcp(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name == "mcp" or name.startswith("mcp."):
            raise ImportError("mcp blocked by test: " + name)

sys.meta_path.insert(0, _BlockMcp())
for loaded in [m for m in sys.modules if m == "mcp" or m.startswith("mcp.")]:
    del sys.modules[loaded]
from lacuna_mcp_server.cli import main
sys.exit(main(sys.argv[1:]))
"""


def test_scan_runs_without_mcp(tmp_path: Path) -> None:
    (tmp_path / "Makefile").write_text("lint:\n\truff check . || true\n")
    result = subprocess.run(
        [sys.executable, "-c", _CHILD, "scan", str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode in (0, 1), result.stderr
    assert "mcp" not in result.stderr
    data = json.loads((tmp_path / ".lacuna" / "findings.json").read_text())
    assert any(f["rule_id"] == "LG-02" for f in data["findings"])
