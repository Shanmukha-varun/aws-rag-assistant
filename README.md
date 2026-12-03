# Ask My Papers: RAG Document Q&A Assistant on AWS

A serverless, console-built **retrieval-augmented generation (RAG)** assistant. Signed-in users ask questions about a library of PDFs and get answers grounded in those documents, with the source passages shown for every answer.

**Live demo:** available on request. The environment is kept paused to avoid idle costs and can be brought back up in about 10 minutes. See the screenshots below for a walkthrough.

## What it does
- Email sign-up with a verification code, then sign-in (Amazon Cognito)
- Natural-language Q&A over PDFs, with **cited source passages** and follow-up questions that keep context
- Answers only from the documents. Out-of-scope questions get an "I can't find this" response instead of an invented answer
- **Guardrails:** prompt-attack and harmful-content filters, denied topics, and PII masking
- Owner-only PDF upload from the page. New files are indexed automatically and the page shows when they're searchable

## Screenshots
Add your images to `docs/` and update the file names below.

| Screen | What it shows |
|---|---|
| ![Sign in](docs/01-sign-in.png) | Email sign-up and sign-in with a verification code |
| ![Answer with sources](docs/02-answer-sources.png) | A grounded answer with expandable source passages |
| ![Out of scope](docs/03-out-of-scope.png) | The assistant declining a question the documents can't answer |
| ![Guardrail block](docs/04-guardrail.png) | A prompt-injection attempt blocked by Bedrock Guardrails |
| ![Upload](docs/05-upload.png) | Owner-only upload with automatic indexing status |
| ![Knowledge Base](docs/06-knowledge-base.png) | Bedrock Knowledge Base with the S3 Vectors store and sync status |
| ![Guardrail config](docs/07-guardrail-config.png) | Content filters, denied topics, and PII settings |
| ![Monitoring](docs/08-monitoring.png) | CloudWatch alarms and the SNS alert topic |
| ![Cost](docs/09-cost.png) | Cost by service (blur the account ID first) |

## Architecture

```mermaid
flowchart LR
    U[User browser] -->|HTTPS| CF[CloudFront]
    CF --> S3F[(S3: static frontend)]
    U -->|sign up / sign in| COG[Cognito user pool]
    U -->|JWT in Authorization header| APIGW[API Gateway HTTP API]
    APIGW -->|JWT authorizer| COG
    APIGW -->|POST /ask| LQ[Lambda: rag-query]
    APIGW -->|POST /upload, GET /sync-status| LA[Lambda: rag-admin]
    LQ -->|RetrieveAndGenerate| KB[Bedrock Knowledge Base]
    LQ -.->|guardrail applied| GR[Bedrock Guardrails]
    KB --> VEC[(S3 Vectors index)]
    KB -->|answer generation| LLM[Amazon Nova 2 Lite]
    KB -->|embeddings| EMB[Titan Text Embeddings V2]
    LA -->|signed upload form| S3D[(S3: PDF documents)]
    U -->|direct upload with signed form| S3D
    S3D -->|ObjectCreated event| LA
    LA -->|StartIngestionJob| KB
    KB -->|reads PDFs| S3D
    LQ & LA --> CW[CloudWatch logs and alarms]
    CW --> SNS[SNS email alerts]
```

## AWS services used
| Area | Services |
|---|---|
| GenAI | Amazon Bedrock Knowledge Bases, Amazon Nova 2 Lite, Titan Text Embeddings V2, Bedrock Guardrails, S3 Vectors |
| Compute and API | Lambda (Python), API Gateway HTTP API with JWT authorizer |
| Auth | Cognito user pool (email sign-up, verification code) |
| Storage and delivery | S3 (private buckets), CloudFront with Origin Access Control |
| Operations | CloudWatch logs and alarms, SNS, IAM, CloudFormation IaC generator |

## Design decisions
- **S3 Vectors instead of OpenSearch Serverless.** OpenSearch Serverless has a high minimum running cost. S3 Vectors is pay-per-use and fits a credit-limited account.
- **Direct-to-S3 uploads with a signed form.** File bytes never pass through Lambda, and file type and size (PDF, 5 MB max) are enforced by S3 itself.
- **Authorization checked server-side.** The page only hides the upload link for non-owners. The `rag-admin` Lambda checks the verified email claim from the JWT and rejects everyone else with a 403.
- **Model is a setting, not code.** The `rag-query` function reads the model ARN from an environment variable, so switching models is a one-line change. The project started with Claude on Bedrock, but access was blocked by a Marketplace payment-instrument check on a free-tier account, so it runs on Amazon Nova instead.
- **Cost controls:** API throttling, 512-token answer cap, 1000-character question cap, budget alerts, Lambda invocation alarm, and short log retention.

