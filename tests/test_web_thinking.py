"""Thinking summaries are collapsible: one latest line while streaming, the full chain on a click."""
from __future__ import annotations

import json

import browser_ui as ui
import test_web_timeline as timeline

page = timeline.page
NL = chr(10)


def show(page, event):
    page.eval(f"show({json.dumps(event)})")


def begin(page):
    page.eval("drawHistory([]); view.state = {busy: true, project: null}; "
              "show({type: 'user', n: 0, text: 'Check tests'}); show({type: 'model_call', turn: 1})")


def test_live_reasoning_streams_into_a_collapsed_block_with_the_latest_line_and_shimmer(page):
    begin(page)
    show(page, {"type": "reasoning", "delta": "**Looking at the tests**" + NL + NL + "First line" + NL + "Latest line"})
    page.wait_for("Boolean(log.querySelector('.think'))")
    assert page.eval("log.querySelector('.think').open") is False
    label = "log.querySelector('.think .think-label')"
    assert page.eval(f"{label}.textContent") == "Latest line"
    assert page.eval(f"{label}.classList.contains('shimmer')") is True
    assert "First line" in page.eval("log.querySelector('.think-text').textContent")
    assert page.eval("log.querySelector('.think-body').getBoundingClientRect().height") == 0
    ui.review_screenshots(page, "thinking-streaming")
    show(page, {"type": "reasoning", "delta": NL + "Newest line"})
    assert page.eval(f"{label}.textContent") == "Newest line"
    ui.click(page, ".think > summary")
    page.wait_for("log.querySelector('.think').open")
    assert page.eval("log.querySelector('.think-body').getBoundingClientRect().height") > 0
    assert page.eval("log.querySelector('.think-text').textContent").endswith("Newest line")
    show(page, {"type": "block_end"})
    show(page, {"type": "text", "delta": "Tests pass."})
    page.wait_for("Boolean(log.querySelector('.say:not(.think)'))")
    assert page.eval(f"{label}.classList.contains('shimmer')") is False
    assert page.eval(f"{label}.textContent") == "Newest line"
    classes = ("[...log.children].map(n => n.matches('.you') ? 'you' : n.matches('.think') ? 'think' : "
               "n.matches('.say') ? 'say' : n.className).slice(0, 3)")
    assert page.eval(classes) == ["you", "think", "say"]


def test_history_keeps_thoughts_collapsed_and_answers_and_tools_visible(page):
    events = [{"type": "user", "text": "Check tests", "n": 0},
              {"type": "thought", "text": "**Old title**" + NL + "Hidden old reasoning"},
              {"type": "tool", "name": "bash", "args": {"command": "pytest -q", "description": "Run tests"},
               "ok": True, "done": True, "output": "All tests passed", "status": "0.1s"},
              {"type": "thought", "text": "Another old line" + NL + "More recent line"},
              {"type": "assistant", "text": "Tests pass."},
              {"type": "turn_end", "status": "replied", "summary": ""}]
    page.eval(f"drawHistory({json.dumps(events)})")
    page.wait_for("document.querySelectorAll('.think').length === 2")
    assert page.eval("[...document.querySelectorAll('.think')].every(n => !n.open)") is True
    assert page.eval("[...document.querySelectorAll('.think .think-label')].map(n => n.textContent)") == [
        "Hidden old reasoning", "More recent line"]
    assert page.eval("document.querySelector('.think-body').getBoundingClientRect().height") == 0
    assert page.eval("log.querySelector('.say:not(.think)').textContent").startswith("Tests pass.")
    assert page.eval("document.querySelector('.step .cmd').textContent") == "Run tests"
    ui.click(page, ".think > summary")
    page.wait_for("document.querySelector('.think').open")
    assert "Hidden old reasoning" in page.eval("document.querySelector('.think-text').textContent")


def test_general_has_no_reasoning_display_controls(page):
    page.eval("view.overview.ready = true; void openSettings('defaults')")
    page.wait_for("Boolean(document.querySelector('.progress-setting'))")
    assert "The model's thinking" not in page.eval("document.querySelector('#dialog .pane').textContent")
    assert "As text, as a title" not in page.eval("document.querySelector('#dialog .pane').textContent")
    assert page.eval("document.querySelector('.suggestion-setting') !== null")
