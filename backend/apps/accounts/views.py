from rest_framework import generics, permissions
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from .serializers import RegisterSerializer


class AuthBurstThrottle(AnonRateThrottle):
    scope = "auth"


class RegisterView(generics.CreateAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = RegisterSerializer
    throttle_classes = [AuthBurstThrottle]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response({"id": user.id, "username": user.username}, status=201)


class ThrottledTokenObtainPairView(TokenObtainPairView):
    throttle_classes = [AuthBurstThrottle]


class LogoutView(generics.GenericAPIView):
    """Blacklist the refresh token. Works with an expired access token."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # a stale Bearer header must not block logout

    def post(self, request):
        refresh = request.data.get("refresh")
        if not refresh:
            return Response({"refresh": ["This field is required."]}, status=400)
        try:
            RefreshToken(refresh).blacklist()
        except TokenError:
            pass  # already expired, invalid, or blacklisted: nothing to revoke
        return Response(status=204)
