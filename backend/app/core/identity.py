"""Política de identidad compartida. El perfil académico no vincula credenciales."""

import re
import os
from fastapi import HTTPException

DOMAIN = "utdeoriental.edu.mx"


def institutional_email(value):
    return isinstance(value, str) and bool(
        re.fullmatch(r"[a-z0-9._+\-]+@utdeoriental\.edu\.mx", value.strip().lower())
    )


def google_eligible_email(value, hosted_domain):
    """Accept verified Workspace .edu.mx identities or exact configured exceptions."""
    if not isinstance(value, str) or not isinstance(hosted_domain, str):
        return False
    email = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9._+\-]+@[a-z0-9.-]+", email):
        return False
    domain = email.rsplit("@", 1)[1]
    if hosted_domain and hosted_domain.lower() != domain:
        return False
    if domain.endswith(".edu.mx") and hosted_domain.lower() == domain:
        return True
    exceptions = {
        item.strip().lower()
        for item in os.getenv("GOOGLE_EXCEPTION_EMAILS", "").split(",")
        if item.strip()
    }
    return email in exceptions


def normalize_phone(value):
    text = value.strip()
    if not re.fullmatch(r"\+?[0-9 ()\-]+", text):
        raise ValueError("Teléfono inválido.")
    digits = re.sub(r"\D", "", text)
    if not text.startswith("+") and len(digits) == 10:
        return "+52" + digits
    if text.startswith("+") and 8 <= len(digits) <= 15 and digits[0] != "0":
        return "+" + digits
    raise ValueError(
        "Usa 10 dígitos de México o un número internacional con + y código de país."
    )


def validate_google_claims(claims, nonce):
    import secrets

    if (
        claims.get("email_verified") is not True
        or not google_eligible_email(claims.get("email", ""), claims.get("hd", ""))
        or not isinstance(claims.get("sub"), str)
        or not 1 <= len(claims["sub"]) <= 255
        or not secrets.compare_digest(
            str(claims.get("nonce", "")).encode(), nonce.encode()
        )
    ):
        raise HTTPException(403, "Usa una cuenta institucional autorizada.")
    return claims["email"].lower(), claims["sub"]


def safe_next(value):
    return (
        value
        if re.fullmatch(
            r"/(?:(?:titulacion|becas|evaluacion-docente|autoevaluacion|coevaluacion|administracion)(?:/[a-zA-Z0-9/\-]+)?|notificaciones|cuenta|solicitar-acceso|ayuda)?",
            value or "",
        )
        else "/"
    )
