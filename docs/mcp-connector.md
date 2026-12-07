---
title: Using S Locator in Claude
description: Connect the S Locator connector to Claude to look up Saudi districts, demographics and nearby businesses from a conversation.
---

# Using S Locator in Claude

The S Locator connector lets Claude answer location questions about Saudi Arabia
with the same data and the same account you use in the S Locator web app: district
profiles, population and income estimates, property context and nearby businesses.

It is **read-only**. Claude can look things up and run analyses. It cannot change
your account, your saved layers or your reports.

## Before you start

- An S Locator account. If you sign in at
  [app.s-locator.com](https://app.s-locator.com) you already have one.
- A payment method on that account if you want full analyses. Preview analyses are
  free and need no payment method.
- A Claude plan that supports custom connectors.

## Connect the connector

1. In Claude, open **Customize → Connectors** (**Settings → Connectors** on
   some plans).
2. Choose **Add**, then **Add custom connector**.
3. Fill in the details below, then choose **Add** and **Connect**.
4. Sign in with your S Locator account. Email/password and Google both work.

| Field | Value |
|---|---|
| Name | `S Locator` |
| MCP server URL | `https://mcp.s-locator.com/mcp` |
| Authentication | **Sign in now** |
| OAuth client | **Register automatically** |

On Team and Enterprise plans an Owner adds the connector once under
**Organization settings → Connectors**, and members connect with their own account.
Claude Code picks up connectors added in Claude automatically.

Any other MCP client that supports remote servers with OAuth 2.1 can use the same
URL.

## What Claude can do

| Tool | Answers questions like |
|---|---|
| **List Areas** | "Which districts are in Riyadh? Which one is Al Olaya?" |
| **Get Area Details** | "What kind of area is this district?" |
| **Get Area Boundaries** | "Give me the outline of these three districts as one shape." |
| **Analyze Area** | "What is the population and average household income inside this area?" |
| **Find Places** | "How many coffee shops are in this area? Exclude Starbucks." |

### Example prompts

- *"Compare population and average income across Al Olaya, Al Malqa and Hittin in
  Riyadh."*
- *"Find coffee shops inside Al Olaya and tell me which streets have the highest
  density."*
- *"I am considering a gift shop in north Riyadh. Which districts have the
  strongest spending indicators, and who are my competitors?"*
- *"Merge these four districts into one boundary and give me the total population
  and property context for the combined area."*
- *"Show me electronics stores in Al Malqa, excluding the large chains."*

## How analyses are billed

`analyze_area` has two modes:

- **Preview** (`sample` enabled) — free, no payment method required. Figures are a
  sample of the underlying data and are meant for exploration.
- **Full analysis** — consumes credits from your S Locator account exactly as the
  same analysis does in the web app. Claude asks for confirmation before running
  one.

If an analysis cannot be run, Claude reports the reason (for example a missing
payment method or insufficient credits) rather than retrying.

## Troubleshooting

**The connector will not connect.**
Check that the URL is exactly `https://mcp.s-locator.com/mcp`, including `/mcp`
and no trailing slash. The host must be reachable over HTTPS; private networks and
custom ports are not supported.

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

**"No districts found".**
The tools default to Riyadh, Saudi Arabia. Name the city and country in your
question, for example "districts in Jeddah".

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
