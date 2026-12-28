from django.urls import path
from .views import RegisterView, LoginView,VerifyOTPView,ResendOTPView
from .views import AdminUserListView ,UserStatusUpdateView , AdminUserBasicDetailView, AuditorListView,LogoutView,RefreshTokenView
from .views import UserProfileView, ChangePasswordView, UsernameRoleCheckView
from .views import CaptchaView,VerifyEmailOTPView,ResendEmailOTPView
urlpatterns = [
    path('register/', RegisterView.as_view()),
    # Username role check before login
    path(
        'username-role-check/',
        UsernameRoleCheckView.as_view(),
        name='username-role-check'
    ),
    path('login/', LoginView.as_view()),
    path('admin/users/', AdminUserListView.as_view()),
    path('users/<int:user_id>/status/', UserStatusUpdateView.as_view()),
    path('admin/user/<int:user_id>/', AdminUserBasicDetailView.as_view()),
    path('admin/get/auditors', AuditorListView.as_view()),
    path("refresh/",RefreshTokenView.as_view(),name="refresh-token"),
    path('logout', LogoutView.as_view()),
    path('captcha/',CaptchaView.as_view(),name='captcha'),
    path("profile/", UserProfileView.as_view(), name="user-profile"),
    path(
        "change-password/",
        ChangePasswordView.as_view(),
        name="change-password"
    ),
    path(
    "verify-otp/",
    VerifyOTPView.as_view(),
    name="verify-otp"
),
path(
    "resend-otp/",
    ResendOTPView.as_view(),
    name="resend-otp"
),
path("verify-email/", VerifyEmailOTPView.as_view(), name="verify-email"),
path("resend-email-otp/", ResendEmailOTPView.as_view(), name="resend-email-otp"),
]