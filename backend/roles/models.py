from django.db import models


class Role(models.Model):
    ROLE_CHOICES = [
        ("superadmin", "Super Admin"),
        ('admin', 'Admin'),
        ('auditor', 'Auditor'),
        ('user', 'User'),
    ]

    name = models.CharField(max_length=20, choices=ROLE_CHOICES, unique=True)

    def __str__(self):
        return self.name