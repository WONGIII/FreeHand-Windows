"""The composer shows the session's context window and average generation speed; its panel totals what it used."""
from __future__ import annotations

import json

import browser_ui as ui
import test_web_e2e as e2e
import test_workbench as wb
from test_web_workbench import start

client = wb.client
chrome_page = e2e.chrome_page

BASE = {
    "busy": False, "context_tokens": 221000, "context_window": 1000000, "tokens_per_s": 259.8,
    "usage": {"input_tokens": 280_000_000, "output_tokens": 564_000, "cached_tokens": 279_400_000,
              "cache_write_tokens": 0, "total_tokens": 280_564_000},
}


def with_state(page, **changes):
    page.eval(f"setState({{...view.state, ...{json.dumps(changes)}}})")


def rows(page):
    return page.eval("[...document.querySelectorAll('.pop.usage-pop .usage-row')].map(r => "
                     "[r.children[0].textContent, r.children[1].textContent])")


def test_composer_shows_context_window_tokens_and_speed(client, chrome_page):
    sid = wb.create(client)
    start(chrome_page, client, sid)
    chrome_page.set_viewport(1440, 900)
    assert chrome_page.eval("$('speed').hidden") is True              # no model call yet: no speed
    with_state(chrome_page, **BASE)
    assert chrome_page.eval("$('usage').hidden") is False
    assert chrome_page.eval("$('usage').textContent") == "22.1%"
    assert chrome_page.eval("$('speed').hidden") is False             # shown while idle too
    assert chrome_page.eval("$('speed').textContent") == "259.8 tok/s"
    # the speed sits on the same line as the context meter and model, not below them
    centers = chrome_page.eval("""['#speed', '#usage .usage-pct', '#model .name'].map(sel => {
      const node = document.querySelector(sel), range = document.createRange();
      range.selectNodeContents(node);
      const box = range.getBoundingClientRect();
      return +((box.top + box.bottom) / 2).toFixed(1);
    })""")
    assert max(centers) - min(centers) <= 1.0, centers
    # the ring uses the composer's neutral grey, not the accent blue
    meter_filter = "getComputedStyle($('usage').querySelector('.usage-meter')).backgroundImage"
    muted = chrome_page.eval("getComputedStyle($('usage').querySelector('.usage-pct')).color")
    assert muted in chrome_page.eval(meter_filter)

    ui.click(chrome_page, "#usage")
    chrome_page.wait_for("Boolean(document.querySelector('.pop.usage-pop'))")
    assert chrome_page.eval("document.querySelector('.usage-title').textContent") == "Context window"
    assert chrome_page.eval("document.querySelector('.usage-figure').textContent") == "221K / 1.0M (22.1%)"
    assert rows(chrome_page) == [
        ["Total tokens", "280.6M"], ["Input", "280.0M"], ["Output", "564K"], ["Cached read", "279.4M"],
        ["Average cache hit rate", "99.8%"]]
    assert chrome_page.eval("document.querySelector('.usage-bar').getAttribute('aria-valuenow')") == "22.1"
    assert chrome_page.eval("document.querySelector('.usage-bar i').style.width") == "22.1%"

    # Chinese chrome and numbers in the reference's 万/亿 style
    chrome_page.eval("freehandLanguage('zh'); drawUsage()")
    chrome_page.wait_for("document.querySelector('.usage-title').textContent === '上下文窗口'")
    assert chrome_page.eval("document.querySelector('.usage-figure').textContent") == "22.1万 / 100万 (22.1%)"
    assert rows(chrome_page) == [
        ["总 Token", "2.8亿"], ["输入", "2.8亿"], ["输出", "56.4万"], ["缓存读取", "2.8亿"],
        ["平均缓存命中率", "99.8%"]]
    chrome_page.eval("freehandLanguage('en'); drawUsage()")
    chrome_page.wait_for("document.querySelector('.usage-title').textContent === 'Context window'")
    ui.review_screenshots(chrome_page, "usage-meter")

    ui.key(chrome_page, "Escape")
    chrome_page.wait_for("!document.querySelector('.pop.usage-pop')")
    assert chrome_page.eval("$('usage').getAttribute('aria-expanded')") == "false"

    # a usage event updates both the session speed and the panel while it is open, idle or working
    with_state(chrome_page, busy=True)
    chrome_page.eval("""showEvent({type: 'usage', state: {...view.state, busy: true, context_tokens: 500000,
      tokens_per_s: 123.4, usage: {...view.state.usage, input_tokens: 300000000, cached_tokens: 299700000,
      output_tokens: 600000, total_tokens: 300600000}}}); true""")
    chrome_page.wait_for("$('speed').textContent === '123.4 tok/s'")
    assert chrome_page.eval("$('speed').hidden") is False
    assert chrome_page.eval("$('usage').textContent") == "50.0%"
    ui.click(chrome_page, "#usage")
    chrome_page.wait_for("Boolean(document.querySelector('.pop.usage-pop'))")
    assert chrome_page.eval("document.querySelector('.usage-figure').textContent") == "500K / 1.0M (50.0%)"
    assert rows(chrome_page)[-1] == ["Average cache hit rate", "99.9%"]
    with_state(chrome_page, busy=False)
    assert chrome_page.eval("$('speed').hidden") is False             # still shown after the turn ends
    assert chrome_page.eval("$('speed').textContent") == "123.4 tok/s"

    # a narrow window keeps the bar, the popover and the page in bounds
    chrome_page.eval("closeMenus()")
    chrome_page.set_viewport(390, 800)
    with_state(chrome_page, busy=False, tokens_per_s=259.8)
    chrome_page.wait_for("!$('speed').hidden")
    chrome_page.wait_for("$('speed').textContent === '259.8 tok/s'")
    assert chrome_page.eval("document.documentElement.scrollWidth <= innerWidth")
    ui.click(chrome_page, "#usage")
    chrome_page.wait_for("Boolean(document.querySelector('.pop.usage-pop'))")
    box = chrome_page.eval("(() => {const r = document.querySelector('.pop.usage-pop').getBoundingClientRect(); "
                           "return [r.left, r.top, r.right, r.bottom];})()")
    assert box[0] >= 8 and box[1] >= 8 and box[2] <= 390 - 8 and box[3] <= 800 - 8
    assert chrome_page.eval("document.documentElement.scrollWidth <= innerWidth")
    assert not chrome_page.exceptions
