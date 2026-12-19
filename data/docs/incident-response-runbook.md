---
id: doc-incident-runbook
title: Production Incident Response Runbook
allowed_roles: [engineer, admin]
classification: confidential
---
# Production Incident Response Runbook

## Severity levels
SEV1 means a full outage of the customer-facing API or data loss; SEV2 means a major feature is degraded for many customers; SEV3 means a minor bug with a workaround. SEV1 incidents page the on-call engineer and the engineering manager immediately.

## First 15 minutes
Acknowledge the page within 5 minutes. Open an incident channel named inc-YYYYMMDD-short-name, assign an incident commander, and post the first status update within 15 minutes. Check the Grafana "API golden signals" dashboard for latency, error rate and saturation.

## Rollback
If the incident started after a deploy, roll back first and investigate later. Run the rollback job "deploy-rollback" in the CI pipeline with the previous release tag. Database migrations are never rolled back automatically; ask the database owner before reverting a migration.

## After the incident
Write a blameless postmortem within 3 working days for every SEV1 and SEV2. The postmortem lists the timeline, root cause, impact and action items with owners.
