# Andaaz Se — AWS Setup, IAM, CloudWatch & Cost Protection Guide

This guide covers provisioning and securing the AWS services used by **Andaaz Se**: Amazon S3, Amazon Transcribe, Amazon Bedrock, AWS Lambda, Amazon SNS, Amazon Cognito (optional), IAM least-privilege roles, CloudWatch, and AWS Budgets.

> **Important:** Do NOT embed AWS access keys in frontend code or commit credentials to git. Use IAM execution roles and temporary credentials.

---

## 1. Cost Protection First (AWS Budgets)

Before enabling `TRANSCRIBE_ENABLED=true` or `BEDROCK_ENABLED=true`:

1. Open **AWS Billing and Cost Management -> Budgets -> Create budget**.
2. Choose **Cost budget** (Monthly), set a conservative limit (e.g., `$5.00` or `$10.00`).
3. Configure alerts at **50% actual**, **80% actual**, and **100% forecasted** spend.
4. **Pricing & Free-Tier Assumptions (do not assume free without checking your account):**
   - **Amazon Bedrock:** Pay-per-token (input/output tokens). Not part of AWS Always-Free tier.
   - **Amazon Transcribe:** New AWS accounts include 60 minutes/month for the first 12 months; ~$0.024/min afterward.
   - **Amazon S3:** 5 GB standard storage / 20,000 GET / 2,000 PUT in 12-month free tier; standard rates afterward.
   - **AWS Lambda:** 1M free requests/month and 400,000 GB-seconds/month.
   - **Amazon SNS:** 1,000,000 publishes/month free tier; HTTP/HTTPS deliveries ~$0.60 per million.

---

## 2. Private Amazon S3 Bucket

1. Create a private S3 bucket (e.g. `andaaz-se-family-audio-<env>`) with **Block All Public Access** enabled.
2. Enable **Default Encryption (SSE-S3 or SSE-KMS)**.
3. Configure **Bucket CORS** so the browser can `PUT` presigned uploads and `GET` presigned playback URLs:
   ```json
   [
     {
       "AllowedHeaders": ["Content-Type"],
       "AllowedMethods": ["GET", "PUT"],
       "AllowedOrigins": ["https://your-frontend-domain.pages.dev", "http://localhost:5173"],
       "ExposeHeaders": ["ETag"],
       "MaxAgeSeconds": 300
     }
   ]
   ```
4. Configure an **S3 Lifecycle Rule** to expire incomplete multipart uploads after 1 day and clean up temporary/abandoned `pending/` prefixes after 7 days.

---

## 3. Least-Privilege IAM Policy (Backend & Lambda)

Never attach `AdministratorAccess`. Use scoped policies:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "S3FamilyAudioScoped",
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject", "s3:HeadObject", "s3:DeleteObject"],
      "Resource": "arn:aws:s3:::andaaz-se-family-audio-*/*"
    },
    {
      "Sid": "TranscribeScoped",
      "Effect": "Allow",
      "Action": ["transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob"],
      "Resource": "*"
    },
    {
      "Sid": "BedrockConverseScoped",
      "Effect": "Allow",
      "Action": ["bedrock:InvokeModel"],
      "Resource": "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-3-*"
    },
    {
      "Sid": "CloudWatchLogs",
      "Effect": "Allow",
      "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
      "Resource": "arn:aws:logs:*:*:log-group:/aws/lambda/andaaz-se-*"
    }
  ]
}
```

---

## 4. Asynchronous Audio Pipeline (Lambda + SNS)

1. Deploy `backend/lambda_handlers/audio_pipeline.py` (`handler`) as an AWS Lambda function (Python 3.12 runtime, 256 MB RAM, 30s timeout).
2. Set Lambda environment variables:
   - `ANDAAZ_BACKEND_WEBHOOK_URL=https://<your-backend>/api/v1/audio/sns/transcribe-complete`
   - `ANDAAZ_LAMBDA_SHARED_SECRET=<random-secret-matching-backend>`
3. Subscribe the Lambda (or FastAPI webhook directly) to the Amazon SNS topic receiving Transcribe completion events, and set `SNS_TRANSCRIBE_TOPIC_ARN` on the backend.
4. Configure a **Dead-Letter Queue (SQS)** on the Lambda function for failed events.

---

## 5. CloudWatch Monitoring

The backend emits single-line JSON structured logs and CloudWatch Embedded Metric Format (EMF) metrics via `app/core/observability.py` (`TranscribeJobCompleted`, `TranscribeJobFailed`, `AudioUploadDetected`, `AudioPipelineErrors`) with automatic redaction of tokens, passwords, and API keys.
