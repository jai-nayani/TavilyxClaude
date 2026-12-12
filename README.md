# TruckMath

TruckMath helps a Triangle food truck owner decide whether to apply for an event. Pick a real event, check the menu against the organizer's vendor rules, and see how many plates it takes to cover the space fee.

- **Tavily** finds the events (List) and reads each organizer's vendor application (Search, with Extract as a fallback).
- **Claude** (`claude-haiku-5-5`, structured output) compares the truck's category, footprint and menu with those rules. Every fee, ban and exclusion it reports must quote the retrieved page, or Python downgrades the decision to "verify with the organizer".
- **Python** calculates the space-fee gap in integer cents from the owner's own numbers. Margins and sales counts never go to the model.

The result covers the base space fee only. Taxes, platform fees, labor and travel still apply. It never implies a confirmed spot.

## Run it

```bash
uv venv --python 3.12 .venv && source .venv/bin/activate
uv pip install -r requirements.txt
cp .env.example .env   # add ANTHROPIC_API_KEY and TAVILY_API_KEY
python app.py          # http://127.0.0.1:5050
python -m unittest discover -s tests -t . -v
```

API: `GET /api/events`, `POST /api/check`, `POST /api/quote`. See `FRONTEND_HANDOFF.md` and `docs/TruckMath-Build-Plan.md` section 06 for the exact JSON.

### What the owner sees

1. **Your truck**: category, space, main item and optional add-on, with whole-event sales and dollars left per sale.
2. **Events for your truck**: every listed event is checked in parallel and ranked (allowed, change the menu, confirm first, not allowed).
3. **Event detail**: tabs for the **Decision** (verdict with the organizer's exact words, money after the space fee, break-even with *Try N plates* and *Undo*, the *Before you apply* checklist and every quoted rule), **Competition** (vendors already listed, compared with your menu) and **Contacts & directions** (organizer email, venue, map).

### Sales simulation (API only)

The page does not show a simulation. `POST /api/quote` accepts an optional `scenario: {"low", "likely", "high"}` (whole plate counts, low ≤ likely ≤ high). The server runs 1,000 seeded triangular draws (`random.Random(42)`) and adds `simulation: {covered, runs, p10_cents, p50_cents, p90_cents}` to the quote. Add-on sales stay fixed. It reflects only the owner's assumptions; it is not a demand forecast. Example from the plan: 80 / 130 / 200 plates at $5 against a $650 fee covers the fee in 616 of 1,000 runs (−$125 / +$35 / +$210).

An agent-based customer simulation such as [MiroFish](https://github.com/666ghj/MiroFish) is a possible next step. It needs its own service, Zep credentials and model usage, so it is not part of this build.

---

*Built on the Tavily hackathon starter. Original starter README below.*

# Tavily Agent Starter

A minimal starter repo for building AI agents with live web access via [Tavily](https://tavily.com).

Every example runs the same agent two ways: without web access, then with Tavily search and extract tools wired in. The whole point is to give you a clean base you can clone, run in two minutes, and fork into whatever you're building.

## Setup (10 minutes)

You need two keys and [uv](https://docs.astral.sh/uv/).

1. **Claude API key:** create one in the [Anthropic Console](https://console.anthropic.com/) → `ANTHROPIC_API_KEY`. At a Build Day, claim your event credits first with the link your host shares, then create the key in that same Console organization.
2. **Tavily API key:** sign up free at [app.tavily.com](https://app.tavily.com/) → `TAVILY_API_KEY`. At a Build Day, redeem the event code your host gives you for extra credits.
3. **Claude Code + the Tavily plugin** (optional, recommended): inside a Claude Code session run `/plugin install tavily --marketplace tavily-ai/skills`.
4. **Clone and install:**

   ```bash
   git clone https://github.com/lakshyaag-tavily/tavily-hackathon-starter
   cd tavily-hackathon-starter
   uv sync
   cp .env.example .env    # paste both keys
   ```

5. **Smoke test:** you should see a cited answer.

   ```bash
   uv run quickstart/claude.py "What shipped in AI this week?"
   ```

No Claude credits yet? One working key per team is enough: pair with a teammate and tell your host.

`quickstart/claude.py`, the Deep Agents script and the notebook all run on Claude with just those two keys. Prefer [Nebius Token Factory](https://tokenfactory.nebius.com/)? Add `NEBIUS_API_KEY` and use `quickstart/agent.py` (Nebius only) or `--provider nebius`.

## Where to start

| Folder / File | What's inside | Best for |
|---|---|---|
| [`quickstart/`](quickstart/) | Plain Python tool-calling loops using `anthropic` (`claude.py`) or `openai` on Nebius (`agent.py`) + `tavily-python` | Dropping into FastAPI, Slack/Discord bots, or custom scripts without an agent framework |
| [`langchain-deepagents/`](langchain-deepagents/) | Interactive Jupyter notebook (`tavily_agent.ipynb`) and CLI script (`agent.py`) built on [LangChain Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) | Multi-step planning, sub-agents, and live walkthroughs |
| [`IDEAS.md`](IDEAS.md) | The Build Day challenge, three tracks with problem areas, and 6 API examples | Picking a track and scaffolding fast with your coding agent |

More to try once `.env` is ready:

```bash
# Claude + Tavily: the same question without web, then with Tavily
uv run quickstart/claude.py --compare

# LangChain Deep Agents on Claude (multi-step planning)
uv run langchain-deepagents/agent.py
uv run jupyter lab langchain-deepagents/tavily_agent.ipynb

# Nebius Token Factory + Tavily (needs NEBIUS_API_KEY)
uv run quickstart/agent.py --compare
```

## Using Tavily in your coding agent

This repo ships with [`.agents/skills/`](.agents/skills/), [`.mcp.json`](.mcp.json), [`AGENTS.md`](AGENTS.md), and [`CLAUDE.md`](CLAUDE.md), so coding agents already have Tavily SDK docs and MCP config when you open the project.

If you want Tavily set up globally across your coding agents (Claude Code, Cursor, Codex):

```bash
npx @tavily/cli init

# On a remote/SSH VM without a local browser (use SSH port forwarding or set TAVILY_API_KEY):
npx @tavily/cli init --no-browser
```

**Using Claude Code?** You can also install the official plugin directly inside a session to get the skills, hosted MCP server, and session hook together:

```text
/plugin install tavily --marketplace tavily-ai/skills
```

Or from the Anthropic marketplace: `claude plugin install tavily@claude-plugins-official`.

**Want just the skills (or ready-made workflows)?** Browse [skills.tavily.com](https://skills.tavily.com) or install from the CLI:

```bash
npx skills add tavily-ai/skills -y
npx skills add tavily-ai/official-workflows --skill tavily-competitor-analysis -y
```

## License

[MIT](LICENSE)
