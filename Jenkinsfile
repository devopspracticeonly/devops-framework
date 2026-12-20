pipeline {
    agent {
        node {
            label 'kind-windows'
            customWorkspace 'C:/WS/devops-framework'
        }
    }
    options { skipDefaultCheckout(true); disableConcurrentBuilds(); timestamps() }
    stages {
        stage('Checkout') { steps { checkout scm } }
        stage('Precheck and Unit Tests') {
            steps {
                bat 'python scripts/framework.py precheck'
                bat 'python -m unittest discover -s tests -v'
                bat 'helm lint helm/college-chart'
            }
        }
        stage('Build and Load Images') { steps { bat 'python scripts/college.py build' } }
        stage('Helm Deployment') { steps { bat 'python scripts/college.py deploy --skip-build' } }
        stage('Verify Student Portal') { steps { bat 'python scripts/college.py verify' } }
    }
    post { success { echo 'College portal: http://college.localhost:8086/ — demo credentials in private local runtime file.' } }
}
