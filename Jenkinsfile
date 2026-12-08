// NOTE — container engine is Podman on this VM, not Docker.
// Docker cannot execute containers here (runc setns + libnetwork are
// blocked: nested VM, no NET_ADMIN, no cgroup delegation). Podman +
// crun + --network host works. The Dockerfiles are unchanged and the
// images are Docker-format; on a normal machine `docker build` /
// `docker run` work as the README documents. `podman exec` does NOT
// work here (setns blocked), so seeding is done in the start command
// where needed, and the smoke test curls localhost from the agent.
// Usman Dairy Farm — CI pipeline (GitHub/Jenkins/Docker evidence).
// Stages: Checkout -> Test -> Docker Build -> Smoke Test -> Archive.
// No qa_test.py exists in this repo; the Test stage therefore runs the
// syntax + import check. The full QA suite is test_flow.py (114 checks,
// Flask test client, reseeds the DB first) — run it manually with
// `python3 test_flow.py` (see README.md); it is not wired into this
// pipeline because it rewrites dairyfarm.db.
pipeline {
    agent any

    environment {
        // Proxy for pip/curl on this VM (local forwarding proxy).
        HTTP_PROXY = 'http://127.0.0.1:8888'
        HTTPS_PROXY = 'http://127.0.0.1:8888'
        NO_PROXY = 'localhost,127.0.0.1'
        IMAGE_NAME = 'dairy-farm:latest'
        CONTAINER_NAME = 'dairy-farm-smoke'
    }

    stages {
        stage('Checkout') {
            steps {
                git url: 'file:///home/hatch/workspace/projects/dairy-farm', branch: 'main'
            }
        }

        stage('Test') {
            steps {
                sh 'python3 -m pip wheel --no-cache-dir -w vendor -r requirements.txt'
                // pip install first: `import app` needs Flask/Werkzeug,
                // which a bare Jenkins agent may not have.
                sh '''
                    set -e
                    python3 -m pip install --break-system-packages -r requirements.txt > test.log 2>&1
                    python3 -m py_compile app.py >> test.log 2>&1
                    python3 -c "import app" >> test.log 2>&1
                    echo "syntax + import check passed" >> test.log
                '''
            }
        }

        stage('Image Build') {
            steps {
                sh 'podman build --network host -t dairy-farm:latest .'
            }
        }

        stage('Smoke Test') {
            steps {
                // Podman + --network host: the app answers on
                // http://localhost:5005/ and the smoke test is a plain
                // curl from the agent. No exec into the container.
                sh '''
                    podman rm -f dairy-farm-smoke || true
                    podman run -d --network host --name dairy-farm-smoke dairy-farm:latest
                    for i in $(seq 1 30); do
                        if curl -fs http://localhost:5005/ > /dev/null 2>&1; then
                            echo "UP after ${i}s"
                            break
                        fi
                        sleep 1
                    done
                    curl -f http://localhost:5005/ -o smoke.html || { echo "smoke test FAILED"; podman logs dairy-farm-smoke || true; exit 1; }
                    echo "Smoke test passed: HTTP 200 on /"
                '''
            }
        }

        stage('Archive') {
            steps {
                archiveArtifacts artifacts: 'test.log', fingerprint: true
            }
        }
    }

    post {
        always {
            sh 'podman stop dairy-farm-smoke || true; podman rm dairy-farm-smoke || true'
        }
    }
}
