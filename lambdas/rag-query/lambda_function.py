import json
import os
import boto3

client = boto3.client("bedrock-agent-runtime")

KB_ID = os.environ["KB_ID"]
MODEL_ARN = os.environ["MODEL_ARN"]
GUARDRAIL_ID = os.environ.get("GUARDRAIL_ID")
GUARDRAIL_VERSION = os.environ.get("GUARDRAIL_VERSION", "DRAFT")

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
}


def _response(status, payload):
    return {
        "statusCode": status,
        "headers": CORS_HEADERS,
        "body": json.dumps(payload),
    }


def lambda_handler(event, context):
    # Works for both a direct test event and API Gateway
    try:
        body = event.get("body", event)
        if isinstance(body, str):
            body = json.loads(body or "{}")
    except json.JSONDecodeError:
        return _response(400, {"error": "Invalid JSON body"})

    question = (body.get("question") or "").strip()
    session_id = body.get("sessionId")

    if not question:
        return _response(400, {"error": "Please provide a 'question'."})
    if len(question) > 1000:
        return _response(400, {"error": "Question is too long (max 1000 characters)."})

    generation = {
        "inferenceConfig": {
            "textInferenceConfig": {"maxTokens": 512, "temperature": 0.2}
        }
    }
    if GUARDRAIL_ID:
        generation["guardrailConfiguration"] = {
            "guardrailId": GUARDRAIL_ID,
            "guardrailVersion": GUARDRAIL_VERSION,
        }

    kb_config = {
        "knowledgeBaseId": KB_ID,
        "modelArn": MODEL_ARN,
        "retrievalConfiguration": {
            "vectorSearchConfiguration": {"numberOfResults": 5}
        },
        "generationConfiguration": generation,
    }

    request = {
        "input": {"text": question},
        "retrieveAndGenerateConfiguration": {
            "type": "KNOWLEDGE_BASE",
            "knowledgeBaseConfiguration": kb_config,
        },
    }
    if session_id:
        request["sessionId"] = session_id

    try:
        result = client.retrieve_and_generate(**request)
    except Exception as e:
        print(f"Bedrock error: {e}")
        return _response(500, {"error": "The assistant could not answer right now.", "detail": str(e)})

    sources = []
    for citation in result.get("citations", []):
        for ref in citation.get("retrievedReferences", []):
            uri = ref.get("location", {}).get("s3Location", {}).get("uri", "")
            snippet = ref.get("content", {}).get("text", "")[:300]
            sources.append({"source": uri, "snippet": snippet})

    return _response(200, {
        "answer": result["output"]["text"],
        "sessionId": result.get("sessionId"),
        "sources": sources,
        "blocked": result.get("guardrailAction") == "INTERVENED",
    })
