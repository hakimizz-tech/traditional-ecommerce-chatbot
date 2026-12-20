# ADR 0003: Deploy on AWS ECS Fargate Instead of EKS

* **Status:** Accepted
* **Date:** 2026-12

## Context

`ecommerce-chatbot` runs as a compact set of stateless Python 3.12 containers in AWS (`af-south-1` default region):

* Web API tasks serving `chatbot.entrypoints.web:app` behind an Application Load Balancer (probed via `/readyz`, which checks Postgres `SELECT 1` and both Valkey instances).
* Queue worker tasks running `chatbot.entrypoints.worker` to long-poll SQS courier and events queues.
* Short-lived operational tasks executing `chatbot.entrypoints.cli` (flow validation, retention purges, courier reconciliation).

The workload does not require Kubernetes-specific primitives such as custom resource definitions (CRDs), DaemonSets, or complex multi-tenant service meshes.

## Decision

Run the containerized services and operational tasks on **AWS ECS Fargate** instead of Amazon EKS.

## Consequences

### Positive

* Eliminates Kubernetes control-plane fees, node-group sizing, AMI patching, CNI tuning, and periodic cluster version upgrades.
* Integrates directly with ALB target-group health checks (`/readyz`), IAM task roles, Secrets Manager/SSM environment injection, SQS scaling metrics, and CloudWatch structured JSON logs.
* Keeps operational focus on application reliability, flow quality, and downstream latency budgets rather than cluster administration.

### Trade-offs

* Task definitions and autoscaling policies are AWS-specific rather than portable Kubernetes manifests.
* Advanced cluster-level tooling (Helm charts, custom operators, Istio/Linkerd) is unavailable without migrating orchestration platforms.
* Because the application follows Twelve-Factor App conventions (environment-driven `config/settings.py`, stateless OCI images, clean SIGTERM shutdown), moving to EKS later remains viable if platform scale warrants it.

## Alternatives Considered

* **Amazon EKS:** Stronger ecosystem portability and flexibility for large multi-team platforms, but imposes disproportionate baseline control-plane cost and ongoing operational overhead for a focused chatbot service.
* **Self-managed Docker on EC2:** Offers lower raw compute rates at steady high utilization, but adds host OS patching, instance failure replacement, and capacity management overhead.
