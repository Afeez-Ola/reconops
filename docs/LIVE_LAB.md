# Live model and paper brokerage lab (v0.9)

## Status and scope

The real Cloudflare Workers AI API was called successfully with synthetic evidence. The requested Llama model alias returned model `@cf/meta/llama-3.1-8b-fast-v2` and JSON containing alternative hypotheses and source IDs. Schema validation is mandatory; the earlier unconstrained JSON response did not match the expected structure and would be rejected. The independent deterministic checker flags 180 vs 190 confirmation conflict and does not authorize corrections.

The separate [operator-only live lab](https://reconops-live.afeezbolajiola.workers.dev/) Worker is deployed with its AI binding and token. Build 0.9.4 was verified in the deployed browser on 22 Dec 2026 at 22:02 UTC: actual model `@cf/meta/llama-3.3-70b-json` returned three source-linked hypotheses, the independent validator blocked the quantity correction, and unauthenticated access was rejected in the prior deployment check. Schema limits prevent empty/malformed hypothesis responses and evidence IDs are checked; factual claims still require human review. The owner configured paper-only secret variables and resolved the initial HTTP 401. On 22 Dec 2026 at 22:07 UTC, the deployed lab successfully retrieved all three paper endpoint responses: 0 recent orders, 0 fills and 0 open positions. An empty account is a successful connectivity check, not a demonstration of non-empty paper reconciliation. Representative populated records are covered by mocked contract tests. No real trading or production financial system is connected. The public portfolio remains on the unchanged synthetic dashboard.

## Configuration (Cloudflare)

1. Create a free [Alpaca paper account](https://app.alpaca.markets/signup) and generate paper-only API credentials in its dashboard.
2. Open Cloudflare Dashboard → Workers & Pages → reconops-live → Settings → Variables and Secrets. Add `ALPACA_PAPER_KEY_ID` and `ALPACA_PAPER_SECRET_KEY` as **Secret**, not a plaintext variable. Never commit or share the keys. AI is a Worker AI binding named `AI`. `RECONOPS_OPERATOR_TOKEN` is a private high-entropy secret, minimum 32 characters. Rotate as needed.
3. The separate Worker's workers.dev route is enabled, with preview URLs disabled. If deploying elsewhere, enable its route under Settings → Domains & Routes. Verify the unauthenticated API returns 401 before providing the operator token to anyone. Only the operator should have this token.
4. Open the private lab, enter the operator token and select **Run live investigation** or **Retrieve paper records**. The first uses fixed synthetic evidence and a bounded empty JSON POST; the second uses a read-only GET to the private API and reads the paper API's recent orders, fills and open positions. The user must not provide live trading keys. No paper data is sent to the model.

The public portfolio stays on the static demo. Live investigation is protected by a secret token, not public unlimited access; calls use a fixed prompt and bounded generation. Keep usage within the [Workers AI free allowance](https://developers.cloudflare.com/workers-ai/platform/pricing/). Account-specific usage must be monitored; the model call is operator-only and bounded. Do not enable a paid plan or expose the operator token. Before a production deployment use an institutional identity provider, scoped permissions, audit logs, rate limits and provider-specific data controls.

## Read-only brokerage contract

- Fixed paper origin: `https://paper-api.alpaca.markets`
- GET `/v2/orders?status=all&limit=50&direction=desc`
- GET `/v2/account/activities/FILL?page_size=50&direction=desc`
- GET `/v2/positions`
- Server-side secrets, no arbitrary URL or order submission endpoint, no redirects.
- Field allowlist excludes account IDs and unrelated response fields. Results are private, recent samples (up to 50 each), not a full historical trade reconciliation. Alpaca paper is simulated brokerage; it is not an independent custodian.
- Production records would need authorization, complete paginated ingestion, independently verified custodian feed, transaction timestamps, reference mapping and reconciliation validation before operational decisions.

The live model is advisory, never called with real brokerage data. A model output with unsupported source IDs or wrong schema is rejected. Deterministic validation remains authoritative for checking known quantity disagreement, and even a consistent result requires human review. The synthetic and live lab routes are separate by design.

## Tests

`node --test live/worker.test.mjs`: nine contract tests using mock binding and mock paper transport; verify authorization, fixed GET paths, no writes, schema validation and evidence veto, no secret exposure, and capped output. `python -m unittest -q`: 73 existing core tests.

References: [Cloudflare Workers AI JSON mode](https://developers.cloudflare.com/workers-ai/features/json-mode/), [Alpaca paper trading](https://docs.alpaca.markets/us/docs/paper-trading), [orders](https://docs.alpaca.markets/us/reference/getallorders-1), [account activities](https://docs.alpaca.markets/us/reference/getaccountactivities-2), [positions](https://docs.alpaca.markets/us/reference/getallopenpositions).
