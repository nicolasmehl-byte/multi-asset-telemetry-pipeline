"""Diagnostico de Modbus TCP para el gateway del chiller Trane."""

import socket
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import IP_CHILLER_TRANE, MODBUS_SLAVE_ID

GATEWAY_IP = IP_CHILLER_TRANE
PORT = 502
# Empeza por el Unit ID configurado en config.py. Amplia, por ejemplo, a
# range(1, 248) solo si no hay respuesta y el barrido largo es aceptable.
SLAVE_ID_RANGE = range(MODBUS_SLAVE_ID, MODBUS_SLAVE_ID + 1)
FUNCTION_CODES = (3, 4)
START_REG = 0
END_REG = 255
INTER_QUERY_DELAY = 0.1
TIMEOUT = 0.5
CONFIG_SERIE_ACTUAL = "9600-8-N-1"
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


def _recv_exact(sock: socket.socket, length: int) -> bytes:
    """Recibe exactamente length bytes o informa si la conexion se corta."""
    data = bytearray()
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise ConnectionError(
                f"conexion cerrada tras recibir {len(data)} de {length} bytes"
            )
        data.extend(chunk)
    return bytes(data)


def leer_registros_tcp(
    sock: socket.socket,
    slave_id: int,
    function_code: int,
    address: int,
    count: int = 1,
    transaction_id: int = 1,
) -> tuple[list[int] | None, str]:
    """Consulta FC03/FC04, recibe la trama MBAP completa y valida la respuesta."""
    if function_code not in FUNCTION_NAMES:
        raise ValueError(f"Funcion Modbus no soportada: {function_code}")
    if not 1 <= slave_id <= 247:
        raise ValueError(f"Slave ID fuera de rango: {slave_id}")
    if not 0 <= address <= 0xFFFF or not 1 <= count <= 125:
        raise ValueError("Direccion o cantidad de registros fuera de rango")

    pdu = bytes([function_code]) + address.to_bytes(2, "big") + count.to_bytes(2, "big")
    length = 1 + len(pdu)
    request = (
        transaction_id.to_bytes(2, "big")
        + b"\x00\x00"
        + length.to_bytes(2, "big")
        + bytes([slave_id])
        + pdu
    )

    try:
        sock.sendall(request)
        header = _recv_exact(sock, 6)
        response_transaction_id = int.from_bytes(header[0:2], "big")
        protocol_id = int.from_bytes(header[2:4], "big")
        response_length = int.from_bytes(header[4:6], "big")

        if response_transaction_id != transaction_id:
            return None, f"ID de transaccion inesperado ({response_transaction_id})"
        if protocol_id != 0:
            return None, f"Protocol ID invalido ({protocol_id})"
        if not 3 <= response_length <= 254:
            return None, f"longitud MBAP invalida ({response_length})"

        body = _recv_exact(sock, response_length)
    except (socket.timeout, TimeoutError):
        return None, "timeout"
    except (ConnectionError, OSError) as exc:
        return None, f"error de recepcion: {exc}"

    response_slave_id = body[0]
    response_function = body[1]
    if response_slave_id != slave_id:
        return None, f"Slave ID inesperado ({response_slave_id})"
    if response_function == (function_code | 0x80):
        if len(body) != 3:
            return None, "trama de excepcion Modbus con longitud invalida"
        error_code = body[2]
        detail = EXCEPTION_NAMES.get(error_code, "codigo desconocido")
        return None, f"excepcion_modbus({error_code}: {detail})"
    if response_function != function_code:
        return None, f"funcion inesperada (FC{response_function:02X})"

    byte_count = body[2]
    expected_byte_count = count * 2
    if byte_count != expected_byte_count or len(body) != 3 + byte_count:
        return None, (
            f"cantidad de bytes invalida ({byte_count}; esperada "
            f"{expected_byte_count})"
        )

    payload = body[3:]
    values = [
        int.from_bytes(payload[index : index + 2], "big")
        for index in range(0, len(payload), 2)
    ]
    return values, "OK"


def consultar_gateway(slave_id, function_code, address, transaction_id):
    try:
        with socket.create_connection((GATEWAY_IP, PORT), timeout=TIMEOUT) as sock:
            sock.settimeout(TIMEOUT)
            return leer_registros_tcp(
                sock,
                slave_id,
                function_code,
                address,
                count=1,
                transaction_id=transaction_id,
            )
    except (socket.timeout, TimeoutError):
        return None, "timeout al conectar"
    except OSError as exc:
        return None, f"error de conexion: {exc}"
    finally:
        time.sleep(INTER_QUERY_DELAY)


def escanear_registros():
    print(f"Gateway: {GATEWAY_IP}:{PORT} | Serie configurada: {CONFIG_SERIE_ACTUAL}")
    print(
        f"Escaneando IDs {SLAVE_ID_RANGE.start}-{SLAVE_ID_RANGE.stop - 1}, "
        f"FC03/FC04, registros {START_REG}-{END_REG}.\n"
        "Se abre una conexion TCP por consulta para evitar que respuestas "
        "tardias contaminen la siguiente lectura.\n"
    )

    resultados = []
    transaction_id = 1
    total_addresses = END_REG - START_REG + 1
    for slave_id in SLAVE_ID_RANGE:
        for function_code in FUNCTION_CODES:
            valid_count = 0
            exception_count = 0
            first_exception = None
            print(
                f"\nID {slave_id} | {FUNCTION_NAMES[function_code]} "
                f"| registros {START_REG}-{END_REG}"
            )
            for address in range(START_REG, END_REG + 1):
                values, status = consultar_gateway(
                    slave_id,
                    function_code,
                    address,
                    transaction_id,
                )
                transaction_id = (transaction_id + 1) & 0xFFFF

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
                resultados.append(
                    (
                        slave_id,
                        function_code,
                        valid_count,
                        exception_count,
                        first_exception,
                    )
                )
    return resultados


if __name__ == "__main__":
    resultados = escanear_registros()
    print("\n" + "=" * 65)
    if not resultados:
        print(
            "No hubo respuestas Modbus validas ni excepciones en el rango probado. "
            "Amplia SLAVE_ID_RANGE o END_REG solo despues de confirmar "
            "la direccion y el mapa probable."
        )
    else:
        print("Combinaciones con alguna respuesta del equipo:")
        for (
            slave_id,
            function_code,
            valid_count,
            exception_count,
            first_exception,
        ) in resultados:
            print(
                f"ID {slave_id} | {FUNCTION_NAMES[function_code]}: "
                f"{valid_count} lecturas validas, "
                f"{exception_count} excepciones Modbus"
            )
            if first_exception:
                address, status = first_exception
                print(f"  Primera excepcion: registro {address}: {status}")
    print("=" * 65)
