# Optional provider setup: Amazon Bedrock

Install `python -m pip install -e '.[live,bedrock]'`, set
`model_provider = "bedrock"` and `bedrock_model_id` in your Terraform variables,
then review and apply the plan to the PoC project. Set `AWS_REGION` (or
`AWS_DEFAULT_REGION`) and use a sandbox AWS profile or SSO role with access to
your supported Converse model or inference profile. You do not need an OpenAI
key for a Bedrock variation. Check AWS permissions, including any destination
regions used by a cross-region profile. Review the model replacement and
variation updates in the plan if switching providers in an existing demo.


Reference: [Amazon Bedrock with AgentControl](https://launchdarkly.com/docs/guides/agentcontrol/getting-started-bedrock).