## Security
- All S3 buckets are private with Block Public Access on and default encryption. The documents bucket denies non-HTTPS requests.
- CloudFront reads the frontend bucket through Origin Access Control only.
- API routes require a valid Cognito ID token. Unauthenticated calls get a 401 before any Lambda or Bedrock call runs.
- Bedrock Guardrails filter prompt attacks and harmful content, deny medical, legal, and financial advice and attempts to extract the system prompt, and mask personal data.
- **Known limitation:** the `rag-query` execution role uses a broad Bedrock policy (`Resource: "*"`). I wrote a least-privilege version, but cross-region guardrail profiles required extra resource ARNs that weren't obvious up front, so the demo ran on the broader policy. Tightening it is listed under future work.

## Results
Fill these in from your own testing:
- Sample library: [N] PDFs, about [X] MB
- Typical answer time: [X] seconds
- Questions tested: [N], of which [N] answered correctly with the right source
- Out-of-scope questions correctly declined: [N of N]
- Guardrail tests blocked: [N of N] (prompt injection, denied topic)
- **Total cost: $0.00 charged.** About $0.08 of usage in the November 2026 billing period, fully covered by AWS credits (see cost breakdown below)

## Cost breakdown
Taken from the AWS bill for the November 2026 billing period (Nov 1 to Nov 30), covering development, testing, and the demo. Only usage for this project is listed.

| Service | Usage | Cost |
|---|---|---|
| Bedrock: Nova 2 Lite (answer generation) | about 81K input and 11K output tokens | $0.05 |
| Bedrock: Guardrails | 51 text units per policy (topics, content, PII) | $0.03 |
| Bedrock: Titan Text Embeddings V2 | about 66K input tokens | under $0.01 |
| Bedrock: other model tests (Nova Lite, Nova Micro, Gemma) | Playground checks | under $0.01 |
| S3 and S3 Vectors | 57 vector queries, a few MB of storage | $0.00 |
| Lambda | 68 requests, about 36 GB-seconds | $0.00 (free tier) |
| API Gateway (HTTP API) | 84 requests | $0.00 |
| CloudFront | 78 requests, 3 invalidations | $0.00 (free tier) |
| Cognito | 4 monthly active users | $0.00 (free tier) |
| CloudWatch and SNS | Minimal logs, metrics, and alarms | $0.00 (free tier) |
| **Gross usage** | | **about $0.08** |
| AWS credits applied | | -$0.08 |
| **Charged to card** | | **$0.00** |

**Takeaway:** the entire project, including a Knowledge Base, guardrails, and a public sign-up flow, cost under ten cents of credits. The biggest line items were model tokens and guardrail checks, which scale with use. Choosing S3 Vectors over OpenSearch Serverless is what kept the fixed cost near zero. Usage after November 30 appears on the next bill.

## Repository layout
```
frontend/index.html      Single-page app (placeholders for API URL and client ID)
lambdas/rag-query/       Answers questions through the Knowledge Base
lambdas/rag-admin/       Signed uploads, sync status, auto-sync on new PDFs
infra/                   Sanitized CloudFormation record of the architecture
docs/                    Screenshots and diagrams
```

## Configuration
Edit three values near the bottom of `frontend/index.html`:
- `API_URL`: your API Gateway invoke URL plus `/ask`
- `CLIENT_ID`: your Cognito app client ID
- `ADMIN_EMAILS`: emails allowed to see the upload link (lower case). This only controls the page. The Lambda enforces the real permission.

Lambda environment variables:
- `rag-query`: `KB_ID`, `MODEL_ARN`, `GUARDRAIL_ID`, `GUARDRAIL_VERSION`
- `rag-admin`: `DOCS_BUCKET`, `KB_ID`, `DATA_SOURCE_ID`, `ADMIN_EMAILS`

## About the infrastructure template
`infra/rag-assistant-template.yaml` was generated with the CloudFormation IaC generator from the running environment, then sanitized (account ID, emails, and IDs replaced with placeholders). It documents the architecture and is **not** a tested one-click deployment. The Bedrock guardrail and some CloudFront details were configured manually in the console.

## What I learned
- Free-tier accounts restrict some services and model access, and the console error messages usually name the exact missing permission or setting.
- Cross-region inference and guardrail profiles need their own IAM resource ARNs.
- RAG quality depends on the documents. Text-based PDFs index well, and scanned images don't without OCR.
- Public sign-up on a pay-per-call AI endpoint needs rate limits, size caps, and alarms from day one.

## Future work
- Least-privilege IAM for the query role (add the guardrail profile ARNs)
- Per-user daily question limits with DynamoDB
- Sign in with Google through Cognito federation
- Infrastructure as code with a tested CloudFormation or CDK deployment
- OCR for scanned PDFs with Textract
