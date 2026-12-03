"""Pruebas unitarias de las nuevas reglas de reservas y facturacion.

No abren conexiones reales a Neon: las reglas horarias se prueban directamente
 y las operaciones de factura se prueban con un cursor simulado.
Ejecutar desde Restaurante con:
    python -m unittest discover -s pruebas -p "test_*.py" -v
"""

from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
import unittest
from unittest.mock import patch

from dao.errores_pg import ErrorNegocioBD
from dao.reserva_dao import (
    ESTADOS_MESA_RESERVABLES,
    _mesa_es_reservable,
    _validar_horario_servicio,
)
from dao import factura_dao


class PruebasHorarioReserva(unittest.TestCase):
    def test_reserva_dos_horas_termina_exactamente_a_cierre(self):
        inicio, fin = _validar_horario_servicio("2026-12-10 20:00:00", Decimal("2.0"))
        self.assertEqual(inicio, datetime(2026, 12, 10, 20, 0))
        self.assertEqual(fin, datetime(2026, 12, 10, 22, 0))

    def test_reserva_que_supera_cierre_se_rechaza(self):
        with self.assertRaises(ErrorNegocioBD):
            _validar_horario_servicio("2026-12-10 20:01:00", Decimal("2.0"))

    def test_inicio_a_las_diez_pm_se_rechaza(self):
        with self.assertRaises(ErrorNegocioBD):
            _validar_horario_servicio("2026-12-10 22:00:00", Decimal("1.0"))

    def test_reserva_de_una_hora_termina_a_cierre(self):
        _, fin = _validar_horario_servicio("2026-12-10 21:00:00", Decimal("1.0"))
        self.assertEqual(fin, datetime(2026, 12, 10, 22, 0))

    def test_reserva_de_una_hora_que_supera_cierre_se_rechaza(self):
        with self.assertRaises(ErrorNegocioBD):
            _validar_horario_servicio("2026-12-10 21:01:00", Decimal("1.0"))

    def test_formato_de_fecha_invalido_se_rechaza(self):
        with self.assertRaises(ErrorNegocioBD):
            _validar_horario_servicio("fecha incorrecta", Decimal("1.0"))

    def test_solo_disponible_o_reservada_se_consideran_reservables(self):
        self.assertEqual(ESTADOS_MESA_RESERVABLES, {"disponible", "reservada"})
        self.assertTrue(_mesa_es_reservable("Disponible"))
        self.assertTrue(_mesa_es_reservable("Reservada"))
        self.assertFalse(_mesa_es_reservable("Ocupada"))
        self.assertFalse(_mesa_es_reservable("Fuera de servicio"))
        self.assertFalse(_mesa_es_reservable("En limpieza"))


class ConexionFalsa:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class CursorFalso:
    def __init__(self, estado_pedido="Pendiente", factura_existente=True):
        self.estado_pedido = estado_pedido
        self.factura_existente = factura_existente
        self.resultado = None
        self.rowcount = 0
        self.inserciones_factura = 0
        self.actualizaciones_pedido = 0
        self.actualizaciones_factura = 0

    def execute(self, sql, params=()):
        consulta = " ".join(sql.lower().split())
        self.resultado = None
        self.rowcount = 0

        if "select p.id_pedido, ep.nombre_estado_pedido" in consulta:
            self.resultado = (params[0], self.estado_pedido)
        elif "from v_pedido_publico" in consulta:
            self.resultado = (25000, 0)   # total del pedido y lo ya cobrado
        elif "select id_estado_pedido from estadoPedido".lower() in consulta:
            self.resultado = (5,)
        elif "select numero_factura from factura" in consulta:
            self.resultado = (params[0],) if self.factura_existente else None
        elif "insert into factura" in consulta:
            self.inserciones_factura += 1
            self.rowcount = 1
        elif "update pedido" in consulta:
            self.actualizaciones_pedido += 1
            self.rowcount = 1
        elif "update factura" in consulta:
            self.actualizaciones_factura += 1
            self.rowcount = 1

    def fetchone(self):
        return self.resultado


class PruebasFacturacion(unittest.TestCase):
    def ejecutar_con_cursor_falso(self, estado="Pendiente", factura_existente=True):
        conexion = ConexionFalsa()
        cursor = CursorFalso(estado_pedido=estado, factura_existente=factura_existente)

        @contextmanager
        def contexto_falso(*args, **kwargs):
            try:
                yield conexion, cursor
            except Exception:
                conexion.rollback()
                raise

        return conexion, cursor, contexto_falso

    def test_no_emite_factura_para_pedido_cancelado(self):
        conexion, cursor, contexto = self.ejecutar_con_cursor_falso("Cancelado")
        with patch.object(factura_dao, "obtener_cursor", contexto):
            with self.assertRaises(ErrorNegocioBD):
                factura_dao.crear_factura(
                    "FAC-TEST-1", 7, Decimal("25000"), "Efectivo", True
                )
        self.assertEqual(cursor.inserciones_factura, 0)
        self.assertEqual(conexion.commits, 0)
        self.assertEqual(conexion.rollbacks, 1)


    def test_pedido_pendiente_puede_facturarse_y_marcarse_pagado(self):
        conexion, cursor, contexto = self.ejecutar_con_cursor_falso("Pendiente")
        with patch.object(factura_dao, "obtener_cursor", contexto):
            filas = factura_dao.crear_factura(
                "FAC-TEST-3", 9, Decimal("25000"), "Transferencia", True
            )
        self.assertEqual(filas, 1)
        self.assertEqual(cursor.inserciones_factura, 1)
        self.assertEqual(cursor.actualizaciones_pedido, 1)
        self.assertEqual(conexion.commits, 1)

    def test_no_asocia_factura_a_pedido_cancelado_al_actualizar(self):
        conexion, cursor, contexto = self.ejecutar_con_cursor_falso("Cancelado")
        with patch.object(factura_dao, "obtener_cursor", contexto):
            with self.assertRaises(ErrorNegocioBD):
                factura_dao.actualizar_factura(
                    "FAC-TEST-4", 10, Decimal("25000"), "Efectivo"
                )
        self.assertEqual(cursor.actualizaciones_factura, 0)
        self.assertEqual(conexion.commits, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
