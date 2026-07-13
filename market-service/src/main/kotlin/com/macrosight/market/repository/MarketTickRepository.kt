package com.macrosight.market.repository

import com.macrosight.market.domain.MarketTick
import org.springframework.data.domain.Pageable
import org.springframework.data.jpa.repository.JpaRepository
import org.springframework.data.jpa.repository.Query

/**
 * Spring Data derives the SQL from these method names — no boilerplate DAO.
 */
interface MarketTickRepository : JpaRepository<MarketTick, Long> {

    /** Most recent tick for a symbol (drives the live price tile). */
    fun findFirstBySymbolOrderByTimestampDesc(symbol: String): MarketTick?

    /** Recent history for a symbol, newest first. Cap with a Pageable. */
    fun findBySymbolOrderByTimestampDesc(symbol: String, pageable: Pageable): List<MarketTick>

    /** Distinct symbols currently in the store (drives the symbol picker). */
    @Query("select distinct t.symbol from MarketTick t order by t.symbol")
    fun findDistinctSymbols(): List<String>
}
