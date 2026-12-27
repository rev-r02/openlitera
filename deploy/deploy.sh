#!/usr/bin/env bash
#
# Развёртывание NDL Research на прод-сервере (Ubuntu + Docker + Certbot).
# Домен по умолчанию — openlitera.ru (обслуживаются и openlitera.ru, и
# www.openlitera.ru); другой домен задаётся через --domain.
#
# Запуск из клона репозитория:
#   sudo deploy/deploy.sh
#
# Репозиторий: https://github.com/rev-r02/openlitera (ветка main)
#
# Запуск без клона (скрипт скачивается из репозитория):
#   curl -fsSL https://raw.githubusercontent.com/rev-r02/openlitera/main/deploy/deploy.sh \
#     | sudo bash -s -- --repo-url https://github.com/rev-r02/openlitera.git
#
# Повторный запуск обновляет код и перезапускает сервисы; данные в $NDL_DATA_DIR
# (по умолчанию <каталог проекта>/data) сохраняются.
#
# Что делает:
#   1. получает код из git (клон или git fetch + reset --hard) и берёт из него
#      docker-compose.prod.yml;
#   2. создаёт .env.prod с админским токеном (chmod 600) и каталоги данных;
#   3. собирает и поднимает контейнеры (api, web, redis);
#   4. ставит конфиг nginx на хост: TLS-терминация сертификатом Certbot,
#      прокси на http://127.0.0.1:8080;
#   5. добавляет хук Certbot, чтобы продление сертификата перечитывало nginx.
#
set -Eeuo pipefail

# ── Параметры (можно задать аргументами или переменными окружения) ──

REPO_URL="${NDL_REPO_URL:-}"
BRANCH="${NDL_BRANCH:-}"
DOMAIN="${NDL_DOMAIN:-openlitera.ru}"
APP_DIR="${NDL_APP_DIR:-}"
DATA_DIR="${NDL_DATA_DIR:-}"
WEB_PORT="${NDL_WEB_PORT:-8080}"
SKIP_NGINX="${NDL_SKIP_NGINX:-0}"

usage() {
    cat <<'USAGE'
Использование: sudo deploy/deploy.sh [опции]

  --domain DOMAIN    домен приложения (по умолчанию openlitera.ru; нужен для
                     сертификата Certbot и CORS); www.<домен> обслуживается
                     тем же серверным блоком и должен входить в сертификат
  --repo-url URL     URL git-репозитория (нужен, если каталог ещё не клонирован)
  --branch BRANCH    ветка репозитория (по умолчанию — текущая в клоне, иначе main)
  --dir PATH         каталог проекта (по умолчанию каталог клона, иначе /opt/ndl-research)
  --data-dir PATH    каталог данных Redis и заданий харвестинга (по умолчанию <каталог>/data)
  --web-port PORT    порт, на котором web слушает на localhost (по умолчанию 8080)
  --skip-nginx       не трогать nginx на хосте (проксируете вручную)
  -h, --help         эта справка

Те же значения можно передать переменными окружения: NDL_DOMAIN, NDL_REPO_URL,
NDL_BRANCH, NDL_APP_DIR, NDL_DATA_DIR, NDL_WEB_PORT, NDL_SKIP_NGINX.

Внимание: при обновлении кода в существующем клоне выполняется
git fetch + git reset --hard origin/<ветка> — локальные правки в клоне теряются.
USAGE
}

log()  { printf '==> %s\n' "$*"; }
warn() { printf '!!! %s\n' "$*" >&2; }
die()  { printf 'Ошибка: %s\n' "$*" >&2; exit 1; }

# ── Разбор аргументов ──

while [[ $# -gt 0 ]]; do
    case "$1" in
        --domain)    DOMAIN="${2:-}"; shift 2 ;;
        --repo-url)  REPO_URL="${2:-}"; shift 2 ;;
        --branch)    BRANCH="${2:-}"; shift 2 ;;
        --dir)       APP_DIR="${2:-}"; shift 2 ;;
        --data-dir)  DATA_DIR="${2:-}"; shift 2 ;;
        --web-port)  WEB_PORT="${2:-}"; shift 2 ;;
        --skip-nginx) SKIP_NGINX=1; shift ;;
        -h|--help)   usage; exit 0 ;;
        *)           usage; die "неизвестный аргумент: $1" ;;
    esac
