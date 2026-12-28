from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from datetime import timedelta
import uuid

class User(AbstractUser):

    AUTH_PROVIDER_CHOICES = [
        ('local', 'Local'),
        ('google', 'Google'),
        ('ldap', 'LDAP'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]

    email = models.EmailField(
        unique=True
    )
    email_verified = models.BooleanField(default=False)
    organization = models.CharField(
        max_length=255,
        blank=True
    )

    designation = models.CharField(
        max_length=255,
        blank=True
    )

    role = models.ForeignKey(
        'roles.Role',
        on_delete=models.SET_NULL,
        null=True
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='pending'
    )

    auth_provider = models.CharField(
        max_length=20,
        choices=AUTH_PROVIDER_CHOICES,
        default='local'
    )

    provider_user_id = models.CharField(
        max_length=255,
        null=True,
        blank=True
    )
    
    def __str__(self):

        return self.username


class OTP(models.Model):

    PURPOSE_CHOICES = [
        ('login', 'Login'),
        ('reset_password', 'Reset Password'),
        ('change_password', 'Change Password'),
        ('email_verification', 'Email Verification'),
        ('mfa', 'Multi Factor Authentication'),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE
    )

    # Store hashed OTP, not plaintext.
    otp = models.CharField(max_length=128)

    challenge_id = models.UUIDField(
    default=uuid.uuid4,
    unique=True,
    null=True,
    blank=True,
    editable=False
    )

    purpose = models.CharField(
        max_length=30,
        choices=PURPOSE_CHOICES
    )

    created_at = models.DateTimeField(auto_now_add=True)

    is_verified = models.BooleanField(default=False)

    attempts = models.IntegerField(default=0)
    resend_count = models.PositiveIntegerField(default=0)

    def is_expired(self):
        return timezone.now() > (
            self.created_at + timedelta(minutes=5)
        )

    def __str__(self):
        return f"{self.user.username} - {self.purpose}"



class TemporaryRegistration(models.Model):
    email = models.EmailField()
    username = models.CharField(max_length=150)
    password = models.CharField(max_length=128)

    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    organization = models.CharField(max_length=255, blank=True)
    designation = models.CharField(max_length=255, blank=True)

    role = models.ForeignKey(
        "roles.Role",
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    otp = models.CharField(max_length=128)
    challenge_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True
    )

    attempts = models.PositiveIntegerField(default=0)
    resend_count = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    def is_expired(self):
        return timezone.now() > self.created_at + timedelta(minutes=5)
