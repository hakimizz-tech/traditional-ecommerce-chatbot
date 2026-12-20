# Typed pydantic-settings configuration loaded from env vars (FACTOR III). Fail fast on missing/invalid values.
# Production/staging guards: require rediss:// for both Valkey URLs, VALKEY_SESSION_URL != VALKEY_CACHE_URL, JWKS_URL or JWT_PUBLIC_KEY, WEBHOOK_HMAC_SECRET_CURRENT, OTP_HMAC_SECRET.
