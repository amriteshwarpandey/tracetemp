# TraceTemp

Watches the temperature of shipments and warns before goods spoil.

![A shipment of a demo vaccine that became too warm](docs/shipment.png)

## Try it

### With Docker

```
docker compose up --build -d
docker compose exec api python -m app.seed
```

Open http://localhost:3000. The API documentation is at http://localhost:8000/docs.

### Without Docker

You need [uv](https://docs.astral.sh/uv/) and Node.js 22. SQLite and threads stand in for PostgreSQL, Redis and the workers.

```
cd backend
uv sync
uv run alembic upgrade head
uv run python -m app.seed
uv run uvicorn app.main:app
```

In a second terminal:

```
cd frontend
npm ci
npm run dev
```

### Demo accounts

| Email | Role |
|---|---|
| operator@example.com | looks after shipments |
| viewer@example.com | may only look |
| admin@example.com | administrator |

The password is `demo-password`. The seed script refuses to run with `ENVIRONMENT=production`.

### Send live readings

The simulator signs its readings like a real sensor. Each truck has its own story: one is fine, one loses its refrigeration, one has its door opened, and one loses its signal for a while.

```
cd backend
uv run python -m app.simulator --speed 60
```

In Docker, run `docker compose exec api python -m app.simulator --speed 60`. Add `--mqtt mosquitto:1883` to send over MQTT instead of HTTP.

## How it works

```mermaid
flowchart LR
    sensor([ESP32 or simulator]) -- HTTPS --> api[FastAPI]
    sensor -- MQTT --> broker[Mosquitto] --> bridge[MQTT bridge]
    api --> stream[(Redis stream)]
    bridge --> stream
    stream --> processor[Stream processor]
    processor --> db[(TimescaleDB)]
    processor -- alert --> redis[(Redis)]
    redis --> worker[Celery worker] --> mail([Email or webhook])
    redis -- live readings --> api
    api --> web[Next.js] --> browser([Browser])
    db --> api
```

**Every message is signed.** Each sensor has its own key, and the signature covers the whole message. The same message is therefore safe over HTTPS, over MQTT or through a relay. Sending it again is harmless, because each reading is stored once.

**Nothing is lost on the road.** The sensor keeps its samples until the server confirms them. Late readings are put in order, and the excursions are worked out again, so the result does not depend on the order of arrival.

**A warning before the limit.** A fridge goes up and down all day, so one rising value means nothing. The forecast needs a steady trend, a visible rise and a level past the middle of the range. It uses the median of all slopes, which one bad sample cannot tilt.

**Alerts stay readable.** A problem opens one alert, which gets worse or ends. It does not send a new one for every reading.

**A trip report.** It gives the time outside the limits and the mean kinetic temperature, one number for the heat stress of the whole trip. It states what was measured, and leaves the decision about the goods to a person.

More about the choices is in [docs/decisions.md](docs/decisions.md).

## Tests

```
cd backend
uv run pytest
uv run ruff check .
```

36 tests run against a real, migrated database. CI runs them twice, on SQLite without Redis and on PostgreSQL with Redis, then builds the web app and starts the whole system with Docker Compose.

`uv run python scripts/evaluate.py` measures the forecast on 100 simulated refrigeration failures and 100 healthy trips. It announced every failure, with a median of 17 minutes of warning. 5% of the healthy trips had a false forecast.

## Limits

- The forecast was measured on simulated trips only. Real trucks will differ.
- The firmware in `firmware/` was written for an ESP32 with an SHT31 sensor. It has not been compiled or run on a board yet.
- The product limits are examples. Take real limits from the product's own documents.
- The MQTT broker in `docker-compose.yml` has no password or encryption. It is for local use.

## Layout

| Folder | Content |
|---|---|
| `backend/app/analysis.py` | excursions, forecast and trip figures, without any web code |
| `backend/app/pipeline.py` | what happens to a batch of readings |
| `backend/app/stream.py`, `mqtt_bridge.py` | the processes next to the API |
| `backend/app/api` | the HTTP API, version 1 |
| `firmware` | the sensor |
| `frontend` | the web app |

The code in `backend/app/core` (settings, database, sessions, cache, tasks, live updates, errors, logs) is small and knows nothing about this project.
