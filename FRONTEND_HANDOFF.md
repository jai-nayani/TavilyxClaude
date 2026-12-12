# TruckMath · Frontend handoff

## Frozen decisions (1:25 PM)

- **Layout:** Option A, one screen with two panes. Left: *Your business* (event, truck, menu, Check my menu). Right: *Your decision* (verdict, plan vs. adjusted, restriction with evidence, break-even bar, next action).
- **Signature interaction:** “You’re 30 plates away from covering the space fee.” with **Try 130 plates** and **Adjust margins**. Built from `needed_main` and `extra_main`; it only calls `/api/quote`.
- **Endpoints frozen:** `GET /api/events`, `POST /api/check`, `POST /api/quote`, exactly as in `docs/TruckMath-Build-Plan.md` section 06. `/api/check` returns `event_id`.
- **Quotes:** only `change_menu` and `conditional`. `blocked` and `verify` hide every figure, deposit included. The server answers 409 if asked.
- **Edits:** count or dollar edits reuse `check_id`, with no new Claude or Tavily call. An event, cuisine, space or item-name edit clears all figures (no greyed-out leftovers) and asks for a new check.
- **Timing:** a live check can take about 25 s (Tavily 8 s + Claude 15 s). Keep the spinner, time out the request at 40 s, then show Retry and the application link.
- **Out of scope until the core passes:** event comparison (Option C, first extension) and the Monte Carlo simulation.
- **Backend for integration:** `http://<Jai's LAN IP>:5050`, CORS open in development.

**Main Street · Triangle food trucks · Proposed flow for the build**

An owner is deciding whether to pay for an event. The screen should answer “Can I sell this menu here, and how many plates would cover the space fee?” Give the owner a way to change the plan before applying.

**Ownership change.** The frontend teammate owns the interface, browser state and API calls. Jai, Claude Code and Codex own Flask, Tavily, Claude, rule validation, arithmetic and backend tests. Keep the three API routes from the build plan. This brief replaces its earlier UI assignment.

## Start with the result

Build the result panel first using the companion JSON. Use the `change_menu` case, then add the editable form beside it. A cashier’s receipt is a good visual reference. Align amounts on the right and show exactly which item changed. Keep the owner’s original input intact.

| What the owner sees | Example after checking the menu |
|---|---|
| Status and reason | **Change menu** · This truck cannot sell lemonade here. |
| Original balance after space fee | +$50 |
| Lemonade removed from estimate | −$200 |
| Revised balance after space fee | **$150 short** |
| Target | 100 of 130 plates planned · **30 more needed** |
| Actions | **Try 130 plates** · See organizer rule · Check another event |
| Separate note | $100 deposit at check-in, subject to refund conditions. Taxes, fees, labor and travel excluded. |

Make **Try 130 plates** dynamic. Use `needed_main` and the item name. Clicking changes only the count, sends another quote and words the result from `adjusted_cents`: exactly 0 shows **Space fee covered exactly**, a positive value shows **Covered · $4 to spare** (109 plates at $6), a negative value shows **$X short**. Offer **Undo** to restore 100. Hide the target button if `extra_main` is zero. A positive balance means dollars left after the space fee. Other expenses still apply.

## What happens on screen

1. **Open the page.** Show “Will my menu cover the space fee?” Use one page with the form on the left and the result on the right. Below 760 px stack them and bring the result into view after a check. Skip login and onboarding.
2. **Pick an event.** Show name, city and date in a selector. Load an editable example labeled “Try a taco truck” with Raleigh Foodees Fest selected when available. Keep estimates hidden until the check finishes.
3. **Enter the plan.** Truck category defaults to Mexican food truck. Space defaults to 10 × 20 ft with lengths 20, 30, 40 or 50 ft. The two item rows each have a name, expected quantity and dollars left per sale. Use 100 taco plates at $5 and 100 lemonades at $2. Label quantities “Whole event.” Explain “A $12 plate costing $7 to make leaves $5.” The second row is optional.
4. **Check my menu.** Disable repeat clicks and show “Checking the organizer’s application…” Render the returned status first. When a quote applies, request it automatically. Show **See organizer rule** with exact evidence, checked time and the application link.
5. **Try a change.** A change from $5 to $6 at 100 plates should give **$50 short · 109 plates needed**. Changing the event keeps the truck and menu, clears the old result and enables a fresh check. North Hills is the second demo case.

