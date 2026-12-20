# Packaging verification

Verified in the provided Linux build workspace (Python 3.12). No connection was made to Rohit's Windows machine or Kind cluster.

| Check | Result |
|---|---|
| Python unit tests (8) | PASS: multiple host routes, IPv4 preference, unknown-host fallback, duplicate hostname rejection, invalid address/path/port rejection, sample values, namespace ownership/controller guard, NodePort conflict, and filtering foreign routes |
| All Bash scripts parsed with bash -n | PASS |
| Python scripts and sample application compilation | PASS |
| All included JSON files parsed | PASS |
| Static YAML parsed using PyYAML | PASS (does not include Go-templated Helm manifests) |
| Sample HTTP server executed directly on Linux | PASS: /, /health, /metrics |
| Deployment wrapper --help | PASS |
| Helm lint / template, Kubernetes server-side validation | NOT RUN: Helm/kubectl unavailable |
| Docker Compose, actual HAProxy configuration validation, IPv4 health checks | NOT RUN: Docker/HAProxy unavailable |
| Windows Git Bash / native Python compatibility | NOT RUN on Windows |
| Live NodePort allocation, Helm upgrade/rollback and cleanup | NOT RUN: no live cluster |
| Jenkins, registry scan/push and GitHub Actions | NOT RUN: service/credentials unavailable |
| Argo CD registration and exact revision sync | NOT RUN |
| Prometheus scraping, alert and Grafana import | NOT RUN |

The ZIP contains runtime validation and an on-machine smoke-test procedure in README.md. Start with the frontend app and then checkout before adding CI/CD. No actual user's infrastructure changes were made.
