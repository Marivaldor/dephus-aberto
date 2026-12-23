from allauth.account.adapter import DefaultAccountAdapter
from allauth.mfa.adapter import DefaultMFAAdapter

from apps.core import crypto


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        return False  # a conta do dono é criada pelo comando `create_owner`


class MFAAdapter(DefaultMFAAdapter):
    def encrypt(self, text: str) -> str:
        return crypto.encrypt(text)

    def decrypt(self, encrypted_text: str) -> str:
        return crypto.decrypt(encrypted_text)
