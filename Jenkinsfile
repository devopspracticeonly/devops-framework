pipeline {
    agent { label 'kind-windows' }
    options { disableConcurrentBuilds(); skipDefaultCheckout(true); timestamps() }
    parameters {
        string(name: 'IMAGE_REPO', defaultValue: 'YOUR_DOCKERHUB_USER/framework-demo')
        choice(name: 'MODE', choices: ['ci-only', 'helm', 'gitops'], description: 'Choose one controller for df-demo')
        string(name: 'GITOPS_REPO', defaultValue: 'https://github.com/YOUR_USER/devops-framework.git')
    }
    stages {
        stage('Checkout and validate') {
            steps {
                checkout scm
                sh '''
                    set -e
                    python -m unittest discover -s tests
                    helm lint helm/application -f applications/demo/values.json
                    case "$IMAGE_REPO" in YOUR_*|"") echo "Set registry repository"; exit 1;; esac
                    python -c 'import os,re; assert re.fullmatch(r"[a-z0-9][a-z0-9._/-]+",os.environ["IMAGE_REPO"])'
                    git rev-parse --short=12 HEAD > .ci-sha
                '''
                script { env.IMAGE_TAG = readFile('.ci-sha').trim() + '-' + env.BUILD_NUMBER }
            }
        }
        stage('Build and test') {
            steps {
                sh '''
                    set -e
                    docker build -t "$IMAGE_REPO:$IMAGE_TAG" applications/sample-source
                    cid=$(docker run -d "$IMAGE_REPO:$IMAGE_TAG")
                    trap 'docker rm -f "$cid" >/dev/null 2>&1 || true' EXIT
                    for i in 1 2 3 4 5; do
                        if docker exec "$cid" python -c "import urllib.request; assert urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=2).read()==b'Healthy'"; then
                            ok=1; break
                        fi
                        sleep 2
                    done
                    test "${ok:-0}" = 1
                    trivy image --exit-code 1 --severity HIGH,CRITICAL "$IMAGE_REPO:$IMAGE_TAG"
                '''
            }
        }
        stage('Publish') {
            steps {
                withCredentials([usernamePassword(credentialsId: 'dockerhub-creds', usernameVariable: 'REGISTRY_USER', passwordVariable: 'REGISTRY_TOKEN')]) {
                    sh '''
                        set +x
                        set -e
                        # Isolate registry credentials from the operator's normal Docker config.
                        export DOCKER_CONFIG="$(mktemp -d)"
                        trap 'docker logout >/dev/null 2>&1 || true; rm -rf "$DOCKER_CONFIG"' EXIT
                        printf '%s' "$REGISTRY_TOKEN" | docker login -u "$REGISTRY_USER" --password-stdin
                        docker push "$IMAGE_REPO:$IMAGE_TAG"
                    '''
                }
            }
        }
        stage('Helm deployment') {
            when { expression { params.MODE == 'helm' } }
            steps {
                sh '''
                    set -e
                    python scripts/update-image.py --app demo --image "$IMAGE_REPO" --tag "$IMAGE_TAG" --output runtime/ci-values.json
                    bash scripts/deploy.sh --app demo --values runtime/ci-values.json
                '''
            }
        }
        stage('GitOps desired state') {
            when { expression { params.MODE == 'gitops' } }
            steps {
                withCredentials([gitUsernamePassword(credentialsId: 'github-write', gitToolName: 'Default')]) {
                    sh '''
                        set -e
                        # This pipeline must run against the main branch of the GitOps repository itself.
                        test "$(git remote get-url origin)" = "$GITOPS_REPO"
                        git fetch origin main
                        test "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)"
                        python scripts/update-image.py --app demo --image "$IMAGE_REPO" --tag "$IMAGE_TAG"
                        git add applications/demo/values.json
                        git -c user.name=devops-ci -c user.email=devops-ci@example.invalid commit -m "Deploy demo $IMAGE_TAG [skip ci]"
                        git push origin HEAD:main
                    '''
                }
                sh '''
                    set -e
                    bash scripts/register-gitops.sh --app demo --repo "$GITOPS_REPO"
                    bash scripts/wait-gitops.sh --app demo --commit "$(git rev-parse HEAD)"
                '''
            }
        }
    }
    post { always { archiveArtifacts artifacts: '.ci-sha', allowEmptyArchive: true } }
}
