// The app layer: creates every module and connects them (the Android twin of windows/src/main.py).
// Wiring only: new behaviour goes into a module, and this module calls it.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.inzwi.app"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.inzwi.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 2
        versionName = "0.1.1"
        // The Inzwi account server (docs/ACCOUNTS.md). Set it with -Pinzwi.accountUrl=https://... or in
        // gradle.properties; blank = no accounts in this build (users paste a key instead).
        buildConfigField("String", "ACCOUNT_URL", "\"${(findProperty("inzwi.accountUrl") as String?) ?: "https://inzwi.onrender.com"}\"")
    }
    buildFeatures { buildConfig = true }
    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    testOptions { unitTests.isReturnDefaultValues = true }
}

dependencies {
    listOf("core", "providers", "safety", "language", "speech", "screen", "actions", "control",
        "skills", "sight", "memory", "conversation", "brain", "appui").forEach { implementation(project(":$it")) }
}