## Use the existing API

| Trigger | Request | Browser behavior |
|---|---|---|
| Load | `GET /api/events` | Use `events[]`. Preserve local calendar dates. Show a retry on failure. |
| Check or refresh | `POST /api/check` | Send the selected ID, cuisine, width, length and item names. Use `refresh: true` for a forced refresh. |
| Usable check | `POST /api/quote` | Send the returned `check_id` and the four numeric inputs. Display the returned values. |
| Count or dollars change | `POST /api/quote` | Wait 200 ms after typing. A button click can quote immediately. Reuse the check ID. |
| Event, item, category or space changes | No automatic request | Invalidate the old ID. Discard late responses. Ask the user to check again. |

Send JSON with `Content-Type: application/json`. Use integer cents and whole, nonnegative counts. Dollar inputs for active items must be positive. Clear the balance if an input becomes invalid. A missing add-on uses `addon: null` and zeros for its count and cents. The server owns every fee and calculation. Use relative URLs and a development proxy to Flask on `127.0.0.1:5050` if working on the same computer. On separate laptops use fixtures until integration. For integration the backend runs on Jai’s laptop at `http://<Jai’s LAN IP>:5050` with CORS enabled for development, so point the API base URL there. Keep all API keys off the client.

| Status | Request quote? | Action |
|---|---|---|
| `change_menu` | Yes | Explain the removed item. Show the balance and the target. |
| `conditional` | Yes | Label the estimate conditional. List outstanding approvals. Distinguish an unconfirmed item from a prohibited one. |
| `blocked` | No | Hide all figures. Show the reason and **Check another event**. |
| `verify` | No | Hide all figures. Show **Open application** and **Retry**. |

Display `reason` and `conditions` as text. Under **See organizer rule**, list every `evidence` entry; conditions are not linked one-to-one to quotes. Word `removed_cents` from `addon_rule`: `excluded` says “Lemonade removed: not allowed here”, `unknown` says “Lemonade left out pending confirmation”, `allowed` and `none` hide the row. Evidence with `source_id` A opens `source_url`. B opens the selected event’s `event_url`. Show `checked_at` in Eastern time and label saved checks. Treat missing prices as unknown and zero as valid. For a timeout or 503 keep inputs and show Retry. For an expired check clear the ID and ask for a new check. Never substitute examples for a failed live request.

## Start without the backend

Open `fixtures/TruckMath-UI-Examples.json`. The file is a development wrapper. Only the nested responses match live payloads. Show a persistent **Sample data** label in preview mode. Choose each status manually in development.

```js
const fixtures = await fetch("./fixtures/TruckMath-UI-Examples.json").then(r => r.json())
const eventList = fixtures.events
const example = fixtures.cases.change_menu
const decision = example.check.response
const initial = example.quotes[0].response
const tryTarget = example.quotes[1].response
const sixDollars = example.quotes[2].response
```

Each `check` and each quote contains the exact request and response. Cases without a quote have an empty array. Use `errors.unavailable` for a failed request. The verification case simulates missing source text. A real Foodees 10 × 30 ft check returns $700 and 140 plates. Two extra cases cover the remaining layouts: `no_addon` (blank second row, `addon: null`, `addon_rule: "none"`) and `allowed` (add-on counted; 21 plates at 10 extras, 0 at 70). Switch the data source to the three real endpoints for integration. Remove the fixture selector from the live demo.

**Ready to integrate when** the owner can check, inspect the source, try the target, undo, edit the margin and switch events without seeing stale numbers. The second event must hide the previous balance. Have one person try an unexpected value against the real backend before recording.

