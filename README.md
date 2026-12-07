# Kawan · Personal companion desk

Run a deployable hackathon website with a companion, persistent preferences, multi-service plans, activity history, three merchant APIs and a separate payment sandbox. Requires Python 3.10 or later. Includes all frontend assets. Install requirements.txt for optional background notifications.

## What's new in v7 (UI/UX)

- **Design system**: one set of colour/spacing tokens, Fraunces + DM Sans type, and automatic **dark mode**.
- **Composer first**: the request box leads the desk, with Speak, language and area as one toolbar and a live character count.
- **A companion that reacts**: Pip blinks and floats, and a speech bubble says what is happening (thinking, waiting for payment, booked). Memory chips show budget, spice and area.
- **Progress stepper** on every plan: Review plan → Pay once → Confirmed.
- **How it works** cards before the first plan, and service cards with icons.
- **App-style mobile**: bottom tab bar with icons, swipeable quick taps and a compact companion card.

## What's new in v6

- **Book rides by chat.** "Book a Grab from UTM to JB Sentral", "dari UTM ke JB Sentral naik grab" or "从UTM打车到新山关卡" now produce a payable demo ride. A missing pickup or destination gets one clear follow-up question.
- **Readable itineraries.** Airport-day plans render as a dated timeline with a weather note. The ILMU summary is trimmed to one sentence, so it no longer repeats or cuts off the timetable.
- **Smoother checkout.** The checkout page lists every item. When you return to Kawan, payment status updates on its own, without pressing a button.
- **One-tap examples, visible errors and a loading state.** Example chips run immediately. Errors appear as a toast. A thinking indicator shows while ILMU plans. On phones, the input appears first.
- **Real-user evidence.** Each plan asks "Was this helpful?" and accepts an optional comment. Open **Usage insights** in the footer (`/#insights`, `GET /api/insights`) to see anonymous counts of visitors, plans, paid orders, reminders and ratings, plus recent comments. No prompt text is stored in insights.

- **Resilient to ILMU outages.** If ILMU fails or exceeds `KAWAN_MODEL_TIMEOUT` (30 s by default), Kawan answers from the demo catalog and labels the answer accordingly. Offer IDs the model made up are still never substituted.
- **No cold starts on Render.** In hosted mode Kawan pings its own `/health` every 10 minutes, using `RENDER_EXTERNAL_URL` or `KAWAN_KEEPALIVE_URL`, so the free instance stays awake. Set `KAWAN_KEEPALIVE=0` to turn this off.
- **Quota protection.** Each visitor can make `KAWAN_RATE_LIMIT` plan requests (30 by default) per 10 minutes.
- **Installable.** On a phone, choose "Add to Home screen" to open Kawan like an app.

## Companion walkthrough

- Try "Order GrabFood for tonight and apply all eligible vouchers". The simulated wallet selects the best eligible non-stackable discount in sen. Demo vouchers are reusable sample offers and do not access a real Grab account. The verified dinner quote is available even if ILMU does not return valid structured output.
- Try "Tomorrow I go to the airport". Review a dated Malaysian-time itinerary with breakfast, a transfer, check-in buffer, target departure and lunch. Open Adjust trip details to change the suggested pickup, airport and target departure. Flight tickets are separate. The weather lookup uses Open-Meteo and explicitly shows an unavailable forecast when offline. The server reserves future demo slots at approval time. One authorization pays for three distinct reservations; service times are carried in merchant payloads.
- Open Connections → Explore demo APIs (or Inspect demo API on any service page). Read-only responses show routes, catalogs, eligible demo vouchers and operation statuses for the current visitor. Use the Shopee shop to review a product and delivery point.
- Ask "Remind me tomorrow at 8 AM to bring my passport". A timed request saves the reminder and its purpose immediately. The Desk shows the saved date and time in MYT. With no date or AM/PM, a bare hour like “at 10” uses the next matching clock time. If the time is missing, finish the reminder on the same card. In-app delivery works while the desk is open. Accept device notification permission in Reminders for system notifications. For closed-tab delivery, run a continuously available single server, install the dependencies with `python -m pip install -r requirements.txt`, restart, then enable notifications on HTTPS or localhost. Docker installs them automatically. VAPID keys are generated once under KAWAN_DATA; persist this volume and set KAWAN_PUSH_CONTACT to your developer mailto: address. Browser/OS notification settings and the push service affect delivery. If background subscription fails, the UI indicates foreground mode. A sleeping host cannot dispatch on time.
- Demo URLs after opening the site: /api/demo/services/grab, /api/demo/services/ride, /api/demo/services/airasia, /api/demo/services/shopee and /api/demo/services/payment. Receipts exclude checkout tokens. For general ILMU requests, fenced JSON and provider aliases are accepted. Unsafe or unknown offer IDs do not produce a payable draft.

