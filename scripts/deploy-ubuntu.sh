
#!/bin/bash
set -Eeuo pipefail

IMAGE_REPO="$1"
IMAGE_TAG="$2"
NEW_IMAGE="${IMAGE_REPO}:${IMAGE_TAG}"

CONTAINER="django-backend"
NETWORK="app-network"
DEPLOY_DIR="$HOME/django-backend-deploy"
ENV_FILE="$DEPLOY_DIR/backend.env"
BACKUP_CONTAINER="django-backend-previous-${BUILD_NUMBER:-$(date +%s)}"

BACKUP_CREATED=0
NEW_CONTAINER_STARTED=0

echo "Starting deployment of $NEW_IMAGE"

# 1. Prepare deployment directory
mkdir -p "$DEPLOY_DIR"
chmod 700 "$DEPLOY_DIR"

# 2. Extract environment during first deployment
if [ ! -f "$ENV_FILE" ]; then
    echo "First deployment: extracting existing environment."

    docker inspect "$CONTAINER" \
      --format='{{range .Config.Env}}{{println .}}{{end}}' \
      > "${ENV_FILE}.tmp"

    chmod 600 "${ENV_FILE}.tmp"
    mv "${ENV_FILE}.tmp" "$ENV_FILE"
fi

chmod 600 "$ENV_FILE"

# 3. Add Ubuntu IP to Django allowed hosts
python3 - "$ENV_FILE" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
lines = path.read_text().splitlines()

for i, line in enumerate(lines):
    if line.startswith("DJANGO_ALLOWED_HOSTS="):
        key, value = line.split("=", 1)
        hosts = [h.strip() for h in value.split(",") if h.strip()]

        if "172.19.190.88" not in hosts:
            hosts.append("172.19.190.88")

        lines[i] = key + "=" + ",".join(hosts)
        break
else:
    raise SystemExit("DJANGO_ALLOWED_HOSTS not found")

path.write_text("\n".join(lines) + "\n")
path.chmod(0o600)

print("Allowed hosts configuration updated.")
PY

# 4. Pull new image
docker pull "$NEW_IMAGE"

# 5. Validate Python and Django inside the new image
echo "Validating Django configuration inside Docker image..."

docker run --rm \
    --network "$NETWORK" \
    --env-file "$ENV_FILE" \
    --entrypoint /opt/venv/bin/python \
    "$NEW_IMAGE" \
    -c "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); import django; django.setup(); from django.conf import settings; assert '172.19.190.88' in settings.ALLOWED_HOSTS, 'Ubuntu IP missing from ALLOWED_HOSTS'; print('Django configuration OK:', django.get_version())"

echo "Django validation passed."

# 6. Verify existing container
if ! docker inspect "$CONTAINER" >/dev/null 2>&1; then
    echo "Existing container not found. Aborting."
    exit 1
fi

# 7. Rollback function
rollback() {
    echo "Deployment failed. Starting rollback..."

    docker rm -f "$CONTAINER" 2>/dev/null || true

    if [ "$BACKUP_CREATED" -eq 1 ] &&
       docker inspect "$BACKUP_CONTAINER" >/dev/null 2>&1; then

        docker rename "$BACKUP_CONTAINER" "$CONTAINER"
        docker start "$CONTAINER"
        echo "Previous container restored."
    fi
}

# 8. Back up existing container
echo "Backing up existing container..."

docker stop "$CONTAINER"
docker rename "$CONTAINER" "$BACKUP_CONTAINER"
BACKUP_CREATED=1

# 9. Start new container
echo "Starting new backend container..."

if docker run -d \
    --name "$CONTAINER" \
    --network "$NETWORK" \
    -p 8000:8000 \
    --env-file "$ENV_FILE" \
    "$NEW_IMAGE"; then

    NEW_CONTAINER_STARTED=1
else
    rollback
    exit 1
fi

# 10. Health check
echo "Waiting for Django application..."

HEALTHY=0

for i in $(seq 1 30); do
    if python3 - <<'PY'
import urllib.request
import urllib.error
import sys

try:
    response = urllib.request.urlopen(
        "http://127.0.0.1:8000/",
        timeout=5
    )
    status = response.status
except urllib.error.HTTPError as e:
    status = e.code
except Exception:
    sys.exit(1)

sys.exit(0 if 200 <= status < 400 or status == 404 else 1)
PY
    then
        HEALTHY=1
        break
    fi

    echo "Health check attempt $i/30..."
    sleep 2
done

# 11. Rollback if health check fails
if [ "$HEALTHY" -ne 1 ]; then
    echo "Health check failed."
    docker logs --tail 50 "$CONTAINER" || true
    rollback
    exit 1
fi

# 12. Successful deployment
echo "Health check passed."

docker rm "$BACKUP_CONTAINER"
BACKUP_CREATED=0

echo "Deployment completed successfully: $NEW_IMAGE"
