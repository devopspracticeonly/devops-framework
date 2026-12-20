Optional independent HTTP demo (not a Taskboard dependency). Build and load before deploying:
```bash
docker build -t checkout-api:local applications/checkout-api
kind load docker-image checkout-api:local --name dev-cluster
bash scripts/deploy.sh --app checkout-api
```
The application uses /health and /metrics.
