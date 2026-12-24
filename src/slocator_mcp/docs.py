"""Human-readable documentation served next to the MCP endpoint.

The connector guide lives in ``docs/`` at the project root so it versions with the
server it describes. Rendering it here means publishing documentation never
depends on another repository's deploy.
"""

from __future__ import annotations

import re
from pathlib import Path

import mistune
from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response

from .config_factory import McpConfig, project_root
from .log import get_logger

logger = get_logger(__name__)

DOCS_FILENAME = "mcp-connector.md"
DOCS_TITLE = "Using S Locator in Claude"

# A leading YAML block is metadata for other tools, not page content.
_FRONTMATTER = re.compile(r"\A---\r?\n.*?\r?\n---\r?\n", re.DOTALL)

# Same palette, typeface and card as the connector sign-in page
# (auth-service's mcp_login_page.py), so the MCP-hosted pages read as one product.
_STYLE = """
:root {
  --brand: #115740;
  --heading: #006400;
  --text: #1f2937;
  --border: #e5e7eb;
  --surface: #f3f8f4;
  --line: #dceade;
  color-scheme: light;
}
* { box-sizing: border-box; }
body {
  margin: 0; min-height: 100vh; padding: 24px 16px 40px;
  background: var(--brand); color: var(--text);
  font-family: Montserrat, "Segoe UI", system-ui, -apple-system, sans-serif;
  font-size: 16px; line-height: 1.65;
  -webkit-font-smoothing: antialiased;
}
.page { width: 100%; max-width: 52rem; margin: 0 auto; }
.card {
  background: #fff; border-radius: 8px; padding: 6px 40px 36px;
  box-shadow: 0 10px 15px -3px rgba(0,0,0,.1), 0 4px 6px -4px rgba(0,0,0,.1);
}
.topbar {
  display: flex; align-items: center; justify-content: space-between; gap: 16px;
  padding: 16px 0; border-bottom: 1px solid var(--border);
}
.brand {
  display: inline-flex; align-items: center; gap: 10px;
  color: var(--heading); font-size: .95rem; font-weight: 600; text-decoration: none;
}
.brand img { display: block; width: 34px; height: 34px; }
.nav { color: var(--heading); font-size: .85rem; font-weight: 500; text-decoration: none; }
.nav:hover { text-decoration: underline; }
h1 { margin: 1.75rem 0 .9rem; font-size: 1.75rem; line-height: 1.3; font-weight: 600; color: var(--heading); }
h2 { margin: 2.25rem 0 .65rem; font-size: 1.25rem; line-height: 1.35; font-weight: 600; color: var(--heading); }
h3 { margin: 1.75rem 0 .5rem; font-size: 1.05rem; font-weight: 600; color: var(--heading); }
p { margin: .85rem 0; }
ul, ol { margin: .85rem 0; padding-inline-start: 1.35rem; }
li { margin: .3rem 0; }
a { color: var(--heading); text-decoration: underline; text-underline-offset: 2px; }
a:hover { color: var(--brand); }
a:focus-visible { outline: 2px solid var(--heading); outline-offset: 2px; border-radius: 2px; }
table { width: 100%; border-collapse: collapse; margin: 1rem 0 1.6rem; font-size: .92rem; }
th, td {
  padding: .55rem .7rem; text-align: left; vertical-align: top;
  border-bottom: 1px solid var(--border); overflow-wrap: anywhere;
}
th { background: var(--surface); color: var(--heading); font-weight: 600; border-bottom-color: var(--line); }
code {
  font: .88em/1.5 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  color: var(--brand); background: var(--surface); padding: .12em .38em;
  border-radius: 4px; overflow-wrap: anywhere;
}
pre {
  margin: 1rem 0 1.5rem; padding: 14px 16px; background: var(--surface);
  border: 1px solid var(--line); border-radius: 8px; overflow-x: auto;
}
pre code { background: none; padding: 0; }
blockquote {
  margin: 1rem 0; padding: .65rem 1rem; background: var(--surface);
  border-left: 3px solid var(--brand); border-radius: 0 8px 8px 0; color: #374151;
}
blockquote p { margin: .25rem 0; }
hr { border: 0; border-top: 1px solid var(--border); margin: 2rem 0; }
.foot { margin: 18px 0 0; text-align: center; font-size: .8rem; color: rgba(255,255,255,.85); }
.foot a { color: #fff; }
@media (max-width: 640px) {
  body { padding: 16px 12px 24px; }
  .card { padding: 4px 20px 24px; }
  h1 { font-size: 1.5rem; }
}
"""

_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#115740">
<title>{title} · S Locator</title>
<link rel="icon" type="image/png" href="{logo}">
<style>{style}</style>
</head>
<body>
<main class="page">
  <article class="card">
    <header class="topbar">
      <a class="brand" href="{website}" title="S Locator">
        <img src="{logo}" alt="" width="34" height="34">S Locator
      </a>
      <a class="nav" href="/docs" aria-current="page">Documentation</a>
    </header>
    {body}
  </article>
  <footer class="foot"><a href="{website}">S Locator</a> &middot; Location intelligence for Saudi Arabia</footer>
</main>
</body>
</html>
"""


def _read(filename: str) -> str | None:
    path: Path = project_root() / "docs" / filename
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as error:
        logger.error("Documentation file unavailable at %s: %s", path, error)
        return None
    return _FRONTMATTER.sub("", text, count=1)


def render_docs_page(settings: McpConfig) -> str | None:
    """Render the connector guide once at startup; the page is static."""
    markdown = _read(DOCS_FILENAME)
    if markdown is None:
        return None
    return _TEMPLATE.format(
        title=DOCS_TITLE,
        style=_STYLE,
        website=settings.website_url.rstrip("/"),
        logo=f"{settings.app_base_url.rstrip('/')}/slocator.png",
        body=mistune.html(markdown),
    )


def register_docs_routes(mcp: FastMCP, settings: McpConfig) -> None:
    page = render_docs_page(settings)

    def docs_endpoint(_request: Request) -> Response:
        if page is None:
            return Response("Documentation is unavailable.", status_code=404)
        return HTMLResponse(page)

    # Both spellings, so a shared link with a trailing slash still resolves.
    mcp.custom_route("/docs", methods=["GET"])(docs_endpoint)
    mcp.custom_route("/docs/", methods=["GET"])(docs_endpoint)
