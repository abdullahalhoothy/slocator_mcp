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

_STYLE = """
:root{color-scheme:light}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:#1c1c1e;
font:16px/1.65 -apple-system,"Segoe UI",Roboto,system-ui,sans-serif}
header{position:sticky;top:0;display:flex;gap:1.25rem;padding:.9rem 1.5rem;
border-bottom:1px solid #e5e5ea;background:#fff}
header a{color:#0a6cff;font-weight:600;font-size:.95rem;text-decoration:none}
header a:hover{text-decoration:underline}
main{max-width:46rem;margin:0 auto;padding:2.5rem 1.5rem 5rem}
h1{font-size:2rem;line-height:1.2;margin:0 0 1.25rem}
h2{font-size:1.35rem;margin:2.5rem 0 .75rem}
h3{font-size:1.1rem;margin:2rem 0 .5rem}
p,li{max-width:42rem}
table{width:100%;border-collapse:collapse;margin:1rem 0 1.5rem;font-size:.95rem}
th,td{text-align:left;padding:.55rem .7rem;border-bottom:1px solid #e5e5ea;vertical-align:top}
th{background:#f5f5f7;font-weight:600}
code{font:.9em ui-monospace,SFMono-Regular,Menlo,monospace;background:#f5f5f7;
padding:.1em .35em;border-radius:4px}
blockquote{margin:1rem 0;padding:.5rem 1rem;border-left:3px solid #d1d1d6;color:#555}
a{color:#0a6cff}
hr{border:0;border-top:1px solid #e5e5ea;margin:2rem 0}
"""

_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · S Locator</title>
<style>{style}</style>
</head>
<body>
<header>
<a href="{website}">S Locator</a>
<a href="/docs">Documentation</a>
</header>
<main>
{body}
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
