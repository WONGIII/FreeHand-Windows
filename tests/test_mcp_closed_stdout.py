"""A live MCP process can close stdout before exiting; report it as a transport error."""
from __future__ import annotations

import sys
import time

import pytest

from freehand import mcp

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="a Windows anonymous pipe does not signal EOF while the child is still alive")
CLOSES_STDOUT = "import sys, time; sys.stdout.close(); time.sleep(15)"   # closes the handle too, not only fd 1


def test_a_server_that_closes_stdout_without_exiting_reports_an_mcp_error():
    transport = mcp.Stdio({"command": sys.executable, "args": ["-c", CLOSES_STDOUT]})
    try:
        with pytest.raises(mcp.McpError, match="closed.*output"):
            transport.receive(1)
        assert transport.proc.poll() is None
    finally:
        transport.proc.terminate()
        transport.close()


def test_a_server_that_closes_stdout_fails_subsequent_receives_immediately():
    transport = mcp.Stdio({"command": sys.executable, "args": ["-c", CLOSES_STDOUT]})
    try:
        with pytest.raises(mcp.McpError, match="closed.*output"):
            transport.receive(5)
        started = time.monotonic()
        with pytest.raises(mcp.McpError, match="closed.*output"):
            transport.receive(5)
        assert time.monotonic() - started < 1.0
        transport.proc.terminate()
        transport.proc.wait(3)
        with pytest.raises(mcp.McpError, match="stopped"):
            transport.receive(1)
    finally:
        transport.proc.terminate()
        transport.close()