done

[[ -n "$DOMAIN" ]] || { usage; die "домен не задан: укажите --domain openlitera.ru"; }
[[ "$DOMAIN" != *"/*"* ]] || die "домен не должен содержать '/'"

# www обслуживаем тем же серверным блоком; сертификат Certbot должен быть
# выпущен на оба имени (apex и www).
DOMAINS="$DOMAIN www.$DOMAIN"

# ── Проверки окружения ──

require() {
    command -v "$1" >/dev/null 2>&1 || die "не найдена команда '$1'. $2"
}
require docker "Установите Docker: https://docs.docker.com/engine/install/ubuntu/"
require git "Установите git: apt-get install -y git"
require curl "Установите curl: apt-get install -y curl"
docker compose version >/dev/null 2>&1 || die "нужен Docker Compose v2 (плагин docker compose)"

[[ $EUID -eq 0 ]] || die "запустите через sudo: нужен доступ к /etc/nginx и /etc/letsencrypt"

# ── Каталог проекта ──

SELF="${BASH_SOURCE[0]:-}"
if [[ -n "$SELF" && -f "$SELF" ]]; then
    SELF_DIR="$(cd "$(dirname "$SELF")" && pwd)"
else
    # Скрипт запущен из конвейера (curl | bash) — своего пути нет.
    SELF_DIR="$(pwd)"
fi

if [[ -f "$SELF_DIR/../docker-compose.prod.yml" ]]; then
    CLONE_DIR="$(cd "$SELF_DIR/.." && pwd)"
else
    CLONE_DIR=""
fi

if [[ -z "$APP_DIR" ]]; then
    APP_DIR="${CLONE_DIR:-/opt/ndl-research}"
fi
DATA_DIR="${DATA_DIR:-$APP_DIR/data}"
ENV_FILE="$APP_DIR/.env.prod"

# ── Код из git ──

# Скрипт работает от root, а клон может принадлежать другому пользователю:
# git иначе отказывается работать ("detected dubious ownership"). Свой
# глобальный конфиг на время деплоя снимает проверку.
GIT_HOME="$(mktemp -d)"
printf '[safe]\n\tdirectory = *\n' > "$GIT_HOME/config"
export GIT_CONFIG_GLOBAL="$GIT_HOME/config"
trap 'rm -rf "$GIT_HOME"' EXIT

if [[ -d "$APP_DIR/.git" ]]; then
    if [[ -z "$BRANCH" ]]; then
        BRANCH="$(git -C "$APP_DIR" rev-parse --abbrev-ref HEAD)"
    fi
    log "обновляю код в $APP_DIR (ветка $BRANCH)"
    git -C "$APP_DIR" fetch --prune origin
    git -C "$APP_DIR" ls-remote --exit-code --heads origin "$BRANCH" >/dev/null \
        || die "ветка '$BRANCH' не найдена в origin"
    git -C "$APP_DIR" checkout -B "$BRANCH" "origin/$BRANCH"
    git -C "$APP_DIR" reset --hard "origin/$BRANCH"
elif [[ -f "$APP_DIR/docker-compose.prod.yml" ]]; then
    log "использую код в $APP_DIR (git-репозитория нет, обновление пропускаю)"
    [[ -n "$BRANCH" ]] || BRANCH="—"
else
    [[ -n "$REPO_URL" ]] || die "каталог $APP_DIR не содержит проект. Укажите --repo-url или клонируйте репозиторий вручную."
    [[ -n "$BRANCH" ]] || BRANCH="main"
    log "клонирую $REPO_URL в $APP_DIR (ветка $BRANCH)"
    mkdir -p "$(dirname "$APP_DIR")"
    git clone --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi

[[ -f "$APP_DIR/docker-compose.prod.yml" ]] || die "нет $APP_DIR/docker-compose.prod.yml"
[[ -f "$APP_DIR/deploy/nginx.conf.template" ]] || die "нет $APP_DIR/deploy/nginx.conf.template"

# ── Каталог данных ──

log "каталог данных: $DATA_DIR"
mkdir -p "$DATA_DIR/redis" "$DATA_DIR/harvest"
chmod 700 "$DATA_DIR" "$DATA_DIR/redis" "$DATA_DIR/harvest"

