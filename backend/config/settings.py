from pathlib import Path
from urllib.parse import urlsplit

from config.env import env, env_bool, env_list

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = env_bool("DJANGO_DEBUG")
SECRET_KEY = env("DJANGO_SECRET_KEY")
# Chave Fernet usada para cifrar segredos guardados no banco (ex.: semente do TOTP).
# Aceita várias chaves separadas por vírgula: a primeira cifra, todas decifram (rotação).
FIELD_ENCRYPTION_KEYS = env_list("DEPHUS_ENCRYPTION_KEYS")

PUBLIC_URL = env("DEPHUS_PUBLIC_URL", "http://localhost:8080").rstrip("/")
# localhost atende às verificações de saúde feitas dentro do próprio contêiner.
ALLOWED_HOSTS = [urlsplit(PUBLIC_URL).hostname, "localhost", *env_list("DJANGO_EXTRA_HOSTS")]
CSRF_TRUSTED_ORIGINS = [PUBLIC_URL]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.humanize",
    "django.contrib.postgres",
    "rest_framework",
    "allauth",
    "allauth.account",
    "allauth.mfa",
    "allauth.usersessions",
    "allauth.headless",
    "apps.core",
    "apps.audit",
    "apps.contexts",
    "apps.ai",
    "apps.notifications",
    "apps.policy",
    "apps.memory",
    "apps.todo",
    "apps.github",
    "apps.gcalendar",
    "apps.notion",
    "apps.mcp",
    "apps.agenda",
    "apps.knowledge",
    "apps.planning",
    "apps.research",
    "apps.meetings",
    "apps.skills",
    "apps.coding",
    "apps.chat",
    "apps.erp",
    "apps.heartbeat",
    "apps.briefing",
    "apps.telegram",
    "apps.push",
    "apps.voice",
    "apps.automations",
    "apps.operations",
    "apps.accounts",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.core.middleware.PublicAddressMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "allauth.usersessions.middleware.UserSessionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

# Papel sem privilégios usado pela aplicação. Migrações usam outro papel (o dono das tabelas).
DB_APP_ROLE = env("DB_APP_ROLE", "dephus_app")
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": env("DB_HOST", "localhost"),
        "PORT": env("DB_PORT", "5432"),
        "NAME": env("DB_NAME", "dephus"),
        "USER": env("DB_USER", DB_APP_ROLE),
        "PASSWORD": env("DB_PASSWORD"),
        # O isolamento por linha depende de variáveis válidas somente dentro da transação.
        "ATOMIC_REQUESTS": True,
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REDIS_URL = env("REDIS_URL", "redis://localhost:6379/0")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

