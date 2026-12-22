import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from django.conf import settings
from django.template.loader import render_to_string
from django.test import RequestFactory

from shared.ui.views import pick_list_context

pytestmark = pytest.mark.area_pages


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

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path)
            if path.path == "/wait":
                time.sleep(3.5)
                content = b""
            elif path.path == "/htmx.js":
                content = (
                    settings.BASE_DIR / "shared/static/shared/htmx-2.0.8.min.js"
                ).read_bytes()
            elif path.path == "/dev/patterns/":
                params = parse_qs(path.query)
                if params.get("q") == ["Choice 02"] and not params.get("theme"):
                    time.sleep(0.8)
                request = RequestFactory().get(self.path)
                context = pick_list_context(request)
                context["clear_oob"] = context["clear_filters"]
                content = render_to_string(
                    "shared/patterns/pick_results.html", context
                ).encode()
            else:
                context = pick_list_context(RequestFactory().get("/"))
                form = render_to_string("shared/patterns/pick_list.html", context)
                content = f"""<!doctype html><html><head>
<style>.pick-list__choices {{ height: 40px; overflow: auto }}</style>
<script src="/htmx.js"></script></head>
<body>{form}<output id="result">pending</output><img src="/wait">
<script>
window.addEventListener("error", event => {{
  document.querySelector("#result").textContent = event.message;
}});
document.addEventListener("DOMContentLoaded", () => {{
  const search = document.querySelector('[name=q]');
  let requests = 0;
  document.body.addEventListener("htmx:beforeRequest", () => requests++);
  function filter(value) {{
    search.value = value;
    search.dispatchEvent(new Event("input", {{bubbles: true}}));
  }}
  const theme = document.querySelector('[name=theme]');
  document.querySelector("#picker-choice-1").click();
  setTimeout(() => filter("Choice 02"), 100);
  setTimeout(() => {{
    if (!document.querySelector("#picker-results fieldset").disabled) {{
      document.querySelector("#result").textContent = "choices not protected";
    }}
  }}, 450);
  setTimeout(() => {{
    theme.value = "Creative";
    theme.dispatchEvent(new Event("change", {{bubbles: true}}));
  }}, 500);
  setTimeout(() => {{
    const results = document.querySelector("#picker-results");
    const url = new URL(location.href);
    if (document.querySelector("#result").textContent !== "pending" ||
        !results.querySelector('input[type=hidden][value="1"]') ||
        !results.textContent.includes("Showing 1 of 30") ||
        !results.textContent.includes("Creative") || url.searchParams.get("q") !== "Choice 02" ||
        url.searchParams.get("theme") !== "Creative") {{
      document.querySelector("#result").textContent = "stale filter";
      return;
    }}
    const input = results.querySelector('[value="2"]');
    input.focus();
    input.click();
    const count = requests;
    setTimeout(() => {{
      if (requests !== count || !input.checked || document.activeElement !== input) {{
        document.querySelector("#result").textContent = "selection sent a request";
        return;
      }}
      search.focus();
      filter("Choice 0");
      setTimeout(() => {{
        if (requests !== count) {{
          document.querySelector("#result").textContent = "search not debounced";
          return;
        }}
      }}, 150);
      setTimeout(() => {{
        const selected = document.querySelector("#picker-choice-2");
        if (!selected || !selected.checked || document.activeElement !== search ||
            !document.querySelector("#picker-results").textContent.includes("Showing 4 of 30")) {{
          document.querySelector("#result").textContent = "filter lost selection or focus";
          return;
        }}
        search.form.requestSubmit(search.form.querySelector('button[type=submit]'));
        setTimeout(() => {{
          if (requests !== count + 2 || document.activeElement !== search) {{
            document.querySelector("#result").textContent = "submit failed";
            return;
          }}
          document.querySelector("#picker-clear").click();
          setTimeout(() => {{
            const results = document.querySelector("#picker-results");
            if (!document.querySelector("#picker-choice-2").checked ||
                document.querySelector("#picker-search").value !== "" ||
                document.querySelector("#picker-theme").value !== "" ||
                !results.textContent.includes("Showing 30 of 30")) {{
              document.querySelector("#result").textContent = "clear failed";
              return;
            }}
            const favourite = document.querySelector('[name=favourite]');
            const beforeChip = requests;
            favourite.click();
            setTimeout(() => {{
              if (requests !== beforeChip + 1 || !favourite.checked ||
                  !document.querySelector("#picker-results").textContent.includes("Showing 15 of 30")) {{
                document.querySelector("#result").textContent = "chip did not update results";
                return;
              }}
              const searchAfterClear = document.querySelector("#picker-search");
              searchAfterClear.value = "Choice 04";
              const beforeEnter = requests;
              searchAfterClear.form.requestSubmit(
                searchAfterClear.form.querySelector('button[type=submit]')
              );
              setTimeout(() => {{
                const results = document.querySelector("#picker-results");
                const applied = requests === beforeEnter + 1 && favourite.checked &&
                  results.textContent.includes("Showing 1 of 30") &&
                  results.textContent.includes("Favourites");
                document.querySelector("#result").textContent =
                  applied ? "passed" : "Enter cleared filters";
              }}, 250);
            }}, 250);
          }}, 250);
        }}, 250);
      }}, 600);
    }}, 100);
  }}, 900);
}});
</script></body></html>""".encode()
            self.send_response(200)
            self.end_headers()
            try:
                self.wfile.write(content)
            except BrokenPipeError:
                pass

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
        server.shutdown()
        server.server_close()
        thread.join()
