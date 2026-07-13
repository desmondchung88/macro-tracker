# MacroSight Market Service (Kotlin / Spring Boot)

A dedicated **ingestion + read microservice**, deliberately separate from the
Python/FastAPI news backend. Demonstrates the enterprise split JPM (and most
banks) run: a **write-side scheduled poller** decoupled from a **read-side REST
API**, sharing one PostgreSQL.

```
 Finnhub /quote ──poll every 5s──▶  TickIngestionService (@Scheduled)
                                        │  saves MarketTick rows
                                        ▼
                                   PostgreSQL (market_ticks)
                                        ▲
                                        │  Spring Data JPA
   React dashboard ──GET /api/market──▶ MarketController (@RestController)
```

## Layout
| File | Role |
|------|------|
| `MarketServiceApplication.kt` | Boot entrypoint, `@EnableScheduling` |
| `client/MarketDataClient.kt`  | Only class that knows the vendor (Finnhub). Swap for WebSocket here. |
| `service/TickIngestionService.kt` | `@Scheduled(fixedRate=5000)` poller |
| `domain/MarketTick.kt` | JPA entity → `market_ticks` table |
| `repository/MarketTickRepository.kt` | Spring Data — SQL derived from method names |
| `web/MarketController.kt` | Read-only GET API + `TickDto` |
| `config/WebConfig.kt` | env-driven CORS |

## Run locally (needs the Postgres from the root docker-compose)
```bash
export FINNHUB_TOKEN=your_free_finnhub_key   # https://finnhub.io
gradle bootRun
```

## Endpoints
```
GET /api/market/symbols                     -> ["AAPL","MSFT",...]
GET /api/market/ticks/{symbol}/latest       -> newest tick
GET /api/market/ticks/{symbol}?limit=100    -> recent history (newest first)
GET /actuator/health                        -> UP/DOWN
```

## Environment
| Var | Default | Notes |
|-----|---------|-------|
| `FINNHUB_TOKEN` | *(empty)* | **Required** for live data |
| `MARKET_SYMBOLS` | `AAPL,MSFT,SPY,NVDA,JPM` | CSV |
| `MARKET_POLL_MS` | `5000` | poll cadence |
| `MARKET_DB_URL` | `jdbc:postgresql://localhost:5432/macro_tracker` | shared DB |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` | `macro_user` / `macro_pass` | |
| `MARKET_CORS_ORIGINS` | `http://localhost:3000` | frontend origin(s) |
| `MARKET_PORT` | `8090` | |

## Production reality check
- Free REST tiers rate-limit hard (~60/min). 5 symbols @ 5s ≈ the ceiling.
  For real tick data use the vendor **WebSocket** stream and keep `@Scheduled`
  only for low-frequency reference data.
- Spring's default scheduler is single-threaded; heavy symbol lists need a
  `ThreadPoolTaskScheduler` or `fixedDelay` to avoid overrun drift.
