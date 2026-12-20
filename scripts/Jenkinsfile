pipeline {
    agent {
        node {
            label 'kind-windows'
            customWorkspace 'C:/WS/devops-framework'
        }
    }
    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        timestamps()
    }
    stages {
        stage('Checkout') {
            steps { checkout scm }
        }
        stage('Precheck and Unit Tests') {
            steps {
                bat 'python scripts/framework.py precheck'
                bat 'python -m unittest discover -s tests -v'
                bat 'helm lint helm/taskboard-chart'
            }
        }
        stage('Build and Load Images') {
            steps { bat 'python scripts/taskboard.py build' }
        }
        stage('Helm Deployment') {
            steps { bat 'python scripts/taskboard.py deploy --skip-build' }
        }
        stage('Verify Full Stack') {
            steps { bat 'python scripts/taskboard.py verify' }
        }
    }
    post {
        success { echo 'Taskboard: http://taskboard.localhost:8086/' }
        failure { echo 'See console output; no unrelated workloads will be removed.' }
    }
}
