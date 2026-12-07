"""
App sign-in tests: Firebase ID tokens are verified and only allowed, verified e-mails get in.
Tokens are signed here with a throw-away key (no Firebase / network calls).
Run:  .venv/bin/python -m tests.test_auth
"""
from __future__ import annotations

import datetime as dt
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from google.auth import crypt, jwt

from app.auth import FirebaseVerifier
from app.errors import NotAllowed, SignInRequired

PROJECT = "demo-project"
KID = "test-key"


def make_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=1))
            .sign(key, hashes.SHA256()))
    pem_key = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
    return crypt.RSASigner.from_string(pem_key, key_id=KID), cert.public_bytes(serialization.Encoding.PEM).decode()


def token(signer, **over) -> str:
    now = int(time.time())
    claims = {"iss": f"https://securetoken.google.com/{PROJECT}", "aud": PROJECT, "sub": "uid-1",
              "iat": now, "exp": now + 3600, "auth_time": now, "email": "me@example.com", "email_verified": True,
              "name": "Me", "firebase": {"sign_in_provider": "google.com"}}
    claims.update(over)
    return jwt.encode(signer, claims).decode()


def refused(v, tok, err) -> bool:
    try:
        v.verify(tok)
    except err:
        return True
    return False


def main():
    signer, cert = make_key()
    FirebaseVerifier._certs, FirebaseVerifier._certs_until = {KID: cert}, time.time() + 3600
    v = FirebaseVerifier(PROJECT, {"me@example.com"})

    user = v.verify(token(signer))
    assert user.email == "me@example.com" and user.provider == "google.com"
    assert v.verify(token(signer, email="ME@Example.com")).email == "me@example.com"   # case-insensitive
    print("valid token OK")

    assert refused(v, token(signer, email="someone@else.com"), NotAllowed), "not in the allow-list"
    assert refused(v, token(signer, email_verified=False), NotAllowed), "unverified e-mail"
    assert v.verify(token(signer, firebase={"sign_in_provider": "password"})).provider == "password", "verified password sign-in"
    assert refused(v, token(signer, firebase={"sign_in_provider": "password"}, email_verified=False), NotAllowed), "unverified password account"
    assert refused(v, token(signer, firebase={"sign_in_provider": "anonymous"}), NotAllowed), "anonymous sign-in"
    assert refused(v, token(signer, firebase={"sign_in_provider": "phone"}), NotAllowed), "phone sign-in"
    assert refused(v, token(signer, firebase={}), NotAllowed), "no sign-in provider"
    assert refused(v, token(signer, aud="other-project"), SignInRequired), "other project"
    assert refused(v, token(signer, iss="https://securetoken.google.com/other"), SignInRequired), "wrong issuer"
    assert refused(v, token(signer, exp=int(time.time()) - 60, iat=int(time.time()) - 3700), SignInRequired), "expired"
    old = int(time.time()) - 31 * 86400
    assert refused(v, token(signer, auth_time=old), SignInRequired), "signed in more than 30 days ago"
    assert v.verify(token(signer, auth_time=int(time.time()) - 29 * 86400)).email == "me@example.com"
    assert refused(v, token(signer, auth_time=0), SignInRequired), "no sign-in time"
    other, _ = make_key()
    assert refused(v, token(other), SignInRequired), "signed by someone else's key"
    assert refused(v, "not-a-token", SignInRequired)
    print("refusals OK: other e-mail, unverified, non-Google, other project, wrong issuer, expired, forged, garbage")

    assert refused(FirebaseVerifier("", {"me@example.com"}), token(signer), SignInRequired), "no project = closed"
    assert refused(FirebaseVerifier(PROJECT, set()), token(signer), SignInRequired), "empty allow-list = closed"
    print("fails closed when not configured")
    print("auth tests passed")


if __name__ == "__main__":
    main()


def test_auth_suite():
    """The original end-to-end checks of this file, run by pytest."""
    main()
