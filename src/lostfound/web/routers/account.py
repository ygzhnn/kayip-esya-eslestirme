import re

from fastapi import APIRouter, Form, Request
from sqlalchemy.exc import IntegrityError

from lostfound.auth import throttle
from lostfound.auth.passwords import password_error
from lostfound.auth.users import authenticate, create_user, find_user
from lostfound.web.deps import DbSession, OptionalUser, home_url, redirect, render

router = APIRouter()
EMAIL = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+")


@router.get("/")
def landing(request: Request, user: OptionalUser):
    return redirect(request, home_url(user)) if user else render(request, "landing.html", None)


@router.get("/login")
def login_form(request: Request, user: OptionalUser):
    return redirect(request, home_url(user)) if user else render(request, "login.html", None)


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
    request.session.clear()
    request.session["user_id"] = user.id
    return redirect(request, home_url(user))


@router.get("/register")
def register_form(request: Request, user: OptionalUser):
    return redirect(request, home_url(user)) if user else render(request, "register.html", None)


@router.post("/register")
def register(
    request: Request, db: DbSession, name: str = Form(""), email: str = Form(""), password: str = Form("")
):
    error = password_error(password)
    if not name.strip() or len(name) > 100:
        error = "Adınızı yazın."
    elif len(email) > 254 or not EMAIL.fullmatch(email.strip()):
        error = "Geçerli bir e-posta adresi yazın."
    elif not error and find_user(db, email):
        error = "Bu e-posta ile bir hesap var. Giriş yapın."
    if not error:
        try:
            user = create_user(db, email, name, password)
        except IntegrityError:
            db.rollback()
            error = "Bu e-posta ile bir hesap var. Giriş yapın."
    if error:
        return render(request, "register.html", None, 400, error=error, form={"name": name, "email": email})
    request.session.clear()
    request.session["user_id"] = user.id
    return redirect(request, "/lost/new", "Hesabınız açıldı. İlk ilanınızı verebilirsiniz.")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return redirect(request, "/")
