# syntax=docker/dockerfile:1.7

FROM node:24-bookworm-slim AS node-runtime
FROM composer:2 AS composer-bin
FROM mlocati/php-extension-installer:2 AS php-ext-installer

FROM php:8.5-cli-bookworm

LABEL org.opencontainers.image.source="https://git.itsup.dk/PhrameCMS/.github" \
      org.opencontainers.image.description="Pre-baked PHP 8.5 CI image for PhrameCMS Forgejo Actions" \
      org.opencontainers.image.licenses="MIT"

# System utilities required by Forgejo Actions, actions/checkout@v7, actions/cache@v6,
# Composer VCS/dist installs, and Infection --git-diff-lines.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        curl \
        git \
        jq \
        libatomic1 \
        libstdc++6 \
        openssh-client \
        patch \
        tar \
        unzip \
        zstd \
    && rm -rf /var/lib/apt/lists/*

# Node.js 24 runtime for JavaScript actions (actions/checkout@v7, actions/cache@v6)
COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node

# Composer v2
COPY --from=composer-bin /usr/bin/composer /usr/bin/composer

# Additional PHP 8.5 extensions needed across PhrameCMS modules
# (mbstring, pdo, pdo_sqlite, json, curl, openssl, sodium, xml, opcache are built into php:8.5-cli-bookworm)
COPY --from=php-ext-installer /usr/bin/install-php-extensions /usr/local/bin/install-php-extensions
RUN install-php-extensions \
        bcmath \
        intl \
        pcov \
        pdo_mysql \
        pdo_pgsql \
        zip \
    && rm -f /usr/local/bin/install-php-extensions

# Standardized CI php.ini defaults
COPY docker/ci-php/8.5/conf.d/99-phrame-ci.ini /usr/local/etc/php/conf.d/99-phrame-ci.ini

ENV COMPOSER_ALLOW_SUPERUSER=1 \
    COMPOSER_NO_INTERACTION=1

# Build-time smoke verification
RUN php -v \
    && php -m \
    && php -r 'foreach (["mbstring","pdo","pdo_sqlite","pdo_pgsql","pdo_mysql","json","pcov","intl","zip","bcmath","sodium"] as $e) { if (!extension_loaded($e)) { fwrite(STDERR, "Missing ext: $e\n"); exit(1); } }' \
    && composer --version \
    && node --version \
    && git --version \
    && zstd --version \
    && unzstd --version
