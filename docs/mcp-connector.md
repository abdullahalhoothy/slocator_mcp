---
title: Using S Locator in Claude
description: Connect the S Locator connector in Claude, or add the remote MCP server in ChatGPT, Cursor, GitHub Copilot and other AI assistants, to look up Saudi districts, demographics and nearby businesses from a conversation.
---

# Using S Locator in Claude

The S Locator connector lets Claude answer location questions about Saudi Arabia
with the same data and the same account you use in the S Locator web app: district
profiles, population and income estimates, property context and nearby businesses.

The same MCP server works in ChatGPT, Codex, Cursor, GitHub Copilot and any other
client that supports remote servers with OAuth 2.1.

It is **read-only**. Claude can look things up and run analyses. It cannot change
your account, your saved layers or your reports.

## Before you start

- An S Locator account. If you sign in at
  [app.s-locator.com](https://app.s-locator.com) you already have one.
- A payment method on that account if you want full analyses. Preview analyses are
  free and need no payment method.
- A Claude account (or another MCP client). S Locator is in Claude's Connectors
  directory on every plan.

## Connect the connector

### In Claude

S Locator is already listed in Claude's Connectors directory, so there is no server
URL or OAuth client to enter:

1. In Claude, open the
   [Connectors directory](https://claude.ai/customize/connectors) from
   **Customize → Connectors** in the sidebar (if the sidebar shows **Plugins**,
   select **Plugins** instead).
2. Find **S Locator**, or open the
   [listing](https://claude.ai/plugins/id/plugin_012guH2Ten3qx3Wq4s9ihsHu)
   directly, then choose **Connect to Claude** (or **Add**).
3. Sign in with your S Locator account. Email/password and Google both work.

On Team and Enterprise plans an Owner adds the connector once under
**Organization settings → Connectors**, and members connect with their own account.
Claude Code picks up connectors added in Claude automatically, in the terminal and
in cloud sessions.

### In other MCP clients

ChatGPT, Codex, Cursor, GitHub Copilot and other clients that support remote MCP
servers with OAuth 2.1 add the same server by URL:

| Field | Value |
|---|---|
| Name | `S Locator` |
| MCP server URL | `https://mcp.s-locator.com/mcp` |
| Authentication | **OAuth 2.1** — sign in with your S Locator account |
| OAuth client | **Register automatically** (dynamic client registration) |

If a client asks for the OAuth discovery documents, they are at
`https://mcp.s-locator.com/.well-known/oauth-protected-resource/mcp` and
`https://mcp.s-locator.com/.well-known/oauth-authorization-server`.

To connect Claude Code from the terminal instead of through Claude, run
`claude mcp add --transport http slocator https://mcp.s-locator.com/mcp`, then sign
in with `/mcp`.

## What Claude can do

| Tool | Answers questions like |
|---|---|
| **List Cities** | "Which cities does S Locator cover?" |
| **List Areas** | "Which districts are in Riyadh? Which one is Al Olaya?" |
| **Get Area Details** | "What kind of area is this district?" |
| **Get Area Boundaries** | "Give me the outline of these three districts as one shape." |
| **List Categories** | "Is there a coffee shop category? What is its exact name?" |
| **Place Stats in Districts** | "How many coffee shops are in Al Olaya? Exclude Starbucks." |
| **Place Stats Nearby** | "How many cafes are within 1 km of this point? Exclude the chains." |
| **Compare Areas** | "Which of these three districts is best for a supermarket?" |
| **Check Account** | "Do I have a payment method attached? What would this analysis cost?" |
| **Analyze Demographics** | "What is the population and average household income inside this area?" |
| **Analyze Real Estate** | "What is the average shop rent per m² inside this area?" |

### Example prompts

- *"Compare population and shop rent across Al Olaya, Al Malqa and Hittin in
  Riyadh."*
- *"How many coffee shops are in Al Olaya, excluding Starbucks, and how are they
  rated?"*
- *"I am considering a gift shop in north Riyadh. Which districts have the
  strongest spending indicators, and who are my competitors?"*
- *"Merge these four districts into one boundary and give me the total population
  and property context for the combined area."*
- *"Show me electronics stores in Al Malqa, excluding the large chains."*

## How analyses are billed

`analyze_demographics` and `analyze_real_estate` have two modes:

- **Preview** (`sample` enabled) — free, no payment method required. Figures are a
  sample of the underlying data and are meant for exploration.
- **Full analysis** — consumes credits from your S Locator account exactly as the
  same analysis does in the web app. Claude asks for confirmation before running
  one.

`compare_areas` compares up to three districts using sample data only, so it is
never billed; each layer it fetches costs one lookup per district, and the account
allows 30 lookups per hour. `check_account` reports your payment method, wallet
balance and a cost estimate before anything runs.

If an analysis cannot be run, Claude reports the reason (for example a missing
payment method or insufficient credits) rather than retrying.

## Troubleshooting

**The connector will not connect.**
In Claude, connect S Locator from the Connectors directory instead of adding it by
URL. In other MCP clients, check that the URL is exactly
`https://mcp.s-locator.com/mcp`, including `/mcp` and no trailing slash. The host
must be reachable over HTTPS; private networks and custom ports are not supported.

**Sign-in fails with your usual credentials.**
The connector page supports email/password and Google sign-in. If your account was
created with a phone number and has no password yet, set or reset one in the web app,
then connect again.

**"No payment method attached".**
Full analyses need a payment method on the account. Add one in the web app, or ask
Claude for a preview instead.

**Results look like previews.**
Preview mode was used. Ask for the full analysis explicitly, and confirm when
Claude asks.

**The wrong city, or "city_name is required".**
S Locator never assumes a city. Name the city in your question, for example
"districts in Jeddah", or ask which cities are covered first.

**A result was cut short.**
Tool responses are capped to keep conversations manageable. Ask for one area at a
time, leave out geometry unless you need it, or request fewer dimensions per
analysis.

**An analysis is slow.**
Each dimension you enable adds work. Ask for population and income first, then add
property context separately.

**The connector stopped working after a while.**
Your session may have expired. Reconnect the connector from Claude's connector
settings and sign in again.

## Privacy

The connector receives only the details of the tool you asked for and the token
that proves who you are. It does not read your Claude conversation, your memory or
your files.

- [Privacy policy](https://www.s-locator.com/en/privacy)
- [Terms of service](https://www.s-locator.com/en/terms)

## Support

Questions, bugs or security reports: **support@s-locator.com**
