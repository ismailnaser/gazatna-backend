from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken, TokenError
from rest_framework_simplejwt.settings import api_settings

from accounts.auth_cookies import ACCESS_COOKIE
from accounts.utils import user_authentication_rule


class CookieJWTAuthentication(JWTAuthentication):
    """Bearer header first (legacy / tests), then HttpOnly access cookie."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        # simplejwt only checks is_active here; enforce custom status too so a
        # deactivated account loses access immediately (not after token expiry).
        rule = api_settings.USER_AUTHENTICATION_RULE
        if not rule(user) or not user_authentication_rule(user):
            raise AuthenticationFailed("الحساب غير نشط", code="user_inactive")
        return user

    def authenticate(self, request):
        header = self.get_header(request)
        if header is not None:
            return super().authenticate(request)

        raw_token = request.COOKIES.get(ACCESS_COOKIE)
        if not raw_token:
            return None
        try:
            validated_token = self.get_validated_token(raw_token)
            return self.get_user(validated_token), validated_token
        except (InvalidToken, TokenError, AuthenticationFailed):
            return None
