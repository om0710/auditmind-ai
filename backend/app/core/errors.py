from fastapi.responses import JSONResponse

from app.core.logging import request_id_var


class ApiError(Exception):
    def __init__(self, status: int, title: str, detail: str | None = None):
        super().__init__(detail or title)
        self.status, self.title, self.detail = status, title, detail


def problem(status: int, title: str, detail: str | None = None, **extra) -> JSONResponse:
    body = {"type": "about:blank", "title": title, "status": status, "detail": detail,
            "request_id": request_id_var.get(), **extra}
    return JSONResponse(body, status_code=status, media_type="application/problem+json")
