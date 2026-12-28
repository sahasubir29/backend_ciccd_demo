from django.shortcuts import get_object_or_404
from django.db.models.functions import Coalesce
from rest_framework.views import APIView
from rest_framework.response import Response
from captcha.models import CaptchaStore
from captcha.helpers import captcha_image_url
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from users.permissions import IsAdmin
from rest_framework_simplejwt.tokens import RefreshToken
from audits.models import Audit
from .models import User
from django.db.models import Count, F, Q ,IntegerField
from .serializers import (
    RegisterSerializer,
    UserBasicSerializer,
    AuditorListSerializer,
    UserStatusUpdateSerializer,
    UserListSerializer,
    UserProfileSerializer,
    ChangePasswordSerializer,
)
import logging
from uuid import UUID
logger = logging.getLogger(__name__)
from .authentication.provider_factory import (
    AuthProviderFactory
)
from rest_framework.permissions import AllowAny
import secrets
from .email_service import send_email_verification_otp
from django.contrib.auth.hashers import check_password
from django.db import transaction

from .models import User, OTP
from .utils import generate_email_otp, hash_otp
from .email_service import send_login_otp
from django.utils import timezone
from django.contrib.auth.hashers import make_password
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.core.cache import cache
from users.models import OTP,TemporaryRegistration
from users.utils import generate_email_otp
from users.email_service import send_login_otp,send_account_approval_email
# =========================================================
# REGISTER
# =========================================================



