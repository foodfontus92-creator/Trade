# Ecosistema Intradía Dual en Tiempo Real (Binance & IQ Option)

Sistema completo de baja latencia para análisis técnico intradía (`1m` y `5m`), auditoría histórica real en PostgreSQL 16 y HUD flotante de escritorio (`always-on-top`, sin bordes, glassmorphism) con alertas sonoras sintetizadas mediante Web Audio API.

---

## Arquitectura del Proyecto

```text
.
├── docker-compose.yml       # Orquestación de market-db (PostgreSQL 16) y market-engine (Python 3.11)
├── .env.example             # Plantilla segura de variables de entorno (OWASP)
├── backend/
│   ├── Dockerfile           # Imagen endurecida con usuario no-root
│   ├── requirements.txt     # FastAPI, uvicorn, websockets, asyncpg, pandas-ta, numpy, iqoptionapi
│   ├── db/
│   │   └── init.sql         # Tabla signals + vista en tiempo real broker_metrics
│   ├── app/
│   │   ├── config.py        # Gestión segura con Pydantic SecretStr
│   │   ├── models.py        # Contratos estrictos Pydantic v2
│   │   ├── database.py      # Pool asyncpg y consultas parametrizadas
│   │   ├── analysis/        # Indicadores deterministas (EMA 9/21/50, VWAP, RSI 14, ATR 14, RVOL/TickVol) y motor 0-100
│   │   ├── providers/       # BinanceStreamProvider (WS público) e IQOptionStreamProvider (WS velas + TickVol)
│   │   ├── workers/         # AuditWorker (evaluador automático TP/SL para Binance y expiración 60s/300s para IQ Option)
│   │   ├── hub/             # Servidor WebSocket local (/ws/hud) con sincronización de reloj de vela
│   │   └── main.py          # Punto de entrada FastAPI
│   └── tests/               # Pruebas unitarias deterministas de indicadores, confluencia y auditoría
└── hud-desktop/             # Aplicación de escritorio Tauri v2 + React + TypeScript + Tailwind CSS
    ├── src/
    │   ├── components/      # TopBar, ScannerPanel, AdaptiveFooter, CombinedFeed
    │   └── services/        # Web Audio API (soundEngine.ts), WebSocket client, Tauri window controls
    └── src-tauri/           # Ventana nativa frameless, transparente y always-on-top
```

---

## Reglas de Ingeniería Implementadas

- **Cero datos simulados:** Todas las lecturas provienen exclusivamente del stream WebSocket oficial de Binance (`wss://stream.binance.com:9443`) y del stream WebSocket de velas en tiempo real de IQ Option (`get_realtime_candles`). Si faltan credenciales de IQ Option, el conector permanece en espera sin generar precios ficticios.
- **Cálculo determinista:** EMA 9, EMA 21, EMA 50, VWAP intradía, RSI 14 (Wilder), ATR 14 y Volumen Relativo / Tick Volume Relativo calculados de forma exacta con `pandas-ta` y `numpy`.
- **Seguridad OWASP:** Credenciales gestionadas únicamente por `.env` (`SecretStr`), validación estricta de payloads con Pydantic v2, puertos vinculados a `127.0.0.1`, contenedor sin privilegios root y cero credenciales expuestas en el frontend.

---

## Paso 1: Configurar Credenciales (`.env`)

Crea tu archivo `.env` a partir de la plantilla:

```bash
cp .env.example .env
```

Edita `.env` y define tus valores reales:

```env
POSTGRES_DB=trading_hud
POSTGRES_USER=hud_admin
POSTGRES_PASSWORD=TuPasswordSeguraDePostgreSQL

# Binance: los streams públicos no requieren clave API (opcional para límites REST más altos)
BINANCE_SYMBOLS=BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT

# IQ Option: requerido para recibir velas en tiempo real de Forex y OTC
IQ_EMAIL=tu_correo@ejemplo.com
IQ_PASSWORD=tu_password_iqoption
IQ_ACCOUNT_TYPE=PRACTICE
IQ_SYMBOLS=EURUSD,EURUSD-OTC,GBPUSD,GBPUSD-OTC,USDJPY-OTC
```

