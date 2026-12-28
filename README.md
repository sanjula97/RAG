# NCD Cited Q&A

A retrieval-augmented generation (RAG) service that answers questions about
non-communicable diseases from a small set of WHO documents on diabetic
retinopathy. Every answer carries citations that point to the PDF and page it
came from, and answers that fail the citation checks are withheld instead of
shown.

> **This is a reference-lookup tool, not a clinician.** It summarises what the
> loaded documents say. It does not diagnose, and it must not be used to decide
> the care of an individual patient. Check important details against the source
> PDF.

## What it does

- Reads PDFs, splits them into 500-800 token chunks (100 token overlap), and
  remembers which pages each chunk came from.
- Finds the most relevant chunks for a question using meaning-based search and
  keyword search together, then re-ranks them.
- Asks a language model to answer **only** from those chunks, citing sources as
  `[1]`, `[2]`, and so on.
- Checks the answer: citations must exist and point to real sources, and every
  number in the answer must appear in a cited source. If the check fails, it
  retries once, and if it fails again, it withholds the answer and returns the
  source passages instead.
- Serves all of this through a small HTTP API with a built-in test page.
- Runs either on your own computer with Docker, or on AWS.

## How it works

```
Loading:   PDFs -> clean (running headers, cover scraps, reference lists)
              -> chunk (500-800 tokens, 100 overlap) -> embed -> Qdrant

Startup:   the API reads every chunk back out of Qdrant and builds the
           keyword (BM25) index in memory

Question:  embed question -> dense search (Qdrant)      \
                             keyword search (BM25)       /-> fuse (RRF) -> rerank -> top 5
           top 5 chunks -> language model -> citation check -> retry once -> answer or withheld
```

| Stage | Choice |
|---|---|
| PDF reading | `pypdf`, with repeated page headers and footers removed |
| Chunking | `tiktoken` (`cl100k_base`), 500-800 tokens, 100 overlap, page numbers kept |
| Embeddings | `BAAI/bge-small-en-v1.5` through `sentence-transformers`, run locally |
| Vector store | Qdrant: a Docker service on your computer, Qdrant Cloud when deployed (a local-folder mode also works) |
| Keyword search | `rank-bm25`, built in memory at startup from the chunks stored in Qdrant |
| Fusion | Reciprocal Rank Fusion of 20 dense and 20 keyword candidates |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2`, scoring 300-word windows of each chunk |
| Answer model | Groq's API (`openai/gpt-oss-120b` by default), called with `httpx` |
| API | FastAPI with an API-key option, a rate limit and JSON request logs |
| Local packaging | Docker Compose: `qdrant` and `api` services (`dev.sh`) |
| Cloud deployment | AWS: ECR image, ECS Express Mode on Fargate (ARM64), Parameter Store for secrets (`aws.sh`) |

There is no orchestration framework. Each step is a plain Python function, so
each one can be read and tested on its own.

## Two ways to run it

| | On your computer | On AWS |
|---|---|---|
| Command | `./dev.sh` | `./aws.sh` |
| Database | Qdrant in Docker | Qdrant Cloud (free cluster) |
| Cost | Free | Billed by the hour while it exists. Switch it off when you finish |
| Good for | Development, evaluation | Reaching it from anywhere with a public HTTPS address |

## Requirements

- **Docker Desktop**, with at least 4 GB of memory given to Docker
  (Settings, then Resources). The embedding model and reranker run inside the
  container.
- **A Groq API key.** The free tier at https://console.groq.com is enough for
  development.
- **The PDFs** you want to search, placed in `data/pdfs/`.
- *Optional, to run the tests and scripts on your computer:* Python 3.11, for
  example in a conda environment named `rag`.
- *Only for AWS:* an AWS account, the AWS CLI v2 (version 2.32 or newer, for
  `aws login`), a Qdrant Cloud account, and a machine that builds **ARM64**
  images (an Apple silicon Mac does this natively).

## Quick start (local)

```bash
git clone <your-repo-url>
cd rag-system
```

**1. Create `.env`** from the template, and fill in the two required values
(see [Configuration](#configuration)):

```bash
cp .env.example .env
mkdir -p data/pdfs logs
```

**2. Add your PDFs** to `data/pdfs/`. Use descriptive file names, because the
file name appears in every citation.

**3. Make the helper script runnable (once):**

```bash
chmod +x dev.sh
```

**4. Start everything.** The first run builds the image, which takes about
5-10 minutes (PyTorch and the models are downloaded and baked in):

```bash
./dev.sh start
```

**5. Load your documents into the database:**

```bash
./dev.sh load
```

**6. Ask a question**, either in the browser at http://127.0.0.1:8000/docs
or from the terminal:

```bash
./dev.sh ask "How often should a person with moderate NPDR be re-screened?"
```

**7. Stop when you're done:**

```bash
./dev.sh stop
```

## Daily commands (local)

Run `./dev.sh help` for the full list.

| Command | What it does |
|---|---|
| `./dev.sh start` | Start Qdrant and the API, and wait until the API is ready |
| `./dev.sh stop` | Stop the containers (the database is kept) |
| `./dev.sh restart` | Restart both containers |
| `./dev.sh status` | Show container state and API health |
| `./dev.sh logs` | Follow the API logs (`./dev.sh logs qdrant` for the database) |
| `./dev.sh ask "..."` | Send a question to the running API |
| `./dev.sh rebuild` | Rebuild the image after code, prompt or requirements changes |
| `./dev.sh load` | Rebuild the whole database from `data/pdfs/` |
| `./dev.sh eval` | Run the evaluation inside Docker (extra options are passed on) |
| `./dev.sh test` | Run the unit tests on your computer (activate the `rag` environment first) |
| `./dev.sh down` | Stop and remove the containers (the database is kept) |
| `./dev.sh reset` | **Delete the database** and start over (asks for confirmation) |

Your code, prompts and requirements are copied into the Docker image when it is
built, so **after changing any of them, run `./dev.sh rebuild`**. Data, logs and
evaluation files are shared folders and need no rebuild.

## Using the API

The local service listens on `http://127.0.0.1:8000` (only reachable from your
own computer). On AWS, the address is shown by `./aws.sh status`.

