// Shared build settings for every Inzwi module. Module dependencies live in each module's own
// build.gradle.kts: that list IS the module's "May import" column (docs/MODULES.md).
plugins {
    id("com.android.application") version "8.7.3" apply false
    id("com.android.library") version "8.7.3" apply false
    id("org.jetbrains.kotlin.android") version "2.0.21" apply false
}

subprojects {
    plugins.withId("com.android.library") {
        extensions.configure<com.android.build.gradle.LibraryExtension> {
            namespace = "com.inzwi." + project.name
            compileSdk = 35
            defaultConfig { minSdk = 26 }
            compileOptions {
                sourceCompatibility = JavaVersion.VERSION_17
                targetCompatibility = JavaVersion.VERSION_17
            }
            testOptions { unitTests.isReturnDefaultValues = true }
        }
    }
    plugins.withId("org.jetbrains.kotlin.android") {
        extensions.configure<org.jetbrains.kotlin.gradle.dsl.KotlinAndroidProjectExtension> {
            compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) }
        }
        dependencies {
            add("testImplementation", "junit:junit:4.13.2")
            // Android's own org.json is a stub in local unit tests: use the real one there.
            add("testImplementation", "org.json:json:20240303")
        }
    }
}
