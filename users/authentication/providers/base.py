class BaseAuthProvider:

    def authenticate(self, data):

        raise NotImplementedError(
            "Authenticate method must be implemented"
        )