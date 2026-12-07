// Inzwi for Android: one Gradle module per Inzwi module (see docs/MODULES.md).
// A module can only use the modules listed as dependencies in its build.gradle.kts, so the
// build itself enforces the import rules that tests/test_architecture.py checks on Windows.
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "inzwi-android"

include(
    ":core", ":providers", ":safety", ":language", ":speech", ":screen", ":actions", ":control",
    ":skills", ":sight", ":memory", ":conversation", ":brain", ":appui", ":app",
)
