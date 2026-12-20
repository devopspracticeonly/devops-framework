# DevOps Automation — three-tier application repository

Consolidated runnable repository for the existing Windows Docker Desktop Kind cluster dev-cluster, context kind-dev-cluster, Git Bash, Jenkins, Helm, shared HAProxy, GitHub, optional Argo CD and monitoring.

Main application: Taskboard (HTML/CSS/JavaScript + Python REST API + PostgreSQL). Create, complete, reopen and delete persistent tasks.

## Repository structure

```text
devops-automation/
  applications/
    frontend/            Taskboard UI, Nginx config, Dockerfile, generic sample values
    backend/             Python REST API, Dockerfile, requirements
    database/            Database documentation and schema reference
    checkout-api/        Optional independent HTTP sample
    checkout/            Legacy httpd Helm values
    demo/                Legacy generic Python demo Helm values
  helm/
    application-chart/  Reusable single-service chart
      Chart.yaml
      values.yaml
      templates/
        deployment.yaml
        service.yaml
        configmap.yaml
        ingress.yaml
        hpa.yaml
        servicemonitor.yaml
    taskboard-chart/    Full stack (frontend, API, PostgreSQL, PVC)
      Chart.yaml
      values.yaml
      templates/
        frontend.yaml
        backend.yaml
        database.yaml
  haproxy/
    haproxy.cfg.template
  scripts/
    precheck.sh
    discover-cluster.sh
    deploy.sh
    configure-alb.sh
    verify.sh
    rollback.sh
    cleanup.sh
    framework.py
    taskboard.py
    ... other helpers
  argocd/
    applicationset.yaml
    application.example.yaml
  monitoring/
    prometheus-rules.yaml
    grafana-dashboard.json
  tests/
  runtime/              Local generated state, excluded from Git
  docs/
  docker-compose.yml
  Jenkinsfile            Main three-tier pipeline
  Jenkinsfile.generic    Optional original generic CI/GitOps pipeline
  README.md
  TEST-RESULTS.md
```

Generic Helm templates include opt-in ConfigMap (non-secret env variables), Ingress, HPA and ServiceMonitor. Ingress is disabled by default because the main access method is HAProxy. HPA requires metrics-server. ServiceMonitor requires Prometheus Operator. These optional features are not live-tested. Taskboard has a dedicated chart because a single HTTP Deployment chart does not model a three-tier stateful application.

## 1. Install / migrate safely

**Existing framework users (recommended for Rohit):** Keep your current C:/WS/devops-framework repository, runtime/id, runtime/cluster.json, Git history and existing HAProxy. Stop Jenkins jobs and any manual deployments while updating. Extract this ZIP separately, review changes versus your repo, and back up/commit current files before copying the contents of the extracted devops-automation folder into the existing repository. Never delete or replace the contents of runtime/ (this archive contains only .gitkeep). Keep any local app configuration you changed. Existing older filenames may remain; new scripts explicitly use docker-compose.yml and helm/application-chart. The updated root Jenkinsfile now targets Taskboard; the old generic pipeline is available as Jenkinsfile.generic. Existing jobs using root Jenkinsfile will change behavior if you push the new file; use a dedicated Taskboard job and repoint old generic jobs to Jenkinsfile.generic if needed. Do not run old and new pipelines in parallel.

For a clean installation with no previous framework-managed services/container, extract to C:/WS/devops-automation (or C:/WS/devops-framework). If using a different directory, adjust the customWorkspace in Jenkinsfile and Jenkinsfile.generic before using Jenkins. Use only one permanent checkout. If framework resources already exist, a fresh checkout with no runtime ID will refuse to adopt them; do not force it. Preserve existing identity in-place as above.

The original alb-demo HAProxy at 8085/8405 remains separate. This repository uses the framework HAProxy at 8086/8406, namespace df-taskboard, and exact Helm release taskboard. A namespace or shared proxy ownership mismatch stops deployment. No cluster creation/deletion. Shared HAProxy refresh can briefly affect other framework-managed apps. No unrelated deployments are changed.

## 2. One-command deployment

Open Git Bash at your chosen repository root (for current setup):
```bash
cd /c/WS/devops-framework
bash scripts/precheck.sh
kubectl --context kind-dev-cluster get sc
bash scripts/deploy.sh --app taskboard
bash scripts/verify.sh --app taskboard
```

Needs native Windows Python 3.9+, Docker Desktop, Kind, kubectl, Helm, curl, and default StorageClass or an explicitly selected storageClass in helm/taskboard-chart/values.yaml. Internet or cached public images/dependencies required. No Docker Hub credentials or manual file changes necessary for default deployment. Frontend and backend images are built with content tags and loaded into your existing nodes. Secret generated locally; database StatefulSet and 1 GiB PVC deployed; shared HAProxy discovers the actual allocated NodePort and prefers IPv4. App is validated via an end-to-end create/read/update/delete smoke test.

