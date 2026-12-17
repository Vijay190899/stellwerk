# ADR-0015: Hosting on k3s at Hetzner with Terraform; training as AWS spot jobs

- **Status:** Proposed (stages 0 and 4)
- **Date:** 2026-12-17

## Context

The collector must run 24/7 now (stage 0 gate: seven days without gaps); later the stream, feature store, API and monitoring need a small cluster. Most German employers prefer data in German data centres; AWS is the cloud most named in core ML postings. Budget: about €15–35 per month for hosting.

## Decision (proposed)

- **Stage 0:** the collector runs as the provided systemd unit on one small Hetzner Cloud VM (CX22 class, Nuremberg or Falkenstein), archive on the VM disk with a nightly `rclone` copy to Hetzner Object Storage. Not yet deployed; see the [runbook](../runbooks/collector.md).
- **Stage 4:** k3s on two or three Hetzner VMs, provisioned with **Terraform** (hcloud provider) and deployed with **Helm** charts for Redpanda, Redis, Feast, the API, Dagster, MLflow, Prometheus and Grafana. GitHub Actions builds images and applies Helm on tags.
- **Training** (GNN sweeps) runs as **AWS Batch on EC2 spot** GPU instances in eu-central-1 (Frankfurt), reading training data from and writing models to S3, with the MLflow registry as the hand-off.

## Alternatives considered

- **All on AWS (EKS).** Rejected: EKS control plane alone costs more than the whole Hetzner budget.
- **Managed Kubernetes elsewhere (GKE Autopilot, Azure AKS).** Rejected: cost, and no German-provider story.
- **Docker Compose on one VM.** Viable for stage 2; k3s is chosen for stage 4 to show rollouts, probes and Helm.
- **Local GPU only.** Kept for development; spot jobs make sweeps reproducible and parallel.

## Consequences

- Positive: German hosting with infrastructure as code; AWS usage that is real and cheap.
- Negative: two providers, two sets of credentials; cross-provider egress for training data (small at these volumes).
- Not yet run: no Terraform, Docker or cloud resource has been created in this repository.

## Links

- [COMPUTE](../COMPUTE.md) · [PLAN](../PLAN.md) · [systemd unit](../../deploy/systemd/stellwerk-collector.service)
