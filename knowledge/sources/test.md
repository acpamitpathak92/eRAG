# The Atlas Manufacturing & Financial Platform (AMFP)
## Enterprise Architecture Knowledge Base
**Version:** 7.4.18  
**Classification:** Internal Use Only  
**Document Type:** Technical Architecture + Operations + Compliance + Incident Knowledge Base + FAQ + Decision Records

---

# Table of Contents

1. Executive Summary
2. Business Context
3. Company Structure
4. Architecture Overview
5. Domain Driven Design
6. Microservices
7. Event Driven Architecture
8. Infrastructure
9. Kubernetes
10. Networking
11. Security
12. Identity
13. Database Strategy
14. Caching
15. Message Queue
16. Search
17. AI Platform
18. RAG Architecture
19. Prompt Engineering
20. LLM Evaluation
21. Cost Optimization
22. Incident Playbooks
23. Disaster Recovery
24. Monitoring
25. Logging
26. Metrics
27. Deployment Strategy
28. Terraform
29. CI/CD
30. Testing
31. Performance
32. Capacity Planning
33. Runbooks
34. Frequently Asked Questions
35. Troubleshooting Matrix
36. Architecture Decision Records
37. Interview Questions
38. Appendix

---

# Executive Summary

Atlas Manufacturing & Financial Platform (AMFP) is a fictional enterprise platform serving manufacturing, banking, healthcare, logistics, insurance, and retail customers.

The platform processes:

- 1.8 billion API requests/day
- 720 million Kafka events/day
- 94TB analytical data
- 18PB object storage
- 2.1 million active users
- 640 microservices
- 28 Kubernetes clusters
- 11 cloud regions
- 3 on-prem datacenters

Technology Stack

| Layer | Technology |
|---------|------------|
| Backend | .NET 8 |
| AI | Python |
| Frontend | React |
| Mobile | Flutter |
| Gateway | Envoy |
| Mesh | Istio |
| Messaging | Kafka + RabbitMQ |
| Cache | Redis |
| Search | Elasticsearch |
| SQL | PostgreSQL |
| Warehouse | Databricks |
| Monitoring | Prometheus |
| Logs | Loki |
| Tracing | Tempo |
| CI | GitLab |
| IaC | Terraform |

---

# Business Domains

The enterprise consists of multiple bounded contexts.

## Manufacturing

Capabilities

- Inventory
- Warehouse
- Production
- Procurement
- Vendor Management
- Shipping
- Packaging

Core aggregates

Inventory
Warehouse
Machine
Shift
Order
Batch
Invoice

---

## Banking

Services

- Current Accounts
- Savings Accounts
- Loan Processing
- Mortgage
- Treasury
- AML
- KYC
- Payments

Important SLA

Availability

99.99%

Maximum transaction latency

250ms

Settlement

T+0

---

## Insurance

Products

- Health
- Motor
- Life
- Travel
- Commercial

---

## Healthcare

Modules

- Patient
- Pharmacy
- Diagnostics
- Appointments
- Claims

---

# Domain Driven Design

Each service owns its own database.

Never perform cross database joins.

Communication

Preferred

Async events

Fallback

REST

Avoid

Shared database

Aggregates

Customer

Properties

CustomerId

Email

Address

Status

Version

CreditLimit

Events

CustomerCreated

CustomerUpdated

CustomerDeleted

CustomerSuspended

---

# Architecture

```
                 Client
                    |
             API Gateway
                    |
         Authentication Layer
                    |
        Service Mesh (Istio)
                    |
      -------------------------
      |      |       |       |
   Order  User   Billing Inventory
      |      |       |       |
 PostgreSQL PostgreSQL PostgreSQL
      |
 Kafka
      |
 Analytics
      |
 Databricks
```

---

# API Standards

Headers

Authorization

Correlation-Id

Trace-Id

Tenant-Id

Accept-Language

Client-Version

Request timeout

30 seconds

Retry

Maximum

3

Backoff

Exponential

Idempotency required

POST Payment

POST Invoice

POST Order

---

# HTTP Status Codes

200 OK

201 Created

202 Accepted

204 No Content

301 Redirect

