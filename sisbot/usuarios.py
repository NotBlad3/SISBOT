"""Cuentas y sesiones de SISBOT, guardadas en PostgreSQL (contenedor sisbot-db).

- La contraseña nunca se guarda: solo su hash scrypt con una sal distinta por usuario.
- La sesión es un código aleatorio que viaja en una cookie HttpOnly; en la base
  solo queda su SHA-256, así que leer la tabla no permite entrar como otra persona.

- Hay UNA sola cuenta de administrador. La crea el servidor al iniciar con
  ADMIN_USUARIO y ADMIN_CLAVE, y la propia base impide que exista otra.
- Las cuentas de estudiante solo las crea el administrador, desde Ajustes.

Variables (.env): POSTGRES_PASSWORD o DATABASE_URL, SESION_DIAS (7),
ADMIN_USUARIO (admin.sisbot), ADMIN_CLAVE (solo se usa para crear la cuenta).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import threading
import time

import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from . import config

PATRON_USUARIO = re.compile(r"[a-z0-9._@+-]{4,60}")
MIN_CLAVE, MAX_CLAVE = 8, 128
MAX_NOMBRE = 40
# Freno a quien prueba contraseñas: tras estos fallos se espera.
MAX_FALLOS, ESPERA_FALLOS = 6, 300

_SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024, "dklen": 32}

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario        TEXT NOT NULL UNIQUE,
    nombre         TEXT NOT NULL,
    clave          TEXT NOT NULL,
    creado         TIMESTAMPTZ NOT NULL DEFAULT now(),
    ultimo_ingreso TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS sesiones (
    token_hash TEXT PRIMARY KEY,
    usuario_id BIGINT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    creada     TIMESTAMPTZ NOT NULL DEFAULT now(),
    expira     TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS sesiones_usuario ON sesiones (usuario_id);
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS rol TEXT NOT NULL DEFAULT 'estudiante'
    CHECK (rol IN ('estudiante', 'admin'));
CREATE UNIQUE INDEX IF NOT EXISTS un_solo_admin ON usuarios (rol) WHERE rol = 'admin';
"""


class ErrorCuenta(Exception):
    """Error que se le puede mostrar al usuario, con su estado HTTP."""

    def __init__(self, estado: int, mensaje: str) -> None:
        super().__init__(mensaje)
        self.estado = estado
        self.mensaje = mensaje


def _texto(valor: object) -> str:
    return valor if isinstance(valor, str) else ""


def cifrar_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    resumen = hashlib.scrypt(clave.encode("utf-8"), salt=sal, **_SCRYPT)
    return "scrypt$" + base64.b64encode(sal).decode() + "$" + base64.b64encode(resumen).decode()


def clave_correcta(clave: str, guardada: str) -> bool:
    _, sal, resumen = guardada.split("$")
    calculado = hashlib.scrypt(clave.encode("utf-8"), salt=base64.b64decode(sal), **_SCRYPT)
    return hmac.compare_digest(calculado, base64.b64decode(resumen))


def validar_nombre(nombre: object) -> str:
    nombre = " ".join(_texto(nombre).split())
    if not nombre or len(nombre) > MAX_NOMBRE:
        raise ErrorCuenta(400, f"Escribe tu nombre (hasta {MAX_NOMBRE} caracteres).")
    return nombre


