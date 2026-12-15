terraform {
  required_version = ">= 1.5.0"
  required_providers {
    launchdarkly = {
      source  = "launchdarkly/launchdarkly"
      version = "3.4.0"
    }
  }
}

# Authentication is read from LAUNCHDARKLY_ACCESS_TOKEN, never from a file.
provider "launchdarkly" {}

variable "project_key" {
  type        = string
  description = "Key of a dedicated non-production LaunchDarkly PoC project."
}

variable "model_provider" {
  type        = string
  description = "Model provider for all demo variations. OpenAI requires no AWS account."
  default     = "openai"
  validation {
    condition     = contains(["openai", "bedrock"], var.model_provider)
    error_message = "Choose openai or bedrock."
  }
}

variable "openai_model_id" {
  type        = string
  description = "OpenAI chat model with function calling."
  default     = "gpt-4.1-mini"
}

variable "bedrock_model_id" {
  type        = string
  description = "Required only for Bedrock. Use an accessible Converse model ID or inference profile."
  default     = null
}

locals {
  agents = {
    router   = "Orchestrator"
    shipment = "Shipment Support"
    orders   = "Order Analytics"
    brand    = "Brand Voice Reviewer"
  }

  # Keep one reviewed prompt file per variation. The pilot changes the
  # shipment instructions only; it uses the same model and tool.
  variants = {
    router_baseline   = { agent = "router", key = "baseline", file = "router.txt" }
    shipment_baseline = { agent = "shipment", key = "baseline", file = "shipment.txt" }
    shipment_pilot    = { agent = "shipment", key = "pilot", file = "shipment-pilot.txt" }
    orders_baseline   = { agent = "orders", key = "baseline", file = "orders.txt" }
    brand_baseline    = { agent = "brand", key = "baseline", file = "brand.txt" }
    brand_rude        = { agent = "brand", key = "rude", file = "brand-rude.txt" }
  }
}

resource "launchdarkly_ai_config" "agent" {
  for_each    = local.agents
  project_key = var.project_key
  key         = "seller-demo-${each.key}"
  name        = "Seller Demo: ${each.value}"
  description = "One LangGraph node in the synthetic seller assistant PoC."
  mode        = "agent"
  tags        = ["seller-demo"]
}

resource "launchdarkly_model_config" "default" {
  project_key    = var.project_key
  key            = "seller-demo-${var.model_provider}"
  name           = "Seller Demo: ${var.model_provider == "openai" ? "OpenAI" : "Bedrock"}"
  model_id       = var.model_provider == "openai" ? var.openai_model_id : var.bedrock_model_id
  model_provider = var.model_provider

  lifecycle {
    create_before_destroy = true
    precondition {
      condition     = var.model_provider == "openai" ? length(trimspace(var.openai_model_id)) > 0 : try(length(trimspace(var.bedrock_model_id)) > 0, false)
      error_message = "Set the model ID for the selected provider."
    }
  }
  params = jsonencode({
    temperature = 0
    maxTokens   = 600
  })
  tags = ["seller-demo"]
}

resource "launchdarkly_ai_tool" "shipment_lookup" {
  project_key = var.project_key
  key         = "lookup_shipment"
  description = "Look up a synthetic shipment by its exact demo shipment ID."
  schema_json = jsonencode({
    type = "object"
    properties = {
      shipment_id = {
        type        = "string"
        description = "Demo shipment ID such as DEMO-1042. Use an empty string when it is unknown; do not guess."
      }
    }
    required             = ["shipment_id"]
    additionalProperties = false
  })
}

resource "launchdarkly_ai_tool" "order_analytics" {
  project_key = var.project_key
  key         = "get_order_analytics"
  description = "Read a synthetic seller's aggregate order counts for the supported period."
  schema_json = jsonencode({
    type = "object"
    properties = {
      period = {
        type = "string"
        enum = ["last_7_days", "last_30_days", "unsupported"]
      }
    }
    required             = ["period"]
    additionalProperties = false
  })
}

resource "launchdarkly_ai_config_variation" "prompt" {
  for_each         = local.variants
  project_key      = var.project_key
  config_key       = launchdarkly_ai_config.agent[each.value.agent].key
  key              = each.value.key
  name             = title(each.value.key)
  model_config_key = launchdarkly_model_config.default.key
  state            = "published"
  # Both shipment variations get the same tool. Order analytics gets its
  # own tool. The orchestrator and reviewer get none.
  tool_keys = (
    each.value.agent == "shipment" ? toset([launchdarkly_ai_tool.shipment_lookup.key]) :
    each.value.agent == "orders" ? toset([launchdarkly_ai_tool.order_analytics.key]) : toset([])
  )
  instructions = trimspace(file("${path.module}/prompts/${each.value.file}"))
}

resource "launchdarkly_metric" "seller_support_resolved" {
  project_key = var.project_key
  key         = "seller-demo-seller-support-resolved"
  name        = "Seller support resolved"
  description = "Seller confirmed that an approved answer resolved their support issue."
  kind        = "custom"
  # Must match RESOLVED_EVENT in seller_demo/adapters.py.
  event_key      = "seller_support_resolved"
  is_numeric     = false
  analysis_units = ["user"]
  tags           = ["seller-demo"]
}

output "agent_config_keys" {
  value = { for role, config in launchdarkly_ai_config.agent : role => config.key }
}

output "business_metric_key" {
  value = launchdarkly_metric.seller_support_resolved.key
}

# Upgrade existing Terraform state from the Bedrock-only demo.
moved {
  from = launchdarkly_model_config.bedrock
  to   = launchdarkly_model_config.default
}
