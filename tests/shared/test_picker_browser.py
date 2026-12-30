import mimetypes
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from django.contrib.staticfiles import finders
from django.http import HttpResponse
from django.middleware.csp import ContentSecurityPolicyMiddleware
from django.template import engines
from django.template.loader import render_to_string
from django.test import RequestFactory

from shared.ui.views import pick_list_context

pytestmark = [pytest.mark.area_pages, pytest.mark.starter_only]


def test_picker_ignores_out_of_order_responses(tmp_path):
    browser = next(
        (
            path
            for name in ("chromium", "chromium-browser", "google-chrome")
            if (path := shutil.which(name))
        ),
        None,
    )
    if not browser:
        pytest.skip("Chromium is not installed")

    old_started = threading.Event()
    release_old = threading.Event()
    old_finished = threading.Event()
    csp = ContentSecurityPolicyMiddleware(lambda request: HttpResponse())(
        RequestFactory().get("/")
    )["Content-Security-Policy"]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path)
            if path.path == "/old-started":
                old_started.wait(15)
                content = b""
            elif path.path == "/release-old":
                release_old.set()
                old_finished.wait(15)
                content = b""
            elif path.path.startswith("/static/"):
                name = path.path.removeprefix("/static/")
                static_file = finders.find(name)
                if not static_file:
                    self.send_error(404)
                    return
                content = Path(static_file).read_bytes()
            elif path.path == "/dev/patterns/":
                params = parse_qs(path.query)
                if params.get("q") == ["Choice 02"] and not params.get("theme"):
                    old_started.set()
                    release_old.wait(15)
                request = RequestFactory().get(self.path)
                context = pick_list_context(request)
                context["clear_oob"] = context["clear_filters"]
                content = render_to_string(
                    "shared/patterns/pick_results.html", context
                ).encode()
            elif path.path == "/monitor.js":
                content = b"""
window.cspViolations = [];
document.addEventListener("securitypolicyviolation", event => {
  window.cspViolations.push(event.violatedDirective);
  const result = document.querySelector("#result");
  if (result) result.textContent = "CSP violation: " + window.cspViolations.join(", ");
});
"""
            elif path.path == "/harness.js":
                content = b"""
window.addEventListener("error", event => {
  document.querySelector("#result").textContent = event.message;
});
document.addEventListener("DOMContentLoaded", async () => {
  const result = document.querySelector("#result");
  function check(condition, message) {
    if (!condition) throw new Error(message);
  }
  function settled(action) {
    return new Promise(resolve => {
      document.body.addEventListener("htmx:afterSettle", resolve, {once: true});
      action();
    });
  }
  function pause(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
  try {
    const search = document.querySelector('[name=q]');
    let requests = 0;
    document.body.addEventListener("htmx:beforeRequest", () => requests++);
    function filter(value) {
      search.value = value;
      search.dispatchEvent(new Event("input", {bubbles: true}));
    }
    const theme = document.querySelector('[name=theme]');
    document.querySelector("#picker-choice-1").click();
    result.textContent = "old request did not start";
    await new Promise(resolve => {
      document.body.addEventListener("htmx:beforeRequest", resolve, {once: true});
      filter("Choice 02");
    });
    await fetch("/old-started");
    check(document.querySelector("#picker-results fieldset").disabled, "choices not protected");
    result.textContent = "new filter did not settle";
    await settled(() => {
      theme.value = "Creative";
      theme.dispatchEvent(new Event("change", {bubbles: true}));
    });
    await fetch("/release-old");
    const results = document.querySelector("#picker-results");
    const url = new URL(location.href);
    check(results.querySelector('input[type=hidden][value="1"]') &&
        results.textContent.includes("Showing 1 of 30") &&
        results.textContent.includes("Creative") && url.searchParams.get("q") === "Choice 02" &&
        url.searchParams.get("theme") === "Creative", "stale filter");
    const input = results.querySelector('[value="2"]');
    input.focus();
    const count = requests;
    input.click();
    await pause(0);
    check(requests === count && input.checked && document.activeElement === input,
          "selection sent a request");
    search.focus();
    result.textContent = "search did not settle";
    const filtered = settled(() => filter("Choice 0"));
    await pause(299);
    check(requests === count, "search not debounced");
    await pause(1);
    check(requests === count + 1, "search did not run after 300ms");
    await filtered;
    const selected = document.querySelector("#picker-choice-2");
    check(selected && selected.checked && document.activeElement === search &&
        document.querySelector("#picker-results").textContent.includes("Showing 4 of 30"),
        "filter lost selection or focus");
    result.textContent = "submit did not settle";
    await settled(() => search.form.requestSubmit(search.form.querySelector('button[type=submit]')));
    check(requests === count + 2 && document.activeElement === search, "submit failed");
    result.textContent = "clear did not settle";
    await settled(() => document.querySelector("#picker-clear").click());
    check(document.querySelector("#picker-choice-2").checked &&
        document.querySelector("#picker-search").value === "" &&
        document.querySelector("#picker-theme").value === "" &&
        document.querySelector("#picker-results").textContent.includes("Showing 30 of 30"),
        "clear failed");
    const favourite = document.querySelector('[name=favourite]');
    const beforeChip = requests;
    result.textContent = "chip did not settle";
    await settled(() => {
      favourite.click();
      check(requests === beforeChip + 1, "chip request was not immediate");
    });
    check(requests === beforeChip + 1 && favourite.checked &&
        document.querySelector("#picker-results").textContent.includes("Showing 15 of 30"),
        "chip did not update results");
    const searchAfterClear = document.querySelector("#picker-search");
    searchAfterClear.value = "Choice 04";
    const beforeEnter = requests;
    result.textContent = "Enter did not settle";
    await settled(() => searchAfterClear.form.requestSubmit(
      searchAfterClear.form.querySelector('button[type=submit]')
    ));
    check(requests === beforeEnter + 1 && favourite.checked &&
        document.querySelector("#picker-results").textContent.includes("Showing 1 of 30") &&
        document.querySelector("#picker-results").textContent.includes("Favourites"),
        "Enter cleared filters");
    check(!window.cspViolations.length, "CSP violation: " + window.cspViolations.join(", "));
    result.textContent = "passed";
  } catch (error) {
    result.textContent = error.message;
  }
});
"""
            else:
                context = pick_list_context(RequestFactory().get("/"))
                template = engines["django"].from_string(
                    '{% extends "shared/base.html" %}'
                    '{% block head %}<script src="/harness.js" defer></script>{% endblock %}'
                    '{% block content %}{% include "shared/patterns/pick_list.html" %}'
                    '<output id="result">starting</output>{% endblock %}'
                )
                content = (
                    template.render(context)
                    .replace("<head>", '<head><script src="/monitor.js"></script>', 1)
                    .encode()
                )
            self.send_response(200)
            self.send_header("Content-Security-Policy", csp)
            self.send_header(
                "Content-Type",
                mimetypes.guess_type(path.path)[0] or "text/html",
            )
            self.end_headers()
            try:
                self.wfile.write(content)
            except BrokenPipeError:
                pass
            finally:
                if (
                    path.path == "/dev/patterns/"
                    and params.get("q") == ["Choice 02"]
                    and not params.get("theme")
                ):
                    old_finished.set()

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run(
            [
                browser,
                "--headless",
                "--no-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                "--virtual-time-budget=10000",
                f"--user-data-dir={tmp_path / 'chromium'}",
                "--dump-dom",
                f"http://127.0.0.1:{server.server_port}/",
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )
        status = result.stdout.split('<output id="result">', 1)[-1].split(
            "</output>", 1
        )[0]
        assert status == "passed", status
    finally:
        release_old.set()
        server.shutdown()
        server.server_close()
        thread.join()
