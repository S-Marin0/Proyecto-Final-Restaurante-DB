"""
Diagnostico de conexion: muestra el error REAL de ODBC/PostgreSQL (sin imprimir claves).
Uso (desde la carpeta Restaurante):  python pruebas/diagnostico_conexion.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pyodbc
from config.conexion import construir_cadena_odbc, _obtener_credenciales_rol  # noqa: F401

print("Drivers ODBC instalados:", [d for d in pyodbc.drivers() if "ostgre" in d])
print("ODBC_DRIVER en .env    :", os.getenv("ODBC_DRIVER", "(no definido)"))
print("DB_HOST                :", os.getenv("DB_HOST", "(no definido)"))
print("DB_NAME                :", os.getenv("DB_NAME", "(no definido)"))
print("DB_PORT / SSLMODE      :", os.getenv("DB_PORT", "5432"), "/", os.getenv("DB_SSLMODE", "require"))
if "-pooler" in os.getenv("DB_HOST", ""):
    print("AVISO: el host tiene '-pooler'; use el host directo (sin -pooler).")

for rol in ("consulta", "mesero", "chef", "operacion"):
    try:
        cadena = construir_cadena_odbc(rol)
        conn = pyodbc.connect(cadena, timeout=int(os.getenv("DB_TIMEOUT", "30")))
        usuario = conn.cursor().execute("SELECT current_user").fetchone()[0]
        conn.close()
        print(f"[OK]    {rol:10s} -> conectado como {usuario}")
    except Exception as exc:  # noqa: BLE001
        texto = str(exc)
        clave = os.getenv(f"DB_PASS_{rol.upper()}", "")
        if clave:
            texto = texto.replace(clave, "***")
        print(f"[ERROR] {rol:10s} -> {texto}")
