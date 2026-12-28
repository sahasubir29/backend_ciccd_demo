from roles.models import Role

def run():
    roles = ['Admin', 'Auditor', 'Auditee']

    for role in roles:
        Role.objects.get_or_create(name=role)

    print("Roles seeded successfully!")