## Run on Windows

Extract the contents of the ZIP directly into your ilmuhack directory. Double-click Start-Kawan.cmd or run:

```powershell
cd "C:\Users\ASUSTUF\Desktop\ilmuhack"
python app.py --open
```

The launcher opens the address printed next to **Kawan is ready at**. The website prefers port 8765 and the sandbox prefers 8766. If Windows denies either default port or another application is using it, Kawan asks the OS for a free port. Keep the terminal open while using the site. Press Ctrl+C to stop it.

To ask for two free ports immediately, run `py -3 app.py --port 0 --sandbox-port 0 --open`. An explicitly selected nonzero port stays fixed. Local plans and sandbox receipts stay under `data/` when ports change. Resume pending payments from Activity in the newly opened site. If the website address changes, the browser may ask for microphone or notification permission again. Set KAWAN_DATA to an absolute directory for a separate demo profile. The Windows launcher uses a local profile. Hosted mode uses separate browser profiles.

## Deploy the demo

**Python web service.** Use a host with a long-running Python 3.10+ process. Start command: `python app.py --hosted`. The main server binds to 0.0.0.0 and reads PORT. Set PORT=8080 if the host does not supply a port. Route HTTPS to this port. GET /health returns JSON. Only the main port needs public routing; the sandbox uses loopback port 8766. If a proxy rewrites the Host header, set KAWAN_PUBLIC_HOST to the external hostname.

Run a **single instance with a persistent volume** and set KAWAN_DATA to a writable directory on that volume. Clearing the volume removes preferences, orders and idempotency records. Hosted profiles are scoped to a browser cookie. Open the site as a top-level HTTPS page; an embedded preview may restrict cookies or microphone access. Configure real model credentials only for an audience you intend to give access to your model quota. The bundled merchants and payment are simulations.

**Docker.** From the extracted project root:

```sh
docker build -t kawan .
docker run --rm --name kawan -p 8080:8080 -v kawan-data:/data --env-file .env kawan
```

Open http://localhost:8080 for a local container. In the hosting dashboard, use its HTTPS domain, secrets and persistent disk. The image excludes .env and local data.

**Replit.** Import the ZIP as an app, then click Run. The included .replit maps the website on port 8080. Open Preview in a new tab for voice. To enable ILMU add ILMU_API_KEY in the project's Secrets; optionally override ILMU_BASE_URL and ILMU_MODEL. Stop and run again after changing settings. The same project can run elsewhere.

**Voice.** Choose a spoken language, click Use microphone, and allow access. The browser's speech service may process audio remotely. Kawan receives the edited text when you select Build plan. Supported browsers and languages depend on the device. If permission is denied or speech recognition is unavailable, type into the same field. Planning uses the existing ILMU or offline path and checkout always requires a separate action.

## Explore the service demos

From Desk, use Order food, Manage flights, Book a Grab or Payments. Relevant companion replies also offer shortcuts. Food accepts a delivery point and meal. Rides accept pickup, destination and a fixed demo vehicle fare. Flights offer sample routes including Sibu to Johor Bahru (Senai); once paid, the booking can be checked in once and displays a simulated boarding reference. No real inventory, driver or ticket is reserved. Open Payments to review drafts or open pending checkouts. After approving, return to Payments and use Check status to fulfill the order and view receipts.

Choose area is optional. Only pressing Use current location requests a one-time browser location (HTTPS or localhost). The browser finds the nearest built-in demo landmark and estimates straight-line distance. Confirm or edit the landmark, enter a place manually, or clear it. If none is within 35 km, enter your own. Coordinates stay in the browser; the confirmed label is available to planning and goes in an order when used as a pickup or delivery point. The planning area resets on page reload; confirmed order details remain in Activity.

## Walk through the demo

1. Open Memory, name your companion and optionally select mild meals or a usual spending limit. An explicit RM amount in a request overrides that limit.
2. On Desk choose Lunch + shopping and build the plan. Chicken rice and a USB-C cable total RM25.40 in the supplied catalogs.
3. Review items and select Review & pay. Open checkout opens a separate provider page. Approve or decline a simulated transaction. No credentials or real funds are needed.
4. Return to the desk and choose Check payment & orders. Kawan reads the payment receipt and submits each merchant order once after verified payment. Activity displays the saved references. Closing the browser and reopening it preserves receipts.
5. Repeat the same basket or press checkout from another tab. The same plan and receipts are reused. Try a flight to Penang under RM50 to see a budget error.

The default planner uses deterministic intent and catalog matching. It supports one offer per requested service and compares integer sen. Demo flights are fixed sample offers without date, passenger or seat inventory. The app sends nothing to Grab, AirAsia or Shopee by default. The companion does not promise arbitrary natural-language requests can be fulfilled. Review the exact items before confirmation.

