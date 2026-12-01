# FitBook — Plataforma de Reservas de Alta Concurrencia

**FitBook** es una plataforma web para una cadena de 5 gimnasios diseñada para soportar picos de apertura de reservas (200 usuarios concurrentes con `p95 < 500 ms`), despliegue stateless multi-réplica detrás de HAProxy + Cloudflare Tunnel y cero sobreventa mediante bloqueo pesimista en PostgreSQL (`SELECT ... FOR UPDATE`).

## Arquitectura y Stack Tecnológico

- **Backend:** Python 3.12 + FastAPI (asíncrono) + Gunicorn/Uvicorn workers (`WEB_CONCURRENCY`).
- **Frontend:** Server-Side Rendering con Jinja2 + HTMX 2.0 + Tailwind CSS.
- **Base de datos:** PostgreSQL 16 (`SQLAlchemy 2.0 async` + `asyncpg`).
- **Sesiones:** Redis 7 centralizado (cookies firmadas con HMAC, `HttpOnly`, `SameSite=Lax`, `Secure` configurable y soporte de `X-Forwarded-Proto` / `X-Forwarded-For`).
- **Seguridad:** Argon2id (`argon2-cffi`), minimización estricta RGPD y contenedor multi-stage sin usuario `root`.
- **Observabilidad:** `/health` (verifica PostgreSQL `SELECT 1` y Redis `PING`) y `/metrics` (Prometheus + `fitbook_bookings_total`).

## Puesta en Marcha Local (Docker Compose)

1. Copia el archivo de variables de entorno y personaliza secretos y contraseñas:
   ```bash
   cp .env.example .env
   ```

2. Levanta PostgreSQL 16, Redis 7 y la aplicación FitBook:
   ```bash
   docker compose up --build -d
   ```

3. Accede a la aplicación en [http://localhost:8000](http://localhost:8000).
   - Al arrancar (con `SEED_ON_STARTUP=true`), `app/seed.py` crea de forma idempotente las 5 sedes (`FitBook Centro`, `Norte`, `Sur`, `Este`, `Oeste`), 25 clases dirigidas, `admin@fitbook.local` y dos clientes (`cliente1@fitbook.local`, `cliente2@fitbook.local`) con las contraseñas definidas en `.env`.
   - También puedes ejecutar el seed manualmente:
     ```bash
     docker compose exec app python -m app.seed
     ```

### Modo Multi-Réplica con HAProxy (`app1` + `app2`)

Para probar el balanceo de carga, sesiones compartidas en Redis y tolerancia a fallos en vivo:

```bash
docker compose -f docker-compose.ha.yml up --build -d
```

Accede a [http://localhost:8080](http://localhost:8080) y observa el identificador de nodo (`Instancia: app1` / `app2`) en el footer.

## Desarrollo Local sin Docker

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

## Tests y Linter

Ejecutar la suite completa de tests con `pytest`:

```bash
pytest -v
```

Ejecutar contra PostgreSQL y Redis reales:

```bash
TEST_DATABASE_URL="postgresql+asyncpg://fitbook:tu_password@localhost:5432/fitbook_test" \
TEST_REDIS_URL="redis://localhost:6379/0" \
pytest -v
```

Ejecutar el linter `ruff`:

```bash
ruff check .
ruff format --check .
```

## Prueba de Carga con k6 (200 VUs)

Con la aplicación levantada en `http://localhost:8000` (o detrás de HAProxy en `:8080`):

```bash
k6 run -e BASE_URL=http://localhost:8000 k6/load_test.js
```
