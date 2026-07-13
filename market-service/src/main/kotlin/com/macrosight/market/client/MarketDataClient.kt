package com.macrosight.market.client

import com.fasterxml.jackson.annotation.JsonIgnoreProperties
import org.slf4j.LoggerFactory
import org.springframework.beans.factory.annotation.Value
import org.springframework.stereotype.Component
import org.springframework.web.client.RestClient

/**
 * Finnhub /quote response. Fields are single-letter per their API:
 *   c = current price, d = change, dp = percent change,
 *   h = day high, l = day low, o = day open, pc = previous close, t = unix ts.
 *
 * This is the ONLY class that knows the upstream vendor's shape. Swap Finnhub
 * for Polygon / a WebSocket feed by replacing this client — nothing downstream
 * (service, repo, controller) changes.
 */
@JsonIgnoreProperties(ignoreUnknown = true)
data class FinnhubQuote(
    val c: Double = 0.0,
    val d: Double? = 0.0,
    val dp: Double? = 0.0,
    val h: Double = 0.0,
    val l: Double = 0.0,
    val o: Double = 0.0,
    val pc: Double = 0.0,
    val t: Long = 0,
)

@Component
class MarketDataClient(
    @Value("\${market.finnhub.base-url}") private val baseUrl: String,
    @Value("\${market.finnhub.token}") private val token: String,
) {
    private val log = LoggerFactory.getLogger(javaClass)
    private val http = RestClient.create()

    /** Returns the latest quote, or null on any error (poller skips nulls). */
    fun fetchQuote(symbol: String): FinnhubQuote? {
        if (token.isBlank()) {
            log.warn("FINNHUB_TOKEN not set — cannot fetch live quotes")
            return null
        }
        return try {
            http.get()
                .uri("$baseUrl/quote?symbol={symbol}&token={token}", symbol, token)
                .retrieve()
                .body(FinnhubQuote::class.java)
        } catch (e: Exception) {
            // Vendor 429/5xx or timeout — degrade gracefully, never crash the loop.
            log.warn("Quote fetch failed for {}: {}", symbol, e.message)
            null
        }
    }
}
