# Secureboard authenticated DevOps application

## Structure
```text
devops-automation-auth/
  applications/
    frontend/secureboard/   login/register and private task dashboard (HTML/CSS/JS/Nginx)
    backend/secureboard/    Python REST API, password hashing, sessions, PostgreSQL queries
    database/secureboard/   database design notes
  helm/secureboard-chart/   Deployment, NodePort, ClusterIP, StatefulSet, PVC
  haproxy/                  same shared load balancer template
  scripts/secureboard.py    dedicated build, deployment, smoke testing, rollback, cleanup
  scripts/deploy.sh         supports --app secureboard
  argocd/                   optional generic examples
  monitoring/               existing shared dashboard and rules
  Jenkinsfile.secureboard   new Windows pipeline
  tests/test_secureboard.py authentication API unit tests with fake store
```

## Install without disturbing your current applications

Extract this archive in a separate directory first. It contains the full reusable framework plus the new app. Back up or commit current tracked files, stop other jobs, and review/copy the updated files into your existing C:/WS/devops-framework checkout. Keep its .git history and runtime/id and runtime/cluster.json exactly as they are. Do not copy a new runtime identity, do not delete the existing HAProxy, and do not run concurrent deployments. The archive includes only runtime/.gitkeep. The root Jenkinsfile still targets the original Taskboard; use Jenkinsfile.secureboard for this app. If the original repository is absent and there are no framework-owned resources, a clean standalone checkout can be used; change Jenkins customWorkspace if using a different path.

## Deploy locally
Start Docker Desktop, check your native Python, Helm, kubectl, curl and Kind. Default context kind-dev-cluster, network kind. Default StorageClass must be available for the PVC.

```powershell
cd C:\WS\devops-framework
python scripts/framework.py precheck
kubectl --context kind-dev-cluster get sc
python scripts/secureboard.py deploy
python scripts/secureboard.py verify
```

Git Bash equivalent:
```bash
bash scripts/deploy.sh --app secureboard
bash scripts/verify.sh --app secureboard
```

The deployment builds two local images, loads them into your existing Kind nodes, creates df-secureboard and a database credential Secret, installs the dedicated Helm release, discovers the allocated NodePort, refreshes shared HAProxy and verifies health and CRUD. Helm list supports Helm 3 and Helm 4. Other framework routes are preserved; refreshing the shared HAProxy briefly interrupts routed requests. Postgres uses separate 1Gi local storage.

Open http://secureboard.localhost:8086/. Select Create account, choose an ID (3–32 letters/digits/dot/underscore/hyphen) and a unique 12–128 character password. Sign in, add tasks with priority, mark complete/reopen, filter and delete. Sign out and sign in again. Test using two accounts and verify that each sees only its own tasks. No account exists by default.

```bash
kubectl --context kind-dev-cluster -n df-secureboard get pods,svc,pvc
curl -i -H 'Host: secureboard.localhost' http://127.0.0.1:8086/api/health
curl -i -H 'Host: secureboard.localhost' http://127.0.0.1:8086/api/tasks
```

The health route is public; unauthenticated task access must return 401. Registration and login are JSON API mutations; every mutation requires X-Secureboard-Request: 1. The API does not enable cross-origin access. HTTP-only SameSite=Strict cookies carry opaque random sessions; the database stores their hashes, not tokens. Sessions expire after 8 hours and logout revokes them. All task data operations include the authenticated user ID. Password hashing uses PBKDF2-HMAC-SHA256 with 600,000 iterations and a unique 16-byte salt. Failed known-account login attempts lock the account for ten minutes after five consecutive failures. Nginx additionally limits login and registration rates per frontend proxy source, which can be shared in Kubernetes. Do not use real reused passwords in this lab.

The deployment smoke test creates an isolated temporary account and deletes it after the test (if an intermediate failure occurs, the temporary account may remain). Tests exercise authentication and task ownership using a fake data store; live PostgreSQL still needs validation.

## Jenkins pipeline
Commit/push the reviewed changes:
```bash
git add .
git commit -m "Add Secureboard authentication app"
git push origin main
```
New Item > Pipeline > Secureboard-CICD. Definition Pipeline script from SCM. Git > your existing GitHub framework repository > branch */main > Script Path **Jenkinsfile.secureboard**. Agent label kind-windows, custom workspace C:/WS/devops-framework. No Docker Hub credentials needed; native Python on the existing Windows agent uses Docker + Kind image loading. Run Build Now. Stages: Checkout, Precheck and Unit Tests, Build and Load Images, Helm Deployment, Verify Authentication and Full Stack.

## Public access (only after local validation)
Default cookie setting is for local HTTP. **Do not expose the default configuration publicly.** Before a public HTTPS tunnel, create your demo accounts locally, edit helm/secureboard-chart/values.yaml:
```yaml
auth:
  secureCookie: true
  allowRegistration: false
```
Redeploy. Disabling registration skips the automated create-account smoke test but still verifies health and unauthorized access. Test sign-in and logout through HTTPS. Existing sessions may need re-login. The app is intended for local development / restricted demos, not production: no MFA, password recovery, email verification, distributed abuse protection, hardened DB roles, managed backups or independent security audit. PostgreSQL uses a lab-generated credential, and in-cluster traffic is HTTP. Do not use real or sensitive data. Prefer Cloudflare Access or a protected temporary tunnel with an email allowlist and HTTPS, not unrestricted exposure.

On Windows, use a recent cloudflared with the appropriate host header (see Cloudflare official quick tunnel and origin-request docs):
```powershell
cloudflared tunnel --url http://127.0.0.1:8086 --http-host-header secureboard.localhost --allowed-mail YOUR_EMAIL
```
Do not expose PostgreSQL, Jenkins, Kubernetes API or HAProxy stats. Use only the application listener 8086. Restrict tunnel access separately from app authentication. Keep the Windows machine running. Stop the tunnel when finished. Do not use a public login if Secure cookies are not enabled. Revert secureCookie to false only after stopping public exposure for local HTTP testing.

Password-storage guidance: https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html
Session guidance: https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html
CSRF guidance: https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html

## Rollback and cleanup
```bash
helm --kube-context kind-dev-cluster history secureboard -n df-secureboard
bash scripts/rollback.sh --app secureboard --revision 1
bash scripts/cleanup.sh --app secureboard --yes
```
Rollback does not revert DB data. Cleanup retains the Secret and PVC and namespace; account information persists until explicitly deleted or storage is lost. Never delete or recreate the existing cluster. For data reset, after cleanup and only if you accept losing *all Secureboard users and tasks*, delete exact PVC data-secureboard-db-0 and Secret secureboard-db-credentials in df-secureboard. Do not delete the original Taskboard or other namespaces.

## Testing
See TEST-RESULTS.md. No live Docker, Helm, PostgreSQL, Kubernetes or Jenkins available in packaging environment. No user's resources changed. Treat as a practice app.
