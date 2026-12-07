// Module 'control'. Its dependencies below are its "May import" list (docs/MODULES.md): add one only
// after the maintainers agree and docs/MODULES.md + ArchitectureTest are updated.
plugins {
    id("com.android.library")
    id("org.jetbrains.kotlin.android")
}

dependencies {
    implementation(project(":core"))
    implementation(project(":screen"))
    implementation(project(":actions"))
    implementation(project(":safety"))
}
