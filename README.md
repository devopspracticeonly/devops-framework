# Aster College Student Management Portal

College-only repository recovered from the original project. The fictional student portal uses HTML/CSS/JavaScript and Nginx, Python REST API, PostgreSQL, Docker, Helm, Jenkins, Kubernetes (Kind) and a shared HAProxy. Student sign-in, profile, semester marks, grades, attendance and print marksheet are included. No public registration or admin editing.

## Existing environment (unchanged)
- Checkout: C:\WS\devops-framework
- Kind cluster: dev-cluster; context: kind-dev-cluster; Docker network: kind
- Namespace: df-college; Helm release: college
- App: http://college.localhost:8086/; HAProxy stats: http://127.0.0.1:8406/stats
- Shared Compose project: devops-framework, container devops-framework-alb
- Database Secret: college-db-credentials; PVC: data-college-db-0 (1 GiB)

## Safe migration (existing repository)
1. Pause Jenkins jobs and manual deployments. Back up the entire existing checkout privately (including .git and runtime), and verify an independent PostgreSQL backup if data matters. Do not commit plaintext runtime credentials.
2. Extract this archive to a separate temporary folder. The top-level devops-framework directory contains the complete clean source tree. Do not run it from that temporary directory against the existing cluster.
3. In the original checkout, inspect git status and save your work. Use a new branch such as college-only so existing pipelines/GitOps consumers of the old branch can still use their current source. Do not point those consumers at the clean branch.
4. Compare the extracted source against the original checkout. Copy the clean source into the existing checkout, preserving .git, runtime and any local configuration you need. Remove obsolete tracked source files only after reviewing them. Copying over a folder does not remove stale files; see docs/college-guide.md for a safe review command. Do not use a mirror, destructive checkout, or git clean -fdx.
5. Keep runtime/id, runtime/cluster.json and runtime/college-demo-credentials.json exactly as before. The archive ships only runtime/.gitkeep. Never delete the cluster, namespaces, PVCs or DB Secrets. Precheck refuses existing framework resources with a missing identity and rejects foreign ownership. The shared proxy discovers all owned live applications rather than just College. A refresh may briefly interrupt routes using that proxy.

## Deploy (PowerShell)
```powershell
cd C:\WS\devops-framework
kind get clusters
kubectl --context kind-dev-cluster get nodes
kubectl --context kind-dev-cluster get storageclass
python scripts/framework.py precheck
python -m unittest discover -s tests -v
helm lint helm/college-chart
python scripts/college.py deploy
python scripts/college.py verify
```
Docker Desktop, native Python 3.9+, Kind, kubectl, Helm 3/4, curl and a default storage class are required. Network or cached images are required for Docker pulls/dependencies. The scripts build and load content-tagged images; the existing chart, release, credentials and database schema are unchanged. Helm uses atomic upgrade; existing student passwords and marks are not replaced. First deployment provisions three fictional accounts.

Git Bash equivalents:
```bash
bash scripts/precheck.sh
bash scripts/deploy.sh --app college
bash scripts/verify.sh --app college
```

## Login
http://college.localhost:8086/
```powershell
Get-Content runtime\college-demo-credentials.json
```
CS24001, CS24002 and CS24003 use separately generated passwords. Keep this file private. This is a local demo; do not enter real student data or expose it publicly.

## Jenkins
Use the existing Windows agent label kind-windows and customWorkspace C:/WS/devops-framework. Pipeline script from SCM, existing Git repository, branch */college-only (or a dedicated repository branch with no other consumers), Script Path Jenkinsfile. Review and commit source changes before building. Do not enable destructive workspace cleanup or concurrent manual operations. Stages: Checkout, Precheck and Unit Tests, Build and Load Images, Helm Deployment, Verify Student Portal.

## Source layout
- applications/frontend/college: website assets and Nginx image
- applications/backend/college: Python API, data fixture and image
- applications/database/college: schema documentation (schema initialized by API)
- helm/college-chart: frontend, backend, database and values
- scripts: College deployment, shared routing, discovery, verification and rollback
- haproxy and docker-compose.yml: reusable existing shared proxy
- monitoring: optional College-scoped Grafana dashboard and PrometheusRule
- tests: isolated API and infrastructure guard tests
- runtime: private persistent local state, ignored by Git
- docs: detailed instructions; .github/workflows: offline validation

College is deployed directly via Helm; no Argo CD manifests included to avoid dual ownership. This package does not offer namespace deletion, DB reset or shared proxy shutdown operations. See docs/college-guide.md and TEST-RESULTS.md.
