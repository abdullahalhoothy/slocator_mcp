# Start the MCP server for local end-to-end testing.
#
# backend2 owns :8000, so the MCP server listens on the port from config.json.
# Requires secrets/ in the repository root; see secrets.example/README.md.

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path "secrets\secrets_mcp.json")) {
    throw "Missing secrets\secrets_mcp.json. Copy secrets.example\ to secrets\ and fill it in."
}

$config = Get-Content "config.json" -Raw | ConvertFrom-Json

Write-Host ""
Write-Host "  MCP endpoint : http://localhost:$($config.port)/mcp"
Write-Host "  Discovery    : http://localhost:$($config.port)/.well-known/oauth-protected-resource/mcp"
Write-Host "  Inspector    : npx @modelcontextprotocol/inspector"
Write-Host ""

uv run python -m slocator_mcp