304 Not Modified

400 Bad Request

401 Unauthorized

403 Forbidden

404 Not Found

409 Conflict

412 Precondition Failed

422 Validation Failed

429 Too Many Requests

500 Internal Server Error

502 Bad Gateway

503 Service Unavailable

504 Gateway Timeout

---

# Authentication

OAuth2

OIDC

JWT

Refresh Tokens

PKCE

Service Accounts

Certificate Authentication

mTLS

Session timeout

15 minutes

Refresh Token

30 days

---

# Authorization

RBAC

ABAC

PBAC

Roles

Admin

Auditor

Developer

Finance

Customer

Support

Operator

---

# Encryption

TLS 1.3

AES-256

RSA-4096

SHA-256

Argon2

PBKDF2

Secrets stored in Vault.

---

# Kubernetes

Objects

Deployment

ReplicaSet

Pod

ConfigMap

Secret

DaemonSet

StatefulSet

Ingress

Service

Persistent Volume

Persistent Volume Claim

Namespace

Horizontal Pod Autoscaler

Vertical Pod Autoscaler

Pod Disruption Budget

Network Policy

---

# Example Deployment

Replicas

6

CPU Request

500m

CPU Limit

2

Memory Request

512Mi

Memory Limit

4Gi

Readiness Probe

5 seconds

Liveness Probe

10 seconds

Startup Probe

30 seconds

---

# Database Strategy

OLTP

PostgreSQL

OLAP

Databricks

Caching

Redis

Search

Elasticsearch

Blob

Azure Storage

Cold Archive

S3 Glacier

---

# PostgreSQL Guidelines

Primary Key

UUID

Foreign Keys

Allowed

Partitioning

Monthly

Indexes

BTree

GIN

GIN Trigram

BRIN

Vacuum

Daily

Analyze

Every 6 hours

---

# Redis

TTL

300 seconds

Cache Aside

Preferred

Write Through

Allowed

Write Behind

Avoid

---

# Kafka

Topics

orders

payments

inventory

customers

audit

notifications

recommendations

pricing

partitions

64

replication factor

3

retention

14 days

compression

zstd

---

# RabbitMQ

Used for

Email

SMS

Push Notification

Delayed Messages

Retries

Dead Letter Queue

Exchange Types

Topic

Direct

Fanout

Headers

---

# Elasticsearch

Primary Shards

5

Replica

1

Refresh Interval

30 seconds

Bulk Size

5000

---

# AI Platform

Supported Models

GPT

Claude

Gemini

Llama

Qwen

DeepSeek

Mistral

Phi

---

# Embedding Models

text-embedding-3-large

bge-large

e5-large

gte-large

nomic-embed

---

# Chunking

Chunk Size

1024

Overlap

150

Maximum Document

20MB

Maximum Pages

5000

---

# Retrieval

Hybrid Search

Enabled

BM25

Enabled

Vector Search

Enabled

Metadata Filter

Enabled

Re-ranking

Enabled

Cross Encoder

Enabled

---

# Prompt Engineering

Rules

Never hallucinate

Always cite

Think step by step internally

Never expose reasoning

Answer from retrieved context

If insufficient context

State uncertainty

---

# LLM Parameters

Temperature

0

Top P

1

Presence Penalty

0

Frequency Penalty

0

Seed

42

Maximum Tokens

4096

---

# Known Issues

Issue

HTTP 429

Root Cause

Rate limiting

Resolution

Retry with exponential backoff

---

Issue

500

Root Cause

Database unavailable

Resolution

Circuit breaker

---

Issue

502

Root Cause

Gateway timeout

Resolution

Increase upstream timeout

---

Issue

Invalid JSON

Root Cause

LLM truncation

Resolution

Use structured output

---

Issue

High Cost

Root Cause

Large context window

Resolution

Better chunking

Caching

Smaller prompts

---

Issue

Hallucination

Root Cause

Poor retrieval

Resolution

Hybrid search

Metadata filtering

Re-ranking

---

Issue

Duplicate Results

Root Cause

Embedding duplication

Resolution

Deduplication

MMR retrieval

---

Issue

Slow Search

