package com.macrosight.market.domain

import jakarta.persistence.Column
import jakarta.persistence.Entity
import jakarta.persistence.GeneratedValue
import jakarta.persistence.GenerationType
import jakarta.persistence.Id
import jakarta.persistence.Index
import jakarta.persistence.Table
import java.time.Instant

/**
 * One market-data observation for a symbol at a point in time.
 *
 * Append-only: the poller inserts a new row every tick, giving you a time
 * series per symbol (which the FastAPI side can later correlate against
 * theme sentiment for the Pearson network).
 *
 * The composite index on (symbol, timestamp) serves the two hot queries:
 * "latest tick for symbol" and "history for symbol since T".
 */
@Entity
@Table(
    name = "market_ticks",
    indexes = [Index(name = "ix_ticks_symbol_time", columnList = "symbol, timestamp")],
)
class MarketTick(
    @Column(nullable = false, length = 32)
    var symbol: String = "",

    @Column(nullable = false)
    var price: Double = 0.0,

    @Column(name = "day_change")
    var change: Double = 0.0,

    @Column(name = "percent_change")
    var percentChange: Double = 0.0,

    @Column(name = "day_high")
    var high: Double = 0.0,

    @Column(name = "day_low")
    var low: Double = 0.0,

    @Column(name = "day_open")
    var open: Double = 0.0,

    @Column(name = "prev_close")
    var previousClose: Double = 0.0,

    @Column(nullable = false)
    var timestamp: Instant = Instant.now(),
) {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    var id: Long? = null
}
