import os


os.environ.update(
    {
        "AUTH_ENABLED": "true",
        "AUTH_HTTP_ONLY_COOKIE": "true",
        "AUTH_COOKIE_SECURE": "false",
        "AUTH_ALLOWED_ORIGINS": "http://localhost:3001",
        "AUTH_SEED_ADMIN": "true",
        "DEFAULT_ADMIN_EMAIL": "demo@recruitai.com",
        "DEFAULT_ADMIN_PASSWORD": "demo123",
        "JWT_SECRET": "test-secret-key-not-for-production",
    }
)
