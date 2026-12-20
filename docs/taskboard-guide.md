# Taskboard — a three-tier DevOps application

An original task tracker built for the existing Windows Kind deployment automation framework.
Create, complete, reopen and delete tasks. Records are saved in PostgreSQL and remain after frontend/API restarts.

## Architecture

```text
Browser: taskboard.localhost:8086
  --> existing shared HAProxy (devops-framework-alb)
  --> Kind node : dynamically allocated NodePort
  --> Service taskboard :80
  --> 2 Nginx frontend Pods (HTML/CSS/JavaScript)
       /api/* --> Service taskboard-api:8080 (ClusterIP)
                --> 2 Python REST API Pods
                    --> Service taskboard-db:5432 (internal headless Service)
                        --> PostgreSQL StatefulSet (1 replica)
                            --> PVC data-taskboard-db-0 (1Gi)
```

All resources are in namespace **df-taskboard**. Only the frontend has a NodePort/HAProxy route. Backend/database are internal. Database password is generated on first deployment in a namespace-scoped Secret; never committed to Git. Database and the API are not intended to be publicly exposed. This is a local learning app: no account login, TLS, DB backup automation or database HA.

## 1. Repository layout
Use this consolidated repository as described in the root README.md. Frontend and backend source code live in applications/frontend and applications/backend, the chart lives in helm/taskboard-chart and the deployment script lives in scripts/taskboard.py. No separate taskboard addon folder is required.

## 2. Quick deployment from Git Bash

Start Docker Desktop, then:

```bash
cd /c/WS/devops-framework
bash scripts/precheck.sh
kubectl --context kind-dev-cluster get sc
python scripts/taskboard.py deploy
```

An existing default StorageClass is necessary (for example local-path). If there is no default, choose an available compatible class in helm/taskboard-chart/values.yaml. No storage provisioner is installed by this addon. Ensure laptop has memory/disk capacity and image downloads work.

No file edits or Docker Hub credentials needed for the default setup. The script builds both Docker images with source-hash tags, loads them into your existing Kind nodes, generates a secret (only if absent), installs the Helm release atomically, discovers the allocated frontend NodePort, refreshes the existing framework HAProxy and runs a CRUD smoke test.

Open http://taskboard.localhost:8086/ and use Add task. If the browser does not resolve the name, test with:

```bash
curl -i -H 'Host: taskboard.localhost' http://127.0.0.1:8086/
curl -i -H 'Host: taskboard.localhost' http://127.0.0.1:8086/api/health
curl -s -H 'Host: taskboard.localhost' http://127.0.0.1:8086/api/tasks
```

The health endpoint should return JSON status ok and database connected. The test creates, reads, updates and deletes a temporary task; it doesn't add example permanent data. Your own tasks persist.

## 3. Verify the entire stack

```bash
python scripts/taskboard.py verify
kubectl --context kind-dev-cluster -n df-taskboard get pods,svc,statefulset,pvc -o wide
helm --kube-context kind-dev-cluster list -n df-taskboard
```

Expected: 2 frontend, 2 API and 1 PostgreSQL Pods Ready; a bound 1Gi PVC; one NodePort frontend and internal Services. The chart is sized for a small local lab. Reduce the replica counts in values.yaml if laptop resources are limited. Do NOT change route.host from taskboard.localhost or specify a fixed NodePort without adapting deploy.py, which validates and verifies the default route. Leave database storage settings unchanged after initial installation; StatefulSet PVC settings may be immutable.

HAProxy dashboard: http://127.0.0.1:8406/stats (this is the framework HAProxy, not the original 8085 lab).

## 4. Deploy with Jenkins and GitHub

This is a local-image pipeline (no registry or external cloud needed). Use your already connected Windows Jenkins agent labeled kind-windows, with Python, Docker, Helm, kubectl, Kind, curl and Git on PATH. Use the SAME persistent C:/WS/devops-framework checkout, and do not wipe the ignored runtime/ directory. Stop other framework deployment jobs while running this pipeline.

Commit this addon:
```bash
cd /c/WS/devops-framework
git add .
git commit -m "Add three-tier Taskboard application"
git push origin main
```