Root Cause

Large vector index

Resolution

HNSW tuning

Quantization

---

Issue

Out of Memory

Root Cause

Large batch

Resolution

Reduce concurrency

---

# Monitoring

Metrics

CPU

Memory

Latency

Throughput

Availability

Error Rate

Queue Depth

Consumer Lag

Disk

IOPS

Connections

Cache Hit Ratio

---

# SLO

Availability

99.95

Latency P95

200ms

Latency P99

500ms

Error Budget

0.05%

---

# Alerts

Critical

CPU >95%

Memory >90%

Kafka Lag >100000

Redis Hit <75%

HTTP500 >5%

Disk >90%

Node Down

Certificate Expiry

---

# Incident Severity

SEV1

Production Down

SEV2

Major Feature Broken

SEV3

Minor Feature

SEV4

Cosmetic

---

# Disaster Recovery

RPO

15 minutes

RTO

60 minutes

Backup

Hourly Incremental

Daily Full

Monthly Archive

---

# Deployment

Blue Green

Preferred

Canary

10%

25%

50%

100%

Rollback

Automatic

---

# Git Strategy

main

develop

feature/*

release/*

hotfix/*

---

# CI Pipeline

Stages

Lint

Restore

Build

Unit Test

Integration Test

Mutation Test

Container Build

Security Scan

SAST

DAST

License Scan

Performance Test

Deploy Dev

Deploy QA

Deploy UAT

Deploy Prod

---

# Terraform

Commands

terraform fmt

terraform validate

terraform plan

terraform apply

terraform destroy

terraform graph

terraform output

terraform state list

terraform taint

terraform import

---

# Testing

Unit

Integration

Contract

Performance

Stress

Spike

Chaos

Mutation

Accessibility

Security

Smoke

Regression

Golden Dataset

LLM Evaluation

---

# Performance Targets

P50

45ms

P90

90ms

P95

140ms

P99

220ms

---

# Capacity

Pods

640

Nodes

120

CPU

2800

Memory

14TB

Storage

3PB

---

# FAQ

## Q1

Why does temperature zero still produce different outputs?

Answer

Different routing

Floating point arithmetic

Backend updates

Tool results

Context ordering

Tokenization differences

---

## Q2

Why do embeddings become stale?

Answer

Document updates

Embedding model upgrades

Metadata drift

Deleted files

---

## Q3

Why is BM25 combined with vectors?

Answer

Lexical precision

Semantic similarity

Improved recall

Better ranking

---

## Q4

Why is re-ranking required?

Answer

Embedding similarity alone is insufficient.

Cross encoder improves relevance.

---

## Q5

Why is HNSW preferred?

Answer

Fast Approximate Nearest Neighbor search.

---

## Q6

Why do vector databases consume memory?

Answer

Graph structures

Embeddings

Metadata

Indexes

---

## Q7

What causes API throttling?

Answer

Burst traffic

Shared quotas

Missing retry

Parallel requests

---

## Q8

How can token cost be reduced?

Answer

Smaller prompts

Compression

Caching

Summaries

Chunk optimization

---

## Q9

Why should retries not be infinite?

Answer

Retry storms

Resource exhaustion

Cascading failures

---

## Q10

Difference between timeout and cancellation?

Answer

Timeout is elapsed duration.

Cancellation is external signal.

---

# Architecture Decision Records

ADR-001

Use PostgreSQL instead of SQL Server.

Reason

Open source

Extensions

Partitioning

JSONB

---

ADR-002

Use Kafka instead of RabbitMQ for analytics.

Reason

High throughput

Replay

Partitioning

---

ADR-003

Use RabbitMQ for notifications.

Reason

Delayed delivery

Dead lettering

Priority queues

---

ADR-004

Use Redis.

Reason

Fast cache

Session storage

Distributed locks

---

ADR-005

Use Terraform.

Reason

Version control

Immutable infrastructure

Reviewable changes

---

ADR-006

Use GitLab.

Reason

Integrated CI

Security scanning

Merge approvals

---

ADR-007

Use Hybrid Search.

Reason

Better recall

Reduced hallucination

---

ADR-008

Use Cross Encoder.

Reason

Improved ranking

---

ADR-009

Use Semantic Chunking.

Reason

Context preservation

---

ADR-010

Use Structured Output.

Reason

Valid JSON

Reliable parsing

---

# Troubleshooting Matrix

| Symptom | Cause | Fix |
|----------|------|-----|
|429|Rate limit|Retry|
|500|Database|Reconnect|
|502|Gateway|Increase timeout|
|503|Maintenance|Retry|
|504|Slow backend|Optimize|
|OOM|Large request|Reduce batch|
|Slow Query|Missing index|Create index|
|Cache Miss|TTL expired|Warm cache|
|Duplicate Messages|Retry|Idempotency|
|Lost Events|Consumer crash|Replay|

---

# Interview Questions

Explain

CAP theorem

PACELC

Raft

Paxos

CQRS

Event Sourcing

Saga

Outbox Pattern

Inbox Pattern

Circuit Breaker

Bulkhead

Retry

Timeout

Rate Limiter

Token Bucket

Leaky Bucket

Sliding Window

Bloom Filter

HyperLogLog

CRDT

MVCC

Snapshot Isolation

Serializable Isolation

Repeatable Read

Read Committed

Write Skew

Phantom Read

Dirty Read

Non-repeatable Read

Deadlock

Starvation

Optimistic Locking

Pessimistic Locking

Sharding

Partitioning

Consistent Hashing

Vector Clock

Lamport Clock

HNSW

IVF

PQ

BM25

TF-IDF

Cross Encoder

Bi Encoder

Embedding

Chunking

Hybrid Retrieval

Semantic Search

Knowledge Graph

MCP

A2A

RAG

Agent

Planner

Executor

Reflection

Memory

Tool Calling

Function Calling

Reasoning Models

Streaming

SSE

WebSocket

gRPC

REST

GraphQL

OpenTelemetry

Prometheus

Loki

Tempo

Jaeger

FluentBit

Terraform

Helm

Kustomize

Docker

Kubernetes

Istio

Envoy

NGINX

Azure

AWS

GCP

Databricks

Delta Lake

Unity Catalog

DLT

PySpark

Spark SQL

Lakehouse

Parquet

ORC

Iceberg

Hudi

---

# Appendix

Glossary

ACL

API

ADR

AOT

ANN

AOP

ABAC

RBAC

PBAC

JWT

OIDC

OAuth2

SAML

PKCE

TLS

SSL

AES

RSA

SHA

PBKDF2

Argon2

UUID

ULID

JSON

YAML

XML

CSV

Parquet

ORC

Avro

Protobuf

gRPC

REST

GraphQL

Kafka

RabbitMQ

Redis

PostgreSQL

SQL

NoSQL

MongoDB

Cassandra

ScyllaDB

ClickHouse

Elasticsearch

OpenSearch

Kubernetes

Helm

Docker

Terraform

Git

GitLab

GitHub

Azure

AWS

GCP

Prometheus

Grafana

Loki

Tempo

Jaeger

OpenTelemetry

FastAPI

ASP.NET Core

React

Angular

Vue

Next.js

Python

C#

Java

Go

Rust

TypeScript

JavaScript

PyTorch

TensorFlow

ONNX

CUDA

NCCL

LLM

RAG

MCP

A2A

Agentic AI

Semantic Kernel

LangGraph

LangChain

Haystack

LlamaIndex

BM25

Vector Database

Embedding

Prompt

Completion

Inference

Fine-tuning

LoRA

QLoRA

RLHF

DPO

Evaluation

Guardrails

Hallucination

Grounding

Observability

Reliability

Scalability

Availability

Consistency

Durability

Latency

Throughput

Fault Tolerance

Horizontal Scaling

Vertical Scaling

Elasticity

Backpressure

Autoscaling

Circuit Breaker

Retry

Bulkhead

Timeout

Dead Letter Queue

Outbox

Inbox

Saga

CQRS

Event Sourcing

DDD

SOLID

Clean Architecture

Hexagonal Architecture

Onion Architecture

Microservices

Monolith

Modular Monolith

Service Mesh

Zero Trust

End of Document