CELERY_BROKER_URL = REDIS_URL
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_TIME_LIMIT = 900
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# O agendador só enfileira. Um pedido que não foi atendido a tempo é descartado, não acumulado.
HEARTBEAT_SECONDS = int(env("DEPHUS_HEARTBEAT_SECONDS", "300"))
CELERY_BEAT_SCHEDULER = "config.beat:Scheduler"
CELERY_BEAT_SCHEDULE = {
    "resumo-diario": {
        "task": "apps.briefing.tasks.daily",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "automacoes": {
        "task": "apps.automations.tasks.tick",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "arquivos": {
        "task": "apps.knowledge.tasks.sweep",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "testes-de-skills": {
        "task": "apps.skills.tasks.sweep",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "pesquisas": {
        "task": "apps.research.tasks.sweep",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "reunioes": {
        "task": "apps.meetings.tasks.sweep",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "correcoes": {
        "task": "apps.coding.tasks.sweep",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "google-agenda": {
        "task": "apps.gcalendar.tasks.tick",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "notion": {
        "task": "apps.notion.tasks.tick",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "mcp": {
        "task": "apps.mcp.tasks.tick",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "github": {
        "task": "apps.github.tasks.tick",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "celular": {
        "task": "apps.push.tasks.tick",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "gravacoes": {
        "task": "apps.voice.tasks.sweep",
        "schedule": 3600,
        "options": {"expires": 3000},
    },
    "sinal-do-worker": {
        "task": "apps.operations.tasks.pulse",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "entregas": {
        "task": "apps.heartbeat.tasks.tick",
        "schedule": 60,
        "options": {"expires": 50},
    },
    "coleta": {
        "task": "apps.heartbeat.tasks.collect",
        "schedule": HEARTBEAT_SECONDS,
        "options": {"expires": HEARTBEAT_SECONDS},
    },
}
# Pastas cujo disco é medido. Em contêiner, "/" informa o disco do servidor onde o Docker grava.
DISK_PATHS = env_list("DEPHUS_DISK_PATHS") or ["/"]

# Leitura de arquivos e busca por significado, em um serviço sem internet (pasta reader/).
RUNNER_URL = env("RUNNER_URL", "http://localhost:8200")
READER_URL = env("READER_URL", "http://localhost:8100")
VOICE_URL = env("VOICE_URL", "http://localhost:8300")  # transcrição, também sem internet
FILES_LIMIT = int(env("DEPHUS_FILES_LIMIT_MB", "500")) * 1024**2
# Trocar o modelo refaz os vetores sozinho. Mudar as dimensões exige migração.
EMBEDDING_MODEL = "multilingual-e5-small-1"
EMBEDDING_DIMENSIONS = 384
EMBEDDING_MIN_SIMILARITY = 0.15  # medido em reader/tests/test_model.py

# Provedor fictício, sem rede e sem custo real, para desenvolvimento e testes.
AI_SIMULATED = env_bool("DEPHUS_SIMULATED_AI")

# Com DEPHUS_SIMULATED_AI, estes endereços nunca são chamados: serviços fictícios ocupam o lugar.
TELEGRAM_URL = "https://api.telegram.org"
GITHUB_URL = "https://api.github.com"
NOTION_URL = "https://api.notion.com"
# Servidores MCP da própria rede, como "192.168.0.10:8000". Os demais só por https e na internet.
MCP_PRIVATE_HOSTS = env("DEPHUS_MCP_PRIVATE_HOSTS", "").replace(",", " ").split()
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
GOOGLE_CALENDAR_URL = "https://www.googleapis.com/calendar/v3"
FIREBASE_URL = "https://fcm.googleapis.com/v1"

# Login com ChatGPT. Só ligue com o código aberto ou com liberação da OpenAI (docs/PROVIDERS.md).
CHATGPT_PLAN = env_bool("DEPHUS_CHATGPT_PLAN")

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["allauth.account.auth_backends.AuthenticationBackend"]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 14},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

ACCOUNT_ADAPTER = "apps.accounts.adapters.AccountAdapter"
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*"]
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_EMAIL_NOTIFICATIONS = False
ACCOUNT_REAUTHENTICATION_REQUIRED = True
ACCOUNT_REAUTHENTICATION_TIMEOUT = 300
ALLAUTH_TRUSTED_PROXY_COUNT = int(env("TRUSTED_PROXY_COUNT", "1"))

MFA_ADAPTER = "apps.accounts.adapters.MFAAdapter"
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]
MFA_TOTP_ISSUER = "Dephus"
MFA_ALLOW_UNVERIFIED_EMAIL = True
MFA_REAUTHENTICATION_REQUIRED = True

USERSESSIONS_TRACK_ACTIVITY = True

HEADLESS_ONLY = True
HEADLESS_CLIENTS = ["app", "browser"]
HEADLESS_FRONTEND_URLS = {
    "account_confirm_email": f"{PUBLIC_URL}/entrar",
    "account_reset_password": f"{PUBLIC_URL}/entrar",
    "account_reset_password_from_key": f"{PUBLIC_URL}/entrar",
    "account_signup": f"{PUBLIC_URL}/entrar",
}
# Sem serviço de e-mail nesta entrega. Recuperação de senha: comando `changepassword`.
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.dummy.EmailBackend"}}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.core.authentication.SessionAuthentication",
        "apps.core.authentication.AppAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "apps.core.api.exception_handler",
    "UNAUTHENTICATED_USER": "django.contrib.auth.models.AnonymousUser",
}

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
_https = PUBLIC_URL.startswith("https://")
SESSION_COOKIE_SECURE = _https
CSRF_COOKIE_SECURE = _https
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30 if _https else 0

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "apps.core.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
