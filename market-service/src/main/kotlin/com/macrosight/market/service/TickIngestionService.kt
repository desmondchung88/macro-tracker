package com.macrosight.market.service

import com.macrosight.market.client.MarketDataClient
import com.macrosight.market.domain.MarketTick
import com.macrosight.market.repository.MarketTickRepository
import org.slf4j.LoggerFactory
import org.springframework.beans.factory.annotation.Value
import org.springframework.scheduling.annotation.Scheduled
import org.springframework.stereotype.Service
import java.time.Instant

/**
 * The background ingestion engine — the heart of the "Spring Boot way".
 *
 * @Scheduled runs this on a fixed cadence with NO incoming HTTP request. It
 * pulls a quote for every configured symbol and appends a tick row per symbol.
 *
 * fixedRateString vs fixedDelayString:
 *   fixedRate  — starts every N ms measured from the PREVIOUS START. If a poll
 *                overruns N ms it queues (drift). Chosen here to honour the
 *                "every 5 seconds" spec literally.
 *   fixedDelay — waits N ms AFTER the previous run FINISHES. Safer under slow
 *                upstreams; switch to this if you see overlap warnings.
 *
 * NOTE: Spring's default scheduler is single-threaded. All symbols are polled
 * sequentially inside one tick. For many symbols, define a ThreadPoolTaskScheduler
 * or fan out with a parallel stream / coroutines.
 */
@Service
class TickIngestionService(
    private val client: MarketDataClient,
    private val repo: MarketTickRepository,
    @Value("\${market.symbols}") symbolsCsv: String,
) {
    private val log = LoggerFactory.getLogger(javaClass)
    private val symbols: List<String> =
        symbolsCsv.split(",").map { it.trim() }.filter { it.isNotBlank() }

    @Scheduled(fixedRateString = "\${market.poll-interval-ms:5000}")
    fun pollTicks() {
        val now = Instant.now()
        var saved = 0
        for (symbol in symbols) {
            val quote = client.fetchQuote(symbol) ?: continue
            // c == 0 means market closed / unknown symbol — don't store noise.
            if (quote.c <= 0.0) continue
            repo.save(
                MarketTick(
                    symbol = symbol,
                    price = quote.c,
                    change = quote.d ?: 0.0,
                    percentChange = quote.dp ?: 0.0,
                    high = quote.h,
                    low = quote.l,
                    open = quote.o,
                    previousClose = quote.pc,
                    timestamp = now,
                ),
            )
            saved++
        }
        if (saved > 0) log.info("Ingested {} ticks across {} symbols", saved, symbols.size)
    }
}
