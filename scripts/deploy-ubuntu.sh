
#!/bin/bash

set -Eeuo pipefail

DOCKER_IMAGE="subir/demo-backend"
IMAGE_TAG="${1:?Image tag is required}"

CONTAINER_NAME="django-backend"
NETWORK_NAME="app-network"
ENV_FILE="/home/subir/django-backend.env"
HEALTH_URL="http://127.0.0.1:8000/health/"

NEW_IMAGE="${DOCKER_IMAGE}:${IMAGE_TAG}"
BACKUP_IMAGE="${DOCKER_IMAGE}:rollback-${IMAGE_TAG}"

echo "Starting deployment of ${NEW_IMAGE}"

# Validate environment configuration
if [ ! -f "$ENV_FILE" ]; then
    echo "ERROR: Environment file not found: $ENV_FILE"
    exit 1
fi

# Ensure Docker network exists
docker network inspect "$NETWORK_NAME" >/dev/null 2>&1 || \
    docker network create "$NETWORK_NAME"

# Pull new image
docker pull "$NEW_IMAGE"

# Capture current image for rollback
OLD_IMAGE=""

if docker inspect "$CONTAINER_NAME" >/dev/null 2>&1; then

    OLD_IMAGE=$(docker inspect \
        --format='{{.Config.Image}}' "$CONTAINER_NAME")

    echo "Previous image: $OLD_IMAGE"

    # Keep a local backup tag
    docker tag "$OLD_IMAGE" "$BACKUP_IMAGE"

else
    echo "No existing backend container found."
fi

# Stop and remove old container
docker rm -f "$CONTAINER_NAME" 2>/dev/null || true

# Start new container
start_new_container() {
    docker run -d \
        --name "$CONTAINER_NAME" \
        --network "$NETWORK_NAME" \
        --env-file "$ENV_FILE" \
        -p 8000:8000 \
        --restart always \
        "$NEW_IMAGE"
}

# Rollback function
rollback() {
    echo "Deployment failed. Starting rollback..."

    docker rm -f "$CONTAINER_NAME" 2>/dev/null || true

    if [ -n "$OLD_IMAGE" ]; then

        docker run -d \
            --name "$CONTAINER_NAME" \
            --network "$NETWORK_NAME" \
            --env-file "$ENV_FILE" \
            -p 8000:8000 \
            --restart always \
            "$OLD_IMAGE"

        echo "Rollback completed using $OLD_IMAGE"

    else
        echo "No previous image available for rollback."
    fi
}

# Start deployment
if ! start_new_container; then
    rollback
    exit 1
fi

# Wait for application health
HEALTHY=0

for i in $(seq 1 30); do

    if curl -fsS "$HEALTH_URL" >/dev/null; then
        HEALTHY=1
        break
    fi

    echo "Waiting for Django health check... attempt $i"
    sleep 2

done

if [ "$HEALTHY" -ne 1 ]; then

    echo "Health check failed."

    docker logs --tail 100 "$CONTAINER_NAME" || true

    rollback

    exit 1
fi

echo "Deployment successful!"
echo "Running image: $NEW_IMAGE"

docker ps --filter "name=$CONTAINER_NAME"