> **Nota:** Nunca subas `.env` a ningún repositorio Git (ya está protegido en `.gitignore`).

---

## Paso 2: Levantar Base de Datos y Motor Backend con Docker Compose

Desde la raíz del proyecto ejecuta:

```bash
docker compose up -d --build
```

Esto inicia:
1. **`market-db` (PostgreSQL 16):** Ejecuta automáticamente `backend/db/init.sql` creando la tabla `signals` y la vista en tiempo real `broker_metrics` sobre un volumen persistente (`market_db_data`).
2. **`market-engine` (FastAPI + Uvicorn):** Se conecta a PostgreSQL, abre los conectores WebSocket de Binance e IQ Option, inicia el `AuditWorker` automático y levanta el servidor WebSocket del HUD en `ws://localhost:8000/ws/hud`.

Verifica que ambos servicios estén saludables:

```bash
docker compose ps
curl -s http://127.0.0.1:8000/api/health
```

Para inspeccionar logs en vivo:

```bash
docker compose logs -f market-engine
```

---

## Paso 3: Abrir el HUD Flotante de Escritorio

### Requisitos del sistema para Tauri v2
- **Node.js 20+** y **npm**
- **Rust (`cargo`)** (`https://rustup.rs`)
- En Linux (Ubuntu/Debian): `sudo apt-get install libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev`

### Ejecutar en modo escritorio flotante (`always-on-top`)

```bash
cd hud-desktop
npm install
npm run tauri dev
```

Para compilar el ejecutable nativo instalable (`.exe`, `.dmg`, `.AppImage`/`.deb`):

```bash
cd hud-desktop
npm run tauri build
```

> Si deseas verificar rápidamente la interfaz React en navegador mientras el motor Docker está corriendo: `cd hud-desktop && npm run dev` y abre `http://127.0.0.1:1420`.

---

## Funcionamiento del Motor y Alertas

### 1. Motor de Confluencia (0 a 100)
Evalúa en cada actualización real:
- **Alineación EMAs (9 / 21 / 50):** hasta 25 pts.
- **Posición frente a VWAP y EMA 50:** hasta 20 pts.
- **RSI (14) en zonas de momentum o rechazo:** hasta 20 pts.
- **Patrones reales de acción del precio:** hasta 25 pts (`Pin Bar` con mecha > 60%, `Envolvente`, `Ruptura con Volumen/Tick Vol > 1.6x`, más detección de rechazo sobre EMA 21 o VWAP).
- **Volumen Relativo / Tick Volume Relativo (vs media de 20 velas):** hasta 10 pts.

Solo se emiten y auditan señales accionables cuando **`confidence_score >= 75`**:
- **Binance:** Calcula niveles reales basados en volatilidad (`Stop Loss = Entrada ± 1.5 * ATR`, `Take Profit = Entrada ± 2.5 * ATR`).
- **IQ Option:** Emite sincronizado a la ventana de cierre/apertura del reloj del bróker (`segundo :55` al `:00`) indicando dirección (`COMPRA / CALL` o `VENTA / PUT`) y expiración (`1 MIN` o `5 MIN`).

### 2. Alertas Sonoras Sintetizadas (Web Audio API)
Generadas mediante osciladores nativos con cooldown anti-spam por vela y botón `Mute/Unmute` en la barra superior:
- **Pre-alerta (`75 - 79`):** 1 tono corto suave a `520 Hz`.
- **Alta Confluencia (`>= 80` y `<= 10s` para cierre de vela):** Doble *ping* ascendente limpio (`660 Hz -> 880 Hz`) acompañado de un destello sutil en el borde del HUD (verde neón para `COMPRA / CALL`, rojo coral para `VENTA / PUT`).

### 3. Auditoría Automática (`AuditWorker`)
- **Binance:** Supervisa en vivo cada tick hasta alcanzar `Take Profit` (`WIN`) o `Stop Loss` (`LOSS`).
- **IQ Option:** Al cumplirse exactamente los 60 o 300 segundos desde la entrada, compara el precio real de cierre contra el precio de entrada y actualiza `WIN` o `LOSS` en PostgreSQL, refrescando al instante el marcador (`WINS`, `LOSSES`, `Win Rate %`) en el HUD.
