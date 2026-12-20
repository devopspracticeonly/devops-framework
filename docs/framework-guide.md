# Local DevOps Application Deployment Framework

A reusable, local HTTP application platform for Rohit Patil's Windows Docker Desktop + Kind + Git Bash setup. It uses the **existing** cluster `dev-cluster`, kube context `kind-dev-cluster`, and Docker network `kind`. It never creates/deletes a cluster, modifies kube-proxy, changes your active context, installs monitoring, or modifies your previous alb-demo lab.

## 1. Architecture and safety boundary

```text
Developer --> GitHub --> Jenkins --> Docker image registry
                            |              |
                            +--> Helm -----+--> Kind (df-<application>)
                            | OR
                            +--> Git commit --> Argo CD --> Kind
Browser localhost:8086 --> shared HAProxy (Docker network kind)
   Host: frontend.localhost --> Kind node:allocated NodePort --> Service --> Pods
   Host: checkout.localhost --> Kind node:allocated NodePort --> Service --> Pods
HAProxy statistics: http://127.0.0.1:8406/stats
Existing Prometheus <-- optional ServiceMonitor <-- /metrics endpoint
Existing Grafana <-- existing Prometheus datasource
```

The default listener and stats ports are **8086 and 8406** (loopback only), deliberately different from your previous HAProxy lab (8085/8405). The shared container is named `devops-framework-alb`, never `local-k8s-alb`. Every managed app uses an exclusive namespace `df-APP`, exact Deployment/Service name APP, a persisted random ownership ID, and one controller mode. Do not delete the ignored runtime/id or cluster.json files: they are your local ownership identity. Back them up privately, and use **one persistent checkout** per cluster for manual/Jenkins operations. A fresh checkout does not adopt existing apps. Do not share this ID across unrelated clusters. The state lock applies only to this workspace; avoid concurrent manual and CI updates.

The shared HAProxy is a single local load balancer, not AWS ALB or redundant infrastructure. Refresh validates the generated candidate with HAProxy inside Docker first, then recreates only the framework container. This causes a short interruption to **other apps in this same framework**. It leaves the original lab and unrelated services alone. No TLS/authentication is provided; do not expose these ports externally.

## 2. Prerequisites and first launch

Use a new folder rather than extracting over C:/WS/Argo-CD. Start Docker Desktop. In Git Bash:

```bash
cd /c/WS/devops-framework
kind get clusters
kubectl config get-contexts
kubectl --context kind-dev-cluster get nodes -o wide
docker context show
docker network inspect kind
helm version
python --version
curl --version
bash scripts/precheck.sh
```

Install native Windows Python 3.9+, Helm 3, Docker Compose v2, Kind, kubectl and curl if missing. Native Python on Windows avoids MSYS path rewriting because Docker subprocess arguments do not pass through Git Bash. For manually executed container commands use per-command `MSYS_NO_PATHCONV=1`, not a global setting. For this framework prefer native Python (not WSL or MSYS Python). If the launcher chooses an unexpected interpreter, call `py -3 scripts/framework.py precheck` or native `python scripts/framework.py precheck`.

The scripts use the exact configured context regardless of your current kubectl context. To explicitly select another existing Kind cluster, before first use only:

```bash
export FRAMEWORK_CONTEXT=kind-dev-cluster
export KIND_NETWORK=kind
```

Precheck verifies that Kind, kubeconfig and Docker node names match and every node belongs to the selected Docker network. It also creates a local workspace ID and binding. It does not create Kubernetes resources. Requires permission to list namespaces/services cluster-wide and manage resources only in your new app namespaces and chosen Argo Application.

## 3. Quick start: two independent applications, no Jenkins or registry credentials needed

```bash
bash scripts/deploy.sh --app frontend
bash scripts/deploy.sh --app checkout
bash scripts/verify.sh --app frontend
bash scripts/verify.sh --app checkout
```

These use public nginx:alpine and httpd:2.4-alpine images, two replicas each. Both use / as health check; they return different default web pages.
Open:
- http://frontend.localhost:8086/
- http://checkout.localhost:8086/
- http://127.0.0.1:8406/stats

If your browser does not resolve *.localhost, use the reliable Host header test, or add the desired name to your Windows hosts file explicitly (not required by scripts):

```bash
curl -i -H 'Host: frontend.localhost' http://127.0.0.1:8086/
curl -i -H 'Host: checkout.localhost' http://127.0.0.1:8086/
curl -i http://127.0.0.1:8086/ # expected 404 Unknown-host
kubectl --context kind-dev-cluster get pods,svc -n df-frontend -o wide
kubectl --context kind-dev-cluster get pods,svc -n df-checkout -o wide
```

