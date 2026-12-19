"""Thinking summaries fold into the worked run in order; one latest line while live, then the time it took."""
from __future__ import annotations

import json
import re

import browser_ui as ui
import test_web_timeline as timeline

page = timeline.page
NL = chr(10)
DURATION = re.compile(r"^Thought for \d+s$")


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
    page.wait_for("!log.querySelector('.think-label').classList.contains('shimmer')")
    assert DURATION.match(page.eval(f"{label}.textContent"))
    classes = ("[...log.children].map(n => n.matches('.you') ? 'you' : n.matches('.think') ? 'think' : "
               "n.matches('.say') ? 'say' : n.className).slice(0, 3)")
    assert page.eval(classes) == ["you", "think", "say"]
    # a turn with no commands has no Worked fold: the thought stays above the answer
    page.eval("setState({...view.state, busy: false}); show(" + json.dumps({"type": "turn_end", "status": "done"}) + ")")
    assert page.eval("log.querySelectorAll('.turn .think').length") == 0
    assert page.eval("log.querySelectorAll('.think').length") == 1


def test_reasoning_parts_of_one_call_merge_into_one_thought_block(page):
    begin(page)
    show(page, {"type": "reasoning_part"})
    show(page, {"type": "reasoning", "delta": "**First part**" + NL + "line one"})
    show(page, {"type": "block_end"})
    show(page, {"type": "reasoning_part"})
    show(page, {"type": "reasoning", "delta": "**Second part**" + NL + "line two"})
    show(page, {"type": "block_end"})
    assert page.eval("document.querySelectorAll('.think').length") == 1
    text = page.eval("log.querySelector('.think-text').textContent")
    assert "line one" in text and "line two" in text and (NL + NL) in text
    assert page.eval("log.querySelector('.think-label').textContent") == "line two"
    show(page, {"type": "text", "delta": "Answer."})
    page.wait_for("Boolean(log.querySelector('.say:not(.think)'))")
    assert page.eval("document.querySelectorAll('.think').length") == 1
    assert DURATION.match(page.eval("log.querySelector('.think-label').textContent"))


def test_thoughts_fold_into_the_worked_run_in_chronological_order_and_collapse_with_it(page):
    begin(page)
    show(page, {"type": "reasoning", "delta": "First thought"})
    show(page, {"type": "block_end"})
    show(page, {"type": "tool_start", "name": "bash", "args": {"command": "ls", "description": "List files"}})
    show(page, {"type": "tool_end", "name": "bash", "ok": True, "status": "0.1s", "output": "a b"})
    show(page, {"type": "model_call", "turn": 2})
    show(page, {"type": "reasoning", "delta": "Second thought"})
    show(page, {"type": "block_end"})
    show(page, {"type": "text", "delta": "Done."})
    page.wait_for("Boolean(log.querySelector('.say:not(.think)'))")
    page.eval("setState({...view.state, busy: false}); show(" + json.dumps({"type": "turn_end", "status": "done"}) + ")")
    page.wait_for("Boolean(log.querySelector('.turn'))")
    assert page.eval("log.querySelector('.turn').open") is False
    assert page.eval("[...log.children].filter(n => n.matches('.think')).length") == 0
    assert page.eval("document.querySelectorAll('.turn .think').length") == 2
    labels = page.eval("[...document.querySelectorAll('.turn .think .think-label')].map(n => n.textContent)")
    assert all(DURATION.match(label) for label in labels), labels
    order = ("[...document.querySelector('.turn > .body').children].map(n => n.matches('.think') ? 'think' : "
             "n.matches('.work') ? 'work' : n.className)")
    assert page.eval(order) == ["think", "work", "think"]
    assert page.eval("!document.querySelector('.turn .think').checkVisibility()")
    ui.click(page, ".turn > summary")
    page.wait_for("document.querySelector('.turn').open")
    assert page.eval("document.querySelector('.turn .think').checkVisibility()")
    ui.click(page, ".turn .think > summary")
    page.wait_for("document.querySelector('.turn .think').open")
    assert page.eval("document.querySelector('.turn .think-text').textContent") == "First thought"


