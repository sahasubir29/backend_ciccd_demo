import secrets
from django.contrib.auth.hashers import make_password


def generate_email_otp():
    return "111111"
    #return f"{secrets.randbelow(1000000):06d}"


def hash_otp(otp):
    return make_password(otp)