def validar_clave(clave: object) -> str:
    clave = _texto(clave)
    if len(clave) < MIN_CLAVE:
        raise ErrorCuenta(400, f"La contraseña debe tener al menos {MIN_CLAVE} caracteres.")
    if len(clave) > MAX_CLAVE:
        raise ErrorCuenta(400, f"La contraseña no puede pasar de {MAX_CLAVE} caracteres.")
    return clave


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Usuarios:
    def __init__(self) -> None:
        self.dias = config.leer_entero("SESION_DIAS", 7)
        self.admin = (config.leer("ADMIN_USUARIO") or "admin.sisbot").strip().lower()
        self._conexion = config.leer("DATABASE_URL") or make_conninfo(
            host=config.leer("POSTGRES_HOST", "127.0.0.1"),
            port=config.leer_entero("POSTGRES_PUERTO", 5433),
            dbname="sisbot", user="sisbot", password=config.leer("POSTGRES_PASSWORD", ""),
        )
        self._fallos: dict[tuple[str, str], list[float]] = {}
        self._candado = threading.Lock()
        self._turno_hash = threading.BoundedSemaphore(4)     # scrypt usa ~32 MB por cálculo
        self._clave_falsa = cifrar_clave(secrets.token_hex(8))

    def abrir(self) -> psycopg.Connection:
        return psycopg.connect(self._conexion, connect_timeout=5, row_factory=dict_row)

    def preparar(self, espera: float = 20) -> None:
        """Crea las tablas si faltan. Espera un poco por si Docker recién arrancó."""
        limite = time.monotonic() + espera
        while True:
            try:
                with self.abrir() as con:
                    con.execute(ESQUEMA)
                    con.execute("DELETE FROM sesiones WHERE expira < now()")
                    self._crear_admin(con)
                return
            except psycopg.OperationalError as e:
                if "password authentication" in str(e) or time.monotonic() > limite:
                    raise
                time.sleep(1)

    def _crear_admin(self, con: psycopg.Connection) -> None:
        """Crea la única cuenta de administrador, si todavía no existe."""
        if con.execute("SELECT 1 FROM usuarios WHERE rol = 'admin'").fetchone():
            return
        clave = config.leer("ADMIN_CLAVE")
        if not clave:
            print("[!] No hay administrador: pon ADMIN_CLAVE en el .env y reinicia.")
            return
        if not PATRON_USUARIO.fullmatch(self.admin) or not MIN_CLAVE <= len(clave) <= MAX_CLAVE:
            print(f"[!] No se creó el administrador: revisa ADMIN_USUARIO y ADMIN_CLAVE (mínimo {MIN_CLAVE} caracteres).")
            return
        fila = con.execute("INSERT INTO usuarios (usuario, nombre, clave, rol) VALUES (%s, 'Administrador', %s, 'admin')"
                           " ON CONFLICT DO NOTHING RETURNING id", (self.admin, cifrar_clave(clave))).fetchone()
        if fila:
            print(f"Cuenta de administrador creada: {self.admin}")
        else:      # nunca se asciende una cuenta ajena que ya tenga ese nombre
            print(f"[!] El usuario '{self.admin}' ya lo tiene otra cuenta. Cambia ADMIN_USUARIO en el .env y reinicia.")

    # -- Freno de intentos --------------------------------------------------------
    def _recientes(self, llave: tuple[str, str]) -> list[float]:
        ahora = time.monotonic()
        return [t for t in self._fallos.get(llave, []) if ahora - t < ESPERA_FALLOS]

    def _anotar_fallo(self, llave: tuple[str, str]) -> None:
        with self._candado:
            if len(self._fallos) > 5000:
                self._fallos = {k: v for k in list(self._fallos) if (v := self._recientes(k))}
            self._fallos[llave] = [*self._recientes(llave), time.monotonic()]

    # -- Cuentas ------------------------------------------------------------------
    def registrar(self, nombre: object, usuario: object, clave: object) -> dict:
        """Crea una cuenta de estudiante. Solo la llama el administrador (ver servidor.py)."""
        nombre = validar_nombre(nombre)
        usuario = _texto(usuario).strip().lower()
        if not PATRON_USUARIO.fullmatch(usuario):
            raise ErrorCuenta(400, "El usuario debe tener de 4 a 60 letras sin tildes, números o . _ - @, sin espacios.")
        if usuario == self.admin:
            raise ErrorCuenta(409, "Ese usuario ya existe. Elige otro.")
        clave = validar_clave(clave)
        with self._turno_hash:
            cifrada = cifrar_clave(clave)
        try:
            with self.abrir() as con:
                return con.execute("INSERT INTO usuarios (usuario, nombre, clave) VALUES (%s, %s, %s)"
                                   " RETURNING id, usuario, nombre, rol", (usuario, nombre, cifrada)).fetchone()
        except psycopg.errors.UniqueViolation:
            raise ErrorCuenta(409, "Ese usuario ya existe. Elige otro.") from None

    def entrar(self, usuario: object, clave: object, ip: str, solo_admin: bool = False) -> tuple[dict, str]:
        usuario, clave = _texto(usuario).strip().lower()[:60], _texto(clave)[:MAX_CLAVE + 1]
        if not usuario or not clave:
            raise ErrorCuenta(400, "Escribe tu usuario y tu contraseña.")
        llave = (ip, usuario)
        with self._candado:
            if len(self._recientes(llave)) >= MAX_FALLOS:
                raise ErrorCuenta(429, "Demasiados intentos. Espera 5 minutos y vuelve a probar.")
        with self.abrir() as con:
            fila = con.execute("SELECT id, usuario, nombre, rol, clave FROM usuarios WHERE usuario = %s", (usuario,)).fetchone()
        # Si el usuario no existe se calcula igual un hash: la demora no revela qué cuentas hay.
        with self._turno_hash:
            correcta = clave_correcta(clave, fila["clave"] if fila else self._clave_falsa)
        if not fila or not correcta:
            self._anotar_fallo(llave)
            raise ErrorCuenta(401, "Usuario o contraseña incorrectos.")
        with self._candado:
            self._fallos.pop(llave, None)
        if solo_admin and fila["rol"] != "admin":
            raise ErrorCuenta(403, "Esta cuenta no es de administrador. Usa el inicio de sesión normal.")
        with self.abrir() as con:
            con.execute("UPDATE usuarios SET ultimo_ingreso = now() WHERE id = %s", (fila["id"],))
            con.execute("DELETE FROM sesiones WHERE expira < now()")
            token = self._crear_sesion(con, fila["id"])
        del fila["clave"]
        return fila, token

    def cambiar_nombre(self, usuario_id: int, nombre: object) -> dict:
        with self.abrir() as con:
            return con.execute("UPDATE usuarios SET nombre = %s WHERE id = %s RETURNING id, usuario, nombre, rol",
                               (validar_nombre(nombre), usuario_id)).fetchone()

    def cambiar_clave(self, usuario: str, clave: str) -> bool:
        """Pone una contraseña nueva y cierra todas las sesiones de esa cuenta."""
        cifrada = cifrar_clave(validar_clave(clave))
        with self.abrir() as con:
            fila = con.execute("UPDATE usuarios SET clave = %s WHERE usuario = %s RETURNING id",
                               (cifrada, usuario.strip().lower())).fetchone()
            if fila:
                con.execute("DELETE FROM sesiones WHERE usuario_id = %s", (fila["id"],))
        return fila is not None

    def listar(self) -> list[dict]:
        with self.abrir() as con:
            return con.execute("SELECT usuario, nombre, rol, creado, ultimo_ingreso FROM usuarios ORDER BY rol, creado").fetchall()

    # -- Sesiones -----------------------------------------------------------------
    def _crear_sesion(self, con: psycopg.Connection, usuario_id: int) -> str:
        token = secrets.token_urlsafe(32)
        con.execute("INSERT INTO sesiones (token_hash, usuario_id, expira) VALUES (%s, %s, now() + make_interval(days => %s))",
                    (_hash_token(token), usuario_id, self.dias))
        return token

    def de_sesion(self, token: str | None) -> dict | None:
        if not token:
            return None
        with self.abrir() as con:
            return con.execute(
                "SELECT u.id, u.usuario, u.nombre, u.rol FROM sesiones s JOIN usuarios u ON u.id = s.usuario_id"
                " WHERE s.token_hash = %s AND s.expira > now()", (_hash_token(token),)).fetchone()

    def salir(self, token: str | None) -> None:
        if token:
            with self.abrir() as con:
                con.execute("DELETE FROM sesiones WHERE token_hash = %s", (_hash_token(token),))