By default Kubernetes allocates a free NodePort rather than reusing 30085 from your existing lab. The HAProxy generator reads live Service NodePorts and rediscovers actual Kind nodes on every refresh. You do not need one HAProxy per app.

## 4. Deploy your own application

First build or obtain an HTTP container image with a health endpoint that returns exact HTTP 200. For locally built images load into the existing nodes with Kind, specifying a unique image tag (otherwise nodes may reuse cached images).

```bash
docker build -t framework-demo:local applications/checkout-api
kind load docker-image framework-demo:local --name dev-cluster
bash scripts/deploy.sh --app demo
curl -i -H 'Host: demo.localhost' http://127.0.0.1:8086/health
```

The sample Python application has /, /health and /metrics. No external Python dependencies. The other sample applications are useful even if you have not built a custom image.

Generate a values file once for each new app:
```bash
python scripts/new-app.py --app payments --image YOUR_USER/payments --tag 1.0.0 --replicas 3 --container-port 8080 --health-path /health
bash scripts/deploy.sh --app payments
```

Replace YOUR_USER with your actual registry path and make sure that image exists. For a registry image requiring auth, arrange namespace-scoped pull credentials securely and extend the chart's Pod spec with imagePullSecrets; the starter assumes public or Kind-loaded images. Do not store secrets in values or Git.

Configuration lives in applications/APP/values.json (JSON is valid Helm values). Set route.host, replicas, image repository/tag/pullPolicy, container port, service port, optional nodePort (default null), health.path, resource requests/limits via chart defaults or values override. A specific --node-port must be in 30000–32767 and unused; use null unless required. The Kubernetes API ultimately enforces NodePort availability. For custom cluster port ranges adapt validation before use. Hostnames and health paths are intentionally restricted to safe simple values. App name becomes namespace df-APP; do not set namespace manually.

For direct Helm release updates:
```bash
python scripts/update-image.py --app payments --image YOUR_USER/payments --tag 1.0.1
bash scripts/deploy.sh --app payments
bash scripts/history.sh --app payments
```
Alternatively pass a complete alternate values file via `bash scripts/deploy.sh --app payments --values applications/payments/values.json`. This is a Helm upgrade, not a fresh install. The chart uses startup/readiness/liveness probes, rolling update, resource requests/limits, named targetPort and Cluster traffic policy. Helm --atomic automatically handles Kubernetes rollout failure. An HAProxy or end-to-end health failure occurs AFTER Helm success and does not automatically roll back the application, since a shared routing failure may be independent; inspect and explicitly roll back if appropriate.

## 5. GitHub and Argo CD (alternative to direct Helm)

