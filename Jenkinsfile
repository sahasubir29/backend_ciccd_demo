
pipeline {
    agent any

    environment {
        DOCKER_IMAGE = "sahasubir29/demo-backend"
        IMAGE_TAG = "${BUILD_NUMBER}"
        UBUNTU_HOST = "172.19.190.88"
    }

    stages {

        stage('Checkout') {
            steps {
                checkout scm
            }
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
                        @echo off

                        icacls "%SSH_KEY%" /inheritance:r
                        icacls "%SSH_KEY%" /grant:r "*S-1-5-18:(R)"

                        ssh -i "%SSH_KEY%" ^
                            -o BatchMode=yes ^
                            -o StrictHostKeyChecking=accept-new ^
                            %SSH_USER%@%UBUNTU_HOST% ^
                            "whoami && hostname && docker ps"

                        if errorlevel 1 exit /b 1
                    '''
                }
            }
        }

        stage('Build Docker Image') {
            when {
                branch 'master'
            }
            steps {
                bat '''
                    docker build ^
                        -t %DOCKER_IMAGE%:%IMAGE_TAG% ^
                        -t %DOCKER_IMAGE%:latest .
                '''
            }
        }


        stage('Diagnose Docker Credentials') {
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: 'docker-hub-creds',
                        usernameVariable: 'DOCKER_USER',
                        passwordVariable: 'DOCKER_PASS'
                    )
                ]) {
                    bat '''
                        @echo off

                        if "%DOCKER_USER%"=="sahasubir29" (
                            echo Username mapping: CORRECT
                        ) else (
                            echo Username mapping: INCORRECT
                        )

                        if defined DOCKER_PASS (
                            echo Password mapping: PRESENT
                        ) else (
                            echo Password mapping: MISSING
                        )
                    '''
                }
            }
        }


        stage('Check Docker Credential Format') {
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: 'docker-hub-creds',
                        usernameVariable: 'DOCKER_USER',
                        passwordVariable: 'DOCKER_PASS'
                    )
                ]) {
                    bat '''
                        @echo off
                        powershell -NoProfile -Command "$p = $env:DOCKER_PASS; Write-Output ('Token length: ' + $p.Length); Write-Output ('Leading/trailing whitespace: ' + ($p -ne $p.Trim()))"
                    '''
                }
            }
        }


        stage('Test Docker Hub Authentication') {
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: 'docker-hub-creds',
                        usernameVariable: 'DOCKER_USER',
                        passwordVariable: 'DOCKER_PASS'
                    )
                ]) {
                    bat '''
                        @echo off
                        echo Testing Docker Hub authentication...

                        powershell -NoProfile -Command "$env:DOCKER_PASS | docker login -u $env:DOCKER_USER --password-stdin"

                        if errorlevel 1 (
                            echo Docker authentication failed.
                            exit /b 1
                        )

                        echo Docker authentication successful.

                        docker logout
                    '''
                }
            }
        }



        // stage('Push Docker Image') {
        //     steps {
        //         withCredentials([
        //             usernamePassword(
        //                 credentialsId: 'docker-hub-creds',
        //                 usernameVariable: 'DOCKER_USER',
        //                 passwordVariable: 'DOCKER_PASS'
        //             )
        //         ]) {
        //             bat '''
        //                 @echo off

        //                 echo Logging in to Docker Hub...

        //                 echo %DOCKER_PASS% | docker login -u %DOCKER_USER% --password-stdin

        //                 if errorlevel 1 (
        //                     echo ERROR: Docker Hub login failed.
        //                     exit /b 1
        //                 )

        //                 echo Docker Hub login successful.

        //                 docker push %DOCKER_IMAGE%:%BUILD_NUMBER%

        //                 if errorlevel 1 (
        //                     echo ERROR: Versioned image push failed.
        //                     docker logout
        //                     exit /b 1
        //                 )

        //                 docker push %DOCKER_IMAGE%:latest

        //                 if errorlevel 1 (
        //                     echo ERROR: Latest image push failed.
        //                     docker logout
        //                     exit /b 1
        //                 )

        //                 echo Both images pushed successfully.

        //                 docker logout
        //             '''
        //         }
        //     }
        // }


        stage('Deploy to Ubuntu') {
            when {
                branch 'master'
            }
            steps {
                withCredentials([
                    sshUserPrivateKey(
                        credentialsId: 'linux-server-ssh',
                        keyFileVariable: 'SSH_KEY',
                        usernameVariable: 'SSH_USER'
                    )
                ]) {
                    bat '''
                        @echo off
                        setlocal

                        if not exist scripts\\deploy-ubuntu.sh (
                            echo ERROR: scripts\\deploy-ubuntu.sh not found.
                            exit /b 1
                        )

                        icacls "%SSH_KEY%" /inheritance:r
                        if errorlevel 1 exit /b 1

                        icacls "%SSH_KEY%" /grant:r "*S-1-5-18:(R)"
                        if errorlevel 1 exit /b 1

                        echo Starting Ubuntu deployment...

                        ssh -i "%SSH_KEY%" ^
                            -o BatchMode=yes ^
                            -o StrictHostKeyChecking=accept-new ^
                            %SSH_USER%@%UBUNTU_HOST% ^
                            "bash -s -- %DOCKER_IMAGE% %BUILD_NUMBER%" ^
                            < scripts\\deploy-ubuntu.sh

                        if errorlevel 1 (
                            echo ERROR: Deployment failed.
                            exit /b 1
                        )

                        echo Deployment script completed.
                    '''
                }
            }
        }
    }

    post {
        success {
            echo "Backend build and deployment completed successfully."
        }

        failure {
            echo "Pipeline failed. Check the failed stage and deployment logs."
        }

        always {
            cleanWs()
        }
    }
}