class RegisterView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            data = serializer.validated_data.copy()

            otp_value = generate_email_otp()

            # Create temporary registration only
            temporary_registration = TemporaryRegistration.objects.create(
                email=data["email"],
                username=data["username"],
                password=make_password(data["password"]),
                first_name=data.get("first_name", ""),
                last_name=data.get("last_name", ""),
                organization=data.get("organization", ""),
                designation=data.get("designation", ""),
                role=data.get("role"),
                otp=hash_otp(otp_value)
            )

            # Send verification OTP
            email_sent = send_email_verification_otp(
                temporary_registration.email,
                otp_value,
                temporary_registration.first_name
            )

            if not email_sent:
                temporary_registration.delete()

                return Response(
                    {
                        "message": "Unable to send verification OTP. Please try again.",
                        "code": "email_delivery_failed"
                    },
                    status=status.HTTP_503_SERVICE_UNAVAILABLE
                )

            return Response(
                {
                    "message": "Registration OTP sent successfully.",
                    "email_verification_required": True,
                    "challenge_id": str(
                        temporary_registration.challenge_id
                    ),
                    "email": temporary_registration.email,
                    "expires_in": 300
                },
                status=status.HTTP_202_ACCEPTED
            )

        except Exception:
            logger.exception("Registration initiation failed")

            return Response(
                {
                    "message": "Unable to process registration.",
                    "code": "registration_failed"
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )




# =========================================================
# LOGIN
# =========================================================
from django.utils import timezone
from captcha.models import CaptchaStore

class LoginView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):

        # ==========================================
        # CAPTCHA VALIDATION
        # ==========================================

        captcha_key = request.data.get("captcha_key")
        captcha_value = request.data.get("captcha_value")

        if not captcha_key or not captcha_value:
            return Response(
                {
                    "message": "CAPTCHA is required",
                    "code": "captcha_required"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            captcha = CaptchaStore.objects.get(
                hashkey=captcha_key
            )

        except CaptchaStore.DoesNotExist:
            return Response(
                {
                    "message": "Invalid CAPTCHA",
                    "code": "captcha_invalid"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Check CAPTCHA expiry
        if captcha.expiration < timezone.now():
            captcha.delete()

            return Response(
                {
                    "message": "CAPTCHA has expired",
                    "code": "captcha_expired"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Check CAPTCHA answer
        if captcha.response.lower() != captcha_value.lower():
            captcha.delete()

            return Response(
                {
                    "message": "Invalid CAPTCHA",
                    "code": "captcha_invalid"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # CAPTCHA is valid. Prevent reuse.
        captcha.delete()

        # ==========================================
        # AUTHENTICATION PROVIDER
        # ==========================================

        provider_name = request.data.get(
            'provider',
            'local'
        )

        provider = AuthProviderFactory.get_provider(
            provider_name
        )

        if not provider:
            return Response(
                {
                    "message": "Invalid authentication provider"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        user = provider.authenticate(request.data)

        if not user:
            return Response(
                {
                    "message": "Invalid credentials"
                },
                status=status.HTTP_401_UNAUTHORIZED
            )
        if not user.email_verified:
            return Response(
                {
                    "message": "Please verify your email before logging in.",
                    "code": "email_not_verified"
                },
                status=status.HTTP_403_FORBIDDEN
            )
        # ==========================================
        # USER STATUS CHECK
        # ==========================================

        if user.status != 'approved' or not user.is_active:
            return Response(
                {
                    "message": "Account not approved or inactive"
                },
                status=status.HTTP_403_FORBIDDEN
            )

        # ==========================================
        # GENERATE MFA OTP
        # ==========================================

        otp_value = generate_email_otp()

        # Invalidate previous unused MFA OTPs
        OTP.objects.filter(
            user=user,
            purpose="mfa",
            is_verified=False
        ).delete()

        otp_record = OTP.objects.create(
            user=user,
            otp=hash_otp(otp_value),
            purpose="mfa"
        )

        # ==========================================
        # SEND OTP TO REGISTERED EMAIL
        # ==========================================

        try:
            email_sent = send_login_otp(
                user.email,
                otp_value
            )
            
            if not email_sent:
                raise Exception("Email delivery failed")

        except Exception:
            logger.exception(
                "MFA OTP email delivery failed for user_id=%s",
                user.id
            )

            otp_record.delete()

            return Response(
                {
                    "message": "Unable to send OTP. Please try again.",
                    "code": "otp_delivery_failed"
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        # ==========================================
        # MFA CHALLENGE RESPONSE
        # ==========================================

        return Response(
            {
                "message": "OTP sent successfully to registered email.",
                "mfa_required": True,
                "challenge_id": str(otp_record.challenge_id),
                "email": user.email
            },
            status=status.HTTP_202_ACCEPTED
        )


class UsernameRoleCheckView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]

    AUDITEE_ROLE_ID = 3

    def post(self, request):

        username = request.data.get(
            "username", ""
        ).strip()

        if not username:
            return Response(
                {
                    "message": "Username is required",
                    "code": "username_required"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        user = User.objects.filter(
            username__iexact=username
        ).only(
            "id",
            "role_id"
        ).first()

        if not user:

            return Response(
                {
                    "is_auditee": False,
                    "audit_options": []
                },
                status=status.HTTP_200_OK
            )

        is_auditee = (
            user.role_id == self.AUDITEE_ROLE_ID
        )

        audit_options = []

        if is_auditee:

            audit_options = [
                {
                    "value": "self_check",
                    "label": "Self-Check"
                },
                {
                    "value": "third_party",
                    "label": "Third Party Audit"
                }
            ]

        return Response(
            {
                "is_auditee": is_auditee,
                "audit_options": audit_options
            },
            status=status.HTTP_200_OK
        )

# =========================================================
# REFRESH TOKEN
# =========================================================

from rest_framework_simplejwt.exceptions import TokenError



from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken


class RefreshTokenView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        refresh_token = request.data.get("refresh")

        if not refresh_token:
            return Response(
                {
                    "status": "error",
                    "message": "Refresh token missing",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            refresh = RefreshToken(refresh_token)

            return Response(
                {
                    "status": "success",
                    "message": "Token refreshed successfully",
                    "access": str(refresh.access_token),
                },
                status=status.HTTP_200_OK,
            )

        except TokenError:
            return Response(
                {
                    "status": "error",
                    "message": "Invalid or expired refresh token",
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

# =========================================================
# LOGOUT
# =========================================================

class LogoutView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        try:

            refresh_token = request.data.get(
                'refresh'
            )

            if refresh_token:

                token = RefreshToken(
                    refresh_token
                )

                token.blacklist()

        except Exception:
            pass

        return Response(
            {
                "message":
                "Logout successful"
            },
            status=status.HTTP_200_OK
        )

# =========================================================
# AUDITOR LIST
# =========================================================



class AuditorListView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request):
        active_audit_statuses = [
            Audit.Status.PENDING_ACCEPTANCE,
            Audit.Status.ASSIGNED,
            Audit.Status.IN_PROGRESS,
        ]

        active_review_statuses = [
            Audit.Status.UNDER_REVIEW,
            Audit.Status.ONGOING_REVIEW,
        ]

        auditors = (
            User.objects
            .filter(
                role__name__iexact="auditor",
            )
            .annotate(
                active_audits=Count(
                    "audits",
                    filter=Q(
                        audits__status__in=active_audit_statuses
                    ),
                    distinct=True,
                ),
                active_reviews=Count(
                    "reviews",
                    filter=Q(
                        reviews__status__in=active_review_statuses
                    ),
                    distinct=True,
                ),
            )
            .annotate(
                total_active_workload=Coalesce(
                    F("active_audits"),
                    0,
                    output_field=IntegerField(),
                )
                + Coalesce(
                    F("active_reviews"),
                    0,
                    output_field=IntegerField(),
                )
            )
            .order_by(
                "total_active_workload",
                "username",
            )
        )

        serializer = AuditorListSerializer(
            auditors,
            many=True,
        )

        return Response(
            {
                "status": "success",
                "count": auditors.count(),
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )




# =========================================================
# ADMIN USER BASIC DETAIL
# =========================================================

class AdminUserBasicDetailView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):

        user = request.user

        if not (
            user.role and
            user.role.name.lower() == 'admin'
        ):

            return Response(
                {
                    "message":
                    "Only admin can access this"
                },
                status=status.HTTP_403_FORBIDDEN
            )

        target_user = get_object_or_404(
            User,
            id=user_id
        )

        serializer = UserBasicSerializer(
            target_user
        )

        return Response({

            "status": "success",

            "data": serializer.data

        }, status=status.HTTP_200_OK)


# =========================================================
# ADMIN USER LIST
# =========================================================

class AdminUserListView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):

        user = request.user

        if not (
            user.role and
            user.role.name.lower() == 'admin'
        ):

            return Response(
                {
                    "message":
                    "Only admin can view users"
                },
                status=status.HTTP_403_FORBIDDEN
            )

        users = User.objects.exclude(
            role__name__iexact='admin'
        ).order_by('id')

        serializer = UserListSerializer(
            users,
            many=True
        )

        return Response({

            "status": "success",

            "count": len(serializer.data),

            "data": serializer.data

        }, status=status.HTTP_200_OK)

# =========================================================
# USER STATUS UPDATE
# =========================================================


class UserStatusUpdateView(APIView):

    permission_classes = [IsAuthenticated]

    def patch(self, request, user_id):

        current_user = request.user

        if not (
            current_user.role and
            current_user.role.name.lower() == 'admin'
        ):
            return Response(
                {
                    "message": "Only admin can perform this action"
                },
                status=status.HTTP_403_FORBIDDEN
            )

        try:
            user = User.objects.get(id=user_id)

        except User.DoesNotExist:
            return Response(
                {
                    "message": "User not found"
                },
                status=status.HTTP_404_NOT_FOUND
            )

        if (
            user.role and
            user.role.name.lower() == "admin"
        ):
            return Response(
                {
                    "message": "Cannot modify admin user"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer = UserStatusUpdateSerializer(
            user,
            data=request.data,
            partial=True
        )

        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST
            )

        new_status = serializer.validated_data.get('status')

        if not new_status:
            return Response(
                {
                    "message": "status field is required"
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Capture previous status
        previous_status = user.status

        # Verify email before account approval
        if new_status == 'approved' and not user.email_verified:
            return Response(
                {
                    "message": "Cannot approve an account with an unverified email."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if new_status == 'approved':
            user.status = 'approved'
            user.is_active = True

        elif new_status == 'rejected':
            user.status = 'rejected'
            user.is_active = False

        user.save()

        email_sent = None

        # Send approval email only on status transition
        if new_status == 'approved' and previous_status != 'approved':
            try:
                email_sent = send_account_approval_email(
                    user.email,
                    user.first_name
                )
            except Exception:
                logger.exception(
                    "Account approval email failed for user ID %s",
                    user.id
                )
                email_sent = False

        return Response(
            {
                "status": "success",
                "message": f"User {new_status} successfully",
                "user_id": user.id,
                "new_status": user.status,
                "approval_email_sent": email_sent
            },
            status=status.HTTP_200_OK
        )




class CaptchaView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):

        captcha_key = CaptchaStore.generate_key()

        captcha_image = captcha_image_url(captcha_key)

        return Response(
            {
                "captcha_key": captcha_key,
                "captcha_image": captcha_image
            },
            status=status.HTTP_200_OK
        )


    
# =========================================================
# USER PROFILE
# =========================================================

class UserProfileView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserProfileSerializer(request.user)

        return Response(
            {
                "status": "success",
                "message": "Profile retrieved successfully.",
                "data": serializer.data
            },
            status=status.HTTP_200_OK
        )

    def patch(self, request):
        serializer = UserProfileSerializer(
            request.user,
            data=request.data,
            partial=True
        )

        if not serializer.is_valid():
            return Response(
                {
                    "status": "error",
                    "message": "Profile validation failed.",
                    "errors": serializer.errors
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer.save()

        return Response(
            {
                "status": "success",
                "message": "Profile updated successfully.",
                "data": serializer.data
            },
            status=status.HTTP_200_OK
        )


# =========================================================
# CHANGE PASSWORD
# =========================================================

class ChangePasswordView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = ChangePasswordSerializer(
            data=request.data,
            context={"request": request}
        )

        if not serializer.is_valid():
            return Response(
                {
                    "status": "error",
                    "message": "Password change failed.",
                    "errors": serializer.errors
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        user = request.user

        user.set_password(
            serializer.validated_data["new_password"]
        )

        user.save(update_fields=["password"])

        return Response(
            {
                "status": "success",
                "message": "Password changed successfully."
            },
            status=status.HTTP_200_OK
        )

class VerifyOTPView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]

    MAX_ATTEMPTS = 5

    def post(self, request):

        challenge_id = request.data.get("challenge_id")
        otp_value = request.data.get("otp")

        # ==========================================
        # INPUT VALIDATION
        # ==========================================

        if not challenge_id or not otp_value:
            return Response(
                {
                    "message": "Challenge ID and OTP are required."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if (
            not isinstance(otp_value, str)
            or len(otp_value) != 6
            or not otp_value.isdigit()
        ):
            return Response(
                {
                    "message": "OTP must be a valid 6-digit number."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            challenge_id = UUID(str(challenge_id))
        except (ValueError, TypeError, AttributeError):
            return Response(
                {
                    "message": "Invalid challenge ID."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # ==========================================
        # OTP VERIFICATION
        # ==========================================

        try:
            with transaction.atomic():

                otp_record = (
                    OTP.objects
                    .select_for_update()
                    .select_related("user")
                    .get(
                        challenge_id=challenge_id,
                        purpose="mfa",
                        is_verified=False
                    )
                )

                # Check OTP expiry
                if otp_record.is_expired():
                    otp_record.delete()

                    return Response(
                        {
                            "message": "OTP expired. Please login again.",
                            "code": "otp_expired"
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Check maximum attempts
                if otp_record.attempts >= self.MAX_ATTEMPTS:
                    otp_record.delete()

                    return Response(
                        {
                            "message": "Maximum OTP attempts exceeded. Please login again.",
                            "code": "otp_attempts_exceeded"
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Verify hashed OTP
                if not check_password(
                    otp_value,
                    otp_record.otp
                ):

                    otp_record.attempts += 1
                    otp_record.save(update_fields=["attempts"])

                    return Response(
                        {
                            "message": "Invalid OTP.",
                            "code": "invalid_otp",
                            "remaining_attempts": (
                                self.MAX_ATTEMPTS - otp_record.attempts
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # ==========================================
                # USER STATUS VALIDATION
                # ==========================================

                user = otp_record.user

                if user.status != "approved" or not user.is_active:
                    otp_record.delete()

                    return Response(
                        {
                            "message": "Account is not approved or active."
                        },
                        status=status.HTTP_403_FORBIDDEN
                    )

                # ==========================================
                # CONSUME OTP
                # ==========================================

                otp_record.delete()

                # ==========================================
                # GENERATE JWT TOKENS
                # ==========================================

                refresh = RefreshToken.for_user(user)
                access = refresh.access_token

                # ==========================================
                # SUCCESS RESPONSE
                # ==========================================

                return Response(
                    {
                        "message": "Login successful",
                        "access": str(access),
                        "refresh": str(refresh),

                        "user": {
                            "id": user.id,
                            "username": user.username,
                            "email": user.email,
                            "first_name": user.first_name,
                            "last_name": user.last_name,
                            "role": (
                                user.role.id
                                if user.role else None
                            ),
                            "status": user.status,
                            "auth_provider": user.auth_provider
                        }
                    },
                    status=status.HTTP_200_OK
                )

        except OTP.DoesNotExist:
            return Response(
                {
                    "message": "Invalid or expired OTP challenge.",
                    "code": "invalid_challenge"
                },
                status=status.HTTP_400_BAD_REQUEST
            )
class ResendOTPView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        challenge_id = request.data.get("challenge_id")

        if not challenge_id:
            return Response(
                {"message": "Challenge ID is required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            otp_record = OTP.objects.select_related("user").get(
                challenge_id=challenge_id,
                purpose="mfa",
                is_verified=False
            )
        except (OTP.DoesNotExist, ValueError):
            return Response(
                {"message": "Invalid or expired OTP challenge."},
                status=status.HTTP_400_BAD_REQUEST
            )

        user = otp_record.user

        if user.status != "approved" or not user.is_active:
            otp_record.delete()
            return Response(
                {"message": "Your account is not active or approved."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Maximum 3 resends
        if otp_record.resend_count >= 3:
            return Response(
                {"message": "Maximum OTP resend limit reached. Please login again."},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        # 60-second resend cooldown
        elapsed = (timezone.now() - otp_record.created_at).total_seconds()

        if elapsed < 60:
            return Response(
                {
                    "message": "Please wait before requesting another OTP.",
                    "retry_after": int(60 - elapsed)
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        otp_value = generate_email_otp()

        try:
            send_login_otp(user.email, otp_value)
        except Exception:
            logger.exception(
                "MFA OTP resend failed for user_id=%s", user.id
            )
            return Response(
                {"message": "Unable to send OTP. Please try again later."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        # Replace the previous OTP only after successful email delivery
        otp_record.otp = make_password(otp_value)
        otp_record.created_at = timezone.now()
        otp_record.attempts = 0
        otp_record.resend_count += 1

        otp_record.save(update_fields=[
            "otp",
            "created_at",
            "attempts",
            "resend_count"
        ])

        return Response(
            {
                "message": "A new OTP has been sent to your registered email.",
                "mfa_required": True,
                "challenge_id": str(otp_record.challenge_id),
                "email": user.email,
                "expires_in": 300,
                "resends_remaining": 3 - otp_record.resend_count
            },
            status=status.HTTP_200_OK
        )



class VerifyEmailOTPView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):

        challenge_id = request.data.get("challenge_id")
        otp_value = request.data.get("otp")

        if not challenge_id or not otp_value:
            return Response(
                {
                    "message": "Challenge ID and OTP are required."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Validate challenge UUID
        try:
            challenge_id = UUID(str(challenge_id))
        except (ValueError, TypeError):
            return Response(
                {
                    "message": "Invalid challenge ID."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if not str(otp_value).isdigit() or len(str(otp_value)) != 6:
            return Response(
                {
                    "message": "OTP must be a valid 6-digit number."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            with transaction.atomic():

                temporary = TemporaryRegistration.objects.select_for_update().get(
                    challenge_id=challenge_id
                )

                # Check OTP expiry
                if temporary.is_expired():
                    temporary.delete()

                    return Response(
                        {
                            "message": "OTP has expired. Please register again.",
                            "code": "otp_expired"
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Maximum 5 attempts
                if temporary.attempts >= 5:
                    temporary.delete()

                    return Response(
                        {
                            "message": "Maximum OTP attempts exceeded. Please register again.",
                            "code": "max_attempts_exceeded"
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Verify OTP
                if not check_password(str(otp_value), temporary.otp):

                    temporary.attempts += 1
                    temporary.save(update_fields=["attempts"])

                    remaining_attempts = 5 - temporary.attempts

                    return Response(
                        {
                            "message": "Invalid OTP.",
                            "remaining_attempts": remaining_attempts
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Recheck duplicate email and username
                if User.objects.filter(
                    email__iexact=temporary.email
                ).exists():
                    temporary.delete()

                    return Response(
                        {
                            "message": "This email is already registered.",
                            "code": "email_already_exists"
                        },
                        status=status.HTTP_409_CONFLICT
                    )

                if User.objects.filter(
                    username__iexact=temporary.username
                ).exists():
                    temporary.delete()

                    return Response(
                        {
                            "message": "This username is already registered.",
                            "code": "username_already_exists"
                        },
                        status=status.HTTP_409_CONFLICT
                    )

                # Create permanent user only after OTP verification.
                # Password is already hashed in TemporaryRegistration.
                user = User.objects.create(
                    email=temporary.email,
                    username=temporary.username,
                    password=temporary.password,
                    first_name=temporary.first_name,
                    last_name=temporary.last_name,
                    organization=temporary.organization,
                    designation=temporary.designation,
                    role=temporary.role,
                    email_verified=True,
                    status="pending",
                    is_active=False
                )

                # Remove temporary registration
                temporary.delete()

                return Response(
                    {
                        "message": "Email verified successfully. Your account is pending administrator approval.",
                        "email_verified": True,
                        "account_status": user.status,
                        "approval_required": True
                    },
                    status=status.HTTP_200_OK
                )

        except TemporaryRegistration.DoesNotExist:
            return Response(
                {
                    "message": "Registration request not found or already processed.",
                    "code": "registration_not_found"
                },
                status=status.HTTP_404_NOT_FOUND
            )

        except Exception:
            logger.exception("Email verification failed")

            return Response(
                {
                    "message": "Unable to verify email. Please try again."
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )




class ResendEmailOTPView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    MAX_RESENDS = 3
    COOLDOWN_SECONDS = 60

    def post(self, request):
        challenge_id = request.data.get("challenge_id")

        if not challenge_id:
            return Response(
                {"message": "Challenge ID is required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            challenge_id = UUID(str(challenge_id))
        except (ValueError, TypeError, AttributeError):
            return Response(
                {"message": "Invalid challenge ID."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            with transaction.atomic():
                temporary = (
                    TemporaryRegistration.objects
                    .select_for_update()
                    .get(challenge_id=challenge_id)
                )

                # Check registration expiry
                if temporary.is_expired():
                    temporary.delete()

                    return Response(
                        {
                            "message": "Registration OTP has expired. Please register again.",
                            "code": "otp_expired"
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Check maximum resend limit
                if temporary.resend_count >= self.MAX_RESENDS:
                    return Response(
                        {
                            "message": "Maximum resend limit reached. Please register again."
                        },
                        status=status.HTTP_429_TOO_MANY_REQUESTS
                    )

                # Check cooldown
                elapsed = (
                    timezone.now() - temporary.created_at
                ).total_seconds()

                if elapsed < self.COOLDOWN_SECONDS:
                    return Response(
                        {
                            "message": "Please wait before requesting another OTP.",
                            "retry_after": int(
                                self.COOLDOWN_SECONDS - elapsed
                            )
                        },
                        status=status.HTTP_429_TOO_MANY_REQUESTS
                    )

                # Generate new OTP
                otp_value = generate_email_otp()

                # Send new verification email
                try:
                    email_sent = send_email_verification_otp(
                        temporary.email,
                        otp_value,
                        temporary.first_name
                    )

                    if not email_sent:
                        raise Exception("Email delivery failed")

                except Exception:
                    logger.exception(
                        "Registration OTP resend failed for challenge_id=%s",
                        challenge_id
                    )

                    return Response(
                        {
                            "message": "Unable to send OTP. Please try again."
                        },
                        status=status.HTTP_503_SERVICE_UNAVAILABLE
                    )

                # Update OTP only after successful email delivery
                temporary.otp = hash_otp(otp_value)
                temporary.created_at = timezone.now()
                temporary.attempts = 0
                temporary.resend_count += 1

                temporary.save(
                    update_fields=[
                        "otp",
                        "created_at",
                        "attempts",
                        "resend_count"
                    ]
                )

                return Response(
                    {
                        "message": "New verification OTP sent successfully.",
                        "challenge_id": str(temporary.challenge_id),
                        "email": temporary.email,
                        "expires_in": 300,
                        "resends_remaining": (
                            self.MAX_RESENDS - temporary.resend_count
                        )
                    },
                    status=status.HTTP_200_OK
                )

        except TemporaryRegistration.DoesNotExist:
            return Response(
                {
                    "message": "Invalid or expired registration challenge."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        except Exception:
            logger.exception("Registration OTP resend failed")

            return Response(
                {
                    "message": "Unable to process OTP resend request."
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
