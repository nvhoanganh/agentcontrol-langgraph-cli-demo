# AgentControl + LangGraph CLI Demo

A seller-support chatbot using synthetic shipment and order data.

## Get started

- Sign up for a [LaunchDarkly account](https://app.launchdarkly.com/signup) with AgentControl access.
- Get a **user API access token** with permission to manage AgentControl resources and metrics in your project.
- Get the **server SDK key** for an environment in that project. **Production is fine for a new demo account.**
- Get an **OpenAI API key** with access to `gpt-4.1-mini`.
- Install **Python 3.11+** and **Terraform 1.5+**.
- Copy `.env.example` to `.env` and fill in:

```dotenv
LAUNCHDARKLY_ACCESS_TOKEN=your-user-api-token
LAUNCHDARKLY_SDK_KEY=your-environment-server-sdk-key
OPENAI_API_KEY=your-openai-api-key
```

- Run setup; enter your LaunchDarkly **project key** and confirm the Terraform plan:

```sh
bash setup.sh
```

- Setup creates the agents, prompts, model, tools and metric, and installs the local CLI. It uses your existing project/environment.
- In that environment, enable targeting and set the default to **Baseline** for `seller-demo-router`, `seller-demo-shipment`, `seller-demo-orders` and `seller-demo-brand`.
- Start chatting:

```sh
bash start.sh
```

- Try: `Track shipment DEMO-1042`
- Try: `How many orders were returned in the last seven days?`
- Type `/resolved` if the answer helped, or `/quit` to exit.
- Keep `.env` private; it is ignored by Git.

## Switch tone live — no restart

- Run `bash setup.sh` to provision the **Rude** variation, then `bash start.sh`.
- In LaunchDarkly, open **seller-demo-brand** in the environment matching your SDK key (for this demo: **production**).
- Keep targeting **on**. Set the default variation to **Baseline** and save.
- Ask: `Track shipment DEMO-1042` — expect a warm, helpful answer.
- Leave the CLI running. Change the default variation to **Rude** and save.
- Wait a few seconds for the SDK update, then ask the **same question** — expect a sarcastic answer starting with “Look,”, with the same shipment facts.
- Switch the default back to **Baseline**, save, and ask again — the polite tone returns.
- Existing targeting rules can override the default; use a context that matches no rule for this demo.
- Changes affect the next Brand Voice call after the SDK receives the update. No restart or redeploy is needed; wording varies between calls.

## How it works

```mermaid
flowchart TD
    question["Seller question"] --> orchestrator
    subgraph graph["LangGraph workflow — defined in Python"]
        orchestrator["Orchestrator"]
        orchestrator -->|Shipment question| shipment["Shipment support"]
        orchestrator -->|Order question| orders["Order analytics"]
        shipment --> brand["Brand voice"]
        orders --> brand
    end
    brand --> answer["Final seller-facing reply"]
    answer -.->|Seller explicitly types /resolved| event["LaunchDarkly business event"]
```

- **Graph:** LangGraph defines the nodes and routes in [`build_graph()`](seller_demo/workflow.py#L40). Each question goes to one specialist, then Brand Voice.
- **Agent configs:** [`Live._prepare()`](seller_demo/adapters.py#L130) maps each role to a LaunchDarkly config key and calls `self.ai.agent_config(KEYS[role], self.context)` each time the agent runs. LaunchDarkly supplies its instructions and model settings.
- **Tools:** [`Live.specialize()`](seller_demo/adapters.py#L157) reads `config.tools`, binds the specialist's tool definition to the model, and executes the request using [`tools.py`](seller_demo/tools.py). Terraform defines the schemas and attachments in [`main.tf`](terraform/main.tf).
- **Metric:** The CLI handles `/resolved` in [`cli.py`](seller_demo/cli.py). [`Live.resolved()`](seller_demo/adapters.py#L201) calls `self.ld.track()` with `seller_support_resolved`. It queues once per completed answer; the client flushes on exit. Verify receipt in LaunchDarkly. The metric counts sellers who resolved an issue.
