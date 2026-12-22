from fastapi import APIRouter, Form, Request

from lostfound.auth import throttle
from lostfound.auth.users import authenticate
from lostfound.web.deps import DbSession, OptionalStaff, redirect, render, sign_in

router = APIRouter()
STAFF_HOME = "/staff/matches"


@router.get("/")
def landing(request: Request, user: OptionalStaff):
    return redirect(request, STAFF_HOME) if user else render(request, "landing.html", None)


@router.get("/login")
def login_form(request: Request, user: OptionalStaff):
    return redirect(request, STAFF_HOME) if user else render(request, "login.html", None)


@router.post("/login")
def login(request: Request, db: DbSession, email: str = Form(""), password: str = Form("")):
    key = (request.client.host if request.client else "", email.strip().lower()[:254])
    if throttle.is_blocked(key):
        error = "Çok fazla hatalı deneme yapıldı. 15 dakika sonra tekrar deneyin."
        return render(request, "login.html", None, 429, error=error, form={"email": email})
    user = authenticate(db, email, password)
    if user is None:
        throttle.add_fail(key)
        return render(request, "login.html", None, 400, error="E-posta veya şifre hatalı.", form={"email": email})
    throttle.reset(key)
    sign_in(request, user)
    return redirect(request, STAFF_HOME)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return redirect(request, "/")