Access http://taskboard.localhost:8086/ and http://127.0.0.1:8406/stats. If browser DNS fails, test:
```bash
curl -i -H 'Host: taskboard.localhost' http://127.0.0.1:8086/api/health
```

Frontend and API have two replicas; PostgreSQL has one. The backend and database are internal services. Only the frontend uses NodePort/HAProxy. See docs/taskboard-guide.md for diagnostics, persistence exercises, and rollback details.

Taskboard code is under applications/frontend and applications/backend. Change it, then run deploy again. For Taskboard replica count and storage settings edit helm/taskboard-chart/values.yaml. Keep default route host and automatically assigned NodePort, or adapt scripts/taskboard.py validation and health check URL first. Changing StatefulSet storage fields after initial deployment may not be accepted.

For a generic single-service app use:
```bash
bash scripts/deploy.sh --app frontend
bash scripts/verify.sh --app frontend
```
This generic sample deploys nginx:alpine, not the Taskboard UI. Its application-specific config is applications/frontend/values.json. The optional applications/checkout-api README shows how to build a separate sample API.

## 3. Jenkins and GitHub

Use existing local-windows-agent with label kind-windows, native Python/Docker/Kind/Helm/Git/curl and access to the same kubeconfig. Start with Git Bash deployment before enabling pipeline.

Commit the repo after review:
```bash
git status
git add .
git commit -m "Consolidate three-tier DevOps application"
git push origin main
```

In Jenkins create a Pipeline from SCM, use your GitHub devops-framework repo, branch */main, and Script Path Jenkinsfile. Use the existing persistent checkout C:/WS/devops-framework. The main pipeline does checkout, unit tests, Helm lint, Docker build and Kind image load, Helm deployment, and full-stack health verification. It uses Windows bat steps and requires no registry token. Do not permit untrusted branch builds on this agent.

The optional Jenkinsfile.generic supports the earlier public-registry/Trivy/GitOps workflow and needs corresponding Jenkins credentials and Git Bash-compatible shell. See docs/framework-guide.md.

## 4. Argo CD / monitoring

Taskboard itself uses direct Helm because its local images and database credentials need orchestration outside Argo. Do not register it with Argo CD. Generic applications can use scripts/register-gitops.sh and scripts/wait-gitops.sh after committing application values to your GitHub repo; the example Application points to helm/application-chart. applicationset.yaml is an optional template only, not applied by the automation: customize repo, explicit applications, matching namespace ownership and project before applying. Do not apply an ApplicationSet that would recreate an existing standalone Application or compete with Helm. Existing Argo CD configuration is untouched.

Import monitoring/grafana-dashboard.json into your existing Grafana and select Prometheus. It uses kube-state-metrics and cAdvisor metrics scoped to df-* applications. Optional monitoring/prometheus-rules.yaml contains Taskboard availability alerts; review and apply only if Prometheus Operator exists, rule namespace/label selectors include df-taskboard and the required metrics are scraped. Prometheus rules and dashboards are not installed automatically. HAProxy health is viewed via stats at port 8406.

## 5. Rollback and cleanup

```bash
helm --kube-context kind-dev-cluster history taskboard -n df-taskboard
bash scripts/rollback.sh --app taskboard --revision 1
bash scripts/cleanup.sh --app taskboard --yes
```

Rollback requires revision and retained images, does not undo DB contents. Cleanup retains namespace, PVC and database Secret. Keep PVC and Secret together. No deletion of unrelated namespaces or cluster. For explicit database data reset see docs/taskboard-guide.md.

## 6. Verification scope

12 offline unit tests passed (framework routing/guards and Taskboard REST API with a fake store). JavaScript syntax and Bash/Python syntax checked. Docker, Helm, live Kubernetes, PostgreSQL, Jenkins, Argo CD, Prometheus and Grafana were unavailable for end-to-end verification. See TEST-RESULTS.md. This is a local lab, not production security or HA.

## 7. New authenticated application: Secureboard

Secureboard is a separate three-tier application, not an upgrade of the original Taskboard. It has its own namespace df-secureboard, route secureboard.localhost, PostgreSQL PVC, database secret, and Jenkinsfile.secureboard. Existing Taskboard source and release remain unchanged. User IDs are normalized to lowercase; passwords are salted PBKDF2-HMAC-SHA256 hashes. Registration, login/logout, task creation, completion, deletion, priority and account-private access are included. No demo passwords are hardcoded.

See [Secureboard deployment and authentication guide](docs/secureboard-guide.md).

```bash
bash scripts/precheck.sh
bash scripts/deploy.sh --app secureboard
bash scripts/verify.sh --app secureboard
```

Open http://secureboard.localhost:8086/ and create your account. For Jenkins, create a separate pipeline using Script Path Jenkinsfile.secureboard, keeping the existing Taskboard or generic pipeline intact.

The root README above describes the original framework; use the Secureboard guide when deploying the new authenticated app. This release includes a Helm 3/4 version-aware release-list check.
