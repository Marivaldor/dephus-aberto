class AIError(Exception):
    """Falha que pode ser mostrada ao dono: `message` nunca contém dados do provedor."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
