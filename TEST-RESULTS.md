# Validation of College-only source archive

## Passed in the packaging environment
- 14 offline Python tests, including student API authentication, record isolation, marks data, password hashing, HAProxy route rendering, ownership guards, namespace and port collision checks, Helm 3/4 release-list arguments, existing DB Secret preservation and missing DB credentials/identity rejection.
- Python bytecode syntax compilation; Bash syntax; JavaScript syntax; JSON and non-templated YAML parsing.
- CLI help dispatch to the College-only entry point and rejection of a different app.
- Verified College frontend/backend source, Helm chart, Jenkinsfile, Compose and HAProxy template are byte-for-byte unchanged from the recovered original. Dockerfiles still reference included files; backend requirements retain the original psycopg[binary]==3.2.6 pin, installed in the image build. The offline tests use a fake student data store.
- No unrelated application source or deployment templates are bundled. Shared service discovery remains generic to preserve routes for other live owned applications.

## Not run
Helm CLI lint/template, Docker image build or pulls, Python dependency installation, PostgreSQL schema/persistence integration, actual Kind deployment and HAProxy reload, browser rendering, Jenkins, GitHub Actions, live Prometheus/Grafana. The packaging environment does not have Docker, Kind, kubectl, Helm or psycopg. Run the README prechecks, Helm lint and deployment on Windows. No live infrastructure was connected to or changed.

The package is a fictional local student management demo, not a security-audited production records system.
