from collections.abc import Callable
from dataclasses import dataclass
from hmac import compare_digest
from unicodedata import normalize

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.infrastructure.commands import (
    CommandResult,
    IdempotencyConflict,
    JsonValue,
    run_idempotent,
)
from app.infrastructure.observability import request_identifier
from app.modules.assistant import service as assistant
from app.modules.attachments.storage import (
    PrivateStorage,
)
from app.modules.auth.http import (
    AuthSettings,
)
from app.modules.auth.models import Account
from app.modules.auth.service import (
    AuthService,
    session_csrf,
)
from app.modules.organization.team_scope import lock_team_configuration
from app.modules.tickets.assignment import (
    TicketCommandRejected,
)
from app.modules.tickets.intake import (
    IntakeRejected,
)
from app.modules.workforce.skills import (
    WorkforceRejected,
)


class Rejected(Exception):
    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code


def normalized_name(value: str) -> tuple[str, str]:
    name = " ".join(normalize("NFKC", value).split())
    key = name.casefold()
    if not name or len(name) > 120 or len(key) > 240 or "\0" in name:
        raise Rejected(422, "INVALID_NAME")
    return name, key


def error_response(status: int, code: str) -> JSONResponse:
    return JSONResponse(
        {
            "code": code,
            "message": {
                401: "Phiên không hợp lệ.",
                403: "Bạn không có quyền thực hiện yêu cầu này.",
                404: "Không tìm thấy bản ghi.",
                409: "Dữ liệu xung đột. Vui lòng kiểm tra lại.",
                422: "Dữ liệu không hợp lệ.",
                503: "Dịch vụ tạm thời không khả dụng.",
            }[status],
            "request_id": request_identifier(),
        },
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


@dataclass(frozen=True)
class RouteContext:
    service: AuthService | None
    settings: AuthSettings
    assistant_readiness: Callable[[], bool] | None
    assistant_profile: assistant.AssistantProfile | None
    attachment_storage: PrivateStorage | None

    def configured(self) -> AuthService:
        if self.service is None:
            raise Rejected(503, "UNAVAILABLE")
        return self.service

    def authorize(
        self, db: Session, request: Request, *, admin: bool = False, write: bool = False
    ) -> Account:
        token = request.cookies.get(self.settings.session_cookie)
        account = (
            self.configured().account_in_transaction(db, token, lock_account=write)
            if token
            else None
        )
        if account is None:
            raise Rejected(401, "SESSION_INVALID")
        if admin and account.role != "ADMIN":
            raise Rejected(403, "FORBIDDEN")
        if write:
            assert token is not None
            origins = request.headers.getlist("origin")
            csrf = request.headers.getlist("x-csrf-token")
            if (
                len(origins) != 1
                or origins[0] not in self.settings.origins
                or len(csrf) != 1
                or not compare_digest(session_csrf(token).encode(), csrf[0].encode())
            ):
                raise Rejected(403, "FORBIDDEN")
        return account

    def query(
        self,
        request: Request,
        callback: Callable[[Session, Account], BaseModel],
        *,
        admin: bool = True,
        consistent_snapshot: bool = False,
    ) -> Response:
        try:
            with self.configured().database.transaction() as db:
                if consistent_snapshot:
                    db.connection(
                        execution_options={"isolation_level": "REPEATABLE READ"}
                    )
                result = callback(db, self.authorize(db, request, admin=admin))
                return JSONResponse(
                    result.model_dump(mode="json"),
                    headers={"Cache-Control": "no-store"},
                )
        except (Rejected, TicketCommandRejected, WorkforceRejected) as exc:
            return error_response(exc.status, exc.code)
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

    def change(
        self,
        request: Request,
        operation: str,
        payload: dict[str, JsonValue],
        execute: Callable[[Session, Account], CommandResult],
        project: Callable[[Session, CommandResult], BaseModel],
        *,
        status: int,
        admin: bool = True,
    ) -> Response:
        try:
            database = self.configured().database
            key = request.headers.getlist("idempotency-key")
            with database.transaction() as db:
                actor_id = self.authorize(db, request, admin=admin, write=True).id
            if len(key) != 1 or not key[0].strip() or len(key[0]) > 128:
                raise Rejected(422, "INVALID_IDEMPOTENCY_KEY")

            response_body: BaseModel | None = None

            def authorization(db: Session, replay: CommandResult | None) -> None:
                nonlocal response_body
                lock_team_configuration(db)
                if self.authorize(db, request, admin=admin, write=True).id != actor_id:
                    raise Rejected(403, "FORBIDDEN")
                if replay is not None:
                    response_body = project(db, replay)

            def perform(db: Session) -> CommandResult:
                nonlocal response_body
                result = execute(
                    db, self.authorize(db, request, admin=admin, write=True)
                )
                db.flush()
                response_body = project(db, result)
                return result

            run_idempotent(
                database,
                actor_id=actor_id,
                operation=operation,
                key=key[0],
                payload=payload,
                authorize=authorization,
                execute=perform,
            )
            assert response_body is not None
            return JSONResponse(
                response_body.model_dump(mode="json"),
                status_code=status,
                headers={"Cache-Control": "no-store"},
            )
        except (
            Rejected,
            IntakeRejected,
            TicketCommandRejected,
            WorkforceRejected,
        ) as exc:
            return error_response(exc.status, exc.code)
        except (IntegrityError, IdempotencyConflict):
            return error_response(409, "CONFLICT")
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")