# ── Окружение (.env.prod) ──

generate_token() {
    if command -v openssl >/dev/null 2>&1; then
        openssl rand -hex 24
    else
        head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'
    fi
}

# Заменяет значение переменной в .env.prod (или добавляет, если её нет).
set_env() {
    local key="$1" value="$2" tmp
    if grep -q "^${key}=" "$ENV_FILE"; then
        tmp="$(mktemp)"
        awk -v k="$key" -v v="$value" 'BEGIN { FS = OFS = "=" }
            $1 == k && !done { print k "=" v; done = 1; next }
            { print }' "$ENV_FILE" > "$tmp"
        cat "$tmp" > "$ENV_FILE"
        rm -f "$tmp"
    else
        echo "${key}=${value}" >> "$ENV_FILE"
    fi
}

if [[ ! -f "$ENV_FILE" ]]; then
    umask 077
    ADMIN_TOKEN="$(generate_token)"
    [[ -n "$ADMIN_TOKEN" ]] || die "не удалось сгенерировать админский токен"
    {
        echo "# Секреты и настройки NDL Research. Создано deploy/deploy.sh $(date -u '+%F %T') UTC."
        echo "# Файл приватный (chmod 600): не коммитить и не отдавать в git."
        echo "NDL_DOMAIN=${DOMAIN}"
        echo "NDL_ADMIN_TOKEN=${ADMIN_TOKEN}"
        echo "NDL_WEB_PORT=${WEB_PORT}"
        echo "NDL_DATA_DIR=${DATA_DIR}"
    } > "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    log "создан ${ENV_FILE} (админский токен сгенерирован)"
else
    log "обновляю ${ENV_FILE}"
    umask 077
    set_env NDL_DOMAIN "$DOMAIN"
    set_env NDL_WEB_PORT "$WEB_PORT"
    set_env NDL_DATA_DIR "$DATA_DIR"
    if ! grep -q '^NDL_ADMIN_TOKEN=..' "$ENV_FILE"; then
        echo "NDL_ADMIN_TOKEN=$(generate_token)" >> "$ENV_FILE"
        log "добавлен NDL_ADMIN_TOKEN"
    fi
    chmod 600 "$ENV_FILE"
fi

# ── Сборка и запуск ──

compose() {
    (cd "$APP_DIR" && docker compose -f docker-compose.prod.yml --env-file "$ENV_FILE" "$@")
}

log "собираю и запускаю контейнеры (это может занять несколько минут)"
compose up -d --build --remove-orphans

log "жду готовности API"
ready=0
for _ in $(seq 1 60); do
    if curl -fsS -o /dev/null --max-time 3 "http://127.0.0.1:${WEB_PORT}/api/v1/providers"; then
        ready=1
        break
    fi
    sleep 2
done
if [[ "$ready" -ne 1 ]]; then
    warn "API не ответил за 120 с. Последние строки логов:"
    compose logs --tail 40 api web || true
    die "развёртывание не завершено"
fi

# ── nginx на хосте ──

