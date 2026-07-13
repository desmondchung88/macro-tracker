plugins {
    id("org.springframework.boot") version "3.3.4"
    id("io.spring.dependency-management") version "1.1.6"
    kotlin("jvm") version "1.9.25"
    kotlin("plugin.spring") version "1.9.25"   // opens Spring-managed classes (final by default in Kotlin)
    kotlin("plugin.jpa") version "1.9.25"       // synthesises no-arg constructors for @Entity classes
}

group = "com.macrosight"
version = "0.1.0"

java {
    toolchain { languageVersion = JavaLanguageVersion.of(21) }
}

repositories { mavenCentral() }

dependencies {
    implementation("org.springframework.boot:spring-boot-starter-web")
    implementation("org.springframework.boot:spring-boot-starter-data-jpa")
    implementation("org.springframework.boot:spring-boot-starter-actuator") // /actuator/health for Docker + interviewers
    implementation("com.fasterxml.jackson.module:jackson-module-kotlin")
    implementation("org.jetbrains.kotlin:kotlin-reflect")
    runtimeOnly("org.postgresql:postgresql")
    testImplementation("org.springframework.boot:spring-boot-starter-test")
}

kotlin {
    compilerOptions {
        freeCompilerArgs.addAll("-Xjsr305=strict") // treat Spring's @Nullable as Kotlin nullability
    }
}

// Spring Boot's bootJar is the runnable artifact; disable the plain jar so the
// Docker COPY build/libs/*.jar glob resolves to exactly one file.
tasks.named<Jar>("jar") { enabled = false }

tasks.withType<Test> { useJUnitPlatform() }
