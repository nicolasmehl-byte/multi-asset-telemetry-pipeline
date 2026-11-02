"""Diagnostico Modbus RTU sobre un tunel TCP transparente/raw."""

import socket
import time
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import IP_CHILLER_TRANE, MODBUS_SLAVE_ID

GATEWAY_IP = IP_CHILLER_TRANE
PORT = 502
# Empeza por el Unit ID configurado en config.py. Amplia solo si hace falta.
SLAVE_ID_RANGE = range(MODBUS_SLAVE_ID, MODBUS_SLAVE_ID + 1)
FUNCTION_CODES = (3, 4)
START_REG = 0
END_REG = 255
COUNT = 1
TIMEOUT = 0.5
INTER_QUERY_DELAY = 0.1
PROGRESS_EVERY = 32

FUNCTION_NAMES = {3: "FC03 Holding Registers", 4: "FC04 Input Registers"}
EXCEPTION_NAMES = {
    1: "funcion no soportada",
    2: "direccion de registro no valida",
    3: "valor de datos no valido",
    4: "fallo del dispositivo",
    5: "confirmacion",
    6: "dispositivo ocupado",
}


def calcular_crc16(data: bytes) -> bytes:
    crc = 0xFFFF
    for value in data:
        crc ^= value
        for _ in range(8):
            if crc & 1:
                crc >>= 1
                crc ^= 0xA001
            else:
                crc >>= 1
    return crc.to_bytes(2, byteorder="little")


def _recv_exact(sock: socket.socket, length: int) -> bytes:
    data = bytearray()
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise ConnectionError(
                f"conexion cerrada tras recibir {len(data)} de {length} bytes"
            )
        data.extend(chunk)
    return bytes(data)


def leer_respuesta_rtu(
    sock, expected_slave_id, expected_function_code, expected_count
):
    """Recibe y valida una respuesta RTU, incluyendo longitud y CRC16."""
    try:
        prefix = _recv_exact(sock, 2)
        response_function = prefix[1]
        if response_function == (expected_function_code | 0x80):
            frame = prefix + _recv_exact(sock, 3)
        elif response_function == expected_function_code:
            byte_count = _recv_exact(sock, 1)
            if byte_count[0] > 250 or byte_count[0] % 2:
                return None, f"cantidad de bytes invalida ({byte_count[0]})"
            frame = prefix + byte_count + _recv_exact(sock, byte_count[0] + 2)
        else:
            return None, f"funcion inesperada (FC{response_function:02X})"
    except (socket.timeout, TimeoutError):
        return None, "timeout"
    except (ConnectionError, OSError) as exc:
        return None, f"error de recepcion: {exc}"

    if frame[0] != expected_slave_id:
        return None, f"Slave ID inesperado ({frame[0]})"
    if len(frame) < 5:
        return None, "trama RTU demasiado corta"

    received_crc = frame[-2:]
    expected_crc = calcular_crc16(frame[:-2])
    if received_crc != expected_crc:
        return None, (
            f"CRC invalido (recibido {received_crc.hex()}, "
            f"esperado {expected_crc.hex()})"
        )

    if response_function == (expected_function_code | 0x80):
        error_code = frame[2]
        detail = EXCEPTION_NAMES.get(error_code, "codigo desconocido")
        return None, f"excepcion_modbus({error_code}: {detail})"

    byte_count = frame[2]
    if byte_count != expected_count * 2 or len(frame) != 3 + byte_count + 2:
        return None, f"longitud RTU invalida ({byte_count} bytes de datos)"

    values = [
        int.from_bytes(frame[index : index + 2], "big")
        for index in range(3, 3 + byte_count, 2)
    ]
    return values, "OK"