def test_history_keeps_thought_durations_inside_collapsed_worked_runs(page):
    events = [{"type": "user", "text": "Check tests", "n": 0},
              {"type": "thought", "text": "**Old title**" + NL + "Hidden old reasoning", "seconds": 3.2},
              {"type": "tool", "name": "bash", "args": {"command": "pytest -q", "description": "Run tests"},
               "ok": True, "done": True, "output": "All tests passed", "status": "0.1s"},
              {"type": "thought", "text": "Another old line" + NL + "More recent line"},
              {"type": "assistant", "text": "Tests pass."},
              {"type": "turn_end", "status": "replied", "summary": ""}]
    page.eval(f"drawHistory({json.dumps(events)})")
    page.wait_for("document.querySelectorAll('.think').length === 2")
    assert page.eval("log.querySelector('.turn').open") is False
    assert page.eval("document.querySelectorAll('.turn .think').length") == 2
    assert page.eval("[...document.querySelectorAll('.think .think-label')].map(n => n.textContent)") == [
        "Thought for 3s", "Thought"]
    assert page.eval("!document.querySelector('.think').checkVisibility()")
    assert page.eval("log.querySelector('.say:not(.think)').textContent").startswith("Tests pass.")
    ui.click(page, ".turn > summary")
    page.wait_for("document.querySelector('.turn').open")
    order = ("[...document.querySelector('.turn > .body').children].map(n => n.matches('.think') ? 'think' : "
             "n.matches('.work') ? 'work' : n.className)")
    assert page.eval(order) == ["think", "work", "think"]
    assert page.eval("document.querySelector('.step .cmd').textContent") == "Run tests"
    ui.click(page, ".turn .think > summary")
    page.wait_for("document.querySelector('.turn .think').open")
    assert "Hidden old reasoning" in page.eval("document.querySelector('.turn .think-text').textContent")


def test_expanded_thinking_text_takes_its_full_height_and_does_not_trap_scrolling(page):
    long = NL.join(f"line {i} " + "detail " * 20 for i in range(120))
    events = [{"type": "user", "text": "Think hard", "n": 0},
              {"type": "thought", "text": long, "seconds": 2},
              {"type": "tool", "name": "bash", "args": {"command": "echo ok"}, "ok": True, "output": "ok",
               "status": "0.1s"},
              {"type": "assistant", "text": "Done."},
              {"type": "turn_end", "status": "replied", "summary": ""}]
    page.set_viewport(900, 400)
    page.eval(f"drawHistory({json.dumps(events)})")
    ui.click(page, ".turn > summary")
    page.wait_for("document.querySelector('.turn').open")
    page.eval("document.querySelector('.turn .think > summary').click(); true")
    metrics = page.eval("""(() => {
      const body = document.querySelector('.think-body'), style = getComputedStyle(body), log = $('log');
      log.scrollTop = log.scrollHeight;
      return {overflow: style.overflowY, maxHeight: style.maxHeight,
              bodyScroll: body.scrollHeight, bodyClient: body.clientHeight,
              fromBottom: log.scrollHeight - log.scrollTop - log.clientHeight};
    })()""")
    assert metrics["overflow"] == "visible" and metrics["maxHeight"] == "none"
    assert metrics["bodyScroll"] <= metrics["bodyClient"] + 1
    assert metrics["fromBottom"] <= 1


def test_general_has_no_reasoning_display_controls(page):
    page.eval("view.overview.ready = true; void openSettings('defaults')")
    page.wait_for("Boolean(document.querySelector('.progress-setting'))")
    assert "The model's thinking" not in page.eval("document.querySelector('#dialog .pane').textContent")
    assert "As text, as a title" not in page.eval("document.querySelector('#dialog .pane').textContent")
    assert page.eval("document.querySelector('.suggestion-setting') !== null")
