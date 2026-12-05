from fastapi import APIRouter, Depends, Request, Response

from app.api.dependencies import (
    SESSION_COOKIE,
    clear_session_cookie,
    client_address,
    current_user,
    get_services,
    start_session,
)
from app.models.accounts import (
    Account,
    AccountCreated,
    LoginRequest,
    PasswordChange,
    PasswordConfirmation,
    ProfileUpdate,
    RecoverRequest,
    RecoveryCode,
    RegisterRequest,
    User,
)

router = APIRouter(prefix="/api")


@router.post("/auth/register", response_model=AccountCreated, status_code=201)
def register(body: RegisterRequest, request: Request, response: Response) -> AccountCreated:
    user, code = get_services(request).auth.register(body)
    start_session(request, response, user.id, body.remember)
    return AccountCreated(user=user, recovery_code=code)


@router.post("/auth/login", response_model=User)
def login(body: LoginRequest, request: Request, response: Response) -> User:
    user = get_services(request).auth.login(body, client_address(request))
    start_session(request, response, user.id, body.remember)
    return user


@router.post("/auth/recover", response_model=RecoveryCode)
def recover(body: RecoverRequest, request: Request, response: Response) -> RecoveryCode:
    code = get_services(request).auth.recover(body, client_address(request))
    clear_session_cookie(response)
    return RecoveryCode(recovery_code=code)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    get_services(request).auth.end_session(request.cookies.get(SESSION_COOKIE))
    clear_session_cookie(response)


@router.get("/auth/me", response_model=User)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.get("/account", response_model=Account)
def account(request: Request, user: User = Depends(current_user)) -> Account:
    return get_services(request).auth.account(user)


@router.patch("/account", response_model=Account)
def update_account(body: ProfileUpdate, request: Request, user: User = Depends(current_user)) -> Account:
    auth = get_services(request).auth
    auth.update_name(user, body.full_name)
    return auth.account(user)


@router.post("/account/password", status_code=204)
def change_password(body: PasswordChange, request: Request, response: Response, user: User = Depends(current_user)) -> None:
    get_services(request).auth.change_password(user, body)
    start_session(request, response, user.id, remember=False)


@router.post("/account/recovery-code", response_model=RecoveryCode)
def recovery_code(body: PasswordConfirmation, request: Request, user: User = Depends(current_user)) -> RecoveryCode:
    return RecoveryCode(recovery_code=get_services(request).auth.replace_recovery_code(user, body.password))


@router.post("/account/delete", status_code=204)
def delete_account(body: PasswordConfirmation, request: Request, response: Response, user: User = Depends(current_user)) -> None:
    get_services(request).auth.delete_account(user, body.password)
    clear_session_cookie(response)
