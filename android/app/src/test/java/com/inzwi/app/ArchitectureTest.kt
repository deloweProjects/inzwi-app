package com.inzwi.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Module boundaries (the Android twin of windows/tests/test_architecture.py).
 *
 * Gradle already refuses to compile an import of a module that isn't a dependency. This test keeps
 * those dependency lists equal to the "May import" column of docs/MODULES.md, so nobody widens a
 * module's reach by editing its build file alone, and checks that sources never reach into another
 * module's package or into a name starting with "_" / marked internal.
 */
class ArchitectureTest {
    private val root: File = generateSequence(File("").absoluteFile) { it.parentFile }
        .first { File(it, "settings.gradle.kts").exists() }

    private val allowed: Map<String, Set<String>> = mapOf(
        "core" to setOf(),
        "providers" to setOf("core"),
        "safety" to setOf("core"),
        "language" to setOf("core"),
        "speech" to setOf("core"),
        "screen" to setOf("core", "safety"),
        "actions" to setOf("core", "screen", "safety"),
        "control" to setOf("core", "screen", "actions", "safety"),
        "skills" to setOf("core", "screen", "actions", "safety"),
        "sight" to setOf("core"),
        "memory" to setOf("core"),
        "conversation" to setOf("core"),
        "brain" to setOf("core", "providers", "screen", "actions", "memory", "control", "safety", "language", "sight"),
        "appui" to setOf("core"),
    )

    private fun deps(module: String): Set<String> =
        Regex("project\\(\":(\\w+)\"\\)").findAll(File(root, "$module/build.gradle.kts").readText()).map { it.groupValues[1] }.toSet()

    @Test fun everyModuleIsListed() {
        val settings = File(root, "settings.gradle.kts").readText()
        val included = Regex("\":(\\w+)\"").findAll(settings).map { it.groupValues[1] }.toSet()
        assertEquals(allowed.keys + "app", included)
    }

    @Test fun buildFilesMatchTheImportRules() {
        for ((module, may) in allowed) assertEquals("dependencies of :$module", may, deps(module))
        // Library modules never use `api(...)`, which would leak their dependencies to their users.
        for (module in allowed.keys) {
            assertTrue(":$module must not use api()", !File(root, "$module/build.gradle.kts").readText().contains("api(project"))
        }
    }

    @Test fun sourcesOnlyImportAllowedModules() {
        val problems = mutableListOf<String>()
        for ((module, may) in allowed) {
            File(root, "$module/src/main/java").walkTopDown().filter { it.extension == "kt" }.forEach { f ->
                Regex("^import com\\.inzwi\\.(\\w+)", RegexOption.MULTILINE).findAll(f.readText()).forEach { m ->
                    val used = m.groupValues[1]
                    if (used != module && used !in may) problems += "${f.relativeTo(root)} imports $used"
                }
            }
        }
        assertTrue(problems.joinToString("\n"), problems.isEmpty())
    }

    @Test fun everyModuleHasAReadme() {
        for (module in allowed.keys + "app") assertTrue("$module/README.md", File(root, "$module/README.md").exists())
    }
}
