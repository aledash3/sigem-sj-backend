from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.rol import ROLES

Cedula = Field(pattern=r"^\d{10}$", examples=["1700000001"], description="Cédula de 10 dígitos")
Contrasena = Field(min_length=8, max_length=72, examples=["Clave.Segura1"])
NombreRol = Field(pattern=f"^({'|'.join(ROLES)})$", examples=["CAJERO"], description=" / ".join(ROLES))


class Entrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class SesionEntrada(Entrada):
    correo: EmailStr = Field(examples=["admin@example.org"])
    contrasena: str = Field(examples=["Clave.Segura1"])


class SesionRespuesta(BaseModel):
    access_token: str
    token_type: str = "bearer"
    rol: str
    nombre_completo: str


class AdministradorInicialEntrada(Entrada):
    nombre_completo: str = Field(min_length=3, max_length=120, examples=["Carmen Pillajo"])
    cedula: str = Cedula
    correo: EmailStr = Field(examples=["admin@example.org"])
    contrasena: str = Contrasena


class UsuarioEntrada(AdministradorInicialEntrada):
    rol: str = NombreRol


class UsuarioCambios(Entrada):
    """Los campos se pueden omitir, pero no enviar como null (responde 422)."""

    nombre_completo: str = Field(default=None, min_length=3, max_length=120)
    correo: EmailStr = None
    rol: str = Field(default=None, pattern=f"^({'|'.join(ROLES)})$")
    contrasena: str = Field(default=None, min_length=8, max_length=72)


class RolRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


class UsuarioRespuesta(BaseModel):
    """Nunca incluye el hash de la contraseña."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre_completo: str
    cedula: str
    correo: str
    rol: RolRespuesta
    activo: bool
