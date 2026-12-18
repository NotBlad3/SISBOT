"""Administra las cuentas de SISBOT desde la terminal.

Uso:
    python usuarios.py                  lista las cuentas registradas
    python usuarios.py clave <usuario>  pone una contraseña nueva (si alguien la olvidó)
"""

import sys
from getpass import getpass

import psycopg

from sisbot.usuarios import ErrorCuenta, Usuarios


def main() -> None:
    cuentas = Usuarios()
    try:
        cuentas.preparar(espera=3)
        if len(sys.argv) == 3 and sys.argv[1] == "clave":
            clave = getpass("Contraseña nueva: ")
            if clave != getpass("Repítela: "):
                sys.exit("No coinciden.")
            print("Contraseña cambiada." if cuentas.cambiar_clave(sys.argv[2], clave) else "Ese usuario no existe.")
        elif len(sys.argv) == 1:
            filas = cuentas.listar()
            for f in filas:
                ultimo = f["ultimo_ingreso"].astimezone().strftime("%d/%m/%Y %H:%M") if f["ultimo_ingreso"] else "nunca"
                print(f"{f['usuario']:<30} {f['nombre']:<30} {'ADMIN' if f['rol'] == 'admin' else '':<6} último ingreso: {ultimo}")
            print(f"{len(filas)} cuenta(s).")
        else:
            print(__doc__)
    except ErrorCuenta as e:
        sys.exit(e.mensaje)
    except psycopg.OperationalError as e:
        sys.exit(f"No se pudo conectar con la base de datos. ¿Corriste 'docker compose up -d'?\n{e}")


if __name__ == "__main__":
    main()
