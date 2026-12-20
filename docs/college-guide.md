# College portal operations

## Safe source migration
Pause deployments; make a secure backup of the current checkout and runtime. Review git status. After committing or backing up local work, create an isolated branch (git switch -c college-only). Extract the archive to a temporary directory, for example C:\WS\college-recovery\devops-framework. In the existing checkout, preview which tracked source paths are absent from the clean tree:

```powershell
$clean = 'C:\WS\college-recovery\devops-framework'
git ls-files | Where-Object {
  $_ -notlike 'runtime/*' -and -not (Test-Path -LiteralPath (Join-Path $clean $_))
}
```

Review this list; only remove obsolete source paths using git rm -- <reviewed-path>, not user configs or unrelated project files. Merge the extracted files after reviewing differences, excluding .git and runtime. Never use robocopy /MIR, git clean -fdx, or delete the existing checkout. Check git status and git diff --stat before committing. Preserve old Git branches used by running GitOps deployments or existing pipelines. A source cleanup is not a cluster cleanup.

## Verify application
```powershell
kubectl --context kind-dev-cluster -n df-college get pods,svc,pvc
kubectl --context kind-dev-cluster -n df-college get endpointslices
kubectl --context kind-dev-cluster -n df-college logs deployment/college-api
kubectl --context kind-dev-cluster -n df-college logs statefulset/college-db
curl.exe -i -H "Host: college.localhost" http://127.0.0.1:8086/api/health
curl.exe -i -H "Host: college.localhost" http://127.0.0.1:8086/api/results
```
Health should be HTTP 200 with connected database; unauthenticated results should be HTTP 401. Login with two different fictional accounts; results and profiles differ. The API uses authenticated session identity, not client-provided roll query parameters. Login verification uses two demo students and then logs out. Sessions expire after eight hours. Known accounts lock for ten minutes after five failed attempts.

## Rollback
```powershell
helm --kube-context kind-dev-cluster history college -n df-college
python scripts/college.py rollback --revision 1
```
Choose an existing revision with available local images. Rollback does not undo DB data. Never delete the PVC or credentials Secret. The app refuses to regenerate a missing DB Secret when a PVC exists or reset existing students when the original local credentials are missing. No automated backup or restore is provided. Do not use real student data.

## Shared HAProxy
The College frontend NodePort is allocated by Kubernetes. The proxy discovers actual ports for every owned framework service, validates config and recreates only the existing shared proxy service on refresh. Other owned routes remain; a brief interruption is possible. If routing fails, inspect docker logs devops-framework-alb and HAProxy stats at http://127.0.0.1:8406/stats. Manual refresh: python scripts/framework.py refresh. Do not force adoption if ownership mismatch occurs.

## Monitoring
Import monitoring/grafana-dashboard.json using a Prometheus datasource with kube-state-metrics and cAdvisor. The dashboard has a College-specific UID so it will not overwrite an existing shared dashboard. Review monitoring/prometheus-rules.yaml before applying; it requires Prometheus Operator and appropriate rule selectors. Monitoring is optional, never auto-applied by the College deployment.
