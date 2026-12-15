# AgentControl + LangGraph CLI Demo

A Python terminal chat for a **synthetic** seller-support workload. LangGraph owns
the topology. LaunchDarkly AgentControl owns each node's instructions and model
settings. OpenAI performs inference by default; Amazon Bedrock is optional. The CLI never publishes data to or
changes orders in any real seller system.

    Seller question
          |
      Orchestrator
       /         \
  Shipment       Order analytics
       \         /
       Brand voice review
          |
  Approved/revised reply, or a safe fallback
          |
  Seller types /resolved -> LaunchDarkly business event

The orchestrator selects **one** specialist per turn. Each specialist asks its
one attached tool for data, then writes a draft. The brand voice agent sees
the question, tool result and draft, and can rewrite or reject the reply. Only an
explicit valid approval returns reviewer text. A failed or malformed review does
not expose the draft. This reviewer runs inline as a regular AgentControl
**agent-mode** config, not a LaunchDarkly hosted/asynchronous LLM judge. It
demonstrates tone and grounding; it is **not** a security or authorization boundary.

## Where to start reading

Follow one seller turn through these files:

1. [CLI](seller_demo/cli.py): accepts the question and calls the graph. The
   seller, not the LLM, confirms resolution with `/resolved`.
2. [Workflow](seller_demo/workflow.py): chooses one specialist and passes its
   draft and tool evidence to brand review.
3. [Live adapter](seller_demo/adapters.py): reads the active AgentControl
   variation, binds its allowed tool to the configured model, and sends the tool result
   back to get the draft.
4. [Tool handlers](seller_demo/tools.py): replace the JSON lookup here with
   your authenticated API, not with a change to the graph.
5. [Terraform](terraform/main.tf): defines the AgentControl configs, prompt
   files, tool attachments and business metric that the CLI refers to.

## Quick start: no accounts or cloud calls

