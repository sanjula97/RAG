#!/usr/bin/env bash
# AWS helper for the RAG project. Run ./aws.sh help for the commands.
set -euo pipefail
cd "$(dirname "$0")"

REGION="${AWS_REGION:-ap-southeast-2}"
SERVICE_NAME=rag-api
CLUSTER=default
EXEC_ROLE=ecsTaskExecutionRole
INFRA_ROLE=ecsInfrastructureRoleForExpressServices
REPO=rag-api
CPU="${RAG_CPU:-2048}"        # 2048 = 2 vCPU
MEMORY="${RAG_MEMORY:-4096}"  # in MB

say()  { printf '\n==> %s\n' "$*"; }
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

need_aws() {
  command -v aws >/dev/null 2>&1 || fail "The AWS CLI isn't installed."
  aws sts get-caller-identity >/dev/null 2>&1 || fail "Not signed in to AWS. Run: aws login"
}

service_arn() {
  aws ecs list-services --cluster "$CLUSTER" --region "$REGION" \
    --query "serviceArns[?contains(@, '/$SERVICE_NAME')] | [0]" --output text 2>/dev/null \
    | grep -v '^None$' || true
}

endpoint() {
  aws ecs describe-express-gateway-service --service-arn "$1" --region "$REGION" \
    --query 'service.activeConfigurations[0].ingressPaths[0].endpoint' --output text
}

express_lbs() {
  aws elbv2 describe-load-balancers --region "$REGION" \
    --query "LoadBalancers[?starts_with(LoadBalancerName,'ecs-express-gateway-alb')].LoadBalancerArn" \
    --output text 2>/dev/null | grep -v '^None$' || true
}

cmd_status() {
  need_aws
  local arn lbs eips
  arn="$(service_arn)"
  lbs="$(express_lbs)"
  eips="$(aws ec2 describe-addresses --region "$REGION" --query 'Addresses[].PublicIp' --output text \
    | grep -v '^None$' || true)"

  say "What exists in $REGION"
  echo "ECS service:     ${arn:-none}"
  echo "Load balancers:  ${lbs:-none}"
  echo "Elastic IPs:     ${eips:-none}"

  if [ -n "$arn" ]; then
    echo
    echo "BILLING: the service is running. Switch it off with: ./aws.sh down"
    echo "Address: $(endpoint "$arn")"
  elif [ -n "$lbs" ] || [ -n "$eips" ]; then
    echo
    echo "LEFTOVERS: something is still billing. Run ./aws.sh down to remove the load balancer."
    [ -z "$eips" ] || echo "Elastic IPs must be released by hand (see the README)."
  else
    echo
    echo "Nothing billable is running."
  fi
}

cmd_up() {
  need_aws
  [ -f .env ] || fail ".env not found in $(pwd)"
  local tag="${1:-v1}" arn account exec_arn infra_arn image model qdrant_url url tmp

  arn="$(service_arn)"
  if [ -n "$arn" ]; then
    echo "The service already exists: $(endpoint "$arn")"
    return 0
  fi

  account="$(aws sts get-caller-identity --query Account --output text)"
  aws ecr describe-images --repository-name "$REPO" --image-ids imageTag="$tag" --region "$REGION" \
    >/dev/null 2>&1 || fail "Image $REPO:$tag isn't in ECR. Build and push it first."
  exec_arn="$(aws iam get-role --role-name "$EXEC_ROLE" --query Role.Arn --output text)"
  infra_arn="$(aws iam get-role --role-name "$INFRA_ROLE" --query Role.Arn --output text)"
  image="$account.dkr.ecr.$REGION.amazonaws.com/$REPO:$tag"
  model="$(grep -E '^GENERATION_MODEL=' .env | head -1 | cut -d= -f2- || true)"
  [ -n "$model" ] || fail "GENERATION_MODEL isn't set in .env"

  qdrant_url="${QDRANT_URL_CLOUD:-}"
  if [ -z "$qdrant_url" ]; then read -r -p "Qdrant Cloud URL: " qdrant_url; fi
  [ -n "$qdrant_url" ] || fail "A Qdrant URL is needed."

  tmp="$(mktemp)"
  trap 'rm -f "$tmp"' RETURN
  cat > "$tmp" <<EOF
{
  "image": "${image}",
  "containerPort": 8000,
  "environment": [
    {"name": "QDRANT_URL", "value": "${qdrant_url}"},
    {"name": "GENERATION_MODEL", "value": "${model}"},
    {"name": "LOG_QUESTIONS", "value": "false"},
    {"name": "RATE_LIMIT_PER_MINUTE", "value": "10"}
  ],
  "secrets": [
    {"name": "GROQ_API_KEY", "valueFrom": "arn:aws:ssm:${REGION}:${account}:parameter/rag/groq-api-key"},
    {"name": "QDRANT_API_KEY", "valueFrom": "arn:aws:ssm:${REGION}:${account}:parameter/rag/qdrant-api-key"},
    {"name": "API_KEY", "valueFrom": "arn:aws:ssm:${REGION}:${account}:parameter/rag/api-key"}
  ]
}
EOF

  say "Creating the service (5-10 minutes). Remember to run ./aws.sh down when you're finished."
  aws ecs create-express-gateway-service \
    --region "$REGION" \
    --service-name "$SERVICE_NAME" \
    --execution-role-arn "$exec_arn" \
    --infrastructure-role-arn "$infra_arn" \
    --primary-container "file://$tmp" \
    --health-check-path /health \
    --cpu "$CPU" --memory "$MEMORY" \
    --cpu-architecture ARM64 \
    --scaling-target minTaskCount=1,maxTaskCount=1,autoScalingMetric=AVERAGE_CPU,autoScalingTargetValue=60 \
    --monitor-resources

  arn="$(service_arn)"
  [ -n "$arn" ] || fail "The service doesn't appear in the list. Check the ECS console."
  url="$(endpoint "$arn")"
  say "Waiting for the API to answer (the models take a minute to load)"
  for _ in $(seq 1 40); do
    if curl -fs --max-time 5 "$url/health" >/dev/null 2>&1; then
      echo; echo "Ready: $url"; echo "Try:   ./aws.sh ask \"How often should moderate NPDR be re-screened?\""
      return 0
    fi
    printf '.'; sleep 10
  done
  echo; echo "It hasn't answered yet. Check the service events and logs in the ECS console."
}

