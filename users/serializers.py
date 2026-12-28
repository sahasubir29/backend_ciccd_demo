from rest_framework import serializers
from django.contrib.auth import authenticate, get_user_model
from django.utils import timezone
from django.contrib.auth.password_validation import validate_password
from django.core.validators import RegexValidator

User = get_user_model()
class AuditorListSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()
    email_id = serializers.EmailField(source="email")

    active_audits = serializers.IntegerField(read_only=True)
    active_reviews = serializers.IntegerField(read_only=True)
    total_active_workload = serializers.IntegerField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "full_name",
            "username",
            "email_id",
            "active_audits",
            "active_reviews",
            "total_active_workload",
        ]

    def get_full_name(self, obj):
        return f"{obj.first_name} {obj.last_name}".strip()
    
    
class RegisterSerializer(serializers.ModelSerializer):

    password = serializers.CharField(
        write_only=True,
        min_length=8,
        validators=[
            RegexValidator(
                regex=r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^\w\s]).{8,}$',
                message=(
                    "Password must contain at least one uppercase letter, "
                    "one lowercase letter, one number, and one special character."
                )
            )
        ]
    )

    class Meta:
        model = User
        fields = [
            "email",
            "username",
            "password",
            "first_name",
            "last_name",
            "organization",
            "designation",
            "role",
        ]

    def validate_email(self, value):
        value = value.strip().lower()

        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Email already exists.")

        return value

    def validate_username(self, value):
        value = value.strip()

        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Username already exists.")

        return value

    def validate_role(self, role):
        role_name = role.name.strip().lower()

        # Superadmin must never be created through public registration.
        if role_name == "superadmin":
            raise serializers.ValidationError(
                "Superadmin accounts cannot be created through registration."
            )

        # Only these roles may be requested publicly.
        allowed_roles = {"user","auditee", "auditor", "admin"}

        if role_name not in allowed_roles:
            raise serializers.ValidationError(
                "This role cannot be selected during registration."
            )

        return role

    def create(self, validated_data):
        user = User.objects.create_user(**validated_data)

        # Every public registration requires approval.
        user.status = "pending"
        user.is_active = False
        user.save(update_fields=["status", "is_active"])

        return user




class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    captcha_key = serializers.CharField()
    captcha_value = serializers.CharField(
        write_only=True
    )

    def validate(self, data):

        # ==========================================
        # CAPTCHA VALIDATION
        # ==========================================

        from captcha.models import CaptchaStore

        captcha_key = data.get("captcha_key")
        captcha_value = data.get("captcha_value")

        try:
            captcha = CaptchaStore.objects.get(
                hashkey=captcha_key
            )
        except CaptchaStore.DoesNotExist:
            raise serializers.ValidationError({
                "captcha": "Invalid CAPTCHA."
            })

        if captcha.expiration < timezone.now():
            captcha.delete()

            raise serializers.ValidationError({
                "captcha": "CAPTCHA has expired."
            })

        if captcha.response.lower() != captcha_value.lower():
            raise serializers.ValidationError({
                "captcha": "Invalid CAPTCHA."
            })

        # CAPTCHA is single-use
        captcha.delete()

        # ==========================================
        # LOGIN VALIDATION
        # ==========================================

        user = authenticate(
            username=data['username'],
            password=data['password']
        )

        if not user:
            raise serializers.ValidationError({
                "Message": "Invalid username or password"
            })

        if user.status == 'pending':
            raise serializers.ValidationError({
                "Message": "Account pending admin approval"
            })

        if user.status == 'rejected':
            raise serializers.ValidationError({
                "Message": "Account has been rejected"
            })

        if not user.is_active:
            raise serializers.ValidationError({
                "Message": "Account is inactive"
            })

        data['user'] = user

        return data


class UserStatusUpdateSerializer(serializers.ModelSerializer):
    status = serializers.ChoiceField(choices=['approved', 'rejected'])

    class Meta:
        model = User
        fields = ['status']


class UserListSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'organization',
            'designation',
            'status',
            'role'
        ]

    def get_role(self, obj):
        return obj.role.name if obj.role else None

class UserBasicSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'name', 'username']

    def get_name(self, obj):
        return f"{obj.first_name} {obj.last_name}".strip()




class UserProfileSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    status = serializers.CharField(read_only=True)
    username = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "organization",
            "designation",
            "role",
            "status",
        ]

        read_only_fields = [
            "id",
            "username",
            "role",
            "status",
        ]

    def get_role(self, obj):
        return obj.role.name if obj.role else None

    def validate_email(self, value):
        value = value.strip().lower()

        existing = User.objects.filter(
            email__iexact=value
        ).exclude(pk=self.instance.pk)

        if existing.exists():
            raise serializers.ValidationError(
                "This email address is already in use."
            )

        return value


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(
        write_only=True,
        required=True
    )

    new_password = serializers.CharField(
        write_only=True,
        required=True
    )

    confirm_password = serializers.CharField(
        write_only=True,
        required=True
    )

    def validate(self, attrs):
        user = self.context["request"].user

        # Only local authentication accounts can change
        # passwords managed by this Django application.
        if user.auth_provider != "local":
            raise serializers.ValidationError({
                "detail": (
                    "Password changes are not available "
                    "for externally authenticated accounts."
                )
            })

        if not user.check_password(attrs["current_password"]):
            raise serializers.ValidationError({
                "current_password": "Current password is incorrect."
            })

        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({
                "confirm_password": "New passwords do not match."
            })

        if attrs["current_password"] == attrs["new_password"]:
            raise serializers.ValidationError({
                "new_password": (
                    "New password must be different "
                    "from the current password."
                )
            })

        validate_password(attrs["new_password"], user=user)

        return attrs