From the repo root, with Python 3.11 or later:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
python -m seller_demo --trace
```

Try `Track shipment DEMO-1042`, then `/resolved`, then
`How many orders were returned in the last seven days?`. Type `/quit` to
exit. In offline mode the same JSON tool handlers run with deterministic routing and responses in
place of the LLM and AgentControl calls. No telemetry leaves your machine in this mode.

## Live mode: LaunchDarkly + OpenAI

Use a **dedicated non-production** LaunchDarkly project with AgentControl
enabled, a test environment, and an OpenAI API key with model access. The
Terraform default is **OpenAI / `gpt-4.1-mini`** for all agent variations.
You do not need an AWS account or AWS credentials. The CLI reads each
variation's provider and model at runtime rather than hardcoding OpenAI.

1. Install the live dependencies: `python -m pip install -e '.[live]'`.
2. From the repo root, copy the environment template and fill in your test values:

   ```sh
   cp .env.example .env
   # Edit .env, then load it in a POSIX shell (bash or zsh):
   set -a
   . ./.env
   set +a
   ```

   `LAUNCHDARKLY_ACCESS_TOKEN` is a scoped **management** token for Terraform;
   `LAUNCHDARKLY_SDK_KEY` is the server-side key for the test environment and
   is used by the CLI. Set `OPENAI_API_KEY` for inference. It is read by
   the CLI, not by Terraform or LaunchDarkly. The populated `.env` is ignored
   by Git. Copy `terraform/terraform.tfvars.example` to
   `terraform/terraform.tfvars` and set your test project key.
   Leave the provider defaults as-is for OpenAI.
3. Run and review the plan before applying:

   ```sh
   terraform -chdir=terraform init
   terraform -chdir=terraform validate
   terraform -chdir=terraform plan -out=seller-demo.tfplan
   terraform -chdir=terraform apply seller-demo.tfplan
   ```

   Terraform manages all four agent configs, five prompt variations, the
   shared model configuration, two tool definitions/attachments and the
   business metric. It does not manage
   environment targeting. In your **test** environment, turn targeting on for
   all four configs and explicitly set each default rule to **Baseline**.
   Do not do this in production.
4. Check that `LAUNCHDARKLY_SDK_KEY` is from that same test environment and
   `OPENAI_API_KEY` is loaded. The CLI does not
   require the management token. From the repo root:

   ```sh
   unset LAUNCHDARKLY_ACCESS_TOKEN
   python -m seller_demo --live --seller demo-seller-001 --cohort baseline --trace
   ```

   If a config is missing, disabled, or cannot be evaluated, the demo fails
   closed. No hidden local prompt is substituted in live mode. Changing a
   served variation applies on the next turn; the CLI reads each agent config
   at its node, not once at startup. This sample does not pin a config
   snapshot across the entire turn.

### Optional: use Amazon Bedrock instead

Install `python -m pip install -e '.[live,bedrock]'`, set
`model_provider = "bedrock"` and `bedrock_model_id` in your Terraform variables,
then review and apply the plan to the PoC project. Set `AWS_REGION` (or
`AWS_DEFAULT_REGION`) and use a sandbox AWS profile or SSO role with access to
your supported Converse model or inference profile. You do not need an OpenAI
key for a Bedrock variation. Check AWS permissions, including any destination
regions used by a cross-region profile. Review the model replacement and
variation updates in the plan if switching providers in an existing demo.

### Show the prompt change and switch back

- In the shipment config (`seller-demo-shipment`), add a test-environment rule:
  `user.cohort in ["pilot"]` → **Pilot**. Baseline remains the default.
- Open a second live CLI with `--seller demo-seller-002 --cohort pilot --trace`.
  Ask the same question in both sessions: `Track shipment DEMO-1042`. The pilot
  asks for a **Status / Next step** answer; the baseline asks for a paragraph.
  The brand reviewer checks both. Model wording is not deterministic.
- Disable **that one rule** or serve **Baseline** from it. Ask again in the
  existing pilot CLI; no app restart, Terraform apply or redeploy is needed.
  Do not turn off all targeting as a substitute for switching back to baseline.
  Cohort is a CLI demo input; in a real app derive identity and cohort from a
  trusted server-side session, not user-supplied arguments.

### Specialist tools

| Specialist | Tool attached in Terraform | Local API stand-in |
| --- | --- | --- |
| Shipment Support | `lookup_shipment(shipment_id)` | `seller_demo/data/shipments.json` |
| Order Analytics | `get_order_analytics(period)` | `seller_demo/data/order_analytics.json` |

Try `Track DEMO-1042` vs `Track DEMO-2048`, or compare the last 7 and 30
days. Inspect `--trace` to see which tool was called. In live mode the SDK
reads the active variation, including its attached tool definition. The app
binds only that specialist's allowlisted definition to the selected model, validates and
executes the request locally, then returns a tool-result message to the model.
The orchestrator and reviewer have no tools. A missing attachment or an
unexpected tool call fails closed. To replace JSON with an API, swap the
handler in `seller_demo/tools.py` and enforce seller authorization in the
handler, not in the prompt or the model.

### Business metric: seller support resolved

In live mode `/resolved` queues the custom event `seller_support_resolved`
only after an approved answer and at most once for that answer in the active
session. The event uses the same pseudonymous context key as the AgentControl
evaluations and includes the specialist name, not the prompt or conversation.
The client flushes on normal exit; a CLI acknowledgement indicates queuing,
not ingestion. Confirm it using LaunchDarkly events or the metric's event
verification in the same test environment. The fixture cannot represent a
real production outcome.

The metric is **binary per seller**: a seller converts at least once after
exposure. It is not a per-message success rate, and a brand-voice approval
isn't a conversion. For an actual experiment, configure the shipment
AgentControl config and this metric in LaunchDarkly, randomize eligible
sellers, keep the baseline and reviewer stable, and confirm the exposure and
conversion events. The explicit cohort rule above is a functional check, not
a randomized experiment. Your team should choose its real outcome and
replace the CLI confirmation with the authoritative application event.

### Move prompt definitions from MongoDB

The app does not read or migrate MongoDB. For the PoC, Your team can export
only approved agent prompt/config records to a branch, map IDs to the stable
config/variation keys in `terraform/main.tf`, and write the instructions into
the files under `terraform/prompts/`. Keep exported seller data, connection
strings, tool secrets and credentials out of Git and Terraform state. Review
a Terraform plan in the test project. Compare baseline responses against the
existing app; then target a pilot variation. Keep MongoDB and existing
workflows intact during the trial. The sample uses synthetic read-only JSON; replace them with authenticated, seller-scoped data access and keep
permissions/side-effect checks in application code.

## Verification

```sh
python -m unittest discover -s tests -v
terraform -chdir=terraform fmt -check
terraform -chdir=terraform validate
```

The offline tests need no provider credentials. With the live extras, the
suite uses the LaunchDarkly Python SDK with local TestData, a mocked OpenAI
HTTP transport and a mocked Bedrock client. It checks prompt refresh, tool
dispatch and business-event wiring without contacting a real account.

References: [LangGraph and AgentControl](https://launchdarkly.com/docs/guides/agentcontrol/langgraph),
[Amazon Bedrock with AgentControl](https://launchdarkly.com/docs/guides/agentcontrol/getting-started-bedrock),
[Terraform AgentControl resources](https://registry.terraform.io/providers/launchdarkly/launchdarkly/3.4.0/docs/resources/ai_config),
and [LaunchDarkly custom metrics](https://registry.terraform.io/providers/launchdarkly/launchdarkly/3.4.0/docs/resources/metric).
