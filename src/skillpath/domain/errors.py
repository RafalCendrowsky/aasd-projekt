class SkillPathError(Exception):
    """Base class for application errors."""


class NotFoundError(SkillPathError):
    pass


class ConflictError(SkillPathError):
    pass


class VersionConflictError(ConflictError):
    def __init__(self, user_id: str, expected: int, actual: int) -> None:
        self.user_id = user_id
        self.expected = expected
        self.actual = actual
        super().__init__(
            f"Profile version conflict for {user_id}: "
            f"expected {expected}, actual {actual}"
        )


class InvalidStateError(ConflictError):
    pass


class LLMError(SkillPathError):
    pass


class LLMUnavailableError(LLMError):
    pass


class LLMResponseError(LLMError):
    pass
