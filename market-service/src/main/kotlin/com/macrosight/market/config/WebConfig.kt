package com.macrosight.market.config

import org.springframework.beans.factory.annotation.Value
import org.springframework.context.annotation.Configuration
import org.springframework.web.servlet.config.annotation.CorsRegistry
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer

/**
 * CORS for the Vercel/localhost frontend. Origins are env-driven so prod and
 * dev differ without a code change (mirror of the FastAPI CORS fix).
 * Read-only API, so only GET is allowed and credentials are off.
 */
@Configuration
class WebConfig(
    @Value("\${market.cors.origins}") private val originsCsv: String,
) : WebMvcConfigurer {

    override fun addCorsMappings(registry: CorsRegistry) {
        val origins = originsCsv.split(",").map { it.trim() }.filter { it.isNotBlank() }
        registry.addMapping("/api/**")
            .allowedOrigins(*origins.toTypedArray())
            .allowedOriginPatterns("https://*.vercel.app") // preview deployments
            .allowedMethods("GET")
            .allowCredentials(false)
    }
}
