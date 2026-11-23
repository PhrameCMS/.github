#!/busybox/sh
set -eu

export DOCKER_CONFIG="$(pwd)/.kaniko-docker"

if [ "${SHOULD_PUSH:-false}" = "true" ]; then
  exec /kaniko/executor \
    --dockerfile="$(pwd)/docker/ci-php/8.5/Dockerfile" \
    --context="dir://$(pwd)" \
    --destination="${SHA_TAG}" \
    --destination="${IMAGE_TAG}" \
    --compressed-caching=false \
    --cleanup
else
  exec /kaniko/executor \
    --dockerfile="$(pwd)/docker/ci-php/8.5/Dockerfile" \
    --context="dir://$(pwd)" \
    --no-push \
    --compressed-caching=false \
    --cleanup
fi