setup_nginx() {
    command -v nginx >/dev/null 2>&1 \
        || die "nginx не найден. Установите: apt-get install -y nginx — или запустите с --skip-nginx и настройте прокси на http://127.0.0.1:${WEB_PORT} сами."

    local cert_dir="/etc/letsencrypt/live/${DOMAIN}"
    [[ -f "${cert_dir}/fullchain.pem" && -f "${cert_dir}/privkey.pem" ]] \
        || die "нет сертификата Certbot для ${DOMAIN} (ожидаю ${cert_dir}/fullchain.pem и privkey.pem).
       Получите: certbot --nginx -d ${DOMAIN} -d www.${DOMAIN} — или запустите с --skip-nginx."

    local target="/etc/nginx/sites-available/ndl-research.conf"
    local rendered
    rendered="$(mktemp)"
    # Сначала подставляем список имён, потом базовое имя: иначе плейсхолдер
    # __DOMAIN__ внутри __DOMAINS__ заменился бы раньше времени.
    sed -e "s|__DOMAINS__|${DOMAINS}|g" -e "s|__DOMAIN__|${DOMAIN}|g" \
        -e "s|__WEB_PORT__|${WEB_PORT}|g" \
        "$APP_DIR/deploy/nginx.conf.template" > "$rendered"

    # Чужой server-блок с тем же доменом затенит наш: nginx берёт первый.
    local domain_re="${DOMAIN//./\\.}"
    local others
    others="$(grep -lE "server_name[^;]*\b${domain_re}\b" \
        /etc/nginx/sites-enabled/* /etc/nginx/conf.d/*.conf 2>/dev/null \
        | grep -v 'ndl-research\.conf$' || true)"
    if [[ -n "$others" ]]; then
        rm -f "$rendered"
        die "домен ${DOMAIN} уже описан в: ${others}
       Уберите оттуда server-блок или запустите с --skip-nginx и добавьте
       proxy_pass http://127.0.0.1:${WEB_PORT} в свой конфиг."
    fi

    mkdir -p /etc/nginx/sites-available /etc/nginx/sites-enabled
    if [[ -f "$target" ]] && cmp -s "$rendered" "$target"; then
        log "конфиг nginx уже актуален"
    else
        local backup=""
        if [[ -f "$target" ]]; then
            backup="${target}.bak.$(date +%Y%m%d%H%M%S)"
            cp -a "$target" "$backup"
            log "конфиг nginx обновлён (прежний сохранён: ${backup})"
        else
            log "создан конфиг nginx: ${target}"
        fi
        install -m 644 "$rendered" "$target"
        if ! nginx -t >/dev/null 2>&1; then
            [[ -n "$backup" ]] && cp -a "$backup" "$target"
            rm -f "$rendered"
            nginx -t || true
            die "nginx -t не прошёл (конфиг ${target} восстановлен, если менялся)"
        fi
        rm -f "$rendered"
    fi

    ln -sfn "../sites-available/ndl-research.conf" /etc/nginx/sites-enabled/ndl-research.conf
    # systemctl есть не везде (контейнеры, WSL): если не вышло — перечитываем напрямую.
    if systemctl reload nginx 2>/dev/null || nginx -s reload 2>/dev/null; then
        log "nginx перечитан"
    else
        warn "nginx не перечитан (сервис не запущен?): выполните systemctl reload nginx"
    fi

    # Продление сертификата должно перечитывать nginx.
    if [[ -d /etc/letsencrypt ]]; then
        mkdir -p /etc/letsencrypt/renewal-hooks/deploy
        cat > /etc/letsencrypt/renewal-hooks/deploy/ndl-research-reload.sh <<'HOOK'
#!/bin/sh
# NDL Research: перечитать nginx после обновления сертификата Certbot.
set -e
nginx -t -q
systemctl reload nginx 2>/dev/null || nginx -s reload
HOOK
        chmod 755 /etc/letsencrypt/renewal-hooks/deploy/ndl-research-reload.sh
        log "хук Certbot: /etc/letsencrypt/renewal-hooks/deploy/ndl-research-reload.sh"
    fi
}

if [[ "$SKIP_NGINX" == "1" ]]; then
    warn "nginx не трогаю (--skip-nginx): проксируйте https://${DOMAIN} и https://www.${DOMAIN} на http://127.0.0.1:${WEB_PORT} сами"
else
    setup_nginx
    for name in $DOMAINS; do
        if curl -fsS -o /dev/null --max-time 8 --resolve "${name}:443:127.0.0.1" \
            "https://${name}/api/v1/providers"; then
            log "HTTPS отвечает: https://${name}"
        else
            warn "не удалось проверить https://${name} с этого сервера — проверьте DNS, сертификат и правила firewall"
        fi
    done
fi

# ── Итог ──

cat <<SUMMARY

Готово. Приложение: https://${DOMAIN} (и https://www.${DOMAIN})

  код:         ${APP_DIR} (ветка ${BRANCH})
  данные:      ${DATA_DIR} — redis/ (кэш) и harvest/ (задания харвестинга)
  окружение:   ${ENV_FILE} (chmod 600)
  админ-токен: строка NDL_ADMIN_TOKEN в ${ENV_FILE}
               (в интерфейсе: Настройки → Данные и кэш → Токен администратора)
  логи:        docker compose -f ${APP_DIR}/docker-compose.prod.yml --env-file ${ENV_FILE} logs -f
  перезапуск:  docker compose -f ${APP_DIR}/docker-compose.prod.yml --env-file ${ENV_FILE} restart

SUMMARY