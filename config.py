# config.py
# ==============================================================================
#                 INDUSTRIAL TELEMETRY PIPELINE - CONFIGURATION
# ==============================================================================
import os

from dotenv import load_dotenv

# Carga de variables de entorno desde pass.env usando ruta absoluta
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, "pass.env"))

# ------------------------------------------------------------------------------
# 1. CONFIGURACIÓN DE RED MODBUS TCP (Gateways / Conversores Serie-Ethernet)
# ------------------------------------------------------------------------------
PORT_MODBUS = 502  # Puerto estándar de Modbus TCP (ej. conversor HF2211)
MODBUS_SLAVE_ID = 1  # Unit ID / Slave ID del controlador
MODBUS_TIMEOUT = 1.5  # Timeout en segundos para sockets Modbus

# SSID Wifi SULLAIR: HF2211A_3A94
# SSID Wifi AERCOM: HF2211A_3A88
# Direcciones IP de los gateways/equipos en la red de planta:
IP_SULLAIR_COMPRESSOR = (
    "192.168.0.128"  # IP fija asignada al conversor HF2211 del Sullair
)
IP_AERCOM_22P = "192.168.0.130"  # IP de Aercom
IP_CHILLER_TRANE = "192.168.0.196"  # IP  de Chiller trane
# ------------------------------------------------------------------------------
# 2. TIEMPOS Y FRECUENCIA DE MUESTREO (Pipeline de Adquisición)
# ------------------------------------------------------------------------------
# Intervalo de lectura en segundos para leer_telemetria.py:
# 60 = 1 muestra por minuto (recomendado para monitoreo continuo sin saturar BD)
POLLING_INTERVAL = 60

# Tiempo máximo en segundos sin recibir telemetría antes de declarar un equipo "SIN CONEXIÓN":
TIMEOUT_DESCONEXION = max(
    int(os.getenv("TIMEOUT_DESCONEXION", "200")),
    200,
    3 * POLLING_INTERVAL + 20,
)

# Zona horaria oficial de la planta:
DATA_TIMEZONE = os.getenv("DATA_TIMEZONE", "America/Argentina/Buenos_Aires")

# ------------------------------------------------------------------------------
# 3. REFERENCIA TÉCNICA - FACTORES DE CONVERSIÓN SULLAIR (WS Controller)
# ------------------------------------------------------------------------------
# Los registros del controlador Sullair entregan cuentas ADC crudas:
# - Temperatura T1 (°C): (cuentas_raw - 512) / 28.8   [Offset 512 = 0°C, 28.8 cuentas/°C]
# - Presión Línea / Sumidero (Bar): cuentas_raw / 232.0 [16 cuentas/PSI * 14.5038 PSI/Bar]
# - Horas de marcha: ((reg_hi * 32768) + reg_lo) / 60.0 [Minutos acumulados a horas]


# Configuracion luego de integracion fisica (conectado a terminal M2).
# 0- Conectar a wifi de HF2211. admin-admin
# 1- DHCP OFF
# 2- Configurar modo en AP+STA
# 3- Configurar IP STA fija en el rango de la red de planta. 192.168.0.xxx (128/140). Distinto a otro. Chequear disponibilidad con ping "IP"
# 4- Configurar SSID y Password del STA para que se conecte a la red de planta.


# Configuracion WEB SULLAIR
# System settings
# ---IPs---
# DHCP OFF
# SULLAIR WAN IP 1921.168.0.128
# SUBNET MASK 255.255.255.0
# GATEWAY 192.168.0.1
# DNS 10.10.100.254

# --Serial Port settings
# Baud rate 19200 - 8E1
# Half duplex
# CLI Disable
# Protocol setting: Modbus

# --Communicaton settings
# Protocol tcp server
# local port 502 buffer size 1024 keep alive 60 time out 100s
# protocol settings max accept 20
# security disable
# route uart


# CONFIGURACION WEB AERCOM
# System settings
# ---IPs---
# AERCOM 192.168.0.130
# --Serial Port settings
# Baud rate 9600 - 8N1
# Half duplex
# CLI Serial string   300
# Protocol setting: Modbus
# --Communicaton settings
# Protocol Tcp Server
# Local port 502 - Buffe size 1024 - keep alive 60s - timeout 0s
# 32
# Security disable - Route UART


# CONFIGURACION WEB TRANE
# System settings
# ---IPs---
# TRANE 192.168.0.196
# --Serial Port settings
# Baud rate 9600 - 8N1
# Half duplex
# CLI Serial string   300
# Protocol setting: Modbus
# --Communicaton settings
# Protocol Tcp Server
# Local port 502 - Buffe size 1024 - keep alive 60s - timeout 0s
# 32
# Security disable - Route UART
