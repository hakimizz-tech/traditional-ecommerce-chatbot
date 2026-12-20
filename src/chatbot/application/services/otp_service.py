from __future__ import annotations

import secrets
from datetime import timedelta

from chatbot.application.ports.cache import CachePort
from chatbot.application.ports.clock import Clock
from chatbot.application.ports.rate_limiter import RateLimiter
from chatbot.application.ports.sms import SmsPort
from chatbot.domain.errors import OtpLocked, RateLimited
from chatbot.security.otp import hash_otp, verify_otp_hash


class OtpService:
    def __init__(
        self,
        cache: CachePort,
        rate_limiter: RateLimiter,
        sms: SmsPort,
        clock: Clock,
        hmac_secret: str,
        max_attempts: int = 3,
        ttl_seconds: int = 900,
        per_phone_hour_limit: int = 5,
        per_ip_hour_limit: int = 20,
        daily_sms_cap: int = 1000,
    ) -> None:
        self._cache = cache
        self._rate_limiter = rate_limiter
        self._sms = sms
        self._clock = clock
        self._hmac_secret = hmac_secret
        self._max_attempts = max_attempts
        self._ttl_seconds = ttl_seconds
        self._per_phone_hour_limit = per_phone_hour_limit
        self._per_ip_hour_limit = per_ip_hour_limit
        self._daily_sms_cap = daily_sms_cap

    async def issue(self, order_id: str, phone: str, client_ip: str) -> None:
        today = self._clock.now().strftime("%Y-%m-%d")
        if not await self._rate_limiter.allow(f"sms:daily:{today}", self._daily_sms_cap, 86400):
            raise RateLimited("Daily SMS verification limit reached")
        if not await self._rate_limiter.allow(f"otp:ip:{client_ip}", self._per_ip_hour_limit, 3600):
            raise RateLimited("Too many verification requests from this IP")
        if not await self._rate_limiter.allow(f"otp:phone:{phone}", self._per_phone_hour_limit, 3600):
            raise RateLimited("Too many verification codes sent to this phone")

        code = f"{secrets.randbelow(1_000_000):06d}"
        digest = hash_otp(code, self._hmac_secret, order_id)
        await self._cache.set(f"otp:hash:{order_id}", digest, ttl_seconds=self._ttl_seconds)
        await self._cache.set(f"otp:attempts:{order_id}", "0", ttl_seconds=self._ttl_seconds)
        await self._sms.send(phone=phone, text=f"Your order verification code is {code}.")

    async def verify(self, order_id: str, code: str) -> bool:
        attempts_key = f"otp:attempts:{order_id}"
        hash_key = f"otp:hash:{order_id}"

        raw_attempts = await self._cache.get(attempts_key)
        attempts = int(raw_attempts) if raw_attempts is not None else 0
        if attempts >= self._max_attempts:
            raise OtpLocked("Maximum OTP verification attempts exceeded")

        stored_hash = await self._cache.get(hash_key)
        if not stored_hash:
            return False

        if verify_otp_hash(code, self._hmac_secret, order_id, stored_hash):
            await self._cache.delete(hash_key)
            await self._cache.delete(attempts_key)
            return True

        new_attempts = attempts + 1
        await self._cache.set(attempts_key, str(new_attempts), ttl_seconds=self._ttl_seconds)
        if new_attempts >= self._max_attempts:
            await self._cache.delete(hash_key)
            raise OtpLocked("Maximum OTP verification attempts exceeded")
        return False

    def expiry_from_now(self) -> timedelta:
        return timedelta(seconds=self._ttl_seconds)