Create a new GitHub repository, push this framework and configure the registry and Argo CD repository access (if private, using Argo CD's repository credentials / UI). Never commit runtime/ or secrets.

```bash
git init
git add .
git commit -m "Initial deployment framework"
git branch -M main
git remote add origin https://github.com/YOUR_USER/devops-framework.git
git push -u origin main
```

Use a fresh app name not previously deployed via Helm, e.g. frontend if not used, or generate a distinct app such as web-gitops. For GitOps demo use a publicly accessible image or Kind-loaded image available to all workers. Modify values before pushing the commit. Confirm Argo CD is installed in argocd and targets this same cluster. The script uses the existing default Argo CD project; the project must permit this repo and destination. For a restricted installation ask an administrator to configure a dedicated project. No changes to global Argo configuration are made. A sample Application YAML is provided as reference only; use the script so the ownership labels are set.

```bash
python scripts/new-app.py --app web-gitops --image nginx --tag alpine --container-port 80 --health-path /
git add applications/web-gitops/values.json
git commit -m "Add GitOps web application"
git push origin main
bash scripts/register-gitops.sh --app web-gitops --repo https://github.com/YOUR_USER/devops-framework.git
bash scripts/wait-gitops.sh --app web-gitops --commit "$(git rev-parse HEAD)"
```

Argo CD creates Deployment/Service from the Helm chart, but does NOT create a Helm release record. The Application points to chart and repo-relative values, selfHeal enabled, prune disabled for safety. The script waits for exact full Git commit Synced and Healthy, refreshes shared HAProxy, and smoke tests. For manual UI sync or external Git changes repeat wait-gitops with the new full commit or wait for Synced/Healthy manually, then `bash scripts/refresh-alb.sh` and verify. Route refresh is not an in-cluster controller or continuous watcher. For unattended GitOps, use the Jenkins integration below or a locally scheduled refresh command on the same checkout. If the application changes host/NodePort, route refresh is essential. Node topology changes also need refresh.

Never run direct Helm deployment/rollback on an Argo-owned app. Do not change mode labels; instead use a different application name.

GitOps rollback: revert the commit that changed values, push to main, allow Argo sync, wait using the new revert commit SHA and verify. Do not use helm rollback:
```bash
git revert BAD_COMMIT_SHA
git push origin main
bash scripts/wait-gitops.sh --app web-gitops --commit "$(git rev-parse HEAD)"
```

## 6. Jenkins CI/CD pipeline

Use a trusted Windows Jenkins agent labeled kind-windows with a configured Git Bash shell for Jenkins sh steps, native Python, Docker CLI/Compose, Kind, kubectl, Helm, curl, Git and Trivy. The agent service account must have access to your Docker Desktop daemon and kubeconfig; a running Jenkins container alone does not grant this. Do not expose Docker socket to untrusted builds. Jenkins and developer scripts should run in the same permanent checkout, or keep all framework management in the persistent Jenkins job workspace. Do not enable workspace wipe/clean on runtime/; avoid using a different branch-specific workspace for the same ownership ID. The pipeline uses Docker Hub, not ECR. Use a public lab image or configure secure pull secrets separately.

1. In Jenkins install Pipeline, Git, Credentials Binding and Git credential binding support.
2. Add Jenkins username/password credential dockerhub-creds (username and Docker Hub access token).
3. If GitOps: add github-write credential (GitHub username and scoped access token with repo write permission). Ensure the configured Jenkins Git tool name is Default or adjust Jenkinsfile.generic.
4. Create a Pipeline from SCM pointing to this GitHub repo main branch and Jenkinsfile.generic. Configure the local trusted agent's Git Bash sh implementation. Use a persistent workspace.
5. Run manually with IMAGE_REPO=yourdockerhubuser/framework-demo and MODE=ci-only first. CI tests config, lints Helm, builds a versioned tag, runs a container health test, scans using Trivy, pushes. High/critical vulnerability or unavailable scan fails the pipeline intentionally. Registry credentials are isolated from your normal CLI config.
6. MODE=helm builds + pushes + applies an alternate values file via Helm; local app df-demo must not be GitOps-owned.
7. MODE=gitops builds + pushes, verifies SCM origin matches GITOPS_REPO exactly, verifies checkout is current main, commits only demo values and pushes non-force. It registers the owned Argo app, waits for that exact revision, regenerates HAProxy and verifies. Use main with write permission; if protected, change CI to open PR and run sync after merge. Set GITOPS_REPO to the exact HTTPS origin. Repository URL parameter cannot include credentials. Disable automatic self-triggering for image update commits or use manual builds; [skip ci] is not a universal Jenkins trigger filter.
8. Use GitHub Actions validate workflow for pull-request chart/unit validation independently; it does not access your local cluster. Never allow public PRs to run the local deployment job.

The supplied Jenkinsfile.generic builds applications/checkout-api; adapt build context for other application source repositories. Start with manual Git Bash deployment before Jenkins configuration. CI integration is not live-tested.

## 7. Prometheus and Grafana

Your existing monitoring stack is not changed automatically. For standard Kubernetes metrics, import monitoring/grafana-dashboard.json in Grafana (Dashboards > New > Import) and select your existing Prometheus datasource. It scopes to df-* namespaces. Requires kube-state-metrics and cAdvisor/kubelet metrics for corresponding panels.

For app metrics, deploy sample demo and set monitoring.enabled=true in its values file ONLY if Prometheus Operator/ServiceMonitor CRD exists. Inspect:
```bash
kubectl --context kind-dev-cluster get crd servicemonitors.monitoring.coreos.com
kubectl --context kind-dev-cluster get prometheus -A -o yaml
```
In values, set monitoring.labels to match your Prometheus serviceMonitorSelector, and ensure its serviceMonitorNamespaceSelector includes df-demo (without this, no scrape). This framework deliberately does not modify those selectors. If you use standalone Prometheus, configure your existing scrape mechanism for the demo HTTP Service with /metrics; the provided ServiceMonitor only works with an operator. Re-deploy demo through its selected controller. Check Prometheus UI > Targets; query demo_up{namespace="df-demo"} and up{namespace="df-demo"}. Some installations relabel differently—adapt dashboard queries. HAProxy health is viewed separately at its existing stats URL; the dashboard does not claim to include HAProxy request metrics. Optional example PrometheusRule requires matching rule selectors and must be reviewed before applying to df-demo. The cleanup script does not delete manually applied alerts.

## 8. Troubleshooting runbook

| Symptom | Check | Action |
|---|---|---|
| Existing cluster not found | kind get clusters; kubectl config get-contexts | exact context, Docker Desktop desktop-linux context, matching cluster |
| NodePort conflict | kubectl get svc -A | use null or unused port; existing alb-demo uses 30085 |
| Readiness failure | kubectl -n df-APP describe pod POD; logs POD | image, port, path, resources |
| HAProxy 503/NOSRV | docker logs --tail 50 devops-framework-alb | check endpoint health, generated port, direct Docker network tests |
| Connection refused on IPv6 | compare curl -4 and curl -6 from Docker network | generator uses resolve-prefer ipv4; verify effective IP |
| Windows container path converted | use MSYS_NO_PATHCONV=1 docker exec ... | native Python handles subprocess paths |
| Unknown host 404 | check Host header and route.host | correct hostname and refresh |
| Argo OutOfSync | inspect Application status, repo and revision | fix desired state, never edit managed deployment manually |
| Metrics No Data | inspect Prometheus Targets and selectors | enable compatible ServiceMonitor or scraping; verify labels |

Diagnostics with current frontend app:
```bash
kubectl --context kind-dev-cluster -n df-frontend get pods,svc,endpointslices -o wide
kubectl --context kind-dev-cluster -n df-frontend describe svc frontend
NODE_PORT=$(kubectl --context kind-dev-cluster -n df-frontend get svc frontend -o jsonpath='{.spec.ports[0].nodePort}')
docker run --rm --network kind curlimages/curl -4 -v --connect-timeout 5 "http://dev-cluster-worker:$NODE_PORT/"
MSYS_NO_PATHCONV=1 docker exec devops-framework-alb cat /usr/local/etc/haproxy/haproxy.cfg
docker logs --tail 50 devops-framework-alb
curl -i -H 'Host: frontend.localhost' http://127.0.0.1:8086/
```

If the direct NodePort works over IPv4 but not IPv6, inspect the generated config for resolve-prefer ipv4. Do not change cluster-wide networking or kube-proxy unnecessarily. If the NodePort fails over IPv4, isolate pod via port-forward, then inspect kube-proxy and networking. If docker port binding fails, another app owns 8086 or 8406; choose alternate ports in docker-compose.yml AND update verification/browser URL in script before starting the framework. Never stop the unrelated container to solve the collision.

## 9. Rollback, clean-up and failover exercises

```bash
bash scripts/history.sh --app frontend
bash scripts/rollback.sh --app frontend --revision 1
bash scripts/verify.sh --app frontend
```
Only if revision 1 exists. Review Helm history; rollback checks proposed route and explicit NodePort conflicts. It then refreshes HAProxy and verifies health. For Argo CD use Git revert instead.

Safely practice an application pod failure by deleting one framework pod using its exact name:
```bash
kubectl --context kind-dev-cluster -n df-frontend get pods -o wide
kubectl --context kind-dev-cluster -n df-frontend delete pod EXACT_FRONTEND_POD_NAME
bash scripts/verify.sh --app frontend
```
Deployment should replace it; use curl repeatedly to observe availability. Do not stop a Kind worker in this shared cluster, because other practice workloads may be affected. For actual node-loss tests use a separate disposable cluster intentionally provisioned outside this framework. The chart does not enforce cross-node replica spread, so two replicas do not guarantee HA against node failure.

Clean up a named application (explicit --yes, only verified owner, controller-specific cleanup):
```bash
bash scripts/cleanup.sh --app frontend --yes
bash scripts/verify.sh --app checkout
```
Namespace remains to protect unrelated/manual resources. Cleanup refreshes the shared proxy; other framework routes remain configured. For GitOps first ensure no external app-of-apps controller will recreate the Application. Remove optional manually applied monitoring objects separately only after verifying their identity. No namespace deletion, no docker prune, no Kind delete. Stop only the framework HAProxy when no longer needed:
```bash
bash scripts/stop-alb.sh
```
Restart with refresh-alb.sh. Keep runtime ownership files; do not extract over a different established framework. If a stale runtime/lock remains after interruption, confirm there is no active operation before removing that directory.

## 10. Tests and limitations

Run portable tests: `python -m unittest discover -s tests -v`. Use `bash -n scripts/*.sh` one script at a time. On your machine also run:
```bash
helm lint helm/application-chart -f applications/frontend/values.json
helm template frontend helm/application-chart -n df-frontend -f applications/frontend/values.json
bash scripts/precheck.sh
bash scripts/deploy.sh --app frontend
bash scripts/deploy.sh --app checkout
bash scripts/verify.sh --app frontend
bash scripts/verify.sh --app checkout
```

See docs/framework-offline-tests.md for the actual packaging-time results. Live Windows, Kubernetes, Helm, HAProxy, CI, Argo CD and monitoring tests require your own environment and are not claimed to have passed. The scripts validate HAProxy syntax at runtime before replacing live config. This is a local learning framework, not a hardened production platform: no TLS, centralized authentication, admission policies, secrets operator, high-availability proxy or continuous reconciliation for Docker routes. Image tags are mutable unless your registry enforces immutability. Test with a disposable app first.