| Endpoint | Purpose |
|---|---|
| `GET /health` | Status, active prompt version and number of chunks indexed |
| `POST /query` | Ask a question |
| `GET /docs` | Interactive test page, generated from the code |

```bash
curl -s -X POST http://127.0.0.1:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "What is the prevalence of diabetic retinopathy in South-East Asia?"}'
```

If an `API_KEY` is set, add `-H "X-API-Key: your-key"`. The deployed service
always has one.

Main fields in the response:

| Field | Meaning |
|---|---|
| `answer` | The answer, with `[N]` citations |
| `status` | `verified`, `verified_after_retry`, or `failed` (answer withheld) |
| `attempts` | 1 or 2 |
| `citation_check` | Whether the checks passed, any problems, and uncited paragraphs |
| `sources` | Every retrieved chunk: file, pages, score, whether it was `cited`, and a snippet |
| `prompt_version` | Which prompt version produced the answer |
| `latency_ms` | Total time taken |

Error responses: `401` wrong or missing API key, `422` invalid question
(3-500 characters), `429` rate limit reached, `503` the answer model is
unavailable or rate limited.

## Configuration

Settings are read from `.env` (a template with every setting is in
`.env.example`). Anything you leave out uses the default shown. After changing
`.env`, run `docker compose up -d --force-recreate api`.