def leer_registros_transparente(
    slave_id, function_code, address, count=COUNT
):
    if function_code not in FUNCTION_NAMES:
        raise ValueError(f"Funcion Modbus no soportada: {function_code}")
    if not 1 <= slave_id <= 247:
        raise ValueError(f"Slave ID fuera de rango: {slave_id}")
    if not 0 <= address <= 0xFFFF or not 1 <= count <= 125:
        raise ValueError("Direccion o cantidad de registros fuera de rango")

    request_pdu = bytes(
        [
            slave_id,
            function_code,
            (address >> 8) & 0xFF,
            address & 0xFF,
            (count >> 8) & 0xFF,
            count & 0xFF,
        ]
    )
    request = request_pdu + calcular_crc16(request_pdu)

    try:
        with socket.create_connection((GATEWAY_IP, PORT), timeout=TIMEOUT) as sock:
            sock.settimeout(TIMEOUT)
            sock.sendall(request)
            result = leer_respuesta_rtu(sock, slave_id, function_code, count)
    except (socket.timeout, TimeoutError):
        result = (None, "timeout al conectar")
    except OSError as exc:
        result = (None, f"error de conexion: {exc}")

    time.sleep(INTER_QUERY_DELAY)
    return result


def escanear_trane_transparente():
    print(
        f"Gateway: {GATEWAY_IP}:{PORT} | Modo esperado: tunel TCP transparente/raw"
    )
    print(
        f"Escaneando IDs {SLAVE_ID_RANGE.start}-{SLAVE_ID_RANGE.stop - 1}, "
        f"FC03/FC04, registros {START_REG}-{END_REG}.\n"
    )

    encontrados = []
    for slave_id in SLAVE_ID_RANGE:
        for function_code in FUNCTION_CODES:
            valid_count = 0
            exception_count = 0
            first_exception = None
            total_addresses = END_REG - START_REG + 1
            print(
                f"\nID {slave_id} | {FUNCTION_NAMES[function_code]} "
                f"| registros {START_REG}-{END_REG}"
            )
            for address in range(START_REG, END_REG + 1):
                values, status = leer_registros_transparente(
                    slave_id,
                    function_code,
                    address,
                    count=COUNT,
                )
                if status == "OK":
                    print(
                        f"  RESPUESTA: registro {address:5d} "
                        f"(0x{address:04X}) = {values[0]}"
                    )
                    valid_count += 1
                elif status.startswith("excepcion_modbus"):
                    exception_count += 1
                    if first_exception is None:
                        first_exception = (address, status)
                        print(
                            f"  El equipo respondio Modbus en registro {address}: "
                            f"{status}"
                        )
                elif not status.startswith("timeout"):
                    print(f"  Registro {address}: {status}")

                scanned = address - START_REG + 1
                if scanned % PROGRESS_EVERY == 0 and scanned < total_addresses:
                    print(
                        f"  Progreso: {scanned}/{total_addresses} | "
                        f"lecturas validas: {valid_count} | "
                        f"excepciones Modbus: {exception_count}"
                    )

            print(
                f"  Resultado ID {slave_id} FC{function_code:02d}: "
                f"{valid_count} lecturas validas, "
                f"{exception_count} excepciones Modbus."
            )
            if valid_count or first_exception:
                encontrados.append(
                    (
                        slave_id,
                        function_code,
                        valid_count,
                        exception_count,
                        first_exception,
                    )
                )

    print("\n" + "=" * 65)
    if not encontrados:
        print(
            "No hubo respuestas Modbus RTU validas ni excepciones en el rango "
            "probado. Amplia SLAVE_ID_RANGE o END_REG solo despues de confirmar "
            "la direccion y el mapa probable."
        )
        return

    for (
        slave_id,
        function_code,
        valid_count,
        exception_count,
        first_exception,
    ) in encontrados:
        print(
            f"ID {slave_id} | {FUNCTION_NAMES[function_code]}: "
            f"{valid_count} lecturas validas, "
            f"{exception_count} excepciones Modbus"
        )
        if first_exception:
            address, status = first_exception
            print(f"  Primera excepcion: registro {address}: {status}")
    print("=" * 65)


if __name__ == "__main__":
    escanear_trane_transparente()
