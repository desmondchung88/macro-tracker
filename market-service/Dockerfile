# ─────────────────────────── Stage 1: build ───────────────────────────
# Uses the Gradle image so no committed gradle-wrapper is required.
FROM gradle:8.10-jdk21 AS build
WORKDIR /home/gradle/src
COPY --chown=gradle:gradle . .
RUN gradle bootJar --no-daemon

# ─────────────────────────── Stage 2: runtime ─────────────────────────
FROM eclipse-temurin:21-jre-jammy AS runtime
# curl isn't in the base image — needed for the healthcheck below
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser
WORKDIR /app
COPY --from=build /home/gradle/src/build/libs/*.jar app.jar
USER appuser
EXPOSE 8090

HEALTHCHECK --interval=30s --timeout=5s --start-period=45s --retries=3 \
    CMD curl -fsS http://localhost:8090/actuator/health | grep -q UP || exit 1

ENTRYPOINT ["java", "-jar", "/app/app.jar"]
