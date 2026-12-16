"""CSRF for plain HTML forms (BUG-038).

Flask-WTF checks the hidden csrf_token field first. On HTTPS it then requires
the Referer to be this host (WTF_CSRF_SSL_STRICT). A page served with
Referrer-Policy: no-referrer makes the browser omit that header, so every
real sign-in was rejected even though the cookie and the form field were sent.

same-origin sends the Referer on a form post to this site, and still withholds
one-time links from every other site.
"""
from __future__ import annotations


class FormGuard:
    REFERRER_POLICY = "same-origin"

    @staticmethod
    def apply(response):
        response.headers["Referrer-Policy"] = FormGuard.REFERRER_POLICY
        return response
