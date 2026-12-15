#!/usr/bin/env bash
# Provision demo resources in an existing LaunchDarkly project.
set -euo pipefail
cd "$(dirname "$0")"
umask 077

command -v terraform >/dev/null || { echo "Install Terraform 1.5+ first." >&2; exit 1; }
command -v python3 >/dev/null || { echo "Install Python 3.11+ first." >&2; exit 1; }
[[ -f .env ]] || { echo "Copy .env.example to .env and fill in your keys first." >&2; exit 1; }
chmod 600 .env
set -a
source .env
set +a
: "${LAUNCHDARKLY_ACCESS_TOKEN:?Set LAUNCHDARKLY_ACCESS_TOKEN in .env}"
: "${LAUNCHDARKLY_SDK_KEY:?Set LAUNCHDARKLY_SDK_KEY in .env}"
: "${OPENAI_API_KEY:?Set OPENAI_API_KEY in .env}"

if [[ ! -f terraform/terraform.tfvars ]]; then
  read -r -p "LaunchDarkly project key (for your SDK key): " demo_project
  [[ "$demo_project" =~ ^[a-zA-Z0-9._-]+$ ]] || { echo "Invalid project key." >&2; exit 1; }
  printf 'project_key = "%s"\n' "$demo_project" > terraform/terraform.tfvars
fi

terraform -chdir=terraform init
terraform -chdir=terraform validate
if [[ -z "$(terraform -chdir=terraform state list 2>/dev/null)" ]]; then
  echo "No Terraform resources are tracked locally."
  echo "If this demo already exists, stop and import its resources before continuing."
  read -r -p "Is this a NEW demo with no existing seller-demo resources? [y/N] " demo_new
  [[ "$demo_new" == y || "$demo_new" == Y ]] || exit 0
fi
terraform -chdir=terraform plan -out=seller-demo.tfplan
read -r -p "Apply the Terraform plan above? [y/N] " demo_apply
[[ "$demo_apply" == y || "$demo_apply" == Y ]] || exit 0
terraform -chdir=terraform apply seller-demo.tfplan

unset LAUNCHDARKLY_ACCESS_TOKEN
[[ -x .venv/bin/python ]] || python3 -m venv .venv
.venv/bin/python -m pip install -e '.[live]'
printf '\nSetup complete. In your SDK key environment, enable the four seller-demo configs and set each default to Baseline.\nThen run: bash start.sh\n'
