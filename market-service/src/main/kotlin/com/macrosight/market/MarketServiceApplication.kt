package com.macrosight.market

import org.springframework.boot.autoconfigure.SpringBootApplication
import org.springframework.boot.runApplication
import org.springframework.scheduling.annotation.EnableScheduling

/**
 * MacroSight Market Service.
 *
 * A dedicated ingestion + read microservice that runs INDEPENDENTLY of the
 * Python/FastAPI news backend. It polls live market quotes on a fixed schedule
 * and exposes them over a thin REST read-API for the React dashboard.
 *
 * @EnableScheduling activates the @Scheduled poller in TickIngestionService.
 */
@SpringBootApplication
@EnableScheduling
class MarketServiceApplication

fun main(args: Array<String>) {
    runApplication<MarketServiceApplication>(*args)
}
