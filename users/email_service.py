from django.core.mail import send_mail
from django.conf import settings


def send_login_otp(email, otp):
    subject = "DPACOMPASS - Login Verification OTP"

    message = f"""
Hello,

Your DPACOMPASS login verification OTP is:

{otp}

This OTP is valid for 5 minutes.

Do not share this OTP with anyone.

If you did not request this login, please ignore this email.

Regards,
DPACOMPASS Team
"""

    return send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [email],
        fail_silently=False
    )


def send_email_verification_otp(email, otp, first_name=""):
    subject = "DPACOMPASS - Email Verification OTP"

    message = f"""
Hello {first_name or "User"},

Thank you for registering with DPACOMPASS.

To complete your registration, please verify your email address
using the OTP provided below:

Your Email Verification OTP is:

{otp}

This OTP is valid for 5 minutes.

Do not share this OTP with anyone.

After successful email verification, your account will remain
pending until it is approved by the administrator.

If you did not initiate this registration, please ignore this email.

Regards,
DPACOMPASS Team
"""

    return send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [email],
        fail_silently=False
    )



def send_account_approval_email(email, first_name=""):
    subject = "DPACOMPASS - Account Approved"

    message = f"""
Hello {first_name or "User"},

Good news!

Your DPACOMPASS account has been successfully approved
by the administrator.

You can now log in to DPACOMPASS using your registered
email address and password.

Thank you for registering with DPACOMPASS.

Regards,
DPACOMPASS Team
"""

    return send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [email],
        fail_silently=False
    )
