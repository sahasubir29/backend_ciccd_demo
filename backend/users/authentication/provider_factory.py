from .providers.local import LocalAuthProvider
from .providers.google import GoogleAuthProvider
from .providers.ldap import LDAPAuthProvider


class AuthProviderFactory:

    providers = {

        'local': LocalAuthProvider(),

        'google': GoogleAuthProvider(),

        'ldap': LDAPAuthProvider(),
    }

    @classmethod
    def get_provider(cls, provider_name):

        return cls.providers.get(provider_name)