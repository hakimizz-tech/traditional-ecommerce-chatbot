class ChatbotError(Exception):
    pass


class IntegrationUnavailable(ChatbotError):
    pass


class NotAuthorised(ChatbotError):
    pass


class OtpLocked(ChatbotError):
    pass


class RateLimited(ChatbotError):
    pass