In Jenkins:
1. New Item > Pipeline > name Taskboard-CICD.
2. Definition Pipeline script from SCM, SCM Git.
3. Repository URL: your existing devops-framework GitHub repo.
4. Use Git credential if private. Branch */main.
5. Script Path: Jenkinsfile (root).
6. Save and Build Now.

Stages: Checkout -> Precheck and Unit Tests -> Build and Load Images -> Helm Deployment -> Verify Full Stack. This pipeline uses Windows bat and native Python to avoid Git Bash conversion problems. No Docker Hub token is necessary. It checks out the repo in the original framework workspace; commit your changes before running it, don't use untrusted branches, and don't run another deployment simultaneously.

To update application code, change applications/frontend/index.html, styles.css, app.js or applications/backend/app.py, then commit/push and run the job again. Tags are calculated from sources and changed images trigger Kubernetes rolling updates.

The addon intentionally uses direct Helm, not Argo CD, because it manages local image availability and a generated DB Secret. Do not register taskboard in Argo CD or run the root framework deploy.sh --app taskboard: the addon has its own chart. A GitOps variant would need registry-accessible images, Git-tracked desired tags and a separately managed secret/PVC; not included.

## 5. Troubleshooting practice

```bash
kubectl --context kind-dev-cluster -n df-taskboard get events --sort-by=.lastTimestamp
kubectl --context kind-dev-cluster -n df-taskboard logs deployment/taskboard-api --tail=50
kubectl --context kind-dev-cluster -n df-taskboard logs statefulset/taskboard-db --tail=50
kubectl --context kind-dev-cluster -n df-taskboard describe pvc data-taskboard-db-0
docker logs --tail 50 devops-framework-alb
```

- HAProxy 503: check NodePort, frontend readiness/endpoints, proxy stats, IPv4 address selection. The framework regenerates the existing shared container using its preferred IPv4 setting.
- Frontend reachable but /api/* returns 502/503: check backend Service endpoints, Pod logs and PostgreSQL readiness/credentials.
- Database Pending: inspect PVC binding and storage class, resource constraints.
- ImagePullBackOff: verify Docker build and kind load succeeded for exact tag; local tags are not published to Docker Hub.
- Persistence exercise: create a task, restart API, then check UI; database row remains.
```bash
kubectl --context kind-dev-cluster -n df-taskboard rollout restart deployment/taskboard-api
kubectl --context kind-dev-cluster -n df-taskboard rollout status deployment/taskboard-api
python scripts/taskboard.py verify
```

Do not stop Kind nodes for this exercise because other applications are present. Local-path storage is not resilient to permanent loss of its node. The shared HAProxy may briefly interrupt other apps managed by this framework during refresh.

## 6. Rollback and cleanup

```bash
helm --kube-context kind-dev-cluster history taskboard -n df-taskboard
python scripts/taskboard.py rollback --revision 1
python scripts/taskboard.py cleanup --yes
```

Rollback requires that revision and its local images still exist. Helm rolls back application resources, not database data or schema. The application is removed on cleanup, routes refreshed, but PVC and Secret and namespace are intentionally retained. Re-deploying reuses database data. Keep both the PVC and credentials together; if credentials are lost, recover them instead of regenerating a password against the existing database.

For a complete data reset ONLY if you deliberately want to lose all tasks: after cleanup, inspect the retained PVC and Secret, then explicitly delete those two exact resources in df-taskboard with the following command. This may permanently delete database contents:
```bash
kubectl --context kind-dev-cluster -n df-taskboard delete pvc data-taskboard-db-0
kubectl --context kind-dev-cluster -n df-taskboard delete secret taskboard-db-credentials
```

Never delete the existing Kind cluster or namespace for normal cleanup. Do not use the root framework cleanup on this application; use the addon.

## 7. Verification scope

Offline tests exercise the HTTP API using an in-memory test store, validate JavaScript syntax and static configuration, not PostgreSQL itself. The runtime smoke test checks real CRUD through HAProxy -> UI -> API -> PostgreSQL. Docker/Helm/Kind/Jenkins were not available for live testing in the packaging environment. See ../TEST-RESULTS.md.
