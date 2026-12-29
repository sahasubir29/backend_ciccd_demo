pipeline {
    agent any

    environment {
        DOCKER_IMAGE = "subir/demo-backend"
        IMAGE_TAG = "${env.BUILD_NUMBER}"
    }

    stages {
        stage('Checkout') {
            steps { checkout scm }
        }

        stage('Lint (Ruff)') {
            steps {
                bat 'python -m pip install ruff'
                bat 'ruff check .'
            }
        }
        
        stage('Test Ubuntu SSH Connection') {
            steps {
                withCredentials([
                    sshUserPrivateKey(
                        credentialsId: 'linux-server-ssh',
                        keyFileVariable: 'SSH_KEY',
                        usernameVariable: 'SSH_USER'
                    )
                ]) {
                    bat '''
                        echo Jenkins execution account:
                        whoami

                        echo Fixing private key permissions...

                        icacls "%SSH_KEY%" /inheritance:r
                        icacls "%SSH_KEY%" /grant:r "*S-1-5-18:(R)"

                        echo Checking private key permissions...
                        icacls "%SSH_KEY%"

                        echo Testing Ubuntu SSH...

                        ssh -i "%SSH_KEY%" ^
                            -o BatchMode=yes ^
                            -o StrictHostKeyChecking=accept-new ^
                            %SSH_USER%@172.19.190.88 ^
                            "whoami && hostname && docker ps"
                    '''
                }
            }
        }

        stage('Build & Push Image') {
            when { branch 'master' }
            steps {
                bat "docker build -t ${DOCKER_IMAGE}:${IMAGE_TAG} -t ${DOCKER_IMAGE}:latest ."
                script {
                    try {
                        withCredentials([usernamePassword(credentialsId: 'docker-hub-creds', usernameVariable: 'USER', passwordVariable: 'PASS')]) {
                            bat 'echo %PASS% | docker login -u %USER% --password-stdin'
                            bat "docker push ${DOCKER_IMAGE}:${IMAGE_TAG}"
                            bat "docker push ${DOCKER_IMAGE}:latest"
                        }
                    } catch (Throwable error) {
                        echo "Docker Hub push skipped: Jenkins credential 'docker-hub-creds' is missing or invalid."
                        echo "The backend image remains available locally as ${DOCKER_IMAGE}:${IMAGE_TAG} and ${DOCKER_IMAGE}:latest."
                    }
                }
            }
        }

        stage('Deploy Backend') {
            when { branch 'master' }
            steps {
                // Local deployment on Docker Desktop (for remote Linux server, wrap in sshagent)
                bat """
                    docker network create app-network || exit 0
                    docker stop django-backend || exit 0
                    docker rm django-backend || exit 0
                    docker run -d --name django-backend --network app-network -p 8000:8000 --restart always ${DOCKER_IMAGE}:latest
                """
            }
        }
    }

    post {
        always { cleanWs() }
    }
}
