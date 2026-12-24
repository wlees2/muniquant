import { ZSCORE_THRESHOLD } from '../constants.js'

export const nodes = [
  {
    id: 'cefconnect',
    position: { x: 0, y: 250 },
    data: {
      label: 'CEFConnect',
      subtitle: 'Data Source',
      detail: {
        what: 'CEFConnect publishes daily market price, NAV, and discount/premium data for every closed-end fund trading on US exchanges. We fetch two data types: pricing history via JSON API, and current distribution rate via HTML fund pages.',
        why: 'It is the most complete free source of CEF-specific NAV data. Market price alone is available everywhere — NAV is what makes the discount calculation meaningful, and CEFConnect publishes it daily after market close.',
        tradeoff: 'CEFConnect blocks requests from major cloud datacenter IP ranges (AWS, Railway). This is why we fetch from GitHub Actions rather than directly from the Railway server.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'sec-edgar',
    position: { x: 0, y: 480 },
    data: {
      label: 'SEC EDGAR',
      subtitle: 'N-CSR + N-PORT Filings',
      detail: {
        what: 'SEC EDGAR provides two filing types we consume. N-CSR/N-CSRS: semi-annual certified shareholder reports — we parse Financial Highlights HTML to extract NII per share and compute distribution coverage ratio. N-PORT (NPORT-P): monthly portfolio reports — we parse XML for totAssets and netAssets to compute leverage ratio (total assets / net assets).',
        why: 'NII coverage and leverage are the two most forward-looking structural risk signals for a CEF. Coverage < 1.0 flags distribution cut risk; leverage > 40% amplifies interest-rate and redemption risk. Both are only available from EDGAR filings.',
        tradeoff: 'N-CSR HTML parsing is brittle across fund families (Nuveen, BlackRock, Invesco, PIMCO each have different layouts). N-PORT XML is more reliable. Both update monthly on the 1st via GitHub Actions.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'yfinance',
    position: { x: 0, y: 700 },
    data: {
      label: 'yfinance',
      subtitle: 'Volume Data Source',
      detail: {
        what: 'yfinance is a Python library that pulls historical OHLCV data from Yahoo Finance. We use it exclusively for daily trading volume — fetching 1Y of volume for all 15 tickers in a single call during the GitHub Actions push.',
        why: 'CEFConnect\'s pricing history API does not include volume data. yfinance provides 1Y+ of historical volume, so Fund Flow launched with a full year of data rather than starting from zero.',
        tradeoff: 'Yahoo Finance is an unofficial API with no SLA. Data is generally reliable for liquid ETFs/CEFs but could break without notice if Yahoo changes their API.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'fred',
    position: { x: 0, y: 920 },
    data: {
      label: 'FRED',
      subtitle: 'St. Louis Fed — DGS10',
      detail: {
        what: 'The St. Louis Fed\'s FRED API supplies the 10-year Treasury constant-maturity yield (series DGS10). The backend refreshes the trailing 120 days into the benchmark_yields table after each daily data push.',
        why: 'The fair-value residual model needs a risk-free benchmark to compute each fund\'s tax-equivalent-yield spread — a muni yielding 5% means something very different at a 2% 10-year than at a 5% one. DGS10 is daily and gap-free, unlike FRED\'s muni-specific series which are weekly and revised.',
        tradeoff: 'A municipal index yield would be more directly comparable than Treasuries, but the available muni series are weekly with revision lag, which is worse for a daily model. Unlike CEFConnect, FRED does not block datacenter IPs, so this fetch runs server-side rather than in GitHub Actions.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'anthropic',
    position: { x: 420, y: 1160 },
    data: {
      label: 'Anthropic API',
      subtitle: 'Claude',
      detail: {
        what: 'Claude powers two features: the AI Analyst chat (Opus, with tool use over the platform\'s own signal endpoints) and the SEC filing sentiment engine. The chat streams tokens back to the browser as they are generated. Each feature\'s model is set in one backend config file and can be overridden with an environment variable, so switching or rolling back a model needs no code change.',
        why: 'Tool use lets the model answer questions against live data rather than a stale training snapshot — it decides which endpoints to query, then reasons over the real numbers. Streaming keeps the interface responsive during multi-second reasoning.',
        tradeoff: 'Every chat turn costs API credits (billed separately from any Claude subscription), so the endpoint enforces per-user rate limits and a cap on tool iterations. The large system prompt is cached, which cuts the per-turn cost by roughly an order of magnitude on repeat questions.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'github-actions',
    position: { x: 420, y: 250 },
    data: {
      label: 'GitHub Actions',
      subtitle: 'Daily push + monthly EDGAR',
      detail: {
        what: 'Scheduled workflows fetch and push all market data. The daily job runs on three weekday crons (23:59 UTC, plus a late-night retry and a 13:00 UTC morning backstop, because CEFConnect sometimes has not posted same-day NAV by the evening run): price/NAV/discount history from CEFConnect, volume and dividends from yfinance, distribution rates scraped from fund pages, all bulk-upserted into cef_snapshots. A separate monthly job on the 1st parses SEC EDGAR filings for NII coverage and leverage. A login-alert workflow emails on a new user\'s first sign-in.',
        why: 'GitHub Actions runs on Microsoft Azure infrastructure — different IP ranges than Railway. CEFConnect does not block these IPs. It also runs without any machine needing to be on or awake.',
        tradeoff: 'If GitHub Actions IPs ever get blocked, the fallback is running push_to_prod.py manually from a local machine. CEFConnect does not publish NAV data until after market close.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'railway',
    position: { x: 840, y: 250 },
    data: {
      label: 'Railway',
      subtitle: 'Production Host',
      detail: {
        what: 'Railway hosts the FastAPI backend 24/7. It serves the React SPA, handles authentication, stores all data in PostgreSQL, runs the Z-score and fair-value pipelines, and calls out to FRED and the Anthropic API.',
        why: 'Railway provides always-on hosting without managing servers. It auto-deploys on every git push to main and supports custom domains.',
        tradeoff: 'Datacenter IPs are blocked by CEFConnect, which is why market-data fetching runs on GitHub Actions instead of a Railway cron job. FRED and Anthropic have no such restriction, so those calls run here. Railway\'s log view only surfaces HTTP access lines, so anything worth observing in production has to come back in an API response rather than a log line.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'database',
    position: { x: 840, y: 480 },
    data: {
      label: 'PostgreSQL',
      subtitle: 'Railway Managed DB',
      detail: {
        what: 'All CEF snapshots, distribution rates, alerts, filings, and user accounts live in a managed PostgreSQL instance on Railway. Key tables: cef_snapshots (daily price/NAV/discount/volume per fund, ~5 years deep), fund_metadata (distribution rate, NII coverage, leverage), alerts (with severity + a JSON context snapshot per alert), discount_residuals (fair-value model output per fund per day), benchmark_yields (FRED DGS10 series), distribution_history, sec_filings, filing_sentiments, users, login_events.',
        why: 'PostgreSQL supports concurrent reads and writes, proper connection pooling via asyncpg, and Railway manages backups and upgrades. Migrated from SQLite when the data pipeline required multi-writer support.',
        tradeoff: 'More infrastructure than SQLite, but Railway\'s managed offering removes all operational overhead.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'fund-metadata',
    position: { x: 840, y: 700 },
    data: {
      label: 'fund_metadata',
      subtitle: 'Distribution Rates',
      detail: {
        what: 'A lightweight PostgreSQL table with one row per fund ticker. Stores the current annualized distribution rate as a % of market price. Updated nightly by the daily GitHub Actions job after scraping each fund\'s CEFConnect HTML page.',
        why: 'Distribution rate changes infrequently (monthly or quarterly when distributions are declared) so a daily time-series is unnecessary. A single current-value row per fund is sufficient for TEY calculation.',
        tradeoff: 'No historical distribution rate tracking — if you want to analyze how yield has changed over time, this table is not enough. That can be added as a future enhancement.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'fastapi',
    position: { x: 1260, y: 250 },
    data: {
      label: 'FastAPI Backend',
      subtitle: 'API + Signal Engine',
      detail: {
        what: 'The Python backend exposes REST endpoints for fund snapshots, Z-score and residual calculations, TEY data, alerts, the AI chat stream, and user management. After each data push it also refreshes the FRED benchmark, recomputes the fair-value residual model, and evaluates alerts. It serves the React SPA via a static file mount with a catch-all for client-side routing.',
        why: 'FastAPI is async-native, handling database queries and HTTP calls without blocking. Pydantic validates all inputs. The same server serving the API and the SPA keeps infrastructure minimal.',
        tradeoff: 'As traffic grows or new compute-heavy features are added, splitting the API and frontend into separate services would make sense.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'zscore',
    position: { x: 1260, y: 480 },
    data: {
      label: 'Z-Score Engine',
      subtitle: '52-week + 3-year windows',
      detail: {
        what: `For each fund the engine computes a rolling Z-score of the discount percentage over two windows: 52 weeks and ~3 years. Beyond ±${ZSCORE_THRESHOLD} on the 52-week window is the entry condition for a dislocation alert (the alert engine adds a persistence requirement and cross-metric confirmation before firing).`,
        why: 'Raw discount percentages are not comparable across funds — PCQ historically trades at -12% while NAC trades near 0%. Z-score normalizes each fund against its own history. The second, longer window exists because a 52-week Z-score on a trending discount flags "further along the trend than usual," not "likely to revert" — a fund cheap on both windows is cheap versus its long-run norm.',
        tradeoff: 'Z-score assumes a roughly normal distribution of discounts. Pre-2025 history is weekly (backfilled from CEFConnect) while recent history is daily, so the 3-year window slightly over-weights the recent past — this self-corrects as daily history accumulates.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'residual',
    position: { x: 1260, y: 700 },
    data: {
      label: 'Fair-Value Model',
      subtitle: 'Residual vs fundamentals',
      detail: {
        what: 'A pooled ordinary-least-squares regression over the last 90 days of fund-days. Each fund-day\'s discount is regressed on four inputs: tax-equivalent-yield spread over the 10-year Treasury, distribution coverage ratio, leverage ratio, and log volume ratio. The residual — actual discount minus fitted discount, in percentage points — is stored per fund, along with a rank where 1 is the cheapest versus fair value. Recomputed automatically after every daily data push.',
        why: 'A Z-score only tells you whether a fund is unusual versus its own history; it cannot tell you whether the discount is deserved. A fund with weak coverage and heavy leverage should trade wide. The residual separates "unusual versus its own past" from "mispriced versus what its fundamentals justify" — the latter is the signal that is actually actionable.',
        tradeoff: 'With only 15 funds, a genuinely mispriced fund also drags the fit toward itself, which shrinks its own residual — so the ranking is trustworthy while the magnitude should be read as a floor. Missing coverage or leverage inputs are mean-imputed and flagged per fund; a regressor missing for more than five funds is dropped from the model entirely. Because errors are heavily autocorrelated within a fund, R² and t-statistics would be misleading and are deliberately not reported.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'alert-engine',
    position: { x: 1260, y: 940 },
    data: {
      label: 'Alert Engine',
      subtitle: 'Composite + tiered severity',
      detail: {
        what: `Fires when the 52-week Z-score breaches ±${ZSCORE_THRESHOLD} on two consecutive snapshots, then enriches the alert with every other tracked metric — fair-value residual, 3-year Z-score, volume flow, coverage, leverage, distribution trend, peer-set data quality. Severity tiers: watch (dislocation only), actionable (two or more independent confirmations), high conviction (|Z| ≥ 2 with multiple confirmations and no cautions). The description reads like a trade note and the full metric board is stored as JSON on the alert.`,
        why: 'A bare threshold crossing is noise: a single stale or thin closing print can move a Z-score with no real dislocation behind it. Requiring persistence kills those, and requiring cross-metric agreement is what separates "statistically unusual" from "worth acting on" — the distinction a buy-side reader actually cares about.',
        tradeoff: 'Alerts arrive one session later than a single-print trigger would allow, which is the deliberate price of not crying wolf. A peer-set outlier caps severity at watch regardless of other confirmations, since an extreme discount versus the peer cross-section more often means a bad print than a real opportunity.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'ai-chat',
    position: { x: 1680, y: 1400 },
    data: {
      label: 'AI Analyst',
      subtitle: 'Chat with tool use',
      detail: {
        what: 'A chat endpoint that gives Claude eight read-only tools over the platform\'s own signal endpoints — fund overview, per-fund detail, alerts, discount history, distribution sustainability, returns, flow, and TEY inputs. Available as a slide-out drawer on every tab and as a full page; the drawer also passes which tab and fund you are looking at, so "why is this one rich?" resolves without naming it. Responses stream back as newline-delimited JSON carrying text, tool breadcrumbs, and token usage.',
        why: 'The numbers on these dashboards need interpretation — that a fund is 2σ cheap on the residual but flat on its own history is the interesting part, and it takes a paragraph to explain. Putting the assistant in a drawer rather than its own tab means you never have to leave the data that prompted the question. Reusing the same endpoint functions the dashboards call guarantees the assistant and the UI can never disagree.',
        tradeoff: 'Strictly read-only by design: it cannot acknowledge alerts or modify data, so a prompt-injected instruction has nothing to act on. Conversations are not persisted — refreshing clears them, which keeps the data footprint minimal but means no history across sessions.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'mcp-server',
    position: { x: 2100, y: 250 },
    data: {
      label: 'MCP Server',
      subtitle: 'Claude Desktop / Claude Code',
      detail: {
        what: 'A local Model Context Protocol server exposing the same eight read-only tools to Claude Desktop and Claude Code. It runs on the operator\'s own machine over stdio and reaches the platform through the public REST API with a normal login.',
        why: 'The same questions worth asking in the browser are worth asking from a terminal mid-analysis, and MCP makes the platform a first-class data source for any Claude session — no copy-pasting dashboard numbers into a chat window.',
        tradeoff: 'It talks to the REST API rather than the database directly, because the Railway Postgres instance is not publicly reachable and the API is the stable contract. Dependencies are kept out of the deployed requirements so Railway never installs them.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'auth',
    position: { x: 1260, y: 0 },
    data: {
      label: 'Auth Layer',
      subtitle: 'JWT + bcrypt',
      detail: {
        what: 'Login issues a JWT stored as an httpOnly cookie (7-day expiry). Passwords are hashed with bcrypt. An admin role controls access to write endpoints and user management. When DEMO_ENABLED is set, the sign-in page also offers a read-only demo session that needs no account and cannot use the AI Analyst. Auth state is shared across the SPA via React Context.',
        why: 'httpOnly cookies are not accessible to JavaScript, preventing XSS token theft. bcrypt is the industry standard for password hashing — it is intentionally slow to resist brute-force attacks.',
        tradeoff: 'Single-factor auth is sufficient for an internal tool. If the dashboard becomes externally facing, adding MFA would be the next step.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'dashboard',
    position: { x: 1680, y: 250 },
    data: {
      label: 'React SPA',
      subtitle: 'app.muni-quant.com',
      detail: {
        what: 'React 19 + Vite SPA with React Router. Pages: Dashboard (fund grid with 52-week and 3-year Z-scores, fair-value residual, outlier and thin-liquidity flags, discount chart with ±2σ bands, alert log with severity), TEY Monitor, Trading Flow Tracker, Returns Monitor, Distribution Sustainability, AI Analyst, Architecture (this page), Admin. Shared auth state via AuthContext and shared chat state via ChatContext, which lives above the router so a conversation survives tab navigation.',
        why: 'React enables composable pages, client-side routing without page reloads, and shared auth state across the app. Chart.js via react-chartjs-2 handles the discount history chart with sigma bands.',
        tradeoff: 'JS bundle is ~615 KB minified — chart.js is large. Acceptable for an internal tool. Code splitting could reduce initial load time if the user base grows.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'tey',
    position: { x: 1680, y: 480 },
    data: {
      label: 'TEY Monitor',
      subtitle: 'Tab 2 — /tey',
      detail: {
        what: 'Tax-Equivalent Yield monitor. Shows each fund\'s distribution rate and computes federal and state-adjusted TEY at the user\'s selected tax bracket (22%–40.8%). State rates hardcoded for the 6 home states in the universe: CA 13.3%, NY 10.9%, NJ 10.75%, VA 5.75%, PA 3.07%, MA 5.0%.',
        why: 'Muni bond distributions are federally tax-exempt and typically exempt from the fund\'s home state income tax for residents. TEY makes it possible to compare muni yields directly against taxable alternatives like Treasuries or IG corporate bonds on an apples-to-apples basis.',
        tradeoff: 'State tax benefit is displayed for the fund\'s home state — it only applies to investors who are residents of that state. The UI does not yet personalize this by user location.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'fund-flow',
    position: { x: 1680, y: 700 },
    data: {
      label: 'Trading Flow Tracker',
      subtitle: 'Tab 3 — /fund-flow',
      detail: {
        what: 'Displays daily secondary-market trading volume and dollar turnover (shares × that day\'s close) vs. the 20-day average for each fund. Volume ratio ≥ 2.0x is flagged as a spike. Sorted by ratio descending so the most unusual activity surfaces first.',
        why: 'Unusual volume can signal institutional accumulation or distribution ahead of price moves. A fund trading at 3x normal volume while at a wide discount is a different risk/opportunity than the same discount on quiet volume. Dollar turnover normalizes across funds with very different share prices. Named "Trading Flow" deliberately: CEFs have fixed share counts, so this is trading activity, not open-end-style net asset flows.',
        tradeoff: 'Volume data comes from yfinance (Yahoo Finance), not the exchange directly. Ratios are only meaningful once 20+ days of data are accumulated for a fund — new funds will show fewer history days.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'returns',
    position: { x: 1680, y: 940 },
    data: {
      label: 'Returns Monitor',
      subtitle: 'Tab 4 — /returns',
      detail: {
        what: 'Multi-period price and NAV return table with 52-week ranges. Shows 1W/1M/3M/1Y price return, NAV return, distribution-inclusive total returns (P TR / NAV TR), and discount change (in percentage points) for all 15 funds. Period selector toggles the active return window; clicking any column header re-sorts the table.',
        why: 'The dashboard Z-score shows where the discount is relative to history, but not the direction of travel. Returns separates price movement into two components: NAV return (fundamental) vs. discount change (sentiment). Muni CEFs pay out most of their return as monthly income, so total return columns (price/NAV change + distributions with ex-dates in the window) show what a holder actually earned.',
        tradeoff: 'Total return sums cash distributions on an ex-date basis without assuming reinvestment; a reinvested (compounded) total return would run slightly higher over long windows.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'dist-sustain',
    position: { x: 1680, y: 1160 },
    data: {
      label: 'Distribution Sustainability',
      subtitle: 'Tab 5 — /distribution',
      detail: {
        what: 'Shows distribution trend (raised/stable/cut), NII per share, coverage ratio, leverage ratio, frequency, last amount, annualized total, and 12-month count for all 15 funds. Trend detected by comparing most recent vs. oldest distribution in the trailing 13-month window. Coverage = annualized NII / annual distributions. Leverage = (total assets − net assets) / total assets from N-PORT.',
        why: 'A distribution cut is the single most impactful event for a muni CEF holder — it immediately widens the discount and drops the market price. Coverage < 1.0 and high leverage are the two earliest structural warning signs.',
        tradeoff: 'Distribution data from yfinance; NII/coverage from N-CSR (semi-annual, brittle HTML parse); leverage from N-PORT (monthly, reliable XML). All EDGAR signals are updated once a month, so they lag current portfolio changes by up to 30 days.',
      },
    },
    type: 'muniNode',
  },
  {
    id: 'cloudflare',
    position: { x: 1680, y: 0 },
    data: {
      label: 'Cloudflare',
      subtitle: 'DNS + Tunnel',
      detail: {
        what: 'Cloudflare manages the muni-quant.com domain and routes traffic to Railway via a Cloudflare Tunnel — a secure outbound connection that does not require opening firewall ports.',
        why: 'Cloudflare Tunnel means Railway does not need to expose a public IP. Traffic is proxied through Cloudflare, which also provides DDoS protection and SSL termination at no cost.',
        tradeoff: 'An additional hop in the request path, but the latency impact is negligible for a low-traffic internal tool.',
      },
    },
    type: 'muniNode',
  },
]

const rawEdges = [
  {
    id: 'e-secedgar-gha',
    source: 'sec-edgar',
    target: 'github-actions',
    label: 'NII/coverage (N-CSR) + leverage (N-PORT) monthly',
  },
  {
    id: 'e-db-dist-sustain-unii',
    source: 'sec-edgar',
    target: 'dist-sustain',
    label: 'nii_per_share + coverage_ratio + leverage_ratio',
  },
  {
    id: 'e-cef-gha',
    source: 'cefconnect',
    target: 'github-actions',
    label: 'price / NAV / discount',
  },
  {
    id: 'e-cef-gha-dist',
    source: 'cefconnect',
    target: 'github-actions',
    label: 'dist rate (HTML scrape)',
  },
  {
    id: 'e-yfinance-gha',
    source: 'yfinance',
    target: 'github-actions',
    label: 'daily volume',
  },
  {
    id: 'e-gha-railway',
    source: 'github-actions',
    target: 'railway',
    label: 'bulk upsert',
  },
  {
    id: 'e-railway-db',
    source: 'railway',
    target: 'database',
    label: 'read / write',
  },
  {
    id: 'e-railway-fastapi',
    source: 'railway',
    target: 'fastapi',
    label: 'runs',
  },
  {
    id: 'e-db-zscore',
    source: 'database',
    target: 'zscore',
    label: '52-week history',
  },
  {
    id: 'e-db-fundmeta',
    source: 'database',
    target: 'fund-metadata',
    label: 'fund_metadata table',
  },
  {
    id: 'e-fastapi-zscore',
    source: 'fastapi',
    target: 'zscore',
    label: 'computes on request',
  },
  {
    id: 'e-fastapi-auth',
    source: 'fastapi',
    target: 'auth',
    label: 'protects all routes',
  },
  {
    id: 'e-fastapi-dashboard',
    source: 'fastapi',
    target: 'dashboard',
    label: 'serves + API',
  },
  {
    id: 'e-fastapi-tey',
    source: 'fastapi',
    target: 'tey',
    label: 'GET /signals/tey',
  },
  {
    id: 'e-fundmeta-tey',
    source: 'fund-metadata',
    target: 'tey',
    label: 'distribution_rate_pct',
  },
  {
    id: 'e-fastapi-returns',
    source: 'fastapi',
    target: 'returns',
    label: 'GET /signals/returns',
  },
  {
    id: 'e-db-returns',
    source: 'database',
    target: 'returns',
    label: 'cef_snapshots 1Y history',
  },
  {
    id: 'e-cloudflare-dashboard',
    source: 'cloudflare',
    target: 'dashboard',
    label: 'routes traffic',
  },
  {
    id: 'e-fastapi-fundflow',
    source: 'fastapi',
    target: 'fund-flow',
    label: 'GET /signals/fund-flow',
  },
  {
    id: 'e-db-fundflow',
    source: 'database',
    target: 'fund-flow',
    label: 'volume (cef_snapshots)',
  },
  {
    id: 'e-fastapi-dist-sustain',
    source: 'fastapi',
    target: 'dist-sustain',
    label: 'GET /signals/distribution-sustainability',
  },
  {
    id: 'e-db-dist-sustain',
    source: 'database',
    target: 'dist-sustain',
    label: 'fund_metadata + distribution_history',
  },
  {
    id: 'e-yfinance-gha-divs',
    source: 'yfinance',
    target: 'github-actions',
    label: 'dividend history',
  },
  // ── Fair-value residual model ─────────────────────────────────────────────
  {
    id: 'e-fred-railway',
    source: 'fred',
    target: 'railway',
    label: 'DGS10 benchmark (server-side)',
  },
  {
    id: 'e-db-residual',
    source: 'database',
    target: 'residual',
    label: '90-day discount + volume panel',
  },
  {
    id: 'e-fundmeta-residual',
    source: 'fund-metadata',
    target: 'residual',
    label: 'coverage, leverage, dist rate',
  },
  {
    id: 'e-fastapi-residual',
    source: 'fastapi',
    target: 'residual',
    label: 'recomputes after each push',
  },
  {
    id: 'e-residual-dashboard',
    source: 'residual',
    target: 'dashboard',
    label: 'residual + rank',
  },
  // ── Composite alert engine ────────────────────────────────────────────────
  {
    id: 'e-zscore-alerts',
    source: 'zscore',
    target: 'alert-engine',
    label: '52w + 3Y z-scores',
  },
  {
    id: 'e-residual-alerts',
    source: 'residual',
    target: 'alert-engine',
    label: 'fair-value confirmation',
  },
  {
    id: 'e-fundmeta-alerts',
    source: 'fund-metadata',
    target: 'alert-engine',
    label: 'coverage / leverage / trend',
  },
  {
    id: 'e-alerts-dashboard',
    source: 'alert-engine',
    target: 'dashboard',
    label: 'tiered alerts',
  },
  // ── AI layer ──────────────────────────────────────────────────────────────
  {
    id: 'e-fastapi-aichat',
    source: 'fastapi',
    target: 'ai-chat',
    label: 'POST /chat (NDJSON stream)',
  },
  {
    id: 'e-aichat-anthropic',
    source: 'anthropic',
    target: 'ai-chat',
    label: 'Claude + tool use',
  },
  {
    id: 'e-aichat-dashboard',
    source: 'ai-chat',
    target: 'dashboard',
    label: 'drawer on every tab',
  },
  {
    id: 'e-fastapi-mcp',
    source: 'fastapi',
    target: 'mcp-server',
    label: 'read-only REST tools',
  },
]

// Animate every edge — data flows through the whole system, and a mixed
// animated/static board reads as "half the pipeline is stalled".
export const edges = rawEdges.map(e => ({ ...e, animated: true }))