cmd_down() {
  need_aws
  local arn lb
  arn="$(service_arn)"
  if [ -n "$arn" ]; then
    say "Deleting the service"
    aws ecs delete-express-gateway-service --service-arn "$arn" --region "$REGION" >/dev/null
  else
    echo "No service found."
  fi

  say "Waiting for AWS to remove the service and its load balancer (up to 10 minutes)"
  for _ in $(seq 1 30); do
    if [ -z "$(service_arn)" ] && [ -z "$(express_lbs)" ]; then break; fi
    printf '.'; sleep 20
  done
  echo

  if [ -z "$(service_arn)" ] && [ -n "$(express_lbs)" ]; then
    say "Removing a load balancer that Express Mode left behind"
    for lb in $(express_lbs); do
      aws elbv2 delete-load-balancer --load-balancer-arn "$lb" --region "$REGION"
    done
    sleep 15
  fi
  cmd_status
}

cmd_ask() {
  need_aws
  [ $# -gt 0 ] || fail 'Usage: ./aws.sh ask "your question"'
  local arn url key payload response
  arn="$(service_arn)"
  [ -n "$arn" ] || fail "The service isn't running. Start it with: ./aws.sh up"
  url="$(endpoint "$arn")"
  key="$(aws ssm get-parameter --name /rag/api-key --with-decryption --query Parameter.Value \
    --output text --region "$REGION")"
  payload="$(python3 -c 'import json, sys; print(json.dumps({"question": " ".join(sys.argv[1:])}))' "$@")"
  response="$(curl -s --max-time 90 -X POST "$url/query" \
    -H "Content-Type: application/json" -H "X-API-Key: $key" -d "$payload")"

  RESPONSE="$response" python3 - <<'PY'
import json, os, sys

try:
    d = json.loads(os.environ["RESPONSE"])
except ValueError:
    print(os.environ["RESPONSE"])
    sys.exit(1)
if "answer" not in d:
    print(d.get("detail", d))
    sys.exit(1)
print(d["answer"])
print()
print(f"status: {d['status']}  ({d['latency_ms']} ms, prompt {d['prompt_version']})")
for s in d["sources"]:
    mark = "cited" if s["cited"] else "     "
    print(f"  [{s['index']}] {mark}  {s['source']} p.{s['page_start']}-{s['page_end']}")
PY
}

cmd_help() {
  cat <<'EOF'
Usage: ./aws.sh <command>

  status        show what exists on AWS and whether anything is billing
  up [tag]      create the service from the image in ECR (default tag v1)
  ask "..."     send a question to the running service
  down          delete the service and clean up the load balancer, then run status
EOF
}

command="${1:-help}"
if [ $# -gt 0 ]; then shift; fi
case "$command" in
  status) cmd_status ;;
  up)     cmd_up "$@" ;;
  down)   cmd_down ;;
  ask)    cmd_ask "$@" ;;
  help|-h|--help) cmd_help ;;
  *) echo "Unknown command: $command" >&2; cmd_help; exit 1 ;;
esac