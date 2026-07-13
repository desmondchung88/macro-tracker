package com.macrosight.market.web

import com.macrosight.market.domain.MarketTick
import com.macrosight.market.repository.MarketTickRepository
import org.springframework.data.domain.PageRequest
import org.springframework.http.ResponseEntity
import org.springframework.web.bind.annotation.GetMapping
import org.springframework.web.bind.annotation.PathVariable
import org.springframework.web.bind.annotation.RequestMapping
import org.springframework.web.bind.annotation.RequestParam
import org.springframework.web.bind.annotation.RestController
import java.time.Instant

/** Flat DTO the frontend consumes — decouples the JSON contract from the JPA entity. */
data class TickDto(
    val symbol: String,
    val price: Double,
    val change: Double,
    val percentChange: Double,
    val high: Double,
    val low: Double,
    val open: Double,
    val previousClose: Double,
    val timestamp: Instant,
) {
    companion object {
        fun from(t: MarketTick) = TickDto(
            symbol = t.symbol, price = t.price, change = t.change,
            percentChange = t.percentChange, high = t.high, low = t.low,
            open = t.open, previousClose = t.previousClose, timestamp = t.timestamp,
        )
    }
}

/**
 * The read-side. Pure GETs — the React dashboard polls these rapidly to render
 * live tiles and sparklines. No ingestion logic lives here (that's the poller).
 */
@RestController
@RequestMapping("/api/market")
class MarketController(private val repo: MarketTickRepository) {

    @GetMapping("/symbols")
    fun symbols(): List<String> = repo.findDistinctSymbols()

    @GetMapping("/ticks/{symbol}/latest")
    fun latest(@PathVariable symbol: String): ResponseEntity<TickDto> {
        val tick = repo.findFirstBySymbolOrderByTimestampDesc(symbol.uppercase())
            ?: return ResponseEntity.notFound().build()
        return ResponseEntity.ok(TickDto.from(tick))
    }

    @GetMapping("/ticks/{symbol}")
    fun history(
        @PathVariable symbol: String,
        @RequestParam(defaultValue = "100") limit: Int,
    ): List<TickDto> {
        val capped = limit.coerceIn(1, 1000)
        return repo
            .findBySymbolOrderByTimestampDesc(symbol.uppercase(), PageRequest.of(0, capped))
            .map(TickDto::from)
    }
}