## Connect a service

Connections shows which adapters are configured. Write a small adapter server that speaks the contract below and translates it into calls to a partner API you are authorized to use. Set environment variables before starting Kawan. Each URL points to a service-specific base path. HTTPS or loopback HTTP only. Secrets stay on the server.

```powershell
$env:KAWAN_GRAB_URL = 'http://127.0.0.1:9001/food'
$env:KAWAN_GRAB_TOKEN = 'your-test-token'
python app.py --open
```

The same pair of variables works with AIRASIA, SHOPEE or PAYMENT in place of GRAB. Unconfigured services use the bundled sandbox. Do not point these variables directly at an official API or use production credentials. Real integration requires the provider's permission, mapping authentication and order fields, and testing payment, refunds, settlement and reconciliation. Use test services throughout this prototype. The payment adapter models a single aggregate checkout across participating demo merchants.

### Merchant contract

All calls include Authorization: Bearer TOKEN when configured. JSON amounts use integer sen and currency MYR. Catalog amounts represent final prices.

- GET /catalog returns `{"items":[{"id":"g1","title":"Chicken rice","tags":"chicken rice mild","amount":1250}]}`.
- POST /operations receives an Idempotency-Key header and `{"plan_id":"abc","item_id":"g1","amount":1250,"currency":"MYR","payment_reference":"pay123"}`. Atomically bind the key to the payload before executing and return the same receipt on a replay. Reject conflicting payloads.
- GET /operations/{key} retrieves the receipt without performing a purchase.
- Return `{"id":"<exact operation key>","reference":"order123","status":"confirmed","amount":1250,"currency":"MYR"}`. Use pending while processing. Unknown outcomes must be reconciled by key.

### Payment contract

POST /operations receives the stable Idempotency-Key and `{"plan_id":"abc","amount":1250,"currency":"MYR"}`. Return the same receipt shape using status pending and include a checkout_url to your hosted payment page. The user's browser authorizes payment there. GET /operations/{key} returns pending, paid or declined. A real payment adapter must verify status through its provider, validate amount and currency, and authenticate incoming provider notifications. Kawan checks the server receipt before dispatching merchant orders. Never put a wallet password in the companion. The bundled provider uses a token-bound local test page. Its API is implemented in Handler.sandbox in app.py.

### Optional language model

Edit the included .env next to app.py. Add ILMU_API_KEY, set ILMU_BASE_URL to https://api.ilmu.ai/v1 (or your organizer's compatible endpoint), and set ILMU_MODEL to the model enabled for your account. Restart the server after editing. Python reads the file automatically. The key stays on the server. The desk displays ILMU companion when configured. With an empty key, the bundled demo runs offline.

ILMU returns an answer and optional offer selections. The backend checks IDs, budget and permitted flight routes before displaying payable items. General questions and unavailable routes display advice without checkout. Flight samples only support simple route lookups; date/time requests need verified schedule inventory before a ticket can be offered. For the route-only demo try "Find a flight to Penang". Test the assistant with "I want a flight to Senai from Sibu at 1200pm tomorrow. Help me plan the journey."

## Duplicate prevention and failure recovery

- Each planning request has a client key; reusing it with changed text returns HTTP 409. Identical payable baskets also map to one durable plan for this local profile, even after completion or decline. This deliberately prevents a second identical purchase. Separate demo profiles have independent ledgers.
- Each plan has one payment operation and one operation per merchant. SQLite claims and commits each unique operation before sending its first POST. Concurrent callers and subsequent clicks only read status. A timeout or restart never causes a second purchase POST.
- If the process stops after claiming an operation but before sending it, checking status may find no receipt. The app leaves the order unresolved. Reconcile with the adapter owner. A missing receipt is insufficient evidence to issue another charge.
- External adapters must enforce idempotency on their own side. A confirmed payment followed by a failed merchant operation requires operator resolution or a refund. This prototype does not automatically refund or roll back confirmed sibling orders.
- Read-only catalog and receipt lookups can repeat. Keep the database when moving an existing installation and avoid running multiple independent profiles for the same real orders.

## Source layout

- app.py starts both HTTP servers and coordinates planning, checkout and fulfillment.
- providers.py defines adapter configuration, authenticated HTTP calls and demo catalogs.
- planner.py selects services and items, applies memory and enforces the budget.
- database.py defines durable intent, plan, operation and sandbox receipt storage.
- static/ contains the desk, memory, activity, connections and hosted checkout screens.
- tests/test_workflow.py exercises the HTTP workflow, concurrent purchases, declined payments, uncertain responses and preferences.

Run `python -m unittest discover -s tests -v` from the project root. Tests start separate servers and temporary databases.