| Setting | Default | Meaning |
|---|---|---|
| `GROQ_API_KEY` | none | **Required.** Key for the answer model |
| `GENERATION_MODEL` | none | **Required.** Model name as listed in the Groq console |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Embedding model (also baked into the image) |
| `RERANK_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Reranker (also baked into the image) |
| `RERANK_CANDIDATES` | `20` | How many candidates the reranker looks at |
| `QDRANT_COLLECTION` | `ncd_chunks` | Collection name |
| `QDRANT_URL` | set by Docker Compose | Qdrant server address. The deployed service gets the Qdrant Cloud address |
| `QDRANT_API_KEY` | empty | Needed only for Qdrant Cloud. Never saved in `.env` for the cloud database |
| `QDRANT_PATH` | `./qdrant_data` | Local-folder mode, used only when no `QDRANT_URL` is set |
| `CHUNK_SIZE` / `MIN_CHUNK_SIZE` / `CHUNK_OVERLAP` | `800` / `500` / `100` | Chunking, in tokens |
| `TOP_K` | `5` | Chunks sent to the answer model |
| `PROMPT_VERSION` | empty | Empty means use `active_version` from `config/prompts.yaml` |
| `API_KEY` | empty | Empty switches authentication off (local use only) |
| `RATE_LIMIT_PER_MINUTE` | `10` | Per client; `0` turns the limit off |
| `LOG_DIR` | `logs` | Where request logs are written |
| `LOG_QUESTIONS` | `true` | `false` logs only each question's length |

If you change `EMBEDDING_MODEL` or `RERANK_MODEL`, update the model download
line in the `Dockerfile` too, or the container will download the new model on
every start.

## Adding or updating documents

1. Copy the PDF into `data/pdfs/`.
2. If it has pages to skip (cover, copyright, contents), add its name and the
   number of opening pages to `SKIP_FIRST_PAGES` near the top of
   `scripts/chunk_pdfs.py`, then run `./dev.sh rebuild`.
3. Run `./dev.sh load`. It clears the local database, re-chunks every PDF,
   re-embeds everything and restarts the API so the keyword index is rebuilt.
4. Run `./dev.sh eval` and compare with your previous results, because new
   documents can push the right page out of the top 5.

The same steps apply after changing any chunking setting. Chunking also drops
tiny cover-page scraps and reference lists, which would otherwise be searchable
noise.

**The cloud database is separate.** To refresh the Qdrant Cloud copy, see
[Loading the cloud database](#loading-the-cloud-database), and then restart the
deployed service (`./aws.sh down`, then `./aws.sh up`) so it rebuilds its
keyword index.

Page numbers in citations are the **PDF viewer's** page numbers, not the
numbers printed on the page.

## Deploying to AWS

The same Docker image that runs locally is deployed as an **Amazon ECS Express
Mode** service on Fargate, which gives it a public HTTPS address, a load
balancer and health checks without hand-built infrastructure. The vector
database is a free **Qdrant Cloud** cluster.

### What gets created

| Piece | Name or setting |
|---|---|
| Region | `ap-southeast-2` (Sydney) |
| Image registry | ECR repository `rag-api`, tag `v1` (built for ARM64) |
| Service | ECS Express Mode service `rag-api` in the `default` cluster, Fargate ARM64, 2 vCPU and 4 GB, exactly one task, health check on `/health`, container port 8000 |
| Secrets | Parameter Store (`SecureString`): `/rag/groq-api-key`, `/rag/qdrant-api-key`, `/rag/api-key` |
| Roles | `ecsTaskExecutionRole` (pulls the image, writes logs, reads only `/rag/*`) and `ecsInfrastructureRoleForExpressServices`. The app itself has no AWS permissions at all |
| Database | Qdrant Cloud free cluster. Two keys: a write key for loading from your laptop, and a **read-only** key for the deployed app |
| Logs | CloudWatch log group `/aws/ecs/default/rag-api-...` |

### Daily commands (AWS)

Sign in first (the session lasts up to 12 hours): `aws login`.

| Command | What it does |
|---|---|
| `./aws.sh status` | Shows what exists on AWS (service, load balancers, Elastic IPs) and says whether anything is billing |
| `./aws.sh up [tag]` | Creates the service from the image in ECR (default tag `v1`). Asks for your Qdrant Cloud address unless `QDRANT_URL_CLOUD` is set, then waits until `/health` answers (5-10 minutes) |
| `./aws.sh ask "..."` | Sends a question to the running service. The API key is read from Parameter Store, so you never type it |
| `./aws.sh down` | Deletes the service, removes a load balancer that Express Mode leaves behind, and finishes with `status` |

Optional settings, given as environment variables: `AWS_REGION` (default
`ap-southeast-2`), `RAG_CPU` (default `2048`, meaning 2 vCPU), `RAG_MEMORY`
(default `4096`, in MB) and `QDRANT_URL_CLOUD`.

A normal session:

```bash
aws login
./aws.sh up
./aws.sh ask "How often should a person with moderate NPDR be re-screened?"
./aws.sh down          # always finish with this
```

To ship a new version: build and push a new tag (see step 3 below), then
`./aws.sh down` and `./aws.sh up v2`. To roll back, bring it up with the old tag.

### Costs: switch it off when you finish

Fargate does not scale to zero, so the service and its load balancer **bill by
the hour for as long as they exist**, whether or not anyone asks a question. A
first two-day test used roughly US$3.50 of the US$100 Free plan credit.

- Always end a session with `./aws.sh down`. A clean finish prints
  **"Nothing billable is running."**
- Check **Billing and Cost Management, then Credits** now and then, and keep a
  budget alert (for example US$10) as a safety net.
- What remains when the service is down costs next to nothing: the image in ECR
  (about 480 MB), the parameters, the IAM roles, and logs.
- Free Qdrant Cloud clusters are suspended after a week without use and deleted
  after four weeks. Use the cluster at least weekly.
- **Never close the AWS account to stop charges.** Delete the resources
  instead. Closing an account locks the sign-in email for 90 days.

<details>
<summary><strong>One-time AWS setup</strong> (open this section the first time)</summary>

Do these once. Replace the text in `<...>` with your own values. Never paste a
key into a file that goes into Git.

**1. Sign in and set the region**

```bash
aws login
aws configure set region ap-southeast-2
aws sts get-caller-identity
```

`aws login` signs you in with the same method you use for the web console, so
no long-term access keys are created.

**2. Create the Qdrant Cloud database**

At cloud.qdrant.io, create a free cluster in the nearest available region and
copy its address. On the cluster's **API Keys** tab, create two keys: `loader`
(manage/write) and `app-readonly` (read-only). Each key is shown only once.

<a id="loading-the-cloud-database"></a>

**Loading the cloud database** (the first time, and after changing documents).
The address and key are typed into the terminal and passed to a single run, so
they are never saved in a file:

```bash
printf 'Qdrant URL: '; read -r QDRANT_URL
printf 'Qdrant loader key: '; read -rs QKEY; echo
docker compose run --rm api python -m scripts.chunk_pdfs
docker compose run --rm \
  -e QDRANT_URL="$QDRANT_URL" \
  -e QDRANT_API_KEY="$QKEY" \
  api python -m scripts.ingest
docker compose run --rm \
  -e QDRANT_URL="$QDRANT_URL" \
  -e QDRANT_API_KEY="$QKEY" \
  api python -m scripts.evaluate        # optional: same results as local?
unset QKEY QDRANT_URL
```

**3. Create the image repository and push the image**

```bash
REGION=ap-southeast-2
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
aws ecr create-repository --repository-name rag-api --region "$REGION" \
  --image-scanning-configuration scanOnPush=true

aws ecr get-login-password --region "$REGION" | \
  docker login --username AWS --password-stdin "$ACCOUNT_ID.dkr.ecr.$REGION.amazonaws.com"

IMAGE="$ACCOUNT_ID.dkr.ecr.$REGION.amazonaws.com/rag-api:v1"
docker build -t "$IMAGE" .
docker image inspect "$IMAGE" --format '{{.Architecture}}'    # must print arm64
docker push "$IMAGE"
```

`aws.sh` creates an **ARM64** service. An Apple silicon Mac builds ARM64 images
by default. On an Intel or Linux x86 machine, add `--platform linux/arm64` to
`docker build` (slow, because it runs through emulation). An image for the wrong
architecture fails on start with `exec format error`.

**4. Store the three secrets in Parameter Store**

```bash
# Groq key, read from .env without printing it
V=$(grep -E '^GROQ_API_KEY=' .env | head -1 | cut -d= -f2-)
aws ssm put-parameter --name /rag/groq-api-key --type SecureString --value "$V" --region "$REGION"; unset V

# Qdrant READ-ONLY key
printf 'Qdrant READ-ONLY key: '; read -rs V; echo
aws ssm put-parameter --name /rag/qdrant-api-key --type SecureString --value "$V" --region "$REGION"; unset V

# The key your own clients send in X-API-Key (generated for you)
KEY=$(python3 -c "import secrets; print(secrets.token_urlsafe(32), end='')")
aws ssm put-parameter --name /rag/api-key --type SecureString --value "$KEY" --region "$REGION"
echo "Your API key for /query (save it in a password manager): $KEY"
unset KEY
```

**5. Create the two IAM roles**

```bash
cat > /tmp/ecs-tasks-trust.json <<'EOF'
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "ecs-tasks.amazonaws.com"},
    "Action": "sts:AssumeRole"
  }]
}
EOF
aws iam create-role --role-name ecsTaskExecutionRole \
  --assume-role-policy-document file:///tmp/ecs-tasks-trust.json
aws iam attach-role-policy --role-name ecsTaskExecutionRole \
  --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy

cat > /tmp/ecs-infra-trust.json <<'EOF'
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "AllowAccessInfrastructureForECSExpressServices",
    "Effect": "Allow",
    "Principal": {"Service": "ecs.amazonaws.com"},
    "Action": "sts:AssumeRole"
  }]
}
EOF
aws iam create-role --role-name ecsInfrastructureRoleForExpressServices \
  --assume-role-policy-document file:///tmp/ecs-infra-trust.json
aws iam attach-role-policy --role-name ecsInfrastructureRoleForExpressServices \
  --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSInfrastructureRoleforExpressGatewayServices

# Let the execution role read only the /rag/* parameters (least privilege)
cat > /tmp/read-rag-params.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": "ssm:GetParameters",
    "Resource": "arn:aws:ssm:${REGION}:${ACCOUNT_ID}:parameter/rag/*"
  }]
}
EOF
aws iam put-role-policy --role-name ecsTaskExecutionRole \
  --policy-name read-rag-parameters \
  --policy-document file:///tmp/read-rag-params.json

rm /tmp/ecs-tasks-trust.json /tmp/ecs-infra-trust.json /tmp/read-rag-params.json
```

The first two policy files use a quoted `EOF` (nothing is substituted). The
third uses an unquoted `EOF` on purpose, so the shell fills in `REGION` and
`ACCOUNT_ID`. Check the stored policy shows your region and account number:

```bash
aws iam get-role-policy --role-name ecsTaskExecutionRole \
  --policy-name read-rag-parameters --query 'PolicyDocument.Statement[0].Resource' --output text
```

**6. Create a default network if the region has none**

```bash
aws ec2 describe-vpcs --region "$REGION" --filters Name=isDefault,Values=true \
  --query "Vpcs[].VpcId" --output text      # if it prints nothing:
aws ec2 create-default-vpc --region "$REGION"
```

**7. Make `aws.sh` runnable and try it**

```bash
chmod +x aws.sh
./aws.sh status        # should say "Nothing billable is running."
./aws.sh up
```

Optional: keep logs for 14 days instead of forever.

```bash
LOG_GROUP=$(aws logs describe-log-groups --region "$REGION" \
  --log-group-name-prefix /aws/ecs/default/ --query 'logGroups[0].logGroupName' --output text)
aws logs put-retention-policy --log-group-name "$LOG_GROUP" --retention-in-days 14 --region "$REGION"
```

</details>

## Prompts

All prompts live in `config/prompts.yaml`, grouped by version (`v1`, `v2`...).
Three prompts make up a version: `answer_system`, `answer_user` and
`retry_feedback`.

- **Never edit a version that has been used for real answers or evaluations.**
- To change a prompt, copy the latest version to a new name, edit the copy,
  and select it with `PROMPT_VERSION=v2` in `.env` or by changing
  `active_version` in the file.
- Every API response, log line and evaluation result records the prompt version
  that produced it, so versions can be compared on the same questions.
- Prompts are baked into the image, so a prompt change needs `./dev.sh rebuild`
  locally, or a new image tag for AWS.

## Citation checks

`app/citations.py` and `app/answering.py` enforce these rules on every answer:

- Citation styles such as `【1†L1-L5】` and `[1, 2]` are normalised to `[1][2]`.
- An answer needs at least one citation, unless it honestly says it could not
  find the answer in the documents.
- Every cited number must refer to a source that exists.
- Every number in the answer must appear in at least one cited source (or in
  the question).
- Paragraphs without a citation are reported as warnings.

A failed check triggers one retry that tells the model what was wrong. A second
failure withholds the answer and returns the retrieved passages instead.

These checks confirm that citations exist and that numbers are grounded. They
do **not** prove that every sentence is a faithful paraphrase of its source.

## Evaluation

`eval/questions.json` holds a hand-written test set of 18 questions: 16 with the
PDF pages that contain each answer and the key facts the answer should include,
and 2 that the documents cannot answer (which must be refused).

```bash
./dev.sh eval                              # retrieval metrics for dense, hybrid and rerank
./dev.sh eval --answers-only --pause 10    # full answers: citation pass rate, key facts, refusals
```

It reports hit@1, hit@5 and MRR, lists the questions whose answer page was not
in the top 5, and saves a JSON result named with the prompt version to
`eval/results/` (not committed to Git). The same script can be pointed at the
cloud database with the `-e` overrides shown in
[Loading the cloud database](#loading-the-cloud-database).

Current baseline (retrieval, 16 answerable questions):

| Mode | hit@1 | hit@5 | MRR |
|---|---|---|---|
| dense | 31% | 69% | 0.46 |
| hybrid | 50% | 75% | 0.60 |
| rerank | 56% | 88% | 0.67 |

Answers run (18 questions, prompt `v1`): 94% passed the citation check on the
first try, 6% (one answer) were withheld, 72% of expected key facts were found
(a crude word match, so some misses are only wording differences), and both
unanswerable questions were refused.

Re-run it after any change to chunking, retrieval, prompts or documents. Gold
pages for new documents are added to the question file by hand; when a "miss"
retrieves a page that really does answer the question, add that page to the
question's `expected` list. The evaluation currently covers the first document
far better than the second, so adding questions for the second is the next
improvement.

## Logs

Each request writes one JSON line to `logs/app.jsonl`: the question, retrieved
and cited pages, status, retries, and the time spent on retrieval and
answering.

```bash
python -m scripts.log_summary
```

prints status rates, latency percentiles, the most-cited pages and the slowest
requests. On AWS, the same lines go to CloudWatch:

```bash
REGION=ap-southeast-2
LOG_GROUP=$(aws logs describe-log-groups --region "$REGION" \
  --log-group-name-prefix /aws/ecs/default/ --query 'logGroups[0].logGroupName' --output text)
aws logs tail "$LOG_GROUP" --since 30m --region "$REGION"
```

## Tests

```bash
conda activate rag
./dev.sh test
```

The tests run in seconds and need no model or network. They cover the API
(with the pipeline replaced by fakes), the citation checks, prompt loading, the
rate limiter, request logging, the choice between a Qdrant server and a local
folder, and the keyword index built from the database.

## Project layout

```
dev.sh                  daily commands for running locally in Docker
aws.sh                  daily commands for the AWS deployment
Dockerfile              the API image, with the models baked in
docker-compose.yml      the qdrant and api services
requirements.txt
.env.example            template for .env (copy it, never commit .env)
config/prompts.yaml     versioned prompts
eval/questions.json     the evaluation test set
app/
  api.py                FastAPI service
  answering.py          generate, check, retry once, or withhold
  citations.py          citation normalising and checks
  generator.py          calls the answer model
  retriever.py          picks dense, hybrid or reranked retrieval
  hybrid.py             dense search + keyword search + fusion
  sparse.py             BM25 keyword index, built from the database at startup
  reranker.py           cross-encoder reranker
  vectorstore.py        Qdrant client and helpers
  embedder.py           embedding model
  loader.py             PDF reading and header cleanup
  chunker.py            token-based chunking
  prompts.py            prompt loading
  ratelimit.py          per-client rate limit
  logging_setup.py      JSON request logs
  config.py             settings from .env
  schemas.py            data types
scripts/                command-line tools: chunk_pdfs, ingest, evaluate,
                        log_summary, ask, search_test, compare_retrieval
tests/                  unit tests
data/pdfs/              your PDFs (not in Git)
```

## Troubleshooting

| Problem | What to do |
|---|---|
| `Docker isn't running` | Open Docker Desktop and wait until it says it is running |
| Port 8000 already in use | `lsof -i :8000`, stop that program (often an old local `uvicorn`), and start again |
| Changes to code, prompts or requirements have no effect | `./dev.sh rebuild` (locally), or push a new image tag and recreate the service (AWS) |
| Changes to `.env` have no effect | `docker compose up -d --force-recreate api` |
| `chunks_indexed` is 0 | The database is empty. Run `./dev.sh load` (or load the cloud database) |
| Answers come from old data after reloading | Restart the API so the keyword index is rebuilt: `docker compose restart api`, or `./aws.sh down` then `./aws.sh up` |
| `429` from `/query` | Your client hit `RATE_LIMIT_PER_MINUTE`. Wait, or raise it |
| `503` with "Groq rate limit reached" | The free tier's limits were reached. The code already waits and retries; try again in a minute |
| `Groq error 404` or "model not found" | `GENERATION_MODEL` doesn't match a model listed in the Groq console |
| A PDF produces no chunks | It's probably a scan. It needs OCR before it can be used |
| `./dev.sh test` fails with "pytest isn't available" | `conda activate rag` first |
| `aws` says the token has expired | Sessions last at most 12 hours. Run `aws login` again |
| `./aws.sh up` says the image isn't in ECR | Build and push that tag (step 3 of the one-time setup) |
| AWS tasks stop at once, logs say `exec format error` | The image architecture doesn't match the service. Rebuild for ARM64 |
| AWS tasks keep restarting and events mention health checks | The models take 30-60 seconds to load. Add a grace period: `aws ecs update-service --cluster default --service rag-api --health-check-grace-period-seconds 300 --region ap-southeast-2` |
| AWS task fails with `ResourceInitializationError` or `AccessDenied` on secrets | Check the policy's resource line (step 5) and that all three parameters exist |
| Task killed with exit code 137 | Out of memory. Start with `RAG_MEMORY=8192 ./aws.sh up` |
| The logs show a Qdrant error on AWS | A mistyped address, or the free cluster was suspended. Open it in the Qdrant console |
| Unsure whether anything is still billing | `./aws.sh status`, then check Billing and Cost Management |

## Security and privacy

- **Never commit `.env`** and never paste your keys into chat or screenshots.
  If a key is exposed, create a new one in the provider's console and delete
  the old one. `.gitignore` only protects files Git is not already tracking
  (`git ls-files | grep .env` should print only `.env.example`).
- Locally, the API and the Qdrant dashboard are bound to `127.0.0.1`, so only
  your own computer can reach them.
- **The deployed service is public.** `/query` needs the API key, but `/health`
  and the `/docs` test page are open. Keep `RATE_LIMIT_PER_MINUTE` set. The
  limiter counts in memory, which is why the service runs exactly one task.
- The deployed app uses a **read-only** Qdrant key and an IAM role that can read
  only the `/rag/*` parameters. It has no other AWS permissions.
- If you sign in to AWS with Google (or GitHub, Apple, Amazon), that account is
  the key to AWS. Keep 2-step verification on and the recovery details current.
- **Questions and the retrieved passages are sent to Groq** to produce each
  answer. Do not put private or patient-identifiable information into this
  system. The corpus is meant to contain general medical knowledge only.
- The deployed service logs only the length of each question
  (`LOG_QUESTIONS=false`). Set it to `false` locally too if other people will
  use it.

## Limitations

- Answers are only as good as the documents and the retrieval. Check
  anything that matters against the source page.
- PDF extraction flattens tables and wide layouts, which can scramble them.
- The reranker was trained on general web search, not medical text.
- The test set is small, so differences of one question are noise.
- The keyword index is built once at startup, so a restart is needed after the
  data changes.
- On AWS, a request can take around 10 seconds, mostly spent retrieving chunks
  on the CPU.
- The free answer-model tier has rate limits, and free Qdrant clusters are
  suspended when unused.

## Sources and licence

The documents are WHO publications on diabetic retinopathy screening in the
South-East Asia Region. Check the licence printed in each document before
sharing it or anything derived from it. For example, `RAG1.pdf` states that it
is available under CC BY-NC-SA 3.0 IGO. The PDFs are not stored in this
repository.

Add a licence for the code before sharing it.