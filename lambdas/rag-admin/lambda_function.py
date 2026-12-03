import json
import os
import re
import time
import uuid

import boto3
from botocore.config import Config

s3 = boto3.client("s3", config=Config(signature_version="s3v4"))
agent = boto3.client("bedrock-agent")

BUCKET = os.environ["DOCS_BUCKET"]
KB_ID = os.environ["KB_ID"]
DS_ID = os.environ["DATA_SOURCE_ID"]
ADMINS = {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}
MAX_BYTES = 5 * 1024 * 1024


def resp(status, payload):
    return {"statusCode": status,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(payload)}


def start_sync():
    # Only one ingestion job can run at a time, so wait and retry if one is active.
    for _ in range(8):
        try:
            job = agent.start_ingestion_job(knowledgeBaseId=KB_ID, dataSourceId=DS_ID)
            print("Started job", job["ingestionJob"]["ingestionJobId"])
            return {"started": True}
        except agent.exceptions.ConflictException:
            print("A sync is already running, retrying in 15s")
            time.sleep(15)
    print("Gave up. Start a manual sync from the console.")
    return {"started": False}


def sync_status():
    jobs = agent.list_ingestion_jobs(
        knowledgeBaseId=KB_ID, dataSourceId=DS_ID,
        sortBy={"attribute": "STARTED_AT", "order": "DESCENDING"}, maxResults=1,
    )["ingestionJobSummaries"]
    if not jobs:
        return resp(200, {"status": "NONE"})
    j = jobs[0]
    return resp(200, {"status": j["status"], "startedAt": j["startedAt"].isoformat()})


def upload(event):
    claims = event["requestContext"]["authorizer"]["jwt"]["claims"]
    email = (claims.get("email") or "").lower()
    if str(claims.get("email_verified")).lower() != "true" or email not in ADMINS:
        return resp(403, {"error": "Uploads are limited to the project owner."})

    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return resp(400, {"error": "Invalid JSON body"})

    name = re.sub(r"[^A-Za-z0-9._-]", "_", str(body.get("filename", "document.pdf")))[:80]
    if not name.lower().endswith(".pdf"):
        return resp(400, {"error": "Only PDF files are allowed."})

    key = f"docs/{uuid.uuid4().hex[:8]}-{name}"
    post = s3.generate_presigned_post(
        Bucket=BUCKET, Key=key,
        Fields={"Content-Type": "application/pdf"},
        Conditions=[["content-length-range", 1, MAX_BYTES],
                    {"Content-Type": "application/pdf"}],
        ExpiresIn=300,
    )
    return resp(200, {"url": post["url"], "fields": post["fields"], "key": key})


def lambda_handler(event, context):
    if "Records" in event:            # S3 trigger: a new PDF landed
        return start_sync()

    route = event.get("routeKey", "")
    try:
        if route == "POST /upload":
            return upload(event)
        if route == "GET /sync-status":
            return sync_status()
    except Exception as e:
        print("Error:", e)
        return resp(500, {"error": "Something went wrong. Try again."})
    return resp(404, {"error": "Not found"})
