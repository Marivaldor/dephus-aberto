import uuid

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models

from apps.core.db import OwnedModel


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password, **extra):
        if not email:
            raise ValueError("Informe o e-mail.")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = None
    email = models.EmailField("e-mail", unique=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()


class Color(models.TextChoices):
    BURITI = "buriti", "Buriti"
    IPE = "ipe", "Ipê"
    GUARA = "guara", "Guará"
    ARARA = "arara", "Arara"
    QUARESMEIRA = "quaresmeira", "Quaresmeira"
    JABUTICABA = "jabuticaba", "Jabuticaba"


class Eyes(models.TextChoices):
    ROUND = "redondos", "Redondos"
    DOTS = "pontinhos", "Pontinhos"
    SMILING = "risonhos", "Risonhos"


class Accessory(models.TextChoices):
    NONE = "nenhum", "Nenhum"
    SPROUT = "broto", "Broto"
    GLASSES = "oculos", "Óculos"
    HEADPHONES = "fones", "Fones"
    HAT = "chapeu", "Chapéu"


class Avatar(OwnedModel):
    """A cara do Dephus, a mesma na web e no aplicativo. A cor também pinta as telas."""

    color = models.CharField(max_length=12, choices=Color.choices, default=Color.BURITI)
    eyes = models.CharField(max_length=12, choices=Eyes.choices, default=Eyes.ROUND)
    accessory = models.CharField(max_length=12, choices=Accessory.choices, default=Accessory.NONE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="avatar_one_per_owner")]

    def __str__(self):
        return self.get_color_display()
